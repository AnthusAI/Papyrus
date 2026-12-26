"""Jobs on the staff door: start one, read it, list them and cancel one (docs/procedure-runner.md, "Jobs").

A job runs in the shared procedure runner. The door makes its run record first, so the caller has a real run id at once, and then puts one wake on the site's own queue. Every field
of the record and of the wake is built here from the registry (``job_kinds``), the caller's token and this function's environment. The caller gives a kind, that kind's own checked
input, and the name of the agent acting for them, and nothing they give is copied anywhere else.

Only ``job:`` runs of this site are read or changed. An id that is unknown, that belongs to another tenant or that is not a job's gets one answer, so ids cannot be probed.
The door reads no budget: the runner asks for it at the start and sets the money aside.
"""
from __future__ import annotations

import os
from datetime import timedelta
from typing import Any, Mapping

from .. import agent_wakes, automation_gate, job_kinds, site_origin, wake_keys
from ..job_kinds import JobKind, records
from ..run_settle import EXPIRED
from .door import (AUDIT_BUCKET_ENVIRONMENT_VARIABLE, AUDIT_SITE_ENVIRONMENT_VARIABLE, EDITOR, READ, SITE_API_ENVIRONMENT_VARIABLE, STAFF_DOOR, DeclaredGrant, DoorCall,
                   DoorOperation, DoorRefusal, TextField, person_and_agent)

START_OPERATION, GET_OPERATION, LIST_OPERATION, CANCEL_OPERATION = "job.start", "job.get", "job.list", "job.cancel"
WAKE_QUEUE_ENVIRONMENT_VARIABLE = "PAPYRUS_WAKE_QUEUE_URL"
JOB_WAKE_KIND = "job"
NEVER_STARTED, NOT_SENT = "never_started", "not_sent"
SECONDS_A_QUEUED_RUN_MAY_WAIT = 30 * 60
MOST_RUNS_LISTED = 20
MOST_NUMBERS_TRIED = 20
MOST_CANCEL_ATTEMPTS = 3
RUN_NOT_FOUND = "This site has no job run with that id."
RUN_RECORD_GRANTS = tuple(DeclaredGrant("appsync:GraphQL", f"site-api:{field}") for field in (
    "Query/getProcedureRun", "Query/listProcedureRunsByProcedureAndRequestedAt", "Mutation/createProcedureRun", "Mutation/updateProcedureRun"))


def registered_kind(name: str) -> JobKind:
    kinds = job_kinds.discovered_kinds()
    kind = kinds.get(name)
    if kind is None:
        raise DoorRefusal("unknown_kind", f"There is no such kind of job. The kinds are: {', '.join(sorted(kinds)) or 'none yet'}.")
    return kind


def overdue_reason(kind: JobKind, row: Mapping[str, Any], now: str) -> str | None:
    """Why an unfinished run can no longer be running, or None. The runner runs only a record that is still queued, so closing one is safe if its wake turns up late."""
    status = row.get("runStatus")
    limits = {records.QUEUED: (SECONDS_A_QUEUED_RUN_MAY_WAIT, NEVER_STARTED), records.STARTED: (automation_gate.expiry_seconds({}), EXPIRED), records.RUNNING: (kind.longest_seconds, EXPIRED)}
    seconds, reason = limits.get(status, (0, None))
    since = row.get("requestedAt") if status == records.QUEUED else row.get("startedAt") or row.get("requestedAt")
    if not reason or not seconds or not since:
        return None
    return reason if records.time_of(now) - records.time_of(since) > timedelta(seconds=seconds) else None


def close_if_overdue(client: Any, kind: JobKind, row: Mapping[str, Any], now: str) -> bool:
    reason = overdue_reason(kind, row, now)
    if reason is None:
        return False
    outcome = "failed" if reason == NEVER_STARTED else "unknown"
    summary = ("The job was never picked up, so nothing was run." if reason == NEVER_STARTED else
               "The job recorded no outcome within its time limit, so its run is closed. What it wrote before it stopped is unchecked.")
    return records.close_run(client, row["id"], while_status=row["runStatus"], status=records.FAILED, outcome=outcome, reason=reason, summary=summary, now=now)


