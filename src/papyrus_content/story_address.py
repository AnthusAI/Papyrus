"""A Story's public address from the site's URL settings, for a function that has no projector (PPY-8086a8).

The projector names each Story's page from the ``urls`` settings of the site's ``projection.json``: the style, the base path, the URL group of the
Story's section or type, and on a site with ``urls.storyAddress: "id"`` the Story's public id (``/<base>/<id>/<slug>/``). The announce agent, the
announcement door and the email drafter run where no projector does, so the deploy hands them that same ``urls`` block as ``SITE_URLS_JSON`` and they
name the page from it here. Nothing is guessed: when a function has no settings, or the Story has no page under them, there is no address, and the
caller says so instead of drafting a link.

The projection package is not imported: it carries the renderer, and these functions are bundled without it (the announcements function has only the
standard library and Caducus). ``story_address_test.py`` holds this module to the projector's own answer (``projection.standard.entries.story_page_path``,
which its entries use) over every URL setting that names a page, so the two cannot drift apart.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .content_item_lifecycle import is_story_item_type
from .url_paths import encoded_path

SITE_URLS_ENV = "SITE_URLS_JSON"
URL_STYLES = ("html", "directory", "clean")
STORY_ADDRESSES = ("slug", "id")
#: The Item types the projector serves as wiki pages, never at an id address (``projection.standard.config.WikiSettings.types``, its default).
WIKI_TYPES = ("wiki_page",)

#: Why there is no address when a function was not given the settings.
NO_SETTINGS = "this function has no URL settings for the site (SITE_URLS_JSON, the urls block of its projection.json), so the Story's public address is not known"


@dataclass(frozen=True)
class UrlGroup:
    """One ``urls.sections.<name>`` or ``urls.types.<type>`` entry, as far as a page's address goes."""

    name: str
    base: str
    item_type: str | None = None
    aliases: tuple[str, ...] = ()
    pages: bool = True


@dataclass(frozen=True)
class SiteAddresses:
    """The site's URL settings and the address they give a Story's page."""

    style: str = "html"
    base_path: str = ""
    story_address: str = "slug"
    groups: tuple[UrlGroup, ...] = ()

    @classmethod
    def from_urls(cls, urls: Mapping[str, Any]) -> "SiteAddresses":
        style = str(urls.get("style", "html"))
        if style not in URL_STYLES:
            raise ValueError(f"urls.style must be one of {URL_STYLES}")
        story_address = str(urls.get("storyAddress", "slug"))
        if story_address not in STORY_ADDRESSES:
            raise ValueError(f"urls.storyAddress must be one of {STORY_ADDRESSES}, not {story_address!r}")
        groups = [UrlGroup(f"type:{item_type}", _base(entry, item_type), item_type=str(item_type), pages=bool(dict(entry or {}).get("pages", True)))
                  for item_type, entry in dict(urls.get("types") or {}).items()]
        groups += [UrlGroup(str(name), _base(entry, name), aliases=tuple(dict(entry or {}).get("aliases") or ()), pages=bool(dict(entry or {}).get("pages", True)))
                   for name, entry in dict(urls.get("sections") or {}).items()]
        return cls(style, str(urls.get("basePath") or "").strip("/"), story_address, tuple(groups))

    def group_for(self, section: str | None, item_type: str | None) -> UrlGroup | None:
        """The Story's section when the site declares it, otherwise the group declared for its type (``StandardSettings.group_for``)."""
        found = next((group for group in self.groups if group.item_type is None and section is not None and (group.name == section or section in group.aliases)), None)
        return found or next((group for group in self.groups if group.item_type is not None and group.item_type == item_type), None)

    def path(self, *, item_type: str | None, section: str | None, slug: str, public_id: str) -> str | None:
        """The public path of the Story's page, or ``None`` when it has none under these settings: no slug, a section the site does not declare on a type it
        gives no base, a group without pages, or an id-addressed Story whose id is not known."""
        section = section or None
        if not slug or (section is None and slug == "index"):
            return None
        group = None
        if self.groups:
            group = self.group_for(section, item_type)
            if group is None and section is not None:
                return None
            if group is not None and group.item_type is None and slug == "index":
                return None
        if group is not None and not group.pages:
            return None
        root = f"{self.base_path}/" if self.base_path else ""
        base = f"{group.base}/" if group is not None and group.base else ""
        if self.story_address == "id" and base and is_story_item_type(item_type) and item_type not in WIKI_TYPES:
            return encoded_path(f"/{root}{base}{public_id}/{slug}/") if public_id else None
        # The page's key, then its canonical path, as UrlPolicy.item_key and UrlPolicy.url_for_key make them.
        key = f"{root}{base}{slug}/index.html" if self.style == "directory" else f"{root}{base}{slug}.html"
        if self.style == "clean" and not key.endswith("index.html"):
            return encoded_path("/" + key[: -len(".html")])
        if key == "index.html":
            return "/"
        if key.endswith("/index.html"):
            return encoded_path("/" + key[: -len("index.html")])
        return encoded_path("/" + key)


def _base(entry: Any, plain: Any) -> str:
    return str(dict(entry or {}).get("base", plain)).strip("/")


def from_environment(environ: Mapping[str, str]) -> SiteAddresses | None:
    """The site's addresses from ``SITE_URLS_JSON``, or ``None`` when the function was not given them."""
    text = (environ.get(SITE_URLS_ENV) or "").strip()
    if not text:
        return None
    urls = json.loads(text)
    if not isinstance(urls, Mapping):
        raise ValueError(f"{SITE_URLS_ENV} must be the urls object of the site's projection.json")
    return SiteAddresses.from_urls(urls)
