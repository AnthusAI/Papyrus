"""Automation records: a named, bound "when X happens, run procedure Y" (PPY-9ff95b).

An Automation is a record in a site's own backend. A monitor automation *mirrors* the `procedureTriggers` entry
that the monitoring router reads from `CONFIG#router` (`docs/monitoring-cloud.md`, `docs/procedure-runner.md`),
and the router's entry stays authoritative: it is what starts a run. Since step 2 (PPY-112007) the router also
reads the record before it starts one (`automation_gate.py`): `enabled` and the limits are real, the cost of a run
is recorded and shown, and "Run now" starts a run by hand (`run_now`, from the CLI and the console).

Run history joins two sources the site backend alone cannot see together:

* the `TRIGGER#<publication>#<procedureKey>#<sourceId>` rows in the monitoring table (`MONITOR#<monitorId>`),
  which say what started, for which item, and how it ended; and
* the `ProcedureRun` records in the site backend, which hold timing, and the run's stored body (run_bodies.py) which holds its error and the procedure's output
  (the story it created is `output.story`).

Both readers are injected, so the CLI (operator credentials), the console's Lambda (its own IAM role) and the
tests share one implementation. Nothing here writes to the monitoring table.
"""
from __future__ import annotations

import json
import os
import re
import string
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Mapping

from .automation_gate import (
    MANUAL_PREFIX, SERIAL_SCOPES, decide, limits_of, manual_prefix, query_prefix, trigger_prefix)
from .policy_location import policy_location
from . import agent_wakes, run_attention, run_bodies, wake_keys
from . import site_origin as public_origin
from .run_outcomes import outcome_shown
from .story_triggers import MAX_HOPS, STAGE_ENTERED, STAGE_ROW_PREFIX, is_stage_trigger, stage_prefix
from .monitoring_router import (
    PROCEDURE_INPUT_NAME,
    PROCEDURE_KEY,
    PUBLICATION_ID,
    TRIGGER_PLACEHOLDERS,
)

KINDS = ("monitor", "schedule", "event", "manual")
ACTIVE_KINDS = frozenset({"monitor", "schedule"})   # a schedule automation is started by the schedule trigger (agent_definitions/schedules.py)
AUTOMATION_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
MONITOR_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
ENABLED_NOTE = "the router starts nothing for a disabled automation"
SCHEDULE_ENABLED_NOTE = "a disabled automation has no schedule entry, so nothing wakes it"
LIMITS_NOTE = "the timeout and the number at a time (when set) are enforced when a run starts"
RETIRED_LIMITS = ("budgetUsdPerRun",)   # the per-run budget is the owner's, in the agent policy (agents.<responsibility>.budgetUsdPerRun), and only flags (PPY-eef85d)
RETIRED_BUDGET_REFUSAL = ("limits.budgetUsdPerRun is no longer an automation limit: an agent's budget per run is the owner's, in the agent policy. "
                          "An admin sets it with papyrus procedures set-budget --agent RESPONSIBILITY --per-run USD; a run over it raises one flag and is never stopped.")
COST_NOTE = "not recorded for this run"
OUTSIDE_FETCH = 25
SIDE_BY_SIDE = 8   # reads at a time in a history: the client keeps a connection for each thread
RUN_COST_FIELDS = "usage costUsd outcome outcomeReason"
NOT_SUPPORTED = "not yet supported"
ROUTER_CONFIG_SK = "CONFIG#router"
REGISTERED_FIELDS = ("definitionId", "definitionVersion", "definitionDigest", "definition", "definitionRetiredAt")   # the registered copy of an agent definition (agent_definitions/registered.py)
DEFAULT_LIMITS = {"timeoutSeconds": 840}   # no maxConcurrent: no limit on how many run at once, as before slice 2
MAX_TIMEOUT_SECONDS = 840          # the runner Lambda's 15 minutes less its recording margin
MAX_TRIGGER_PAGES = 5
DEFAULT_RUN_LIMIT = 10
MAX_RUN_LIMIT = 50
MAX_TEXT = 500


class AutomationError(ValueError):
    """A request the record rules refuse; the message is safe to show an editor."""


class AutomationDeferred(AutomationError):
    """The automation is at its limit of runs at a time: the start is not wrong, it has to wait for room (the router defers such a start and retries it)."""


