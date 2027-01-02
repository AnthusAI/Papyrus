"""One way to mark a link that leaves the site: the Lucide ``external-link`` icon, and a spoken note where the link opens a new tab.

Ryan, 2026-12-15: "Anytime we link to a third-party site, we need to show the ... icon." Every place the standard front end draws such a link
(the References list of an article, the Reference cards of a Findings page, Related findings, See also, the ordinary links in an article's text)
calls this module, so the icon is the same drawing, the same size and the same accessible markup everywhere, and a site draws no copy of it.

The rules, in one place:

* The icon is drawn only where a reader leaves the site: an absolute ``http(s)`` address whose host is not the site's own. A card that opens one of
  the site's own pages (an ``internalUrl``, a ``pagePath``, a path) carries no icon.
* The icon is decoration. It is ``aria-hidden`` and not focusable; its words are the separate :func:`new_tab_note`, a visually hidden "(opens in a
  new tab)" inside the link, written only where the link really has ``target="_blank"``.
* Pictures-only links, advertisements, navigation, share buttons and a link that already has the icon are left alone (:func:`mark_outside_links`).
* The look (size, spacing, hidden note) is ``css/papyrus-links.css`` of the standard front end, linked on every page; a site does not repeat it.
"""

from __future__ import annotations

import contextlib
import contextvars
import html
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

ICON_CLASS = "papyrus-external-icon"
NOTE_CLASS = "papyrus-external-note"
#: An ``<a>`` carrying this attribute (any value) is left alone by :func:`mark_outside_links`: a credit line or an embedded card whose link is not an article link.
OPT_OUT_ATTRIBUTE = "data-external-icon"
NEW_TAB_ATTRIBUTES = ' target="_blank" rel="noopener noreferrer"'

#: The words of the spoken note, by language. A site's own interface string (``links.newTab``) wins. The icon itself has no words.
NEW_TAB_NOTE = {"en": "(opens in a new tab)", "es": "(se abre en una pestaña nueva)", "zh": "（在新标签页中打开）"}
NEW_TAB_KEY = "links.newTab"
DEFAULT_LANGUAGE = "en"

#: The Lucide ``external-link`` icon (lucide.dev, ISC licence), drawn in currentColor.
_PATHS = '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>'


def external_link_icon(extra_class: str = "") -> str:
    """The icon, ready to end a link. ``extra_class`` lets a component keep a class of its own (``home-page-icon``)."""
    classes = f"{ICON_CLASS} {extra_class}".strip()
    return (
        f'<svg class="{html.escape(classes, quote=True)}" xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false" '
        f'data-icon="external-link">{_PATHS}</svg>'
    )


@dataclass(frozen=True)
class LinkWords:
    """The language of the page and the site's own interface strings: what the spoken note says."""

    language: str = DEFAULT_LANGUAGE
    strings: Mapping[str, str] | None = None

    def new_tab(self) -> str:
        own = ((self.strings or {}).get(NEW_TAB_KEY) or "").strip()
        if own:
            return own
        language = (self.language or DEFAULT_LANGUAGE).lower()
        return NEW_TAB_NOTE.get(language) or NEW_TAB_NOTE.get(language.split("-")[0]) or NEW_TAB_NOTE[DEFAULT_LANGUAGE]


def new_tab_note(words: LinkWords | None = None) -> str:
    """The note a screen reader reads inside a link that opens a new tab; visually hidden."""
    return f'<span class="{NOTE_CLASS}"> {html.escape((words or LinkWords()).new_tab(), quote=False)}</span>'


def ending(*, new_tab: bool, words: LinkWords | None = None, extra_class: str = "") -> str:
    """What ends a link that leaves the site: the spoken note (only when it opens a new tab), then the icon."""
    return (new_tab_note(words) if new_tab else "") + external_link_icon(extra_class)


TAIL_CLASS = "papyrus-external-tail"
_LAST_CHARACTER = re.compile(r"(?P<head>.*?)(?P<last>(?:&#?\w+;|[^<>\s])[\u0300-\u036f\u200d\ufe0f]*)$", re.S)
WORD_JOINER = "\u2060"


