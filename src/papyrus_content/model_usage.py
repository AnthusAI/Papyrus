"""Model calls a procedure's Python tools make themselves, reported to the run that made them (PPY-843a7c).

Tactus reports every call its agents make; a tool that calls a model from Python (the translation procedure's translate, judge and refine
calls) reports each call here, in the same shape (``agent``, ``model``, ``provider``, ``promptTokens``, ``completionTokens``, ``cachedTokens``).
``procedure_runner_child`` adds them to the run's usage, so the run's estimated cost (``model_cost``) counts every call, whoever made it.

The shared transports report here themselves (the Responses API, the decision model and its optimizer, web search, deep research), so a job that uses one is counted
without doing anything. Work billed another way than by tokens is a ``record_charge``: its kind, and its cost when the provider says it.
"""
from __future__ import annotations

import json
import os
from collections import deque
from typing import Any, Mapping

#: Bounded because a process that never drains (the monitoring router keeps its own count) may live for days; a run's own process has the whole list in its log.
_CALLS: deque[dict[str, Any]] = deque(maxlen=20_000)
#: A file the runner names for the child process. Each call is appended to it as it is made, so a run the runner has to stop (its time limit) still has every call
#: it made counted: the runner reads the file when the child left no result (``procedure_runner.execute_in_child``).
LOG_KEY = "PAPYRUS_MODEL_USAGE_LOG"


def record(call: dict[str, Any]) -> None:
    _CALLS.append(dict(call))
    write_log(call)


def write_log(call: Mapping[str, Any]) -> None:
    """Add one call to the run's log, for the runner to read whatever becomes of the process that made it. No log named: nothing is written."""
    path = os.environ.get(LOG_KEY)
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(call, default=str) + "\n")


def record_response(body: Any, *, agent: str, model: str, provider: str = "openai") -> None:
    """One Responses API answer, with the tokens it reports. An answer with no usage is still recorded, and is counted at the set estimate."""
    body = body if isinstance(body, Mapping) else {}
    usage = body.get("usage") if isinstance(body.get("usage"), Mapping) else {}
    record({"agent": agent, "model": str(body.get("model") or model), "provider": provider, "promptTokens": int(usage.get("input_tokens") or 0),
            "completionTokens": int(usage.get("output_tokens") or 0),
            "cachedTokens": int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0)})


def record_charge(kind: str, *, agent: str, provider: str, model: str | None = None, cost_usd: float | None = None) -> None:
    """Work billed by the piece (``spend_estimates`` names the kinds). With no ``cost_usd`` it is counted at its kind's set estimate."""
    record({"agent": agent, "kind": kind, "model": model or provider, "provider": provider, "promptTokens": 0, "completionTokens": 0, "cachedTokens": 0,
            **({} if cost_usd is None else {"costUsd": float(cost_usd)})})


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
