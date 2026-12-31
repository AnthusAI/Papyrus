"""What an Automation record decides before a procedure starts (PPY-112007).

Both starters use this one module: the monitoring router (for a monitor trigger) and "run now" (the CLI and the
console). It reads the record and the table rows, and says start, skip or refuse. It must stay light: stdlib only,
and no import of the router, because the router's Lambda zip is built from the router's imports.

The rules:

* **No record, or a record that cannot be read: start exactly as before.** The router's `procedureTriggers` entry
  stays authoritative, so a missing or unreadable record never stops a run and adds nothing to the request.
* **Disabled: start nothing**, and record `skipped` with the reason "automation disabled".
* **maxConcurrent: defer.** With no maxConcurrent in the record there is no limit, as before. While that many runs of
  the automation are in flight a new start is deferred: the router records `deferred` with the reason and starts it on a
  later run once there is room, so the item is never lost. A run is in flight while its row says `starting`, `started` or `running` and it began less than its timeout
  plus a grace period ago, so a run whose outcome was never recorded cannot block the automation for ever.
* **timeoutSeconds** goes to the runner with the request, which caps it at the Lambda's limit.
* **A run with no outcome is closed, not only uncounted** (PPY-c2763e). A row still in flight after its timeout, the grace and the queue's
  settling delivery (the wake queue hides a message for the runner's whole length and delivers it once more to settle a run that died) has no
  wake left: its run died and settling it died too. The router asks the runner to close it (`settle_request`), and the runner records the run
  `failed` with the outcome `unknown`, so the row and the run record say so and the slot is free in fact, not only in the count.
* **A freed slot starts the next deferred item** (PPY-c2763e). When a run that started ends, or a dead run is closed, the runner starts the
  oldest deferred item of the same trigger through this same gate (`retry_request`), so a deferred item waits for a slot, not for the router's
  next scheduled pass. A wake the policy refused frees nothing: the next item would be refused the same way, so it keeps waiting.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from . import wake_keys
from .policy_location import policy_location

STATUS_SKIPPED = "skipped"
STATUS_DEFERRED = "deferred"
REASON_DISABLED = "automation disabled"
IN_FLIGHT = frozenset({"starting", "started", "running"})
MAX_TIMEOUT_SECONDS = 840           # the runner Lambda's 15 minutes less its recording margin
DEFAULT_TIMEOUT_SECONDS = MAX_TIMEOUT_SECONDS
GRACE_SECONDS = 120                 # beyond the timeout, for the runner to record its outcome
#: The wake queue's second delivery, which settles a run whose first attempt died: the message stays hidden for the runner's whole length
#: (900 s plus the 60 s kept for recording, amplify/agents/wake-queue.ts) before it comes back. overdue_test.py holds it against overdue.py.
SETTLING_DELIVERY_SECONDS = 960
SETTLE_EXPIRED = "expired"          # the `settle` of a request that asks the runner to close a run with no outcome, never to run it
NEW_REFERENCE = "monitor.new_reference"   # what a monitor wake is about, in its wake key
MANUAL_PREFIX = "MANUAL#"
ROUTER_CONFIG_SK = "CONFIG#router"   # the monitor partition's config row, where the publications are
SERIAL_SCOPES = ("subject", "agent")   # what an automation's `limits.serialBy` may name: its wakes run one at a time for each subject, or one at a time for the whole automation
STAGE_ROW_PREFIX = "STAGE#"   # a Stage Bot's claim of one (story, stage, version): story_triggers.py


@dataclass(frozen=True)
class Gate:
    action: str                      # "start", "skip" or "defer"
    reason: str | None = None
    automation_id: str | None = None
    timeout_seconds: int | None = None
    unreadable: bool = False
    ungoverned: bool = False
    serial_by: str | None = None

    @property
    def status(self) -> str | None:
        return {"skip": STATUS_SKIPPED, "defer": STATUS_DEFERRED}.get(self.action)


START_AS_BEFORE = Gate("start")


def ungoverned_gate(monitor_id: str, publication_id: str, procedure_key: str) -> Gate:
    """No Automation record names this monitor, publication and procedure, so nothing says who owns the start or what limits it: the item waits as a deferred one
    and one flag says so, and it starts by itself once a record exists. Nothing starts as before."""
    return Gate("defer", f"no automation record governs the trigger {procedure_key} of monitor {monitor_id} for {publication_id}", ungoverned=True)


def unreadable_gate(error: BaseException) -> Gate:
    """The site's Automation records could not be read, so nothing is known about whether this start is allowed: it waits, as a deferred item does,
    and starts when a later sweep can read them. A site that has no record for the trigger is not this: that is START_AS_BEFORE."""
    return Gate("defer", f"the site's automations could not be read ({type(error).__name__}: {str(error)[:200]})", unreadable=True)


def parse_json(value: Any, default: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default
    return default if value is None else value


def trigger_prefix(publication_id: str, procedure_key: str) -> str:
    return f"TRIGGER#{publication_id}#{procedure_key}#"


def manual_prefix(automation_id: str) -> str:
    return f"{MANUAL_PREFIX}{automation_id}#"


def query_prefix(table, monitor_id: str, prefix: str) -> list[dict]:
    """Every row of `MONITOR#<monitor_id>` whose sort key starts with `prefix` (Query on the base table, all pages)."""
    rows, start = [], None
    while True:
        extra = {"ExclusiveStartKey": start} if start else {}
        result = table.query(KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)",
                             ExpressionAttributeValues={":pk": f"MONITOR#{monitor_id}", ":prefix": prefix}, **extra)
        rows += result.get("Items", [])
        start = result.get("LastEvaluatedKey")
        if not start:
            return rows


def matching_automation(rows: list[dict] | None, *, monitor_id: str, publication_id: str, procedure_key: str) -> dict | None:
    """The monitor automation for this monitor, publication and procedure, from the site's Automation rows.

    A row that cannot be read is not a match, so it behaves like no record. Several matches: the lowest id."""
    found = []
    for row in rows or []:
        trigger = parse_json(row.get("trigger"), {})
        config = trigger.get("config") if isinstance(trigger, dict) else None
        if not (isinstance(trigger, dict) and trigger.get("kind") == "monitor" and isinstance(config, dict)):
            continue
        if (config.get("monitorId"), config.get("publicationId"), row.get("procedureKey")) != (monitor_id, publication_id, procedure_key):
            continue
        if not isinstance(row.get("id"), str):
            continue
        found.append(row)
    if not found:
        return None
    row = min(found, key=lambda item: item["id"])
    return {"id": row["id"], "enabled": row.get("enabled") is not False, "limits": limits_of(row)}


def limits_of(row: dict) -> dict[str, Any]:
    """The usable limits of a record: a value that is not a positive whole number is ignored, never an error."""
    raw = parse_json(row.get("limits"), {})
    limits = {}
    for key in ("timeoutSeconds", "maxConcurrent"):
        value = raw.get(key) if isinstance(raw, dict) else None
        if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
            limits[key] = value
    serial_by = raw.get("serialBy") if isinstance(raw, dict) else None
    if serial_by in SERIAL_SCOPES:
        limits["serialBy"] = serial_by
    return limits


def _epoch(stamp: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def in_flight_count(rows: list[dict], *, now: float, window_seconds: float) -> int:
    """Rows whose run is still in flight: `starting` or `started`, begun inside the window."""
    count = 0
    for row in rows:
        if row.get("status") not in IN_FLIGHT:
            continue
        began = _epoch(row.get("startedAt") or row.get("createdAt"))
        if began is None or now - began < window_seconds:
            count += 1
    return count


def effective_timeout(limits: dict[str, Any]) -> int:
    return min(limits.get("timeoutSeconds", DEFAULT_TIMEOUT_SECONDS), MAX_TIMEOUT_SECONDS)


def decide(automation: dict | None, rows_in_flight: list[dict] | None, *, now: float) -> Gate:
    """`rows_in_flight` are the automation's trigger and manual rows (any status); only the in-flight ones count."""
    if automation is None:
        return START_AS_BEFORE
    base = {"automation_id": automation["id"]}
    if not automation["enabled"]:
        return Gate("skip", REASON_DISABLED, **base)
    limits = automation["limits"]
    timeout = effective_timeout(limits)
    maximum = limits.get("maxConcurrent")
    if maximum is not None:
        running = in_flight_count(rows_in_flight or [], now=now, window_seconds=timeout + GRACE_SECONDS)
        if running >= maximum:
            return Gate("defer", f"concurrency limit: {running} running, at most {maximum} at a time", **base)
    return Gate("start", None, timeout_seconds=timeout, serial_by=limits.get("serialBy"), **base)


