"""The contract with Caducus's ``x`` channel (AnthusAI/Caducus PR #13, kanbus-ea2644), as Papyrus uses it.

Caducus owns the transport. Papyrus hands it one ``story.announce`` event per announcement (class ``broadcast``: the event's ``audience`` is the account key
``CHANNELACCT#x#<accountId>``, ``facts.text`` is the drafted post and ``facts.url`` its link) and Caducus posts it from its ``x`` queue: it dedupes on the event id,
claims the delivery before the request, never repeats a request whose outcome is unknown without reading the account's recent posts first, waits out X's rate
limits and records the post id and what each call cost. Papyrus learns the result by reading the delivery, never from the call that handed the event over.

Papyrus supplies to Caducus: the token provider (the account connection, PPY-2deb63, keeps the rotating refresh token), the ``Guard`` (``guard.SpendGuard``: pause and
budget), the price table (copied from X's list with its date in each note: ``prices_from_settings``), ``Directory.account`` and the ``story.announce`` kind. Those
wiring pieces ship with the Caducus release; until it is out nothing here posts, and a site set to On refuses to run (``ChannelNotAvailable``).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping, Protocol, Sequence

from .settings import DEFAULT_COUNT_PRICE


def native_image_upload_supported() -> bool:
    """Whether the installed Caducus release can send and attach a required native cover."""
    try:
        from caducus.notify.channels import x as caducus_x
    except ImportError:
        return False
    return getattr(caducus_x, "NATIVE_IMAGE_UPLOAD_SUPPORTED", False) is True


def thread_supported() -> bool:
    """Whether the installed Caducus release can post an ordered thread of posts, each with its own pictures, and report each confirmed post (PPY-3a265b).
    Caducus 0.7.0 posts ordered X threads and says so with THREAD_SUPPORTED; a release without it (0.6.0 and earlier) leaves this False."""
    try:
        from caducus.notify.channels import x as caducus_x
    except ImportError:
        return False
    return getattr(caducus_x, "THREAD_SUPPORTED", False) is True


def capabilities() -> dict[str, bool]:
    """What the Caducus installed in THIS process can send, as the X status reports it. The sender is the deployed backend, so a caller (the CLI, an MCP tool, the console) asks the
    backend through ``announcementsXStatus`` and never answers from the Caducus on its own machine, which may be absent (it is in the ``notify`` extra)."""
    return {"articleThreads": thread_supported(), "nativeImageUpload": native_image_upload_supported()}


def reported(connection: Mapping[str, Any], capability: str) -> bool:
    """Whether the backend's X status says the sender has ``capability``. A status that does not say (a backend that predates the field) is not proof, so it is False."""
    return ((connection or {}).get("capabilities") or {}).get(capability) is True


KIND = "story.announce"
AUDIENCE_PREFIX = "CHANNELACCT#x#"

# Delivery statuses Papyrus acts on (Caducus delivery log).
QUEUED, SENT, FAILED, REFUSED, WITHDRAWN = "queued", "sent", "failed", "refused", "withdrawn"


def attempt_event_id(delivery: str, number: int) -> str:
    """The Caducus event id of attempt ``number`` of a Delivery: ``delivery:<deliveryId>:a<N>``. Caducus dedupes on it, so one attempt is one event and the same
    attempt submitted twice posts once. A retry is the next attempt, so it is a new event. There is no other suffix."""
    return f"delivery:{delivery}:a{number}"


def audience(account_id: str) -> str:
    return AUDIENCE_PREFIX + account_id


class ChannelNotAvailable(RuntimeError):
    """The site is set to post but no Broadcaster is wired (the Caducus ``x`` channel is not released or not deployed on this site)."""


@dataclass(frozen=True)
class DeliveryView:
    """One delivery as the Caducus log records it."""

    status: str
    post_id: str | None = None
    cost: str | None = None  # decimal string: the running total Caducus charged on this delivery
    reason: str | None = None
    attempts: int = 0
    withdrawn_by: str | None = None
    withdrawn_at: str | None = None
    #: A thread: the ids of the posts of this event that X confirmed, in order (the first is the lead). Empty for a single post.
    posts: tuple[str, ...] = ()
    #: A thread: X's answer for the next post was ambiguous, so Caducus stopped and posted nothing more.
    ambiguous: bool = False


