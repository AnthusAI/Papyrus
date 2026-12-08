"""The published, disclosure-filtered story history consumed by the static projector."""
from __future__ import annotations

import base64
import datetime as dt
import io
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit

import yaml

from .model import ItemSummary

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
    number: int
    title: str
    body_markus: str
    media: Mapping[str, SpimeMedia] = field(default_factory=dict)
    cover_src: str = ""
    deck: str = ""


def published_spime_version(row: Mapping, *, media: Mapping[str, SpimeMedia]) -> SpimeVersion:
    """Adapt one verified, previously published version. Private front matter never reaches the renderer."""
    metadata = row.get("metadata") or {}
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    front = yaml.safe_load(metadata["frontMatterYaml"]) if metadata.get("frontMatterYaml") else {}
    cover = (front or {}).get("image")
    return SpimeVersion(int(row["versionNumber"]), row.get("headline") or row.get("title") or "", row.get("bodyMarkus") or "",
                        media, cover if isinstance(cover, str) else "", row.get("deck") or "")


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


@dataclass(frozen=True)
class PublicStorySpime:
    published_at: str
    coverage_from: str | None
    events: tuple[PublicEvent, ...]
    updated_at: str | None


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


def build_public_spime(summary: ItemSummary, events: Iterable[Mapping], *, rollout_at: str | None,
                       load_version: Callable[[str], SpimeVersion | None]) -> PublicStorySpime | None:
    """Materialize one authorized lineage. Check every suppression before loading or exposing a snapshot."""
    if not summary.published_at or not rollout_at:
        return None
    publication, rollout = _instant(summary.published_at), _instant(rollout_at)
    rows = list(events)
    holds = [r for r in rows if r.get("kind") == "suppression"]
    hidden_versions = {ref for row in holds for ref in row.get("suppressedVersionIds") or ()}
    hidden_assets = {ref for row in holds for ref in row.get("suppressedAssetIds") or ()}
    snapshots = {}

    def version(ref):
        if not ref or ref in hidden_versions:
            return None
        if ref not in snapshots:
            value = load_version(ref)
            if value and any(asset.asset_id in hidden_assets or source in hidden_assets or asset.url in hidden_assets
                             for source, asset in value.media.items()):
                # The original caption, alt text or nearby prose can identify a withdrawn picture as readily as its bytes.
                value = None
                hidden_versions.add(ref)
            snapshots[ref] = value
        return snapshots[ref]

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
        before, after = None, None
        if kind in {"correction", "revision_published"}:
            before, after = version(previous), version(following)
        affected = tuple(dict.fromkeys(v.number for ref in references if (v := version(ref)) is not None))
        withheld = bool(hidden_versions.intersection([*references, previous, following]))
        evidence = tuple((e["label"], e["url"]) for e in row.get("publicEvidence") or ()
                         if isinstance(e, dict) and e.get("label") and safe_link(e.get("url") or ""))
        public.append(PublicEvent(kind, row["occurredAt"], str(row["operationId"]), _actor(row.get("provenance")),
                                  "" if withheld else row.get("publicReason") or "", () if withheld else evidence,
                                  row.get("publicApprovalLabel") or "", before, after, affected, withheld))
    public.sort(key=lambda e: (_instant(e.at), e.identifier), reverse=True)
    updated_at = next((e.at for e in public if _instant(e.at) > publication), None)
    return PublicStorySpime(summary.published_at, rollout_at if publication < rollout else None, (*public, initial), updated_at)
