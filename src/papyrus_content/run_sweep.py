"""The runner closes the runs that passed their time, whoever started them (PPY-e9f21f, option A).

The monitoring router closes the runs it holds a row for (`TRIGGER#`, `MANUAL#`, `STAGE#`, monitoring_router.settle_expired). A schedule's tick and an
agent definition's change wake have no row in the monitor's partition, so nothing closed them and a run that died stayed `started` for ever (probe run
4c2126f9: 20.6 hours against an 840 second timeout).

On every wake it starts, the runner reads the ProcedureRun status index for `started` runs requested before the expiry cutoff and records each one
`failed`, outcome `unknown`, reason `expired` (run_settle.settle_expired). The read is one key-condition query on the index (`runStatus` + `requestedAt`,
oldest first), never a scan, and it is bounded: at most `PAGE_LIMIT` runs per wake, the rest on the next wake.

The rule is the router's (automation_gate.expired): the run record does not keep the request's timeout, so a run is judged by the longest a run can last,
`expiry_seconds({})` (the cap, the grace and the queue's settling delivery). A run inside it is never touched; a run with an outcome is left as it is.
Only `started` runs are read: a run waiting for the budget cycle is `waiting`, not `started`. A failure here never fails the wake.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from . import automation_gate, run_settle
from .tenancy import rows_for_tenant

STARTED_INDEX = "procedureRunsStarted"
PAGE_LIMIT = 5   # runs closed per wake, oldest first; a backlog is worked off over the next wakes


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def expired_runs(client, *, now: float, limit: int = PAGE_LIMIT) -> list[dict[str, Any]]:
    """The oldest `started` runs with no outcome that are past the expiry window. One indexed, bounded read."""
    cutoff = _iso(now - automation_gate.expiry_seconds({}))
    rows = client.list_by_index(STARTED_INDEX, run_settle.STARTED, sort_condition={"le": cutoff}, max_items=limit)
    return [row for row in rows_for_tenant(run_settle.RUN_MODEL, getattr(client, "tenant_id", None), rows)
            if not row.get("outcome") and row.get("wakeKey") and row.get("procedureKey")
            and automation_gate.expired({"status": run_settle.STARTED, "startedAt": row.get("startedAt") or row.get("requestedAt")}, now=now)]


def settle_expired_runs(client, *, now: float, stamp: Callable[[], str], limit: int = PAGE_LIMIT) -> list[str]:
    """Close each expired run and return their ids. One run that cannot be closed does not stop the others, and nothing raises."""
    closed: list[str] = []
    try:
        runs = expired_runs(client, now=now, limit=limit)
    except Exception as error:
        print(f"expired runs could not be read: {type(error).__name__}: {error}")
        return closed
    for row in runs:
        request = {"procedureKey": row["procedureKey"], "wakeKey": row["wakeKey"], "trigger": {"automationId": row.get("automationId")}}
        try:
            run_settle.settle_expired(client, row["id"], request, now=stamp)
            closed.append(row["id"])
        except Exception as error:
            print(f"run {row.get('id')} could not be closed as expired: {type(error).__name__}: {error}")
    return closed
