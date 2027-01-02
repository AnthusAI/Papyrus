"""LinkedIn's view of the announcement settings: the site's document and rules under LinkedIn's own mode, pause and connection.

LinkedIn has no budget. The rules (types, sections, the star bar) are the site's, the same as X's, except that no rule takes effect before LinkedIn's mode last changed: switching LinkedIn
on announces Stories published from then on, never the backlog of Stories the site already published.
"""
from __future__ import annotations

from typing import Any, Mapping


def settings_of(document: Mapping[str, Any], status: Mapping[str, Any]) -> dict[str, Any]:
    since = str(status.get("modeSince") or "")
    rules = [{**rule, "effectiveFrom": max(str(rule.get("effectiveFrom") or ""), since)} for rule in document.get("rules") or []]
    return {**document, "rules": rules, "mode": status.get("mode") or "off", "budget": None,
            "pause": {"paused": bool(status.get("paused")), "reason": status.get("pauseReason"), "detail": status.get("pauseDetail"), "by": None, "at": None}}


def connection_of(status: Mapping[str, Any]) -> dict[str, Any]:
    return {"connection": status.get("connection"), "accountId": status.get("authorUrn"), "handle": f"{status.get('authorType')} {status.get('authorId')}"}
