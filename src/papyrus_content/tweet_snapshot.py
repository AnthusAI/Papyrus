"""The snapshot of an embedded X post, taken when a Story is saved (``::tweet``, docs/embedded-posts.md).

``ensure_tweet_snapshots`` is what every save path calls with the front matter and body it is about to store. For each ``::tweet`` in the body it
keeps the snapshot already in the front matter, else the one the previous version of the Story held, else fetches the post once and rehosts its
avatar and thumbnails into the site's own media (the image pipeline's renditions), so a page never asks X for anything. It returns the front matter with
the ``tweets:`` block rewritten (only the posts the body still embeds) and the warnings for posts that could not be fetched. A failed fetch stores
nothing: the next save tries again and the page shows a plain blockquote with the address meanwhile.

The endpoint is X's public syndication service (``cdn.syndication.twimg.com/tweet-result``), the one X's own embed widget reads. oEmbed answers
with third-party HTML that loads X's script, so it cannot draw a static card; it is not used. Neither needs a key. A deleted or protected post answers
with a tombstone, which is a failed fetch. A long post answers with only its start and a ``note_tweet`` that names the full text by id and does not carry
it, and no keyless service has it: the snapshot keeps the mark (``cutShort``) and every save says the post is cut short (``tweet.snapshot_warning``).

A site with a connected X account has a second, paid way to a post (``tweet_connected_account.py``), used only when the keyless service refuses or gives the
start of a long post. A post the keyless service calls gone is not paid for.
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

import yaml

from .markus_renderer.content_markup import _TWEET_DIRECTIVE_RE, _mask_code, parse_attrs, tweet_snapshots_of
from .markus_renderer.tweet import FRONT_MATTER_KEY, TweetRequest, parse_tweet, snapshot_warning

SYNDICATION_ENDPOINT = "https://cdn.syndication.twimg.com/tweet-result"
FETCH_TIMEOUT_SECONDS = 20
MAXIMUM_IMAGE_BYTES = 8 * 1024 * 1024
USER_AGENT = "Mozilla/5.0 (compatible; Papyrus embedded post snapshot; +https://github.com/AnthusAI/Papyrus)"
IMAGE_HOSTS = frozenset({"pbs.twimg.com"})
SNAPSHOT_SCHEMA = 1

Fetcher = Callable[[str], dict]                      # post id -> the syndication answer (``FetchFailed`` when there is none)
ImageFetcher = Callable[[str], tuple[bytes, str]]    # address -> (bytes, content type)
Rehoster = Callable[[str, bytes], None]              # (source path, bytes) -> stored as the site's media with its renditions


class FetchFailed(Exception):
    """The post could not be read: deleted, protected, unreachable or answered with something unreadable."""


class PostGone(FetchFailed):
    """X says there is no such public post, so no other way of asking would find it."""


def syndication_token(post_id: str) -> str:
    """The token X's own embed sends with the request: the id scaled, written in base 36, without zeros or the point."""
    number = (int(post_id) / 1e15) * math.pi
    whole, fraction = int(number), number - int(number)
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    text = ""
    while whole:
        text, whole = digits[whole % 36] + text, whole // 36
    text = text or "0"
    tail = ""
    for _ in range(12):
        fraction *= 36
        digit = int(fraction)
        tail, fraction = tail + digits[digit], fraction - digit
    return f"{text}.{tail}".replace("0", "").replace(".", "")


