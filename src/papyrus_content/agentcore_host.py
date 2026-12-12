"""Running a site's wakes on Amazon Bedrock AgentCore Runtime instead of inside the runner Lambda (docs/procedure-runner.md, "Running on AgentCore").

The wake queue, the wake key, the run record, the policy, the spend brake and settling are the runner's and do not change. For a site that is
switched over, the runner Lambda stays the queue's consumer and holds the message, but does no work: it sends the queue's event to the
AgentCore runtime in one synchronous request and answers the queue with what the runtime answered. The runtime runs the same `run_wake` the
Lambda runs. A run that raises there raises here, so the message stays on the queue exactly as it does today.

One AgentCore session is one wake: the session id is a digest of the wake key, so the delivery that settles a wake reaches the session that ran it.
"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Callable, Mapping

SITES_VARIABLE = "PAPYRUS_AGENTCORE_SITES"
RUNTIME_ARN_VARIABLE = "PAPYRUS_AGENTCORE_RUNTIME_ARN"
ACCOUNT_VARIABLE = "PAPYRUS_AWS_ACCOUNT_ID"
PARTITION_VARIABLE = "PAPYRUS_AWS_PARTITION"
REGION_VARIABLE = "AWS_REGION"
SECONDS_KEPT_FOR_THE_ANSWER = 20   # the runtime stops this long before the Lambda does, so its answer always arrives and no run outlives its message
SECONDS_WITHOUT_A_DEADLINE = 840
RUNNER_FUNCTION_NAME = "papyrus-procedure-runner"
SWITCH_PARAMETER = "/papyrus/agent-runtime/switch"
LAMBDA_FUNCTION_VARIABLE = "AWS_LAMBDA_FUNCTION_NAME"
SECONDS_A_SWITCH_IS_KEPT = 60


class RunRaisedOnAgentCore(RuntimeError):
    """The runtime's run raised, or the runtime could not be reached: the wake's message must stay on the queue."""


def switch_from_environment(environment: Mapping[str, str]) -> tuple[str, frozenset[str]] | None:
    """The runtime and the switched sites when the runner's own environment names them; None when it names neither."""
    if RUNTIME_ARN_VARIABLE not in environment and SITES_VARIABLE not in environment:
        return None
    return environment.get(RUNTIME_ARN_VARIABLE) or "", sites_named(environment.get(SITES_VARIABLE))


def sites_named(text: Any) -> frozenset[str]:
    return frozenset(site.strip() for site in (text if isinstance(text, str) else "").split(",") if site.strip())


def read_switch_parameter() -> str | None:
    import boto3  # provided by the Lambda image

    client = boto3.client("ssm")
    try:
        return client.get_parameter(Name=SWITCH_PARAMETER)["Parameter"]["Value"]
    except client.exceptions.ParameterNotFound:
        return None


class Switch:
    """Which sites run on AgentCore, and in which runtime. The release writes it as one parameter (`SWITCH_PARAMETER`, the papyrus-agent-runtime
    stack); the runner reads it at most once a minute. The runner's own environment, when it names a runtime or sites, is used instead. A
    parameter that does not exist, cannot be read or is not well formed switches nothing: the wake runs in the Lambda."""

    def __init__(self, read: Callable[[], str | None] = read_switch_parameter, now: Callable[[], float] = time.time):
        self._read, self._now, self._kept, self._kept_at = read, now, ("", frozenset()), None

    def current(self, environment: Mapping[str, str]) -> tuple[str, frozenset[str]]:
        from_environment = switch_from_environment(environment)
        if from_environment is not None:
            return from_environment
        if not environment.get(LAMBDA_FUNCTION_VARIABLE):
            return "", frozenset()   # only the deployed runner reads the release's parameter; a test or a person's shell asks nothing of the account
        if self._kept_at is None or self._now() - self._kept_at >= SECONDS_A_SWITCH_IS_KEPT:
            self._kept, self._kept_at = self._parsed(), self._now()
        return self._kept

    def _parsed(self) -> tuple[str, frozenset[str]]:
        try:
            document = json.loads(self._read() or "{}")
            runtime_arn = document.get("runtimeArn") if isinstance(document, dict) else None
            return (runtime_arn, sites_named(document.get("sites"))) if isinstance(runtime_arn, str) else ("", frozenset())
        except Exception as unreadable:
            print(json.dumps({"agentcoreSwitch": "unreadable", "error": f"{type(unreadable).__name__}: {unreadable}"}))
            return "", frozenset()


SWITCH = Switch()


def wake_and_site_of(event: Any) -> tuple[str, str] | None:
    """The wake key and the publication of a queue event, or None for anything that is not one well-formed message (the runner refuses those itself)."""
    records = event.get("Records") if isinstance(event, dict) else None
    if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
        return None
    try:
        body = json.loads(records[0].get("body") or "")
    except (TypeError, ValueError):
        return None
    wake, request = (body.get("wake"), body.get("request")) if isinstance(body, dict) else (None, None)
    if not isinstance(wake, dict) or not isinstance(request, dict):
        return None
    wake_key, site = wake.get("key"), request.get("publicationId")
    if not isinstance(wake_key, str) or not wake_key or not isinstance(site, str) or not site:
        return None
    return wake_key, site


