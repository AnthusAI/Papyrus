"""Private X Bookmarks source. The existing collector owns cadence and state."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..monitoring import canonical_url
from .x_account import AnnouncementError


@dataclass(frozen=True)
class BookmarkBinding:
    site_id: str
    monitor_id: str
    account_id: str
    publication: str
    corpus_id: str
    endpoint: str
    tenant_id: str
    source: str = "x-bookmarks"


@dataclass(frozen=True)
class BookmarkGrant:
    consent_id: str


@dataclass(frozen=True)
class BookmarkMonitorSource:
    binding: BookmarkBinding
    resolve_grant: Callable[[], BookmarkGrant | None]
    reserve: Callable[[int], bool]
    deliver: Callable
    fetch: Callable
    verify_destination: Callable[[str], None]

    def __call__(self, config: dict, resume: dict, now: str, can_read: Callable[[], bool]) -> tuple[dict, dict]:
        binding = self.binding
        grant = self.resolve_grant()
        if not grant or (config["siteId"], config["accountId"], config["sourceType"]) != (
                binding.site_id, binding.account_id, binding.source):
            raise AnnouncementError("bookmark_monitor_not_connected", "This monitor has no matching bookmark read grant.")
        if can_read():
            self.verify_destination(now)
        cursor = resume.get("cursor") if resume.get("consentId") == grant.consent_id else None
        next_cursor = cursor
        counts = dict(new=0, unchanged=0, itemCount=0)
        first_cursor = None
        for after in (None, cursor) if cursor else (None,):
            if not can_read():
                break
            current = self.resolve_grant()
            if not current or current.consent_id != grant.consent_id:
                raise AnnouncementError("bookmark_monitor_grant_changed", "The bookmark connection changed.")
            if not self.reserve(10):
                raise AnnouncementError("bookmark_budget", "No X request was made for this page; its read allowance is exhausted.")
            try:
                urls, next_page, posts = self.fetch(current.consent_id, after)
            except AnnouncementError as error:
                if after and error.code == "bookmark_cursor_invalid":
                    # Restart from the first page's cursor next time instead
                    # of keeping a cursor that X has expired.
                    next_cursor = first_cursor
                    break
                raise
            if not after:
                first_cursor = next_page
            canonical = tuple(dict.fromkeys(canonical_url(url) for url in urls))
            if canonical:
                created = self.deliver(canonical, now)
                counts["new"] += created
                counts["unchanged"] += len(canonical) - created
            counts["itemCount"] += posts
            if after or not cursor:
                next_cursor = next_page
        return counts, {"cursor": next_cursor, "consentId": grant.consent_id} if next_cursor else {}
