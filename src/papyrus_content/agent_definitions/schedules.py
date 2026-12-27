"""The schedule trigger: an agent runs on a clock that comes from its definition (``papyrus procedures sync-schedules``; slice C1, PPY-2a53cd).

A definition may name a schedule, a cron expression of five fields and a time zone (``wakes.schedule``). The registered copy on the agent's
``Automation`` record carries it (``registered_schedules``). This module makes the site's EventBridge Scheduler group agree with those records:

* One entry for each agent that is **live**: registered with a schedule, not retired (``definitionRetiredAt``) and switched on. An entry is named
  from the agent's id (``agent-<id>``), lives in the site's schedule group and has one target, the site's wake queue.
* The entry's message is a wake (``agent_wakes.message_body``) whose key is ``<agent>|schedule|<scheduled time>``. The scheduler fills in the time
  the entry was scheduled for (``<aws.scheduler.scheduled-time>``), so a tick that is delivered twice is one wake: the queue drops the second
  and, after the queue's five minutes, the run record's own condition does (wake_keys.py).
* A timer does nothing else. The run that follows re-reads the site's policy, the pause, the definition and every record, as for any wake.
* The entry carries the local cron expression and the time zone by name, never an offset from UTC. Daylight saving time is the scheduler's.
* An entry in the group that begins ``agent-`` and that no live agent names is deleted, so no schedule exists that a definition does not name.
  Entries with any other name (the one-shot follow-up helper's, slice C2) are not this module's and are never touched.

* One entry for each **periodic list** (slice N1, PPY-4d74d9): the site's list settings (``list_cadence``) name the cron expression, the time zone and the agent
  that runs the list. The entry is ``agent-list-<list id>``; its wake runs that agent with the input ``listId`` and a key that names the list, so two lists of one
  agent that tick together are two wakes. A list whose agent is not an agent of the site, or is switched off, is refused by name.

The reconciler runs in the deploy step beside ``papyrus procedures apply-definitions`` and is safe to run again: a second run with nothing changed writes nothing.
It checks everything before it writes anything and stops with one message that names every problem. It creates nothing by hand: the group and the
role the scheduler assumes are in the site's ``agents`` stack (amplify/agents/schedule-group.ts), and this module only writes entries into that group.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping

from .. import agent_wakes, wake_keys
from .. import site_origin as public_origin
from ..automations import read_record
from ..policy_location import policy_location
from ..site_runtime_record import SITE_FIELDS
from .cron import CronError, scheduler_expression
from .release import registered_schedules

GROUP_PREFIX, GROUP_SUFFIX = "papyrus-", "-agent-schedules"
ROLE_SUFFIX = "-agent-scheduler"
ENTRY_PREFIX = "agent-"
LIST_ENTRY_PREFIX = "list-"           # a list's entry is ``agent-list-<list id>``: it is one of the agent entries this module manages
LIST_OWNER_SEPARATOR = ":list:"        # the wake key's owner of a list's tick: ``<agent>:list:<list id>``
MAX_ENTRY_NAME = 64
MAX_DESCRIPTION = 512
SCHEDULED_TIME = "<aws.scheduler.scheduled-time>"   # the scheduler's context attribute: the time the entry was scheduled for, in UTC


class ScheduleError(ValueError):
    """The schedules cannot be reconciled; nothing was written. The message names every problem."""


# --- names -------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Names:
    site: str
    group: str
    role: str
    queue: str


def names_for(site: str) -> Names:
    """The group, the role and the queue of a site, from its site id (the brand id) exactly as amplify/agents/schedule-group.ts and wake-queue.ts name them."""
    site_id = agent_wakes.site_id(site)
    return Names(site_id, f"{GROUP_PREFIX}{site_id}{GROUP_SUFFIX}", f"{GROUP_PREFIX}{site_id}{ROLE_SUFFIX}", agent_wakes.queue_name(site))


def entry_name(automation_id: str) -> str:
    """``agent-<id>``, or when that is longer than the scheduler's 64 characters, the start of the id and a digest of all of it (so two long ids never meet)."""
    name = f"{ENTRY_PREFIX}{automation_id}"
    if len(name) <= MAX_ENTRY_NAME:
        return name
    tail = hashlib.sha256(automation_id.encode("utf-8")).hexdigest()[:12]
    return f"{name[:MAX_ENTRY_NAME - len(tail) - 1]}-{tail}"


# --- the wake each entry sends ------------------------------------------------------------------------------------