def expiry_seconds(row: dict) -> float:
    """How long after it began a row's run can still be in flight: its timeout, the grace, and the queue's settling delivery."""
    request = row.get("request") if isinstance(row.get("request"), dict) else {}
    timeout = request.get("timeoutSeconds")
    try:
        timeout = int(timeout)
    except (TypeError, ValueError):
        timeout = DEFAULT_TIMEOUT_SECONDS
    return min(max(timeout, 1), MAX_TIMEOUT_SECONDS) + GRACE_SECONDS + SETTLING_DELIVERY_SECONDS


def expired(row: dict, *, now: float) -> bool:
    """A row still `starting`, `started` or `running` whose run cannot be in flight any more: its outcome was never recorded."""
    if row.get("status") not in IN_FLIGHT:
        return False
    began = _epoch(row.get("startedAt") or row.get("createdAt"))
    return began is not None and now - began >= expiry_seconds(row)


def wake_key_of(row: dict) -> str:
    """The wake key the first start of this row's item used: its automation (its procedure when none governed it), its Reference, a new Reference.
    Built from the row every time, never read from it (PPY-7ab263): a row deferred before wake keys existed has none."""
    return wake_keys.change_key(wake_keys.owner(row.get("automationId"), row.get("procedureKey")), row.get("referenceId"), None, NEW_REFERENCE)


