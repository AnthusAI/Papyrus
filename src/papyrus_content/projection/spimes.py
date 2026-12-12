"""The published, disclosure-filtered story history consumed by the static projector."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import unicodedata
import io
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit


from .model import ItemSummary
from .stored import CARD_IMAGE_KEYS, NIGHT_IMAGE_KEYS, projection_metadata

PUBLIC_KINDS = frozenset({"first_publication", "revision_published", "correction", "public_metadata_changed", "withdrawal"})


@dataclass(frozen=True)
class SpimeMedia:
    """A rendition whose bytes, publication rights and stable identity the site's loader verified."""
    asset_id: str
    url: str
    uploader: PublicActor | None = None
    _verified_inline: bool = field(default=False, init=False, repr=False)

    @classmethod
    def from_webp(cls, asset_id: str, data: bytes, *, uploader: PublicActor | None = None) -> SpimeMedia:
        """Embed loader-authorized raster bytes. Content supplied in Markdown cannot create an inline rendition."""
        from PIL import Image

        with Image.open(io.BytesIO(data), formats=["WEBP"]) as picture:
            picture.verify()
        rendition = cls(asset_id, "data:image/webp;base64," + base64.b64encode(data).decode("ascii"), uploader)
        object.__setattr__(rendition, "_verified_inline", True)
        return rendition

    def renderable(self) -> bool:
        return self._verified_inline or safe_link(self.url, same_site=True)


@dataclass(frozen=True)
class SpimeVersion:
    number: int | None
    title: str
    body_markus: str
    media: Mapping[str, SpimeMedia] = field(default_factory=dict)
    cover_src: str = ""
    deck: str = ""
    cover_dark_src: str = ""
    byline: str | None = None
    section: str | None = None
    tags: tuple[str, ...] | None = None
    cover_credit: str = ""
    cover_approval: str = ""


def publication_number(value) -> int | None:
    """A numbered PublishedItem image is the authority for its reader-facing ordinal."""
    return value if type(value) is int and value > 0 else None


def published_spime_version(row: Mapping, *, media: Mapping[str, SpimeMedia]) -> SpimeVersion:
    """Adapt one verified, previously published version. Private front matter never reaches the renderer."""
    metadata = row.get("metadata") or {}
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    body = row.get("bodyMarkus") or ""
    projected = metadata.get("projection") or {}
    front = projected.get("frontMatter")
    if not isinstance(front, dict):
        front = projection_metadata(metadata.get("frontMatterYaml"), body)["frontMatter"]

    def text(*values):
        return next((value.strip() for value in values if isinstance(value, str) and value.strip()), "")

    from ..authors import author_names
    from ..markus_renderer.content_markup import visible_credit
    from ..story_illustration import normalize_path
    from .public_data import tags_of

    raw_tags = front.get("tags")
    if isinstance(raw_tags, list):
        raw_tags = [t for t in raw_tags if isinstance(t, str)]
    tags = tags_of(raw_tags) if isinstance(raw_tags, (str, list)) else ()
    raw_authors = front.get("authors", front.get("author"))
    records = raw_authors if isinstance(raw_authors, list) else [raw_authors]
    names = author_names([a for a in records if isinstance(a, str) or (isinstance(a, dict) and isinstance(a.get("name"), str))])

    cover_src = text(*(front.get(key) for key in CARD_IMAGE_KEYS))
    record = front.get("coverImage")
    if not (cover_src and isinstance(record, dict) and normalize_path(record.get("srcPath")) == normalize_path(cover_src)):
        record = {}
    cover_credit = ""
    if cover_src:
        cover_credit = visible_credit(text(front.get("imageCredit"), front.get("coverCredit"), record.get("credit"))) or ""
    recorded_approval = ((text(record.get("approvedBy")) and record.get("approvedAt"))
                         or (text(record.get("pickedBy")) and record.get("pickedAt")))
    cover_approval = text(record.get("publicApprovalLabel")) if recorded_approval else ""
    return SpimeVersion(publication_number(row.get("versionNumber")), text(row.get("headline"), front.get("title"), row.get("title")), body,
                        media, cover_src,
                        text(row.get("deck"), front.get("dek"), front.get("deck"), front.get("subtitle"), front.get("description"), front.get("summary")),
                        text(*(front.get(k) for k in NIGHT_IMAGE_KEYS)), text(row.get("byline"), front.get("byline"), ", ".join(names)),
                        text(row.get("section")), tags, cover_credit, cover_approval)