def wake_request(record: dict, schedule: dict, publication: dict, *, list_id: str | None = None, site_origin: str | None = None, site_urls: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The runner's request for one tick of this agent, with the wake key the scheduler completes with the scheduled time.

    A tick of a list (slice N1, PPY-4d74d9) is a tick of the agent that runs the list: the same request, with the list in the wake key's owner (so two lists of one
    agent that tick together are two wakes) and in the run's input (``listId``) and in words."""
    automation_id = record["id"]
    owner = wake_keys.owner(f"{automation_id}{LIST_OWNER_SEPARATOR}{list_id}" if list_id else automation_id, record["procedureKey"])
    limits = record.get("limits") or {}
    cron_words = f"{schedule['cron']} {schedule['timeZone']}"
    what = f"{automation_id} for the list {list_id}" if list_id else automation_id
    request: dict[str, Any] = {
        "wakeKey": wake_keys.schedule_key(owner, SCHEDULED_TIME), "publicationId": publication["publicationId"],
        "appsyncEndpoint": publication["appsyncEndpoint"], "procedureKey": record["procedureKey"],
        **policy_location(publication), "input": {**dict(record.get("inputTemplate") or {}), **({"listId": list_id} if list_id else {})},
        "actorLabel": f"{what} (schedule)"[:200],
        "trigger": {"kind": "schedule", "automationId": automation_id, **({"monitorId": record["trigger"]["config"]["monitorId"]} if record["trigger"]["config"].get("monitorId") else {}),
                    "title": f"{record['procedureKey']}: scheduled run of {what}"[:200],
                    "summary": f"Scheduled run of {what} ({cron_words})"[:500]}}
    if publication.get("openaiKeyParameter"):
        request["openaiKeyParameter"] = publication["openaiKeyParameter"]
    for field in ("deployApp", "deployBranch"):
        if publication.get(field):
            request[field] = publication[field]
    if limits.get("timeoutSeconds"):
        request["timeoutSeconds"] = limits["timeoutSeconds"]
    if site_origin:
        request["siteOrigin"] = site_origin   # the site's public address, so a run that links to a Story (the assembler, announce) has it
    if site_urls:
        request["siteUrls"] = dict(site_urls)   # the site's URL settings, which name a Story's page (story_address)
    return request


