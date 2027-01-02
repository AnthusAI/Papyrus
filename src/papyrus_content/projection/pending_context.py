"""The bounded, read-only projector inputs for one pending article review."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from ..batched_reads import references_by_id
from ..ids import reference_lineage_id_for
from ..public_id_claims import CLAIM_MODEL, claim_id
from ..publishing import published_item_id_for
from ..reference_intake_validation import (
    IntakeError,
    canonical_source_url,
    source_url_intake_digest,
)
from ..story_from_reference import url_key
from ..story_reporting import BASED_ON, STORY_REFERENCE_PREDICATE
from ..tenant_knowledge_keys import is_corpus_id, own_corpora
from .model import SiteIndex
from .site_relations import (
    ACCEPTED,
    ITEM_KIND,
    SEE_ALSO,
    SiteRelations,
    _linked_references,
    _metadata,
    _reference_stars,
    _rows_by_id,
    can_read_relations,
)
from .source import is_projectable

# A private browser request is not a site rebuild. The article body is always
# rendered in full; cap the optional dependency reads, including indexed edges.
MAX_DEPENDENCIES = 32
MAX_SECONDARY_ROWS_PER_KEY = 8
_OUTBOUND_FIELDS = "relationState predicate objectKind objectLineageId objectId metadata"
_INBOUND_FIELDS = "relationState predicate subjectKind subjectLineageId"
_CITATION_EDGE_FIELDS = _INBOUND_FIELDS + " metadata"
_CITATION_REF_FIELDS = "id lineageId corpusId tenantId sourceUri versionState curationStatus"
_LINK = re.compile(r"""(?:https?://[^\s<>'"\])]+)?/(?:[^\s<>'"\])/?#]+/)+[0-9a-f]{8}(?=/|[\s<>'"\])?#]|$)""")
_PUBLIC_ID = re.compile(r"/([0-9a-f]{8})(?:/|$)")


def _limit(values):
    return list(dict.fromkeys(value for value in values if value))[:MAX_DEPENDENCIES]


def _index(client, name, keys, *, fields, limit=MAX_DEPENDENCIES):
    keys = _limit(keys)
    if not keys:
        return {}
    batch = getattr(client, "index_first_pages", None)
    if callable(batch):
        return batch(name, keys, limit=limit, fields=fields)
    indexed = getattr(client, "list_by_index", None)
    return {key: indexed(name, key, limit=limit, max_items=limit)[:limit] for key in keys} if callable(indexed) else {}


def _current(row):
    return row.get("relationState") in (None, "current")


def _public_ids(text: str, origin: str):
    for match in _LINK.finditer(text):
        try:
            url = urlsplit(match.group())
        except ValueError:
            continue
        if url.netloc and f"{url.scheme}://{url.netloc}" != origin:
            continue
        found = _PUBLIC_ID.search(url.path)
        if found:
            yield found.group(1)


def _citation_references(client, summary, endpoint, known):
    """Match exact cited URLs filed by newsroom intake, without searching the archive."""
    citations = summary.front_matter.get("citations")
    if not endpoint or not isinstance(citations, dict):
        return []
    urls = _limit(entry.get("URL") or entry.get("url") for entry in citations.values() if isinstance(entry, dict))
    missing = {}
    for value in urls:
        try:
            canonical = canonical_source_url(value)
        except IntakeError:
            continue
        key = url_key(canonical)
        if key and key not in known:
            missing[canonical] = key
    if not missing:
        return []
    tenant = getattr(client, "tenant_id", None) or None
    corpora = own_corpora(_index(client, "knowledgeCorporaByRoleAndName", ["canonical"], fields="id role",
                               limit=MAX_SECONDARY_ROWS_PER_KEY).get("canonical", []), tenant)
    if len(corpora) != 1 or corpora[0].get("role") != "canonical" or not is_corpus_id(str(corpora[0].get("id") or "")):
        return []
    corpus = corpora[0]["id"]
    lineages = {reference_lineage_id_for(corpus, f"url-{source_url_intake_digest(endpoint, corpus, canonical)}"): key
                for canonical, key in missing.items()}
    result = []
    for lineage, rows in _index(client, "referencesByLineageAndVersion", lineages, fields=_CITATION_REF_FIELDS,
                                limit=MAX_SECONDARY_ROWS_PER_KEY).items():
        for row in rows:
            if (row.get("lineageId") == lineage and row.get("corpusId") == corpus and (row.get("tenantId") or None) == tenant
                    and row.get("versionState") == "current" and row.get("curationStatus") == ACCEPTED
                    and url_key(str(row.get("sourceUri") or "")) == lineages.get(lineage)):
                result.append(row)
    return result


def pending_article_context(source, client, item, origin: str, endpoint: str = "") -> SiteIndex:
    summary = item.summary
    lineage = summary.lineage_id or summary.item_id
    related_lineages = []
    linked = []
    refs = {}
    based_pairs = []
    if can_read_relations(client):
        key = f"item#{lineage}#current"
        outbound = [row for row in _index(client, "semanticRelationsBySubjectState", [key], fields=_OUTBOUND_FIELDS).get(key, ()) if _current(row)]
        inbound = [row for row in _index(client, "semanticRelationsByObjectState", [key], fields=_INBOUND_FIELDS).get(key, ()) if _current(row)]
        related_lineages = _limit([
            *(row.get("objectLineageId") for row in outbound if row.get("predicate") == SEE_ALSO and row.get("objectKind") == ITEM_KIND),
            *(row.get("subjectLineageId") for row in inbound if row.get("predicate") == SEE_ALSO and row.get("subjectKind") == ITEM_KIND),
        ])
        for row in outbound:
            if row.get("predicate") == STORY_REFERENCE_PREDICATE and row.get("objectKind") == "reference" and row.get("objectId"):
                meta = _metadata(row)
                linked.append((lineage, row["objectId"], meta.get("addedAt") or "", meta.get("note") or "", meta.get("role") or ""))
        ids = _limit(ref for _, ref, *_ in linked)
        if ids:
            refs = references_by_id(client, ids)
        accepted = [row for row in refs.values() if row.get("curationStatus") == ACCEPTED]
        citation_refs = _citation_references(client, summary, endpoint, {url_key(str(row.get("sourceUri") or "")) for row in accepted})
        reference_keys = {
            f"reference#{row.get('lineageId') or row['id']}#current": url_key(str(row.get("sourceUri") or ""))
            for row in [*citation_refs, *accepted]
        }
        reference_edges = _index(client, "semanticRelationsByObjectState", reference_keys,
                                 fields=_CITATION_EDGE_FIELDS, limit=MAX_SECONDARY_ROWS_PER_KEY)
        for key, rows in reference_edges.items():
            address = reference_keys.get(key)
            if address:
                based_pairs.extend((address, row.get("subjectLineageId")) for row in rows if _current(row)
                                   and row.get("predicate") == STORY_REFERENCE_PREDICATE and row.get("subjectKind") == ITEM_KIND
                                   and _metadata(row).get("role") == BASED_ON)

    claim_keys = [claim_id(client, ident) for ident in _limit(_public_ids(item.source_text, origin))]
    claims = _rows_by_id(client, CLAIM_MODEL, claim_keys) if claim_keys else {}
    candidates = _limit([*related_lineages, *(peer for _, peer in based_pairs), *(row.get("itemLineageId") for row in claims.values())])
    tenant = getattr(client, "tenant_id", None) or None
    targets = {published_item_id_for(peer): peer for peer in candidates if peer != lineage}
    rows = _rows_by_id(client, "PublishedItem", list(targets)) if targets else {}
    peers = {targets[rid]: source._summary(row) for rid, row in rows.items()
             if rid in targets and row.get("itemLineageId") == targets[rid] and (row.get("tenantId") or None) == tenant
             and is_projectable(row, source.extra_types)}
    by_address = {}
    for address, peer in based_pairs:
        if peer in peers:
            related = peers[peer]
            by_address.setdefault(address, set()).add((related.published_at or "", related.item_id))
    published = {lineage: (summary.item_id, summary.published_at or "")}
    relations = SiteRelations(
        based_on={address: tuple(item_id for _, item_id in sorted(found, reverse=True)) for address, found in by_address.items()},
        related={summary.item_id: tuple(peers[peer].item_id for peer in related_lineages if peer in peers)},
        references=_linked_references(published, linked, refs),
        reference_stars=_reference_stars(published, linked, refs),
    )
    items = tuple(sorted([summary, *peers.values()], key=lambda value: value.output_path))
    return SiteIndex(items=items, load_item=source.load_item, load_spime=source.load_spime, relations=relations)
