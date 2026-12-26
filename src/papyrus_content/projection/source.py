"""Read published content from the CMS as projection input."""

from __future__ import annotations

import dataclasses
import json
import time
from functools import cached_property
from pathlib import PurePosixPath
from typing import Any

from ..markus_export import EXPORTED_TYPES, item_output_path
from ..markus_renderer.build import page_slug
from ..markus_renderer.derive import compose_source
from ..publishing import published_item_id_for
from ..published_reviewer import front_matter_with_recorded_reviewer
from .body_cache import BodyCache, version_fingerprint
from .model import ItemSummary, ProjectedItem, SiteIndex
from .story_stars import current_stars, known_stars, stars_of_lineage
from .site_relations import SiteRelations, read_site_relations
from .stored import PROJECTION_METADATA_KEY, projection_metadata
from ..item_language import bare_group_id, is_localization_of, item_language, item_language_group, localization_original


class ProjectionSourceError(Exception):
    pass


def _metadata_of(row: dict) -> dict:
    value = row.get("metadata")
    if isinstance(value, str):
        value = json.loads(value) if value.strip() else {}
    return value if isinstance(value, dict) else {}


def _stored_projection(metadata: dict) -> dict:
    stored = metadata.get(PROJECTION_METADATA_KEY)
    if isinstance(stored, dict):
        return stored
    return projection_metadata(metadata.get("frontMatterYaml"))


def served(summaries) -> list[ItemSummary]:
    """The summaries the site serves: every Story of its own, and each translation whose original is among them. A translation is served only while its
    original is published (docs/story-translation-procedure.md, "Publishing a translation"); the original's record and the translation's are untouched."""
    summaries = list(summaries)
    lineages = {summary.lineage_id for summary in summaries}
    return [summary for summary in summaries
            if not is_localization_of(summary.lineage_id, summary.language_group_id, summary.language) or summary.language_group_id in lineages]


def split_output_path(output_path: str, *, nested: bool = False) -> tuple[str | None, str]:
    """The section (first directory) and slug of an item path.

    The slug is the file stem. With ``nested`` it is the whole path under the section, each segment slugified and
    joined by ``/``, so ``examples/intro/first.md`` is the ``intro/first`` item of ``examples`` (page ``/examples/intro/first/``).
    """
    path = PurePosixPath(output_path)
    section = path.parts[0] if len(path.parts) > 1 else None
    if nested and section is not None:
        segments = [*path.parts[1:-1], path.stem]
        return section, "/".join(page_slug(segment) for segment in segments)
    return section, page_slug(path.stem)


def summary_from_row(row: dict, *, item_id: str | None = None, tenant_id: str | None = None) -> ItemSummary:
    """The summary a page is placed and drawn from. The row names its own tenant, so a caller that passes none still gets the Story's real public id."""
    metadata = _metadata_of(row)
    output_path = item_output_path(row)
    section, slug = split_output_path(output_path, nested=bool(row.get("nestedSlug")))
    stored = _stored_projection(metadata)
    localization = metadata.get("localization") if isinstance(metadata.get("localization"), dict) else {}
    return ItemSummary(
        item_id=item_id or row.get("sourceItemId") or row["id"],
        type=row.get("type") or "",
        section=section,
        slug=slug,
        output_path=output_path,
        version_number=row.get("versionNumber"),
        title=row.get("title"),
        page_title=stored.get("pageTitle"),
        front_matter=front_matter_with_recorded_reviewer(stored.get("frontMatter") or {}, metadata),
        aliases=tuple(row.get("aliases") or ()),
        published_at=row.get("publishedAt"),
        lineage_id=row.get("itemLineageId") or row.get("lineageId") or None,
        language=row.get("language") or None,
        language_group_id=bare_group_id(row.get("languageGroupId"), tenant_id or row.get("tenantId")),
        translation_kind=("authored" if metadata.get("authoredEdition", {}).get("kind") == "independent" else localization.get("translation") or None),
        public_id_override=str(metadata["publicId"]) if metadata.get("publicId") else None,
        version_published_at=row.get("versionPublishedAt") or None,
        legacy_key=_legacy_key(metadata, row.get("language")),
    )


