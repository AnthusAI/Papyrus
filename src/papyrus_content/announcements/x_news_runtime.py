"""Bind an X news monitor to the stack: the site's connection function, its Sections, and its X read allowance (PPY-596f35).

The monitor's entry in ``PAPYRUS_BOOKMARK_MONITORS`` (the stack's own setting, never the editable monitor data) names the site, the account, the connection function and the
allowance (``cycleCap``, ``cycleDay`` and the prices) it already has for saved posts. ``newsStoryPrice`` and ``trendsPrice`` are settings beside them: with no
``newsStoryPrice`` the entry's ``postPrice`` is the price of one story (X's pricing page does not state a price for news search; checked 2026-12-14), and with no ``trendsPrice``
X's published 0.010 for a Trends request is used.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Mapping

from .bookmark_monitor import BookmarkBinding
from .opportunity_runs import RunStore
from .opportunity_search import amount
from .spend import SpendLedger
from .x_account import AnnouncementError
from .x_news import DEFAULT_TRENDS_PRICE, Meter, SectionProfile, run, validate_modes


def source_from_environment(environment: Mapping[str, str], table, monitor_id: str):
    raw = (json.loads(environment.get("PAPYRUS_BOOKMARK_MONITORS", "{}")) or {}).get(monitor_id)
    if not isinstance(raw, dict):
        return None

    import boto3

    from .budget import cycle_start

    binding = BookmarkBinding(monitor_id=monitor_id, **raw["binding"])
    if binding.source != "x-news" or not binding.tenant_id:
        raise ValueError("An X news monitor needs an approved site and the x-news source.")
    day = raw["cycleDay"]
    if type(day) is not int or not 1 <= day <= 31:
        raise ValueError("An X news monitor needs a valid billing cycle day.")
    store, ledger = RunStore(table, binding.tenant_id), SpendLedger(table, binding.tenant_id)
    story_price = amount(raw.get("newsStoryPrice", raw["postPrice"]), "The X news story price")
    trends_price = amount(raw["trendsPrice"], "The X trends price") if raw.get("trendsPrice") is not None else DEFAULT_TRENDS_PRICE
    ceiling = amount(raw["cycleCap"], "The site's X read cap")

    def invoke(function: str, event: dict) -> dict:
        answer = boto3.client("lambda").invoke(FunctionName=function, InvocationType="RequestResponse", Payload=json.dumps(event).encode())
        if answer.get("FunctionError"):
            raise RuntimeError("The X news endpoint failed.")
        return json.loads(answer["Payload"].read())

    def read(**kwargs) -> dict:
        page = invoke(raw["connectionFunction"], {"task": "x-news-read", "siteId": binding.site_id, "accountId": binding.account_id, **kwargs})
        if page.get("error"):
            raise AnnouncementError(page["error"], page["message"])
        return page

    def reserve(amount_: Decimal) -> bool:
        now = store.clock()
        return ledger.reserve_search(binding.account_id, cycle_start(now, day), amount_, ceiling, now, purpose="news") is not None

    def profiles(mode: dict) -> list[SectionProfile]:
        answer = invoke(environment["PAPYRUS_BOOKMARK_INTAKE_FUNCTION"],
                        {"task": "x-news-sections", "monitorId": monitor_id, "sectionIds": mode["sectionIds"], "countDays": mode["countDays"],
                         "observedAt": datetime.now(timezone.utc).isoformat()})
        return [SectionProfile(s["sectionId"], s["title"], tuple(s["terms"]), int(s["recentReferences"])) for s in answer["sections"]]

    def source(config: dict, modes_state: dict, now: float, manual: bool, only: list[str] | None = None):
        validate_modes(config.get("newsModes"))
        meter = Meter(reserve, story_price, trends_price)
        return run(config, modes_state, now=now, manual=manual, only=only, meter=meter, profiles=profiles,
                   news=lambda query, count, hours: read(call="news", query=query, maxResults=count, windowHours=hours)["stories"],
                   trends=lambda: read(call="trends")["trends"])

    return source
