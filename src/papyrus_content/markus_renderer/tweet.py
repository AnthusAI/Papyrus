"""``::tweet{url="..."}``: an X post in a Story, drawn as a static card from a snapshot taken when the Story was saved (docs/embedded-posts.md).

Nothing here talks to X. The save path (``tweet_snapshot.py``) fetches a post once and stores its snapshot in the Story version's front matter
under ``tweets:``, keyed by post id, with the avatar and thumbnails rehosted into the site's own media. This module is the pure part: reading
the address (``normalize_tweet_url``), reading the attributes (``parse_tweet``), and the HTML (``render_tweet`` for a snapshot, ``render_plain``
for a post with none). The page never loads a script, a frame or an image from X.
"""

from __future__ import annotations

import html
import re
import urllib.parse
from dataclasses import dataclass
from typing import Any, Callable, Mapping

TWEET_HOSTS = frozenset({"x.com", "www.x.com", "mobile.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"})
STATUS_PATH_RE = re.compile(r"^/(?:(?P<handle>[A-Za-z0-9_]{1,15})|i/web)/status(?:es)?/(?P<id>\d{1,25})(?:/.*)?$")
ALLOWED_ATTRIBUTES = ("url",)
#: What the front matter key is called; its value is ``{post id: snapshot}``.
FRONT_MATTER_KEY = "tweets"
#: A citation key for a post: ``[@tweet-<id>]`` cites the embedded post and the fact check reads the snapshot (docs/embedded-posts.md).
CITATION_KEY_PREFIX = "tweet-"
DEFAULT_LANGUAGE = "en"
#: The chrome of the card, by language. A site's own interface strings (``tweet.view_on_x``) win. The post's own text is never translated.
VIEW_ON_X = {"en": "View on X", "es": "Ver en X", "zh": "在 X 上查看"}
INTERFACE_STRING_KEY = "tweet.view_on_x"
#: The words of a card that shows a translation: the label beside the translated words, the reveal's summary and the label of the original. A site's own
#: interface strings (``tweet.translated_by_ai``, ``tweet.show_original``, ``tweet.hide_original``, ``tweet.original``) win, as ``tweet.view_on_x`` does.
TRANSLATED_BY_AI = {"en": "Translated by AI", "es": "Traducido por IA", "zh": "由 AI 翻译"}
SHOW_ORIGINAL = {"en": "Show original", "es": "Mostrar el original", "zh": "显示原文"}
HIDE_ORIGINAL = {"en": "Hide original", "es": "Ocultar el original", "zh": "隐藏原文"}
ORIGINAL = {"en": "Original", "es": "Original", "zh": "原文"}
STYLE = ""  # the card is styled by the site's theme (``papyrus-tweet`` classes); core ships no CSS so a site's design system owns the look


@dataclass(frozen=True)
class TweetRequest:
    """One ``::tweet{...}`` as written."""

    written_url: str
    post_id: str
    handle: str | None

    @property
    def canonical_url(self) -> str:
        return f"https://x.com/{self.handle or 'i/web'}/status/{self.post_id}"

    @property
    def citation_key(self) -> str:
        return f"{CITATION_KEY_PREFIX}{self.post_id}"


def normalize_tweet_url(address: str) -> tuple[str, str | None]:
    """``(post id, handle)`` of an x.com or twitter.com status address, dropping every query (``?s=20``, ``?t=...``) and fragment.

    ``ValueError`` names what to write for anything else."""
    value = (address or "").strip()
    try:
        parts = urllib.parse.urlsplit(value)
        host = (parts.hostname or "").lower()
    except ValueError:
        parts, host = None, ""
    if parts is None or parts.scheme not in ("http", "https") or host not in TWEET_HOSTS:
        raise ValueError(f"url {value!r} is not an address of an X post. Use https://x.com/<user>/status/<id> (twitter.com addresses work too).")
    found = STATUS_PATH_RE.match(parts.path)
    if found is None:
        raise ValueError(f"url {value!r} is an X address without a post in it. Use https://x.com/<user>/status/<id>.")
    return found.group("id"), found.group("handle")


def post_id_of(address: str) -> str | None:
    """The post id of an X post address, or ``None`` for any other address (how a Reference's address is matched to an embed)."""
    try:
        return normalize_tweet_url(address)[0]
    except ValueError:
        return None


