"""The gated write door: the site's one server-side place where an agent's record write is checked against the gate and then made (PPY-eece43, slice E3).

The procedure runner's role may call every field of a site's API, so a tool that forgot to ask the gate could write around it. This module is the server's side of the fix. The runner's
client (``door_client.py``) sends each record write an agent's run makes as one ``agentGatedWrite`` request, and ``serve`` answers it:

1. It reads the run from the site's own record (``ProcedureRun``): the responsibility is the one the runner recorded, never the one the caller says, and a request that names another is refused.
2. It reads the site's agent policy itself, live, and asks the same ``GateRun`` the tools and the runner ask, for every operation the request names. A demotion therefore applies at once: the
   answer records both the policy version the run was decided under (``runPolicyVersion``) and the live one the gate used (``policyVersion``).
3. Only when every named operation is ``allowed`` does it make the write, with the site function's own rights. Anything else (``would_do``, ``blocked``, ``human_required``) writes nothing and is
   returned as the gate's answer, so the caller can record it in the run's conduct.

The door writes one record at a time (a model, a verb and the input the client prepared), never a whole tool: AppSync stops a resolver after 30 seconds, and a tool may wait on a model.
The policy document itself is never writable here (``PROTECTED_MODELS``): an agent is blocked from it at every rung.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from papyrus_content.agent_policy.resolve import PolicyState

from .gate import ALLOWED, GateRun

VERBS = ("create", "create_if_absent", "update", "update_if", "update_unscoped", "delete", "delete_lineage_row", "upsert")
#: The models no agent writes through the door, at any rung: the site's saved documents, which hold the agent policy itself.
PROTECTED_MODELS = ("SiteDocument", "SiteDocumentVersion")
RUN_MODEL = "ProcedureRun"
RUN_FIELDS = "responsibility rung policyVersion"


class DoorRefused(ValueError):
    """The request is malformed or names something the door never writes. Nothing was written."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class DoorRequest:
    run_id: str
    responsibility: str
    run_policy_version: int
    operations: tuple[str, ...]
    model: str
    verb: str
    input: Mapping[str, Any]
    condition: Mapping[str, Any] | None = None


def _text(raw: Mapping[str, Any], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DoorRefused("invalid_request", f"The request needs {key}.")
    return value


def parse(raw: Any) -> DoorRequest:
    if not isinstance(raw, Mapping):
        raise DoorRefused("invalid_request", "The request must be a JSON object.")
    operations = raw.get("operations")
    if not isinstance(operations, list) or not operations or not all(isinstance(name, str) and name for name in operations):
        raise DoorRefused("invalid_request", "The request must name the operations the write is made under.")
    version = raw.get("runPolicyVersion")
    if isinstance(version, bool) or not isinstance(version, int):
        raise DoorRefused("invalid_request", "The request needs runPolicyVersion, the version the run was decided under.")
    payload, condition = raw.get("input"), raw.get("condition")
    if not isinstance(payload, Mapping):
        raise DoorRefused("invalid_request", "The request needs the record's input.")
    if condition is not None and not isinstance(condition, Mapping):
        raise DoorRefused("invalid_request", "The condition must be an object.")
    request = DoorRequest(_text(raw, "runId"), _text(raw, "responsibility"), version, tuple(operations), _text(raw, "model"), _text(raw, "verb"), payload, condition)
    if request.verb not in VERBS:
        raise DoorRefused("invalid_request", f"The door makes these writes: {', '.join(VERBS)}. It does not make {request.verb!r}.")
    if request.verb == "update_if" and not request.condition:
        raise DoorRefused("invalid_request", "A conditional update needs its condition.")
    return request


def _check_run(client: Any, request: DoorRequest) -> None:
    """The run is the site's own record, and it names the responsibility and policy version the request claims."""
    run = client.get_record_with_fields(RUN_MODEL, request.run_id, RUN_FIELDS)
    if run is None:
        raise DoorRefused("unknown_run", f"The site has no run {request.run_id}, so the door writes nothing for it.")
    if run.get("responsibility") != request.responsibility:
        raise DoorRefused("responsibility_mismatch", f"Run {request.run_id} was recorded for the responsibility {run.get('responsibility')!r}, not {request.responsibility!r}.")
    recorded = run.get("policyVersion")
    if recorded is not None and int(recorded) != request.run_policy_version:
        raise DoorRefused("policy_version_mismatch", f"Run {request.run_id} was decided under policy version {recorded}, not {request.run_policy_version}.")


def _make(client: Any, request: DoorRequest) -> dict[str, Any]:
    payload, model = dict(request.input), request.model
    if request.verb == "create":
        client.create_record(model, payload)
    elif request.verb == "create_if_absent":
        return {"applied": bool(client.create_record_if_absent(model, payload))}
    elif request.verb == "update":
        client.update_record(model, payload)
    elif request.verb == "update_if":
        return {"applied": bool(client.update_record_if(model, payload, dict(request.condition or {})))}
    elif request.verb == "update_unscoped":
        client.update_record_unscoped(model, payload)
    elif request.verb == "delete":
        client.delete_record(model, str(payload.get("id") or ""))
    elif request.verb == "delete_lineage_row":
        return {"applied": bool(client.delete_lineage_row(model, str(payload.get("id") or ""), str(payload.get("lineageId") or "")))}
    else:
        return {"applied": True, "upsert": client.upsert(model, payload)}
    return {"applied": True}


def serve(client: Any, raw: Any, *, read_policy: Callable[[], PolicyState]) -> dict[str, Any]:
    """Answer one request. ``client`` is the site function's own authoring client; ``read_policy`` reads the site's live agent policy. Returns
    ``{"ok": True, "performed": bool, "answers": [...], "policyVersion", "runPolicyVersion", "write"?}``, or ``{"ok": False, "error", "message"}`` for a request the door refuses."""
    try:
        request = parse(raw)
        if request.model in PROTECTED_MODELS:
            raise DoorRefused("protected_model", f"{request.model} holds the site's saved documents, including the agent policy: no agent writes it, at any rung.")
        from papyrus_content.graphql_authoring import MUTATIONS

        if request.model not in MUTATIONS:
            raise DoorRefused("unknown_model", f"The site has no model {request.model!r} to write.")
        _check_run(client, request)
    except DoorRefused as refused:
        return {"ok": False, "error": refused.code, "message": refused.message}
    policy = read_policy()
    gate = GateRun(policy, request.responsibility, request.run_id)
    answers = [gate.ask(name) for name in request.operations]
    answered = {"ok": True, "answers": [answer.as_record() for answer in answers], "policyVersion": policy.version, "runPolicyVersion": request.run_policy_version}
    if not all(answer.answer == ALLOWED for answer in answers):
        return {**answered, "performed": False}
    result = _make(client, request)
    return {**answered, "performed": True, "write": {"model": request.model, "verb": request.verb, "id": str(request.input.get("id") or ""), **result}}


__all__ = ["DoorRefused", "DoorRequest", "PROTECTED_MODELS", "VERBS", "parse", "serve"]
