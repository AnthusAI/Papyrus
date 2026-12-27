"""Applying the agent definitions when a site deploys (``papyrus procedures apply-definitions``; slice D2, PPY-df3e74).

Git is the source of truth: the core definitions are the files in the wheel and a site's own are in its folder of definitions
(``papyrus-site-agents`` at the checkout root, or the folder ``--dir`` names). A deploy makes the site's backend agree with them, in this order and
with no write until every check has passed:

1. ``load`` reads and validates the core and site definitions exactly as ``papyrus procedures validate-definitions`` does, and refuses the whole set when any is invalid.
2. ``plan`` checks each definition against the site: its procedure is registered (a core kind or one the site lists), and the automation it lands on
   is the agent's own. It reads the site and writes nothing.
3. ``apply_release`` then writes, definition by definition, in a form that is safe to run again after a part-way failure.

Each definition is the registered copy on an Automation record named for the definition (``registered.register``: the same digest writes nothing, a
changed digest writes the next version). A definition with no record gets one, created disabled with the definition's procedure and nothing else a
person would set. A definition that is gone from Git is retired on its record: the record is disabled and marked ``definitionRetiredAt``, it names no
schedule (``registered_schedules``), and its registered copy and version stay as its history. A definition that comes back clears the mark.

A definition that says its work is free is also approved as free on its record (``agent_policy/free_work.py``), because a definition in Git went through review. A
site whose API does not take the approval (a person who is not an admin ran this, or the backend is older) keeps the rest of the release, and the entry says
``freeWork: not approved``: the agent's runs count as paid until an admin approves it.

What this module never does: write the agent policy document (it does not import it), so a deploy cannot set a rung, a pause or a budget and a new agent
arrives at the rung ``off``; adopt an automation onto a responsibility (adoption is an admin's, ``papyrus procedures adopt``); or switch an
automation on. Where adopting and applying meet, applying registers the definition on the record and adopting names the responsibility the record fills;
``register`` refuses a record adopted as another responsibility than the definition's own.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Any

from ..graphql_authoring import AUTOMATION_FIELDS
from ..automations import AutomationError, build_record, read_record, refuse_a_row_the_site_deploy_would_not_list, stored_payload
from ..procedure_deploy import ProcedureDeployError, load_site_registry
from ..procedure_registry import registered_kinds
from . import definition as agent_definition
from .definition import Definition
from .registered import digest, register
from ..agent_policy import free_work

SITE_FOLDER = "papyrus-site-agents"
ACTOR = "release"
STATUS_WORDS = {"new": "is missing", "changed": "differs from Git", "revived": "is retired but is in Git", "retired": "is gone from Git and not yet retired"}


class ReleaseError(ValueError):
    """A definition, or the site, is not in a state the deploy may apply. Raised before anything is written."""


class ReleaseDriftError(ReleaseError):
    pass


@dataclass(frozen=True)
class Entry:
    definition_id: str
    status: str                 # new | changed | unchanged | revived | retired
    version: int | None
    digest: str | None
    revive: bool = False        # a changed definition whose record was retired also clears the mark
    applied: bool = False
    free_work: str | None = None       # a definition whose work is free: approved | not approved | unchanged
    automation_id: str | None = None   # the record it lands on: the one named for the definition, or the automation a person adopted onto its responsibility

    @property
    def target(self) -> str:
        return self.automation_id or self.definition_id

    def as_dict(self) -> dict[str, Any]:
        return {"definitionId": self.definition_id, "automationId": self.target, "status": self.status, "version": self.version,
                "digest": self.digest, "applied": self.applied, **({"freeWork": self.free_work} if self.free_work else {})}


def load(site_directory: Path | None, core_directory: Path = agent_definition.CORE_DIRECTORY) -> list[Definition]:
    """The effective definitions, valid whole or refused whole; the same check as ``papyrus procedures validate-definitions``."""
    loaded = agent_definition.load_sets(site_directory or core_directory, core_directory)
    if loaded.problems:
        raise ReleaseError("The agent definitions are refused; fix them first (papyrus procedures validate-definitions). Nothing was written.\n"
                           + "\n".join(f"  {problem.definition} {problem.line}: {problem.message}" for problem in loaded.problems))
    return loaded.definitions


def known_procedures(site_registry: Path | None = None) -> set[str]:
    """The procedure kinds a definition may name: every core kind and each kind the site lists in its procedure registry."""
    kinds = set(registered_kinds())
    if site_registry is not None:
        try:
            kinds |= set(load_site_registry(site_registry)["procedures"])
        except ProcedureDeployError as error:
            raise ReleaseError(str(error)) from error
    return kinds


def _trigger(definition: Definition) -> dict[str, Any]:
    """The record's trigger kind says what wakes the agent; the registered definition holds the schedule and the changes."""
    return {"kind": "schedule" if "schedule" in definition.data["wakes"] else "event", "config": {}}