def already_running(kind: JobKind, run_id: str) -> DoorRefusal:
    return DoorRefusal("already_running", f"A {kind.key} job is already under way at this site: {run_id}. Wait for it to end or cancel it, then start again.", run_id=run_id)


def refuse_too_many_starts(kind: JobKind, newest: list[dict[str, Any]], now: str) -> None:
    an_hour_ago = records.time_of(now) - timedelta(hours=1)
    if sum(1 for row in newest if row.get("requestedAt") and records.time_of(row["requestedAt"]) > an_hour_ago) >= kind.starts_per_hour:
        raise DoorRefusal("too_many_starts", f"The job {kind.key} was started {kind.starts_per_hour} times in the last hour, which is its limit. Try again later.")


def create_next_run(client: Any, kind: JobKind, row_of: Any, newest_number: int, now: str) -> dict[str, Any]:
    """Create the kind's next run, only after the one before it is seen finished. Losing the race for a number means looking at the run that took it."""
    number = newest_number
    for _attempt in range(MOST_NUMBERS_TRIED):
        if number:
            run_id = records.run_id_of(kind, number)
            row = records.read_run(client, run_id)
            if row is None or not (records.is_finished(row) or close_if_overdue(client, kind, row, now)):
                raise already_running(kind, run_id)
        number += 1
        payload = row_of(records.run_id_of(kind, number))
        if client.create_record_if_absent(records.RUN_MODEL, payload):
            return payload
    raise already_running(kind, records.run_id_of(kind, number))


def job_wake(call: DoorCall, kind: JobKind, run: Mapping[str, Any], checked: Mapping[str, str], facts: Mapping[str, Any]) -> dict[str, Any]:
    """The runner's request. It says who and what in words the registry and the token give, and where the site is only so that the runner can refuse a difference from its own record."""
    caller = call.caller
    _label, provenance = person_and_agent(caller, call.input.get("agent"))
    started_by = {"sub": caller.subject, "label": caller.label, "role": caller.role, "actorKind": caller.actor_kind, "agent": provenance.get("agent"),
                  "onInstructionOf": caller.on_instruction_of, "quote": caller.quote}
    place = {"publicationId": os.environ[AUDIT_SITE_ENVIRONMENT_VARIABLE], "appsyncEndpoint": os.environ.get(SITE_API_ENVIRONMENT_VARIABLE), "tenantId": call.context.tenant_id,
             "siteBucket": os.environ.get(AUDIT_BUCKET_ENVIRONMENT_VARIABLE), "siteOrigin": site_origin.from_environment(os.environ), "siteUrls": site_origin.urls_from_environment(os.environ)}
    return {
        "wakeKey": run["wakeKey"], "procedureKey": kind.procedure_key, **{name: value for name, value in place.items() if value},
        "job": {"kind": kind.key, "version": kind.version, "runId": run["id"], "input": dict(checked), "facts": dict(facts),
                "startedBy": {name: value for name, value in started_by.items() if value}},
        "trigger": {"kind": JOB_WAKE_KIND, "title": kind.summary, "summary": f"{kind.summary} Asked for by {run['requestedBy']}."[:agent_wakes.MAX_WHY_CHARACTERS],
                    "serialBy": agent_wakes.SERIAL_AGENT},
    }


def put_on_the_queue(queue_url: str, request: dict[str, Any]) -> None:
    import boto3

    agent_wakes.send_wake(boto3.client("sqs"), queue_url, request)


