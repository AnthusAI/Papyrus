"""A Story's address on the published site, read from the site's own sitemap (PPY-1905cc).

``item_front_matter.item_path`` rebuilds an address from the section, the slug and the URL style, but a site's projection may put a type under its own segment
(Machines on Machines serves Articles at ``/articles/<slug>/``), and only the projection's settings know that. The published sitemap does: this reads it once
per process (and again after ``CACHE_SECONDS``) and finds the one page whose last segment is the Story's slug. When the sitemap cannot be read, or no single
page matches, the rebuilt address is kept, so nothing gets worse than it was. Standard library only: the image service function and the runner both import it.

On a site whose Stories are addressed by id (``/<base>/<id>/<slug>/``, PPY-461dbb) the Story is found by its public id, never by its last segment: the slug is
decoration and changes. A Story with no page of that shape in the sitemap is looked up by slug as before.
"""
from __future__ import annotations

import re
import time
import urllib.request
from typing import Callable
from urllib.parse import urlsplit

from ..story_public_path import path_by_id

CACHE_SECONDS = 600
MAX_CHILD_SITEMAPS = 20
TIMEOUT_SECONDS = 10
LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")

_cache: dict[str, tuple[float, tuple[str, ...]]] = {}


def fetch_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "papyrus-announcements"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:   # noqa: S310 (the site's own https origin)
        return response.read().decode("utf-8", "replace")


def sitemap_paths(origin: str, fetch: Callable[[str], str] = fetch_text) -> tuple[str, ...]:
    """The path of every page the site's sitemap lists, following a sitemap index one level down."""
    root = origin.rstrip("/")
    root_parts = urlsplit(root)

    def on_site(location: str) -> bool:
        parts = urlsplit(location)
        return (parts.scheme == root_parts.scheme and parts.netloc.lower() == root_parts.netloc.lower()
                and not parts.username and not parts.password)

    text = fetch(f"{root}/sitemap.xml")
    locations = LOC.findall(text)
    if "<sitemapindex" in text:
        children = [location for location in locations if on_site(location)][:MAX_CHILD_SITEMAPS]
        locations = [location for child in children for location in LOC.findall(fetch(child))]
    return tuple(urlsplit(location).path or "/" for location in locations if on_site(location))


def slug_of(path: str) -> str:
    last = path.rstrip("/").rsplit("/", 1)[-1]
    return last[:-5] if last.endswith(".html") else last


def published_path(origin: str, slug: str, rebuilt: str, *, fetch: Callable[[str], str] = fetch_text, now: Callable[[], float] = time.monotonic,
                   public_id: str = "") -> str:
    """The Story's path as the site publishes it, or ``rebuilt`` when the sitemap cannot say. With ``public_id`` the Story is found by its id first."""
    if not origin or not slug:
        return rebuilt
    try:
        cached = _cache.get(origin)
        if cached is None or now() - cached[0] > CACHE_SECONDS:
            cached = (now(), sitemap_paths(origin, fetch))
            _cache[origin] = cached
    except Exception:   # an unreachable or malformed sitemap leaves the rebuilt address, never a failed run
        return rebuilt
    by_id = path_by_id(cached[1], public_id, slug) if public_id else None
    if by_id is not None:
        return by_id
    matches = [path for path in cached[1] if slug_of(path) == slug]
    if rebuilt in matches or not matches:
        return rebuilt
    # A language edition repeats a page under its prefix; the primary language's page is the shortest path.
    shortest = min(matches, key=len)
    return shortest if sum(1 for path in matches if len(path) == len(shortest)) == 1 else rebuilt


def canonical_published_path(origin: str, slug: str, rebuilt: str, *, fetch: Callable[[str], str] = fetch_text,
                             now: Callable[[], float] = time.monotonic, public_id: str = "") -> str | None:
    """Return the unique sitemap-published path for a Story, or ``None`` when it cannot be proven.

    Unlike ``published_path`` (used while drafting), this send-time resolver never falls back to a path guessed from front matter.
    """
    if not origin or not slug:
        return None
    try:
        cached = _cache.get(origin)
        if cached is None or now() - cached[0] > CACHE_SECONDS:
            cached = (now(), sitemap_paths(origin, fetch))
            _cache[origin] = cached
    except Exception:
        return None
    by_id = path_by_id(cached[1], public_id, slug) if public_id else None
    if by_id is not None:
        return by_id
    matches = [path for path in cached[1] if slug_of(path) == slug]
    if not matches:
        return None
    if rebuilt in matches:
        return rebuilt
    shortest = min(matches, key=len)
    return shortest if sum(1 for path in matches if len(path) == len(shortest)) == 1 else None


def id_published_path(origin: str, slug: str, public_id: str, *, fetch: Callable[[str], str] = fetch_text, now: Callable[[], float] = time.monotonic) -> str | None:
    """The path the site's sitemap gives the Story with ``public_id`` (``/<base>/<id>/<slug>/``), or ``None``: the site does not address Stories by id, the
    sitemap cannot be read, or no single page is the Story's. Nothing but an id address is ever returned, so a site without id addresses is not touched.
    An unreadable sitemap is remembered for ``CACHE_SECONDS`` too, so a draft of many lines asks once."""
    if not origin or not public_id:
        return None
    cached = _cache.get(origin)
    if cached is None or now() - cached[0] > CACHE_SECONDS:
        try:
            cached = (now(), sitemap_paths(origin, fetch))
        except Exception:   # an unreachable or malformed sitemap leaves the rebuilt address, never a failed draft
            cached = (now(), ())
        _cache[origin] = cached
    return path_by_id(cached[1], public_id, slug)
