"""Proof of conduct: what one agent run asked for, what the gate answered, what it wrote and what it would have written (PPY-e0c85a, slice J3; design section 9).

To prove an agent did nothing wrong, the run record holds, in names and ids and never in text:

* every operation the run **asked** the one gate for, with the gate's answer and why (``allowed``, ``would_do``, ``human_required`` or ``blocked``) and how many times;
* the **refused** ones among them, which are on the run whether or not the run went on;
* the **writes** it made, each naming the record and, when the write made an immutable version, the version (``agent_run_writes.py``);
* what it **would have done** at the rung ``observe``, the dry run (``would_do``), which is never among its writes: an observing run lists no write at all;
* the policy version and the rung it ran under.

Together with immutable record versions that answers "what exactly did it do, and under which policy". This module only reads: the answers and lists come from where the run put them
(the runner's ``output.conduct`` for a procedure's tools, ``output.result.gate_answers``, ``writes`` and ``would_do`` for the agents that ask the gate themselves, and ``output.gate``
for the operations a run named at its end), so a run that did not record them says that, and nothing is guessed from the records it might have changed.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from . import agent_run_writes as writes
from .agent_gate.gate import ALLOWED, REFUSED, WOULD_DO

CONDUCT_KEY = "conduct"


def _output(row: Mapping[str, Any]) -> dict[str, Any]:
    output = row.get("output")
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except ValueError:
            return {}
    return output if isinstance(output, dict) else {}


def _answers(output: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The gate's answers the run kept: those its tools asked (``conduct.asked``) and those the agent asked itself (``result.gate_answers``); when neither, the ones the runner asked
    about the operations the run named (``gate``)."""
    conduct = output.get(CONDUCT_KEY) if isinstance(output.get(CONDUCT_KEY), dict) else {}
    result = output.get("result") if isinstance(output.get("result"), dict) else {}
    own = result.get("gate_answers") if isinstance(result.get("gate_answers"), dict) else {}
    named = output.get("gate") if isinstance(output.get("gate"), dict) else {}
    found = [dict(entry) for entry in (*(conduct.get("asked") or ()), *(own.get("gate") or ())) if isinstance(entry, dict)]
    return found or [dict(entry) for entry in (named.get("gate") or ()) if isinstance(entry, dict)]


def of_run(row: Mapping[str, Any]) -> dict[str, Any]:
    """One run's conduct, read from its record. Every list is empty when the run recorded nothing of that sort."""
    output = _output(row)
    conduct = output.get(CONDUCT_KEY) if isinstance(output.get(CONDUCT_KEY), dict) else {}
    result = output.get("result") if isinstance(output.get("result"), dict) else {}
    asked = [{key: entry[key] for key in ("operation", "answer", "reason", "count", "neededRung", "approvedIn") if entry.get(key) is not None}
             | {"count": int(entry.get("count") or 1)} for entry in _answers(output)]
    made = [dict(write) for write in [*(result.get(writes.KEY) or ()), *(conduct.get("writes") or ())] if isinstance(write, dict)]
    would = [dict(item) for item in [*(result.get(writes.WOULD_DO_KEY) or ()), *(conduct.get("wouldDo") or ())] if isinstance(item, dict)]
    gate = output.get("gate") if isinstance(output.get("gate"), dict) else {}
    return {
        "runId": row.get("id"), "rung": row.get("rung"), "policyVersion": row.get("policyVersion"),
        "asked": asked,
        "allowed": [entry["operation"] for entry in asked if entry["answer"] == ALLOWED],
        "refused": [entry for entry in asked if entry["answer"] in REFUSED],
        "wouldDo": [{**item, "says": writes.says(item)} for item in would],
        "writes": [{**write, "says": writes.says(write)} for write in made],
        "door": [dict(entry) for entry in conduct.get("door") or () if isinstance(entry, dict)],   # each record write the site's gated write door answered: what, under which operations, made or not, both policy versions
        "reviewRequestId": gate.get("reviewRequestId"),
    }


def says(conduct: Mapping[str, Any]) -> str:
    """The run's conduct in one sentence a person reads."""
    refused = conduct["refused"]
    parts = [f"asked {sum(entry['count'] for entry in conduct['asked'])} time(s)",
             f"wrote {len(conduct['writes'])}",
             f"would have written {len(conduct['wouldDo'])}",
             f"was refused {sum(entry['count'] for entry in refused)} ({', '.join(sorted({entry['operation'] for entry in refused}))})" if refused else "was refused nothing"]
    return f"Under policy version {conduct['policyVersion']} at the rung {conduct['rung']}, the run " + ", ".join(parts) + "."


__all__ = ["of_run", "says", "WOULD_DO"]
