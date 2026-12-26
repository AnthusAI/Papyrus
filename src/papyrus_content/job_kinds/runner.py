"""The runner's path for a job: a wake the staff door built for a run record it had already made (docs/procedure-runner.md, "Jobs").

The wake is a request to run what the record says and is trusted for nothing else. Its site is the queue's, the record must exist and agree with it, and the kind, the caller's
role and the input are checked again against this runner's own registry. The record is then claimed with a condition, so one message delivered twice runs once, and money is set
aside before anything paid runs. A job never waits for the next budget cycle: it ends and says why.

A message this cannot act on raises, so the queue delivers it once more and then keeps it in the dead-letter queue.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable, Mapping

from .. import automation_gate, job_kinds, run_bodies, run_outcomes, run_settle
from ..agent_policy import PolicyNotLocated, PolicyUnreadable
from ..agent_policy.run_gate import JobGate
from ..cloud_procedures import normalize_graphql_json_value, update_cloud_procedure_run_record
from ..door_ops.door import AGENT, PERSON, UNDECLARED, DoorCaller, DoorRefusal, person_and_agent
from ..newsroom_hold import hold_message, is_hold_refusal
from ..spend_brake import SpendBrake
from . import KNOWLEDGE_PIPELINE, JobKind, records

UNKNOWN_KIND, JOB_REFUSED, NEWSROOM_ON_HOLD = "unknown_kind", "job_refused", "newsroom_on_hold"
HANDED_OVER = "handedOver"
JOB_FIELDS = {"kind", "version", "runId", "input", "facts", "startedBy"}
NEWSROOM_HOLD_QUERY = "query JobNewsroomHold { newsroomHold }"
FIND_ATTEMPTS, FIND_PAUSE_SECONDS = 5, 2.0
SITE_FIELDS = ("publicationId", "appsyncEndpoint", "tenantId", "policyOwner", "siteBucket", "openaiKeyParameter", "siteOrigin", "siteUrls")


class JobNotRunnable(Exception):
    """The wake is not one this runner can act on, so nothing was run and nothing was written."""


@dataclass(frozen=True)
class JobServices:
    client: Any
    brake: SpendBrake
    policy: Callable[[dict], Any]
    execute: Callable[[JobKind, dict[str, Any], float], dict[str, Any]]
    now: Callable[[], str]
    pause: Callable[[float], None] = time.sleep


def job_of(request: Mapping[str, Any]) -> dict[str, Any]:
    job = request.get("job")
    if not isinstance(job, dict) or set(job) != JOB_FIELDS:
        raise JobNotRunnable("a job wake holds its kind, version, run, input, facts and who started it, and nothing else")
    if not all(isinstance(job[name], str) for name in ("kind", "runId")) or not all(isinstance(job[name], dict) for name in ("input", "facts", "startedBy")):
        raise JobNotRunnable("a job wake's fields are not of the kinds they must be")
    if request.get("procedureKey") != f"{job_kinds.JOB_KEY_PREFIX}{job['kind']}":
        raise JobNotRunnable("the job wake's procedure key and kind do not agree")
    return job


def caller_named_by(started_by: Mapping[str, Any]) -> tuple[DoorCaller, str | None]:
    actor_kind = started_by.get("actorKind")
    if actor_kind not in (PERSON, AGENT, UNDECLARED):
        raise JobNotRunnable("the job wake does not say who started it")
    caller = DoorCaller(str(started_by.get("sub") or ""), str(started_by.get("label") or ""), str(started_by.get("role") or ""), actor_kind,
                        started_by.get("onInstructionOf"), started_by.get("quote"))
    if not caller.subject or not caller.label:
        raise JobNotRunnable("the job wake does not name the person who started it")
    return caller, started_by.get("agent")


def recorded_run(client: Any, request: Mapping[str, Any], job: Mapping[str, Any], pause: Callable[[float], None]) -> dict[str, Any]:
    """The run the door recorded before it sent the wake. A read just after the write can miss it, so it is looked for again before the wake is called wrong."""
    row = None
    for attempt in range(FIND_ATTEMPTS):
        row = records.read_run(client, job["runId"])
        if row is not None:
            break
        if attempt < FIND_ATTEMPTS - 1:
            pause(FIND_PAUSE_SECONDS)
    if row is None:
        raise JobNotRunnable("the job's run record was not found")
    caller, agent = caller_named_by(job["startedBy"])
    label, _provenance = person_and_agent(caller, agent)
    expected = {"id": job["runId"], "procedureKey": request["procedureKey"], "wakeKey": request["wakeKey"], "requestedBy": label, "tenantId": request.get("tenantId") or None}
    wrong = [name for name, value in expected.items() if (row.get(name) or None) != value]
    if wrong:
        raise JobNotRunnable(f"the job wake does not agree with its run record: {', '.join(wrong)}")
    return row


def newsroom_is_held(client: Any) -> bool:
    answer = normalize_graphql_json_value((client.graphql(NEWSROOM_HOLD_QUERY, {}) or {}).get("newsroomHold"))
    if not isinstance(answer, dict) or not isinstance(answer.get("held"), bool):
        raise JobNotRunnable("whether the newsroom is on hold could not be read")
    return answer["held"]


class JobRun:
    def __init__(self, request: dict[str, Any], services: JobServices, *, receive_count: int, seconds_available: float):
        self.request, self.services, self.receive_count, self.seconds_available = request, services, receive_count, seconds_available
        self.job = job_of(request)
        self.run_id = self.job["runId"]
        self.client = services.client

    def result(self, **fields: Any) -> dict[str, Any]:
        return {"runId": self.run_id, "procedureKey": self.request["procedureKey"], "wakeKey": self.request["wakeKey"], "error": None, **fields}

    def already_dealt_with(self, row: Mapping[str, Any]) -> dict[str, Any]:
        return self.result(duplicate=True, runStatus=row.get("runStatus"), outcome=row.get("outcome"), outcomeReason=row.get("outcomeReason"))

    def close_queued(self, status: str, outcome: str, reason: str, summary: str) -> dict[str, Any]:
        """End a run nothing was done for. A hold also refuses this write; the run then stays queued and the next start or cancel closes it."""
        try:
            records.close_run(self.client, self.run_id, while_status=records.QUEUED, status=status, outcome=outcome, reason=reason, summary=summary, now=self.services.now(),
                              needs_a_person=True)
        except Exception as error:
            if not is_hold_refusal(str(error)):
                raise
        return self.result(skipped=True, runStatus=status, outcome=outcome, outcomeReason=reason, error=summary if status == records.FAILED else None)

    def finish(self, status: str, outcome: str, reason: str | None, summary: str, *, started_at: str, attempt: int, output: Any = None, error: dict[str, Any] | None = None,
               usage: dict[str, Any] | None = None, cost_usd: float | None = None, **fields: Any) -> dict[str, Any]:
        failed = status == records.FAILED
        record = {"id": self.run_id, "runStatus": status, "outcome": outcome, "outcomeReason": reason, "startedAt": started_at, "finishedAt": self.services.now(), "attempt": attempt,
                  "resultSummary": None if failed else summary[:records.SUMMARY_LIMIT], "errorSummary": summary[:records.SUMMARY_LIMIT] if failed else None,
                  "output": output, "error": error or ({"message": summary} if failed else None)}
        update_cloud_procedure_run_record(self.client, {**record, "usage": usage, "costUsd": cost_usd} if usage is not None else record)
        return self.result(runStatus=status, outcome=outcome, outcomeReason=reason, error=summary if failed else None, costUsd=cost_usd, **fields)

    def run(self) -> dict[str, Any]:
        row = recorded_run(self.client, self.request, self.job, self.services.pause)
        interrupted = row.get("runStatus") == records.STARTED and not row.get("outcome") and self.receive_count >= run_settle.SETTLING_RECEIPT
        if row.get("runStatus") != records.QUEUED and not interrupted:
            return self.already_dealt_with(row)
        kind = job_kinds.discovered_kinds().get(self.job["kind"])
        if kind is None or kind.version != self.job["version"]:
            if interrupted:
                return self.record_unknown(row)
            return self.close_queued(records.FAILED, "failed", UNKNOWN_KIND, f"This runner does not know version {self.job['version']} of the job {self.job['kind']}. Nothing was run.")
        try:
            caller, _agent = caller_named_by(self.job["startedBy"])
            job_kinds.require_caller_of_kind(kind, caller)
            checked = job_kinds.checked_kind_input(kind, self.job["input"])
        except DoorRefusal as refusal:
            if interrupted:
                return self.record_unknown(row)
            return self.close_queued(records.FAILED, "failed", JOB_REFUSED, refusal.message)
        if newsroom_is_held(self.client):
            if interrupted:
                raise JobNotRunnable("the newsroom is on hold, so the interrupted run could not be settled")
            return self.close_queued(records.COMPLETED, "nothing", NEWSROOM_ON_HOLD, f"{hold_message()} The job was not run; start it again after the hold.")
        if interrupted and not kind.safe_to_repeat:
            return self.record_unknown(row)
        started_at = self.services.now()
        if interrupted:
            if kind.paid:
                self.services.brake.charge_unfinished(self.request, self.run_id)
        elif not self.client.update_record_if(records.RUN_MODEL, {"id": self.run_id, "runStatus": records.STARTED, "startedAt": started_at}, {"runStatus": {"eq": records.QUEUED}}):
            return self.already_dealt_with(records.read_run(self.client, self.run_id) or row)
        return self.run_claimed(kind, checked, started_at=started_at, attempt=run_settle.REPEAT_ATTEMPT if interrupted else 1)

    def record_unknown(self, row: dict[str, Any]) -> dict[str, Any]:
        return {**run_settle.record_unknown(self.client, self.run_id, row, self.request, now=self.services.now), "usageReported": False}

    def run_claimed(self, kind: JobKind, checked: dict[str, str], *, started_at: str, attempt: int) -> dict[str, Any]:
        begun = {"started_at": started_at, "attempt": attempt}
        run_bodies.update_run_body(self.client, self.run_id, {"input": {"kind": kind.key, "version": kind.version, "input": checked, "facts": self.job["facts"],
                                                                      "startedBy": self.job["startedBy"], "wakeKey": self.request["wakeKey"]}}, now=started_at)
        try:
            decision = JobGate(self.services.policy(self.request), paid=kind.paid).decide(self.request)
        except PolicyUnreadable as error:
            reason = run_outcomes.NO_SITE_POLICY if isinstance(error, PolicyNotLocated) else run_outcomes.POLICY_UNREADABLE
            return self.finish(records.FAILED, "failed", reason, f"{error} Nothing was run.", skipped=True, **begun)
        if not decision.start:
            return self.finish(records.COMPLETED, "nothing", decision.reason_code, f"{decision.reason} Nothing was run.", skipped=True, **begun)
        stop = self.services.brake.stop_for(self.request, decision, estimate_usd=kind.estimate_usd)
        if stop is None and kind.paid:
            held_until = records.time_of(started_at) + timedelta(seconds=kind.longest_seconds) if kind.longest_seconds else None
            stop = self.services.brake.reserve(self.request, decision, self.run_id, estimate_usd=kind.estimate_usd, held_until=held_until)
        if stop is not None:
            return self.finish(records.COMPLETED, "nothing", stop.reason_code, f"{stop.summary or stop.reason} Nothing was run, and the job does not start by itself later.", skipped=True, **begun)
        site = {name: self.request.get(name) for name in SITE_FIELDS}
        job = {"kind": kind.key, "version": kind.version, "runId": self.run_id, "input": checked, "facts": self.job["facts"], "site": site}
        outcome = self.services.execute(kind, job, self.seconds_available)
        return self.record_outcome(kind, decision, outcome, begun)

    def record_outcome(self, kind: JobKind, decision: Any, outcome: dict[str, Any], begun: dict[str, Any]) -> dict[str, Any]:
        from ..procedure_runner import spend_of, summarize_output, usage_record

        output, stopped = outcome.get("output"), outcome.get("stopped")
        if kind.host == KNOWLEDGE_PIPELINE and outcome.get("success") and isinstance(output, dict) and output.get(HANDED_OVER) is True:
            self.client.update_record_if(records.RUN_MODEL, {"id": self.run_id, "runStatus": records.RUNNING}, {"runStatus": {"eq": records.STARTED}})
            return self.result(runStatus=records.RUNNING, outcome=None, outcomeReason=None, handedOver=True)
        usage, cost_usd = usage_record(outcome)
        if stopped:
            status, ended_as, reason, words = stopped["status"], stopped["outcome"], stopped["reason"], str(outcome.get("error"))
        else:
            ended = run_outcomes.finished_outcome(bool(outcome.get("success")), output, outcome.get("error"))
            status, ended_as, reason = ended["runStatus"], ended["outcome"], ended["outcomeReason"]
            words = str(ended["error"]) if status == records.FAILED else summarize_output(output, outcome.get("seconds", 0))
        return self.finish(status, ended_as, reason, words, output=output, error={"message": words, "logTail": outcome.get("logTail")} if status == records.FAILED else None,
                           usage=usage, cost_usd=cost_usd, spend=spend_of(self.request, decision, usage, cost_usd), usageReported=outcome.get("usageReported", True), **begun)


def execute_in_child(kind: JobKind, job: dict[str, Any], seconds_available: float, *, environment: dict[str, str], workroot: Path | None = None) -> dict[str, Any]:
    from ..procedure_runner import SECONDS_KEPT_FOR_RECORDING, run_child_process

    workdir = Path(tempfile.mkdtemp(prefix="papyrus-job-", dir=workroot))
    try:
        job_path, result_path = workdir / "job.json", workdir / "result.json"
        job_path.write_text(json.dumps(job), encoding="utf-8")
        outcome = run_child_process([sys.executable, "-m", "papyrus_content.job_kinds.child", str(job_path), str(result_path)], result_path, workdir,
                                    timeout_seconds=min(kind.timeout_seconds, seconds_available - SECONDS_KEPT_FOR_RECORDING), environment=environment)
        return {**outcome, "usageReported": result_path.is_file() or bool(outcome.get("usage"))}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def run_job(request: dict[str, Any], event: Any, context: Any, table: Any) -> dict[str, Any]:
    """The runner's entry for a wake with a ``job`` block, once the request is at the site of its queue."""
    import boto3

    from .. import agent_wakes, procedure_runner
    from ..graphql_authoring import PapyrusGraphQLAuthoringClient

    job = job_of(request)
    site_request = {**procedure_runner.validate_request(request), "job": job}
    procedure_runner.serve_the_requests_site(site_request)
    client = PapyrusGraphQLAuthoringClient()

    def execute(kind: JobKind, job_file: dict[str, Any], seconds_available: float) -> dict[str, Any]:
        parameter = site_request["openaiKeyParameter"] if kind.paid else None
        key = boto3.client("ssm").get_parameter(Name=parameter, WithDecryption=True)["Parameter"]["Value"] if parameter else None
        environment = procedure_runner.child_environment(site_request, key)
        if not key:
            environment.pop("OPENAI_API_KEY", None)
        return execute_in_child(kind, job_file, seconds_available, environment=environment, workroot=Path("/tmp"))

    services = JobServices(client, SpendBrake(table), lambda asked: procedure_runner.policy_for(asked, client, lambda: boto3.client("s3")), execute, procedure_runner.utc_now)
    receive_count = agent_wakes.receive_count(event)
    seconds_available = context.get_remaining_time_in_millis() / 1000 if hasattr(context, "get_remaining_time_in_millis") else automation_gate.MAX_TIMEOUT_SECONDS
    result = JobRun(site_request, services, receive_count=receive_count, seconds_available=seconds_available).run()
    print(json.dumps(result, default=str))
    settle_money(table, site_request, result, receive_count=receive_count, client=client)
    return result


def settle_money(table: Any, request: dict[str, Any], result: dict[str, Any], *, receive_count: int, client: Any) -> None:
    from ..procedure_runner import record_spend, settle_reservation

    if result.get("handedOver") or result.get("runStatus") == records.RUNNING:
        return
    if not result.get("duplicate"):
        record_spend(table, client, result)
    settle_reservation(table, request, result, receive_count=receive_count, client=client)