def entry_for(record: dict, schedule: dict, publication: dict, names: Names, *, queue_arn: str, role_arn: str, list_id: str | None = None,
              site_origin: str | None = None, site_urls: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The arguments of ``create_schedule`` for this agent (or, with ``list_id``, for this agent's tick of that list): the local expression and zone, the wake queue
    as the only target, the wake as the message."""
    request = wake_request(record, schedule, publication, list_id=list_id, site_origin=site_origin, site_urls=site_urls)
    wake = agent_wakes.wake_of(request)
    return {
        "Name": entry_name(f"{LIST_ENTRY_PREFIX}{list_id}" if list_id else record["id"]), "GroupName": names.group,
        "Description": f"Wakes {record['id']}{f' for the list {list_id}' if list_id else ''}: {schedule['cron']} in {schedule['timeZone']}"[:MAX_DESCRIPTION],
        "ScheduleExpression": scheduler_expression(schedule["cron"]), "ScheduleExpressionTimezone": schedule["timeZone"],
        "FlexibleTimeWindow": {"Mode": "OFF"}, "State": "ENABLED",
        "Target": {"Arn": queue_arn, "RoleArn": role_arn, "Input": agent_wakes.message_body(request),
                   "SqsParameters": {"MessageGroupId": agent_wakes.group_id(wake)}}}


# --- what should exist ------------------------------------------------------------------------------------------


def live_schedules(rows: Iterable[dict[str, Any]], *, as_if_enabled: str | None = None) -> dict[str, tuple[dict, dict]]:
    """``{automation id: (record, schedule)}`` for each agent that must have an entry: a registered schedule that is not retired, on a record that is switched on.
    ``as_if_enabled`` names one agent to count as switched on, for a preview of what switching it on would create."""
    rows = list(rows)
    schedules = registered_schedules(rows)
    records = {record["id"]: record for record in (read_record(row) for row in rows)}
    return {agent: (records[agent], schedule) for agent, schedule in schedules.items() if records[agent]["enabled"] or agent == as_if_enabled}


def live_list_agents(rows: Iterable[dict[str, Any]], lists: Mapping[str, Mapping[str, Any]]) -> tuple[dict[str, tuple[dict, dict]], list[str]]:
    """``{list id: (the agent's record, the list's schedule)}`` for each periodic list whose agent can run it, and a sentence for each list whose agent cannot:
    one that is not an automation of this site, is retired, or is switched off. A list nothing would wake would never send, so it is said, not skipped."""
    records = {record["id"]: record for record in (read_record(row) for row in rows)}
    found: dict[str, tuple[dict, dict]] = {}
    problems: list[str] = []
    for list_id, schedule in sorted(lists.items()):
        record = records.get(schedule["agent"])
        if record is None or record.get("definitionRetiredAt"):
            problems.append(f"The list {list_id} names the agent {schedule['agent']}, which is not an agent of this site (or is retired), so nothing would wake the list.")
        elif not record["enabled"]:
            problems.append(f"The list {list_id} names the agent {schedule['agent']}, which is switched off, so nothing would wake the list: switch the agent on.")
        else:
            found[list_id] = (record, {"cron": schedule["cron"], "timeZone": schedule["timeZone"]})
    return found, problems


def desired_entries(rows: Iterable[dict[str, Any]], names: Names, *, publication_for: Callable[[dict], dict], queue_arn: str, role_arn: str,
                    endpoint: str | None = None, lists: Mapping[str, Mapping[str, Any]] | None = None,
                    site_origin: str | None = None, site_urls: Mapping[str, Any] | None = None, only_entry: str | None = None,
                    as_if_enabled: bool = False, deploy_site: Mapping[str, Any] | None = None, site_record: Mapping[str, Any] | None = None,
                    unschedulable: list[dict[str, str]] | None = None) -> dict[str, dict[str, Any]]:
    """The entry each live agent needs, by entry name, and, from ``lists`` (``list_cadence.schedule.wanted``), the entry each periodic list needs. Raises one
    ``ScheduleError`` naming every agent or list that cannot have one. With ``unschedulable`` (a list the caller gives) an agent or list tick that cannot have an entry is not
    fatal: it is left out of the answer and added to that list as ``{"entry": name, "problem": words}``, so one agent that cannot be scheduled does not stop the others. With ``only_entry`` (an entry's name) only that entry is worked out, so a problem of another
    entry, such as a list tick that needs the site's public address, does not stop it. ``site_record`` is the site's own record (site_runtime_record.py): a tick carries
    what it says, because the runner refuses a wake that says anything else."""
    entries: dict[str, dict[str, Any]] = {}
    rows = list(rows)
    if as_if_enabled and not only_entry:
        raise ScheduleError("Counting an agent as switched on needs the one entry to preview.")
    switched_on_in_preview = next((agent for agent in registered_schedules(rows) if entry_name(agent) == only_entry), None) if as_if_enabled else None
    live_agents = {agent: value for agent, value in live_schedules(rows, as_if_enabled=switched_on_in_preview).items() if only_entry in (None, entry_name(agent))}
    wanted_lists = {list_id: value for list_id, value in (lists or {}).items() if only_entry in (None, entry_name(f"{LIST_ENTRY_PREFIX}{list_id}"))}
    wakes = [(agent, record, schedule, None) for agent, (record, schedule) in sorted(live_agents.items())]
    list_agents, problems = live_list_agents(rows, wanted_lists)
    refused_wakes: list[tuple[str, str]] = []

    def cannot_schedule(entry_for_wake: str, problem: str) -> None:
        if unschedulable is None:
            problems.append(problem)
        else:
            refused_wakes.append((entry_for_wake, problem))

    wakes += [(f"the list {list_id} (agent {record['id']})", record, schedule, list_id) for list_id, (record, schedule) in sorted(list_agents.items())]
    for agent, record, schedule, list_id in wakes:
        config = record["trigger"]["config"]
        entry_of_this_wake = entry_name(f"{LIST_ENTRY_PREFIX}{list_id}" if list_id else record["id"])
        names_a_router_publication = bool(config.get("monitorId") and config.get("publicationId"))
        if not names_a_router_publication and not deploy_site:
            cannot_schedule(entry_of_this_wake, f"{agent} is switched on with a schedule but names no router publication, and the deploy gave this step nothing to stand in for one: give it one with papyrus procedures update-automation {record['id']} --monitor <monitor> --publication <publication>, "
                                                "so the tick carries the site's endpoint, model key and policy location.")
            continue
        publication_id = config["publicationId"] if names_a_router_publication else names.site
        if agent_wakes.site_id(publication_id) != names.site:
            cannot_schedule(entry_of_this_wake, f"{agent} belongs to another site: it names the publication {publication_id}, and this deploy is for {names.site}.")
            continue
        try:
            publication = {**dict(deploy_site or {}), **publication_for(record)} if names_a_router_publication else dict(deploy_site or {})
            if endpoint and publication.get("appsyncEndpoint") != endpoint:
                raise ScheduleError(f"{agent} belongs to another site: its router publication delivers to a different endpoint.")
            publication = {**publication, **{field: value for field, value in (site_record or {}).items() if field in SITE_FIELDS}}
            missing = [field for field in ("appsyncEndpoint", "siteBucket") if not publication.get(field)]
            if not publication.get("tenantId") and not publication.get("policyOwner"):
                missing.insert(1, "tenantId (or, for a site with no tenant, policyOwner)")
            if missing:
                raise ScheduleError(f"{agent}: neither the router publication {publication_id} nor the deploy names {', '.join(missing)}, so the runner would refuse every tick.")
            if list_id and not site_origin:
                raise ScheduleError(f"the tick of the list {list_id} links Stories, and the deploy gave this step no public address for the site ({public_origin.ENVIRONMENT} is unset or not a plain https origin), "
                                    "so every tick would stop at once.")
            entry = entry_for(record, schedule, publication, names, queue_arn=queue_arn, role_arn=role_arn, list_id=list_id, site_origin=site_origin, site_urls=site_urls)
        except (ScheduleError, CronError, agent_wakes.WakeError, wake_keys.InvalidWakeKey) as error:
            cannot_schedule(entry_of_this_wake, f"{agent}: {error}" if not str(error).startswith(agent) else str(error))
            continue
        if entry["Name"] in entries:
            cannot_schedule(entry_of_this_wake, f"{agent} and another agent would share the schedule name {entry['Name']}.")
            continue
        entries[entry["Name"]] = entry
    if problems:
        raise ScheduleError("The agent schedules cannot be reconciled. Nothing was written.\n" + "\n".join(f"  {problem}" for problem in problems))
    if unschedulable is not None:
        unschedulable.extend({"entry": wake_entry, "problem": problem} for wake_entry, problem in refused_wakes)
    return entries


# --- the scheduler ----------------------------------------------------------------------------------------------


def error_code(error: BaseException) -> str:
    return str(((getattr(error, "response", None) or {}).get("Error") or {}).get("Code") or "")


def existing_names(scheduler, group: str) -> list[str] | None:
    """The names of the entries this module manages in the group (``agent-...``), or None when the group is not deployed yet."""
    names: list[str] = []
    token: str | None = None
    while True:
        arguments: dict[str, Any] = {"GroupName": group, "NamePrefix": ENTRY_PREFIX, **({"NextToken": token} if token else {})}
        try:
            page = scheduler.list_schedules(**arguments)
        except Exception as error:
            if error_code(error) == "ResourceNotFoundException":
                return None
            raise
        names += [entry["Name"] for entry in page.get("Schedules", []) if entry["Name"].startswith(ENTRY_PREFIX)]
        token = page.get("NextToken")
        if not token:
            return sorted(names)


_COMPARED = ("ScheduleExpression", "ScheduleExpressionTimezone", "FlexibleTimeWindow", "State")
_COMPARED_TARGET = ("Arn", "RoleArn", "Input", "SqsParameters")


def differs(current: dict[str, Any], wanted: dict[str, Any]) -> bool:
    """Whether the stored entry is not the one wanted. Only what this module sets is compared."""
    if any(current.get(field) != wanted[field] for field in _COMPARED):
        return True
    target = current.get("Target") or {}
    return any(target.get(field) != wanted["Target"][field] for field in _COMPARED_TARGET)


def _changed_paths(path: str, current: Any, wanted: Any) -> list[dict[str, Any]]:
    if isinstance(current, dict) and isinstance(wanted, dict):
        return [change for key in sorted(set(current) | set(wanted)) for change in _changed_paths(f"{path}.{key}", current.get(key), wanted.get(key))]
    return [] if current == wanted else [{"field": path, "from": current, "to": wanted}]


def field_changes(current: dict[str, Any], wanted: dict[str, Any]) -> list[dict[str, Any]]:
    """For each field of a stored entry that is not what is wanted, its dotted name, what it is now and what it would become. The message (``Target.Input``) is read as JSON, so
    a changed wake shows the key inside it that changed, not the whole text."""
    changes: list[dict[str, Any]] = []
    for field in _COMPARED:
        changes += _changed_paths(field, current.get(field), wanted[field])
    target = current.get("Target") or {}
    for field in _COMPARED_TARGET:
        before, after = target.get(field), wanted["Target"][field]
        if field == "Input":
            try:
                before, after = json.loads(before), json.loads(after)
            except (TypeError, ValueError):
                pass
        changes += _changed_paths(f"Target.{field}", before, after)
    return changes


WAKE_SETTINGS = (("siteOrigin", public_origin.ENVIRONMENT), ("siteUrls", public_origin.URLS_ENVIRONMENT + " or the site's projection.json"))


def settings_a_write_would_erase(stored: dict[str, Any], wanted: dict[str, Any]) -> list[str]:
    """The site settings a stored entry's wake carries that the wake now wanted does not: the command ran where the build's environment is missing, and writing it
    would replace good values with nothing. Each is named by the setting that supplies it."""
    try:
        before, after = json.loads((stored.get("Target") or {}).get("Input")), json.loads(wanted["Target"]["Input"])
    except (TypeError, ValueError):
        return []
    before, after = before.get("request") or {}, after.get("request") or {}
    return [setting for key, setting in WAKE_SETTINGS if before.get(key) and not after.get(key)]


def reconcile(scheduler, names: Names, desired: dict[str, dict[str, Any]], *, apply: bool, only_entry: str | None = None, keep: Iterable[str] = ()) -> dict[str, Any]:
    """Make the group's agent entries the ``desired`` ones. Returns what was (or with ``apply`` False, would be) created, updated and deleted, and for each updated entry
    the fields that change (``changes``: name, then field, from, to).

    With ``only_entry`` (an entry's name) only that entry is created, updated or deleted: ``desired`` holds it when a live agent names it, and the group holds it when it exists.
    A group that is not deployed yet holds nothing: that is fine when nothing is desired, and an error when something is, because the entry has nowhere to go.
    An entry named in ``keep`` belongs to an agent that cannot be scheduled right now: it is neither changed nor deleted, so a problem with one agent never takes away a clock another set."""
    kept = set(keep)
    present = existing_names(scheduler, names.group)
    if only_entry:
        desired = {name: entry for name, entry in desired.items() if name == only_entry}
    if only_entry and present is not None:
        if only_entry not in present and only_entry not in desired:
            raise ScheduleError(f"There is no entry named {only_entry}: no live agent or list would have it, and the group {names.group} does not hold it.")
        present = [name for name in present if name == only_entry]
    if present is None:
        if desired:
            raise ScheduleError(f"The schedule group {names.group} is not deployed yet, and {', '.join(sorted(desired))} need it. "
                                "The group is in the site's agents stack, which the first deploy leaves out; deploy the site again and run this step once more.")
        return {"group": names.group, "groupDeployed": False, "created": [], "updated": [], "deleted": [], "unchanged": [], "changes": {}}
    created, updated, deleted, unchanged, changes = [], [], [], [], {}
    stored_entries = {name: scheduler.get_schedule(Name=name, GroupName=names.group) for name in sorted(desired) if name in present}
    erasing = {name: settings_a_write_would_erase(stored, desired[name]) for name, stored in stored_entries.items() if differs(stored, desired[name])}
    erasing = {name: settings for name, settings in erasing.items() if settings}
    if erasing:
        raise ScheduleError("Nothing was written: this would erase site settings from the wake of " + "; ".join(f"{name} ({', '.join(settings)} is not set here)" for name, settings in erasing.items())
                            + ". Run it where the deploy's environment is (the site's build does), or set them.")
    for name, entry in sorted(desired.items()):
        if name not in present:
            created.append(name)
            if apply:
                scheduler.create_schedule(**entry)
        elif differs(stored := stored_entries[name], entry):
            updated.append(name)
            changes[name] = field_changes(stored, entry)
            if apply:
                scheduler.update_schedule(**entry)
        else:
            unchanged.append(name)
    for name in present:
        if name not in desired and name not in kept:
            deleted.append(name)
            if apply:
                scheduler.delete_schedule(Name=name, GroupName=names.group)
    return {"group": names.group, "groupDeployed": True, "created": created, "updated": updated, "deleted": deleted, "unchanged": unchanged, "changes": changes}


def queue_facts(sqs, names: Names) -> tuple[str, str]:
    """The wake queue's ARN and the scheduler role's ARN, from the queue's own URL (``https://sqs.<region>.amazonaws.com/<account>/<name>``)."""
    url = sqs.get_queue_url(QueueName=names.queue)["QueueUrl"]
    match = re.fullmatch(r"https://sqs\.([a-z0-9-]+)\.amazonaws\.com(?:\.cn)?/(\d{12})/" + re.escape(names.queue), url)
    if not match:
        raise ScheduleError(f"The wake queue's address {url} is not an SQS queue address of the form https://sqs.<region>.amazonaws.com/<account>/{names.queue}.")
    region, account = match.groups()
    partition = "aws-cn" if region.startswith("cn-") else "aws-us-gov" if region.startswith("us-gov-") else "aws"
    return f"arn:{partition}:sqs:{region}:{account}:{names.queue}", f"arn:{partition}:iam::{account}:role/{names.role}"


def router_publication(reader, config: dict) -> dict:
    """The router publication an agent's trigger names: where the tick finds the site's endpoint, model key and policy location."""
    if reader is None:
        raise ScheduleError("The schedules need the monitoring table (the router publication of each agent), which is not connected to this account.")
    router = reader.router_config(config["monitorId"])
    publication = next((entry for entry in (router or {}).get("publications") or [] if entry.get("publicationId") == config["publicationId"]), None)
    if publication is None:
        raise ScheduleError(f"the router of the monitor {config['monitorId']} does not deliver to the publication {config['publicationId']}.")
    return publication


def router_publications_of_site(reader, rows: Iterable[dict[str, Any]], site: str) -> list[dict]:
    """The router publications of this site on the monitors its automations name. None when the monitoring table is not connected to this account."""
    configs = [(read_record(row).get("trigger") or {}).get("config") or {} for row in rows]
    monitors = sorted({config["monitorId"] for config in configs if config.get("monitorId")}) if reader is not None else []
    entries = [entry for monitor in monitors for entry in (reader.router_config(monitor) or {}).get("publications") or []]
    return [entry for entry in entries if re.search("[A-Za-z0-9]", str(entry.get("publicationId") or "")) and agent_wakes.site_id(entry["publicationId"]) == agent_wakes.site_id(site)]


def router_publications_at_endpoint(reader, rows: Iterable[dict[str, Any]], endpoint: str | None) -> list[dict]:
    """Every router publication, on the monitors this site's automations name, that delivers to this endpoint, whatever its id: the entries that write to the site's API."""
    configs = [(read_record(row).get("trigger") or {}).get("config") or {} for row in rows]
    monitors = sorted({config["monitorId"] for config in configs if config.get("monitorId")}) if reader is not None and endpoint else []
    return [entry for monitor in monitors for entry in (reader.router_config(monitor) or {}).get("publications") or [] if entry.get("appsyncEndpoint") == endpoint]


def reconcile_site(sqs, scheduler, rows: Iterable[dict[str, Any]], site: str, *, reader, endpoint: str | None, apply: bool,
                   lists: Mapping[str, Mapping[str, Any]] | None = None, site_origin: str | None = None, site_urls: Mapping[str, Any] | None = None,
                   only_entry: str | None = None, as_if_enabled: bool = False, deploy_site: Mapping[str, Any] | None = None, site_record: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Everything the deploy step does: find the site's queue, work out the entries from the records (and from the site's list settings, ``lists``), make the group agree.
    ``only_entry`` limits all of it to one entry of the group; with ``as_if_enabled`` (a preview only) the agent of that entry counts as switched on, so the answer says what
    switching it on would create, or what would refuse it."""
    if as_if_enabled and apply:
        raise ScheduleError("Counting an agent as switched on only previews: use --dry-run or --check with it.")
    names = names_for(site)
    rows = list(rows)
    live = {**live_schedules(rows), **{f"list:{list_id}": value for list_id, value in (lists or {}).items()}}
    queue_arn, role_arn = queue_facts(sqs, names) if live else ("", "")
    unschedulable: list[dict[str, str]] | None = None if only_entry else []
    desired = desired_entries(rows, names, publication_for=lambda record: router_publication(reader, record["trigger"]["config"]),
                              queue_arn=queue_arn, role_arn=role_arn, endpoint=endpoint, lists=lists, site_origin=site_origin, site_urls=site_urls,
                              only_entry=only_entry, as_if_enabled=as_if_enabled, deploy_site=deploy_site, site_record=site_record, unschedulable=unschedulable)
    reconciled = reconcile(scheduler, names, desired, apply=apply, only_entry=only_entry, keep=[refused["entry"] for refused in unschedulable or []])
    return {**reconciled, "unscheduled": unschedulable or []}
