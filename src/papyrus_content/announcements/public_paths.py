"""The pages a site's sitemap lists, for checking a link against the live site (PPY-1905cc).

The send-time link guard (``link_guard.verify_delivery``) reads the published sitemap to find the page that is live for a Story:
by its public id on a site that addresses Stories by id (``/<base>/<id>/<slug>/``, PPY-461dbb), else by the one page whose last segment is its slug. The
sitemap is read once per process (and again after ``CACHE_SECONDS``, or after ``MISS_RECHECK_SECONDS`` when the page asked about is not in it, so a page that has just gone live is found at the next ask). Nothing here makes an address: drafting takes the Story's address from the site's URL
settings (``story_address``, PPY-8086a8), and this only says whether that page is the one that is live. Standard library only.
"""
from __future__ import annotations

import re
import time
import urllib.request
from typing import Callable
from urllib.parse import urlsplit

from ..story_public_path import path_by_id

CACHE_SECONDS = 600
MISS_RECHECK_SECONDS = 30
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

    try:
        text = fetch(f"{root}/sitemap.xml")
    except Exception:
        # A site served from its own bucket (Anth.us) publishes its sitemap index at /sitemap-index.xml and has no /sitemap.xml.
        try:
            text = fetch(f"{root}/sitemap-index.xml")
        except Exception:
            text = fetch(f"{root}/sitemap.xml")
    locations = LOC.findall(text)
    if "<sitemapindex" in text:
        children = [location for location in locations if on_site(location)][:MAX_CHILD_SITEMAPS]
        locations = [location for child in children for location in LOC.findall(fetch(child))]
    return tuple(urlsplit(location).path or "/" for location in locations if on_site(location))


def slug_of(path: str) -> str:
    last = path.rstrip("/").rsplit("/", 1)[-1]
    return last[:-5] if last.endswith(".html") else last


def _sitemap_paths_cached(origin: str, fetch: Callable[[str], str], now: Callable[[], float], *, refresh: bool = False) -> tuple[float, tuple[str, ...]]:
    cached = _cache.get(origin)
    if cached is None or refresh or now() - cached[0] > CACHE_SECONDS:
        cached = (now(), sitemap_paths(origin, fetch))
        _cache[origin] = cached
    return cached


def _asked_again_after_a_miss(origin: str, fetch: Callable[[str], str], now: Callable[[], float], cached: tuple[float, tuple[str, ...]], found: Callable[[tuple[str, ...]], object]) -> tuple[str, ...]:
    """The sitemap's paths for a question the cached sitemap could not answer: a sitemap read more than ``MISS_RECHECK_SECONDS`` ago is read again, because the page may have gone live since."""
    if found(cached[1]) is None and now() - cached[0] > MISS_RECHECK_SECONDS:
        return _sitemap_paths_cached(origin, fetch, now, refresh=True)[1]
    return cached[1]


def live_path_by_id(origin: str, public_id: str, slug: str, *, fetch: Callable[[str], str] | None = None, now: Callable[[], float] = time.monotonic) -> str | None:
    """The path the site's sitemap gives the Story with ``public_id`` (``story_public_path.path_by_id``), or ``None`` when the sitemap cannot be read or does not hold it.

    This is how a function that has no projector asks where a published Story's page is (``story_public_path``): the page that is live, whatever the URL settings the function
    was deployed with say. A Story that is not live yet is not in the sitemap, and its address is the one the URL settings give."""
    if not origin or not public_id:
        return None
    try:
        reader = fetch or fetch_text
        paths = _asked_again_after_a_miss(origin, reader, now, _sitemap_paths_cached(origin, reader, now), lambda known: path_by_id(known, public_id, slug))
    except Exception:
        return None
    return path_by_id(paths, public_id, slug)


def canonical_published_path(origin: str, slug: str, rebuilt: str, *, fetch: Callable[[str], str] = fetch_text,
                             now: Callable[[], float] = time.monotonic, public_id: str = "") -> str | None:
    """Return the unique sitemap-published path for a Story, or ``None`` when it cannot be proven.

    The send-time link guard's reading of the sitemap: the page that is live, never a path guessed from front matter.
    """
    if not origin or not slug:
        return None
    def known_path(known: tuple[str, ...]) -> str | None:
        return (path_by_id(known, public_id, slug) if public_id else None) or next((path for path in known if slug_of(path) == slug), None)

    try:
        paths = _asked_again_after_a_miss(origin, fetch, now, _sitemap_paths_cached(origin, fetch, now), known_path)
    except Exception:
        return None
    by_id = path_by_id(paths, public_id, slug) if public_id else None
    if by_id is not None:
        return by_id
    matches = [path for path in paths if slug_of(path) == slug]
    if not matches:
        return None
    if rebuilt in matches:
        return rebuilt
    shortest = min(matches, key=len)
    return shortest if sum(1 for path in matches if len(path) == len(shortest)) == 1 else None