def plan(client, definitions: list[Definition], procedures: set[str]) -> tuple[list[Entry], list[dict[str, Any]]]:
    """What each definition needs on this site, and the records to retire. Reads only; raises one ``ReleaseError`` naming every problem."""
    # The site's automations through the Automation tenantId index (one Query, as Today reads them): the ones whose definition left Git are not named
    # by any file, so the index is the only way to find them. An untenanted site's rows carry no tenantId, so its client reads the (small) Automation
    # table in one named sweep instead (graphql_authoring._list_untenanted_rows).
    rows = {row["id"]: row for row in client.list_tenant_rows("Automation", AUTOMATION_FIELDS)}
    entries: list[Entry] = []
    problems: list[str] = []
    for item in definitions:
        procedure = item.data["procedure"]
        if procedure not in procedures:
            problems.append(f"{item.id}: the procedure {procedure} is not registered. Register it first (a core procedure, or one the site lists in papyrus-site-procedures.json).")
            continue
        named = item.data.get("automation")
        if named:
            row = rows.get(named)
            if row is None:
                problems.append(f"{item.id}: it is registered onto the automation {named}, which the site does not have. A definition that names its automation never creates one.")
                continue
            drift = _trigger_disagreement(item, read_record(row))
            if drift:
                problems.append(f"{item.id}: {drift}")
                continue
        else:
            row = rows.get(item.id)
        if row is None:
            adopted = _adopted_onto(rows, item)
            if len(adopted) > 1:
                problems.append(f"{item.id}: the automations {', '.join(sorted(adopted))} are all adopted as {item.responsibility}; a definition lands on one. "
                                "Keep one adopted automation for the responsibility.")
                continue
            if adopted:
                row = rows[adopted[0]]
        if row is None:
            if client.get_record("Automation", item.id) is not None:   # a point read: the row exists, so the tenantId index does not list it
                if getattr(client, "tenant_id", None):
                    problems.append(f"{item.id}: the automation {item.id} exists but carries no tenantId, so this site's tenantId index does not list it, and creating it again would fail. "
                                    f"Stamp it first: papyrus content backfill-tenant-id --tenant {client.tenant_id} --models Automation (a dry run unless --apply).")
                else:
                    problems.append(f"{item.id}: the automation {item.id} exists but carries a tenantId, and this site has no tenant: its deploy lists only rows with none, so it does not list it, "
                                    "and creating it again would fail. Do not stamp anything and do not delete the row: it keeps its settings, schedule and history. Clear only its tenantId: "
                                    f"papyrus system content clear-tenant-id --model Automation --ids {item.id} (a dry run unless --apply).")
                continue
            entries.append(Entry(item.id, "new", 1, digest(item.data)))
            continue
        existing = read_record(row)
        if named and existing.get("procedureKey") != procedure:
            problems.append(f"{item.id}: the automation {named} runs the procedure {existing.get('procedureKey')}, not {procedure}. Name the automation that runs {procedure}.")
            continue
        if row["id"] == item.id and not named and existing.get("definitionId") is None and existing.get("procedureKey") != procedure:
            problems.append(f"{item.id}: the automation {item.id} runs the procedure {existing.get('procedureKey')}, not {procedure}; it is not an agent the deploy created. "
                            "Rename the definition or the automation.")
            continue
        try:
            result = register(client, row["id"], item, actor=ACTOR, apply=False)
        except AutomationError as error:
            problems.append(f"{item.id}: {error}")
            continue
        revive = existing.get("definitionRetiredAt") is not None
        status = "changed" if result["action"] != "unchanged" else ("revived" if revive else "unchanged")
        entries.append(Entry(item.id, status, result["version"], result["digest"], revive=revive, automation_id=None if row["id"] == item.id else row["id"]))
    current = {item.id for item in definitions}
    retiring = [row for row in rows.values() if row.get("definitionId") and row["definitionId"] not in current and not row.get("definitionRetiredAt")]
    if problems:
        raise ReleaseError("The agent definitions cannot be applied. Nothing was written.\n" + "\n".join(f"  {problem}" for problem in problems))
    entries += [Entry(row["id"], "retired", row.get("definitionVersion"), row.get("definitionDigest")) for row in retiring]
    return entries, retiring


def apply_release(client, definitions: list[Definition], procedures: set[str], *, apply: bool, now: str | None = None) -> list[dict[str, Any]]:
    """Make the site agree with the definitions. ``apply`` False reads and says what would change. Each step can be run again."""
    entries, retiring = plan(client, definitions, procedures)
    if not apply:
        return [entry.as_dict() for entry in entries]
    if any(entry.status != "unchanged" for entry in entries) or retiring:
        try:
            refuse_a_row_the_site_deploy_would_not_list(client)
        except AutomationError as error:
            raise ReleaseError(str(error)) from error
    by_id = {item.id: item for item in definitions}
    results: list[Entry] = []
    for entry in entries:
        if entry.status == "retired":
            continue
        item = by_id[entry.definition_id]
        if entry.status == "new":
            record = build_record({"id": item.id, "title": item.id, "enabled": False, "trigger": _trigger(item), "procedureKey": item.data["procedure"]},
                                  actor=ACTOR, now=now)
            client.create_record("Automation", stored_payload(record))
        if entry.status in ("new", "changed"):
            register(client, entry.target, item, actor=ACTOR, apply=True, now=now)
        if entry.revive:
            _mark(client, entry.target, retired=False, now=now)
        results.append(replace(entry, applied=entry.status != "unchanged", free_work=_approve_free_work(client, entry.target, item)))
    for row in retiring:
        _mark(client, row["id"], retired=True, now=now)
        results.append(Entry(row["id"], "retired", row.get("definitionVersion"), row.get("definitionDigest"), applied=True))
    return [entry.as_dict() for entry in results]