def runtime_for(event: Any, environment: Mapping[str, str], switch: Switch | None = None) -> str | None:
    """The runtime that runs this wake, or None when it runs in the Lambda."""
    wake_and_site = wake_and_site_of(event)
    if not wake_and_site:
        return None
    runtime_arn, sites = (switch or SWITCH).current(environment)
    return runtime_arn if runtime_arn and wake_and_site[1] in sites else None


def session_id_for(wake_key: str) -> str:
    """AgentCore needs at least 33 characters from a fixed set, and a wake key may be 1000 of any: the session id is the key's SHA-256."""
    return hashlib.sha256(wake_key.encode("utf-8")).hexdigest()


def invoke_runtime(runtime_arn: str, session_id: str, payload: bytes, *, read_timeout_seconds: float) -> bytes:
    import boto3  # provided by the Lambda image
    from botocore.config import Config

    client = boto3.client("bedrock-agentcore", config=Config(read_timeout=read_timeout_seconds, retries={"max_attempts": 1}))
    response = client.invoke_agent_runtime(agentRuntimeArn=runtime_arn, runtimeSessionId=session_id, payload=payload,
                                           contentType="application/json", accept="application/json")
    return response["response"].read()


def forward(event: Any, context: Any, *, runtime_arn: str, invoke: Callable[..., bytes] = invoke_runtime,
            now: Callable[[], float] = time.time) -> dict:
    """Send the queue's event to the runtime and return the run's result. One attempt: a second would run the procedure's actions again."""
    wake_key, site = wake_and_site_of(event)
    seconds_left = context.get_remaining_time_in_millis() / 1000 if hasattr(context, "get_remaining_time_in_millis") else SECONDS_WITHOUT_A_DEADLINE
    session_id = session_id_for(wake_key)
    payload = json.dumps({"event": event, "deadlineEpoch": now() + seconds_left - SECONDS_KEPT_FOR_THE_ANSWER}).encode("utf-8")
    try:
        answer = json.loads(invoke(runtime_arn, session_id, payload, read_timeout_seconds=seconds_left))
    except Exception as unreachable:
        raise RunRaisedOnAgentCore(f"the AgentCore runtime did not answer for {site} (session {session_id}): {type(unreachable).__name__}: {unreachable}") from unreachable
    if not isinstance(answer, dict) or answer.get("raised") is not False or not isinstance(answer.get("result"), dict):
        problem = f"{answer.get('errorType')}: {answer.get('error')}" if isinstance(answer, dict) and answer.get("raised") else f"an answer that is not a run result: {str(answer)[:300]}"
        raise RunRaisedOnAgentCore(f"the run on AgentCore raised for {site} (session {session_id}): {problem}")
    print(json.dumps({"host": "agentcore", "site": site, "runtimeSessionId": session_id, "runId": answer["result"].get("runId"),
                      "runStatus": answer["result"].get("runStatus")}))
    return answer["result"]


class RuntimeContext:
    """What `run_wake` reads from a Lambda context, for a run inside the runtime: the time left and the account, region and partition."""

    def __init__(self, deadline_epoch: float, environment: Mapping[str, str], now: Callable[[], float] = time.time):
        self._deadline_epoch, self._now = deadline_epoch, now
        self.invoked_function_arn = (f"arn:{environment.get(PARTITION_VARIABLE) or 'aws'}:lambda:{environment.get(REGION_VARIABLE) or ''}:"
                                     f"{environment.get(ACCOUNT_VARIABLE) or ''}:function:{RUNNER_FUNCTION_NAME}")

    def get_remaining_time_in_millis(self) -> int:
        return max(0, int((self._deadline_epoch - self._now()) * 1000))


def run_in_runtime(payload: Any, *, run_wake: Callable[[Any, Any], dict], environment: Mapping[str, str], now: Callable[[], float] = time.time) -> dict:
    """The runtime's side of `forward`: run the wake and answer with its result, or with what it raised. It never raises itself, because an
    invocation that fails says nothing about whether the run's record exists; the answer does."""
    try:
        if not isinstance(payload, dict) or not isinstance(payload.get("event"), dict) or not isinstance(payload.get("deadlineEpoch"), (int, float)):
            raise ValueError("the payload needs the queue's event and a deadlineEpoch")
        result = run_wake(payload["event"], RuntimeContext(float(payload["deadlineEpoch"]), environment, now))
        return {"raised": False, "result": json.loads(json.dumps(result, default=str))}
    except Exception as raised:
        return {"raised": True, "errorType": type(raised).__name__, "error": str(raised)}