def parse_tweet(attributes: dict[str, str], written: str = "") -> TweetRequest:
    where = "::tweet{...}"
    unknown = set(attributes) - set(ALLOWED_ATTRIBUTES)
    if unknown:
        raise ValueError(f"{where} got unknown attribute(s) {', '.join(sorted(unknown))}. Allowed: {', '.join(ALLOWED_ATTRIBUTES)}.")
    address = (attributes.get("url") or "").strip()
    if not address:
        raise ValueError(f"{where} needs a url attribute: the address of an X post, for example url=\"https://x.com/NASA/status/1234567890\": {written.strip()!r}")
    try:
        post_id, handle = normalize_tweet_url(address)
    except ValueError as error:
        raise ValueError(f"{where} {error}") from None
    return TweetRequest(written_url=address, post_id=post_id, handle=handle)


@dataclass(frozen=True)
class TweetRendering:
    """What the render needs besides the snapshot: the language of the page (for the chrome) and the site's own interface strings."""

    language: str = DEFAULT_LANGUAGE
    strings: Mapping[str, str] | None = None

    def view_on_x(self) -> str:
        own = ((self.strings or {}).get(INTERFACE_STRING_KEY) or "").strip()
        if own:
            return own
        language = (self.language or DEFAULT_LANGUAGE).lower()
        return VIEW_ON_X.get(language) or VIEW_ON_X.get(language.split("-")[0]) or VIEW_ON_X[DEFAULT_LANGUAGE]

    def _chrome(self, key: str, words: Mapping[str, str]) -> str:
        own = ((self.strings or {}).get(key) or "").strip()
        if own:
            return own
        language = (self.language or DEFAULT_LANGUAGE).lower()
        return words.get(language) or words.get(language.split("-")[0]) or words[DEFAULT_LANGUAGE]

    def translated_by_ai(self) -> str:
        return self._chrome("tweet.translated_by_ai", TRANSLATED_BY_AI)

    def show_original(self) -> str:
        return self._chrome("tweet.show_original", SHOW_ORIGINAL)

    def hide_original(self) -> str:
        return self._chrome("tweet.hide_original", HIDE_ORIGINAL)

    def original(self) -> str:
        return self._chrome("tweet.original", ORIGINAL)


def _q(value: object) -> str:
    return html.escape(str(value), quote=True)


def snapshot_is_usable(snapshot: Any) -> bool:
    return isinstance(snapshot, Mapping) and bool(str(snapshot.get("text") or "").strip()) and isinstance(snapshot.get("author"), Mapping)


#: X's limit for an ordinary post, as X counts it (a Chinese, Japanese or Korean character is two). A longer post comes from the public service cut at about this length.
POST_LIMIT = 280


def _counted_length(text: str) -> int:
    return sum(1 if ord(character) <= 0x10FF or 0x2000 <= ord(character) <= 0x2037 else 2 for character in text)


def snapshot_cut_short(snapshot: Mapping[str, Any]) -> bool:
    """Whether the snapshot holds only the start of a long post. ``cutShort`` is X's own mark, kept when the snapshot was taken. A snapshot from before the mark was kept (or
    an answer without it) is judged by its text: as long as X lets an ordinary post be, and stopping in the middle of a sentence."""
    if snapshot.get("cutShort"):
        return True
    text = str(snapshot.get("text") or "").rstrip()
    last_word = text.split()[-1] if text else ""
    if not last_word or last_word[0] in "#@$" or "/" in last_word:   # an ordinary post often ends with a hashtag, a name or a link
        return False
    return abs(_counted_length(text) - POST_LIMIT) <= 10 and (text[-1].isalnum() or text[-1] in ",;:-\u2013\u2014(\u2026")


def snapshot_warning(request: TweetRequest, snapshot: Any) -> tuple[str, str] | None:
    """``(code, message)`` for an embedded post whose card is missing or shows a broken quote; ``None`` when the snapshot is whole. Never refuses the save."""
    if not snapshot_is_usable(snapshot):
        return ("tweet-unavailable", f"The X post {request.canonical_url} has no snapshot, so the page shows a plain link. Save again to fetch it, or run `papyrus stories tweets refresh`; "
                "a deleted or protected post cannot be fetched.")
    if snapshot_cut_short(snapshot):
        ending = " ".join(str(snapshot["text"]).split())[-60:]
        return ("tweet-cut-short", f"The X post {request.canonical_url} is cut short: X's public service gives only the start of a long post, so the card stops at \"...{ending}\". "
                "Fetching it again gives the same text. Take the embed out and link to the post, or keep it only if the start stands on its own.")
    return None