def _approve_free_work(client, automation_id: str, item: Definition) -> str | None:
    """Approve what Git holds, not what the record holds: a record changed since does not match the approval, and its runs count as paid."""
    if item.data.get("paid") is not False:
        return None
    try:
        return free_work.approve_definition(client, automation_id, procedure=item.data["procedure"], definition=item.data)
    except Exception:   # the definitions are applied; an approval the site does not take leaves this agent's runs counted as paid, and the entry says so
        return "not approved"


def _mark(client, automation_id: str, *, retired: bool, now: str | None) -> None:
    """Set or clear the retired mark. Retiring also disables the record; reviving does not switch it back on."""
    now = now or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    existing = read_record(client.get_record("Automation", automation_id))
    fields: dict[str, Any] = {"id": automation_id}
    if retired:
        fields.update(enabled=False, definitionRetiredAt=now)
    payload = stored_payload(build_record(fields, existing=existing, actor=ACTOR, now=now))
    if not retired:
        payload["definitionRetiredAt"] = None   # an explicit null clears the field; a missing one would leave it
    client.update_record("Automation", payload)


def _trigger_disagreement(item: Definition, record: dict[str, Any]) -> str | None:
    """Why the automation's own trigger is not what the definition's wakes say, or None. A monitor or a stage in the wakes is a declaration about the trigger the
    automation already has; it is checked here and never read by the listener index, so it cannot start a second run."""
    wakes, trigger = item.data["wakes"], record.get("trigger") or {}
    config = trigger.get("config") or {}
    if "monitor" in wakes and not (trigger.get("kind") == "monitor" and config.get("monitorId") == wakes["monitor"]["id"]):
        return f"its wakes say the monitor {wakes['monitor']['id']} starts it, but the automation {record['id']} has the trigger {trigger.get('kind')} {config.get('monitorId') or ''}".rstrip()
    if "stage" in wakes:
        stage = wakes["stage"]
        if not (trigger.get("kind") == "event" and config.get("event") == "story.stage_entered" and config.get("onStage") == stage["on"] and config.get("nextStage") == stage.get("next")):
            return (f"its wakes say entering {stage['on']} starts it and moves the story to {stage.get('next')}, but the automation {record['id']} has the trigger "
                    f"{config.get('event')} on {config.get('onStage')} then {config.get('nextStage')}")
    return None


def _adopted_onto(rows: dict[str, dict[str, Any]], item: Definition) -> list[str]:
    """The automations a person adopted onto the definition's responsibility that carry no other definition: an automation that ran before the
    definitions existed (a site's translation automation, ``<site>.story-localize``) is where its definition lands, instead of a second record."""
    found = []
    for row_id, row in rows.items():
        existing = read_record(row)
        if existing.get("responsibility") == item.responsibility and existing.get("definitionId") in (None, item.id):
            found.append(row_id)
    return found


def registered_automation_ids(rows: Iterable[dict[str, Any]], definitions: list[Definition]) -> tuple[dict[str, str], list[str]]:
    """The id of the Automation each definition is registered onto, by definition id, read from the site's records, and the definitions no live automation carries yet.
    The listener index lists the first and warns about the second: one definition that is not registered must not silence the site's other agents."""
    carrying = {row["definitionId"]: row["id"] for row in rows if row.get("definitionId") and not row.get("definitionRetiredAt")}
    return ({item.id: carrying[item.id] for item in definitions if item.id in carrying}, sorted(item.id for item in definitions if item.id not in carrying))


def check_drift(client, definitions: list[Definition], procedures: set[str]) -> list[dict[str, Any]]:
    entries, _ = plan(client, definitions, procedures)
    drifted = [entry for entry in entries if entry.status != "unchanged"]
    if drifted:
        raise ReleaseDriftError("The registered agent definitions differ from Git: "
                                + "; ".join(f"{entry.definition_id} {STATUS_WORDS[entry.status]}" for entry in drifted)
                                + ". The deploy applies them (papyrus procedures apply-definitions).")
    return [entry.as_dict() for entry in entries]


def registered_schedules(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The schedule of each live registered definition, by automation id: what the schedule trigger (PPY-2a53cd) keeps an entry for.
    A retired definition names none, whatever its registered copy says."""
    found: dict[str, dict[str, Any]] = {}
    for row in rows:
        record = read_record(row)
        schedule = ((record.get("definition") or {}).get("wakes") or {}).get("schedule")
        if schedule and not record.get("definitionRetiredAt"):
            found[record["id"]] = schedule
    return found
