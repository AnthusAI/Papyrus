"""Bind the native collector to trusted bookmark credentials and site intake."""
from __future__ import annotations

import json
from decimal import Decimal
from typing import Mapping

from .bookmark_monitor import BookmarkBinding, BookmarkGrant, BookmarkMonitorSource
from .opportunity_runs import RunStore
from .opportunity_search import amount
from .spend import SpendLedger


def source_from_environment(environment: Mapping[str, str], table, monitor_id: str):
    # Absent by default. Never derive ownership, corpus, or spend limits from
    # an invocation event or the editable monitor data.
    raw = (json.loads(environment.get("PAPYRUS_BOOKMARK_MONITORS", "{}")) or {}).get(monitor_id)
    if not isinstance(raw, dict):
        return None

    import boto3

    from .budget import cycle_start

    binding = BookmarkBinding(monitor_id=monitor_id, **raw["binding"])
    if not binding.tenant_id:
        raise ValueError("An X monitor needs an approved site.")
    store = RunStore(table, binding.tenant_id)

    def invoke(function, event):
        answer = boto3.client("lambda").invoke(FunctionName=function, InvocationType="RequestResponse",
                                               Payload=json.dumps(event).encode())
        if answer.get("FunctionError"):
            raise RuntimeError("The X Reference monitor endpoint failed.")
        return json.loads(answer["Payload"].read())

    def read_connection(**kwargs):
        return invoke(raw["connectionFunction"], {
            "task": "saved-x-reference-read", "siteId": binding.site_id, "accountId": binding.account_id,
            "source": binding.source, **kwargs,
        })

    def resolve():
        status = read_connection()
        return BookmarkGrant(status["consentId"]) if status.get("consentId") else None

    def fetch(consent_id, cursor):
        from .x_account import AnnouncementError

        page = read_connection(consentId=consent_id, cursor=cursor)
        if page.get("error"):
            raise AnnouncementError(page["error"], page["message"])
        return page["urls"], page.get("nextCursor"), page["postsRead"]

    ledger = SpendLedger(table, binding.tenant_id)
    read_price = amount(raw["postPrice"], "X bookmark post read") + amount(raw["userPrice"], "X bookmark author read")
    ceiling = amount(raw["cycleCap"], "The site's X read cap")
    day = raw["cycleDay"]
    if type(day) is not int or not 1 <= day <= 31:
        raise ValueError("A bookmark monitor needs a valid billing cycle day.")

    def reserve(count: int) -> bool:
        now = store.clock()
        return ledger.reserve_search(binding.account_id, cycle_start(now, day), read_price * Decimal(count),
                                     ceiling, now, purpose="bookmarks") is not None

    def deliver(urls: tuple[str, ...], now: str) -> int:
        answer = boto3.client("lambda").invoke(
            FunctionName=environment["PAPYRUS_BOOKMARK_INTAKE_FUNCTION"],
            InvocationType="RequestResponse",
            Payload=json.dumps({"task": "bookmark-intake", "monitorId": monitor_id,
                                "urls": urls, "observedAt": now}).encode(),
        )
        if answer.get("FunctionError"):
            raise RuntimeError("Bookmark Reference intake failed.")
        result = json.loads(answer["Payload"].read())
        count = result.get("new")
        if type(count) is not int or not 0 <= count <= len(urls):
            raise RuntimeError("Bookmark Reference intake did not confirm delivery.")
        return count

    def verify_destination(now):
        # A zero-link intake validates the actual router binding without making a Reference or contacting X.
        try:
            deliver((), now)
        except RuntimeError:
            from .x_account import AnnouncementError

            raise AnnouncementError("bookmark_destination_unavailable",
                                    "The configured Reference library could not be verified. No X request was made.") from None

    return BookmarkMonitorSource(binding, resolve, reserve, deliver, fetch, verify_destination)