@dataclass(frozen=True)
class PublicActor:
    category: str
    display_name: str = ""
    vendor: str = ""
    product: str = ""
    model: str = ""
    version: str = ""
    version_unavailable: bool = False


@dataclass(frozen=True)
class PublicEvent:
    kind: str
    at: str
    identifier: str
    actor: PublicActor
    reason: str = ""
    evidence: tuple[tuple[str, str], ...] = ()
    approval: str = ""
    before: SpimeVersion | None = None
    after: SpimeVersion | None = None
    affected_versions: tuple[int, ...] = ()
    withheld: bool = False
    version_actor: PublicActor | None = None
    related_link: tuple[bool, bool] | None = None


@dataclass(frozen=True)
class PublicStorySpime:
    published_at: str
    coverage_from: str | None
    events: tuple[PublicEvent, ...]
    updated_at: str | None
    current_public_version: int | None = None
    development_incomplete: bool = False
    full_history: bool = False


def _actor(value: Mapping | None) -> PublicActor:
    p = value or {}
    if p.get("actorKind") == "person":
        return PublicActor("person", str(p.get("publicDisplayName") or ""))
    if p.get("actorKind") == "agent" and p.get("executionMode") in {"interactive", "autonomous"}:
        mode = p["executionMode"]
        return PublicActor(mode, str(p.get("publicDisplayName") or "") if mode == "interactive" else "",
                           str(p.get("agentVendor") or ""), str(p.get("agentProduct") or ""), str(p.get("modelName") or ""),
                           str(p.get("modelVersion") or ""), p.get("modelVersionStatus") == "unavailable")
    return PublicActor("unrecorded")


def safe_link(url: str, *, same_site=False) -> bool:
    if not url or "\\" in url or url.startswith("//") or any(char.isspace() or ord(char) < 32 for char in url):
        return False
    try:
        parts = urlsplit(url)
        if parts.scheme:
            return not same_site and parts.scheme == "https" and bool(parts.hostname) and not parts.username and not parts.password
        return url.startswith("/") and not parts.netloc
    except ValueError:
        return False


def _instant(value: str) -> dt.datetime:
    instant = dt.datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise ValueError("A spime event needs an absolute publication time.")
    return instant


def _text_hashes(version: SpimeVersion) -> set[str]:
    from lxml import html
    from ..markus_renderer.convert import convert_text_in_process
    from .standard.spimes import _snapshot_blocks

    from ..authors import author_names
    values = [version.byline, *author_names(version.byline), version.section, *(version.tags or ()), version.cover_credit, version.cover_approval]
    for fragment in _snapshot_blocks(version, convert_text_in_process, "", image_text=values):
        root = html.fragment_fromstring(fragment, create_parent="div")
        for node in root.xpath(".//p|.//li|.//dd|.//dt|.//td|.//th|.//blockquote|.//h1|.//h2|.//h3|.//h4|.//h5|.//h6|.//figcaption|.//pre|.//img"):
            text = node.get("alt") if node.tag == "img" else node.text_content()
            values.append(text)
    normalized = (" ".join(unicodedata.normalize("NFKC", value).casefold().split()) for value in values if value)
    return {hashlib.sha256(value.encode()).hexdigest() for value in normalized if value}


def withdrawn_text_hashes(before: SpimeVersion, after: SpimeVersion) -> set[str]:
    """Private digests for removed paragraphs and captions. The renderer checks every later comparison against them."""
    return _text_hashes(before) - _text_hashes(after)


