"""Model calls a procedure's Python tools make themselves, reported to the run that made them (PPY-843a7c).

Tactus reports every call its agents make; a tool that calls a model from Python (the translation procedure's translate, judge and refine
calls) reports each call here, in the same shape (``agent``, ``model``, ``provider``, ``promptTokens``, ``completionTokens``, ``cachedTokens``).
``procedure_runner_child`` adds them to the run's usage, so the run's estimated cost (``model_cost``) counts every call, whoever made it.
"""
from __future__ import annotations

import json
import os
from typing import Any

_CALLS: list[dict[str, Any]] = []
#: A file the runner names for the child process. Each call is appended to it as it is made, so a run the runner has to stop (its time limit) still has every call
#: it made counted: the runner reads the file when the child left no result (``procedure_runner.execute_in_child``).
LOG_KEY = "PAPYRUS_MODEL_USAGE_LOG"


def record(call: dict[str, Any]) -> None:
    _CALLS.append(dict(call))
    path = os.environ.get(LOG_KEY)
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(call) + "\n")


def read_log(path: str) -> list[dict[str, Any]]:
    """The calls a child wrote to its log, in order (none when it made no call). A line cut off mid-write is left out."""
    if not os.path.isfile(path):
        return []
    calls = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            try:
                calls.append(json.loads(line))
            except ValueError:
                continue
    return calls


def drain() -> list[dict[str, Any]]:
    """Every call recorded since the last drain, in order; the list is then empty."""
    calls = list(_CALLS)
    _CALLS.clear()
    return calls