def plain_numbers(value: Any) -> Any:
    """A row read from DynamoDB with its Decimal numbers as int (whole) or float, so a request built from it travels as JSON unchanged (a Decimal
    would be sent as text, and the runner refuses a timeout that is not a whole number)."""
    from decimal import Decimal

    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {key: plain_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [plain_numbers(item) for item in value]
    return value


def settle_request(row: dict) -> dict:
    """The request that asks the runner to close this row's run as `failed` with the outcome `unknown`: the row's own request and wake key, marked
    `settle: expired`, so it lands on the same run record and runs nothing. A monitor's trigger row has its wake key built from the row, as every start of it
    does (``wake_key_of``); a run started by hand or by a Stage Bot was started with its own key, which its row's request keeps and a start never builds again."""
    request = plain_numbers(row["request"])
    own_key = str(row.get("sk") or "").startswith((MANUAL_PREFIX, STAGE_ROW_PREFIX))
    return {**request, "wakeKey": request["wakeKey"] if own_key else wake_key_of(row), "settle": SETTLE_EXPIRED}


#: What a start takes from the router's publication, never from a row: where the site's backend, its model key and its agent policy are.
SITE_FIELDS = ("appsyncEndpoint", "openaiKeyParameter", "tenantId", "siteBucket")


def serial_scope_of(gate: Gate) -> dict[str, str]:
    """The `serialBy` an automation's limits name, for the trigger of its wake: the queue's message group is then the only thing that keeps its runs one at a time."""
    return {"serialBy": gate.serial_by} if gate.serial_by else {}


def retry_request(row: dict, gate: Gate, publication: dict) -> dict:
    """The request that starts a deferred row: the request it was deferred with, its wake key built again, the governing automation's limit, and
    where the site is as the router's publication says it is **now**. A row can wait for days; a site's tenant, bucket or key that was set while it
    waited must reach it (PPY-c33768: eight rulings deferred before Distinctive Mark's router config named its tenant were all refused
    `no_site_policy` when they were retried, though the config was right by then)."""
    request = {key: value for key, value in plain_numbers(row["request"]).items() if key not in SITE_FIELDS}
    request.update({key: publication[key] for key in ("appsyncEndpoint",) if publication.get(key)})
    request.update(policy_location(publication), wakeKey=wake_key_of(row))
    request.pop("settle", None)
    if gate.automation_id:
        request["timeoutSeconds"] = gate.timeout_seconds
        request["trigger"] = {**(request.get("trigger") or {}), "automationId": gate.automation_id, **serial_scope_of(gate)}
    return request


def oldest_deferred(rows: list[dict]) -> list[dict]:
    """The deferred rows that kept their request, oldest first."""
    return sorted((row for row in rows if row.get("status") == STATUS_DEFERRED and isinstance(row.get("request"), dict)),
                  key=lambda row: str(row.get("createdAt") or ""))


def automation_of(row: dict | None) -> dict | None:
    """The gate's view of one Automation record read by its id: None when it does not exist, as for a router that finds no record."""
    if not isinstance(row, dict) or not isinstance(row.get("id"), str):
        return None
    return {"id": row["id"], "enabled": row.get("enabled") is not False, "limits": limits_of(row)}