def view_of(item: Mapping[str, Any]) -> DeliveryView:
    """A Caducus delivery-log item as a view."""
    return DeliveryView(status=str(item["status"]), post_id=item.get("providerMessageId"), cost=item.get("cost"), reason=item.get("reason"),
                        attempts=int(item.get("attempts") or 0), withdrawn_by=item.get("withdrawnBy"), withdrawn_at=item.get("withdrawnAt"),
                        posts=tuple(str(post) for post in item.get("threadPosts") or ()), ambiguous=item.get("threadAmbiguous") is True)


class Broadcaster(Protocol):
    def submit(self, *, account_id: str, event_id: str, text: str, url: str,
               image: Mapping[str, Any] | None = None, image_required: bool = False) -> None:
        """Hand text and an optional verified image descriptor to Caducus; image bytes never travel in the event."""
        ...

    def submit_thread(self, *, account_id: str, event_id: str, posts: Sequence[Mapping[str, Any]], url: str, after: Sequence[str] = ()) -> None:
        """Hand Caducus an ordered thread: ``posts`` are ``{"text", "media"}`` (``media`` is the verified description of one picture and its alt text, or None), the last carries ``url``;
        ``after`` are the ids of the posts an earlier attempt confirmed, which Caducus continues after and never posts again. Raises ``ChannelNotAvailable`` when Caducus cannot post one."""
        ...

    def supports_threads(self) -> bool:
        """Whether this channel can post a thread at all (the installed Caducus release has the capability)."""
        ...

    def delivery(self, event_id: str) -> DeliveryView | None:
        """The event's delivery, or None when Caducus has not recorded one yet."""
        ...

    def withdraw(self, event_id: str, *, by: str) -> DeliveryView:
        """Delete the post at X (never blocked by pause or budget) and return the delivery afterwards."""
        ...

    def recent_count(self, *, account_id: str, query: str) -> int:
        """How many posts matched ``query`` on X in the last seven days. Priced per request and held by the same pause and budget as a post; raises ``RecordError`` when it cannot answer."""
        ...


def prices_from_settings(settings: Mapping[str, Any]) -> dict[str, tuple[Decimal, str]]:
    """The site's X price table (the settings document's ``prices``) as ``{field: (amount, note)}`` for Caducus's ``PriceTable(post, post_with_url, delete, read_per_post, count_recent)``;
    each note names X's list and the date it was copied. A settings document saved before counting had a price has none: it is priced at X's list as copied on ``DEFAULT_COUNT_PRICE``'s date."""
    prices = settings.get("prices") or {}
    note = f"X API price list (docs.x.com/x-api/getting-started/pricing), copied {prices.get('asOf')}"
    names = {"post": "createPost", "post_with_url": "createPostWithUrl", "delete": "deletePost", "read_per_post": "readPost"}
    table = {caducus_name: (Decimal(str(prices[name])), note) for caducus_name, name in names.items()}
    if prices.get("countRecent") is not None:
        table["count_recent"] = (Decimal(str(prices["countRecent"])), note)
    else:
        table["count_recent"] = (Decimal(str(DEFAULT_COUNT_PRICE[0])), f"X API price list (docs.x.com/x-api/getting-started/pricing), counts recent, copied {DEFAULT_COUNT_PRICE[1]}")
    if prices.get("mediaUpload") is not None:
        table["media_upload"] = (Decimal(str(prices["mediaUpload"])), f"Site-configured media-upload allowance, checked by the site owner as of {prices.get('asOf')}")
    return table


class CaducusTokens:
    """Caducus's ``TokenProvider`` over the account connection: one account per site, so the account Caducus names is the connected one. The connection keeps the rotating
    refresh token and refreshes under its own lease; this never sees either."""

    def __init__(self, accounts: Any):
        self._accounts = accounts

    def access_token(self, account: Any) -> str:
        return self._accounts.access_token()
