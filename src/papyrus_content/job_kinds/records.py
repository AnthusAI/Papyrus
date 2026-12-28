"""The run record of a job: an ordinary ``ProcedureRun`` whose procedure is ``job:<kind>`` and whose id is numbered within its kind.

Run ``n + 1`` of a kind is created only by someone who read run ``n`` finished, and a finished run never becomes unfinished. So a kind has at most one active run at a site,
whatever the index of runs is late to show: a late index costs a second look and never a second run.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Iterable, Mapping

from .. import run_attention
from . import JobKind

RUN_MODEL = "ProcedureRun"
RUNS_OF_A_KIND_INDEX = "jobRunsByKind"
FIELDS_BEYOND_THE_BASE_LIST = "tenantId outcome outcomeReason wakeKey costUsd"
RUN_ID = re.compile(r"job-([a-z0-9-]{3,32})-([0-9]{6,9})")
QUEUED, STARTED, RUNNING = "queued", "started", "running"
COMPLETED, FAILED = "completed", "failed"
FINISHED_STATUSES = (COMPLETED, FAILED)
CANCEL_REQUESTED, CANCELED = "cancel_requested", "canceled"
SUMMARY_LIMIT = 500


def run_id_of(kind: JobKind, number: int) -> str:
    return f"job-{kind.key}-{number:06d}"


def kind_and_number(run_id: Any, kinds: Mapping[str, JobKind]) -> tuple[JobKind, int] | None:
    found = RUN_ID.fullmatch(run_id) if isinstance(run_id, str) else None
    kind = kinds.get(found.group(1)) if found else None
    return (kind, int(found.group(2))) if kind and run_id_of(kind, int(found.group(2))) == run_id else None


def is_run_of(kind: JobKind, tenant_id: str | None, row: Mapping[str, Any] | None) -> bool:
    return bool(row) and row.get("procedureKey") == kind.procedure_key and (row.get("tenantId") or None) == (tenant_id or None)


def read_run(client: Any, run_id: str) -> dict[str, Any] | None:
    return client.get_record_with_fields(RUN_MODEL, run_id, FIELDS_BEYOND_THE_BASE_LIST)


def newest_runs(client: Any, kind: JobKind, tenant_id: str | None, limit: int) -> list[dict[str, Any]]:
    """The kind's newest runs of this tenant as the index shows them, which can be a moment behind."""
    found = []
    for row in client.iterate_newest_first(RUNS_OF_A_KIND_INDEX, kind.procedure_key, page_size=limit):
        if is_run_of(kind, tenant_id, row) and kind_and_number(row.get("id"), {kind.key: kind}):
            found.append(row)
        if len(found) >= limit:
            break
    return found


def highest_number(kind: JobKind, rows: Iterable[Mapping[str, Any]]) -> int:
    return max((kind_and_number(row["id"], {kind.key: kind})[1] for row in rows), default=0)


def is_finished(row: Mapping[str, Any]) -> bool:
    return row.get("runStatus") in FINISHED_STATUSES


def cancel_was_requested(row: Mapping[str, Any] | None) -> bool:
    return bool(row) and not is_finished(row) and row.get("outcomeReason") == CANCEL_REQUESTED


def time_of(value: Any) -> datetime:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def close_run(client: Any, run_id: str, *, while_status: str, status: str, outcome: str, reason: str, summary: str, now: str, needs_a_person: bool = False) -> bool:
    """End a run that nothing is working on, only while it is still in the status that was read. False when it moved on first."""
    said = "errorSummary" if status == FAILED else "resultSummary"
    payload = {"id": run_id, "runStatus": status, "outcome": outcome, "outcomeReason": reason, said: summary[:SUMMARY_LIMIT], "finishedAt": now,
               **(run_attention.attention_fields(outcome, now) if needs_a_person else {})}
    return client.update_record_if(RUN_MODEL, payload, {"runStatus": {"eq": while_status}})
