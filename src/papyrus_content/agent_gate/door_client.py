"""The runner's side of the gated write door (PPY-eece43, slice E3): an agent run's authoring client sends each record write to ``agentGatedWrite`` instead of making it.

``create_authoring_client`` returns a ``GatedClient`` when the process was started by an agent's wake (it has a run context, ``run_context.from_environment``). A tool, or the engine acting for
a run, says which operations of the operation table a write is made under with ``writing_for(...)``; every record write inside that block is one door request, which the site checks against its
live policy with the one gate (``door.py``) before it makes the write. The gate's answer for each write is added to the run's conduct log (``story_write_gate``), so the run record shows what the
site answered, and a write the site did not allow raises as the in-process gate does (``StoryWriteWouldDo`` at the rung observe, ``StoryWriteRefused`` otherwise) with nothing written.

A write outside any ``writing_for`` block is refused (``UngatedWrite``), because nothing says which operation the gate should be asked about; the one exception is the run's own bookkeeping
(``BOOKKEEPING_MODELS``: the run record and the review requests the gate itself raises), which is not an agent's work and which the gate cannot gate. Reads, and fields that are not record
writes, are the inner client's, unchanged.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
from typing import Any, Callable, Iterator, Mapping

from . import run_context
from .gate import GateAnswer, WOULD_DO
from .story_write_gate import StoryWriteRefused, StoryWriteWouldDo, door_entry, record_door_write

DOOR_FIELD = "agentGatedWrite"
#: The records an agent's run writes as the run itself: its own record, and the review requests the gate raises when a person is needed. No operation of the table covers them.
BOOKKEEPING_MODELS = ("ProcedureRun", "ReviewRequest")
MUTATION = "mutation AgentGatedWrite($input: AWSJSON!) { agentGatedWrite(input: $input) }"

_SCOPE: contextvars.ContextVar[tuple[str, ...] | None] = contextvars.ContextVar("papyrus_agent_write_scope", default=None)


@contextlib.contextmanager
def writing_for(*operations: str) -> Iterator[None]:
    """Every record write an agent run's client makes inside the block is made under these operations of the table, and the site's gate must allow all of them."""
    if not operations or not all(isinstance(name, str) and name for name in operations):
        raise ValueError("writing_for needs the names of the operations the writes are made under.")
    token = _SCOPE.set(tuple(operations))
    try:
        yield
    finally:
        _SCOPE.reset(token)


def current_scope() -> tuple[str, ...] | None:
    return _SCOPE.get()


def answer_of(record: Mapping[str, Any]) -> GateAnswer:
    """A gate answer as the site returned it (``GateAnswer.as_record``)."""
    return GateAnswer(str(record["answer"]), str(record["operation"]), str(record.get("actorKind") or "agent"), str(record.get("reason") or ""), record.get("responsibility"),
                      record.get("rung"), record.get("neededRung"), record.get("policyVersion"), record.get("approvedIn"))


class UngatedWrite(RuntimeError):
    """An agent's run wrote a record outside any ``writing_for`` block, so no operation says what the gate should be asked. Nothing was written."""


class DoorError(RuntimeError):
    """The site's door refused the request itself (an unknown run, a protected model): not a gate answer."""


