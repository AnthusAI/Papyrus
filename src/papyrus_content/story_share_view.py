"""What a signed-in share link shows (docs/story-share-links.md), and the checks that run before a link of either kind is made.

A signed-in link has no stored page. The newsroom's own route asks for it through an authenticated call; ``view_signed_in`` resolves the token (only a signed-in editor or admin passes),
draws the version in the public layout and records the open. It has no writer: nothing is written to the site. A link for anyone is a static page (``story_share_pages.py``).
"""

from __future__ import annotations

import json
from collections import OrderedDict
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from .projection.source import PublishedContentSource
from .story_share_render import SharePage, ShareShell, _site_path, is_safe_media_reference, public_origin_of, render_story_page, share_note, shape_share_page
from .story_shares import OK, UNAVAILABLE, ShareRefused, Viewer, record_open, resolve_share, shown_version

# A warm Lambda keeps the pages it drew, so a reload is not a full render. Keyed by what the page was drawn from, so an edit is a miss.
_PAGE_CACHE: "OrderedDict[tuple, SharePage]" = OrderedDict()
_PAGE_CACHE_SIZE = 32
CONSOLE_MEDIA_ROUTE = "/api/media/"


def original_storage_path(client: Any, version: dict, path: str) -> str | None:
    """A picture the Story's own version uploaded (``assets/<story>/<file>``), found among that version's MediaAsset rows and no others, as its ``media/...`` storage path."""
    wanted = path.split("?", 1)[0]
    for asset in client.list_by_index("mediaAssetsByItemAndSortKey", version["id"]):
        metadata = asset.get("metadata")
        metadata = json.loads(metadata) if isinstance(metadata, str) and metadata else (metadata or {})
        stored = str(asset.get("storagePath") or "")
        if (metadata.get("srcPath") == wanted or stored == f"media/{wanted}") and stored.startswith("media/") and ".." not in stored.split("/"):
            return stored
    return None


def site_relative(url: str, origin: str | None) -> str | None:
    """The root-relative path of an address on the public site, or None for a page-relative original or somebody else's address."""
    path = _site_path(url, origin)
    return path if path is not None and path.startswith("/") else None


def signed_in_images(client: Any, version: dict, origin: str | None) -> Callable[[str], str | None]:
    """Where a picture of a page served by the newsroom comes from: a rendition on the public site by its public address, an original through the console's existing media proxy."""

    def rewrite(url: str) -> str | None:
        site = site_relative(url, origin)
        if site is not None:
            return f"{origin}{site}" if origin else None
        if not is_safe_media_reference(url.split("?", 1)[0]):
            return None
        stored = original_storage_path(client, version, url)
        return CONSOLE_MEDIA_ROUTE + "/".join(quote(part, safe="") for part in stored.split("/")) if stored else None

    return rewrite


def draw_signed_in(projector, site, version: dict, share: dict, client: Any, *, use_cache: bool = True) -> SharePage:
    key = (share.get("id"), version.get("id"), version.get("contentHash"), version.get("updatedAt"), public_origin_of(projector))
    cached = _PAGE_CACHE.get(key) if use_cache else None
    if cached is not None:
        return cached
    origin = public_origin_of(projector)
    shell = ShareShell(public_origin=origin, absolutify_links=True, rewrite_image=signed_in_images(client, version, origin),
                       note=share_note(int(version.get("versionNumber") or 0) or None, share.get("versionNumber") is None, True))
    page = shape_share_page(render_story_page(projector, version, site), shell)
    if use_cache:
        _PAGE_CACHE[key] = page
        while len(_PAGE_CACHE) > _PAGE_CACHE_SIZE:
            _PAGE_CACHE.popitem(last=False)
    return page


def view_signed_in(client: Any, token: Any, viewer: Viewer, *, projector, now: str | None = None, site_index: Callable[[], Any] | None = None) -> dict[str, Any]:
    """The answer for a signed-in link: ``{"state": "ok", "html": ..., "title": ...}`` or ``{"state": "unavailable"}`` and nothing else."""
    resolution = resolve_share(client, token, viewer, now=now)
    if resolution.state != OK:
        return {"state": UNAVAILABLE}
    site = site_index() if site_index else PublishedContentSource(client).site_index()
    try:
        page = draw_signed_in(projector, site, resolution.version, resolution.share, client)
    except ShareRefused:
        return {"state": UNAVAILABLE}
    record_open(client, resolution.share, now=now)
    return {"state": OK, "html": page.html, "title": page.title}


def check_shareable(client: Any, lineage_id: str, version_number: int | None, *, projector, site_index: Callable[[], Any] | None = None) -> None:
    """Draws the page once without a link, so a Story the public site cannot show is refused when the link is made, with the reason. Also refuses a site whose own pages
    already use the reserved ``drafts/`` folder, where a shared draft and a published page could meet."""
    from .projection.drafts import is_draft_key

    version = shown_version(client, lineage_id, version_number)
    if version is None:
        raise ShareRefused("That version was not found.")
    if not public_origin_of(projector):
        raise ShareRefused("This site has no public address set (PAPYRUS_SITE_PUBLIC_URL), so a shared page cannot name its stylesheets and pictures.")
    site = site_index() if site_index else PublishedContentSource(client).site_index()
    root = getattr(getattr(projector, "policy", None), "root", "")
    for summary in site.items:
        if any(is_draft_key(key, root) for key in projector.item_page_paths(summary)):
            raise ShareRefused("This site publishes its own pages under /drafts/, which shared drafts reserve, so drafts cannot be shared here.")
    quiet_shell = ShareShell(public_origin=public_origin_of(projector), absolutify_links=False, rewrite_image=lambda _url: None, note="")
    shape_share_page(render_story_page(projector, version, site), quiet_shell)
