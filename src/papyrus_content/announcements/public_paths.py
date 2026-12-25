"""The pages a site's sitemap lists, for checking a link against the live site (PPY-1905cc).

The send-time link guard (``link_guard.verify_delivery``) reads the published sitemap to find the page that is live for a Story:
by its public id on a site that addresses Stories by id (``/<base>/<id>/<slug>/``, PPY-461dbb), else by the one page whose last segment is its slug. The
sitemap is read once per process (and again after ``CACHE_SECONDS``). Nothing here makes an address: drafting takes the Story's address from the site's URL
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


def live_path_by_id(origin: str, public_id: str, slug: str, *, fetch: Callable[[str], str] | None = None, now: Callable[[], float] = time.monotonic) -> str | None:
    """The path the site's sitemap gives the Story with ``public_id`` (``story_public_path.path_by_id``), or ``None`` when the sitemap cannot be read or does not hold it.

    This is how a function that has no projector asks where a published Story's page is (``story_public_path``): the page that is live, whatever the URL settings the function
    was deployed with say. A Story that is not live yet is not in the sitemap, and its address is the one the URL settings give."""
    if not origin or not public_id:
        return None
    try:
        cached = _cache.get(origin)
        if cached is None or now() - cached[0] > CACHE_SECONDS:
            cached = (now(), sitemap_paths(origin, fetch or fetch_text))
            _cache[origin] = cached
    except Exception:
        return None
    return path_by_id(cached[1], public_id, slug)


def canonical_published_path(origin: str, slug: str, rebuilt: str, *, fetch: Callable[[str], str] = fetch_text,
                             now: Callable[[], float] = time.monotonic, public_id: str = "") -> str | None:
    """Return the unique sitemap-published path for a Story, or ``None`` when it cannot be proven.

    The send-time link guard's reading of the sitemap: the page that is live, never a path guessed from front matter.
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
