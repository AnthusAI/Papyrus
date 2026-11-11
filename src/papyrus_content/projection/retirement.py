"""Retired stories whose old addresses redirect to another story (``papyrus stories retire``, docs/content-item-lifecycle.md).

A retired story is unpublished: its pages, listing entries, sitemap and feed lines go like any unpublished story's. What stays is a small
record beside the item states in the site store, ``_papyrus/retired/<item id>.json``: the story it redirects to (by lineage, so a rename of the
target is followed) and every request path the retired story has been served at, worked out by the projection from what it remembers of the
story (its pages, the pages of its former type or address, its aliases). The redirects are *derived* from that record and the target's
current page every time they are needed, so they always point at the target's final address and never at a chain.

Nothing here reads the CMS: the engine hands it the record, the site index and the projector.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import quote

from .model import ItemSummary, SiteIndex
from .writers import STATE_PREFIX, PageWriter, request_paths_for_key

RETIRED_PREFIX = STATE_PREFIX + "retired/"
MARKDOWN_SUFFIX = ".md"


@dataclass(frozen=True)
class RetiredRedirect:
    item_id: str
    target_lineage_id: str
    #: Every request path the retired story answered at, the canonical ones first. Never a path of a page that is live (checked when used).
    sources: tuple[str, ...]


def retired_key(item_id: str) -> str:
    return f"{RETIRED_PREFIX}{quote(item_id, safe='')}.json"


def write_retired(store: PageWriter, record: RetiredRedirect) -> None:
    body = json.dumps(
        {"itemId": record.item_id, "targetLineageId": record.target_lineage_id, "sources": list(record.sources)}, sort_keys=True
    ).encode("utf-8")
    store.put(retired_key(record.item_id), body)


def _record_from(body: bytes) -> RetiredRedirect:
    raw = json.loads(body.decode("utf-8"))
    return RetiredRedirect(raw["itemId"], raw["targetLineageId"], tuple(raw.get("sources") or ()))


def read_retired(store: PageWriter, item_id: str) -> RetiredRedirect | None:
    body = store.get(retired_key(item_id))
    return None if body is None else _record_from(body)


def list_retired(store: PageWriter) -> list[RetiredRedirect]:
    found = []
    for entry in store.list(RETIRED_PREFIX):
        body = store.get(entry.key)
        if body is not None:
            found.append(_record_from(body))
    return found


def forget_retired(store: PageWriter, item_id: str) -> None:
    store.delete(retired_key(item_id))


def served_paths(projector, keys: Iterable[str]) -> tuple[str, ...]:
    """Every request path the page keys are served at: for each key the canonical path first, then the stored key's own paths."""
    canonical = getattr(projector, "canonical_path", None)
    paths: list[str] = []
    for key in keys:
        if canonical is not None:
            paths.append(canonical(key))
        paths.extend(request_paths_for_key(key))
    return tuple(dict.fromkeys(paths))


def sources_for(projector, keys: Iterable[str], aliases: Iterable[str]) -> tuple[str, ...]:
    """The paths a retired story has been served at: those of every page key it ever had, then its aliases."""
    alias_paths = tuple(alias if alias.startswith("/") else "/" + alias for alias in aliases)
    return tuple(dict.fromkeys((*served_paths(projector, keys), *alias_paths)))


def target_summary(site: SiteIndex, target_lineage_id: str) -> ItemSummary | None:
    return next((summary for summary in site.items if summary.lineage_id == target_lineage_id), None)


def target_paths(projector, summary: ItemSummary) -> tuple[str, str] | None:
    """``(page path, Markdown twin path)`` of the story a redirect points at, the twin falling back to the page; None when it has no page."""
    keys = projector.item_page_paths(summary)
    if not keys:
        return None
    page = served_paths(projector, [keys[0]])[0]
    twin = next((served_paths(projector, [key])[0] for key in keys if key.endswith(MARKDOWN_SUFFIX)), page)
    return page, twin


def redirects_for(projector, site: SiteIndex, records: Iterable[RetiredRedirect], live_paths: frozenset[str]) -> dict[str, str]:
    """``{source: target}`` for the retired stories: each source goes straight to the target's current page, its Markdown twin to the target's twin.

    A source that is a live page now is left out (a page always wins over a redirect), and so is any record whose target has no page."""
    mapping: dict[str, str] = {}
    for record in records:
        summary = target_summary(site, record.target_lineage_id)
        paths = target_paths(projector, summary) if summary is not None else None
        if paths is None:
            continue
        page, twin = paths
        for source in record.sources:
            target = twin if source.endswith(MARKDOWN_SUFFIX) else page
            if source not in live_paths and source != target:
                mapping[source] = target
    return mapping
