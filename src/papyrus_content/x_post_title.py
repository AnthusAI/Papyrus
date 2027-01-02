"""The title of a Reference that is a post on X, from X's public oEmbed answer.

A plain read of an X post page returns no usable title (the page is script-only or blocked), so a Reference made from an X post link (a quoted or linked
post found in a saved X bookmark or like) kept its address as its title. X's oEmbed endpoint (``publish.x.com/oembed``) answers without credentials with
the author's name and the post's text. The title reads ``<author> on X: "<text>"``, the text whitespace-collapsed, links written out as addresses dropped (a mention keeps its words) and shortened at a word.

Only an address of the form ``https://(x|twitter).com/<user>/status/<id>`` is asked about, once, and only while the Reference's title is still an address
(``reference_titles.needs_title``). Stdlib only: the monitoring router imports it.
"""
from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from typing import Any, Callable

OEMBED = "https://publish.x.com/oembed?omit_script=1&dnt=true&url={url}"
X_HOSTS = {"x.com", "twitter.com", "mobile.twitter.com", "mobile.x.com"}
_STATUS = re.compile(r"^/[A-Za-z0-9_]{1,15}/status/[0-9]{1,20}/?$")
_PARAGRAPH = re.compile(r"<p\b[^>]*>(.*?)</p>", re.IGNORECASE | re.DOTALL)
_LINK = re.compile(r"<a\b[^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)
_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"\s+")
TEXT_CHARACTERS = 200


def is_x_post(address: Any) -> bool:
    if not isinstance(address, str):
        return False
    parts = urllib.parse.urlsplit(address.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    return parts.scheme in {"http", "https"} and host in X_HOSTS and bool(_STATUS.match(parts.path))


def _fetch(url: str) -> dict:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Papyrus reference titles"})
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.loads(response.read(200_000))


def title_from_oembed(answer: Any) -> str | None:
    """``<author> on X: "<text>"`` from an oEmbed answer, or None when it names no author or carries no text."""
    if not isinstance(answer, dict):
        return None
    author = _SPACES.sub(" ", str(answer.get("author_name") or "")).strip()
    found = _PARAGRAPH.search(str(answer.get("html") or ""))
    # A link written out as an address (t.co, pic.x.com) is dropped; a mention or hashtag keeps its words.
    body = _LINK.sub(lambda link: " " if re.match(r"\s*(https?://|pic\.)", link.group(1)) else link.group(1), _BREAK.sub(" ", found.group(1))) if found else ""
    text = _SPACES.sub(" ", html.unescape(_TAG.sub("", body))).strip()
    if not author or not text:
        return None
    if len(text) > TEXT_CHARACTERS:
        text = text[:TEXT_CHARACTERS].rsplit(" ", 1)[0].rstrip(" ,;:.-–—…") + "…"
    return f"{author} on X: “{text}”"


def x_post_title(address: str, *, fetch: Callable[[str], dict] = _fetch) -> str | None:
    """The title of the X post at ``address``, or None when it is not an X post address or X gives no author and text."""
    if not is_x_post(address):
        return None
    return title_from_oembed(fetch(OEMBED.format(url=urllib.parse.quote(address.strip(), safe=""))))
