"""Catch an agent up on a Story it never heard about (PPY-4af216).

The Item change feed wakes an agent when a change happens. A change that happened before the agent could listen (its definition came later, or it was
switched on after) is never sent again, so the Story stands where the agent would have acted and nobody wakes it. ``papyrus procedures catch-up`` builds the wakes
the feed would have made from the Story's records as they stand now (its stage, and each checklist step's state), keeps the ones this agent's filters match, and
sends them with the feed's own keys: a wake the agent already has a run for is reported and not sent, so catching up twice is the same as once.

It is a dry run unless ``--send`` is given, and it refuses an agent that is switched off.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Callable, Mapping, TextIO

from . import item_change_feed as feed
from .agent_poke_in import RunLedger, kept_wake
from .policy_location import policy_location

ERROR_EXIT_CODE = 2

USAGE = ("Usage: papyrus procedures catch-up --agent AGENT --subject STORY --monitor MONITOR --publication PUBLICATION [--send]\n"
         "  Send the agent the wakes the Item change feed would have sent for the Story as it stands now: its stage, and each checklist step's state, for the changes the agent\n"
         "  listens for. The key of each wake is the feed's own, so one the agent already ran for is reported and not sent again. A dry run unless --send; an agent that is\n"
         "  switched off is refused. --subject is a Story's link, public id, lineage id or slug. --monitor and --publication name the router publication that holds the site's settings and its tenant. Run it as the operator (PAPYRUS_GRAPHQL_AUTH=iam).")


class CatchUpError(Exception):
    def __init__(self, code: str, message: str, exit_code: int = ERROR_EXIT_CODE):
        super().__init__(message)
        self.code, self.message, self.exit_code = code, message, exit_code


def standing_changes(story: Mapping[str, Any], steps: list[Mapping[str, Any]]) -> list[feed.Change]:
    found = [feed.standing_stage_change(story), *(feed.standing_step_change(step) for step in steps)]
    return [change for change in found if change is not None]


def listeners_of_agent(agent: str, index: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [{"change": name, "filter": dict(entry.get("filter") or {})} for name, entries in sorted((index.get("changes") or {}).items()) for entry in entries if entry["agent"] == agent]


def why_nothing(agent: str, story: Mapping[str, Any], steps: list[Mapping[str, Any]], index: Mapping[str, Any]) -> str:
    """Which of the two it is when no wake comes out: the site's listener index holds no listener of the agent, or it holds some and the Story stands in none of them."""
    held = listeners_of_agent(agent, index)
    if not held:
        known = sorted({entry["agent"] for entries in (index.get("changes") or {}).values() for entry in entries})
        return (f"The site's listener index holds no listener of {agent}, so the change feed wakes it for nothing. The agents it does hold: {', '.join(known) or 'none'}. "
                f"Check it with `papyrus procedures write-listeners --dry-run` as the operator: an `unchanged` answer means the index agrees with Git's definitions, `created` or `updated` means the deploy never wrote it.")
    standing = [{"change": change.change, **{name: value for name, value in change.attributes.items() if name in ("stage", "step", "state", "actorKind")}} for change in standing_changes(story, steps)]
    return f"The index holds these listeners of {agent}: {json.dumps(held)}. The Story stands in none of them: {json.dumps(standing)}."


def requests_for(agent: str, story: Mapping[str, Any], steps: list[Mapping[str, Any]], index: Mapping[str, Any], site: feed.Site) -> list[dict[str, Any]]:
    return [request for change in standing_changes(story, steps) for request in feed.wakes_for(change, index, site) if request["trigger"]["automationId"] == agent]


def _summary(request: Mapping[str, Any], already_ran: bool, sent: bool, waiting_until: str | None = None) -> dict[str, Any]:
    return {"wakeKey": request["wakeKey"], "change": request["input"]["change"], "what": request["input"]["what"], "reason": request["trigger"]["summary"],
            "alreadyRan": already_ran, "sent": sent,
            **({"waitingForQuietWindowUntil": waiting_until, "note": "the feed already holds this wake for the paid agent's quiet window: it starts by itself at that time, so nothing was sent"}
               if waiting_until else {})}


def quiet_window_due_at(request: Mapping[str, Any], pending_timer: Callable[[str, str], str | None] | None) -> str | None:
    """When the feed's own quiet-window timer for this wake fires, if the agent is paid and one is waiting. A wake sent now would be a second start, with another key."""
    if pending_timer is None or not request["trigger"].get("paid"):
        return None
    from .wake_gate import quiet_timer_of

    return pending_timer(*quiet_timer_of(request))


def catch_up(*, client: Any, story: Mapping[str, Any], steps: list[Mapping[str, Any]], agent: str, index: Mapping[str, Any], site: feed.Site,
             send: Callable[[dict], Any] | None, tenant_id: str | None = None, pending_timer: Callable[[str, str], str | None] | None = None) -> dict[str, Any]:
    """What the feed would have sent for the Story, with each wake marked as already run or not, sent when ``send`` is given."""
    automation = client.get_record("Automation", agent)
    if automation is None:
        raise CatchUpError("not_found", f"{agent} is not an agent on this site: procedures list shows the agents.")
    if automation.get("enabled") is False:
        raise CatchUpError("constraint_conflict", f"{agent} is switched off, so it would record a run of nothing to do for each wake. Switch it on first (procedures update-automation --id {agent} --enabled true).")
    requests = requests_for(agent, story, steps, index, site)
    if not requests:
        return {"agent": agent, "wakes": [], "note": why_nothing(agent, story, steps, index)}
    earliest = min((request["trigger"].get("at") or "" for request in requests), default="")
    recorded = {kept["wakeKey"] for row in RunLedger(client, tenant_id).runs_since(agent, earliest) if (kept := kept_wake(row)) is not None}
    answers = []
    for request in requests:
        ran = request["wakeKey"] in recorded
        waiting_until = None if ran else quiet_window_due_at(request, pending_timer)
        will_send = send is not None and not ran and waiting_until is None
        if will_send:
            send(request)
        answers.append(_summary(request, ran, will_send, waiting_until))
    return {"agent": agent, "wakes": answers}