class GatedClient:
    """The authoring client of an agent's run. Everything the inner client does is unchanged except its record writes made inside ``writing_for``."""

    def __init__(self, inner: Any, run_id: str, responsibility: str, policy_version: int, environ: Mapping[str, str] | None = None, sink: Callable[[dict[str, Any]], None] | None = None):
        """``sink`` takes each door answer (as ``record_door_write`` writes it) instead of the run's conduct log: for the engine's own act after the run has ended, when the log is closed."""
        self._inner, self._run_id, self._responsibility, self._policy_version = inner, run_id, responsibility, policy_version
        self._environ, self._sink = (os.environ if environ is None else environ), sink

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return getattr(self._inner, name)

    def _send(self, model: str, verb: str, payload: Mapping[str, Any], condition: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        """Send one write through the door. None for the run's own bookkeeping (the inner client's own write); otherwise the site's answer for a write it made."""
        operations = current_scope()
        if operations is None:
            if model in BOOKKEEPING_MODELS:
                return None
            raise UngatedWrite(f"An agent's run tried to {verb} a {model} outside any gated operation, so the gate was not asked and nothing was written. A tool or agent that writes must say which "
                               "operation of the operation table it writes under (door_client.writing_for).")
        request = {"runId": self._run_id, "responsibility": self._responsibility, "runPolicyVersion": self._policy_version, "operations": list(operations),
                   "model": model, "verb": verb, "input": dict(payload), **({"condition": dict(condition)} if condition else {}),
                   **({"tenantId": self._inner.tenant_id} if getattr(self._inner, "tenant_id", None) else {})}
        raw = self._inner.graphql(MUTATION, {"input": json.dumps(request, default=str)}).get(DOOR_FIELD)
        answer = json.loads(raw) if isinstance(raw, str) else (raw or {})
        if not answer.get("ok"):
            raise DoorError(f"The site's gated write door refused the {verb} of a {model} ({answer.get('error') or 'no code'}): {answer.get('message') or 'no reason given'}")
        if self._sink is None:
            record_door_write(answer, operations, model, verb, self._environ)
        else:
            self._sink(door_entry(answer, operations, model, verb))
        if answer["performed"]:
            return answer["write"]
        held = next(answer_of(entry) for entry in answer["answers"] if entry["answer"] != "allowed")
        if held.answer == WOULD_DO:
            raise StoryWriteWouldDo(held)
        raise StoryWriteRefused(f"The site's gate refused {held.operation} ({held.answer}): {held.reason} Nothing was written.")

    def create_record(self, model_name: str, input_payload: dict[str, Any]) -> None:
        if self._send(model_name, "create", input_payload) is None:
            self._inner.create_record(model_name, input_payload)

    def create_record_if_absent(self, model_name: str, input_payload: dict[str, Any]) -> bool:
        made = self._send(model_name, "create_if_absent", input_payload)
        return self._inner.create_record_if_absent(model_name, input_payload) if made is None else bool(made["applied"])

    def update_record(self, model_name: str, input_payload: dict[str, Any]) -> None:
        if self._send(model_name, "update", input_payload) is None:
            self._inner.update_record(model_name, input_payload)

    def update_record_if(self, model_name: str, input_payload: dict[str, Any], condition: dict[str, Any]) -> bool:
        made = self._send(model_name, "update_if", input_payload, condition)
        return self._inner.update_record_if(model_name, input_payload, condition) if made is None else bool(made["applied"])

    def update_record_unscoped(self, model_name: str, input_payload: dict[str, Any]) -> None:
        if self._send(model_name, "update_unscoped", input_payload) is None:
            self._inner.update_record_unscoped(model_name, input_payload)

    def delete_record(self, model_name: str, record_id: str) -> None:
        if self._send(model_name, "delete", {"id": record_id}) is None:
            self._inner.delete_record(model_name, record_id)

    def delete_lineage_row(self, model_name: str, record_id: str, lineage_id: str) -> bool:
        made = self._send(model_name, "delete_lineage_row", {"id": record_id, "lineageId": lineage_id})
        return self._inner.delete_lineage_row(model_name, record_id, lineage_id) if made is None else bool(made["applied"])

    def upsert(self, model_name: str, input_payload: dict[str, Any]) -> str:
        made = self._send(model_name, "upsert", input_payload)
        return self._inner.upsert(model_name, input_payload) if made is None else str(made["upsert"])


def for_environment(inner: Any, environ: Mapping[str, str] | None = None) -> Any:
    """``inner`` wrapped for the agent's run the process was started for; ``inner`` itself for a person's own process, which has no run context."""
    environment = os.environ if environ is None else environ
    run = run_context.from_environment(environment)
    return inner if run is None else GatedClient(inner, run.run_id, run.responsibility, run.policy.version, environment)
