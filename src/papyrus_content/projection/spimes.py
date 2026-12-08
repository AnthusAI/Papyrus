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
    _verified_inline: bool = field(default=False, init=False, repr=False)

    @classmethod
    def from_webp(cls, asset_id: str, data: bytes) -> SpimeMedia:
        """Embed loader-authorized raster bytes. Content supplied in Markdown cannot create an inline rendition."""
        from PIL import Image

        with Image.open(io.BytesIO(data), formats=["WEBP"]) as picture:
            picture.verify()
        rendition = cls(asset_id, "data:image/webp;base64," + base64.b64encode(data).decode("ascii"))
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


def publication_number(value) -> int | None:
    """A numbered PublishedItem image is the authority for its reader-facing ordinal."""
    return value if type(value) is int and value > 0 else None


def published_spime_version(row: Mapping, *, media: Mapping[str, SpimeMedia]) -> SpimeVersion:
    """Adapt one verified, previously published version. Private front matter never reaches the renderer."""
    metadata = row.get("metadata") or {}
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    body = row.get("bodyMarkus") or ""
    front = projection_metadata(metadata.get("frontMatterYaml"), body)["frontMatter"]
    def first_path(keys):
        return next((front[key] for key in keys if isinstance(front.get(key), str) and front[key]), "")
    return SpimeVersion(publication_number(row.get("versionNumber")), row.get("headline") or row.get("title") or "", body,
                        media, first_path(CARD_IMAGE_KEYS), row.get("deck") or "", first_path(NIGHT_IMAGE_KEYS))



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


@dataclass(frozen=True)
class PublicStorySpime:
    published_at: str
    coverage_from: str | None
    events: tuple[PublicEvent, ...]
    updated_at: str | None
    current_public_version: int | None = None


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

    hashes = set()
    for fragment in _snapshot_blocks(version, convert_text_in_process, ""):
        root = html.fragment_fromstring(fragment, create_parent="div")
        for node in root.xpath(".//p|.//li|.//dd|.//dt|.//td|.//th|.//blockquote|.//h1|.//h2|.//h3|.//h4|.//h5|.//h6|.//figcaption|.//pre|.//img"):
            text = node.get("alt") if node.tag == "img" else node.text_content()
            canonical = " ".join(unicodedata.normalize("NFKC", text or "").casefold().split())
            if canonical:
                hashes.add(hashlib.sha256(canonical.encode()).hexdigest())
    return hashes


def withdrawn_text_hashes(before: SpimeVersion, after: SpimeVersion) -> set[str]:
    """Private digests for removed paragraphs and captions. The renderer checks every later comparison against them."""
    return _text_hashes(before) - _text_hashes(after)


def build_public_spime(summary: ItemSummary, events: Iterable[Mapping], *, rollout_at: str | None,
                       current_public_version: int | None = None,
                       load_snapshot: Callable[[str, str], SpimeVersion | None] | None = None) -> PublicStorySpime | None:
    """Materialize one authorized lineage. Check every suppression before loading or exposing a snapshot."""
    if not summary.published_at or not rollout_at:
        return None
    publication, rollout = _instant(summary.published_at), _instant(rollout_at)
    rows = list(events)
    holds = [r for r in rows if r.get("kind") == "suppression"]
    hidden_versions = {ref for row in holds for ref in row.get("suppressedVersionIds") or ()}
    hidden_assets = {ref for row in holds for ref in row.get("suppressedAssetIds") or ()}
    hidden_snapshots = {ref for row in holds for ref in row.get("suppressedSnapshotIds") or ()}
    hidden_text = {digest for row in holds for digest in row.get("suppressedTextHashes") or ()}
    hold_comparisons = any(row.get("withholdFutureComparisons") for row in holds)
    snapshots = {}
    withheld_keys = set()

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
            value = load_snapshot(ref, snapshot_id)
            if value:
                missing = any(asset.asset_id in hidden_assets or source in hidden_assets or asset.url in hidden_assets
                              for source, asset in value.media.items())
                if missing or (hidden_text and hidden_text.intersection(_text_hashes(value))):
                    value = None
                    withheld_keys.add(key)
            snapshots[key] = value
        return snapshots[key]

    public = []
    initial = PublicEvent("first_publication", summary.published_at, "publication", PublicActor("unrecorded"))
    for row in rows:
        kind = row.get("kind")
        if row.get("visibility") != "public" or kind not in PUBLIC_KINDS:
            continue
        when = _instant(row["occurredAt"])
        if when < max(publication, rollout):
            continue
        if kind == "first_publication":
            if when == publication:
                initial = replace(initial, actor=_actor(row.get("provenance")))
            continue
        references = row.get("affectedVersionIds") or ()
        previous, following = row.get("previousPublishedVersionId"), row.get("publishedVersionId")
        sides = (previous, row.get("previousSnapshotId")), (following, row.get("publishedSnapshotId"))
        before, after = None, None
        if kind in {"correction", "revision_published"}:
            before, after = (version(*key) for key in sides)
        affected = tuple(dict.fromkeys(n for n in row.get("affectedPublishedVersionNumbers") or () if publication_number(n) is not None))
        withheld = bool(hidden_versions.intersection(references) or withheld_keys.intersection(sides) or hold_comparisons)
        evidence = tuple((e["label"], e["url"]) for e in row.get("publicEvidence") or ()
                         if isinstance(e, dict) and e.get("label") and safe_link(e.get("url") or ""))
        actor = _actor(row.get("provenance"))
        editor = _actor(row["versionProvenance"]) if row.get("versionProvenance") else None
        public.append(PublicEvent(kind, row["occurredAt"], str(row["operationId"]), actor,
                                  "" if withheld else row.get("publicReason") or "", () if withheld else evidence,
                                  row.get("publicApprovalLabel") or "", None if withheld else before, None if withheld else after,
                                  affected, withheld, editor if editor != actor else None))
    public.sort(key=lambda e: (_instant(e.at), e.identifier), reverse=True)
    updated_at = next((e.at for e in public if _instant(e.at) > publication), None)
    return PublicStorySpime(summary.published_at, rollout_at if publication < rollout else None, (*public, initial), updated_at,
                            publication_number(current_public_version))
