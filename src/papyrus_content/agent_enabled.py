"""Whether an agent is enabled, as a change feed needs to know it before it puts a wake on the queue.

A disabled agent starts nothing, whatever wakes it (``agent_policy/run_gate.py``), and the runner records every wake it refuses as a run that did nothing. A site with
a disabled agent that listens for every Story change would record hundreds of those a day, so the feed asks first and sends no wake to a disabled agent.

The answer is one point read of the agent's Automation record by its id, never a list, and is held for ``ANSWER_SECONDS`` so a burst of changes reads each record once.
A record that does not exist is not disabled: the runner decides and records what it finds. A record that cannot be read raises, so the feed reports the record as failed and
Lambda retries it; nothing is guessed and no wake is dropped.
"""
from __future__ import annotations

import time
from typing import Any, Callable

ANSWER_SECONDS = 60.0


class AutomationEnabledReader:
    def __init__(self, client: Any, *, answer_seconds: float = ANSWER_SECONDS, clock: Callable[[], float] = time.monotonic) -> None:
        self._client, self._answer_seconds, self._clock = client, answer_seconds, clock
        self._answers: dict[str, tuple[float, bool]] = {}

    def __call__(self, agent: str) -> bool:
        now = self._clock()
        held = self._answers.get(agent)
        if held is not None and now - held[0] < self._answer_seconds:
            return held[1]
        row = self._client.get_record("Automation", agent)
        answer = (row or {}).get("enabled") is not False
        self._answers[agent] = (now, answer)
        return answer
