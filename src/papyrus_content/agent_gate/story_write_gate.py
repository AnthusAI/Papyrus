"""The gate a Story-writing Tactus tool asks before it writes (PPY-0b0f90), and the run's conduct log (PPY-e0c85a, PPY-33e126).

A procedure an agent's wake started has a run context (``run_context``): the site's policy as the runner read it and the agent's responsibility. Each tool that writes a
Story asks the one gate about the operation the operation table names for it, and the answer decides what the tool does:

* ``allowed``: the tool writes, and the write is added to the run's conduct log with the Story and the version it made;
* ``would_do`` (the agent is at the rung ``observe``, the dry run): the tool raises ``StoryWriteWouldDo`` before it touches a record, the tool's wrapper answers the procedure
  that the call was recorded and not made, and what it would have changed is added to the log;
* anything else (``blocked``, ``human_required``): the tool raises ``StoryWriteRefused`` before it touches a record. When the run ends the runner reads the log and settles each
  refused operation as it settles any operation a run named: a person's approval is asked for (the run ends ``asked``) or the run ends ``failed`` with ``gate_blocked``.

Every answer, allowed or not, goes into the **conduct log** (``CONDUCT_LOG_KEY``), a file the runner made for this run, one JSON line each: ``{"answer": ...}`` (the gate's answer,
as ``GateAnswer.as_record``), ``{"wrote": ...}`` (a write, as ``agent_run_writes`` lists it) and ``{"would": ...}`` (what a ``would_do`` would have changed). When the run ends the
runner puts them on the run record under ``output.conduct`` (``conduct_of``), so a run says what it asked for, what the gate answered, what it wrote and what it would have written.

A process with no run context is a person's own run, and a person's own action is never limited by a rung. A run context that is present but unreadable is an error.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping

from .. import agent_run_writes
from . import run_context
from .gate import REFUSED, WOULD_DO, GateAnswer, GateRun

CONDUCT_LOG_KEY = "PAPYRUS_RUN_CONDUCT_LOG"


class StoryWriteRefused(RuntimeError):
    """The gate did not allow a Story write; nothing was written."""


class StoryWriteWouldDo(RuntimeError):
    """The agent is at ``observe`` and the gate answered ``would_do``: nothing was written, and the call is recorded as what the run would have done."""

    def __init__(self, answer: GateAnswer):
        super().__init__(f"{answer.operation} was recorded as what the run would do, and nothing was written: {answer.reason}")
        self.answer = answer


def _log_path(environment: Mapping[str, str], why: str) -> Path:
    log = environment.get(CONDUCT_LOG_KEY)
    if not log:
        raise StoryWriteRefused(f"The run has no conduct log, so {why} could not be recorded on it.")
    return Path(log)


def _append(path: Path, kind: str, record: Any) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({kind: record}) + "\n")


def ask_before_writing(operation: str, environ: Mapping[str, str] | None = None) -> GateAnswer | None:
    """Ask the gate for ``operation``. None for a person's own run; the allowed answer for an agent's run; ``StoryWriteWouldDo`` at the rung observe;
    ``StoryWriteRefused`` for any other answer. Every answer is kept in the run's conduct log."""
    environment = os.environ if environ is None else environ
    run = run_context.from_environment(environment)
    if run is None:
        return None
    answer = GateRun(run.policy, run.responsibility, run.run_id).ask(operation)
    path = _log_path(environment, f"the gate's answer to {operation} ({answer.answer})")
    _append(path, "answer", answer.as_record())
    if answer.allowed:
        return answer
    if answer.answer == WOULD_DO:
        raise StoryWriteWouldDo(answer)
    raise StoryWriteRefused(f"The gate refused {operation} ({answer.answer}): {answer.reason} Nothing was written.")


