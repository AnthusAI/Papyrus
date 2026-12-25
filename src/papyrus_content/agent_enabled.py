"""Whether an agent is enabled, as a change feed needs to know it before it puts a wake on the queue.

A disabled agent starts nothing, whatever wakes it (``agent_policy/run_gate.py``), and the runner records every wake it refuses as a run that did nothing. A site with
a disabled agent that listens for every Story change would record hundreds of those a day, so the feed asks first and sends no wake to a disabled agent.

The answer is one point read of the agent's Automation record by its id, never a list, and is held for ``ANSWER_SECONDS`` so a burst of changes reads each record once.
A record that does not exist is not disabled: the runner decides and records what it finds. So is one that cannot be read (a permission missing in the middle of a deploy,
say): a read that keeps failing must not hold up every agent on the site's feed, so the wake is sent, the failure is logged, and the runner, which still refuses a disabled
agent, decides. The worst case is one run that did nothing.
"""
from __future__ import annotations

import json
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
        try:
            row = self._client.get_record("Automation", agent)
        except Exception as error:   # noqa: BLE001 - the runner decides; the failure is not held, so the next change reads again
            print(json.dumps({"event": "papyrus_agent_enabled_unreadable", "agent": agent, "error": f"{type(error).__name__}: {error}"[:300]}))
            return True
        answer = (row or {}).get("enabled") is not False
        self._answers[agent] = (now, answer)
        return answer