def render_plain(request: TweetRequest) -> str:
    """A post with no snapshot (the fetch failed, or it was deleted or is protected): a plain blockquote with the address and nothing from X."""
    address = _q(request.canonical_url)
    return f'<blockquote class="papyrus-tweet papyrus-tweet-plain"><p><a href="{address}" rel="noopener noreferrer">{address}</a></p></blockquote>'


ImageHtml = Callable[[str, str], str]   # (rehosted source path, alt text) -> the image's HTML, from the site's own renditions


def _paragraphs(text: str) -> str:
    return "".join(f"<p>{_q(line)}</p>" for line in (part.strip() for part in text.split("\n")) if line)


def render_tweet(request: TweetRequest, snapshot: Mapping[str, Any], rendering: TweetRendering, image_html: ImageHtml | None) -> str:
    """The card: a blockquote of the post's own words in their original language, the author, the date and a quiet link to the post.
    The avatar and the thumbnails are the site's own renditions (``image_html``); with none available the card has no pictures."""
    author = snapshot["author"]
    raw_name, raw_handle = str(author.get("name") or ""), str(author.get("handle") or request.handle or "")
    name, handle = _q(raw_name), _q(raw_handle)
    display_name = raw_name or raw_handle
    address = _q(snapshot.get("url") or request.canonical_url)
    avatar = ""
    if image_html is not None and author.get("avatar"):
        avatar = f'<span class="papyrus-tweet-avatar">{image_html(str(author["avatar"]), f"Profile picture of {display_name}")}</span>'
    from papyrus_content.tweet_translation import localized_view

    view = localized_view(snapshot, rendering.language)
    shown_language = view.get("textLanguage")
    lang_attribute = f' lang="{_q(shown_language)}"' if shown_language else ""
    translation = ""
    if view["showsTranslation"]:
        original_language = view.get("originalLanguage")
        original_lang = f' lang="{_q(original_language)}"' if original_language else ""
        original_label = f"{rendering.original()} ({_q(original_language)})" if original_language else rendering.original()
        translation = (
            f'<p class="papyrus-tweet-translated">{_q(rendering.translated_by_ai())}</p>'
            f'<details class="papyrus-tweet-original"><summary><span class="papyrus-tweet-show">{_q(rendering.show_original())}</span><span class="papyrus-tweet-hide">{_q(rendering.hide_original())}</span></summary>'
            f'<p class="papyrus-tweet-original-label">{original_label}</p>'
            f'<div class="papyrus-tweet-original-text"{original_lang}>{_paragraphs(str(view["originalText"]))}</div></details>'
        )
    media = ""
    if image_html is not None:
        pictures = []
        for item in snapshot.get("media") or []:
            if not isinstance(item, Mapping) or not item.get("src"):
                continue
            kind = " papyrus-tweet-video" if item.get("kind") in ("video", "animated_gif") else ""
            pictures.append(f'<span class="papyrus-tweet-media{kind}">{image_html(str(item["src"]), str(item.get("alt") or f"Picture in a post by {display_name}"))}</span>')
        media = f'<div class="papyrus-tweet-pictures">{"".join(pictures)}</div>' if pictures else ""
    created = str(snapshot.get("createdAt") or "")
    date = f'<time datetime="{_q(created)}">{_q(created[:10])}</time>' if created else ""
    return (
        f'<figure class="papyrus-tweet" data-post-id="{_q(request.post_id)}">'
        f'<blockquote class="papyrus-tweet-card">'
        f'<header class="papyrus-tweet-author">{avatar}<span class="papyrus-tweet-names"><span class="papyrus-tweet-name">{name}</span> '
        f'<span class="papyrus-tweet-handle">@{handle}</span></span></header>'
        f'<div class="papyrus-tweet-text"{lang_attribute}>{_paragraphs(str(view["text"]))}</div>{translation}{media}'
        f'<footer class="papyrus-tweet-meta">{date}<a class="papyrus-tweet-link" href="{address}" rel="noopener noreferrer">{_q(rendering.view_on_x())}</a></footer>'
        f"</blockquote></figure>"
    )