def _client_of_tenant(tenant_id: str):
    from .graphql_authoring import create_authoring_client

    return create_authoring_client(tenant_id)[0]


def _timers_of_site(publication_id: str):
    import boto3

    from .follow_up_timers import FollowUpTimers

    session = boto3.session.Session()
    account = boto3.client("sts").get_caller_identity()["Account"]
    return FollowUpTimers.for_site(publication_id, account=account, region=session.region_name or os.environ.get("AWS_REGION", "us-east-1"))


def catch_up_command(argv: list[str], stdout: TextIO | None = None, client_factory=None, reader_factory=None, site_store_factory=None, sender_factory=None,
                     timers_factory=None, start_job: Callable[[str, str], dict[str, Any]] | None = None) -> int:
    """``start_job`` is how a caller with no AWS credentials sends: given the agent and the Story's lineage id it starts the job that works the wakes out again and sends them
    within the site's budget (``job_kinds/catch_up.py``). The answer then holds the plan as it stands now and the job's run."""
    from .images.handlers import error_envelope

    out = stdout or sys.stdout
    if argv in (["--help"], ["-h"]):
        out.write(USAGE + "\n")
        return 0

    def finish(envelope: dict, code: int) -> int:
        out.write(json.dumps(envelope, indent=2) + "\n")
        return code

    def refuse(message: str, code: str = "invalid_input", exit_code: int = ERROR_EXIT_CODE, **details) -> int:
        return finish(error_envelope("agents_catch_up", code, message, details=details), exit_code)

    values: dict[str, str] = {}
    send_requested = False
    rest = list(argv)
    while rest:
        word = rest.pop(0)
        if word == "--send":
            send_requested = True
        elif word in ("--agent", "--subject", "--monitor", "--publication") and rest:
            values[word] = rest.pop(0)
        else:
            return refuse(f"{word} is not a flag of procedures catch-up, or has no value.", path=word)
    missing = [name for name in ("--agent", "--subject", "--monitor", "--publication") if not values.get(name)]
    if missing:
        return refuse(f"Give {', '.join(missing)}.", path=missing[0])
    try:
        from .agent_definitions.cli import _site_store_for
        from .agent_listeners import ListenerIndex
        from .agent_wakes import wake_sender
        from .automations import monitoring_reader_from_environment
        from .story_checklist import read_steps
        from .story_links import resolve_story
        from .story_reference import parse_story_reference, resolve_story_reference

        reader = (reader_factory or monitoring_reader_from_environment)()
        router = reader.router_config(values["--monitor"]) if reader is not None else None
        publication = next((entry for entry in (router or {}).get("publications") or [] if entry.get("publicationId") == values["--publication"]), None)
        if publication is None:
            raise CatchUpError("not_found", f"The router publication {values['--monitor']}/{values['--publication']} is not there, so the site's settings are not known.")
        tenant_id = policy_location(publication).get("tenantId")
        if not tenant_id:
            raise CatchUpError("constraint_conflict", "The router publication names no tenant, so no change feed reads a listener index and there is nothing to catch up on.")
        client = (client_factory or _client_of_tenant)(tenant_id)
        endpoint = str(getattr(client, "endpoint", "") or "")
        if endpoint and publication.get("appsyncEndpoint") != endpoint:
            raise CatchUpError("constraint_conflict", "That router publication belongs to another site.")
        reference = parse_story_reference(values["--subject"])
        subject = resolve_story_reference(client, reference).lineage_id if reference is not None else values["--subject"]
        story = resolve_story(client, subject)
        site = feed.Site(publication_id=publication["publicationId"], appsync_endpoint=publication["appsyncEndpoint"], tenant_id=tenant_id,
                         site_bucket=policy_location(publication).get("siteBucket"), openai_key_parameter=publication.get("openaiKeyParameter"))
        index = ListenerIndex((site_store_factory or _site_store_for)(client), tenant_id).document()
        steps = read_steps(client, story.get("lineageId") or story["id"])
        result = catch_up(client=client, story=story, steps=steps, agent=values["--agent"], index=index, site=site,
                          send=(sender_factory or wake_sender)() if send_requested and start_job is None else None, tenant_id=tenant_id,
                          pending_timer=(timers_factory or _timers_of_site)(publication["publicationId"]).pending_due_at)
        if send_requested and start_job is not None and any(not (wake["alreadyRan"] or wake.get("waitingForQuietWindowUntil")) for wake in result["wakes"]):
            result = {**result, "job": start_job(values["--agent"], story.get("lineageId") or story["id"])}
    except CatchUpError as error:
        return refuse(error.message, error.code, error.exit_code)
    except ValueError as error:
        return refuse(str(error))
    action = "send" if send_requested else "dry-run"
    return finish({"ok": True, "op": "agents_catch_up", "result": {"action": action, **result}, "warnings": []}, 0)
