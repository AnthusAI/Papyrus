"""The real binding to Caducus's ``linkedin`` channel: the same three calls as the X broadcaster (``caducus_x``), for the one LinkedIn author the site connected.

``submit`` hands the router one ``story.announce`` event whose audience is ``CHANNELACCT#linkedin#<author URN>``, with the post's words, the Story's link, title and description (LinkedIn
does not read the page, so the link card is built from these) and the verified cover. ``delivery`` reads the delivery log. ``withdraw`` is Caducus's ``LinkedInChannel.delete``.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Optional

from caducus.notify.directory import ChannelAccount, Directory, account_key

from .caducus_x import PRODUCT, SubmitRefused
from .channel import KIND, DeliveryView, view_of
from .records import RecordError

CHANNEL = "linkedin"
CONNECTED = "connected"


class LinkedInTokens:
    """Caducus's ``TokenProvider`` over the LinkedIn connection: the connection reads the access token from encrypted storage, refreshes it where LinkedIn gave a refresh token, and
    refuses in words when the owner must sign in again."""

    def __init__(self, accounts: Any):
        self._accounts = accounts

    def access_token(self, account: Any) -> str:
        return self._accounts.access_token()


class LinkedInGuard:
    """Caducus's ``Guard`` for LinkedIn: only the owner's mode and pause decide, because LinkedIn posts cost nothing."""

    def __init__(self, status: Callable[[], Mapping[str, Any]]):
        self._status = status

    def refusal(self, account: Any, price: Any) -> str | None:
        status = self._status()
        if status.get("mode") != "on":
            return "LinkedIn announcements are not turned on"
        if status.get("paused"):
            return "LinkedIn announcements are paused" + (f": {status['pauseDetail']}" if status.get("pauseDetail") else "")
        return None

    def charged(self, account: Any, price: Any) -> None:
        return None


class LinkedInDirectory(Directory):
    """The one LinkedIn author of the site, from the connection's status; any other account is refused as having no audience."""

    def __init__(self, status: Callable[[], Mapping[str, Any]], base: Directory):
        self._status, self._base = status, base

    def operators(self):  # type: ignore[no-untyped-def]
        return self._base.operators()

    def get(self, key: str):  # type: ignore[no-untyped-def]
        return self._base.get(key)

    def probe(self):  # type: ignore[no-untyped-def]
        return self._base.probe()

    def account(self, key: str) -> Optional[ChannelAccount]:
        status = self._status()
        urn = status.get("authorUrn")
        if status.get("connection") != CONNECTED or not urn or key != account_key(CHANNEL, str(urn)):
            return self._base.account(key)
        return ChannelAccount(key=key, address=f"{status.get('authorType')} {status.get('authorId')}", channel=CHANNEL, external_id=str(urn))


class CaducusLinkedInBroadcaster:
    def __init__(self, router: Any, log: Any, channel: Any, site_id: str, clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.router, self.log, self.channel, self.site_id, self.clock = router, log, channel, site_id, clock

    def submit(self, *, account_id: str, event_id: str, text: str, url: str, title: str = "", description: str = "",
               image: Mapping[str, Any] | None = None, image_required: bool = False) -> None:
        facts: dict[str, Any] = {"title": title or "Story announcement", "description": description, "text": text, "url": url, "imageRequired": image_required}
        if image is not None:
            facts["image"] = dict(image)
        result = self.router.handle_detail({
            "schema": 1, "eventId": event_id, "kind": KIND, "product": PRODUCT, "site": self.site_id, "severity": "info",
            "occurredAt": self.clock().strftime("%Y-%m-%dT%H:%M:%SZ"), "audience": account_key(CHANNEL, account_id), "facts": facts,
        })
        if result.outcome == "refused":
            raise SubmitRefused(f"Caducus refused the LinkedIn announcement {event_id}: {result.reason}.")

    def supports_threads(self) -> bool:
        return False

    def _row(self, event_id: str) -> Mapping[str, Any] | None:
        rows = [row for row in self.log.for_event(event_id) if row.get("channel") == CHANNEL]
        return rows[0] if rows else None

    def delivery(self, event_id: str) -> DeliveryView | None:
        row = self._row(event_id)
        return view_of(row) if row is not None else None

    def withdraw(self, event_id: str, *, by: str) -> DeliveryView:
        row = self._row(event_id)
        if row is None:
            raise RecordError(f"Caducus has no delivery for {event_id}, so there is no LinkedIn post to delete.")
        outcome = self.channel.delete(row, by=by)
        if outcome.status == "failed":
            raise RecordError(f"The LinkedIn post of {event_id} was not deleted: {outcome.reason}.")
        return view_of(self._row(event_id) or row)