def _legacy_key(metadata: dict, language: str | None) -> str | None:
    """This language's frozen pre-switch page key, from ``metadata.legacyPaths`` (``public_id_claims.LEGACY_PATHS_KEY``)."""
    paths = metadata.get("legacyPaths")
    if not isinstance(paths, dict) or not paths:
        return None
    key = paths.get(language) if language else (next(iter(paths.values())) if len(paths) == 1 else None)
    return str(key) if key else None


def projected_item_from_row(row: dict) -> ProjectedItem:
    metadata = _metadata_of(row)
    return ProjectedItem(
        summary=summary_from_row(row),
        source_text=compose_source(metadata.get("frontMatterYaml"), row.get("bodyMarkus") or ""),
    )


def is_projectable(row: dict, extra_types: tuple[str, ...] = ()) -> bool:
    """A published row of a projected type: ``article`` and ``page``, plus the types a site lists (``listings.types`` in projection.json)."""
    return row.get("status") == "published" and (row.get("type") in EXPORTED_TYPES or row.get("type") in extra_types)


def replace_item(site: SiteIndex, item_id: str, summary: ItemSummary | None) -> SiteIndex:
    """The site with one item swapped for ``summary``, or without it when ``summary`` is None."""
    remaining = [existing for existing in site.items if existing.item_id != item_id]
    if summary is not None:
        remaining.append(summary)
    ordered = tuple(sorted(remaining, key=lambda existing: existing.output_path))
    return dataclasses.replace(site, items=ordered)


def with_saved_version(site: SiteIndex, summary: ItemSummary) -> SiteIndex:
    """The site as it would be with ``summary`` drawn in place of the version of its Story that is published (or added, when none is): what a draft preview is drawn against."""
    remaining = [existing for existing in site.items if existing.lineage_id != summary.lineage_id or existing.item_id == summary.item_id]
    ordered = tuple(sorted([*(item for item in remaining if item.item_id != summary.item_id), summary], key=lambda existing: existing.output_path))
    return dataclasses.replace(site, items=ordered)


#: The stages of a Story that is not on its way to readers: it gets no draft preview (docs/story-public-ids.md, "Draft previews").
NO_PREVIEW_STAGES = ("spiked", "retired", "published")


LISTING_CLOCK_MARGIN_SECONDS = 2.0   # the job's clock and the read's are two machines': a remembered listing must be at least this much newer than the request

