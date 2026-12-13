"""The agents' health check (PPY-45ef76): every 15 minutes, how long the oldest run that is still unknown and unacknowledged has waited.

All the logic is ``papyrus_content.agent_alarms``. This reads the site's sparse attention index with the function's own role (one query; nothing lists a table) and prints
one embedded-metric line, which becomes the metric the site's ``UnknownRunAlarm`` watches. A quiet site reports zero.
"""
from __future__ import annotations

import os
from typing import Any


def _client() -> Any:
    from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient

    os.environ.setdefault("PAPYRUS_GRAPHQL_AUTH", "iam")   # the function's own role signs the calls
    return PapyrusGraphQLAuthoringClient(endpoint=os.environ["PAPYRUS_GRAPHQL_ENDPOINT"])


def handler(event: dict[str, Any] | None = None, context: Any = None, *, client: Any = None, environment: Any = None, now: Any = None) -> dict[str, Any]:
    from papyrus_content import agent_alarms

    env = environment if environment is not None else os.environ
    site = (env.get("PAPYRUS_AGENT_PUBLICATION_ID") or "").strip()
    if not site:
        raise RuntimeError("The agents' health check needs the site's brand id (PAPYRUS_AGENT_PUBLICATION_ID) to name its metric.")
    result = agent_alarms.check(client or _client(), now)
    print(agent_alarms.unknown_run_line(site, result))
    return result
