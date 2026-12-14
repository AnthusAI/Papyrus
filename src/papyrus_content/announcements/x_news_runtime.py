"""Bind an X news monitor to the stack: the site's connection function, its Sections, and its X read allowance (PPY-596f35).

Everything about the monitor is its own data, in its ``MONITOR#<id>`` / ``CONFIG`` record of the monitoring table (Ryan, 2026-12-14: monitor settings are data behind the normal
API, not stack parameters or files in Git): the ``binding`` (the site, its library and API, the X account), the ``xRead`` allowance (the connection function, the cap, the billing cycle
day and the prices) and the ``newsModes``. ``newsStoryPrice`` and ``trendsPrice`` are settings: with no ``newsStoryPrice`` the ``postPrice`` stands in (X's pricing page lists no price for
news search; checked 2026-12-14), and with no ``trendsPrice`` X's published 0.010 for a Trends request is used. The stack holds only what is infrastructure: the collector's role, which
functions it may invoke, and the table.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal

from .budget import cycle_start
from .opportunity_runs import RunStore
from .opportunity_search import amount
from .spend import SpendLedger
from .x_account import AnnouncementError
from .x_news import DEFAULT_TRENDS_PRICE, Meter, SectionProfile, run


def news_source(table, router_function: str):
    """``source(monitor_id, config, modes_state, now, manual, only)``: runs one X news monitor from its config. ``table`` is the monitoring table; ``router_function`` the function that reads Sections."""
    import boto3

    def source(monitor_id: str, config: dict, modes_state: dict, now: float, manual: bool, only: list[str] | None = None):
        binding, x_read = config.get("binding"), config.get("xRead")
        if not binding or not x_read:
            raise AnnouncementError("x_news_not_configured", f"{monitor_id} has no binding or read allowance. Set them with `papyrus monitors x-news-configure`.")
        store, ledger = RunStore(table, binding["tenantId"]), SpendLedger(table, binding["tenantId"])
        story_price = amount(x_read.get("newsStoryPrice", x_read["postPrice"]), "The X news story price")
        trends_price = amount(x_read["trendsPrice"], "The X trends price") if x_read.get("trendsPrice") is not None else DEFAULT_TRENDS_PRICE
        ceiling = amount(x_read["cycleCap"], "The site's X read cap")
        day = int(x_read["cycleDay"])

        def invoke(function: str, event: dict) -> dict:
            answer = boto3.client("lambda").invoke(FunctionName=function, InvocationType="RequestResponse", Payload=json.dumps(event).encode())
            if answer.get("FunctionError"):
                raise RuntimeError("The X news endpoint failed.")
            return json.loads(answer["Payload"].read())

        def read(**kwargs) -> dict:
            page = invoke(x_read["connectionFunction"], {"task": "x-news-read", "siteId": binding["siteId"], "accountId": binding["accountId"], **kwargs})
            if page.get("error"):
                raise AnnouncementError(page["error"], page["message"])
            return page

        def reserve(amount_: Decimal) -> bool:
            moment = store.clock()
            return ledger.reserve_search(binding["accountId"], cycle_start(moment, day), amount_, ceiling, moment, purpose="news") is not None

        def profiles(mode: dict) -> list[SectionProfile]:
            answer = invoke(router_function, {"task": "x-news-sections", "monitorId": monitor_id, "sectionIds": mode["sectionIds"], "countDays": mode["countDays"],
                                              "observedAt": datetime.now(timezone.utc).isoformat()})
            return [SectionProfile(s["sectionId"], s["title"], tuple(s["terms"]), int(s["recentReferences"])) for s in answer["sections"]]

        return run(config, modes_state, now=now, manual=manual, only=only, meter=Meter(reserve, story_price, trends_price), profiles=profiles,
                   news=lambda query, count, hours: read(call="news", query=query, maxResults=count, windowHours=hours)["stories"],
                   trends=lambda: read(call="trends")["trends"])

    return source
