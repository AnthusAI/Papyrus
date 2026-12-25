"""The web page of one newsletter issue, and the line at the end of the email that points to it.

Why a page for every issue: an email is clipped by Gmail past about 100 KB and the assembler stops filling there (``issue_size``), so a full week's Stories do not fit. The page is the
whole issue on the web: every Story the issue holds, those the email carries first and then those it left out for size (``assembly.TOO_BIG``, recorded on the version), each linked to its
own page. The email's last block links to the page, so a reader who gets a cut issue can read the rest.

The page is the same for every site and every list: a Story of the list's ``issueType`` in its archive section, published before the issue goes out so the link in the email already works.
This module is the words of the page and the words of the closing block only; making and publishing the Story reuses ``announcements.issue_story`` (``ensure_story``, ``publish_item``).
"""
from __future__ import annotations

from typing import Mapping, Sequence

from papyrus_content.newsletter.confirmation import markus_text

IN_EMAIL = "In your email"
LEFT_OUT = "Also this issue, with no room in the email"


def _picture_line(picture: Mapping[str, object]) -> str:
    alt = " ".join(str(picture.get("alt") or "").replace("[", "").replace("]", "").split())
    return f"![{alt}]({picture['src']})"


def _story_section(item: Mapping[str, object], *, with_picture: bool = True) -> str:
    """One Story as the page shows it, in the form of the email's entry: its headline linked to its own page, its picture when it has one, then its summary."""
    parts = [f"### [{markus_text(str(item['title']))}]({item['url']})"]
    picture = item.get("picture")
    if with_picture and isinstance(picture, Mapping) and picture.get("src"):
        parts.append(_picture_line(picture))
    if str(item.get("text") or "").strip():
        parts.append(str(item["text"]).strip())
    return "\n\n".join(parts)


def page_markus(intro: str, in_email: Sequence[Mapping[str, object]], left_out: Sequence[Mapping[str, object]]) -> str:
    """The page's body: the lead Story's picture when it has one, the issue's intro (the email's own words), the Stories in the email, then the ones left out for size, each in the form of
    the email's entry. Each entry has ``title`` and ``url``, and may have ``text`` and a ``picture`` (``src`` and ``alt``). A list with none left out has no second section."""
    lead = in_email[0].get("picture") if in_email else None
    lead_shown = isinstance(lead, Mapping) and bool(lead.get("src"))
    parts = [_picture_line(lead)] if lead_shown else []
    if intro.strip():
        parts.append(intro.strip())
    in_email_sections = [_story_section(item, with_picture=not (index == 0 and lead_shown)) for index, item in enumerate(in_email)]
    parts.append(f"## {IN_EMAIL}\n\n" + "\n\n".join(in_email_sections))
    if left_out:
        parts.append(f"## {LEFT_OUT}\n\n" + "\n\n".join(_story_section(item) for item in left_out))
    return "\n\n".join(parts) + "\n"


def closing_block(left_out: int, page_url: str, list_name: str) -> str | None:
    """The email's last block, or None when nothing was left out (a whole issue needs no pointer)."""
    if left_out <= 0:
        return None
    many = "story" if left_out == 1 else "stories"
    return f"[{left_out} more {many} didn't fit in this email. Read all of {markus_text(list_name)} on the web.]({page_url})"