# --- the record -------------------------------------------------------------------------------------


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse(value: Any, default: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default
    return default if value is None else value


def _text(value: Any, label: str, *, required: bool = False, limit: int = MAX_TEXT) -> str | None:
    cleaned = str(value).strip() if value is not None and value is not True else ""
    if not cleaned:
        if required:
            raise AutomationError(f"{label} is required.")
        return None
    if len(cleaned) > limit:
        raise AutomationError(f"{label} is longer than {limit} characters.")
    return cleaned


def _boolean(value: Any, label: str) -> bool:
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise AutomationError(f"{label} must be true or false.")


def validate_trigger(trigger: Any) -> dict[str, Any]:
    if not isinstance(trigger, dict):
        raise AutomationError("trigger must be an object with a kind and a config.")
    kind = str(trigger.get("kind") or "")
    if kind not in KINDS:
        raise AutomationError(f"trigger kind must be one of {', '.join(KINDS)}.")
    config = trigger.get("config") or {}
    if not isinstance(config, dict):
        raise AutomationError("trigger config must be an object.")
    if kind == "monitor":
        monitor_id, publication_id = str(config.get("monitorId") or ""), str(config.get("publicationId") or "")
        if not MONITOR_ID.match(monitor_id):
            raise AutomationError("a monitor trigger needs config.monitorId (for example ttab).")
        if not PUBLICATION_ID.match(publication_id):
            raise AutomationError("a monitor trigger needs config.publicationId, the router publication it delivers to.")
        config = {"monitorId": monitor_id, "publicationId": publication_id}
    if kind == "schedule":
        # What wakes the agent (its cron and zone) is in its registered definition, not here. The config only names the router publication that
        # gives each tick the site's endpoint, model key and policy location; a record not yet linked has none.
        monitor_id, publication_id = str(config.get("monitorId") or ""), str(config.get("publicationId") or "")
        if monitor_id or publication_id:
            if not MONITOR_ID.match(monitor_id) or not PUBLICATION_ID.match(publication_id):
                raise AutomationError("a schedule trigger names its router publication with both config.monitorId (for example ttab) and config.publicationId, or neither.")
            config = {"monitorId": monitor_id, "publicationId": publication_id}
        else:
            config = {}
    if kind == "event" and config.get("event") == STAGE_ENTERED:
        from .content_item_lifecycle import CONTENT_ITEM_STAGES

        monitor_id, publication_id, stage = (str(config.get(key) or "") for key in ("monitorId", "publicationId", "onStage"))
        if stage not in CONTENT_ITEM_STAGES:
            raise AutomationError(f"a story-stage trigger needs config.onStage, one of {', '.join(CONTENT_ITEM_STAGES)}.")
        next_stage = config.get("nextStage")
        if next_stage is not None and (next_stage not in CONTENT_ITEM_STAGES or next_stage == stage):
            raise AutomationError(f"config.nextStage must be a different stage, one of {', '.join(CONTENT_ITEM_STAGES)}.")
        if not MONITOR_ID.match(monitor_id) or not PUBLICATION_ID.match(publication_id):
            raise AutomationError("a story-stage trigger needs config.monitorId and config.publicationId: the monitor partition "
                                  "that holds its run rows and the router publication that supplies the endpoint and model key.")
        config = {"event": STAGE_ENTERED, "onStage": stage, "monitorId": monitor_id, "publicationId": publication_id}
        if next_stage:
            config["nextStage"] = next_stage
    return {"kind": kind, "config": config}


def validate_input_template(template: Any, trigger: dict[str, Any]) -> dict[str, str]:
    if template is None:
        return {}
    if not isinstance(template, dict):
        raise AutomationError("inputTemplate must be an object of name to template text.")
    cleaned: dict[str, str] = {}
    for name, value in template.items():
        if not PROCEDURE_INPUT_NAME.match(str(name)):
            raise AutomationError(f"inputTemplate name {name!r} is not a valid procedure input name.")
        text = str(value)
        if is_stage_trigger(trigger) and "{" in text:
            raise AutomationError(f"inputTemplate {name}: a story-stage automation's input is static; the engine adds story, version, "
                                  "versionNumber, stage, runKey, automationId and hop.")
        if trigger["kind"] == "schedule" and "{" in text:
            raise AutomationError(f"inputTemplate {name}: a schedule automation's input is static: a tick carries no item to fill a placeholder from.")
        if trigger["kind"] == "monitor":
            used = {field for _, field, _, _ in string.Formatter().parse(text) if field is not None}
            unknown = sorted(used - TRIGGER_PLACEHOLDERS)
            if unknown:
                raise AutomationError(
                    f"inputTemplate {name} uses unknown placeholder(s) {', '.join(unknown)}; "
                    f"available: {', '.join(sorted(TRIGGER_PLACEHOLDERS))}.")
        cleaned[str(name)] = text
    return cleaned


def validate_limits(limits: Any) -> dict[str, Any]:
    if limits is None:
        return dict(DEFAULT_LIMITS)
    if not isinstance(limits, dict):
        raise AutomationError("limits must be an object.")
    if any(key in limits for key in RETIRED_LIMITS):
        raise AutomationError(RETIRED_BUDGET_REFUSAL)
    unknown = sorted(set(limits) - {"timeoutSeconds", "maxConcurrent", "maxHops", "serialBy"})
    if unknown:
        raise AutomationError(f"unknown limit(s): {', '.join(unknown)}.")
    merged = {**DEFAULT_LIMITS, **{key: value for key, value in limits.items() if value is not None}}
    if "serialBy" in merged and merged["serialBy"] not in SERIAL_SCOPES:
        raise AutomationError("limits.serialBy must be subject (one run at a time for each Story or Reference) or agent (one run at a time for the whole automation).")
    for key, low, high in (("timeoutSeconds", 1, MAX_TIMEOUT_SECONDS), ("maxConcurrent", 1, 100), ("maxHops", 1, MAX_HOPS)):
        if key not in merged:
            continue
        value = merged[key]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise AutomationError(f"limits.{key} must be a whole number from {low} to {high}.")
    return merged


def without_retired_limits(limits: Any) -> Any:
    """A stored record's limits without the retired per-run budget, so a record written before it moved to the agent policy can still be changed."""
    parsed = _parse(limits, limits)
    return {key: value for key, value in parsed.items() if key not in RETIRED_LIMITS} if isinstance(parsed, dict) else limits


def build_record(fields: dict[str, Any], *, existing: dict[str, Any] | None = None, actor: str, now: str | None = None) -> dict[str, Any]:
    """The validated record to store. `fields` holds only what the caller set; `existing` (an update) supplies the rest."""
    now = now or _now()
    base = existing or {}
    record_id = _text(fields.get("id", base.get("id")), "id", required=True, limit=128)
    if not AUTOMATION_ID.match(record_id):
        raise AutomationError("id must be lowercase letters, digits, dots, dashes or underscores.")
    trigger = validate_trigger(fields.get("trigger", base.get("trigger")))
    procedure_key = _text(fields.get("procedureKey", base.get("procedureKey")), "procedureKey", required=True, limit=128)
    if not PROCEDURE_KEY.match(procedure_key):
        raise AutomationError("procedureKey must be lowercase letters, digits, dots, dashes or underscores.")
    record = {
        "id": record_id,
        "title": _text(fields.get("title", base.get("title")), "title", required=True, limit=200),
        "description": _text(fields.get("description", base.get("description")), "description"),
        "enabled": _boolean(fields.get("enabled", base.get("enabled", True)), "enabled"),
        "trigger": trigger,
        "procedureKey": procedure_key,
        "inputTemplate": validate_input_template(fields.get("inputTemplate", base.get("inputTemplate")), trigger),
        "limits": validate_limits(fields["limits"] if "limits" in fields else without_retired_limits(base.get("limits"))),
        "updatedBy": actor,
        "updatedAt": now,
    }
    responsibility = fields.get("responsibility", base.get("responsibility"))
    if responsibility:   # only ever set by an adoption (automation_adoption.py); never inferred from the procedure or the trigger
        record["responsibility"] = _text(responsibility, "responsibility", limit=64)
    for key in REGISTERED_FIELDS:   # the registered copy of an agent definition (agent_definitions/registered.py); set only by registering, carried through every other change
        if fields.get(key, base.get(key)) is not None:
            record[key] = fields.get(key, base.get(key))
    if existing:
        record["createdBy"], record["createdAt"] = base.get("createdBy"), base.get("createdAt")
    else:
        record["createdBy"], record["createdAt"] = actor, now
    return record


def stored_payload(record: dict[str, Any]) -> dict[str, Any]:
    """The GraphQL input for a record: JSON fields travel as strings."""
    payload = {key: record.get(key) for key in ("id", "title", "description", "enabled", "procedureKey",
                                                 "createdBy", "createdAt", "updatedBy", "updatedAt")}
    for key in ("trigger", "inputTemplate", "limits"):
        payload[key] = json.dumps(record[key])
    if record.get("responsibility"):   # only sent once adopted, so a site backend that has not got the field is not asked for it
        payload["responsibility"] = record["responsibility"]
    for key in REGISTERED_FIELDS:      # likewise only once a definition is registered
        if record.get(key) is not None:
            payload[key] = json.dumps(record[key]) if key == "definition" else record[key]
    return payload


def registered_schedule(row: dict[str, Any]) -> dict[str, str] | None:
    """The schedule (cron and time zone) the registered definition names, or None. A retired definition names none."""
    if row.get("definitionRetiredAt"):
        return None
    schedule = ((_parse(row.get("definition"), None) or {}).get("wakes") or {}).get("schedule")
    return {"cron": schedule["cron"], "timeZone": schedule["timeZone"]} if schedule else None


def wakes_on_changes(row: dict[str, Any]) -> bool:
    """True when the registered definition names changes it listens for (``wakes.changes``). The change feeds wake it through the listener index and the wake
    queue, so the runner runs it whatever its trigger kind says; a retired definition listens for nothing."""
    if row.get("definitionRetiredAt"):
        return False
    return bool(((_parse(row.get("definition"), None) or {}).get("wakes") or {}).get("changes"))


def read_record(row: dict[str, Any]) -> dict[str, Any]:
    """A stored row as the record the CLI and console show, with what is and is not live said in words."""
    trigger = _parse(row.get("trigger"), {})
    kind = str(trigger.get("kind") or "")
    on_changes = wakes_on_changes(row)
    supported = kind in ACTIVE_KINDS or is_stage_trigger(trigger) or on_changes
    return {
        "id": row.get("id"), "title": row.get("title"), "description": row.get("description"),
        "enabled": row.get("enabled") is not False,
        "enabledNote": SCHEDULE_ENABLED_NOTE if kind == "schedule" else ENABLED_NOTE,
        "trigger": {"kind": kind, "config": trigger.get("config") or {}},
        "schedule": registered_schedule(row) if kind == "schedule" else None,
        "onStage": (trigger.get("config") or {}).get("onStage") if is_stage_trigger(trigger) else None,
        "nextStage": (trigger.get("config") or {}).get("nextStage") if is_stage_trigger(trigger) else None,
        "maxHops": _parse(row.get("limits"), {}).get("maxHops") if is_stage_trigger(trigger) else None,
        "supported": supported,
        "supportNote": None if supported else NOT_SUPPORTED,
        "procedureKey": row.get("procedureKey"),
        "responsibility": row.get("responsibility") or registered_responsibility(row),
        "adopted": bool(row.get("responsibility")),
        "definitionId": row.get("definitionId"), "definitionVersion": row.get("definitionVersion"), "definitionDigest": row.get("definitionDigest"), "definitionRetiredAt": row.get("definitionRetiredAt"),
        "definition": _parse(row.get("definition"), None),
        "inputTemplate": _parse(row.get("inputTemplate"), {}),
        "limits": without_retired_limits(_parse(row.get("limits"), dict(DEFAULT_LIMITS))),
        "limitsNote": LIMITS_NOTE,
        "runNow": run_now_availability({"enabled": row.get("enabled") is not False, "kind": kind, "stageTrigger": is_stage_trigger(trigger), "onChanges": on_changes,
                                        "linked": bool((trigger.get("config") or {}).get("monitorId") and (trigger.get("config") or {}).get("publicationId")),
                                        "scheduled": bool(registered_schedule(row)), "template": _parse(row.get("inputTemplate"), {})}),
        "createdBy": row.get("createdBy"), "createdAt": row.get("createdAt"),
        "updatedBy": row.get("updatedBy"), "updatedAt": row.get("updatedAt"),
    }


def registered_responsibility(row: dict[str, Any]) -> str | None:
    """The agent-policy name of an automation the deploy registered from an agent definition (``agents apply``), which never adopts it: the definition's
    responsibility, so the console offers its rung and pause like an adopted one. None for a retired definition or a row with none."""
    if row.get("definitionRetiredAt"):
        return None
    definition = _parse(row.get("definition"), None)
    value = definition.get("responsibility") if isinstance(definition, dict) else None
    return value if isinstance(value, str) and value.strip() else None


def run_now_availability(info: dict[str, Any]) -> dict[str, Any]:
    """Whether Run now is offered, and whether the person must give the input (the template names item placeholders)."""
    template = info["template"] if isinstance(info["template"], dict) else {}
    placeholders = sorted({field for text in template.values() for _, field, _, _ in string.Formatter().parse(str(text)) if field})
    if info.get("stageTrigger"):
        return {"available": False, "reason": "starts when a story enters its stage, not by hand", "needsInput": False, "inputNames": []}
    if info.get("onChanges") and info["kind"] not in ACTIVE_KINDS:
        return {"available": False, "reason": "starts when a change it listens for happens, not by hand", "needsInput": False, "inputNames": []}
    if info["kind"] not in ACTIVE_KINDS:
        return {"available": False, "reason": NOT_SUPPORTED, "needsInput": False, "inputNames": []}
    if not info["enabled"]:
        return {"available": False, "reason": "disabled", "needsInput": False, "inputNames": []}
    if info["kind"] == "schedule" and not info.get("linked") and not info.get("scheduled"):
        return {"available": False, "reason": "not linked to a router publication", "needsInput": False, "inputNames": []}
    return {"available": True, "reason": None, "needsInput": bool(placeholders), "inputNames": sorted(template)}


def refuse_a_row_the_site_deploy_would_not_list(client) -> None:
    from .site_tenancy import SiteTenancyMismatch, refuse_a_write_that_disagrees_with_the_site

    try:
        refuse_a_write_that_disagrees_with_the_site(client)
    except SiteTenancyMismatch as error:
        raise AutomationError(str(error)) from error


def create_automation(client, fields: dict[str, Any], *, actor: str, now: str | None = None) -> dict[str, Any]:
    record = build_record(fields, actor=actor, now=now)
    if client.get_record("Automation", record["id"]):
        raise AutomationError(f"automation {record['id']} already exists; use update.")
    refuse_a_row_the_site_deploy_would_not_list(client)
    client.create_record("Automation", stored_payload(record))
    return read_record(stored_payload(record))


def update_automation(client, record_id: str, fields: dict[str, Any], *, actor: str, now: str | None = None) -> dict[str, Any]:
    row = client.get_record("Automation", record_id)
    if not row:
        raise AutomationError(f"automation {record_id} does not exist.")
    existing = read_record(row)
    if fields.get("id") not in (None, record_id):
        raise AutomationError("an automation's id cannot change.")
    record = build_record({**fields, "id": record_id}, existing=existing, actor=actor, now=now)
    refuse_a_row_the_site_deploy_would_not_list(client)
    client.update_record("Automation", stored_payload(record))
    return read_record(stored_payload(record))


# --- the monitoring table (read only) ------------------------------------------------------------------


def _clean(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clean(item) for item in value]
    return value


class MonitoringReader:
    """GetItem and Query on the monitoring table, and nothing else."""

    def __init__(self, table):
        self.table = table

    def router_config(self, monitor_id: str) -> dict | None:
        item = self.table.get_item(Key={"pk": f"MONITOR#{monitor_id}", "sk": ROUTER_CONFIG_SK}).get("Item")
        return _clean(item) if item else None

    def trigger_rows(self, monitor_id: str, publication_id: str, procedure_key: str) -> list[dict]:
        return [_clean(item) for item in query_prefix(self.table, monitor_id, trigger_prefix(publication_id, procedure_key))]

    def rows_with_prefix(self, monitor_id: str, prefix: str) -> list[dict]:
        """Rows of the monitor's partition by sort-key prefix (the story-stage run rows)."""
        return [_clean(item) for item in query_prefix(self.table, monitor_id, prefix)]

    def manual_rows(self, monitor_id: str, automation_id: str) -> list[dict]:
        """The rows Run now wrote for this automation."""
        return [_clean(item) for item in query_prefix(self.table, monitor_id, manual_prefix(automation_id))]


class MonitoringWriter:
    """PutItem of a Run now row on the monitoring table, and nothing else."""

    def __init__(self, table):
        self.table = table

    def put(self, row: dict) -> None:
        self.table.put_item(Item=row)

    def claim(self, row: dict) -> bool:
        """Put the row only if its key is new. False when it exists already: someone else holds the claim."""
        try:
            self.table.put_item(Item=row, ConditionExpression="attribute_not_exists(pk) AND attribute_not_exists(sk)")
        except Exception as error:
            if getattr(error, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise
        return True


def monitoring_table_from_environment(env=None):
    """The monitoring table through the SSM parameter its stack writes (see monitoring_view). None when it is absent."""
    from .monitoring_view import default_store_factory

    store = default_store_factory(os.environ if env is None else env)()
    return store.table if store is not None else None


def monitoring_reader_from_environment(env=None) -> MonitoringReader | None:
    table = monitoring_table_from_environment(env)
    return MonitoringReader(table) if table is not None else None


# --- the router link --------------------------------------------------------------------------------------


def schedule_link(automation: dict[str, Any]) -> dict[str, Any]:
    """What starts a schedule automation, in words: the time and zone its registered definition names. Reads only the record."""
    schedule = automation.get("schedule")
    if not schedule:
        return {"state": "schedule", "text": "Starts on a schedule, but its registered definition names none, so nothing wakes it."}
    publication = "" if automation["trigger"]["config"].get("publicationId") else " It names no router publication yet, so it has no schedule entry."
    return {"state": "schedule", "text": f"Starts on its schedule: {schedule['cron']} in {schedule['timeZone']}, from its definition.{publication}"}


def router_link(automation: dict[str, Any], router: dict | None) -> dict[str, Any]:
    """Whether the router's own `procedureTriggers` entry for this automation exists, and whether it agrees.

    The router config is the source; the record mirrors it. This only reads and compares."""
    if automation["trigger"]["kind"] == "schedule":
        return schedule_link(automation)
    if automation["trigger"]["kind"] != "monitor":
        return {"state": "not_applicable", "text": NOT_SUPPORTED}
    if router is None:
        return {"state": "router_not_found", "text": "The monitor has no router configuration."}
    config = automation["trigger"]["config"]
    publication = next((entry for entry in router.get("publications") or []
                        if entry.get("publicationId") == config.get("publicationId")), None)
    base = {"routerMode": router.get("mode"), "routerEnabled": router.get("enabled", True) is not False}
    if publication is None:
        return {**base, "state": "publication_not_in_router", "text": "The router does not deliver to this publication."}
    entry = next((trigger for trigger in publication.get("procedureTriggers") or []
                  if trigger.get("procedureKey") == automation["procedureKey"]), None)
    if entry is None:
        return {**base, "state": "trigger_not_found", "text": "The router has no procedure trigger for this procedure."}
    if (entry.get("input") or {}) != (automation.get("inputTemplate") or {}):
        return {**base, "state": "input_differs", "text": "The router's input template differs from this record.",
                "routerInput": entry.get("input") or {}}
    return {**base, "state": "linked", "text": "The router's trigger matches this record."}


# --- run history --------------------------------------------------------------------------------------------


def _seconds_between(start: str | None, end: str | None) -> float | None:
    try:
        first = datetime.fromisoformat(str(start).replace("Z", "+00:00"))
        last = datetime.fromisoformat(str(end).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return round((last - first).total_seconds(), 1) if last >= first else None


def _run_error(row: dict, run: dict | None) -> str | None:
    error = (run or {}).get("errorSummary")
    if not error:
        detail = _parse((run or {}).get("error"), None)
        error = detail.get("message") if isinstance(detail, dict) else None
    error = error or (run or {}).get("bodyMissing") or row.get("runError") or row.get("error")
    return str(error)[:MAX_TEXT] if error else None


def read_run(client, run_id: str) -> dict | None:
    """A ProcedureRun with its usage and cost. A backend that predates those fields refuses the longer query;
    the run is then read without them (its cost shows as not recorded)."""
    with_fields = getattr(client, "get_record_with_fields", None)
    run = None
    if with_fields is not None:
        try:
            run = with_fields("ProcedureRun", run_id, RUN_COST_FIELDS)
        except Exception:
            pass
    run = run or client.get_record("ProcedureRun", run_id)
    return run_bodies.with_body_or_note(client, run) if run else run


class Runs(dict):
    """The runs a history read, by id, and the ids whose read failed (shown on their row as unavailable)."""
    failed: set[str]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.failed = set()


BATCH_READS = ("get_many", "index_many", "create_model_attachment_downloads")


def require_batching(client) -> None:
    """A history reads its runs in batches (one request for many runs, never three round trips each); a client that cannot is refused plainly, never read one run at a time."""
    missing = [name for name in BATCH_READS if not callable(getattr(client, name, None))]
    if missing:
        raise AutomationError(f"this client cannot read runs in batches (it has no {', '.join(missing)}), and a run history is never read one run at a time.")


def download_slots(client, attachments: dict[str, list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    """The download slots of the runs' stored bodies in one batched request."""
    wanted = [found["id"] for rows in attachments.values() if (found := run_bodies.body_attachment(rows)) and found.get("storagePath")]
    return client.create_model_attachment_downloads(wanted) if wanted else {}


def list_attachments(client, owner_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """The stored-body attachments of many runs in one batched index read (25 runs to a request)."""
    return client.index_many(run_bodies.ATTACHMENTS_BY_OWNER_INDEX, owner_ids, limit=100) if owner_ids else {}


def with_bodies(client, runs: list[dict[str, Any]], attachments: dict[str, list[dict[str, Any]]], slots: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The runs with their stored bodies. A body is one file, and the files are read side by side: read in turn, ten of them were most of a history's time (PPY-52a02a)."""
    if not runs:
        return []
    with ThreadPoolExecutor(max_workers=min(SIDE_BY_SIDE, len(runs))) as pool:
        return list(pool.map(lambda run: run_bodies.with_body_or_note(client, run, attachments.get(run.get("id"), []), slots), runs))


def read_runs(client, run_ids: list[str]) -> Runs:
    """Each run's record with its usage, cost and stored body, for a history of many runs. The records are read 25 to a request and their attachments listed 25
    to a request, and the download slots made in one, so a history of ten runs is a few requests plus one file for each body, not three round trips for each run
    (an overview that read ten runs one by one ran past the Lambda's 25 seconds on distinctive-mark.com, 2026-12-12). A run the batch does not return has no record;
    a body that cannot be read is shown on its row."""
    require_batching(client)
    found = Runs()
    ids = [run_id for run_id in dict.fromkeys(run_ids) if run_id]
    if not ids:
        return found
    records = client.get_many("ProcedureRun", ids, RUN_COST_FIELDS)
    attachments = list_attachments(client, list(records))
    slots = download_slots(client, attachments)

    def body(run_id: str) -> dict[str, Any] | None:
        try:
            return run_bodies.with_body_or_note(client, records[run_id], attachments.get(run_id, []), slots)
        except Exception:   # a body that cannot be read is shown on its row; the rest of the history still reads
            return None

    recorded = [run_id for run_id in ids if run_id in records]
    if recorded:
        with ThreadPoolExecutor(max_workers=min(SIDE_BY_SIDE, len(recorded))) as pool:
            for run_id, run in zip(recorded, pool.map(body, recorded)):
                if run is None:
                    found.failed.add(run_id)
                else:
                    found[run_id] = run
    return found


def cost_fields(run: dict | None) -> dict[str, Any]:
    """The recorded cost of a run and what it was estimated from. An unusual cost, or one over the owner's per-run budget, is a flag (unusual_cost.py), not a mark here."""
    cost = (run or {}).get("costUsd")
    cost = float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None
    usage = _parse((run or {}).get("usage"), None)
    usage = usage if isinstance(usage, dict) and "calls" in usage else None   # a run with tools but no model call has no usage
    if cost is None and usage is None:
        note = COST_NOTE if run else "no run record, so no cost"
    elif cost is None:
        note = "model usage recorded, but no model in it has a price: " + ", ".join(usage.get("unpricedModels") or ["unknown"])
    elif usage is not None and usage.get("complete") is False:
        note = "estimated, partly: " + ", ".join(usage.get("unpricedModels") or ["a model"]) + " has no price"
    else:
        note = "estimated from the model usage reported by the run"
    return {"costUsd": cost, "costNote": note,
            "usage": None if usage is None else {key: usage.get(key) for key in
                                                 ("calls", "promptTokens", "completionTokens", "models", "complete", "unpricedModels")}}


def tools_used_of(run: dict | None) -> dict[str, int] | None:
    """Tool name -> calls, as the runner recorded it with the run's usage; None when the run recorded none."""
    usage = _parse((run or {}).get("usage"), None)
    tools = usage.get("toolsUsed") if isinstance(usage, dict) else None
    if not isinstance(tools, dict) or not tools:
        return None
    return {str(name): int(count) for name, count in tools.items() if isinstance(count, (int, float)) and not isinstance(count, bool)}


def run_entry(row: dict, run: dict | None, lookup_failed: bool = False) -> dict[str, Any]:
    """One trigger or Run now row joined with its ProcedureRun. The story is the procedure output's `story` (a lineage id)."""
    output = _parse((run or {}).get("output"), None)
    output = output if isinstance(output, dict) else {}
    started = (run or {}).get("startedAt") or row.get("startedAt") or row.get("createdAt")
    finished = (run or {}).get("finishedAt") or row.get("finishedAt")
    story = output.get("story")
    manual = str(row.get("sk") or "").startswith(MANUAL_PREFIX)
    stage = str(row.get("sk") or "").startswith(STAGE_ROW_PREFIX)
    story = story if isinstance(story, str) and story else row.get("storyId")
    return {
        "origin": "manual" if manual else ("stage" if stage else "monitor"),
        "stage": row.get("stage") if stage else None,
        "requestedBy": row.get("requestedBy"),
        "sourceId": row.get("sourceId"), "referenceId": row.get("referenceId"),
        "triggerStatus": row.get("status"), "runId": row.get("runId"),
        "status": (run or {}).get("runStatus") or row.get("status"),
        "outcome": ((run or {}) if run is not None else row).get("outcome") or None,
        "outcomeReason": ((run or {}) if run is not None else row).get("outcomeReason") or None,
        "outcomeShown": outcome_shown(run, row),
        "reason": row.get("reason"),
        "startedAt": started, "finishedAt": finished,
        "durationSeconds": _seconds_between((run or {}).get("startedAt"), (run or {}).get("finishedAt")),
        "error": _run_error(row, run),
        "runRecord": "found" if run else ("unavailable" if lookup_failed else ("missing" if row.get("runId") else "none")),
        "storyId": story if isinstance(story, str) and story else None,
        "storyExists": None,   # filled in by the history, which can look the story up
        "toolsUsed": tools_used_of(run),
        "storyVersionId": output.get("version_id") if isinstance(output.get("version_id"), str) else None,
        "storyTitle": output.get("title") if isinstance(output.get("title"), str) else None,
        **cost_fields(run),
    }


def outside_entry(run: dict) -> dict[str, Any]:
    """A ProcedureRun of the same procedure that no trigger row of this automation links to."""
    entry = run_entry({"runId": run.get("id"), "startedAt": run.get("startedAt") or run.get("requestedAt"),
                       "requestedBy": run.get("requestedBy")}, run, False)
    return {key: entry[key] for key in ("runId", "status", "outcome", "outcomeReason", "outcomeShown", "startedAt", "finishedAt",
                                        "durationSeconds", "error", "requestedBy", "storyId", "storyVersionId", "storyTitle", "costUsd", "costNote")}


def _row_time(row: dict) -> str:
    return str(row.get("startedAt") or row.get("createdAt") or "")


def outside_runs(automation: dict[str, Any], client, linked_ids: set[str], limit: int) -> dict[str, Any]:
    """The procedure's newest runs that this automation did not start: `Started outside this automation`. A run is this automation's when
    it is linked to it or names it."""
    fetch = getattr(client, "recent_procedure_runs", None)
    if fetch is None:
        return {"runs": [], "notice": None}
    try:
        rows = fetch(automation["procedureKey"], OUTSIDE_FETCH)
    except Exception:   # the rest of the history still reads
        return {"runs": [], "notice": "outside_unavailable"}
    # Only the runs that will be shown have their bodies read (a body is more round trips each), never all that were fetched and then cut.
    wanted = [run for run in rows if run.get("id") not in linked_ids and run.get("automationId") != automation["id"]][:limit]
    attachments = list_attachments(client, [run["id"] for run in wanted])
    slots = download_slots(client, attachments)
    return {"runs": [outside_entry(run) for run in with_bodies(client, wanted, attachments, slots)], "notice": None}


def mark_deleted_stories(client, runs: list[dict[str, Any]]) -> None:
    """Sets `storyExists` on each run that names a story: False when no version of that lineage remains (the story was deleted). The stories are looked up in
    one batched request."""
    stories = list(dict.fromkeys(run["storyId"] for run in runs if run.get("storyId")))
    known = {story: bool(rows) for story, rows in client.index_many("itemsByLineageAndVersion", stories).items()} if stories else {}
    for run in runs:
        if run.get("storyId"):
            run["storyExists"] = known.get(run["storyId"])


def runs_started_by_a_wake(automation: dict[str, Any], client, claimed_run_ids: set[str], limit: int) -> list[dict[str, Any]]:
    """The runs a person started with Run now: a wake on the queue with no monitoring row, found in the run index by the automation they name, as who asked and when.
    A read that fails raises, so the history can say it could not be loaded instead of showing no runs."""
    own = [run for run in client.agent_procedure_runs(automation["id"], limit) if run.get("id") not in claimed_run_ids]
    return [{**run_entry({"runId": run.get("id"), "startedAt": run.get("startedAt") or run.get("requestedAt"), "requestedBy": run.get("requestedBy")}, run, False), "origin": "manual"}
            for run in own]


def agent_history(automation: dict[str, Any], client, limit: int) -> dict[str, Any]:
    """A schedule, event or manual agent's runs are one query of the run index by its automation id, newest first (PPY-577310); the
    procedure's other recent runs are the ones started outside this agent.

    Nothing here reads the monitoring table: a schedule tick or an event is a wake on the queue, not a monitor's trigger row."""
    origin = automation["trigger"]["kind"]
    own = client.agent_procedure_runs(automation["id"], limit)
    require_batching(client)
    attachments = list_attachments(client, [run["id"] for run in own if run.get("id")])
    slots = download_slots(client, attachments)
    runs = [{**run_entry({"runId": run.get("id"), "startedAt": run.get("startedAt") or run.get("requestedAt"), "requestedBy": run.get("requestedBy")}, run, False),
             "origin": origin} for run in with_bodies(client, own, attachments, slots)]
    mark_deleted_stories(client, runs)
    outside = outside_runs(automation, client, {run.get("id") for run in own}, limit)
    return {"link": router_link(automation, None), "runs": runs, "lastRun": runs[0] if runs else None, "skippedAlreadyHadReference": 0,
            "notice": None, "outsideRuns": outside["runs"], "outsideNotice": outside["notice"]}


def automation_history(automation: dict[str, Any], *, reader: MonitoringReader | None, client, limit: int = DEFAULT_RUN_LIMIT,
                       site_endpoint: str | None = None) -> dict[str, Any]:
    """Router link, recent runs (newest first), the last run and the procedure's other runs for one automation.

    `site_endpoint` confines a site's console to its own publication's rows: the router must list the
    automation's publication with this site's endpoint, so a record that names another publication gets no
    history, however an editor wrote it."""
    limit = max(1, min(int(limit), MAX_RUN_LIMIT))
    empty = {"link": None, "runs": [], "lastRun": None, "skippedAlreadyHadReference": 0, "notice": None,
             "outsideRuns": [], "outsideNotice": None}
    stage_trigger = is_stage_trigger(automation["trigger"])
    if automation["trigger"]["kind"] != "monitor" and not stage_trigger:
        return agent_history(automation, client, limit)
    if reader is None:
        return {**empty, "notice": "monitoring_not_configured"}
    config = automation["trigger"]["config"]
    router = reader.router_config(config["monitorId"])
    link = router_link(automation, router)
    if site_endpoint is not None:
        publication = next((entry for entry in (router or {}).get("publications") or []
                            if entry.get("publicationId") == config.get("publicationId")), None)
        if publication is None:
            return {**empty, "link": link, "notice": "publication_not_routed"}
        if publication.get("appsyncEndpoint") != site_endpoint:
            return {**empty, "notice": "other_publication"}
    if stage_trigger:   # the runs a story entering the stage started: one claim row per story, stage and version
        rows = reader.rows_with_prefix(config["monitorId"], stage_prefix(automation["id"]))
    else:
        rows = reader.trigger_rows(config["monitorId"], config["publicationId"], automation["procedureKey"])
        rows += reader.manual_rows(config["monitorId"], automation["id"])
    skipped = sum(1 for row in rows if row.get("status") == "notTriggered")
    started = sorted((row for row in rows if row.get("status") != "notTriggered"), key=_row_time, reverse=True)[:limit]
    found = read_runs(client, [row["runId"] for row in started if row.get("runId")])
    runs = [run_entry(row, found.get(row.get("runId")), row.get("runId") in found.failed) for row in started]
    try:
        by_a_wake = runs_started_by_a_wake(automation, client, {row["runId"] for row in rows if row.get("runId")}, limit)
    except Exception:
        return {"link": link, "runs": runs, "lastRun": runs[0] if runs else None, "skippedAlreadyHadReference": skipped, "notice": "runs_started_by_hand_unavailable",
                "outsideRuns": [], "outsideNotice": None}
    if by_a_wake:
        runs = sorted(runs + by_a_wake, key=lambda entry: entry.get("startedAt") or "", reverse=True)[:limit]
    mark_deleted_stories(client, runs)
    outside = outside_runs(automation, client, {row["runId"] for row in rows if row.get("runId")}, limit)
    return {
        "link": link, "runs": runs, "lastRun": runs[0] if runs else None, "skippedAlreadyHadReference": skipped, "notice": None,
        "outsideRuns": outside["runs"], "outsideNotice": outside["notice"]}


def newest_run_entry(run: dict[str, Any] | None) -> dict[str, Any] | None:
    """The last run as a list shows it, from the run's own row: no stored body, cost or story."""
    if run is None:
        return None
    return {"runId": run.get("id"), "status": run.get("runStatus"), "outcome": run.get("outcome") or None, "outcomeReason": run.get("outcomeReason") or None,
            "startedAt": run.get("startedAt") or run.get("requestedAt"), "finishedAt": run.get("finishedAt"), "requestedBy": run.get("requestedBy")}


def automation_rows(client, automation_id: str | None) -> list[dict[str, Any]]:
    """The site's automation records (about ten), or the one asked for by its id."""
    if automation_id:
        row = client.get_record("Automation", automation_id)
        return [row] if row else []
    return client.list_records("Automation")


def automation_summary(client, *, automation_id: str | None = None, now: str | None = None) -> dict[str, Any]:
    """Every automation (or one) with its last run and no history, for a list: the records and one batched read of each one's newest run.

    A list used to build every automation's whole history (ten runs and ten others each, with their stored bodies) to show one word of it, and ran past the function's 25
    seconds on Distinctive Mark (PPY-52a02a)."""
    rows = automation_rows(client, automation_id)
    newest = client.newest_procedure_runs([str(row.get("id")) for row in rows])
    automations = [{**read_record(row), "lastRun": newest_run_entry(newest.get(str(row.get("id"))))}
                   for row in sorted(rows, key=lambda item: str(item.get("title") or item.get("id")))]
    return {"state": "ready" if automations else "empty", "asOf": now or _now(), "automations": automations}


def automation_overview(client, *, reader: MonitoringReader | None, limit: int = DEFAULT_RUN_LIMIT, automation_id: str | None = None,
                        site_endpoint: str | None = None, now: str | None = None) -> dict[str, Any]:
    """Every automation (or one) with its history. Read only."""
    rows = automation_rows(client, automation_id)

    def with_history(row: dict[str, Any]) -> dict[str, Any]:
        record = read_record(row)
        try:
            history = automation_history(record, reader=reader, client=client, limit=limit, site_endpoint=site_endpoint)
        except Exception as error:   # the records still list when the monitoring table cannot be read
            history = {"link": None, "runs": [], "lastRun": None, "skippedAlreadyHadReference": 0,
                       "notice": "monitoring_unavailable", "noticeDetail": type(error).__name__,
                       "outsideRuns": [], "outsideNotice": None}
        return {**record, **history}

    ordered = sorted(rows, key=lambda item: str(item.get("title") or item.get("id")))
    with ThreadPoolExecutor(max_workers=min(SIDE_BY_SIDE, len(ordered)) or 1) as pool:   # each history is its own reads, so they are read side by side
        automations = list(pool.map(with_history, ordered))
    return {"state": "ready" if automations else "empty", "asOf": now or _now(), "automations": automations,
            "monitoring": "ready" if reader is not None else "not_configured"}


# --- run now --------------------------------------------------------------------------------------------------


def resolve_manual_input(automation: dict[str, Any], supplied: Any) -> dict[str, Any]:
    """The input for a Run now: what the person gave, else the record's template when it names no item placeholder."""
    if supplied is not None:
        if not isinstance(supplied, dict):
            raise AutomationError("the input must be a JSON object of name to value.")
        for name in supplied:
            if not PROCEDURE_INPUT_NAME.match(str(name)):
                raise AutomationError(f"input name {name!r} is not a valid procedure input name.")
        return dict(supplied)
    availability = automation.get("runNow") or {}
    if availability.get("needsInput"):
        raise AutomationError("this automation's input uses placeholders for an item (" + ", ".join(availability.get("inputNames") or [])
                              + "); give the input for this run, for example --input '{\"name\": \"value\"}'.")
    return dict(automation.get("inputTemplate") or {})


def translation_subject_of(input_values: dict[str, Any]) -> dict[str, Any]:
    """What a translation run is for, from its input: the translation's own Story (the language is in its lineage id) at the source version, so the run names its language."""
    from .item_language import localization_lineage_id

    story, language = input_values.get("story"), input_values.get("language")
    if not (isinstance(story, str) and story and isinstance(language, str) and language):
        return {}
    localization: dict[str, Any] = {"lineage": localization_lineage_id(story, language)}
    if input_values.get("source_version"):
        localization["version"] = input_values["source_version"]
    return {"localization": localization}


def run_now(automation: dict[str, Any], *, reader: MonitoringReader | None, invoke, actor: str,
            supplied_input: Any = None, site_endpoint: str | None = None, now: str | None = None, dry_run: bool = False,
            site_origin: str | None = None, runs_started_elsewhere: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Starts a run of the automation's procedure by hand and links it to the automation's history.

    ``runs_started_elsewhere`` are runs the caller knows are in flight that no monitoring row names (a wake leaves no row until the runner takes it), as ``{"status": "started", "startedAt"}``:
    they count against the automation's limit like any run in flight.

    The start is a wake on the site's queue, and the run record, which names the automation and who asked, is the history: no `MANUAL#` row is written any more
    (rows written before stay readable). A start is refused, with the reason, when the automation is not a monitor automation, is disabled, has no router publication
    for this site, or is at its maxConcurrent (the router defers such a start and retries it; a person is told at once); a wake that cannot be put on the queue is
    refused the same way, in words."""
    if automation["trigger"]["kind"] not in ACTIVE_KINDS:
        raise AutomationError(f"only monitor and schedule automations can be run now; this one is {NOT_SUPPORTED}.")
    if not automation["trigger"]["config"].get("monitorId"):
        return run_now_for_the_site_itself(automation, invoke=invoke, actor=actor, supplied_input=supplied_input, site_endpoint=site_endpoint, now=now, dry_run=dry_run,
                                           site_origin=site_origin)
    if not automation["enabled"]:
        raise AutomationError("this automation is disabled; enable it before running it.")
    if reader is None:
        raise AutomationError("Run now needs the monitoring table, which is not connected to this site's account.")
    config = automation["trigger"]["config"]
    router = reader.router_config(config["monitorId"])
    publication = next((entry for entry in (router or {}).get("publications") or []
                        if entry.get("publicationId") == config["publicationId"]), None)
    if publication is None:
        raise AutomationError("the router does not deliver to this automation's publication, so there is nothing to run it with.")
    if site_endpoint is not None and publication.get("appsyncEndpoint") != site_endpoint:
        raise AutomationError("this automation's publication belongs to another site.")
    unplaced = [name for name in ("tenantId", "siteBucket") if not publication.get(name)]
    if unplaced:
        raise AutomationError("the router publication has no " + " and no ".join(unplaced) + " for the site's agent policy, so the runner would refuse the run.")
    input_values = resolve_manual_input(automation, supplied_input)
    rows = reader.trigger_rows(config["monitorId"], config["publicationId"], automation["procedureKey"]) \
        + reader.manual_rows(config["monitorId"], automation["id"]) + list(runs_started_elsewhere or [])
    stamp = now or _now()
    gate = decide({"id": automation["id"], "enabled": True, "limits": limits_of({"limits": automation["limits"]})}, rows,
                  now=datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())
    if gate.action != "start":
        raise (AutomationDeferred if gate.action == "defer" else AutomationError)(gate.reason or "the automation cannot start another run now.")
    wake_key = wake_keys.manual_key(wake_keys.owner(automation["id"], automation["procedureKey"]), uuid.uuid4().hex)
    request = {"wakeKey": wake_key, "publicationId": publication["publicationId"], "appsyncEndpoint": publication["appsyncEndpoint"],
               "procedureKey": automation["procedureKey"],
               **policy_location(publication), "input": input_values, "actorLabel": f"{actor} (run now)"[:200], "timeoutSeconds": gate.timeout_seconds,
               "trigger": {"kind": "manual", "automationId": automation["id"], "monitorId": config["monitorId"], "serialBy": "agent", **translation_subject_of(input_values),
                           "title": f"{automation['procedureKey']}: run now by {actor}"[:200],
                           "summary": f"Started by {actor} with Run now on automation {automation['id']}"[:500]}}
    # Tenant authority comes from the configured publication, never workflow input.
    if publication.get("tenantId") is not None:
        request["tenantId"] = publication["tenantId"]
    # The site's public address, as the deploy named it for this function (``site_origin``), so a run that links to a Story has it.
    origin = site_origin or public_origin.from_environment(os.environ)
    if origin:
        request["siteOrigin"] = origin
    urls = public_origin.urls_from_environment(os.environ)   # the site's URL settings, so a run that links to a Story names its page (the announce agent, the assembler)
    if urls:
        request["siteUrls"] = urls
    result = {"started": not dry_run, "dryRun": dry_run, "automationId": automation["id"], "procedureKey": automation["procedureKey"],
              "input": input_values, "timeoutSeconds": gate.timeout_seconds, "requestedBy": actor, "key": wake_key}
    if dry_run:
        return result
    try:
        invoke(request)
    except Exception as error:   # nothing started, and the person is told
        raise AutomationError(f"the procedure runner could not be started ({type(error).__name__}).") from error
    return result


def site_publication_from_environment(environment: Mapping[str, str]) -> dict[str, str]:
    """What the site's own deploy names for a site-wide agent's run: the publication id, endpoint, tenant and bucket. What it does not name is left out. The model key's
    parameter is not sent: the runner takes it from the site's own record (site_runtime_record.py), which every wake now needs."""
    from .env import storage_bucket_from_amplify_outputs

    facts = {"publicationId": environment.get("PAPYRUS_AGENT_PUBLICATION_ID"), "appsyncEndpoint": environment.get("PAPYRUS_GRAPHQL_ENDPOINT"),
             "tenantId": environment.get("PAPYRUS_TENANT_ID"), "siteBucket": environment.get("PAPYRUS_SITE_BUCKET") or storage_bucket_from_amplify_outputs(),
             "deployApp": environment.get("PAPYRUS_CMS_AMPLIFY_APP_ID") or environment.get("AWS_APP_ID"), "deployBranch": environment.get("PAPYRUS_CMS_BRANCH") or environment.get("AWS_BRANCH")}
    named = {name: str(value).strip() for name, value in facts.items() if value and str(value).strip()}
    if "tenantId" not in named and "publicationId" in named:
        named["policyOwner"] = named["publicationId"]
    return named


def run_now_for_the_site_itself(automation: dict[str, Any], *, invoke, actor: str, supplied_input: Any = None, site_endpoint: str | None = None, now: str | None = None,
                                dry_run: bool = False, site_origin: str | None = None) -> dict[str, Any]:
    """Run now for a site-wide agent that names no monitor: the wake carries the site as its deploy names it, and no monitoring row is written, so nothing waits on a monitor's
    partition. The run is recorded as any run is, and the automation's history lists it by the automation it names."""
    if automation["trigger"]["kind"] != "schedule" or not automation.get("schedule"):
        raise AutomationError("this automation names no router publication yet, so there is nothing to run it with: "
                              "papyrus procedures update-automation <id> --monitor <monitor> --publication <publication>.")
    if not automation["enabled"]:
        raise AutomationError("this automation is disabled; enable it before running it.")
    site = site_publication_from_environment(os.environ)
    unnamed = [name for name in ("publicationId", "appsyncEndpoint", "siteBucket") if not site.get(name)]
    if not site.get("tenantId") and not site.get("policyOwner"):
        unnamed.insert(2, "tenantId")
    if unnamed:
        raise AutomationError(f"the site's deploy does not name {', '.join(unnamed)}, so the runner would refuse the run; give the router publication of a monitor with "
                              "papyrus procedures update-automation <id> --monitor <monitor> --publication <publication>.")
    if site_endpoint is not None and site["appsyncEndpoint"] != site_endpoint:
        raise AutomationError("this site's publication belongs to another site.")
    input_values = resolve_manual_input(automation, supplied_input)
    stamp = now or _now()
    gate = decide({"id": automation["id"], "enabled": True, "limits": limits_of({"limits": automation["limits"]})}, [], now=datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())
    wake_key = wake_keys.manual_key(wake_keys.owner(automation["id"], automation["procedureKey"]), uuid.uuid4().hex)
    result = {"started": not dry_run, "dryRun": dry_run, "automationId": automation["id"], "procedureKey": automation["procedureKey"],
              "input": input_values, "timeoutSeconds": gate.timeout_seconds, "requestedBy": actor, "key": wake_key}
    if dry_run:
        return result
    request = {"wakeKey": wake_key, **site, "procedureKey": automation["procedureKey"],
               "input": input_values, "actorLabel": f"{actor} (run now)"[:200], "timeoutSeconds": gate.timeout_seconds,
               "trigger": {"kind": "manual", "automationId": automation["id"], **translation_subject_of(input_values), "title": f"{automation['procedureKey']}: run now by {actor}"[:200],
                           "summary": f"Started by {actor} with Run now on automation {automation['id']}"[:500]}}
    origin = site_origin or public_origin.from_environment(os.environ)
    if origin:
        request["siteOrigin"] = origin
    try:
        invoke(request)
    except Exception as error:
        raise AutomationError(f"the procedure runner could not be started ({type(error).__name__}).") from error
    return result


# --- the command line -----------------------------------------------------------------------------------------


def _json_option(options: dict[str, Any], key: str) -> Any:
    if key not in options:
        return None
    try:
        return json.loads(str(options[key]))
    except json.JSONDecodeError as error:
        raise AutomationError(f"--{key} must be JSON: {error}") from error


def fields_from_options(options: dict[str, Any], *, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    """Only what the operator set, so an update leaves everything else alone."""
    if "budget-usd" in options:
        raise AutomationError(RETIRED_BUDGET_REFUSAL.replace("limits.budgetUsdPerRun", "--budget-usd"))
    fields: dict[str, Any] = {}
    for option, field in (("id", "id"), ("title", "title"), ("description", "description"),
                          ("procedure", "procedureKey"), ("enabled", "enabled")):
        if option in options:
            fields[field] = options[option]
    if "input" in options:
        fields["inputTemplate"] = _json_option(options, "input")
    kind = options.get("kind")
    if "on-stage" in options and kind is None:
        kind = "event"
    if kind or "monitor" in options or "publication" in options or "config" in options or "on-stage" in options or "next-stage" in options:
        current = (existing or {}).get("trigger") or {}
        config = dict(current.get("config") or {}) if (kind in (None, current.get("kind"))) else {}
        if "config" in options:
            config = _json_option(options, "config")
        if "monitor" in options:
            config["monitorId"] = options["monitor"]
        if "publication" in options:
            config["publicationId"] = options["publication"]
        if "on-stage" in options:
            config["event"], config["onStage"] = STAGE_ENTERED, options["on-stage"]
        if "next-stage" in options:
            config["nextStage"] = options["next-stage"]
        fields["trigger"] = {"kind": kind or current.get("kind") or ("monitor" if "monitor" in options else None), "config": config}
    limits, cleared = {}, set()
    for option, field, cast in (("timeout-seconds", "timeoutSeconds", int), ("max-concurrent", "maxConcurrent", int),
                                ("max-hops", "maxHops", int)):
        if option in options:
            if option == "max-concurrent" and str(options[option]).lower() in {"none", "unlimited"}:
                cleared.add(field)
                continue
            try:
                limits[field] = cast(options[option])
            except (TypeError, ValueError) as error:
                raise AutomationError(f"--{option} must be a number.") from error
    if "serial-by" in options:
        if str(options["serial-by"]).lower() == "none":
            cleared.add("serialBy")
        else:
            limits["serialBy"] = str(options["serial-by"])
    if limits or cleared:
        fields["limits"] = {key: value for key, value in {**without_retired_limits((existing or {}).get("limits") or {}), **limits}.items() if key not in cleared}
    return fields


def _line(record: dict[str, Any], history: dict[str, Any] | None = None) -> str:
    last = (history or {}).get("lastRun") or {}
    return "\t".join(["automations", record["id"], record["trigger"]["kind"] + ("" if record["supported"] else f" ({NOT_SUPPORTED})"),
                      record["procedureKey"] or "", "enabled" if record["enabled"] else "disabled", last.get("status") or "no runs"])


def cost_text(entry: dict[str, Any]) -> str:
    if entry.get("costUsd") is None:
        return "cost unknown"
    return f"${entry['costUsd']:.4f}"


def tools_text(run: dict[str, Any]) -> str:
    """`tools: name x2, other x1`, or `tools: none recorded` (the run recorded no tool calls, or predates the record)."""
    tools = run.get("toolsUsed")
    return "tools: " + (", ".join(f"{name} x{count}" for name, count in sorted(tools.items())) if tools else "none recorded")


def cost_summary_text(runs: list[dict[str, Any]]) -> str:
    known = [run["costUsd"] for run in runs if run["costUsd"] is not None]
    return f"${sum(known):.4f} total across {len(known)} run{'' if len(known) == 1 else 's'} with a recorded cost ({len(known)} of {len(runs)} listed run{'' if len(runs) == 1 else 's'}; an estimate)"


def _print_runs(runs: list[dict[str, Any]]) -> None:
    for run in runs:
        who = (f"run now by {run['requestedBy']}" if run.get("origin") == "manual"
               else f"story entered {run.get('stage') or 'stage'}" if run.get("origin") == "stage" else (run["sourceId"] or ""))
        story = "-" if not run["storyId"] else (f"{run['storyId']} (story deleted)" if run.get("storyExists") is False else run["storyId"])
        print("\t".join(str(part) for part in (
            "run", run["startedAt"] or "", run["status"] or "", run["outcomeShown"], f"{run['durationSeconds']} s" if run["durationSeconds"] is not None else "-",
            who, run["runId"] or "-", story, cost_text(run), tools_text(run), run["reason"] or run["error"] or "")))


def _print_outside_runs(runs: list[dict[str, Any]]) -> None:
    if runs:
        print("outside\tStarted outside this automation:")
    for run in runs:
        print("\t".join(str(part) for part in (
            "outside", run["startedAt"] or "", run["status"] or "", run["outcomeShown"], f"{run['durationSeconds']} s" if run["durationSeconds"] is not None else "-",
            run["requestedBy"] or "", run["runId"] or "-", run["storyId"] or "-", cost_text(run), run["error"] or "")))


def noticeless(automation: dict[str, Any]) -> str:
    return str(automation.get("notice") or "")


def _signed_in_lane() -> bool:
    """True when `papyrus login` (or PAPYRUS_GRAPHQL_AUTH=user) applies: list, show, runs and run then use the site's API."""
    from .user_auth_mode import user_auth_requested
    return user_auth_requested()


def attention_command(command: str, options: dict[str, Any], *, as_json: bool, apply: bool | None) -> None:
    """`papyrus procedures list-attention` lists the runs that need a person; `acknowledge --run RUN_ID` takes one off the list (PPY-577310)."""
    from .graphql_authoring import create_authoring_client
    client = create_authoring_client()[0]
    if command == "attention":
        runs = run_attention.list_attention(client)
        if as_json:
            print(json.dumps({"ok": True, "command": "automations attention", "runs": runs}, indent=2, default=str))
            return
        for run in runs:
            print("\t".join([str(run.get("id")), outcome_shown(run), str(run.get("procedureKey") or ""), str(run.get("dueAt") or ""),
                             str(run.get("errorSummary") or "")[:200]]))
        print(f"{len(runs)} run(s) need attention")
        return
    run_id = options.get("run")
    if not isinstance(run_id, str):
        raise AutomationError("papyrus procedures acknowledge-run needs --run <run id>.")
    actor = os.environ.get("PAPYRUS_ACTOR_LABEL") or "papyrus-cli"
    result = run_attention.acknowledge(client, run_id, actor, _now()) if apply else {"runId": run_id, "changed": False, "reason": "dry run, nothing written"}
    if as_json:
        print(json.dumps({"ok": True, "command": "automations acknowledge", "dryRun": not apply, **result}, indent=2))
    else:
        print("\t".join(["automations", run_id, "acknowledged" if result["changed"] else f"unchanged ({result['reason']})"]))


def run_command(command: str, flags: list[str]) -> None:
    """`papyrus procedures list|show|runs|run|create|update|attention|acknowledge`.

    Signed in with `papyrus login`, list|show|runs|run ask the site's `automationOverview` and `runAutomation` (see
    `automations_signed_in`). Otherwise the reads use the selected GraphQL lane and the monitoring table and the Lambda
    use AWS credentials. create and update only use the authoring client, on either lane."""
    from .graphql_authoring import create_authoring_client
    from .options import parse_boolean_option, parse_options, resolve_mutation_apply

    options = parse_options(flags)
    as_json = parse_boolean_option(options.get("json"), False, "--json")
    limit = int(options["limit"]) if isinstance(options.get("limit"), str) else DEFAULT_RUN_LIMIT
    if command in {"list", "show", "runs", "run"} and _signed_in_lane():
        from .automations_signed_in import run_command as signed_in_command
        apply = resolve_mutation_apply(options, "automations run") if command == "run" else None
        code = signed_in_command(command, options, as_json=as_json, apply=apply)
        if code:
            raise SystemExit(code)
        return
    if command in {"attention", "acknowledge"}:
        attention_command(command, options, as_json=as_json,
                          apply=resolve_mutation_apply(options, "automations acknowledge") if command == "acknowledge" else None)
        return
    if command in {"create", "update"}:
        apply = resolve_mutation_apply(options, f"automations {command}")
        client = create_authoring_client()[0]
        actor = os.environ.get("PAPYRUS_ACTOR_LABEL") or "papyrus-cli"
        if command == "create":
            fields = fields_from_options(options)
            if "enabled" not in fields:
                fields["enabled"] = True
            result = (create_automation(client, fields, actor=actor) if apply
                      else read_record(stored_payload(build_record(fields, actor=actor))))
        else:
            record_id = options.get("id")
            if not isinstance(record_id, str):
                raise AutomationError("papyrus procedures update-automation needs --id <automation id>.")
            row = client.get_record("Automation", record_id)
            if not row:
                raise AutomationError(f"automation {record_id} does not exist.")
            existing = read_record(row)
            fields = fields_from_options(options, existing=existing)
            result = (update_automation(client, record_id, fields, actor=actor) if apply
                      else read_record(stored_payload(build_record({**fields, "id": record_id}, existing=existing, actor=actor))))
        if as_json:
            print(json.dumps({"ok": True, "command": f"automations {command}", "dryRun": not apply, "automation": result}, indent=2))
        else:
            print(_line(result) + ("\t(dry run, nothing written)" if not apply else f"\t{command}d"))
        return
    if command == "run":
        record_id = options.get("id")
        if not isinstance(record_id, str):
            raise AutomationError("papyrus procedures run needs --id <automation id>.")
        dry_run = not resolve_mutation_apply(options, "automations run")
        client = create_authoring_client()[0]
        row = client.get_record("Automation", record_id)
        if not row:
            raise AutomationError(f"automation {record_id} does not exist.")
        table = monitoring_table_from_environment()
        result = run_now(read_record(row), reader=MonitoringReader(table) if table is not None else None, invoke=agent_wakes.wake_sender(),
                         actor=os.environ.get("PAPYRUS_ACTOR_LABEL") or "papyrus-cli", supplied_input=_json_option(options, "input"),
                         dry_run=dry_run)
        if as_json:
            print(json.dumps({"ok": True, "command": "automations run", **result}, indent=2))
        else:
            print("\t".join(["automations", record_id, "dry run, nothing started" if dry_run else "started",
                             f"timeout {result['timeoutSeconds']} s", json.dumps(result["input"])]))
        return
    if command not in {"list", "show", "runs"}:
        raise ValueError(f"Unsupported papyrus automations command: {command}")
    client = create_authoring_client()[0]
    if command == "list":
        summary = automation_summary(client)
        if as_json:
            print(json.dumps({"ok": True, "command": "automations list", **summary}, indent=2, default=str))
            return
        for automation in summary["automations"]:
            print(_line(automation, automation))
        return
    try:
        reader = monitoring_reader_from_environment()
        reader_error = None if reader is not None else "monitoring_not_configured"
    except Exception as error:   # no AWS credentials for the monitoring account: records still list
        reader, reader_error = None, f"monitoring unavailable: {type(error).__name__}"
    target = options.get("id") if isinstance(options.get("id"), str) else None
    if command in {"show", "runs"} and not target:
        raise AutomationError(f"papyrus automations {command} needs --id <automation id>.")
    if command == "runs" and reader is None:
        raise AutomationError(f"the run history needs the monitoring table: {reader_error}.")
    overview = automation_overview(client, reader=reader, limit=limit if command == "runs" else 1, automation_id=target)
    if target and not overview["automations"]:
        raise AutomationError(f"automation {target} does not exist.")
    if as_json:
        print(json.dumps({"ok": True, "command": f"automations {command}", "monitoring": reader_error or "ready", **overview}, indent=2, default=str))
        return
    for automation in overview["automations"]:
        if command == "show":
            print(_line(automation, automation))
            print(f"title\t{automation['title']}\nprocedure\t{automation['procedureKey']}\ntrigger\t{json.dumps(automation['trigger'])}")
            print(f"input\t{json.dumps(automation['inputTemplate'])}\nlimits\t{json.dumps(automation['limits'])} ({automation['limitsNote']})")
            print(f"enabled\t{automation['enabled']} ({ENABLED_NOTE})")
            link = automation["link"] or {"state": "not checked", "text": noticeless(automation)}
            print(f"router\t{link['state']}\t{link.get('text') or ''}")
            if reader_error:
                print(f"runs\t{reader_error}")
        else:
            _print_runs(automation["runs"])
            _print_outside_runs(automation["outsideRuns"])
            if automation["outsideNotice"]:
                print(f"outside\tthe procedure's other runs could not be read ({automation['outsideNotice']})")
            if automation["skippedAlreadyHadReference"]:
                print(f"skipped\t{automation['skippedAlreadyHadReference']} item(s) not started because the Reference already existed")
            print(f"cost\t{cost_summary_text(automation['runs'])}")


# --- PPY-50ce3b: the commands of ``papyrus procedures`` that run an automations command, called by the grammar with the words after the command ---
def create_command(argv: list[str]) -> None:
    run_command("create", argv)


def update_command(argv: list[str]) -> None:
    run_command("update", argv)


def list_attention_command(argv: list[str]) -> None:
    run_command("attention", argv)


def acknowledge_command(argv: list[str]) -> None:
    run_command("acknowledge", argv)


def skip_trigger_with_the_monitoring_table(monitor: str, source: str, reason: str, procedure: str | None, apply: bool) -> dict[str, Any]:
    from .story_provenance import cli_declaration
    from .trigger_skip import skip_trigger_row

    table = monitoring_table_from_environment()
    if table is None:
        raise AutomationError("skip-trigger needs the monitoring table, which is not connected to this site's account.")
    provenance = cli_declaration()
    actor = os.environ.get("PAPYRUS_ACTOR_LABEL") or (provenance.get("modelName") if provenance["actorKind"] == "agent" else "papyrus-cli")
    return skip_trigger_row(table, monitor, source, reason, actor=f"{provenance['actorKind']}: {actor}", provenance=provenance, now=_now(), apply=apply, procedure=procedure)


def skip_trigger_command(argv: list[str], skip: Callable[[str, str, str, str | None, bool], dict[str, Any]] = skip_trigger_with_the_monitoring_table) -> None:
    """`papyrus procedures skip-trigger --monitor ID --source SOURCE_ID --reason WHY [--procedure KEY] [--dry-run] [--json]` (trigger_skip.py)."""
    from .options import parse_boolean_option, parse_options, resolve_mutation_apply

    options = parse_options(argv)
    as_json = parse_boolean_option(options.get("json"), False, "--json")
    apply = bool(resolve_mutation_apply(options, "procedures skip-trigger"))
    monitor, source, procedure = options.get("monitor"), options.get("source"), options.get("procedure")
    if not isinstance(monitor, str) or not isinstance(source, str):
        raise AutomationError("papyrus procedures skip-trigger needs --monitor <monitor id> and --source <source id>.")
    try:
        result = skip(monitor, source, str(options.get("reason") or ""), procedure if isinstance(procedure, str) else None, apply)
    except AutomationError:
        raise
    except ValueError as error:
        raise AutomationError(str(error)) from error
    if as_json:
        print(json.dumps({"ok": True, "command": "procedures skip-trigger", "dryRun": not apply, **result}, indent=2))
    else:
        print("\t".join(["procedures", monitor, source, f"{result['from']} -> {result['to']}" if apply else f"would skip ({result['from']})", result["reason"]]))
