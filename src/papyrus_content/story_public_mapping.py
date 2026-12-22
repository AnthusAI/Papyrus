"""The mapping from a Story's lineage id to its public id and public address, shown beside the lineage id (PPY-1db4fe9c).

``stories show``, ``list`` and ``search`` return ``publicId`` and ``publicUrl`` with each Story, so a person or agent who reads a lineage id also reads the id and the
address a reader sees, and the same Story given back by address is recognised. Nothing here reads the site: the id is the hash of the Story's language group (or its pinned
``metadata.publicId``) and the address is built from the site's own URL settings (``site_settings``, the ``urls`` block of its ``projection.json``) with the ``story_address`` code the
announcements use, so it is exactly the path the projector writes.

A list or search row does not carry the Story's metadata, so a pinned id (rare: an editor's choice, or the fresh id a colliding new Story was given) shows the computed one
there; ``stories show`` reads the whole row and is exact.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from .story_public_id import PUBLIC_ID_KEY, PublicIdError, _metadata_of, computed_public_id, public_id_for


def public_id_of(row: Mapping[str, Any]) -> str | None:
    """The public id of an Item or search-entry row: its pinned ``publicId``, else the hash of its language group (a translation's ``sourceLineageId`` when the row
    carries no group; a tenant prefix is not part of it) or of its own lineage. ``None`` for a row with none of them or a malformed pin."""
    lineage = str(row.get("lineageId") or row.get("itemLineageId") or row.get("id") or "")
    group = str(row.get("languageGroupId") or row.get("sourceLineageId") or lineage).split("#")[-1]
    pinned = row.get(PUBLIC_ID_KEY) or _metadata_of(row).get(PUBLIC_ID_KEY)
    try:
        return public_id_for(group, pinned) if group else None
    except PublicIdError:
        return computed_public_id(group) if group else None


def site_origin(environ: Mapping[str, str] | None = None) -> str | None:
    """The site's public origin: ``PAPYRUS_SITE_PUBLIC_URL`` or ``PAPYRUS_SITE_ORIGIN`` where the deploy sets one, else ``site.productionUrl`` of the settings
    ``site_settings`` finds (the site's checkout, ``PAPYRUS_SITE_STATIC_DIR``, or the copy bundled into the hosted tools)."""
    import json

    from .site_settings import SETTINGS_FILE, site_static_directory

    environment = os.environ if environ is None else environ
    for name in ("PAPYRUS_SITE_PUBLIC_URL", "PAPYRUS_SITE_ORIGIN"):
        value = (environment.get(name) or "").strip().rstrip("/")
        if value.startswith("https://"):
            return value
    directory = site_static_directory(None, environment)
    path = directory / SETTINGS_FILE if directory is not None else None
    if path is None or not path.is_file():
        return None
    site = json.loads(path.read_text(encoding="utf-8")).get("site")
    value = str((site or {}).get("productionUrl") or "").strip().rstrip("/") if isinstance(site, dict) else ""
    return value or None


class PublicAddresses:
    """Builds a Story's public address from the site's URL settings; read once per answer. ``address`` is ``None`` where the site's settings are not known here, or
    the Story has no page (no slug, a section the site gives no page, a translation: its type segment is the language's own and is not in the settings)."""

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        from .site_settings import site_urls_for_checks
        from .story_address import SiteAddresses

        environment = os.environ if environ is None else environ
        self.origin = site_origin(environment)
        try:
            urls = site_urls_for_checks(environment)
            self.addresses = SiteAddresses.from_urls(urls) if urls else None
        except (ValueError, OSError):
            self.addresses = None

    def path(self, row: Mapping[str, Any], public_id: str | None) -> str | None:
        if self.addresses is None or not public_id:
            return None
        lineage, group = str(row.get("lineageId") or row.get("itemLineageId") or ""), str(row.get("languageGroupId") or row.get("sourceLineageId") or "").split("#")[-1]
        if row.get("sourceLineageId") or (group and lineage and group != lineage):
            return None   # a translation is addressed under its language's own prefix and type segment
        return self.addresses.path(item_type=row.get("type"), section=row.get("section"), slug=str(row.get("slug") or ""), public_id=public_id)

    def fields(self, row: Mapping[str, Any]) -> dict[str, Any]:
        """``publicId``, ``publicPath`` and ``publicUrl`` for one row (the last two ``None`` where unknown)."""
        public_id = public_id_of(row)
        path = self.path(row, public_id)
        return {"publicId": public_id, "publicPath": path, "publicUrl": f"{self.origin}{path}" if path and self.origin else None}


def with_public_mapping(rows: list[dict[str, Any]], environ: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """Each Story row with its public id, path and address beside its lineage id. ``publicUrl`` is ``None`` (and ``publicPath`` may be) where the site's URL settings
    are not available to this caller; the public id never is."""
    addresses = PublicAddresses(environ)
    return [{**row, **addresses.fields(row)} for row in rows]
