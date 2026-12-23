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


def _line(title: str, url: str) -> str:
    return f"1. [{markus_text(title)}]({url})"


def page_markus(intro: str, in_email: Sequence[Mapping[str, str]], left_out: Sequence[Mapping[str, str]]) -> str:
    """The page's body: the issue's intro, the Stories in the email, then the ones left out. Each entry has ``title`` and ``url``. A list with none left out has no second section."""
    parts = [intro.strip()] if intro.strip() else []
    parts.append(f"## {IN_EMAIL}\n\n" + "\n".join(_line(item["title"], item["url"]) for item in in_email))
    if left_out:
        parts.append(f"## {LEFT_OUT}\n\n" + "\n".join(_line(item["title"], item["url"]) for item in left_out))
    return "\n\n".join(parts) + "\n"


def closing_block(left_out: int, page_url: str, list_name: str) -> str | None:
    """The email's last block, or None when nothing was left out (a whole issue needs no pointer)."""
    if left_out <= 0:
        return None
    many = "story" if left_out == 1 else "stories"
    return f"[{left_out} more {many} didn't fit in this email. Read all of {markus_text(list_name)} on the web.]({page_url})"
