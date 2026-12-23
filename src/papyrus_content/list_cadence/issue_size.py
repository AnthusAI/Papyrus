"""How big an issue's email is, measured as it will be sent, so an issue is filled until it is full instead of until a count of Stories.

Gmail clips a message's HTML past 102 KB and hides the rest behind "View entire message", which also hides the footer's unsubscribe link. So the assembler adds Stories best
rated first, renders the issue after each one, and stops when the next would pass the list's ``maxEmailBytes`` (default ``DEFAULT_MAX_EMAIL_BYTES``). The Stories it stops at are
kept as left out for size (``assembly.TOO_BIG``), which an issue's landing page lists.

The measure is the real renderer (``roundup_email.render``) over the issue's words, with a neutral theme and placeholder manage and unsubscribe links and postal address that are as long
as the real ones, so a site's own colours or a reader's own links cannot be the difference between fitting and being clipped. The HTML part's bytes are counted: it is the part Gmail clips.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence

from papyrus_content.email_render import EmailTheme

from . import roundup_email

DEFAULT_MAX_EMAIL_BYTES = 100_000   # Gmail clips at 102 KB (102,400 bytes); the rest of the 2 KB is room for what the sender adds around the HTML
LONG_LINK = "https://example.com/" + "x" * 180   # a reader's own manage and unsubscribe links carry a signed token; the placeholder is at least as long
LONG_ADDRESS = "Postal address line one, line two, City, State 00000, Country"
NEUTRAL = EmailTheme(accent="#000000", text="#000000", background="#ffffff")


def limit_of(entry: Mapping[str, Any]) -> int:
    return int(entry.get("maxEmailBytes") or DEFAULT_MAX_EMAIL_BYTES)


def html_bytes(blocks: Sequence[str], entry: Mapping[str, Any], *, site_name: str = "Site", site_url: str = "https://example.com/") -> int:
    """The bytes of the HTML an issue made of these blocks (the Delivery's words, in order) would be sent as."""
    issue = roundup_email.parse("\n\n".join(blocks))
    intro = roundup_email.intro_of(issue, entry)
    facts = {"title": f"{entry['name']} from {site_name}, December 31", "summary": intro,
             "roundup": {"list": "x", "listName": str(entry["name"]), "intro": intro, "entries": [item.as_dict() for item in issue.entries]}}
    mail = roundup_email.render(facts, theme=NEUTRAL, site_name=site_name, site_url=site_url, manage_url=LONG_LINK, unsubscribe_url=LONG_LINK, postal_address=LONG_ADDRESS)
    return len(mail.html.encode("utf-8"))


def fits_for(entry: Mapping[str, Any], *, measure: Callable[[Sequence[str], Mapping[str, Any]], int] = html_bytes) -> Callable[[Sequence[str]], bool]:
    """``blocks -> whether the issue they make is within the list's limit``."""
    limit = limit_of(entry)
    return lambda blocks: measure(blocks, entry) <= limit