def start_job(call: DoorCall) -> dict[str, Any]:
    kind = registered_kind(call.input["kind"])
    job_kinds.require_caller_of_kind(kind, call.caller)
    checked = job_kinds.checked_kind_input(kind, call.input.get("input"))
    queue_url = os.environ.get(WAKE_QUEUE_ENVIRONMENT_VARIABLE)
    if not queue_url:
        raise DoorRefusal("not_available", "This site has no agents, so there is nothing here to run a job. Nothing was started.")
    client, tenant_id = call.site_client(), call.context.tenant_id
    newest = records.newest_runs(client, kind, tenant_id, MOST_RUNS_LISTED)
    refuse_too_many_starts(kind, newest, call.now)
    facts = kind.precheck(call, checked) if kind.precheck else {}
    label, _provenance = person_and_agent(call.caller, call.input.get("agent"))

    def row_of(run_id: str) -> dict[str, Any]:
        return {"id": run_id, "procedureId": kind.procedure_key, "procedureKey": kind.procedure_key, "procedureVersionId": kind.version_id, "procedureVersionNumber": kind.version,
                "runStatus": records.QUEUED, "wakeKey": wake_keys.manual_key(wake_keys.owner(None, kind.procedure_key), call.request_id), "requestedBy": label, "requestedAt": call.now,
                "newsroomFeedKey": "procedures", **({"tenantId": tenant_id} if tenant_id else {})}

    run = create_next_run(client, kind, row_of, records.highest_number(kind, newest), call.now)
    try:
        put_on_the_queue(queue_url, job_wake(call, kind, run, checked, facts))
    except Exception:   # noqa: BLE001 - whatever stopped the wake, a run with no wake would block its kind
        records.close_run(client, run["id"], while_status=records.QUEUED, status=records.FAILED, outcome="failed", reason=NOT_SENT, summary="The job could not be handed to the runner, so nothing was run.",
                          now=call.now)
        raise DoorRefusal("not_sent", f"The job could not be handed to the runner, so its run {run['id']} is closed and nothing was run. Try again.", run_id=run["id"]) from None
    return {"runId": run["id"], "kind": kind.key, "status": records.QUEUED, "requestedAt": call.now, "startedBy": label, "paid": kind.paid, "estimateUsd": float(kind.estimate_usd)}


def run_of_this_site(call: DoorCall, client: Any) -> tuple[JobKind, dict[str, Any]]:
    named = records.kind_and_number(call.input["runId"], job_kinds.discovered_kinds())
    row = records.read_run(client, call.input["runId"]) if named else None
    if named is None or not records.is_run_of(named[0], call.context.tenant_id, row):
        raise DoorRefusal("not_found", RUN_NOT_FOUND)
    return named[0], row


def may_cancel(kind: JobKind, call: DoorCall) -> bool:
    try:
        job_kinds.require_caller_of_kind(kind, call.caller)
    except DoorRefusal as refusal:
        return refusal.code == "invalid_input"
    return True


def run_shown(kind: JobKind, row: Mapping[str, Any], call: DoorCall) -> dict[str, Any]:
    finished, asked = records.is_finished(row), records.cancel_was_requested(row)
    return {"runId": row["id"], "kind": kind.key, "status": row.get("runStatus"), "outcome": row.get("outcome"), "outcomeReason": row.get("outcomeReason"), "cancelRequested": asked,
            "requestedAt": row.get("requestedAt"), "startedAt": row.get("startedAt"), "finishedAt": row.get("finishedAt"), "startedBy": row.get("requestedBy"),
            "summary": row.get("resultSummary"), "error": row.get("errorSummary"), "costUsd": row.get("costUsd"), "canCancel": not finished and not asked and may_cancel(kind, call)}


def get_job(call: DoorCall) -> dict[str, Any]:
    kind, row = run_of_this_site(call, call.site_client())
    return {"run": run_shown(kind, row, call)}