def attach(text_html: str, link_ending: str) -> str:
    """``text_html`` followed by ``link_ending`` (the note and icon from :func:`ending`), joined so the icon never wraps onto a line of its own.

    The last character of the text and the ending go in one unbreakable span, so a long address still breaks anywhere before its last character
    (``overflow-wrap: anywhere`` on a list would otherwise put the icon alone on the next line). Text that ends in a tag (``<em>words</em>``) gets a word joiner
    before the ending instead, the best a browser lets us do without rewriting the markup."""
    found = _LAST_CHARACTER.match(text_html) if text_html else None
    if found is None:
        return text_html + WORD_JOINER + link_ending if text_html else link_ending
    return f'{found.group("head")}<span class="{TAIL_CLASS}">{found.group("last")}{link_ending}</span>'


_TAIL_GROUP = re.compile(rf'<span class="{TAIL_CLASS}">(.*?)((?:<span class="{NOTE_CLASS}">.*?</span>)?<svg\b.*?</svg>)</span>', re.S)


def without_tails(html_text: str) -> str:
    """``html_text`` with every unbreakable group :func:`attach` made taken apart, so the words of a link read whole (``Accepted eight``, not ``Accepted eigh`` and ``t``).

    For tests and tools that read a page's words; the pages themselves keep the group. A browser, a screen reader and copy and paste already read the words whole."""
    return _TAIL_GROUP.sub(r"\1\2", html_text)


def host_of(address: str) -> str:
    """The lower-case host of an absolute ``http(s)`` address, without ``www.``; empty for anything else (a path, ``mailto:``, a fragment)."""
    value = (address or "").strip()
    if value.startswith("//"):
        value = "https:" + value
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    host = parts.hostname.lower()
    return host[4:] if host.startswith("www.") else host


def own_hosts(*origins: str | None) -> frozenset[str]:
    """The hosts of the site's own origins (its production address and the address it is being drawn for)."""
    return frozenset(host for host in (host_of(origin or "") for origin in origins) if host)


#: The hosts of the site being drawn, for the cards and rows that have no site in their arguments: the projector sets it for the length of a render.
_SITE_HOSTS: contextvars.ContextVar[frozenset[str]] = contextvars.ContextVar("papyrus_site_hosts", default=frozenset())


@contextlib.contextmanager
def site_hosts(hosts: Iterable[str]):
    """``with site_hosts(own):`` the cards drawn inside know which addresses are the site's own."""
    token = _SITE_HOSTS.set(frozenset(hosts))
    try:
        yield
    finally:
        _SITE_HOSTS.reset(token)


def leaves_site(address: str, own: Iterable[str] | None = None) -> bool:
    """True for an absolute ``http(s)`` address whose host is not one of the site's own (``own``, else the hosts set by :func:`site_hosts`)."""
    host = host_of(address)
    return bool(host) and host not in (_SITE_HOSTS.get() if own is None else frozenset(own))


_ANCHOR = re.compile(r"<a\b(?P<attrs>[^>]*)>(?P<inner>.*?)</a>", re.S | re.I)
_HREF = re.compile(r'\bhref\s*=\s*(?:"(?P<d>[^"]*)"|\'(?P<s>[^\']*)\')', re.I)
_PICTURE = re.compile(r"<(?:img|picture|figure|svg|video|iframe)\b", re.I)
#: Links that are not links to a source: page actions and share buttons, an embedded post's card.
_SKIPPED_CLASSES = ("markus-action-link", "papyrus-tweet-link", "papyrus-share", "mom-icon-button", "citation-external")
_VISIBLE_TEXT = re.compile(r"<[^>]*>")


def mark_outside_links(fragment: str, own: Iterable[str] = ()) -> str:
    """End each ordinary link of an article's HTML that leaves the site with the icon.

    Left alone: a link that already has the icon, a link with no words in it (picture-only and icon-only links), a link that opts out
    (``data-external-icon``), a page action or share button, and any address that is not an absolute ``http(s)`` address of another host. The
    link's ``target`` is never changed: an article's own links open as the author wrote them, and the icon says only that the reader leaves the site.
    """
    own = frozenset(own)

    def mark(found: re.Match) -> str:
        attrs, inner = found.group("attrs"), found.group("inner")
        href = _HREF.search(attrs)
        if href is None or OPT_OUT_ATTRIBUTE in attrs or 'data-icon="external-link"' in inner or _PICTURE.search(inner):
            return found.group(0)
        if any(name in attrs for name in _SKIPPED_CLASSES) or not leaves_site(html.unescape(href.group("d") or href.group("s") or ""), own):
            return found.group(0)
        if not _VISIBLE_TEXT.sub("", inner).strip():
            return found.group(0)
        return f"<a{attrs}>{attach(inner, external_link_icon())}</a>"

    return _ANCHOR.sub(mark, fragment)