def build_public_spime(summary: ItemSummary, events: Iterable[Mapping], *, rollout_at: str | None,
                       current_public_version: int | None = None,
                       load_snapshot: Callable[[str, str], SpimeVersion | None] | None = None,
                       development: Mapping[str, Mapping] | None = None,
                       load_development: Callable[[Mapping], SpimeVersion] | None = None,
                       live_version_published_at: str | None = None) -> PublicStorySpime | None:
    """Materialize one authorized lineage. Check every suppression before loading or exposing a snapshot."""
    full = development is not None
    if not summary.published_at or (not full and not rollout_at):
        return None
    publication = _instant(summary.published_at)
    rollout = _instant(rollout_at) if rollout_at and not full else publication
    rows = list(events)
    holds = [r for r in rows if r.get("kind") == "suppression"]
    hidden_versions = {ref for row in holds for ref in row.get("suppressedVersionIds") or ()}
    hidden_assets = {ref for row in holds for ref in row.get("suppressedAssetIds") or ()}
    hidden_snapshots = {ref for row in holds for ref in row.get("suppressedSnapshotIds") or ()}
    hidden_text = {digest for row in holds for digest in row.get("suppressedTextHashes") or ()}
    hold_comparisons = any(row.get("withholdFutureComparisons") or
                           ("withholdFutureComparisons" in row and not row.get("publicMetadataChecked")) for row in holds)
    snapshots = {}
    withheld_keys = set()

    def disclose(value):
        if value is None:
            return None, False
        blocked = any(asset.asset_id in hidden_assets or source in hidden_assets or asset.url in hidden_assets
                      for source, asset in value.media.items())
        blocked = blocked or bool(hidden_text and hidden_text.intersection(_text_hashes(value)))
        return (None, True) if blocked else (value, False)

    def version(ref, snapshot_id):
        key = ref, snapshot_id
        if hold_comparisons or ref in hidden_versions or snapshot_id in hidden_snapshots:
            withheld_keys.add(key)
            return None
        if not ref or not snapshot_id:
            return None
        if key not in snapshots:
            if load_snapshot is None:
                raise ValueError("The publication snapshot loader is required.")
            value, blocked = disclose(load_snapshot(ref, snapshot_id))
            if blocked:
                withheld_keys.add(key)
            snapshots[key] = value
        return snapshots[key]

    public = []
    published_refs = set()
    initial = PublicEvent("first_publication", summary.published_at, "publication", PublicActor("unrecorded"))
    for row in rows:
        kind = row.get("kind")
        if row.get("visibility") != "public" or kind not in PUBLIC_KINDS:
            continue
        when = _instant(row["occurredAt"])
        if when < max(publication, rollout):
            continue
        if row.get("publishedVersionId"):
            published_refs.add(row["publishedVersionId"])
        if kind == "first_publication":
            if when == publication:
                initial = replace(initial, actor=_actor(row.get("provenance")))
            continue
        references = row.get("affectedVersionIds") or ()
        previous, following = row.get("previousPublishedVersionId"), row.get("publishedVersionId")
        sides = (previous, row.get("previousSnapshotId")), (following, row.get("publishedSnapshotId"))
        before, after = None, None
        if kind in {"correction", "revision_published", "public_metadata_changed"}:
            before, after = (version(*key) for key in sides)
        affected = tuple(dict.fromkeys(n for n in row.get("affectedPublishedVersionNumbers") or () if publication_number(n) is not None))
        withheld = bool(hidden_versions.intersection(references) or withheld_keys.intersection(sides) or hold_comparisons)
        evidence = tuple((e["label"], e["url"]) for e in row.get("publicEvidence") or ()
                         if isinstance(e, dict) and e.get("label") and safe_link(e.get("url") or ""))
        actor = _actor(row.get("provenance"))
        editor = _actor(row["versionProvenance"]) if row.get("versionProvenance") else None
        link = None
        if kind == "public_metadata_changed" and row.get("sourceKind") == "SemanticRelation" and row.get("predicate") == "see_also":
            states = row.get("publicLinkBefore"), row.get("publicLinkAfter")
            if all(type(value) is bool for value in states) and states[0] != states[1] and not withheld:
                link = states
        public.append(PublicEvent(kind, row["occurredAt"], str(row["operationId"]), actor,
                                  "" if withheld else row.get("publicReason") or "", () if withheld else evidence,
                                  row.get("publicApprovalLabel") or "", None if withheld else before, None if withheld else after,
                                  affected, withheld, editor if editor != actor else None, link))
    incomplete = False
    drafts = []
    if full:
        chain, incomplete = _development_chain(development, summary.item_id)
        saved = {row["versionId"]: row for row in rows
                 if row.get("kind") == "revision_saved" and row.get("sourceKind") == "Item"
                 and row.get("versionId") and row["versionId"] == row.get("sourceId")}
        before = SpimeVersion(None, "", "")
        previous_blocked = False
        previous_row = None
        # Existing suppressions cover earlier versions, including drafts the original public policy never emitted.
        suppression_at = max((_instant(r["occurredAt"]) for r in holds), default=None)
        live_at = _instant(live_version_published_at) if live_version_published_at else None
        for row in chain:
            ref = row["id"]
            event = saved.get(ref, {})
            predecessor = row.get("previousVersionId")
            number = publication_number(row.get("versionNumber"))
            previous_number = publication_number(previous_row.get("versionNumber")) if previous_row else None
            if predecessor and (previous_row is None or predecessor != previous_row["id"]):
                before, previous_blocked, incomplete = None, False, True
            elif not predecessor and number and number != (previous_number or 0) + 1:
                before, previous_blocked, incomplete = None, False, True
            previous_row = row
            at = event.get("occurredAt") or row.get("versionCreatedAt")
            if not at or (live_at and _instant(at) > live_at):
                incomplete = True
                before, previous_blocked = None, False
                continue
            blocked = hold_comparisons or ref in hidden_versions or (suppression_at is not None and _instant(at) <= suppression_at)
            after, content_blocked = (None, True) if blocked else disclose(load_development(row))
            withheld = previous_blocked or content_blocked
            identifier = event.get("operationId") or hashlib.sha256(ref.encode()).hexdigest()[:24]
            drafts.append(PublicEvent("revision_saved", at, "development-" + identifier, _actor(event.get("provenance")),
                                      before=None if withheld else before, after=None if withheld else after, withheld=withheld))
            released = row.get("versionPublishedAt")
            if released and ref not in published_refs and _instant(released) > publication:
                # Older publication dates can survive without a numbered public snapshot.
                public.append(PublicEvent("revision_published", released, "release-" + identifier, PublicActor("unrecorded"),
                                          withheld=content_blocked))
            before, previous_blocked = after, content_blocked

    public.sort(key=lambda e: (_instant(e.at), e.identifier), reverse=True)
    updated_at = next((e.at for e in public if _instant(e.at) > publication), None)
    timeline = (*public, initial)
    if full:
        timeline = tuple(sorted((*timeline, *drafts), key=lambda e: (_instant(e.at), e.kind != "revision_saved", e.identifier), reverse=True))
    return PublicStorySpime(summary.published_at, rollout_at if not full and publication < rollout else None, timeline, updated_at,
                            publication_number(current_public_version), incomplete, full)


def _development_chain(versions: Mapping[str, Mapping], live_id: str) -> tuple[list[Mapping], bool]:
    """Read retained versions through the live version, preferring explicit links when an ordinal is ambiguous."""
    chain = []
    seen = set()
    key = live_id
    while key and key in versions and key not in seen:
        row = versions[key]
        chain.append(row)
        seen.add(key)
        key = row.get("previousVersionId")
    if not chain:
        return [], True
    live_number = publication_number(chain[0].get("versionNumber"))
    if not live_number:
        return list(reversed(chain)), bool(key)
    by_number = {number: row for row in chain if (number := publication_number(row.get("versionNumber")))}
    legacy = {}
    for row in versions.values():
        number = publication_number(row.get("versionNumber"))
        if number and number < live_number and number not in by_number:
            legacy.setdefault(number, []).append(row)
    by_number.update({number: rows[0] for number, rows in legacy.items() if len(rows) == 1})
    if len(by_number) < len(chain):
        # Older records can have links but no trustworthy version numbers.
        return list(reversed(chain)), bool(key)
    return [by_number[number] for number in sorted(by_number)], bool(key) or len(by_number) < live_number