class PublishedContentSource:
    """Published items of one site, read through an authoring (IAM) GraphQL client."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self._loaded_rows: dict[str, dict] = {}
        #: Item types beyond ``article`` and ``page`` that are projected. The projection context fills it from the projector's settings.
        self.extra_types: tuple[str, ...] = ()
        #: Where the editors' private Story ratings are kept (``story_stars.py``). Without one, listings keep their newest-first order.
        self.star_store: Any = None
        #: The kept source texts of published versions (``body_cache.py``). The projection context sets it when it keeps state in the store.
        self.body_cache: BodyCache | None = None
        #: ``{item id: (summary, version fingerprint)}`` from the last :meth:`site_index`, so a body can be taken from the cache without a read.
        self._indexed: dict[str, tuple[ItemSummary, str | None]] = {}
        #: The last read of the published listing and when it began (``time.time``). A drain hands it from one build to the next (``handler.drain_queue``).
        self.listing_memo: tuple[float, list[dict]] | None = None
        #: The time the next :meth:`site_index` must not predate: the build's job was asked for then, after its row was written. None: always read.
        self.listing_needed_since: float | None = None

    @property
    def _tenant_id(self) -> str | None:
        return getattr(self._client, "tenant_id", None)

    def _summary(self, row: dict, *, item_id: str | None = None) -> ItemSummary:
        """A summary of a published row (or an Item row): every row a CMS source reads carries its language and group (``papyrus stories backfill-languages``
        writes them on rows older than the fields); a row without them is refused, never read as the primary language."""
        item_language(row), item_language_group(row)
        return summary_from_row(row, item_id=item_id, tenant_id=self._tenant_id)

    def serving_languages(self):
        """The site's languages as served (``language_serving.serving_languages``), from the editorial check settings: one read."""
        from ..editorial_checks import settings_from_row
        from ..language_serving import serving_languages

        return serving_languages(settings_from_row(self._client.get_record("EditorialCheckSettings", "settings")))

    def entity_label_strings(self, tags: tuple[str, ...], section_ids: tuple[str, ...]) -> dict[str, dict[str, str]]:
        """``{language: {"section.<id>.label": name, "section.<id>.description": text}}`` from the current section labels of each language: one query per
        section for all its languages. The section ids are the ones the primary language's interface strings name. A held, stale or missing label gives
        nothing, so a page never shows words nobody checked."""
        from ..entity_labels.keys import CURRENT, PREFERRED, SECTION, entity_key
        from ..entity_labels.store import LabelStore

        found: dict[str, dict[str, str]] = {tag: {} for tag in tags}
        store = LabelStore(self._client)
        for section_id in section_ids:
            for row in store.of_entity(entity_key(SECTION, section_id)):
                if row.get("language") in found and row.get("role") == PREFERRED and row.get("syncState") == CURRENT:
                    found[row["language"]][f"section.{section_id}.label"] = row["text"]
                    if row.get("description"):
                        found[row["language"]][f"section.{section_id}.description"] = row["description"]
        return found

    def published_row(self, item_id: str) -> dict | None:
        item = self._client.get_record("Item", item_id)
        if item is None:
            return None
        lineage_id = item.get("lineageId") or item_id
        row = self._client.get_record("PublishedItem", published_item_id_for(lineage_id))
        if row is None or not is_projectable(row, self.extra_types):
            return None
        original = localization_original(row, self._tenant_id)
        if original is not None:
            live = self._client.get_record("PublishedItem", published_item_id_for(original))
            if live is None or not is_projectable(live, self.extra_types):
                return None   # a translation is served only while its original is published
        return row

    def published_summary(self, item_id: str) -> ItemSummary | None:
        """Read the summary used for rendering, without loading or caching the body."""
        row = self.published_row(item_id)
        return self._summary(row) if row is not None else None

    def localizations_of(self, lineage_id: str) -> list[str]:
        """The source item ids of the published translations of the Story ``lineage_id``: the pages whose being served changes when this Story is published
        or taken down. One query on the language group and a point read per translation."""
        found = []
        for lineage in sorted({row.get("lineageId") or row["id"] for row in self._client.list_by_index("itemsByLanguageGroup", lineage_id)} - {lineage_id}):
            row = self._client.get_record("PublishedItem", published_item_id_for(lineage))
            if row is not None:
                found.append(row.get("sourceItemId") or row["id"])
        return found

    def lineage_id_of(self, item_id: str) -> str:
        item = self._client.get_record("Item", item_id)
        return (item.get("lineageId") if item else None) or item_id

    def published_item(self, item_id: str) -> ProjectedItem | None:
        row = self.published_row(item_id)
        if row is None:
            return None
        self._loaded_rows[item_id] = row
        item = self._projected(row)
        if self.body_cache is not None:
            self.body_cache.put(item.summary.item_id, version_fingerprint(row), item.source_text)
        return item

    def _projected(self, row: dict) -> ProjectedItem:
        return ProjectedItem(summary=self._summary(row), source_text=projected_item_from_row(row).source_text)

    def draft_item(self, item_id: str) -> ProjectedItem | None:
        """The current version of the Story ``item_id`` belongs to, drawn as it would be published, when the Story is a draft that a preview may show: none of its
        versions is published (no PublishedItem of its lineage), it is a Story of a projected type and it is not spiked or
        retired. Otherwise None. A point read of the item, a point read of the published row and one lineage query (docs/story-public-ids.md, "Draft previews")."""
        from ..content_item_lifecycle import RETIRED_INTO_KEY, is_story_item_type
        from ..item_language import ItemLanguageMissing
        from ..publishing import project_item_to_published

        row = self._client.get_record("Item", item_id)
        if row is None:
            return None
        lineage_id = row.get("lineageId") or item_id
        if self._client.get_record("PublishedItem", published_item_id_for(lineage_id)) is not None:
            return None   # a live Story keeps showing its published version; a newer draft of it is not previewed
        versions = [version for version in self._client.list_by_index("itemsByLineageAndVersion", lineage_id) if version.get("versionState") != "superseded"]
        newest = max(versions, key=lambda version: int(version.get("versionNumber") or 0), default=None)
        current = row if newest is None or newest.get("id") == row.get("id") else (self._client.get_record("Item", newest["id"]) or row)
        if not is_story_item_type(current.get("type")) or not (current.get("type") in EXPORTED_TYPES or current.get("type") in self.extra_types):
            return None
        if current.get("stage") in NO_PREVIEW_STAGES or current.get("status") == "published" or _metadata_of(current).get(RETIRED_INTO_KEY):
            return None
        try:
            drafted, _media = project_item_to_published(
                current, [], published_at=current.get("publishedAt") or current.get("updatedAt") or current.get("versionCreatedAt") or "",
                version_published_at=current.get("updatedAt") or current.get("versionCreatedAt") or "", version_published_by="draft",
                version_number=int(current.get("versionNumber") or 1),
            )
            return ProjectedItem(summary=self._summary(drafted, item_id=current["id"]), source_text=projected_item_from_row(drafted).source_text)
        except ItemLanguageMissing:
            return None   # a row older than the language fields: `papyrus stories backfill-languages` gives it one, then its next save previews it
    def saved_version_item(self, row: dict) -> ProjectedItem:
        """A saved version (an Item row, published or not) as the item the projector draws: its own id, its own text."""
        return ProjectedItem(summary=self._summary(row, item_id=row["id"]), source_text=projected_item_from_row(row).source_text)

    def item_summary(self, item_id: str) -> ItemSummary:
        item = self._client.get_record("Item", item_id)
        if item is None:
            raise ProjectionSourceError(f"No item {item_id}")
        return self._summary(item, item_id=item_id)

    def load_item(self, item_id: str) -> ProjectedItem:
        """An item with its body, for a page that needs another Story's text (``llms-full.txt``, a section's introduction, the item-pages follow-up).

        In order: a row this source already read; the body cache, when the listing data says the published version is the one kept; AppSync."""
        cached = self._loaded_rows.get(item_id)
        indexed = self._indexed.get(item_id)
        if cached is not None and indexed is not None and version_fingerprint(cached) != indexed[1]:
            cached = None   # read before a later publish of this item: the listing data names a newer version
        if cached is not None:
            return self._projected(cached)
        if indexed is not None and self.body_cache is not None:
            source_text = self.body_cache.get(item_id, indexed[1])
            if source_text is not None:
                return ProjectedItem(summary=indexed[0], source_text=source_text)
        item = self.published_item(item_id)
        if item is None:
            raise ProjectionSourceError(f"Item {item_id} is not published")
        return item

    @cached_property
    def _spime_policy(self) -> tuple[str, str | None]:
        from ..spime_settings import spime_policy
        return spime_policy(self._client)

    def load_spime(self, summary: ItemSummary):
        from .spime_source import load_public_spime
        mode, rollout = self._spime_policy
        return load_public_spime(self, self._client, summary, mode=mode, rollout=rollout)

    def hold_site_index(self) -> None:
        """Until :meth:`release_site_index`, the first site index read is kept and handed to every later :meth:`site_index` (an operation on one Story reads the site
        once, not once for finding the Story and again for drawing it). :meth:`fresh_site_index` still reads anew: it is the check that nothing was published meanwhile."""
        self._site_index_held = True
        self._held_site_index = None

    def release_site_index(self) -> None:
        self._site_index_held, self._held_site_index = False, None

    def is_published(self, ident: str) -> bool:
        """Is there a published version of the Story with this lineage id (or the item with this id)? One read by key, no listing."""
        ident = str(ident or "").strip()
        if not ident:
            return False
        for candidate in dict.fromkeys([published_item_id_for(ident), ident]):
            if self._client.get_record("PublishedItem", candidate) is not None:
                return True
        return False

    def fresh_site_index(self) -> SiteIndex:
        """The site index from a new read of the listing, whatever was remembered: the check that no publish landed while a page was drawn."""
        self.listing_memo = None
        self._held_site_index = None
        return self.site_index()

    def _listing_rows(self) -> list[dict]:
        """The listing rows: the drain's last read when it began after this build's job was asked for (so it holds the build's own row), else a new read.
        Every read is remembered for the next build."""
        memo, since = self.listing_memo, self.listing_needed_since
        if memo is not None and since is not None and memo[0] >= since + LISTING_CLOCK_MARGIN_SECONDS:
            return memo[1]
        began = time.time()
        rows = self._client.list_published_item_summaries()
        self.listing_memo = (began, rows)
        return rows

    def site_index(self) -> SiteIndex:
        if getattr(self, "_site_index_held", False):
            if getattr(self, "_held_site_index", None) is None:
                self._held_site_index = self._read_site_index()
            return self._held_site_index
        return self._read_site_index()

    def _read_site_index(self) -> SiteIndex:
        indexed: dict[str, tuple[ItemSummary, str | None]] = {}
        for row in self._listing_rows():
            if is_projectable(row, self.extra_types):
                summary = self._summary(row)
                indexed[summary.item_id] = (summary, version_fingerprint(row))
        indexed = {summary.item_id: indexed[summary.item_id] for summary in served(summary for summary, _fingerprint in indexed.values())}
        self._indexed = indexed
        ordered = tuple(sorted((summary for summary, _fingerprint in indexed.values()), key=lambda summary: summary.output_path))
        return SiteIndex(items=ordered, load_item=self.load_item, load_spime=self.load_spime, story_stars=self.story_stars(ordered), relations=self.site_relations(ordered))

    def story_stars(self, summaries) -> dict[str, int]:
        """``{lineage id: stars}`` of the rated Stories among ``summaries``: one request for the stored ratings, and one more for each Story not seen before.

        Stars are private and are read here, at projection time. They go to the projector inside the :class:`SiteIndex` and nowhere else.
        """
        if self.star_store is None:
            return {}
        return known_stars(self.star_store, (summary.lineage_id for summary in summaries), lambda lineage: stars_of_lineage(self._client, lineage))

    def with_current_stars(self, site: SiteIndex, lineage_id: str | None) -> SiteIndex:
        """``site`` with the rating the Story ``lineage_id`` has now: the stored ratings can be behind when a rating's own task was lost (``story_stars.py``)."""
        if self.star_store is None or not lineage_id:
            return site
        stars = current_stars(self.star_store, lineage_id, site.story_stars, lambda lineage: stars_of_lineage(self._client, lineage))
        if stars == dict(site.story_stars):
            return site
        return dataclasses.replace(site, items=tuple(list(site.items)), story_stars=stars)   # a projector keeps what it planned for a site by its ``items`` tuple

    def site_relations(self, summaries) -> SiteRelations:
        """The ``based_on`` Reference addresses and concept links of the published Stories (``site_relations.py``): indexed reads, about ten requests for a site of 120 Stories."""
        summaries = tuple(summaries)
        return read_site_relations(
            self._client,
            [(summary.item_id, summary.lineage_id, summary.published_at, summary.language_group_id) for summary in summaries],
            [str(summary.front_matter["entityKey"]) for summary in summaries if isinstance(summary.front_matter.get("entityKey"), str)],
        )

    def all_published_items(self) -> list[ProjectedItem]:
        """Every published item with its body: a whole-table read, for the whole-site render. It also fills the body cache."""
        rows = [row for row in self._client.list_records("PublishedItem") if is_projectable(row, self.extra_types)]
        for row in rows:
            self._loaded_rows[row.get("sourceItemId") or row["id"]] = row
        items = [self._projected(row) for row in rows]
        kept = {summary.item_id for summary in served(item.summary for item in items)}
        rows, items = [row for row, item in zip(rows, items) if item.summary.item_id in kept], [item for item in items if item.summary.item_id in kept]
        if self.body_cache is not None:
            for row, item in zip(rows, items):
                self.body_cache.put(item.summary.item_id, version_fingerprint(row), item.source_text)
            self.body_cache.retain(item.summary.item_id for item in items)
        return sorted(items, key=lambda item: item.summary.output_path)

    def indexed_items(self) -> tuple[SiteIndex, list[ProjectedItem]]:
        """The site index and every item with its body, from the listing data and the body cache: the work of
        :meth:`all_published_items` for the item-pages follow-up, at the cost of the listing read plus one read per body not kept."""
        site = self.site_index()
        items = [self.load_item(summary.item_id) for summary in site.items]
        if self.body_cache is not None:
            self.body_cache.retain(summary.item_id for summary in site.items)
        return site, items