def list_jobs(call: DoorCall) -> dict[str, Any]:
    kinds = [registered_kind(call.input["kind"])] if call.input.get("kind") else list(job_kinds.discovered_kinds().values())
    limit, client = int(call.input.get("limit") or MOST_RUNS_LISTED), call.site_client()
    if limit > MOST_RUNS_LISTED:
        raise DoorRefusal("invalid_input", f"limit is a whole number from 1 to {MOST_RUNS_LISTED}.")
    found = [(row, kind) for kind in kinds for row in records.newest_runs(client, kind, call.context.tenant_id, limit)]
    found.sort(key=lambda pair: str(pair[0].get("requestedAt") or ""), reverse=True)
    return {"runs": [run_shown(kind, row, call) for row, kind in found[:limit]]}


def cancel_job(call: DoorCall) -> dict[str, Any]:
    """End a job that has not started, or ask one that has to stop at its next check. Each write holds only while the run is in the status that was read, so an outcome is never replaced."""
    client = call.site_client()
    label, _provenance = person_and_agent(call.caller, call.input.get("agent"))
    for _attempt in range(MOST_CANCEL_ATTEMPTS):
        kind, row = run_of_this_site(call, client)
        job_kinds.require_caller_of_kind(kind, call.caller)
        run_id, status = row["id"], row.get("runStatus")
        if records.is_finished(row):
            raise DoorRefusal("constraint_conflict", f"The job {run_id} has already ended, so there is nothing to cancel.", run_id=run_id)
        words = f"by {label}: {call.input['reason']}"
        if status == records.QUEUED:
            if records.close_run(client, run_id, while_status=status, status=records.COMPLETED, outcome="nothing", reason=records.CANCELED, summary=f"Canceled before it started, {words}", now=call.now):
                return {"runId": run_id, "status": records.COMPLETED, "canceled": True}
        elif records.cancel_was_requested(row) or client.update_record_if(
                records.RUN_MODEL, {"id": run_id, "outcomeReason": records.CANCEL_REQUESTED, "resultSummary": f"Canceled {words}"[:records.SUMMARY_LIMIT]}, {"runStatus": {"eq": status}}):
            return {"runId": run_id, "status": status, "cancelRequested": True}
    raise DoorRefusal("constraint_conflict", "The job moved on while it was being canceled. Read it again.")


RUN_ID_FIELD = TextField(required=True, max_length=64)

OPERATIONS = (
    DoorOperation(
        name=START_OPERATION,
        door=STAFF_DOOR,
        summary="Start one job of a registered kind on this site's runner, and get its run id.",
        handler=start_job,
        input_rule={"kind": TextField(required=True, max_length=64), "input": TextField(max_length=4000), "agent": TextField()},
        least_role=EDITOR,
        grants=(*RUN_RECORD_GRANTS, DeclaredGrant("sqs:SendMessage", "wake-queue"), DeclaredGrant("scheduler:GetSchedule", "follow-up-timers")),
    ),
    DoorOperation(
        name=GET_OPERATION,
        door=STAFF_DOOR,
        summary="Read one job run of this site.",
        handler=get_job,
        input_rule={"runId": RUN_ID_FIELD},
        least_role=EDITOR,
        effect=READ,
        grants=RUN_RECORD_GRANTS,
    ),
    DoorOperation(
        name=LIST_OPERATION,
        door=STAFF_DOOR,
        summary="List this site's newest job runs, of one kind or of every kind.",
        handler=list_jobs,
        input_rule={"kind": TextField(max_length=64), "limit": TextField(max_length=2, pattern=r"[1-9][0-9]?")},
        least_role=EDITOR,
        effect=READ,
        grants=RUN_RECORD_GRANTS,
    ),
    DoorOperation(
        name=CANCEL_OPERATION,
        door=STAFF_DOOR,
        summary="Cancel one job run of this site: at once if it has not started, else at its next check.",
        handler=cancel_job,
        input_rule={"runId": RUN_ID_FIELD, "reason": TextField(required=True, max_length=500), "agent": TextField()},
        least_role=EDITOR,
        grants=RUN_RECORD_GRANTS,
    ),
)
