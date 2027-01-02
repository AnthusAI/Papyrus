"""Close a monitor's waiting trigger row on purpose: ``papyrus procedures skip-trigger --monitor ttab --source ID --reason WHY`` (PPY-e6734e).

A monitor's trigger row says whether a delivered item started a procedure. A row that is `deferred` (waiting for a slot), `notRunnable` (the runner
refused it) or `startFailed` will be started again by a later sweep or when a slot frees. When the item has been dealt with another way (a person ran the
procedure by hand for it), starting it again would do the work twice. This closes such a row as `skipped`, with the reason, who skipped it and when, so
the router never starts it. It refuses a row that is running or done: a started run is closed by its own outcome, never by this.

Light on purpose (stdlib only): the row is found by one Query of the monitor's trigger rows and changed with one update that holds only while the row still
has the status it was read with."""
from __future__ import annotations

from typing import Any

from .automation_gate import STATUS_DEFERRED, STATUS_SKIPPED, query_prefix

SKIPPABLE = (STATUS_DEFERRED, "notRunnable", "startFailed")
TRIGGER_PREFIX = "TRIGGER#"


class SkipRefused(ValueError):
    """The row cannot be skipped (no such row, several of them, a status that is not waiting, or no reason)."""


def find_row(table, monitor_id: str, source_id: str) -> dict[str, Any]:
    rows = [row for row in query_prefix(table, monitor_id, TRIGGER_PREFIX) if row.get("sourceId") == source_id]
    if not rows:
        raise SkipRefused(f"monitor {monitor_id} has no trigger row for source {source_id}.")
    if len(rows) > 1:
        raise SkipRefused(f"source {source_id} has {len(rows)} trigger rows on monitor {monitor_id} (one for each procedure); skip by naming one with --procedure.")
    return rows[0]


def refuse_unless_waiting(row: dict[str, Any], source_id: str) -> None:
    status = row.get("status")
    if status == STATUS_SKIPPED:
        raise SkipRefused(f"the row for {source_id} is already skipped ({row.get('reason')}).")
    if status not in SKIPPABLE:
        raise SkipRefused(f"the row for {source_id} is {status}, not waiting: only a {', '.join(SKIPPABLE)} row can be skipped. A run that started ends with its own outcome.")


def skip_trigger_row(table, monitor_id: str, source_id: str, reason: str, *, actor: str, provenance: dict | None, now: str, apply: bool,
                     procedure: str | None = None) -> dict[str, Any]:
    reason = (reason or "").strip()
    if not reason:
        raise SkipRefused("skipping a trigger row needs a reason (--reason): it is the only record of why the item was never started.")
    if procedure:
        rows = [row for row in query_prefix(table, monitor_id, TRIGGER_PREFIX) if row.get("sourceId") == source_id and row.get("procedureKey") == procedure]
        if not rows:
            raise SkipRefused(f"monitor {monitor_id} has no trigger row for source {source_id} and procedure {procedure}.")
        row = rows[0]
    else:
        row = find_row(table, monitor_id, source_id)
    refuse_unless_waiting(row, source_id)
    status = row["status"]
    result = {"monitor": monitor_id, "sourceId": source_id, "sk": row["sk"], "from": status, "to": STATUS_SKIPPED, "reason": reason, "skippedBy": actor, "applied": apply}
    if not apply:
        return result
    try:
        table.update_item(Key={"pk": row["pk"], "sk": row["sk"]}, ConditionExpression="#s = :was",
                          UpdateExpression="SET #s = :skipped, #r = :reason, skippedBy = :by, skippedAt = :at, skippedProvenance = :prov",
                          ExpressionAttributeNames={"#s": "status", "#r": "reason"},
                          ExpressionAttributeValues={":was": status, ":skipped": STATUS_SKIPPED, ":reason": reason, ":by": actor, ":at": now, ":prov": provenance or {}})
    except Exception as error:
        if "ConditionalCheckFailed" in type(error).__name__ or "ConditionalCheckFailed" in str(error):
            raise SkipRefused(f"the row for {source_id} changed while it was being skipped; read it again.") from error
        raise
    return result
