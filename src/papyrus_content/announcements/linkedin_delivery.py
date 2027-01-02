"""The deliver side of LinkedIn for one site: every ready LinkedIn Delivery whose time has come goes through the account's worker to Caducus's ``linkedin`` channel.

Nothing is sent unless the owner's LinkedIn mode is On, the connection is up and not paused, and the site has a LinkedIn sender (``ChannelNotAvailable`` otherwise, in words). A Delivery that
may not go yet (its release or lock time, an edit window) is left for its own timer's wake, exactly as X's.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from papyrus_content.story_address import SiteAddresses

from .attempts import AccountWorker, NotReleasable, send_unless_taken
from .channel import Broadcaster, ChannelNotAvailable
from .deliveries import Deliveries
from .eligibility import StoryFacts, load_story
from .link_guard import verify_delivery
from .copy_edit_gate import copy_edit_for
from .linkedin_transport import CHANNEL, LinkedInTransport
from .x_runner import NotSendable, _GuardedTransport, _oldest_release_first
from .records import now_iso


def send_due_linkedin(deliveries: Deliveries, status: Callable[[], Mapping[str, Any]], broadcaster: Broadcaster | None, now: str | None = None, *, by: str = "deliver",
                      site_origin: str = "", addresses: SiteAddresses | None = None, fetch_page: Any = None, fetch_image: Any = None, fetch_sitemap: Any = None,
                      story_loader: Callable[..., StoryFacts] = load_story, link_guard: Callable[[Mapping[str, Any], str], Any] | None = None,
                      copy_edit: Callable[[Any, list[str]], list[str]] | None = None) -> list[dict[str, Any]]:
    """Send the LinkedIn Deliveries that are due. Returns each as written; empty while LinkedIn's mode is off or a dry run."""
    current = status()
    if (current.get("mode") or "off") != "on":
        return []
    if broadcaster is None:
        raise ChannelNotAvailable("LinkedIn is turned on, but this site has no LinkedIn sender installed (the notifications function's LinkedIn queue), so nothing can be posted.")
    if current.get("connection") != "connected" or current.get("paused"):
        return []
    now = now or now_iso()
    transport = LinkedInTransport(broadcaster)

    def guard(row: Mapping[str, Any], text: str) -> Any:
        if link_guard is not None:
            return link_guard(row, text)
        return verify_delivery(deliveries.client, row, text, site_origin=site_origin, addresses=addresses, fetch_page=fetch_page, fetch_image=fetch_image,
                               fetch_sitemap=fetch_sitemap, story_loader=story_loader, source="linkedin")

    sent = []
    for row in sorted(deliveries.due(now), key=_oldest_release_first):
        if row["channel"] != CHANNEL:
            continue
        guarded = _GuardedTransport(transport, guard=guard, require_image=lambda: False, before_submit=lambda locked: None, copy_edit=copy_edit or copy_edit_for(deliveries.client))
        worker = AccountWorker(deliveries, guarded, CHANNEL, row["accountId"])
        try:
            written = send_unless_taken(deliveries, row["id"], lambda: worker.send(row["id"], by=by, now=now))
        except (NotReleasable, NotSendable):
            continue
        if written is not None:
            sent.append(written)
    return sent