def record_would_do(operation: str, arguments: Mapping[str, Any], environ: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """What a ``would_do`` call would have changed, added to the conduct log: the operation and the record its arguments name, never the words."""
    environment = os.environ if environ is None else environ
    intended = agent_run_writes.intended(operation, arguments)
    for item in intended:
        _append(_log_path(environment, f"what {operation} would have changed"), "would", item)
    return intended


def record_write(operation: str, arguments: Mapping[str, Any], result: Any, environ: Mapping[str, str] | None = None) -> None:
    """A tool the gate allowed has written: add the Story it changed and the version it made to the conduct log. Nothing for a person's own run."""
    environment = os.environ if environ is None else environ
    if run_context.from_environment(environment) is None:
        return
    _append(_log_path(environment, f"the write of {operation}"), "write", agent_run_writes.story_write(operation, arguments, result))


def door_entry(answer: Mapping[str, Any], operations: Any, model: str, verb: str) -> dict[str, Any]:
    """What the site's gated write door answered for one record write (``door.serve``): the record's model and id, never its words, the operations it was made under, whether the site
    made it, and both policy versions (the run's, and the live one the site's gate used)."""
    write = answer.get("write") or {}
    return {"operations": list(operations), "model": model, "verb": verb, "id": write.get("id"), "performed": bool(answer.get("performed")),
            "answers": [entry["answer"] for entry in answer.get("answers") or []], "policyVersion": answer.get("policyVersion"), "runPolicyVersion": answer.get("runPolicyVersion")}


def record_door_write(answer: Mapping[str, Any], operations: Any, model: str, verb: str, environ: Mapping[str, str] | None = None) -> None:
    """Add ``door_entry`` to the run's conduct log: it goes on the run record under ``conduct.door``."""
    environment = os.environ if environ is None else environ
    _append(_log_path(environment, f"the site's answer to a {verb} of a {model}"), "door", door_entry(answer, operations, model, verb))


def _lines(log_path: str | Path) -> list[tuple[str, Any]]:
    path = Path(log_path)
    if not path.exists():
        return []
    return [next(iter(item.items())) for item in (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())]


def refused_operations(log_path: str | Path) -> list[str]:
    """The operations the run's tools were refused (``blocked`` or ``human_required``), in order, once each; empty when the log was never written. A ``would_do`` is not a refusal."""
    names: list[str] = []
    for kind, record in _lines(log_path):
        if kind == "answer" and record["answer"] in REFUSED and record["operation"] not in names:
            names.append(str(record["operation"]))
    return names


def conduct_of(log_path: str | Path) -> dict[str, Any] | None:
    """What the run's tools did, for the run record: ``asked`` (each distinct answer once, with how many times the gate gave it), ``writes`` and ``wouldDo`` in order. None when the
    tools asked nothing and wrote nothing."""
    counted: dict[str, dict[str, Any]] = {}
    writes: list[dict[str, Any]] = []
    would: list[dict[str, Any]] = []
    door: list[dict[str, Any]] = []
    for kind, record in _lines(log_path):
        if kind == "answer":
            key = json.dumps(record, sort_keys=True)
            counted[key] = {**record, "count": counted[key]["count"] + 1} if key in counted else {**record, "count": 1}
        elif kind == "write":
            writes.append(record)
        elif kind == "would":
            would.append(record)
        elif kind == "door":
            door.append(record)
    if not counted and not writes and not would and not door:
        return None
    return {"asked": list(counted.values()), "writes": writes, "wouldDo": would, **({"door": door} if door else {})}


def with_refusals(output: Any, log_path: str | Path) -> Any:
    """The run's output with every refused operation named in ``gate_operations``, so the runner settles them with the gate like any operation a run named, and the run's conduct
    (``conduct_of``) on it under ``conduct``."""
    if not isinstance(output, dict):
        return output
    names = refused_operations(log_path)
    asked = [str(name) for name in output.get("gate_operations") or []]
    conduct = conduct_of(log_path)
    return {**output, **({"gate_operations": [*asked, *[name for name in names if name not in asked]]} if names else {}), **({"conduct": conduct} if conduct else {})}


def ask_for_finished_run(result: Mapping[str, Any], operation: str) -> GateAnswer | None:
    """Ask the gate for ``operation`` on behalf of a run that has ended, with the rung the runner decided that run under (``responsibility``, ``rung`` and ``policyVersion`` of
    its result): the engine's own act after a run, such as moving a Story on after a stage bot, is limited by the same rung. None for a person's own run, which has no
    responsibility. A result that names a responsibility but no rung is an error: the gate is never skipped for want of it."""
    responsibility = result.get("responsibility")
    if not responsibility:
        return None
    rung = result.get("rung")
    if not rung:
        raise ValueError(f"The run's result names the responsibility {responsibility} but no rung, so the gate cannot be asked about {operation}.")
    from papyrus_content.agent_policy.resolve import PolicyState

    state = PolicyState(int(result.get("policyVersion") or 0), {"schemaVersion": 1, "site": {}, "agents": {responsibility: {"rung": rung}}})
    return GateRun(state, str(responsibility), str(result.get("runId") or "")).ask(operation)
