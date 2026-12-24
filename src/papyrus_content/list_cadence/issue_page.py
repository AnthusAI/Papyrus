"""Making the landing page of a newsletter issue: its Story, unpublished, when the issue is assembled (PPY-0c1aac).

The page is a Story of the list's ``issueType`` in its ``archiveSection``. It is made once per issue (the issue's once-only key names it, so a reassembly finds it) and its public address is
fixed from the moment it exists, so the closing line of the email can already name it. Its words are saved as a new draft only when they changed. Publishing it is the sender's step
(``email_delivery``): the page goes live just before the issue does, and the issue waits when the address in the email is not the one the site lists.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from papyrus_content import story_reporting as sr
from papyrus_content.announcements import issue_story
from papyrus_content.announcements.eligibility import story_path
from papyrus_content.story_public_id import PublicIdError, story_public_id

BY = "newsletter-assembler"


def page_address(addresses: Any, origin: str, row: Mapping[str, Any], tenant_id: str | None) -> str | None:
    """The page's canonical address (origin and path) from its row, or None when the site's URL settings give that type and section no page."""
    try:
        public_id = story_public_id(row, tenant_id)
    except (PublicIdError, ValueError):
        return None
    path, _why = story_path(addresses, item_type=str(row.get("type") or ""), section=row.get("section") or None, slug=str(row.get("slug") or ""), public_id=public_id)
    return None if path is None else origin.rstrip("/") + path


def make_page(client: Any, addresses: Any, origin: str, entry: Mapping[str, Any], key: str, title: str, now: str) -> str | None:
    """The issue's page Story (made unpublished, once) and its address."""
    lineage, _made = issue_story.ensure_story(client, key, title=title, section=str(entry["archiveSection"]), issue_type=str(entry["issueType"]), by=BY, now=now)
    row = sr.current_story_version(client, lineage)
    return page_address(addresses, origin, row, getattr(client, "tenant_id", None))


def write_words(client: Any, key: str, markus: str, now: str) -> bool:
    """Save the page's words as the Story's next draft, when they are not what it already holds. True when a version was saved."""
    lineage = issue_story.issue_lineage(key)
    row = sr.current_story_version(client, lineage)
    if str(row.get("bodyMarkus") or "").strip() == markus.strip():
        return False
    sr.save_story_version(client, lineage, front_matter_yaml=None, body_markus=markus, actor=BY, change_reason="The issue's landing page", now=now)
    return True


LINK_AT_END = re.compile(r"\]\(([^)\s]+)\)\s*$")


def key_of(announcement: Mapping[str, Any]) -> str:
    """The once-only key of an Announcement (``roundup:<list>:<period>``), without the tenant a shared stack puts in front of it."""
    return str(announcement.get("dedupeKey") or "").split("#", 1)[-1]


def gate(client: Any, deliveries: Any, *, origin: str, lists: Callable[[], Mapping[str, Any]], fetch_sitemap: Callable[[str], str] | None = None) -> Callable[[Mapping[str, Any], str], bool]:
    """The send-time check of an issue that points to its landing page (``email_delivery.send_due_email``'s ``before_send``): True when the issue may go.

    1. An issue with no closing line has no page to wait for: it may go.
    2. The issue is measured again, with the closing line in, against its list's limit. Too big: it waits (it was made small enough, so this means someone changed it).
    3. The page is published (once; a published page is left as it is).
    4. The site's sitemap must list the page at the address the email names. When it does not (the site has not been rebuilt yet, or lists it elsewhere) the issue waits and is tried again.
    """
    from papyrus_content.announcements import delivery_text as dt
    from papyrus_content.announcements.decisions import Announcements
    from papyrus_content.announcements.public_paths import canonical_published_path
    from papyrus_content.publishing import publish_item

    from .issue_size import html_bytes, limit_of

    def ready(row: Mapping[str, Any], now: str) -> bool:
        head = dt.head_entry(row) if row.get("versions") else None
        closing = (head or {}).get("closing")
        found = LINK_AT_END.search(str(closing or ""))
        if not found:
            return True
        entry = next((lists().get(list_id) for list_id in (row.get("audience") or ()) if lists().get(list_id)), None)
        if entry is not None and html_bytes(dt.split_blocks(deliveries.text(row)), entry) > limit_of(entry):
            return False
        announcement = Announcements(client, deliveries).get(row["announcementId"])
        if announcement is None:
            return False
        lineage = issue_story.issue_lineage(key_of(announcement))
        page = sr.current_story_version(client, lineage)
        if page.get("stage") != "published":
            publish_item(client, page["id"], actor=BY, now=now)
            page = sr.current_story_version(client, lineage)
        public_id = story_public_id(page, getattr(client, "tenant_id", None))
        path = canonical_published_path(origin, str(page.get("slug") or ""), "", **({"fetch": fetch_sitemap} if fetch_sitemap else {}), public_id=public_id)
        return path is not None and origin.rstrip("/") + path == found.group(1)

    return ready
