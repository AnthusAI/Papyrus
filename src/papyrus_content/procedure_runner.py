"""The cloud procedure runner: executes a newsroom's published Tactus procedure for one request.

A request names the publication, the procedure key and the input. The queue that delivered it says which site it is for, and the site's
own record (site_runtime_record.py) says where that site is: its AppSync endpoint, tenant, bucket and the SSM parameter holding its OpenAI key. While
records are not required yet, a site without one runs on what the request carries. The runner loads the published version with its code and skill attachments,
records a ProcedureRun through the newsroom's external-execution path, runs the procedure in a child process
with a deadline inside the Lambda's own, and records the outcome. See docs/procedure-runner.md.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from . import (agent_context, agent_wakes, job_kinds, model_usage, openai_sign_in, request_meter, run_continuation, run_outcomes, run_settle, run_sweep, site_runtime_record, spend_estimates, spend_ledger,
               unusual_cost, wake_keys)
from .agent_gate import review_answers, run_context, run_end, story_write_gate
from .cloud_procedures import (
    START_PROCEDURE_RUN_MUTATION, current_cloud_procedure_version, get_cloud_procedure_definition_by_key,
    normalize_graphql_json_value, update_cloud_procedure_run_record)
from .agent_policy import Gate, PolicyGate, PolicyNotLocated, PolicyUnreadable, UnlocatedPolicy
from .agent_policy.run_gate import RunDecision
from .spend_brake import SpendBrake
from .spend_stop import SpendStop, runner_timers
from .policy_location import S3_BUCKET, ledger_site_of, policy_owner_of
from .model_cost import estimate_cost
from .site_procedures import SKILL_SORT_KEY_PREFIX
from .tenancy import TENANT_ID_ENVIRONMENT_VARIABLE, TenantError, validate_tenant_id

SECONDS_KEPT_FOR_RECORDING = 60
MAX_TIMEOUT_SECONDS = 840          # the Lambda's 15 minutes less the recording margin; an automation's limit is capped here
MAX_RECORDED_CALLS = 200
MAX_SUMMARY_CHARACTERS = 500
OUTPUT_SUMMARY_FIELDS = ("title", "summary", "next_step", "story")
APPSYNC_ENDPOINT = re.compile(r"^https://[a-z0-9]+\.appsync-api\.[a-z0-9-]+\.amazonaws\.com/graphql$")
DUPLICATE = "duplicate"   # a wake whose key already has a run record: reported, never run
SSM_PARAMETER = re.compile(r"^/[A-Za-z0-9_./-]{1,1000}$")


class ProcedureNotRunnable(Exception):
    """The request cannot run. `run_id` names the run record when one was already made (it is then marked failed)."""

    run_id: str | None = None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_request(request: dict) -> dict:
    endpoint = str(request.get("appsyncEndpoint") or "")
    key = str(request.get("procedureKey") or "")
    parameter = str(request.get("openaiKeyParameter") or "")
    if not APPSYNC_ENDPOINT.match(endpoint):
        raise ProcedureNotRunnable("appsyncEndpoint must be an AppSync GraphQL URL")
    if not key:
        raise ProcedureNotRunnable("procedureKey is required")
    if job_kinds.is_job_key(key) != isinstance(request.get("job"), dict):
        raise ProcedureNotRunnable(f"a procedureKey that starts with {job_kinds.JOB_KEY_PREFIX} is a job's, and a job is started through the staff door")
    if parameter and not SSM_PARAMETER.match(parameter):
        raise ProcedureNotRunnable("openaiKeyParameter must be an SSM parameter name")
    try:
        wake_key = wake_keys.checked(request.get("wakeKey"))
    except wake_keys.InvalidWakeKey as invalid:
        raise ProcedureNotRunnable(str(invalid)) from invalid
    if not isinstance(request.get("input") or {}, dict):
        raise ProcedureNotRunnable("input must be an object")
    tenant_id, site_bucket = request.get("tenantId"), str(request.get("siteBucket") or "")
    if tenant_id is not None:   # present means a publication tenant: a string that is a valid tenant id, never an empty or coerced value
        try:
            if not isinstance(tenant_id, str):
                raise ValueError("tenant must be a string")
            tenant_id = validate_tenant_id(tenant_id)
        except (TenantError, ValueError) as invalid:
            raise ProcedureNotRunnable("tenantId must be a valid publication tenant id") from invalid
    policy_owner = request.get("policyOwner")
    if policy_owner is not None:
        try:
            if not isinstance(policy_owner, str) or tenant_id:
                raise ValueError("a policy owner is a string, and only an untenanted site names one")
            policy_owner = validate_tenant_id(policy_owner)
        except (TenantError, ValueError) as invalid:
            raise ProcedureNotRunnable("policyOwner must be a valid site id, and only a wake with no tenantId names one") from invalid
    if site_bucket and not S3_BUCKET.match(site_bucket):
        raise ProcedureNotRunnable("siteBucket must be an S3 bucket name")
    deploy_app, deploy_branch = str(request.get("deployApp") or ""), str(request.get("deployBranch") or "")
    if (deploy_app and not re.fullmatch(r"[a-z0-9]{1,40}", deploy_app)) or (deploy_branch and not re.fullmatch(r"[A-Za-z0-9._/-]{1,255}", deploy_branch)):
        raise ProcedureNotRunnable("deployApp must be an Amplify app id and deployBranch a branch name")
    site_origin = request.get("siteOrigin")
    if site_origin is not None and not is_plain_https_origin(site_origin):
        raise ProcedureNotRunnable("siteOrigin must be a plain https origin")
    site_urls = request.get("siteUrls")
    if site_urls is not None and not isinstance(site_urls, dict):
        raise ProcedureNotRunnable("siteUrls must be the urls object of the site's projection.json")
    timeout = request.get("timeoutSeconds")
    if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, int) or timeout < 1):
        raise ProcedureNotRunnable("timeoutSeconds must be a positive whole number")
    return {"appsyncEndpoint": endpoint, "procedureKey": key, "wakeKey": wake_key, "openaiKeyParameter": parameter or None,
            "timeoutSeconds": None if timeout is None else min(timeout, MAX_TIMEOUT_SECONDS),
            "input": dict(request.get("input") or {}), "publicationId": str(request.get("publicationId") or ""),
            "tenantId": tenant_id or None, "policyOwner": policy_owner or None, "siteBucket": site_bucket or None, "deployApp": deploy_app or None, "deployBranch": deploy_branch or None, "siteOrigin": site_origin or None, "siteUrls": site_urls or None,
            "actorLabel": str(request.get("actorLabel") or "Papyrus procedure runner"),
            "trigger": request.get("trigger") if isinstance(request.get("trigger"), dict) else None,
            **({"settle": run_settle.EXPIRED} if settle_of(request) else {})}


def settle_of(request: dict) -> bool:
    """True for a wake that asks only to close its run (automation_gate.settle_request). Any other `settle` value is not a wake this runner knows."""
    settle = request.get("settle")
    if settle is None:
        return False
    if settle != run_settle.EXPIRED:
        raise ProcedureNotRunnable(f"settle must be {run_settle.EXPIRED!r}")
    return True


def load_published_procedure(client, procedure_key: str, version_id: str | None = None) -> dict[str, Any]:
    from .model_attachments import download_attachment_buffer

    try:
        definition = get_cloud_procedure_definition_by_key(client, procedure_key)
    except Exception as error:
        raise ProcedureNotRunnable(f"procedure {procedure_key} was not found: {error}") from error
    if not definition:
        raise ProcedureNotRunnable(f"procedure {procedure_key} was not found")
    if definition.get("enabled") is False:
        raise ProcedureNotRunnable(f"procedure {procedure_key} is disabled")
    version = current_cloud_procedure_version(definition)
    if not version or version.get("status") != "published":
        raise ProcedureNotRunnable(f"procedure {procedure_key} has no published current version")
    if version_id and version["id"] != version_id:
        raise ProcedureNotRunnable(f"procedure {procedure_key} was republished while the run was starting; the run record names version {version_id}")
    attachments = [entry for entry in client.list_by_index("modelAttachmentsByOwnerRoleAndSortKey", version["id"], limit=100)
                   if str(entry.get("status") or "active") == "active"]
    source = str(version.get("tactusSource") or "")
    if source.strip().startswith("attachment://"):
        code = next((entry for entry in attachments
                     if entry.get("role") == "code" and str(entry.get("sortKey") or "code") == "code"), None)
        if code is None:
            raise ProcedureNotRunnable(f"procedure {procedure_key} version {version['id']} has no code attachment")
        source = (download_attachment_buffer(client, code) or b"").decode("utf-8")
    if not re.search(r"\bProcedure\s*\{", source):
        raise ProcedureNotRunnable(f"procedure {procedure_key} version {version['id']} has no Tactus Procedure")
    skills = []
    for entry in attachments:
        sort_key = str(entry.get("sortKey") or "")
        if entry.get("role") == "code" and sort_key.startswith(SKILL_SORT_KEY_PREFIX):
            skills.append((sort_key.removeprefix(SKILL_SORT_KEY_PREFIX), download_attachment_buffer(client, entry) or b""))
    return {"definition": definition, "version": version, "source": source, "skills": skills}


def materialize(workdir: Path, source: str, skills: list[tuple[str, bytes]]) -> Path:
    """Writes the skills at their registered relative paths, so the procedure's `skills = {...}` resolve from `workdir`."""
    for relative_path, body in skills:
        relative = PurePosixPath(relative_path)
        if relative.is_absolute() or ".." in relative.parts:
            raise ProcedureNotRunnable(f"skill path {relative_path} escapes the working directory")
        target = workdir.joinpath(*relative.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    source_path = workdir / "procedure.tac"
    source_path.write_text(source, encoding="utf-8")
    return source_path


def execute_in_child(workdir: Path, source_path: Path, inputs: dict, *, timeout_seconds: float, environment: dict) -> dict:
    input_path, result_path = workdir / "input.json", workdir / "result.json"
    input_path.write_text(json.dumps(inputs), encoding="utf-8")
    command = [sys.executable, "-m", "papyrus_content.procedure_runner_child", str(source_path), str(input_path), str(result_path)]
    return run_child_process(command, result_path, workdir, timeout_seconds=timeout_seconds, environment=environment)


def run_child_process(command: list[str], result_path: Path, workdir: Path, *, timeout_seconds: float, environment: dict) -> dict:
    """Run a command that writes its outcome to ``result_path``, with a log of its model calls that survives it. A command that leaves no outcome failed."""
    usage_log = workdir / "usage.jsonl"
    environment = {**environment, model_usage.LOG_KEY: str(usage_log)}
    started = time.monotonic()
    try:
        completed = subprocess.run(command, cwd=workdir, env=environment, capture_output=True, text=True,
                                   timeout=max(timeout_seconds, 1))
    except subprocess.TimeoutExpired as error:
        return {"success": False, "error": f"timed out after {int(timeout_seconds)} s", "usage": model_usage.read_log(str(usage_log)),
                "logTail": str(error.stderr or "")[-4000:], "seconds": round(time.monotonic() - started, 1)}
    seconds = round(time.monotonic() - started, 1)
    print(completed.stdout[-20000:])
    print(completed.stderr[-20000:], file=sys.stderr)
    if result_path.is_file():
        result, logged = json.loads(result_path.read_text(encoding="utf-8")), model_usage.read_log(str(usage_log))
        if len(logged) > len(result.get("usage") or []):   # a process the child started made calls of its own: only the log has them
            result["usage"] = logged
        return {**result, "seconds": seconds}
    return {"success": False, "error": f"the procedure process exited {completed.returncode} without a result", "usage": model_usage.read_log(str(usage_log)),
            "logTail": completed.stderr[-4000:], "seconds": seconds}


def summarize_output(output: Any, seconds: float) -> str:
    details = []
    if isinstance(output, dict):
        details = [f"{field}: {output[field]}" for field in OUTPUT_SUMMARY_FIELDS if output.get(field)]
    return "; ".join([f"Completed in {seconds:g} s", *details])[:MAX_SUMMARY_CHARACTERS]


def start_run_record(client, request: dict) -> dict[str, Any]:
    """Makes the run's record from its wake key, as `started`, before anything is loaded. The newsroom derives the record's id from the
    key and creates it with a condition, so a wake already recorded comes back as `duplicate` and is not run again."""
    trigger = request.get("trigger") or {}
    try:
        data = client.graphql(START_PROCEDURE_RUN_MUTATION, {
            "procedureKey": request["procedureKey"], "wakeKey": request["wakeKey"],
            "title": trigger.get("title") or request["procedureKey"],
            "summary": trigger.get("summary") or "Started by the Papyrus procedure runner",
            "actorLabel": request["actorLabel"],
            "input": json.dumps({**request["input"], "__papyrusExecutionMode": "external_cli"})})
    except Exception as error:   # the newsroom refused: an unknown or disabled procedure. No record exists, and none is claimed.
        raise ProcedureNotRunnable(f"procedure {request['procedureKey']} could not be started: {error}") from error
    started = normalize_graphql_json_value(data.get("startNewsroomProcedureRun")) or {}
    if not started.get("runId"):
        raise ProcedureNotRunnable("the newsroom did not return a run id")
    return {"runId": started["runId"], "duplicate": bool(started.get("duplicate")), "versionId": started.get("procedureVersionId")}


def record_decision_on_started_run(client, run_id: str, request: dict, decision, *, started_at: str) -> None:
    """The run's record names the responsibility, policy version and rung it was decided under before the procedure runs, not only when it finishes.
    The site's gated write door checks each write an agent's run makes against this record, so a run whose record is still blank would have
    its first write refused as a responsibility mismatch."""
    trigger = request.get("trigger") or {}
    update_cloud_procedure_run_record(client, {
        "id": run_id, "runStatus": "started", "outcome": None, "automationId": trigger.get("automationId"),
        **run_outcomes.run_subject(trigger), **decision.run_fields(), "startedAt": started_at})


def refuse_run(client, run_id: str, error: Exception, request: dict, *, now: Callable[[], str], reason: str = run_outcomes.NOT_RUNNABLE) -> None:
    """The run record exists but the run cannot begin (the procedure cannot be loaded, the policy cannot be read, or the request names no policy):
    the record says so, so it never stays `started` for a run that never began, and it names the automation and the subject the wake was for, so
    the automation's run list shows the refusal."""
    stamp, trigger = now(), request.get("trigger") or {}
    update_cloud_procedure_run_record(client, {
        "id": run_id, "runStatus": "failed", "outcome": "failed", "outcomeReason": reason,
        "automationId": trigger.get("automationId"), **run_outcomes.run_subject(trigger),
        "startedAt": stamp, "finishedAt": stamp, "errorSummary": str(error)[:MAX_SUMMARY_CHARACTERS],
        "error": {"message": str(error)}, "attempt": 1, **kept_wake(request)})


def stored_model_key(request: dict) -> str:
    import boto3  # provided by the Lambda image

    stored = boto3.client("ssm").get_parameter(Name=request["openaiKeyParameter"], WithDecryption=True)["Parameter"]
    print_model_key_age(stored.get("LastModifiedDate"), request)
    return stored["Value"]


def print_model_key_age(key_stored_at, request: dict) -> None:
    """Each run that reads a stored model key prints the key's age, so the site is warned before a key with a fixed lifetime ends (agent_alarms.py)."""
    from . import agent_alarms

    site = str(request.get("publicationId") or "")
    if isinstance(key_stored_at, datetime) and site:
        print(agent_alarms.model_key_age_line(site, key_stored_at, datetime.now(key_stored_at.tzinfo or timezone.utc)))


def print_model_credit_refusal(error_text: str | None, request: dict, run_id: str) -> None:
    """A failed run whose error says a paid model account is out of credit, or refused the key itself, prints the matching metric line, which the site's alarms watch (agent_alarms.py)."""
    from . import agent_alarms

    account_out_of_credit = agent_alarms.paid_model_account_out_of_credit(error_text)
    site = str(request.get("publicationId") or "")
    if account_out_of_credit and site:
        print(agent_alarms.model_credit_refused_line(site, account_out_of_credit, run_id))
    account_that_refused_its_key = agent_alarms.paid_model_account_that_refused_its_key(error_text)
    if account_that_refused_its_key and site:
        print(agent_alarms.model_key_refused_line(site, account_that_refused_its_key, run_id))


def child_timeout(request: dict, seconds_available: float) -> float:
    """The child's deadline: what the Lambda has left less the recording margin, or the request's own limit if shorter."""
    room = seconds_available - SECONDS_KEPT_FOR_RECORDING
    return min(room, request["timeoutSeconds"]) if request.get("timeoutSeconds") else room


def tool_counts(tools_used: Any) -> dict[str, int]:
    """Tool name -> number of calls, from the child's `toolsUsed`. Names and counts only: never arguments or results."""
    counts: dict[str, int] = {}
    for entry in tools_used if isinstance(tools_used, list) else []:
        name = entry if isinstance(entry, str) else (entry.get("name") or entry.get("tool") or entry.get("tool_name")) if isinstance(entry, dict) else None
        if isinstance(name, str) and name:
            counts[name[:100]] = counts.get(name[:100], 0) + 1
    return counts


def usage_record(outcome: dict) -> tuple[dict | None, float | None]:
    """The usage to store on the ProcedureRun (calls plus the estimate, and the tools used by name and count) and the
    estimated cost, or (None, None) when the procedure made no model call and used no tool."""
    calls = [call for call in (outcome.get("usage") or []) if isinstance(call, dict)]
    tools = tool_counts(outcome.get("toolsUsed"))
    extra = {"toolsUsed": tools} if tools else {}
    if not calls:
        return (extra or None), None
    estimate = estimate_cost(calls)
    summary = {key: estimate[key] for key in ("complete", "unpricedModels", "unpricedCalls", "calls", "promptTokens", "completionTokens", "models")}
    tiers: dict[str, int] = {}
    for call in calls:
        if call.get("tier"):
            tiers[str(call["tier"])] = tiers.get(str(call["tier"]), 0) + 1
    if estimate["estimatedUsd"]:
        summary["estimatedUsd"] = estimate["estimatedUsd"]   # what the calls with no price count as against the budget; never part of the cost shown
    if tiers:
        summary["tiers"] = tiers   # the tier each model call was made for; the model is in `models` and on every call in `perCall`
    return {**summary, "perCall": calls[:MAX_RECORDED_CALLS], **extra}, estimate["costUsd"]


def spend_of(request: dict, decision, usage: dict | None, cost_usd: float | None) -> dict | None:
    """What the ledger needs to count this run (``unusual_cost.spend_for_run``). None when the run made no model call or names no site."""
    if not usage or not ledger_site_of(request):
        return None
    return unusual_cost.spend_for_run(tenant_id=ledger_site_of(request), responsibility=decision.responsibility,
                                      document=decision.state.document if decision.state is not None else {}, cost_usd=cost_usd,
                                      calls=usage.get("calls") or 0, unpriced_calls=usage.get("unpricedCalls", 0),
                                      estimated_usd=usage.get("estimatedUsd", 0))


def record_spend(table, client, result: dict, *, moment: datetime | None = None) -> dict | None:
    """Add a finished run's cost to the spend ledger, once, after judging it against its agent's history: an unusual cost, or one over the owner's per-run
    budget, raises one flag and stops nothing (unusual_cost.py). A run that made no model call adds nothing."""
    return unusual_cost.watch_run(table, client, result, moment=moment)


def settle_reservation(table, request: dict, result: dict, *, receive_count: int, moment: datetime | None = None, client=None) -> None:
    """After a wake is dealt with: nothing stays set aside for it. A run that was counted gave its reservation back with its cost (``spend_ledger.record_run``). One
    that ended with nothing to count gets it back here, whether it succeeded, failed, was stopped at its time limit or was refused. One whose end an earlier
    delivery recorded is counted at the cost on its run record. One that says nothing about its cost is charged what was set aside, because what it spent is not
    known. A ledger that cannot be written leaves the money set aside, which can only stop work, until the brake gives it back as stale."""
    tenant_id, run_id = ledger_site_of(request), result.get("runId")
    if table is None or not tenant_id or not run_id or result.get("waiting") or result.get("released"):
        return
    if result.get("duplicate") and receive_count < run_settle.SETTLING_RECEIPT:
        return   # another delivery of this wake has the run
    moment = moment or datetime.now(timezone.utc)
    ended_before = result.get("duplicate") or result.get("settled")
    close = spend_ledger.charge_reservation if ended_before or result.get("usageReported") is False else spend_ledger.release_reservation
    try:
        if ended_before and count_from_run_record(table, client, tenant_id, str(run_id), moment=moment):
            return
        close(table, tenant_id=tenant_id, run_id=str(run_id), moment=moment)
    except Exception as error:
        print(json.dumps({"reservationNotSettled": str(run_id), "tenantId": tenant_id, "error": type(error).__name__}))


def count_from_run_record(table, client, tenant_id: str, run_id: str, *, moment: datetime) -> bool:
    """Replace a reservation that is still held with the real cost an earlier delivery wrote on the run record. False when there is no such cost to count."""
    held = spend_ledger.held_reservation(table, tenant_id=tenant_id, run_id=run_id)
    if held is None or client is None:
        return False
    try:
        run = client.get_record_with_fields(run_settle.RUN_MODEL, run_id, "usage costUsd responsibility") or {}
    except Exception:
        return False   # a site whose API has no usage fields yet, or cannot be asked
    usage = normalize_graphql_json_value(run.get("usage"))
    if not isinstance(usage, dict) or usage.get("calls") is None or (not usage["calls"] and not run_id.startswith("job-")):
        return False
    return spend_ledger.record_run(table, tenant_id=tenant_id, responsibility=run.get("responsibility"), run_id=run_id, period=held.period,
                                   cost_usd=Decimal(str(run.get("costUsd") or 0)) + Decimal(str(usage.get("estimatedUsd") or 0)), calls=int(usage["calls"]),
                                   unpriced_calls=int(usage.get("unpricedCalls") or 0), moment=moment)


def kept_wake(request: dict) -> dict[str, Any]:
    """An agent's change wake stays on its run record (``wake``), whatever came of it, so a person can send it again: resuming sends once each subject's
    latest wake a pause stopped, and wake now sends a subject's latest wake again (``agent_poke_in.py``). A timer's tick or a person's Run now is never sent
    again, so it keeps nothing."""
    trigger = request.get("trigger") or {}
    if trigger.get("kind") != "event" or not trigger.get("automationId"):
        return {}
    return {"wake": without_steering(request)}


def without_steering(request: dict) -> dict:
    """The request as the run record keeps it: a redirect's words ride on the one wake that carries them (in its trigger, and in the input the run was given) and
    are not stored in the table (agent_poke_in.py)."""
    trigger, inputs = request.get("trigger"), request.get("input")
    if not (isinstance(trigger, dict) and "steering" in trigger) and not (isinstance(inputs, dict) and "steering" in inputs):
        return request
    kept = dict(request)
    if isinstance(trigger, dict):
        kept["trigger"] = {name: value for name, value in trigger.items() if name != "steering"}
    if isinstance(inputs, dict):
        kept["input"] = {name: value for name, value in inputs.items() if name != "steering"}
    return kept


def steering_input(request: dict) -> dict:
    """The run's input with a redirect's instruction under ``steering``, as the person wrote it, who said it and when; the input as it was when there is none."""
    steering = (request.get("trigger") or {}).get("steering")
    if not isinstance(steering, dict) or not str(steering.get("say") or "").strip():
        return request
    return {**request, "input": {**request["input"], "steering": {"say": steering["say"], "by": steering.get("by"), "at": steering.get("at")}}}


def skip_run(client, run_id: str, request: dict, decision, *, now: Callable[[], str]) -> dict:
    """The site's policy says this wake starts nothing: the record says so (a finished run that did nothing, with the reason code), names
    the responsibility, policy version and rung it was decided under, and the words say why. Nothing of the procedure is loaded."""
    stamp, trigger = now(), request.get("trigger") or {}
    update_cloud_procedure_run_record(client, {
        "id": run_id, "runStatus": "completed", "outcome": "nothing", "outcomeReason": decision.reason_code,
        "automationId": trigger.get("automationId"), **run_outcomes.run_subject(trigger), **decision.run_fields(),
        "startedAt": stamp, "finishedAt": stamp, "attempt": 1, "resultSummary": decision.reason[:MAX_SUMMARY_CHARACTERS], **kept_wake(request)})
    return {"runId": run_id, "procedureKey": request["procedureKey"], "wakeKey": request["wakeKey"], "skipped": True,
            "runStatus": "completed", "outcome": "nothing", "outcomeReason": decision.reason_code, "reason": decision.reason,
            "responsibility": decision.responsibility, "rung": decision.rung, "policyVersion": decision.policy_version, "error": None}


def stop_for_answer(client, run_id: str, request: dict, decision, answer: review_answers.ReviewAnswer, *, now: Callable[[], str]) -> dict:
    """A person's answer means this wake runs nothing: it was a rejection, or the answer was already used. The record says so (a finished run that did
    nothing, with the reason code and the person's words), and a rejection is written on the request as used by this run. Nothing of the procedure is loaded."""
    reason_code, words = answer.stop_reason()
    stamp, trigger = now(), request.get("trigger") or {}
    update_cloud_procedure_run_record(client, {
        "id": run_id, "runStatus": "completed", "outcome": "nothing", "outcomeReason": reason_code,
        "automationId": trigger.get("automationId"), **run_outcomes.run_subject(trigger), **decision.run_fields(),
        "startedAt": stamp, "finishedAt": stamp, "attempt": 1, "resultSummary": words[:MAX_SUMMARY_CHARACTERS]})
    if not answer.applied_in:
        review_answers.record_used(client, answer, run_id, decision.responsibility)
    return {"runId": run_id, "procedureKey": request["procedureKey"], "wakeKey": request["wakeKey"], "skipped": True,
            "runStatus": "completed", "outcome": "nothing", "outcomeReason": reason_code, "reason": words,
            "responsibility": decision.responsibility, "rung": decision.rung, "policyVersion": decision.policy_version, "error": None}


def policy_for(request: dict, client, s3: Callable[[], Any]) -> Gate:
    """The gate that reads this request's site policy. A request that does not say where the policy is gets the gate that refuses it: the run
    record is made first, and the refusal is recorded on it (`no_site_policy`), so the automation's run list shows it."""
    if not (policy_owner_of(request) and request.get("siteBucket")):
        return UnlocatedPolicy()   # the run is refused and recorded as a failed run, not raised before it has a record
    return PolicyGate.for_site(client, s3=s3(), bucket=request["siteBucket"], tenant_id=policy_owner_of(request))


def handoff_of(request: dict) -> dict[str, str] | None:
    """The Assignment this wake is the work of and the agent doing it, or None (agent_assignments.assignment_of_request)."""
    from . import agent_assignments

    assignment, agent = agent_assignments.assignment_of_request(request), (request.get("trigger") or {}).get("automationId")
    return {"assignment": assignment, "agent": str(agent)} if assignment and agent else None


def run_procedure_request(request: dict, *, client, policy: Gate, execute: Callable[..., dict], seconds_available: float,
                          environment: dict, now: Callable[[], str] = utc_now, workroot: Path | None = None,
                          load_context: Callable[[dict, Any], Any] | None = None, run_recorded: Callable[[str], None] | None = None, run_started: Callable[[str], None] | None = None, receive_count: int = 1,
                          schedule_continuation: Callable[[dict, str, str], None] | None = None, spend_brake: Any = None,
                          spend_stop: Any = None) -> dict:
    request = validate_request(request)
    started = start_run_record(client, request)   # the record exists, `started`, before any procedure is loaded
    run_id = started["runId"]
    if run_recorded is not None:
        try:
            run_recorded(run_id)   # the record id comes from the wake key, so the trigger row names its run before anything after this can fail (PPY-789531)
        except Exception:
            pass
    if request.get("settle") == run_settle.EXPIRED:   # a wake that only closes a run with no outcome (the router asks; run_settle.settle_expired)
        return run_settle.settle_expired(client, run_id, request, now=now)
    attempt = 1
    waiting = False   # this wake waited for the budget cycle and has come again (spend_stop.py, PPY-9376f8)
    if started["duplicate"]:   # this wake already has its run: nothing more happens for it, unless the queue says the first attempt died or it waited
        reads_record = receive_count >= run_settle.SETTLING_RECEIPT or spend_stop is not None
        existing_run = client.get_record(run_settle.RUN_MODEL, run_id) if reads_record else None
        waiting = spend_stop is not None and spend_stop.is_waiting(existing_run)
    if started["duplicate"] and not waiting:
        if not run_settle.first_attempt_died(existing_run, receive_count):
            return {"runId": run_id, "procedureKey": request["procedureKey"], "wakeKey": request["wakeKey"], "duplicate": True,
                    "runStatus": DUPLICATE, "outcome": None, "outcomeReason": None, "error": None}
        if not run_settle.safe_to_repeat(request):
            return run_settle.record_unknown(client, run_id, existing_run, request, now=now)
        attempt = run_settle.REPEAT_ATTEMPT
        if spend_brake is not None:
            spend_brake.charge_unfinished(request, run_id)   # the attempt that died may have spent what was set aside for it; this one sets aside its own
    try:
        decision = policy.decide(request)   # the site's policy is read here, before anything is loaded or run
    except PolicyUnreadable as error:
        refuse_run(client, run_id, error, request, now=now,
                   reason=run_outcomes.NO_SITE_POLICY if isinstance(error, PolicyNotLocated) else run_outcomes.POLICY_UNREADABLE)
        not_started = ProcedureNotRunnable(str(error))
        not_started.run_id = run_id
        raise not_started from error
    if not decision.start:
        if waiting:
            spend_stop.clear_wait(client, run_id)
        return skip_run(client, run_id, request, decision, now=now)
    answer = None
    if decision.state is not None and decision.responsibility:   # an agent woken by a person's answer to its review request reads the answer again (PPY-ecf852)
        try:
            answer = review_answers.answer_of(client, request)
        except review_answers.AnswerUnreadable as error:
            refuse_run(client, run_id, error, request, now=now, reason=review_answers.ANSWER_UNREADABLE)
            not_started = ProcedureNotRunnable(str(error))
            not_started.run_id = run_id
            raise not_started from error
        if answer is not None and not answer.continues_the_work:
            return stop_for_answer(client, run_id, request, decision, answer, now=now)
        if answer is not None:
            request = {**request, "input": {**request["input"], review_answers.REVIEW_INPUT_KEY: answer.as_input()}}
    if decision.state is not None and decision.responsibility:   # a person's redirect reaches the run that it woke as steering (PPY-e6f31e)
        request = steering_input(request)
    estimate_usd = spend_estimates.estimated_usd(spend_estimates.PROCEDURE_RUN)
    stop = spend_brake.stop_for(request, decision, estimate_usd=estimate_usd) if spend_brake is not None else None
    held = spend_stop.settle(client, run_id, request, decision, stop, waiting=waiting) if spend_stop is not None else None
    if held is None and stop is None and spend_brake is not None:
        stop = spend_brake.reserve(request, decision, run_id, estimate_usd=estimate_usd)
        held = spend_stop.settle(client, run_id, request, decision, stop, waiting=False) if stop is not None and spend_stop is not None else None
    if held is not None:   # at the budget a paid wake waits for the next cycle, or this wake released the waiting ones
        return held
    if stop is not None:
        print(json.dumps({"spendBrake": stop.reason_code, "tenantId": request.get("tenantId"), "runId": run_id, "wakeKey": request.get("wakeKey")}))
        return skip_run(client, run_id, request, RunDecision(False, decision.responsibility, decision.rung, decision.policy_version, stop.reason_code, stop.reason), now=now)
    loaded = None
    if load_context is not None and decision.state is not None and decision.responsibility:   # every agent's run starts from the standard context pack and the site's instructions (PPY-dd0653)
        try:
            loaded = load_context(request, decision)
        except agent_context.ContextUnreadable as error:
            refuse_run(client, run_id, error, request, now=now, reason=error.code)
            not_started = ProcedureNotRunnable(str(error))
            not_started.run_id = run_id
            raise not_started from error
    started_at = now()
    handoff = handoff_of(request) if decision.state is not None else None   # an agent's run for an Assignment another responsibility filed (PPY-51f96f)
    if handoff:
        from . import agent_assignments

        agent_assignments.begin(client, handoff["assignment"], handoff["agent"], now=started_at)   # the run record is the claim; this makes it visible on the Assignment
    if decision.state is not None and decision.responsibility:
        record_decision_on_started_run(client, run_id, request, decision, started_at=started_at)
    if run_started is not None:
        try:
            run_started(run_id)   # lets the trigger row name its run while it is still running
        except Exception:
            pass
    try:
        procedure = load_published_procedure(client, request["procedureKey"], started["versionId"])
    except ProcedureNotRunnable as error:
        refuse_run(client, run_id, error, request, now=now)
        if handoff:   # the claimed Assignment must not be left looking in hand
            agent_assignments.finish(client, handoff["assignment"], handoff["agent"], run_id=run_id, outcome="failed", reason=run_outcomes.NOT_RUNNABLE,
                                     summary=None, error=str(error), now=now())
        error.run_id = run_id
        raise
    workdir = Path(tempfile.mkdtemp(prefix="papyrus-procedure-", dir=workroot))
    conduct = None
    try:
        source_path = materialize(workdir, procedure["source"], procedure["skills"])
        timeout = child_timeout(request, seconds_available)
        environment = {**environment, run_context.DEADLINE_KEY: str(time.time() + timeout)}   # every child may read when it will be stopped and stop itself safely before
        conduct_log = workdir / "conduct.jsonl"
        environment = {**environment, story_write_gate.CONDUCT_LOG_KEY: str(conduct_log)}   # every answer the gate gives a tool, and each write or would-do, is written here and put on the run record when the run ends
        if decision.state is not None and decision.responsibility:   # an agent's run: the child gets the policy it was decided under and its deadline
            environment = {**environment, **run_context.to_environment(run_id, decision.responsibility, decision.state, time.time() + timeout)}
        if loaded is not None:   # and the context it was given, in a file it can read
            (workdir / agent_context.CONTEXT_FILE).write_text(loaded.file_body(), encoding="utf-8")
            environment = {**environment, agent_context.CONTEXT_FILE_KEY: str(workdir / agent_context.CONTEXT_FILE)}
        outcome = execute(workdir, source_path, request["input"], timeout_seconds=timeout, environment=environment)
        refused = story_write_gate.refused_operations(conduct_log)
        conduct = story_write_gate.conduct_of(conduct_log)
        if (refused or conduct) and outcome.get("success"):
            if not isinstance(outcome.get("output"), dict):
                outcome = {**outcome, "success": False, "error": f"The gate answered {', '.join(refused) or 'the run'} and the run's output could not carry it to the run record."}
            else:
                outcome = {**outcome, "output": story_write_gate.with_refusals(outcome["output"], conduct_log)}
    except Exception as error:
        outcome = {"success": False, "error": f"{type(error).__name__}: {error}", "seconds": 0}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    output = outcome.get("output")
    if conduct and not outcome.get("success"):
        output = {"conduct": conduct}   # a run that failed still says what it asked the gate and what it wrote or would have written
    gate = None
    if outcome.get("success") and decision.state is not None and decision.responsibility:
        gate = run_end.settle(client, decision.state, decision.responsibility, run_id, output,   # the gate's answers; a person's needed answer is `asked`
                              approvals=answer.approvals if answer is not None else None)
    if gate is not None:
        output = {**output, "gate": gate.record}   # every answer, in order, on the run record
    if gate is not None and gate.error:
        ended = run_outcomes.finished_outcome(False, None, gate.error) | {"outcomeReason": run_end.REVIEW_REQUEST_FAILED}
    elif gate is not None and gate.blocked and gate.declaration is None:
        ended = run_outcomes.finished_outcome(False, None, f"The run asked for {', '.join(gate.blocked)}, which no agent may do.") | {"outcomeReason": run_end.GATE_BLOCKED}
    else:
        ended = run_outcomes.finished_outcome(bool(outcome.get("success")), {**output, **gate.declaration} if gate and gate.declaration else output, outcome.get("error"))
    ended = continue_or_fail(ended, output, request, run_id, schedule_continuation)
    succeeded = ended["runStatus"] == "completed"
    if not succeeded:
        print_model_credit_refusal(ended.get("error"), request, run_id)
    usage, cost_usd = usage_record(outcome)
    trigger = request.get("trigger") or {}
    record = {
        "id": run_id, "runStatus": ended["runStatus"], "outcome": ended["outcome"], "outcomeReason": ended["outcomeReason"],
        "automationId": trigger.get("automationId"), **run_outcomes.run_subject(trigger), **decision.run_fields(),
        "startedAt": started_at, "finishedAt": now(), "attempt": attempt,
        "resultSummary": summarize_output(output, outcome.get("seconds", 0)) if succeeded else None,
        "errorSummary": None if succeeded else ended["error"][:MAX_SUMMARY_CHARACTERS],
        "output": agent_context.with_record(output if succeeded or gate is not None or conduct else None, loaded),   # a run the gate stopped, or that failed after it answered, keeps its answers; an agent's run names what it read
        "error": None if succeeded else {"message": ended["error"], "logTail": outcome.get("logTail")}, **kept_wake(request)}
    cost_recorded = usage is not None
    try:
        update_cloud_procedure_run_record(client, {**record, "usage": usage, "costUsd": cost_usd} if cost_recorded else record)
    except Exception:
        if not cost_recorded:
            raise
        # A site backend that predates the usage fields refuses them; the run's outcome must still be recorded.
        cost_recorded = False
        update_cloud_procedure_run_record(client, record)
    if answer is not None and succeeded:
        review_answers.record_used(client, answer, run_id, decision.responsibility)   # the request names the run that used its answer
    if handoff:
        agent_assignments.finish(client, handoff["assignment"], handoff["agent"], run_id=run_id, outcome=ended["outcome"], reason=ended["outcomeReason"],
                                 summary=record["resultSummary"], error=None if succeeded else ended["error"], now=record["finishedAt"])
    return {"runId": run_id, "procedureKey": request["procedureKey"], "wakeKey": request["wakeKey"], "versionId": procedure["version"]["id"],
            **decision.run_fields(), "responsibility": decision.responsibility, "spend": spend_of(request, decision, usage, cost_usd),
            "usageReported": "usage" in outcome or not outcome.get("success"),
            "runStatus": ended["runStatus"], "outcome": ended["outcome"], "outcomeReason": ended["outcomeReason"],
            "seconds": outcome.get("seconds"),
            "error": None if succeeded else ended["error"], "costUsd": cost_usd, "costRecorded": cost_recorded and "calls" in (usage or {}),
            "output": output if succeeded or gate is not None or conduct else None}


def continue_or_fail(ended: dict, output: Any, request: dict, run_id: str, schedule_continuation: Callable[[dict, str, str], None] | None) -> dict:
    """A finished run that asked for a continuation has its timer set before its record is written. A run that asked for one it cannot have is `failed`."""
    if ended["outcome"] != "acted":
        return ended
    try:
        due_at = run_continuation.requested_time(output)
        if due_at is None:
            return ended
        following = run_continuation.next_request(request, run_id, due_at)
        if schedule_continuation is None:
            raise run_continuation.ContinuationError(run_continuation.NOT_SCHEDULED, "this runner has no timer service to continue the run with")
        try:
            schedule_continuation(following, due_at, run_id)
        except Exception as error:
            raise run_continuation.ContinuationError(run_continuation.NOT_SCHEDULED, f"the continuation could not be scheduled: {error}") from error
    except run_continuation.ContinuationError as refused:
        return run_outcomes.finished_outcome(False, None, str(refused)) | {"outcomeReason": refused.reason}
    return ended


def continuation_scheduler(request: dict, context: Any) -> Callable[[dict, str, str], None]:
    """The runner's way to set a continuation's timer, built when a run asks for one: the account and partition come from the function's own ARN."""
    from .follow_up_timers import FollowUpTimers

    def schedule(following: dict, due_at: str, run_id: str) -> None:
        arn_parts = context.invoked_function_arn.split(":")
        timers = FollowUpTimers.for_site(request["publicationId"], account=arn_parts[4], region=arn_parts[3], partition=arn_parts[1])
        timers.schedule_continuation(following, due_at=due_at, record_id=run_id)

    return schedule


def child_environment(request: dict, openai_api_key: str | None) -> dict:
    environment = {key: value for key, value in os.environ.items() if not key.startswith("PAPYRUS_GRAPHQL_")
                   and key != TENANT_ID_ENVIRONMENT_VARIABLE}
    environment.update(PAPYRUS_GRAPHQL_ENDPOINT=request["appsyncEndpoint"], PAPYRUS_GRAPHQL_AUTH="iam", HOME="/tmp",
                       PYTHONUNBUFFERED="1")
    if request.get("tenantId"):
        environment[TENANT_ID_ENVIRONMENT_VARIABLE] = request["tenantId"]
    if request.get("procedureKey"):
        environment[request_meter.ENV_CALLER] = f"stage:{request['procedureKey']}"   # the stage's own requests are attributed to it
    if openai_api_key:
        environment["OPENAI_API_KEY"] = openai_api_key
    # Where the site's own store is, for a procedure that reads a site document (the announce agent reads the lists' settings). Never inherited from the runner's own process.
    environment.pop("PAPYRUS_SITE_BUCKET", None)   # the tenant id above is the request's own or absent; the bucket only goes with a tenant
    if policy_owner_of(request) and request.get("siteBucket"):
        environment["PAPYRUS_SITE_BUCKET"] = request["siteBucket"]
    # The site's public address, for a procedure that links to a Story (the announce agent's X post). Only a plain https origin is passed on.
    # The site's broadcast function, for a procedure that posts to X (the announce agent): named after the publication, which is the notifications plugin's site id.
    environment.pop("X_BROADCAST_FUNCTION", None)
    publication = str(request.get("publicationId") or "")
    if re.fullmatch(r"[a-z0-9-]{1,40}", publication):
        environment["X_BROADCAST_FUNCTION"] = f"papyrus-notifications-broadcast-{publication}"
    # The site whose follow-up timers a procedure sets (a Delivery's release and lock times, a soft review's deadline): the schedule group and wake queue are named from it.
    # The account and partition come from the runner's own environment (papyrus-procedure-runner.yaml).
    environment.pop("PAPYRUS_AGENT_PUBLICATION_ID", None)
    if re.fullmatch(r"[A-Za-z0-9._-]{1,64}", publication):
        environment["PAPYRUS_AGENT_PUBLICATION_ID"] = publication
    environment.pop("PAPYRUS_CMS_AMPLIFY_APP_ID", None)
    environment.pop("PAPYRUS_CMS_BRANCH", None)
    if request.get("deployApp") and request.get("deployBranch"):   # the site's own deploy app, for the hygiene sweep's read of its newest deploy; never the runner's own
        environment.update(PAPYRUS_CMS_AMPLIFY_APP_ID=request["deployApp"], PAPYRUS_CMS_BRANCH=request["deployBranch"])
    environment.pop("SITE_ORIGIN", None)
    if is_plain_https_origin(request.get("siteOrigin")):
        environment["SITE_ORIGIN"] = request["siteOrigin"]
    # The site's URL settings, which name a Story's page before the page is in the sitemap (story_address). Never inherited from the runner's own process.
    environment.pop("SITE_URLS_JSON", None)
    if isinstance(request.get("siteUrls"), dict) and request["siteUrls"]:
        environment["SITE_URLS_JSON"] = json.dumps(request["siteUrls"])
    return environment


def is_plain_https_origin(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"https://[A-Za-z0-9.-]+(:[0-9]+)?", value) is not None


def name_trigger_run(table, trigger: dict | None, run_id: str) -> None:
    """Names the run on its trigger row as soon as the run record exists, and changes nothing else on the row: a run that dies before the policy gate leaves a
    row that still links to its record (PPY-789531). The status stays as it was until the run is past the gate (``record_trigger_run``)."""
    if table is None or not trigger or not trigger.get("pk") or not trigger.get("sk"):
        return
    table.update_item(Key={"pk": trigger["pk"], "sk": trigger["sk"]}, UpdateExpression="SET runId = :r", ExpressionAttributeValues={":r": run_id})


def record_trigger_run(table, trigger: dict | None, run_id: str) -> None:
    """Marks the row running once the policy gate has let the run begin, so a run in progress is linked to its automation."""
    if table is None or not trigger or not trigger.get("pk") or not trigger.get("sk"):
        return
    table.update_item(Key={"pk": trigger["pk"], "sk": trigger["sk"]},
                      UpdateExpression="SET #s = :s, runId = :r, runStartedAt = :t", ExpressionAttributeNames={"#s": "status"},
                      ExpressionAttributeValues={":s": "running", ":r": run_id, ":t": utc_now()})


def record_trigger_outcome(table, trigger: dict | None, result: dict) -> None:
    if table is None or not trigger or not trigger.get("pk") or not trigger.get("sk"):
        return
    table.update_item(Key={"pk": trigger["pk"], "sk": trigger["sk"]},
                      UpdateExpression="SET #s = :s, runId = :r, finishedAt = :f, runError = :e, outcome = :o, outcomeReason = :w",
                      ExpressionAttributeNames={"#s": "status"},
                      ExpressionAttributeValues={":s": result.get("runStatus") or "failed", ":r": result.get("runId"),
                                                 ":f": utc_now(), ":e": result.get("error"),
                                                 ":o": result["outcome"], ":w": result.get("outcomeReason")})


def record_rejected_site(open_table: Callable[[], Any], request: dict, rejected: agent_wakes.WakeSiteRejected) -> None:
    """The failed outcome of a wake refused for its site: always in the runner's log, and on the trigger row when that row is the queue's own site's.
    Nothing is written to the site the message declares, and no other row the message names is touched, because the message is not trusted."""
    result = {"runStatus": "notRunnable", "runId": None, "outcome": "failed", "outcomeReason": run_outcomes.WAKE_SITE_REJECTED, "error": str(rejected)}
    print(json.dumps({**result, "wakeKey": request.get("wakeKey"), "queueSite": rejected.queue_site}))
    trigger = request.get("trigger") if isinstance(request.get("trigger"), dict) else {}
    row_kind, _, rest = str(trigger.get("sk") or "").partition("#")
    row_publication = rest.partition("#")[0]
    if rejected.queue_site and row_kind == "TRIGGER" and re.search("[A-Za-z0-9]", row_publication) and agent_wakes.site_id(row_publication) == rejected.queue_site:
        record_trigger_outcome(open_table(), trigger, result)
    elif rejected.queue_site and row_kind == "MANUAL" and str(trigger.get("pk") or "").startswith("MONITOR#"):
        table = open_table()
        stored = table.get_item(Key={"pk": trigger["pk"], "sk": trigger["sk"]}).get("Item") if table is not None else None
        if stored and re.search("[A-Za-z0-9]", str(stored.get("publicationId") or "")) and agent_wakes.site_id(stored["publicationId"]) == rejected.queue_site:
            record_trigger_outcome(table, trigger, result)   # a Run-now row names its publication itself, so only the queue's own site's row is written


def frees_a_slot(result: dict) -> bool:
    """A run that started has ended (it loaded its procedure, whatever came of it), or a dead run was closed (`expired`). A wake the policy skipped or
    refused, a duplicate, or a run waiting for its budget frees nothing: the next deferred item would meet the same answer."""
    return bool(result.get("expired") or result.get("versionId"))


def router_publication(table, monitor_id: str, publication_id: Any) -> dict | None:
    """The router's publication entry for a monitor trigger as the router config says it is now (one read of its config row): where the site is."""
    from .automation_gate import ROUTER_CONFIG_SK

    config = table.get_item(Key={"pk": f"MONITOR#{monitor_id}", "sk": ROUTER_CONFIG_SK}).get("Item") or {}
    return next((entry for entry in config.get("publications") or [] if entry.get("publicationId") == publication_id), None)


def start_next_deferred(table, client, trigger: dict | None, *, send: Callable[[dict], None], now: float | None = None) -> dict | None:
    """A slot of this monitor trigger's automation is free: start its oldest deferred item through the router's own gate (automation_gate.decide over
    the trigger and Run now rows), instead of leaving it for the router's next scheduled pass (PPY-c2763e). One item per freed slot. The row is claimed
    with a condition (still `deferred`), so the router's sweep and this never start it twice. Never raises: the run's outcome is already recorded."""
    from . import automation_gate as ag

    try:
        if table is None or not isinstance(trigger, dict) or trigger.get("kind") != "monitor":
            return None
        monitor_id, sort_key = str(trigger.get("monitorId") or ""), str(trigger.get("sk") or "")
        if not monitor_id or trigger.get("pk") != f"MONITOR#{monitor_id}" or not sort_key.startswith("TRIGGER#"):
            return None
        prefix = sort_key[:sort_key.rfind("#") + 1]   # TRIGGER#<publication>#<procedure>#
        automation_id = trigger.get("automationId")
        automation = ag.automation_of(client.get_record("Automation", automation_id)) if automation_id else None
        rows = ag.query_prefix(table, monitor_id, prefix) + (ag.query_prefix(table, monitor_id, ag.manual_prefix(automation_id)) if automation_id else [])
        waiting = ag.oldest_deferred(rows)
        if not waiting:
            return None
        gate = ag.decide(automation, rows, now=time.time() if now is None else now)
        if gate.action != "start":
            return None   # still full, or the automation was disabled: the router's sweep settles those rows
        row = waiting[0]
        publication = router_publication(table, monitor_id, row.get("publicationId"))
        if publication is None:
            return None   # the router no longer delivers to this publication: the row waits, as it does for the router's own sweep
        request = ag.retry_request(row, gate, publication)   # numbers made plain: the wake is JSON and its timeout a whole number
        stamp = utc_now()
        try:
            table.update_item(Key={"pk": row["pk"], "sk": row["sk"]}, ConditionExpression="#s = :deferred",
                              UpdateExpression="SET #s = :starting, retriedAt = :t REMOVE reason", ExpressionAttributeNames={"#s": "status"},
                              ExpressionAttributeValues={":deferred": ag.STATUS_DEFERRED, ":starting": "starting", ":t": stamp})
        except Exception as error:   # someone else claimed it first (the router's sweep): nothing to do
            if "ConditionalCheckFailed" in type(error).__name__ or "ConditionalCheckFailed" in str(error):
                return None
            raise
        try:
            send(request)
        except Exception as error:
            table.update_item(Key={"pk": row["pk"], "sk": row["sk"]}, UpdateExpression="SET #s = :failed, #e = :e",
                              ExpressionAttributeNames={"#s": "status", "#e": "error"},
                              ExpressionAttributeValues={":failed": "startFailed", ":e": f"{type(error).__name__}: {error}"[:500]})
            return None
        table.update_item(Key={"pk": row["pk"], "sk": row["sk"]}, UpdateExpression="SET #s = :started, startedAt = :t, #r = :r",
                          ExpressionAttributeNames={"#s": "status", "#r": "request"},
                          ExpressionAttributeValues={":started": "started", ":t": stamp, ":r": request})
        return {"started": row["sk"], "wakeKey": request["wakeKey"]}
    except Exception as error:
        print(f"the next deferred item could not be started: {type(error).__name__}: {error}")
        return None


@request_meter.metered_handler("procedure-runner")
def handler(event, context):
    """Lambda entry point: the consumer of the site's wake queue. A site switched to AgentCore has its wake run there (agentcore_host.py) while this
    function holds the message; every other site's wake runs here. Either way the answer to the queue is `run_wake`'s. Invoked under its `check` alias it
    runs no wake: it only checks a procedure's source (procedure_source_check.py)."""
    from . import agentcore_host, procedure_source_check

    if procedure_source_check.is_check_invocation(context):
        return procedure_source_check.answer_check_request(event)
    runtime_arn = agentcore_host.runtime_for(event, os.environ)
    if runtime_arn:
        return agentcore_host.forward(event, context, runtime_arn=runtime_arn)
    return run_wake(event, context)


def serve_the_requests_site(request: dict) -> None:
    os.environ.update(PAPYRUS_GRAPHQL_ENDPOINT=request["appsyncEndpoint"], PAPYRUS_GRAPHQL_AUTH="iam")
    # A warm worker may have served a different publication. Scope parent reads
    # and post-run triggers too, and clear tenant context for dedicated sites.
    os.environ.pop(TENANT_ID_ENVIRONMENT_VARIABLE, None)
    if request.get("tenantId"):
        os.environ[TENANT_ID_ENVIRONMENT_VARIABLE] = request["tenantId"]


def run_wake(event, context):
    """One wake from the site's wake queue (docs/procedure-runner.md), one message at a time. The message stays on the
    queue, hidden, for the whole run. Returning deletes it, and this returns only once the wake's run record exists and is finished, or is the
    record of an earlier delivery of the same wake. Raising leaves it: the queue delivers it once more, then moves it to the dead-letter queue."""
    import boto3  # provided by the Lambda image

    from .graphql_authoring import PapyrusGraphQLAuthoringClient

    request = agent_wakes.request_from_event(event)   # a message that is not a well-formed wake raises, and nothing is recorded
    table_name = os.environ.get("TRIGGER_TABLE_NAME")

    def open_table():
        return boto3.resource("dynamodb").Table(table_name) if table_name else None

    try:
        queue_site = agent_wakes.require_the_queues_site(event, request)   # before anything of the request is used: the runner serves every site in the account
        request = site_runtime_record.RECORDS.request_at_its_site(request, queue_site, required="job" in request)   # where the site is comes from its own record when it has one
    except agent_wakes.WakeSiteRejected as rejected:
        record_rejected_site(open_table, request, rejected)
        raise
    if "job" in request:   # a job a person started through the staff door: its run record exists, and no procedure is loaded for it
        from .job_kinds.runner import run_job

        return run_job(request, event, context, open_table())
    if isinstance(request.get("imageRound"), dict):   # a recorded round of pictures to make (images/round_wake.py): no procedure, no run record, the round is the record
        from .images import round_wake

        return round_wake.run_wake(request, event, context)
    if isinstance(request.get("withdrawPost"), dict):   # a sent X post to delete for a lane that holds no X channel (announcements/withdraw_wake.py): the Delivery is the record
        from .announcements import withdraw_wake

        return withdraw_wake.run_wake(request, event, context)
    table = open_table()
    trigger = request.get("trigger") if isinstance(request.get("trigger"), dict) else None
    client = None   # a run that spent anything had a client; a wake refused before one existed has no spend to record
    try:
        request = validate_request(request)
        openai_api_key = None
        if request["openaiKeyParameter"]:
            try:
                openai_api_key = openai_sign_in.openai_credential(request, lambda: stored_model_key(request))
            except openai_sign_in.FederatedSignInFailed as failed:
                raise ProcedureNotRunnable(f"The run could not sign in to OpenAI by federation, and the stored key is never tried instead: {failed}") from failed
        serve_the_requests_site(request)
        client = PapyrusGraphQLAuthoringClient()
        run_sweep.settle_expired_runs(client, now=time.time(), stamp=utc_now)   # closes runs past their time that no router row holds (PPY-e9f21f); never raises
        policy = policy_for(request, client, lambda: boto3.client("s3"))
        seconds_available = context.get_remaining_time_in_millis() / 1000 if hasattr(context, "get_remaining_time_in_millis") else 840
        result = run_procedure_request(request, client=client, policy=policy, execute=execute_in_child,
                                       seconds_available=seconds_available,
                                       environment=child_environment(request, openai_api_key), workroot=Path("/tmp"),
                                       load_context=lambda request, decision: agent_context.load_for_run(client, request, decision),
                                       run_recorded=lambda run_id: name_trigger_run(table, trigger, run_id),
                                       run_started=lambda run_id: record_trigger_run(table, trigger, run_id),
                                       receive_count=agent_wakes.receive_count(event),
                                       schedule_continuation=continuation_scheduler(request, context), spend_brake=SpendBrake(table),
                                       spend_stop=SpendStop(timers=runner_timers(context), send=agent_wakes.wake_sender()))
    except ProcedureNotRunnable as error:
        result = {"runStatus": "notRunnable", "runId": error.run_id, "outcome": "failed", "outcomeReason": run_outcomes.NOT_RUNNABLE,
                  "error": str(error)}
        if error.run_id is None:
            # No run record exists for this wake, so the message must not be deleted: the trigger row says why, and the error leaves the message on the queue.
            record_trigger_outcome(table, trigger, result)
            raise
    print(json.dumps(result, default=str))
    if result.get("duplicate"):
        settle_reservation(table, request, result, receive_count=agent_wakes.receive_count(event), client=client)
        return result   # the first delivery of this wake already recorded its trigger row and ran what follows a run
    record_trigger_outcome(table, trigger, result)
    record_spend(table, client, result)   # after the trigger row, so a ledger error never leaves a finished run's row looking unfinished
    settle_reservation(table, request, result, receive_count=agent_wakes.receive_count(event), client=client)
    if frees_a_slot(result):
        start_next_deferred(table, client, trigger, send=agent_wakes.wake_sender())
    if result.get("skipped") or result.get("settled") or result.get("waiting") or result.get("released"):
        return result   # the policy started nothing, or the run was settled unknown: no run happened: no story is advanced and no stage trigger fires for a run that did not happen
    if table is not None and isinstance(trigger, dict) and trigger.get("event") == "story.stage_entered":
        finish_story_stage_run(table, trigger, result)
    if isinstance(trigger, dict) and str(trigger.get("event") or "").startswith("item."):
        flag_held_change_run(trigger, result)
    if table is not None:
        fire_story_triggers_after_run(table, trigger, result)
    return result


def fire_story_triggers_after_run(table, trigger: dict | None, result: dict) -> None:
    """A run completed and named a story (a tool may have created or moved it): deliver that story's stage triggers.
    Never raises: the run's outcome is already recorded."""
    try:
        from .automations import MonitoringReader, MonitoringWriter
        from .graphql_authoring import PapyrusGraphQLAuthoringClient
        from .story_triggers import deliver_after_run

        deliver_after_run(PapyrusGraphQLAuthoringClient(), trigger, result, reader=MonitoringReader(table),
                          writer=MonitoringWriter(table), invoke=agent_wakes.wake_sender())
    except Exception as error:
        print(f"story triggers could not be delivered after the run: {type(error).__name__}: {error}")


def flag_held_change_run(trigger: dict, result: dict) -> None:
    """A run an agent's change wake started held the Story: one flag says so (story_triggers.flag_held_run). Never raises: the run's outcome is already recorded."""
    try:
        from .graphql_authoring import PapyrusGraphQLAuthoringClient
        from .story_triggers import flag_held_run

        flag_held_run(PapyrusGraphQLAuthoringClient(), trigger, result)
    except Exception as error:
        print(f"the flag for a held story could not be raised: {type(error).__name__}: {error}")


def finish_story_stage_run(table, trigger: dict, result: dict) -> None:
    """A story-stage run ended: the engine advances the story or raises a review request (story_triggers.finish_stage_run).
    Never raises: the run's outcome is already recorded."""
    try:
        from .automations import MonitoringReader, MonitoringWriter
        from .graphql_authoring import PapyrusGraphQLAuthoringClient
        from .story_triggers import finish_stage_run

        from .agent_gate.door_client import GatedClient

        client = PapyrusGraphQLAuthoringClient()
        answers: list[dict] = []
        if result.get("responsibility"):   # an agent's run: the engine's own writes after it are made through the site's gated write door, under the rung the run was decided under
            client = GatedClient(client, str(result.get("runId") or ""), str(result["responsibility"]), int(result.get("policyVersion") or 0), sink=answers.append)
        try:
            finish_stage_run(client, trigger, result, reader=MonitoringReader(table), writer=MonitoringWriter(table), invoke=agent_wakes.wake_sender())
        finally:
            if answers:
                print(json.dumps({"doorWrites": answers, "runId": result.get("runId")}, default=str))
    except Exception as error:
        print(f"story stage run could not be finished: {type(error).__name__}: {error}")