def fetch_syndication(post_id: str) -> dict:
    address = f"{SYNDICATION_ENDPOINT}?id={post_id}&lang=en&token={syndication_token(post_id)}"
    try:
        request = urllib.request.Request(address, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:
        raise (PostGone if error.code == 404 else FetchFailed)(f"X answered {error.code} for the post") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        raise FetchFailed(f"the post could not be read ({type(error).__name__})") from None
    if not isinstance(data, dict) or data.get("__typename") == "TweetTombstone" or "tombstone" in data or not data.get("text"):
        raise PostGone("the post is deleted, protected or not available")
    return data


def keyless_first(keyless: Fetcher, connected_account: Fetcher | None) -> Fetcher:
    """Ask the free service, and the site's connected X account only for what the free one does not give: a refusal, or the rest of a long post."""
    if connected_account is None:
        return keyless

    def fetch(post_id: str) -> dict:
        start_of_long_post = None
        try:
            data = keyless(post_id)
            if not data.get("note_tweet"):
                return data
            start_of_long_post = data
        except PostGone:
            raise
        except FetchFailed as error:
            keyless_refusal = str(error)
        try:
            return connected_account(post_id)
        except FetchFailed as error:
            if start_of_long_post is not None:
                return start_of_long_post
            raise FetchFailed(f"{keyless_refusal}, and {error}") from None

    return fetch


def fetch_image(address: str) -> tuple[bytes, str]:
    import urllib.parse

    host = (urllib.parse.urlsplit(address).hostname or "").lower()
    if host not in IMAGE_HOSTS or not address.startswith("https://"):
        raise FetchFailed(f"{address} is not an X image address")
    try:
        request = urllib.request.Request(address, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
            content_type = response.headers.get_content_type()
            data = response.read(MAXIMUM_IMAGE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise FetchFailed(f"the picture could not be read ({type(error).__name__})") from None
    if not content_type.startswith("image/") or len(data) > MAXIMUM_IMAGE_BYTES or not data:
        raise FetchFailed("the picture is not an image or is too large")
    return data, content_type


SUFFIX_BY_TYPE = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


def post_text(data: Mapping[str, Any]) -> str:
    """The words of the post in its original language: cut to the display range (the trailing picture link goes), links written as their displayed address."""
    text = html.unescape(str(data.get("text") or ""))   # the range counts characters of the unescaped text
    display = data.get("display_text_range")
    characters = list(text)
    if isinstance(display, list) and len(display) == 2 and all(isinstance(value, int) for value in display):
        characters = characters[display[0]:display[1]]
    text = "".join(characters)
    for link in (data.get("entities") or {}).get("urls") or []:
        if link.get("url"):
            text = text.replace(link["url"], str(link.get("display_url") or link.get("expanded_url") or ""))
    return re.sub(r"[ \t]+\n", "\n", text).strip()


def snapshot_from_syndication(request: TweetRequest, data: Mapping[str, Any], *, now: str) -> dict[str, Any]:
    user = data.get("user") or {}
    handle = str(user.get("screen_name") or request.handle or "")
    return {
        "schema": SNAPSHOT_SCHEMA,
        "id": request.post_id,
        "url": f"https://x.com/{handle or 'i/web'}/status/{request.post_id}",
        "fetchedAt": now,
        "author": {"name": str(user.get("name") or handle), "handle": handle},
        "text": post_text(data),
        "lang": str(data.get("lang") or "") or None,
        **({"cutShort": True} if data.get("note_tweet") else {}),   # X's mark of a long post: ``text`` is only its start
        "createdAt": str(data.get("created_at") or "") or None,
        "media": [],
    }


def rehost_pictures(snapshot: dict[str, Any], data: Mapping[str, Any], *, rehost: Rehoster | None, fetch_picture: ImageFetcher) -> list[str]:
    """Download the avatar and the thumbnails once and hand each to ``rehost``; only a picture that was stored is named in the snapshot. Returns the problems."""
    problems: list[str] = []
    if rehost is None:
        return ["the site has no media store here, so the card has no pictures"]
    user = data.get("user") or {}
    wanted: list[tuple[str, str, dict[str, Any]]] = []
    avatar = str(user.get("profile_image_url_https") or "")
    if avatar:
        wanted.append(("avatar", avatar.replace("_normal.", "_400x400."), {}))
    for index, item in enumerate(data.get("mediaDetails") or [], start=1):
        address = item.get("media_url_https")
        if address:
            wanted.append((f"media-{index}", address, {"kind": item.get("type") or "photo", "alt": str(item.get("ext_alt_text") or "") or None}))
    for name, address, extra in wanted:
        try:
            body, content_type = fetch_picture(address)
            source = f"tweets/{snapshot['id']}/{name}{SUFFIX_BY_TYPE.get(content_type, '.jpg')}"
            rehost(source, body)
        except (FetchFailed, OSError, ValueError) as error:
            problems.append(f"{name}: {error}")
            continue
        if name == "avatar":
            snapshot["author"]["avatar"] = source
        else:
            snapshot["media"].append({"src": source, **{key: value for key, value in extra.items() if value}})
    return problems


@dataclass
class SnapshotResult:
    front_matter_yaml: str | None
    #: Post ids fetched by this call (the others were kept or reused).
    fetched: list[str] = field(default_factory=list)
    #: ``(post id, message)`` for every post with no usable snapshot, and for pictures that could not be rehosted.
    warnings: list[tuple[str, str]] = field(default_factory=list)


def embedded_posts(body_markus: str) -> list[TweetRequest]:
    """Every ``::tweet`` the body holds (outside code), in reading order, one per post; a malformed line is left for ``derive_body`` to refuse."""
    masked, _stash = _mask_code(body_markus or "")
    found: dict[str, TweetRequest] = {}
    for match in _TWEET_DIRECTIVE_RE.finditer(masked):
        try:
            request = parse_tweet(parse_attrs(match.group("attrs")), match.group(0))
        except ValueError:
            continue
        found.setdefault(request.post_id, request)
    return list(found.values())


def embedded_post_warnings(front_matter_yaml: str | None, body_markus: str, language: str | None = None) -> list[dict[str, str]]:
    """What a save says in its answer about the Story's embedded posts: one ``{"code", "message"}`` for each whose card is missing or cut short, and, given the
    Story's ``language``, for each post in another language that has no current translation into it (the card then shows the post's own words)."""
    from .tweet_translation import skip_reason, translation_entry_for

    snapshots = tweet_snapshots_of(front_matter_yaml or "")
    warnings: list[dict[str, str]] = []
    for request in embedded_posts(body_markus):
        snapshot = snapshots.get(request.post_id)
        found = snapshot_warning(request, snapshot)
        if found:
            warnings.append({"code": found[0], "message": found[1]})
        elif language and skip_reason(snapshot, language) is None and translation_entry_for(snapshot, language) is None:
            warnings.append({"code": "tweet-translation-missing", "message": f"The X post {request.canonical_url} is in {snapshot.get('lang')} and has no translation into {language} yet, "
                                                                          "so the card shows the post's own words only. Save again to try the translation again."})
    return warnings


def saved_post_warnings(row: Mapping[str, Any]) -> list[dict[str, str]]:
    """``embedded_post_warnings`` of a saved Story version's row."""
    from .item_front_matter import parse_object

    return embedded_post_warnings(parse_object(row.get("metadata")).get("frontMatterYaml"), row.get("bodyMarkus") or "", row.get("language"))


def _front_matter_with_block(front_matter_yaml: str | None, snapshots: Mapping[str, Any]) -> str | None:
    """The front matter with its top-level ``tweets:`` block replaced (or removed), every other line exactly as written."""
    lines = (front_matter_yaml or "").splitlines()
    kept: list[str] = []
    skipping = False
    for line in lines:
        if re.match(rf"^{FRONT_MATTER_KEY}\s*:", line):
            skipping = True
            continue
        if skipping and (line.startswith((" ", "\t", "-")) or not line.strip()):
            continue
        skipping = False
        kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    if snapshots:
        block = yaml.safe_dump({FRONT_MATTER_KEY: dict(snapshots)}, sort_keys=False, allow_unicode=True, width=10_000).rstrip("\n")
        kept.append(block)
    return "\n".join(kept) + "\n" if kept else (None if front_matter_yaml is None else "")


def ensure_tweet_snapshots(
    front_matter_yaml: str | None,
    body_markus: str,
    *,
    previous_front_matter_yaml: str | None = None,
    refresh: set[str] | None = None,
    fetch: Fetcher | None = None,
    fetch_picture: ImageFetcher | None = None,
    rehost: Rehoster | None = None,
    now: str | None = None,
) -> SnapshotResult:
    """Make the front matter's ``tweets:`` block match the body's ``::tweet`` lines.

    A post keeps the snapshot it has; failing that it takes the previous version's; failing that it is fetched. ``refresh`` names post ids (or ``{"*"}``)
    to fetch again whatever is held. A body with no ``::tweet`` and a front matter with no ``tweets:`` come back untouched."""
    requests = embedded_posts(body_markus)
    held = tweet_snapshots_of(front_matter_yaml or "")
    if not requests and not held:
        return SnapshotResult(front_matter_yaml)
    previous = tweet_snapshots_of(previous_front_matter_yaml or "")
    fetch, fetch_picture = fetch or fetch_syndication, fetch_picture or fetch_image
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    result = SnapshotResult(front_matter_yaml)
    kept: dict[str, Any] = {}
    for request in requests:
        wanted_again = bool(refresh) and ("*" in refresh or request.post_id in refresh)
        existing = None if wanted_again else held.get(request.post_id) or previous.get(request.post_id)
        if existing:
            kept[request.post_id] = existing
            continue
        try:
            data = fetch(request.post_id)
            snapshot = snapshot_from_syndication(request, data, now=now)
        except FetchFailed as error:
            old = held.get(request.post_id) or previous.get(request.post_id)
            if old:   # a refresh that fails keeps the snapshot that was good
                kept[request.post_id] = old
            result.warnings.append((request.post_id, f"{request.canonical_url}: {error}."))
            continue
        for problem in rehost_pictures(snapshot, data, rehost=rehost, fetch_picture=fetch_picture):
            result.warnings.append((request.post_id, f"{request.canonical_url}: {problem}."))
        kept[request.post_id] = snapshot
        result.fetched.append(request.post_id)
    if kept != held or (held and not kept):
        result.front_matter_yaml = _front_matter_with_block(front_matter_yaml, kept)
    return result


def snapshot_text_digest(snapshot: Mapping[str, Any]) -> str:
    return hashlib.sha256(str(snapshot.get("text") or "").encode("utf-8")).hexdigest()
