"""The gate a Story-writing Tactus tool asks before it writes (PPY-0b0f90).

A procedure an agent's wake started has a run context (``run_context``): the site's policy as the runner read it and the agent's responsibility. Each tool that writes a
Story asks the one gate about the operation the operation table names for it. An answer other than ``allowed`` stops the write: the tool raises ``StoryWriteRefused``
before it touches a record, and the refused answer is appended to the run's refusal log (``REFUSAL_LOG_KEY``), a file the runner made for this run. When the run ends the
runner reads that log and settles each refused operation as it settles any operation a run named: a person's approval is asked for (the run ends ``asked``) or the run
ends ``failed`` with ``gate_blocked``, and every answer is stored on the run record under ``output.gate``.

A process with no run context is a person's own run, and a person's own action is never limited by a rung. A run context that is present but unreadable is an error.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping

from . import run_context
from .gate import GateAnswer, GateRun

REFUSAL_LOG_KEY = "PAPYRUS_RUN_GATE_REFUSALS"


class StoryWriteRefused(RuntimeError):
    """The gate did not allow a Story write; nothing was written."""


def ask_before_writing(operation: str, environ: Mapping[str, str] | None = None) -> GateAnswer | None:
    """Ask the gate for ``operation``. None for a person's own run; the allowed answer for an agent's run; ``StoryWriteRefused`` for any other answer."""
    environment = os.environ if environ is None else environ
    run = run_context.from_environment(environment)
    if run is None:
        return None
    answer = GateRun(run.policy, run.responsibility, run.run_id).ask(operation)
    if answer.allowed:
        return answer
    log = environment.get(REFUSAL_LOG_KEY)
    if not log:
        raise StoryWriteRefused(f"{answer.reason} ({answer.answer}) The run has no refusal log, so the refusal could not be recorded on it.")
    with Path(log).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(answer.as_record()) + "\n")
    raise StoryWriteRefused(f"The gate refused {operation} ({answer.answer}): {answer.reason} Nothing was written.")


def refused_operations(log_path: str | Path) -> list[str]:
    """The operations the run's tools were refused, in order, once each; empty when the log was never written."""
    path = Path(log_path)
    if not path.exists():
        return []
    names: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            name = str(json.loads(line)["operation"])
            if name not in names:
                names.append(name)
    return names


def with_refusals(output: Any, log_path: str | Path) -> Any:
    """The run's output with every refused operation named in ``gate_operations``, so the runner settles them with the gate like any operation a run named."""
    names = refused_operations(log_path)
    if not names or not isinstance(output, dict):
        return output
    asked = [str(name) for name in output.get("gate_operations") or []]
    return {**output, "gate_operations": [*asked, *[name for name in names if name not in asked]]}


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
