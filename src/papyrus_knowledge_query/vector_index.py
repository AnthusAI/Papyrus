from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections.abc import Callable
import dataclasses
from dataclasses import dataclass
from typing import Any

from papyrus_content.knowledge_snapshot.keys import concept_hashtag, kind_label
from papyrus_content.knowledge_wiki.pages import entity_body
from papyrus_content.tenant_knowledge_keys import REFERENCE_LINK_FEED_KEY, global_key

from .concept_kinds import is_concept
from .engine import _chunk_text, _clean_text, object_title
from .services import DEFAULT_EMBEDDING_MODEL, GraphQLKnowledgeGraphProvider, KnowledgeQueryServices

SUMMARY_RELATION_RE = re.compile(r"^reference_summary_(\d+)_tokens$")

CONCEPT_CARD_KEY_PREFIX = "concept_card-"

LINK_EXPLANATION_KEY_PREFIX = "link_explanation-"
LINK_EXPLANATION_VECTOR_KIND = "link_explanation"
LINK_EXPLANATION_FEED_KEY = REFERENCE_LINK_FEED_KEY   # the feed every Reference link and concept tag row carries
LINK_EXPLANATION_EDGE_KINDS = ("reference.link", "reference.concept", "concept.link")   # concept.link: an editor's link between two concepts (amplify/functions/category-action/reference-links.ts)
LINK_EXPLANATION_AUDIENCE = "editor"
LINK_EXPLANATION_WITHDRAWN = "withdrawn"

LIST_SEMANTIC_NODES_QUERY = """
query ListSemanticNodes($limit: Int, $nextToken: String) {
  listSemanticNodes(limit: $limit, nextToken: $nextToken) {
    items { id lineageId versionState nodeKey nodeKind displayName description aliases status }
    nextToken
  }
}
"""

MAX_FILTERABLE_METADATA_CHARS = 480
MAX_FILTERABLE_SUMMARY_CHARS = 320
MAX_FILTERABLE_REFERENCE_SUMMARY_CHARS = 320
MAX_FILTERABLE_TITLE_CHARS = 180
MAX_FILTERABLE_SUBTITLE_CHARS = 180


LIST_REFERENCES_QUERY = """
query ListReferences($limit: Int, $nextToken: String) {
  listReferences(limit: $limit, nextToken: $nextToken) {
    items {
      id lineageId versionNumber versionState corpusId externalItemId title authors sourceUri storagePath mediaType
      sourcePublishedAt sourceUpdatedAt curationStatus curationStatusKey updatedAt
    }
    nextToken
  }
}
"""

LIST_NOTE_MESSAGES_QUERY = """
query ListNoteMessages($messageKind: String!, $limit: Int, $nextToken: String) {
  listMessagesByKindAndCreatedAt(messageKind: $messageKind, limit: $limit, nextToken: $nextToken) {
    items {
      id messageKind messageDomain status summary source importRunId authorLabel semanticLayer searchVisibility threadId createdAt updatedAt
    }
    nextToken
  }
}
"""

LIST_LINK_RELATIONS_QUERY = """
query ListLinkRelations($newsroomFeedKey: String!, $limit: Int, $nextToken: String) {
  listSemanticRelationsByNewsroomFeedAndCreatedAt(newsroomFeedKey: $newsroomFeedKey, limit: $limit, nextToken: $nextToken) {
    items {
      id relationState predicate subjectKind subjectId subjectLineageId objectKind objectId objectLineageId updatedAt importedAt metadata
    }
    nextToken
  }
}
"""

MODEL_ATTACHMENT_FIELDS = """
id ownerKind ownerId ownerLineageId role sortKey storagePath filename mediaType byteSize sha256 status createdAt updatedAt
"""

LIST_MODEL_ATTACHMENTS_BY_OWNER_QUERY = f"""
query ListModelAttachmentsByOwner($ownerId: ID!, $limit: Int, $nextToken: String) {{
  listModelAttachmentsByOwnerRoleAndSortKey(ownerId: $ownerId, limit: $limit, nextToken: $nextToken) {{
    items {{ {MODEL_ATTACHMENT_FIELDS} }}
    nextToken
  }}
}}
"""

LIST_MODEL_ATTACHMENTS_QUERY = f"""
query ListModelAttachments($limit: Int, $nextToken: String) {{
  listModelAttachments(limit: $limit, nextToken: $nextToken) {{
    items {{ {MODEL_ATTACHMENT_FIELDS} }}
    nextToken
  }}
}}
"""


@dataclass(frozen=True)
class VectorIndexOptions:
    action: str = "sync"
    corpus_id: str = ""
    category_set_id: str = ""
    reference_ids: tuple[str, ...] = ()
    max_references: int | None = None
    max_chunks_per_reference: int = 8
    chunk_words: int = 180
    batch_size: int = 50
    include_source_vectors: bool = True
    include_passage_vectors: bool = True
    include_ontology_vectors: bool = True
    include_concept_cards: bool = True
    include_link_explanations: bool = True
    force: bool = False
    dry_run: bool = False
    progress_every: int = 25
    worker_count: int = 8
    skip_references: bool = False
    stop_check: Callable[[dict[str, Any]], str | None] | None = None
    include_notes: bool = True   # the router's pass indexes References and concepts only: reading every note Message's body and relations costs minutes on a big site
    skip_indexed: bool = False   # leave out a Reference whose summary vector is in the index with the Reference's current status: no attachment read, no text read, no hash
    on_summary_written: Callable[[list[dict[str, Any]]], None] | None = None   # told, per stored batch, which Reference summary vectors were just written (new or changed text)
    concept_kinds: tuple[str, ...] | None = None   # the publication's allowlist of concept kinds; None: every kind but the bookkeeping ones (concept_kinds.py)


def index_reference_passages(services: KnowledgeQueryServices, options: VectorIndexOptions) -> dict[str, Any]:
    if not hasattr(services.graph, "graphql") or not hasattr(services.graph, "list_reference_attachments"):
        raise RuntimeError("knowledge vector indexing requires an AppSync GraphQL provider")
    if services.corpus_text is None:
        raise RuntimeError("knowledge vector indexing requires a corpus text provider")
    if options.action not in {"audit", "sync", "rebuild"}:
        raise RuntimeError(f"unsupported vector index action: {options.action}")

    vector_index_arn = os.environ.get("PAPYRUS_S3_VECTOR_INDEX_ARN") or _vector_index_from_outputs()
    if not vector_index_arn:
        raise RuntimeError("Missing PAPYRUS_S3_VECTOR_INDEX_ARN and custom.knowledgeQuery.s3VectorIndexArn")

    timings: dict[str, float] = {}
    mark = time.perf_counter()
    all_references = _list_references(services.graph)
    timings["listReferencesSeconds"] = round(time.perf_counter() - mark, 2)
    mark = time.perf_counter()
    accepted_references = [reference for reference in all_references if _reference_is_accepted(reference)]
    indexable_references = [reference for reference in all_references if _reference_is_indexable(reference)]
    wanted_ids = frozenset(options.reference_ids)   # a set: the filter below asks it once per Reference, not once per Reference and id
    references = [
        reference for reference in indexable_references
        if (not options.corpus_id or reference.get("corpusId") == options.corpus_id)
        and (not wanted_ids or _reference_matches(reference, wanted_ids))
    ]
    if wanted_ids:
        # The caller's order is the order of work (the router lists the References an editor looks at first), not the order the API happened to list them in.
        rank = {reference_id: place for place, reference_id in reversed(list(enumerate(options.reference_ids)))}
        references.sort(key=lambda reference: min((rank[value] for value in _reference_identifiers(reference) if value in rank), default=len(rank)))
    timings["selectReferencesSeconds"] = round(time.perf_counter() - mark, 2)
    if options.max_references:
        references = references[: options.max_references]
    if options.skip_references:
        references = []

    mark = time.perf_counter()
    existing_vectors = _list_index_vectors(vector_index_arn)
    timings["listVectorsSeconds"] = round(time.perf_counter() - mark, 2)
    existing_keys = {str(vector.get("key")) for vector in existing_vectors if vector.get("key")}
    existing_reference_keys = _indexed_reference_keys(existing_vectors)
    existing_summary_state = {
        str(vector.get("key")): (
            str((vector.get("metadata") or {}).get("summarySource") or ""),
            str((vector.get("metadata") or {}).get("contentHash") or ""),
        )
        for vector in existing_vectors
        if vector.get("key") and (vector.get("metadata") or {}).get("vectorKind") == "reference_summary"
    }
    existing_note_keys = _indexed_note_message_keys(existing_vectors)
    stats = {
        "action": options.action,
        "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "totalReferences": len(all_references),
        "acceptedReferences": len(accepted_references),
        "pendingReferences": len(indexable_references) - len(accepted_references),
        "referencesScanned": len(references),
        "existingVectors": len(existing_vectors),
        "existingIndexedReferences": len(existing_reference_keys),
        "existingIndexedNoteMessages": len(existing_note_keys),
        "referencesWithExtractedText": 0,
        "referencesSkippedNoText": 0,
        "summarySourceCounts": {},
        "referencesPrepared": 0,
        "sourceVectorsPrepared": 0,
        "passageVectorsPrepared": 0,
        "notePassageVectorsPrepared": 0,
        "noteVectorsPrepared": 0,
        "vectorsPrepared": 0,
        "vectorsSkippedExisting": 0,
        "vectorsToWrite": 0,
        "vectorsWritten": 0,
        "vectorsDeletedForStatus": 0,
        "vectorsStatusRefreshed": 0,
        "embeddingRequests": 0,
        "embeddingInputsEmpty": 0,
        "embeddingInputsTruncated": 0,
        "embeddingInputCharacters": 0,
        "dryRun": options.dry_run,
        "vectorIndexArn": vector_index_arn,
        "indexedReferenceSample": sorted(existing_reference_keys)[:20],
        "indexedNoteMessageSample": sorted(existing_note_keys)[:20],
        "totalMessages": 0,
        "noteMessagesScanned": 0,
        "eligibleNoteMessages": 0,
        "excludedNoteMessages": 0,
        "noteMessagesMissingBody": 0,
        "noteSourceVectorsPrepared": 0,
        "ontologyVectorsPrepared": 0,
        "ontologyRelationExplanationVectorsPrepared": 0,
        "ontologyConceptProfileVectorsPrepared": 0,
        "conceptCardsPrepared": 0,
        "conceptCardsSkippedUnchanged": 0,
        "conceptCardsToWrite": 0,
        "linkExplanationsPrepared": 0,
        "linkExplanationsToWrite": 0,
        "linkExplanationsSkippedUnchanged": 0,
        "linkExplanationsRemoved": 0,
        "linkExplanationsWithdrawn": 0,
        "noteResults": [],
        "ontologyResults": [],
        "failures": [],
        "warnings": [],
        "referenceResults": [],
        "timings": timings,
    }
    note_messages = _list_note_messages(services.graph) if options.include_notes else []
    prepared_notes = _prepare_note_messages(services, note_messages) if options.include_notes else []
    eligible_notes = [entry for entry in prepared_notes if entry.get("relation") and _note_body_text(entry)]
    missing_body_notes = [
        entry for entry in prepared_notes
        if entry.get("relation") and not _note_body_text(entry)
    ]
    stats["totalMessages"] = len(note_messages)
    stats["noteMessagesScanned"] = len(prepared_notes)
    stats["eligibleNoteMessages"] = len(eligible_notes)
    stats["excludedNoteMessages"] = max(0, len(prepared_notes) - len(eligible_notes))
    stats["noteMessagesMissingBody"] = len(missing_body_notes)
    started = time.perf_counter()
    if options.action == "audit":
        selected_keys = _reference_key_set(references)
        missing = sorted(selected_keys - existing_reference_keys)
        stats["missingIndexedReferences"] = len(missing)
        stats["missingIndexedReferenceSample"] = missing[:20]
        selected_note_keys = _note_message_key_set(eligible_notes)
        missing_note = sorted(selected_note_keys - existing_note_keys)
        stats["missingIndexedNoteMessages"] = len(missing_note)
        stats["missingIndexedNoteMessageSample"] = missing_note[:20]
        stale = _stale_reference_vectors(existing_vectors, all_references)
        stats["vectorsToDeleteForStatus"] = len(stale["delete"])
        stats["vectorsToRefreshStatus"] = len(stale["refresh"])
        return stats

    if options.action == "rebuild" and existing_keys and not options.dry_run:
        _delete_vectors(vector_index_arn, sorted(existing_keys))
        existing_keys = set()
        existing_reference_keys = set()
        existing_vectors = []
        stats["vectorsDeleted"] = len(existing_vectors)

    mark = time.perf_counter()
    stale = _stale_reference_vectors(existing_vectors, all_references)
    stats["vectorsToDeleteForStatus"] = len(stale["delete"])
    stats["vectorsToRefreshStatus"] = len(stale["refresh"])
    if not options.dry_run:
        _apply_status_reconciliation(vector_index_arn, stale, stats)
        existing_keys -= set(stale["delete"])
    timings["reconcileSeconds"] = round(time.perf_counter() - mark, 2)

    stats["referencesSkippedIndexed"] = 0
    if options.skip_indexed:
        # The router's daily pass: preparing a Reference costs a GraphQL read of its attachments (and a storage read of its text) before the index is even asked
        # whether the vector exists, so a site of thousands of References spent its whole time walking ones that were already done. A Reference whose summary vector
        # is there with the status the Reference has now needs nothing; a status change (pending to accepted, say) differs and is prepared as before, and the
        # full sync (the command line) still checks every summary against its hash.
        statuses = {str(vector.get("key")): str((vector.get("metadata") or {}).get("curationStatus") or "") for vector in existing_vectors
                    if (vector.get("metadata") or {}).get("vectorKind") == "reference_summary"}
        waiting = [reference for reference in references
                   if statuses.get(reference_summary_vector_key(str(reference.get("lineageId") or reference.get("id")))) != reference_curation_status(reference)]
        stats["referencesSkippedIndexed"] = len(references) - len(waiting)
        references = waiting

    pending_vectors: list[dict[str, Any]] = []
    completed = 0
    mark = time.perf_counter()
    worker_count = max(1, int(options.worker_count or 1))
    if worker_count == 1 or len(references) <= 1:
        prepared_results = (_prepare_reference_for_indexing(services, reference, options) for reference in references)
        for result in prepared_results:
            completed += 1
            pending_vectors = _consume_prepared_reference(result, stats, existing_keys, pending_vectors, vector_index_arn, options, existing_summary_state)
            _maybe_report_progress(completed, len(references), stats, options)
            if _stopped(stats, options):
                break
    else:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [executor.submit(_prepare_reference_for_indexing, services, reference, options) for reference in references]
            for future in as_completed(futures):
                completed += 1
                pending_vectors = _consume_prepared_reference(future.result(), stats, existing_keys, pending_vectors, vector_index_arn, options, existing_summary_state)
                _maybe_report_progress(completed, len(references), stats, options)
                if _stopped(stats, options):
                    for pending_future in futures:
                        pending_future.cancel()
                    break

    if pending_vectors and not options.dry_run:
        pending_vectors = _flush_pending_vectors(stats, vector_index_arn, pending_vectors, options)
    timings["referencesSeconds"] = round(time.perf_counter() - mark, 2)
    mark = time.perf_counter()
    if options.include_ontology_vectors and not stats.get("stoppedBy"):
        for candidate in _prepare_ontology_vectors(services):
            stats["vectorsPrepared"] += 1
            stats["ontologyVectorsPrepared"] += 1
            vector_kind = candidate["metadata"].get("vectorKind")
            if vector_kind == "ontology_relation_explanation":
                stats["ontologyRelationExplanationVectorsPrepared"] += 1
            elif vector_kind == "ontology_concept_profile":
                stats["ontologyConceptProfileVectorsPrepared"] += 1
            result = {
                "key": candidate["key"],
                "ownerKind": candidate["metadata"].get("ownerKind"),
                "ownerId": candidate["metadata"].get("ownerId"),
                "vectorKind": vector_kind,
                "status": "prepared" if options.dry_run else "indexed",
            }
            if not options.force and candidate["key"] in existing_keys:
                stats["vectorsSkippedExisting"] += 1
                result["status"] = "skipped_existing"
                stats["ontologyResults"].append(result)
                continue
            stats["vectorsToWrite"] += 1
            if not options.dry_run:
                pending_vectors.append(candidate)
                if len(pending_vectors) >= options.batch_size:
                    pending_vectors = _flush_pending_vectors(stats, vector_index_arn, pending_vectors, options)
            stats["ontologyResults"].append(result)
    if pending_vectors and not options.dry_run:
        pending_vectors = _flush_pending_vectors(stats, vector_index_arn, pending_vectors, options)
    if options.include_concept_cards and not stats.get("stoppedBy"):
        existing_card_hashes = {
            str(vector.get("key")): str((vector.get("metadata") or {}).get("contentHash") or "")
            for vector in existing_vectors
            if str(vector.get("key") or "").startswith(CONCEPT_CARD_KEY_PREFIX)
        }
        for candidate in _prepare_concept_card_vectors(services.graph, options.concept_kinds):
            stats["vectorsPrepared"] += 1
            stats["conceptCardsPrepared"] += 1
            unchanged = existing_card_hashes.get(candidate["key"]) == candidate["metadata"]["contentHash"]
            if not options.force and unchanged:
                stats["vectorsSkippedExisting"] += 1
                stats["conceptCardsSkippedUnchanged"] += 1
                continue
            stats["vectorsToWrite"] += 1
            stats["conceptCardsToWrite"] += 1
            if not options.dry_run:
                pending_vectors.append(candidate)
                if len(pending_vectors) >= options.batch_size:
                    pending_vectors = _flush_pending_vectors(stats, vector_index_arn, pending_vectors, options)
    if pending_vectors and not options.dry_run:
        pending_vectors = _flush_pending_vectors(stats, vector_index_arn, pending_vectors, options)
    timings["conceptCardsSeconds"] = round(time.perf_counter() - mark, 2)
    if options.include_link_explanations and not stats.get("stoppedBy"):
        pending_vectors = _sync_link_explanations(
            services.graph, all_references, existing_vectors, pending_vectors, stats, vector_index_arn, options)
    for prepared in [] if stats.get("stoppedBy") else prepared_notes:
        pending_vectors = _consume_prepared_note(prepared, stats, existing_keys, pending_vectors, vector_index_arn, options)
    if pending_vectors and not options.dry_run:
        pending_vectors = _flush_pending_vectors(stats, vector_index_arn, pending_vectors, options)
    selected_keys = _reference_key_set(references)
    stats["missingIndexedReferencesBeforeRun"] = len(selected_keys - existing_reference_keys)
    selected_note_keys = _note_message_key_set(eligible_notes)
    stats["missingIndexedNoteMessagesBeforeRun"] = len(selected_note_keys - existing_note_keys)
    stats["elapsedSeconds"] = round(time.perf_counter() - started, 3)
    stats["completedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return stats


def index_changes(services: KnowledgeQueryServices, options: VectorIndexOptions, *, references: list[dict[str, Any]], nodes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The router's daily pass: index ONLY the Reference rows and concept rows the caller says changed since last time (``references`` and ``nodes``, read from the
    ``updatedAt`` indexes), never listing the Reference table, the index, the concepts or the links. The cost is proportional to the rows given.

    For each changed Reference: one call asks the index (by key) what it holds for its summary vector; one that is no longer accepted or pending loses every vector (found by a
    filtered query with its own summary vector, not by listing), one whose status changed has its stored status rewritten (and a pending one that was accepted loses
    nothing; an accepted one sent back to pending loses its passages), and one with changed text (a different ``contentHash``) or no vector is prepared and embedded.
    A vote, a star or any other edit finds the vector as it is and writes nothing. ``options.on_summary_written`` hears about each summary vector stored.
    Concept cards are written for the changed concepts whose card hash differs. Link explanations are not part of this pass (docs/monitoring-cloud.md)."""
    if not hasattr(services.graph, "graphql") or not hasattr(services.graph, "list_reference_attachments"):
        raise RuntimeError("knowledge vector indexing requires an AppSync GraphQL provider")
    if services.corpus_text is None:
        raise RuntimeError("knowledge vector indexing requires a corpus text provider")
    arn = os.environ.get("PAPYRUS_S3_VECTOR_INDEX_ARN") or _vector_index_from_outputs()
    if not arn:
        raise RuntimeError("Missing PAPYRUS_S3_VECTOR_INDEX_ARN and custom.knowledgeQuery.s3VectorIndexArn")
    started = time.perf_counter()
    timings: dict[str, float] = {}
    wanted = [row for row in references if row.get("versionState", "current") == "current" and (not options.corpus_id or row.get("corpusId") == options.corpus_id)]
    indexable = [row for row in wanted if _reference_is_indexable(row)]
    stats: dict[str, Any] = {
        "action": "changes", "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "changedReferences": len(wanted), "changedConcepts": len(nodes or []),
        "totalReferences": len(wanted), "acceptedReferences": sum(1 for row in indexable if _reference_is_accepted(row)),
        "pendingReferences": sum(1 for row in indexable if not _reference_is_accepted(row)), "referencesScanned": len(indexable),
        "referencesWithExtractedText": 0, "referencesSkippedNoText": 0, "summarySourceCounts": {}, "referencesPrepared": 0, "sourceVectorsPrepared": 0,
        "passageVectorsPrepared": 0, "vectorsPrepared": 0, "vectorsSkippedExisting": 0, "vectorsToWrite": 0, "vectorsWritten": 0, "vectorsDeletedForStatus": 0,
        "vectorsStatusRefreshed": 0, "embeddingRequests": 0, "embeddingInputsEmpty": 0, "embeddingInputsTruncated": 0, "embeddingInputCharacters": 0,
        "dryRun": options.dry_run, "vectorIndexArn": arn, "conceptCardsPrepared": 0, "conceptCardsSkippedUnchanged": 0, "conceptCardsToWrite": 0,
        "linkExplanationsToWrite": 0, "failures": [], "warnings": [], "referenceResults": [], "timings": timings,
    }
    mark = time.perf_counter()
    summary_keys = {reference_summary_vector_key(str(row.get("lineageId") or row.get("id"))): row for row in wanted if row.get("lineageId") or row.get("id")}
    held = _get_vector_metadata(arn, list(summary_keys)) if summary_keys else {}
    needs_reconciling = [row for key, row in summary_keys.items()
                         if (not _reference_is_indexable(row) and key in held)
                         or (key in held and str(held[key].get("curationStatus") or "") != reference_curation_status(row))]
    timings["summaryLookupSeconds"] = round(time.perf_counter() - mark, 2)
    mark = time.perf_counter()
    if needs_reconciling and not options.dry_run:
        _reconcile_changed(arn, needs_reconciling, stats)
    timings["reconcileSeconds"] = round(time.perf_counter() - mark, 2)

    mark = time.perf_counter()
    pending_vectors: list[dict[str, Any]] = []
    prepared_results: list[dict[str, Any]] = []
    workers = max(1, int(options.worker_count or 1))
    if workers == 1 or len(indexable) <= 1:
        prepared_results = [_prepare_reference_for_indexing(services, row, options) for row in indexable]
    else:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            prepared_results = list(executor.map(lambda row: _prepare_reference_for_indexing(services, row, options), indexable))
    candidate_keys = [candidate["key"] for result in prepared_results for candidate in result.get("candidates") or [] if isinstance(candidate, dict)]
    present = dict(held)
    unknown = [key for key in candidate_keys if key not in present]
    if unknown:
        present.update(_get_vector_metadata(arn, unknown))
    existing_keys = set(present)
    existing_summary_state = {key: (str(meta.get("summarySource") or ""), str(meta.get("contentHash") or ""))
                              for key, meta in present.items() if meta.get("vectorKind") == "reference_summary"}
    for result in prepared_results:
        pending_vectors = _consume_prepared_reference(result, stats, existing_keys, pending_vectors, arn, options, existing_summary_state)
        if _stopped(stats, options):
            break
    if pending_vectors and not options.dry_run:
        pending_vectors = _flush_pending_vectors(stats, arn, pending_vectors, options)
    timings["referencesSeconds"] = round(time.perf_counter() - mark, 2)

    mark = time.perf_counter()
    if nodes and options.include_concept_cards and not stats.get("stoppedBy"):
        cards = _prepare_concept_card_vectors(services.graph, options.concept_kinds, nodes=nodes)
        held_cards = _get_vector_metadata(arn, [card["key"] for card in cards]) if cards else {}
        for card in cards:
            stats["vectorsPrepared"] += 1
            stats["conceptCardsPrepared"] += 1
            if not options.force and held_cards.get(card["key"], {}).get("contentHash") == card["metadata"]["contentHash"]:
                stats["vectorsSkippedExisting"] += 1
                stats["conceptCardsSkippedUnchanged"] += 1
                continue
            stats["vectorsToWrite"] += 1
            stats["conceptCardsToWrite"] += 1
            if not options.dry_run:
                pending_vectors.append(card)
                if len(pending_vectors) >= options.batch_size:
                    pending_vectors = _flush_pending_vectors(stats, arn, pending_vectors, options)
        if pending_vectors and not options.dry_run:
            pending_vectors = _flush_pending_vectors(stats, arn, pending_vectors, options)
    timings["conceptCardsSeconds"] = round(time.perf_counter() - mark, 2)
    stats["elapsedSeconds"] = round(time.perf_counter() - started, 3)
    stats["completedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return stats


def _reconcile_changed(arn: str, rows: list[dict[str, Any]], stats: dict[str, Any]) -> None:
    """For the changed References whose status no longer matches what the index holds: find each one's vectors by a filtered query (using its own summary vector
    as the query) and apply the same rules as the full sync (``_stale_reference_vectors``): delete the vectors of one that is no longer accepted or pending, drop the
    passages of one sent back to pending, rewrite the stored status of the rest."""
    by_key = {reference_summary_vector_key(str(row.get("lineageId") or row.get("id"))): row for row in rows}
    vectors: list[dict[str, Any]] = []
    for batch in _batched_scalar(sorted(by_key), 100):
        for summary in _get_vectors(arn, batch):
            row = by_key.get(str(summary.get("key")))
            data = (summary.get("data") or {}).get("float32")
            if row is None or not data:
                continue
            try:
                found = _query_reference_vectors(arn, str(row.get("lineageId") or row.get("id")), list(data))
            except Exception as error:  # noqa: BLE001 - without the filtered query the summary vector alone is reconciled, and the pass says so
                stats["warnings"].append(f"could not list the vectors of {row.get('lineageId')} ({type(error).__name__}); only its summary vector was reconciled")
                found = []
            seen = {str(vector["key"]) for vector in found}
            if str(summary.get("key")) not in seen:
                found.append({"key": summary["key"], "metadata": dict(summary.get("metadata") or {})})
            vectors.extend(found)
    stale = _stale_reference_vectors(vectors, rows)
    stats["vectorsToDeleteForStatus"] = len(stale["delete"])
    stats["vectorsToRefreshStatus"] = len(stale["refresh"])
    _apply_status_reconciliation(arn, stale, stats)


def _stopped(stats: dict[str, Any], options: VectorIndexOptions) -> bool:
    """Asks the caller's ``stop_check`` (it sees the live stats, so it can meter embedding cost) and records the reason it gives."""
    reason = options.stop_check(stats) if options.stop_check else None
    if reason:
        stats["stoppedBy"] = reason
    return bool(reason)


def summary_written_entry(candidate: dict[str, Any]) -> dict[str, Any]:
    """What the suggestion trigger needs to know about a stored summary vector: the Reference and the hash of the text the vector was made from."""
    metadata = candidate.get("metadata") or {}
    text_hash = metadata.get("contentHash") or hashlib.sha256(str(candidate.get("text") or "").encode("utf-8")).hexdigest()
    return {"referenceLineageId": str(metadata.get("referenceLineageId") or metadata.get("lineageId") or ""), "contentHash": str(text_hash), "key": candidate["key"]}


def _prepare_reference_for_indexing(
    services: KnowledgeQueryServices,
    reference: dict[str, Any],
    options: VectorIndexOptions,
) -> dict[str, Any]:
    if reference_curation_status(reference) != ACCEPTED_STATUS and options.include_passage_vectors:
        # A pending Reference is context only: its summary vector is enough to find its neighbours, and its passages stay out of the index until it is accepted.
        options = dataclasses.replace(options, include_passage_vectors=False)
    result: dict[str, Any] = {
        "referenceId": reference.get("id"),
        "referenceLineageId": reference.get("lineageId"),
        "externalItemId": reference.get("externalItemId"),
        "hasExtractedText": False,
        "candidates": [],
        "warnings": [],
        "failures": [],
        "status": "pending",
    }
    try:
        attachments = services.graph.list_reference_attachments(reference)  # type: ignore[union-attr]
    except Exception as exc:  # pragma: no cover - defensive runtime reporting
        result["status"] = "attachment_error"
        result["failures"].append({"referenceId": reference.get("id"), "stage": "attachments", "error": str(exc)})
        return result
    extracted = next(
        (attachment for attachment in attachments if attachment.get("role") == "extracted_text" and attachment.get("storagePath")),
        None,
    )
    if not extracted:
        candidate = _prepare_summary_only_vector(services, reference, attachments, options) if options.include_source_vectors else None
        if candidate:
            result["candidates"] = [candidate]
            result["status"] = "prepared"
            return result
        result["status"] = "no_text"
        result["warnings"].append(f"no extracted text and no summary text to index for {reference.get('id')}")
        return result
    result["hasExtractedText"] = True
    try:
        text = services.corpus_text.read_text(str(extracted["storagePath"]))  # type: ignore[union-attr]
    except Exception as exc:  # pragma: no cover - defensive runtime reporting
        result["status"] = "read_text_error"
        result["failures"].append({"referenceId": reference.get("id"), "stage": "read_text", "error": str(exc)})
        return result
    if not text:
        result["status"] = "empty_extracted_text"
        result["warnings"].append(f"empty extracted text for {reference.get('id')}")
        return result
    metadata_payload = _reference_metadata_payload_for_indexing(services, reference)
    summary_payload = _reference_summary_payload_from_metadata(metadata_payload)
    if not summary_payload.get("summary"):
        summary_payload = _reference_summary_payload_for_indexing_legacy(services, reference)
    if not summary_payload.get("summary"):
        result["warnings"].append(f"missing canonical summary in reference metadata attachment for {reference.get('id')}")
    result["candidates"] = _prepare_reference_vectors(
        text,
        reference,
        str(extracted["storagePath"]),
        options,
        reference_metadata_payload=metadata_payload,
        reference_summary_payload=summary_payload,
    )
    result["status"] = "prepared"
    return result


SUMMARY_SOURCES = ("curation", "canonical", "preview")


def _attachment_metadata(attachment: dict[str, Any]) -> dict[str, Any]:
    raw = attachment.get("metadata")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return {}
    return raw if isinstance(raw, dict) else {}


def _fallback_summary_payload(
    services: KnowledgeQueryServices,
    reference: dict[str, Any],
    attachments: list[dict[str, Any]],
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """The best summary text for a Reference with no extracted text: (source, summary payload, reference metadata payload).

    Order: the curation attachment's ``metadata.summary.text``; the canonical summary in the reference metadata attachment (or the legacy summary
    message); the preview attachment's description. The description counts only when it is real text beyond the title: a title alone embeds as the
    title and nothing else, and would make every such Reference "similar" to any other with a similar headline, so it is not indexed."""
    for attachment in attachments:
        if attachment.get("role") != "curation" or attachment.get("status") == "deleted":
            continue
        summary = (_attachment_metadata(attachment).get("summary") or {})
        text = _clean_text(str(summary.get("text") or "")) if isinstance(summary, dict) else ""
        if text:
            return "curation", {"summary": text, "promptVersion": summary.get("promptVersion"), "model": summary.get("model")}, {}
    metadata_payload = _reference_metadata_payload_for_indexing(services, reference)
    canonical = _reference_summary_payload_from_metadata(metadata_payload)
    if not canonical.get("summary"):
        canonical = _reference_summary_payload_for_indexing_legacy(services, reference)
    if canonical.get("summary"):
        return "canonical", canonical, metadata_payload
    title = _reference_title(reference, metadata_payload)
    for attachment in attachments:
        if attachment.get("role") != "preview":
            continue
        description = _clean_text(str(_attachment_metadata(attachment).get("description") or ""))
        if description and description.casefold() != title.casefold():
            return "preview", {"summary": description}, metadata_payload
    return "", {}, metadata_payload


def _prepare_summary_only_vector(
    services: KnowledgeQueryServices,
    reference: dict[str, Any],
    attachments: list[dict[str, Any]],
    options: VectorIndexOptions,
) -> dict[str, Any] | None:
    """The ``reference_summary`` vector (same key, no passages) for a Reference that has no extracted text, or None when there is no text for it."""
    source, summary_payload, metadata_payload = _fallback_summary_payload(services, reference, attachments)
    if not source:
        return None
    candidate = _prepare_source_vector(
        "", reference, "", options,
        reference_metadata_payload=metadata_payload,
        reference_summary_payload=summary_payload,
    )
    if not candidate:
        return None
    candidate["metadata"]["summarySource"] = source
    candidate["metadata"]["contentHash"] = hashlib.sha256(candidate["text"].encode("utf-8")).hexdigest()
    candidate["metadata"].pop("storagePath", None)
    return candidate


def _consume_prepared_reference(
    result: dict[str, Any],
    stats: dict[str, Any],
    existing_keys: set[str],
    pending_vectors: list[dict[str, Any]],
    vector_index_arn: str,
    options: VectorIndexOptions,
    existing_summary_state: dict[str, tuple[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """``existing_summary_state`` maps an indexed ``reference_summary`` key to its (summarySource, contentHash); a summary-only vector is skipped only
    when its hash is unchanged, and a full vector replaces a summary-only one that is already stored under the same key."""
    existing_summary_state = existing_summary_state or {}
    reference_result = {
        "referenceId": result.get("referenceId"),
        "referenceLineageId": result.get("referenceLineageId"),
        "externalItemId": result.get("externalItemId"),
        "status": result.get("status") or "pending",
        "candidateCount": 0,
        "sourceVectorCount": 0,
        "passageVectorCount": 0,
        "skippedExisting": 0,
        "warnings": list(result.get("warnings") or []),
        "failures": list(result.get("failures") or []),
    }
    stats["warnings"].extend(result.get("warnings") or [])
    stats["failures"].extend(result.get("failures") or [])
    if result.get("status") == "no_text":
        stats["referencesSkippedNoText"] += 1
    if result.get("hasExtractedText"):
        stats["referencesWithExtractedText"] += 1
    candidates = [candidate for candidate in result.get("candidates") or [] if isinstance(candidate, dict)]
    if candidates:
        stats["referencesPrepared"] += 1
    reference_result["candidateCount"] = len(candidates)
    wrote_any = False
    for candidate in candidates:
        stats["vectorsPrepared"] += 1
        if candidate["metadata"].get("vectorKind") in {"reference_card", "reference_summary"}:
            stats["sourceVectorsPrepared"] += 1
            reference_result["sourceVectorCount"] += 1
        elif candidate["metadata"].get("vectorKind") == "reference_passage":
            stats["passageVectorsPrepared"] += 1
            reference_result["passageVectorCount"] += 1
        summary_source = candidate["metadata"].get("summarySource")
        if summary_source:
            stats["summarySourceCounts"][summary_source] = stats["summarySourceCounts"].get(summary_source, 0) + 1
        stored_source, stored_hash = existing_summary_state.get(candidate["key"], ("", ""))
        if summary_source:
            unchanged = candidate["key"] in existing_keys and stored_hash == candidate["metadata"].get("contentHash")
        elif candidate["metadata"].get("vectorKind") == "reference_summary":
            unchanged = candidate["key"] in existing_keys and not stored_source
        else:
            unchanged = candidate["key"] in existing_keys
        if not options.force and unchanged:
            stats["vectorsSkippedExisting"] += 1
            reference_result["skippedExisting"] += 1
            continue
        stats["vectorsToWrite"] += 1
        if options.dry_run:
            continue
        wrote_any = True
        pending_vectors.append(candidate)
        if len(pending_vectors) >= options.batch_size:
            _write_pending_vectors(stats, vector_index_arn, pending_vectors, options)
            pending_vectors = []
    if candidates:
        if wrote_any:
            reference_result["status"] = "indexed"
        elif reference_result["skippedExisting"] == len(candidates):
            reference_result["status"] = "skipped_existing"
        elif options.dry_run:
            reference_result["status"] = "prepared"
    stats["referenceResults"].append(reference_result)
    return pending_vectors


def _flush_pending_vectors(
    stats: dict[str, Any],
    vector_index_arn: str,
    pending_vectors: list[dict[str, Any]],
    options: "VectorIndexOptions | None" = None,
) -> list[dict[str, Any]]:
    if not pending_vectors:
        return pending_vectors
    _write_pending_vectors(stats, vector_index_arn, pending_vectors, options)
    return []


def _write_pending_vectors(stats: dict[str, Any], vector_index_arn: str, pending_vectors: list[dict[str, Any]], options: "VectorIndexOptions | None" = None) -> None:
    """Embeds and writes one batch after making every text acceptable to the embeddings endpoint (see `_embeddable`). When ``options.on_summary_written`` is
    set it is called once the batch is stored, with ``{"referenceLineageId", "contentHash", "key"}`` for each ``reference_summary`` vector in it: the one
    moment a Reference becomes ready to be compared with the others (docs/monitoring-cloud.md#vector-index-and-suggestions)."""
    candidates = _embeddable(stats, pending_vectors)
    if not candidates:
        return
    stats["vectorsWritten"] += _embed_and_put_vectors(vector_index_arn, candidates)
    stats["embeddingRequests"] += 1
    stats["embeddingInputCharacters"] += sum(len(vector["text"]) for vector in candidates)
    if options is not None and options.on_summary_written is not None:
        written = [summary_written_entry(candidate) for candidate in candidates if (candidate.get("metadata") or {}).get("vectorKind") == "reference_summary"]
        if written:
            options.on_summary_written(written)


def _prepare_note_messages(
    services: KnowledgeQueryServices,
    messages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    graph = services.graph
    if not graph:
        return []
    message_body_texts = _read_note_message_bodies(services, messages)
    message_stubs = [
        {
            "kind": "message",
            "id": message.get("id"),
            "lineageId": message.get("lineageId") or message.get("id"),
        }
        for message in messages
        if message.get("id")
    ]
    outgoing_by_message: dict[str, list[dict[str, Any]]] = {}
    if message_stubs and hasattr(graph, "list_outgoing_relations_batch"):
        outgoing_by_message = graph.list_outgoing_relations_batch(message_stubs)  # type: ignore[attr-defined]
    prepared: list[dict[str, Any]] = []
    for message in messages:
        message_lineage_id = str(message.get("lineageId") or message.get("id") or "")
        if message_lineage_id in message_body_texts:
            message = {**message, "body": message_body_texts[message_lineage_id]}
        relations = outgoing_by_message.get(message_lineage_id)
        if relations is None and hasattr(graph, "list_outgoing_relations"):
            relations = graph.list_outgoing_relations(
                {"kind": "message", "id": message.get("id"), "lineageId": message_lineage_id}
            )  # type: ignore[attr-defined]
        relation = next(
            (
                candidate for candidate in relations or []
                if isinstance(candidate, dict)
                and str(candidate.get("relationTypeKey") or candidate.get("predicate") or "") == "note_about"
                and candidate.get("relationState") in {None, "", "current"}
                and str(candidate.get("subjectKind") or "message") == "message"
            ),
            None,
        )
        prepared.append({"message": message, "relation": relation})
    return prepared


def _read_note_message_bodies(
    services: KnowledgeQueryServices,
    messages: list[dict[str, Any]],
) -> dict[str, str]:
    graph = services.graph
    if not graph or not hasattr(graph, "graphql") or services.corpus_text is None:
        return {}
    message_ids = [
        str(message.get("id"))
        for message in messages
        if message.get("id")
    ]
    if not message_ids:
        return {}
    attachments_by_owner = _list_message_body_attachments(graph, message_ids)
    bodies: dict[str, str] = {}
    for message in messages:
        message_id = str(message.get("id") or "")
        message_lineage_id = str(message.get("lineageId") or message_id)
        attachment = attachments_by_owner.get(message_id)
        if not attachment:
            continue
        storage_path = str(attachment.get("storagePath") or "")
        if not storage_path:
            continue
        try:
            text = services.corpus_text.read_text(storage_path)  # type: ignore[union-attr]
        except Exception:
            continue
        clean = _clean_text(text or "")
        if clean:
            bodies[message_lineage_id] = clean
    return bodies


def _list_message_body_attachments(graph: Any, message_ids: list[str]) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    unique_ids = []
    seen: set[str] = set()
    for message_id in message_ids:
        if not message_id or message_id in seen:
            continue
        seen.add(message_id)
        unique_ids.append(message_id)
    for batch in _batched_scalar(unique_ids, 20):
        variables: dict[str, Any] = {"limit": 25}
        variable_defs = ["$limit: Int"]
        fields: list[str] = []
        alias_to_id: dict[str, str] = {}
        for index, message_id in enumerate(batch):
            var_name = f"m{index}"
            alias = f"a{index}"
            variables[var_name] = message_id
            variable_defs.append(f"${var_name}: ID!")
            fields.append(
                f"""
  {alias}: listModelAttachmentsByOwnerRoleAndSortKey(ownerId: ${var_name}, limit: $limit) {{
    items {{ {MODEL_ATTACHMENT_FIELDS} }}
    nextToken
  }}
"""
            )
            alias_to_id[alias] = message_id
        query = f"query BatchNoteMessageBodies({', '.join(variable_defs)}) {{\n{''.join(fields)}\n}}"
        payload = graph.graphql(query, variables)
        for alias, message_id in alias_to_id.items():
            connection = payload.get(alias) or {}
            candidates = [
                item for item in connection.get("items") or []
                if item
                and item.get("ownerKind") == "message"
                and item.get("role") == "message_body"
                and item.get("status") != "deleted"
                and item.get("storagePath")
            ]
            if not candidates:
                continue
            results[message_id] = sorted(candidates, key=lambda item: str(item.get("sortKey") or ""))[0]
    return results


def _consume_prepared_note(
    prepared: dict[str, Any],
    stats: dict[str, Any],
    existing_keys: set[str],
    pending_vectors: list[dict[str, Any]],
    vector_index_arn: str,
    options: VectorIndexOptions,
) -> list[dict[str, Any]]:
    message = prepared.get("message") if isinstance(prepared.get("message"), dict) else {}
    relation = prepared.get("relation") if isinstance(prepared.get("relation"), dict) else None
    message_id = str(message.get("id") or "")
    message_lineage_id = str(message.get("lineageId") or message_id)
    result = {
        "messageId": message_id,
        "messageLineageId": message_lineage_id,
        "status": "excluded",
        "candidateCount": 0,
        "sourceVectorCount": 0,
        "passageVectorCount": 0,
        "skippedExisting": 0,
        "relationTypeKey": relation.get("relationTypeKey") if relation else None,
        "aboutKind": relation.get("objectKind") if relation else None,
        "aboutLineageId": relation.get("objectLineageId") if relation else None,
    }
    if not relation:
        stats["noteResults"].append(result)
        return pending_vectors
    if not _clean_text(str(message.get("body") or "")):
        result["status"] = "missing_message_body"
        stats["noteResults"].append(result)
        return pending_vectors
    candidates = _prepare_note_vectors(message, relation, options)
    result["candidateCount"] = len(candidates)
    wrote_any = False
    for candidate in candidates:
        stats["vectorsPrepared"] += 1
        stats["noteVectorsPrepared"] += 1
        vector_kind = candidate["metadata"].get("vectorKind")
        if vector_kind == "note_source":
            stats["noteSourceVectorsPrepared"] += 1
            result["sourceVectorCount"] += 1
        elif vector_kind == "note_passage":
            stats["notePassageVectorsPrepared"] += 1
            result["passageVectorCount"] += 1
        if not options.force and candidate["key"] in existing_keys:
            stats["vectorsSkippedExisting"] += 1
            result["skippedExisting"] += 1
            continue
        stats["vectorsToWrite"] += 1
        if options.dry_run:
            continue
        wrote_any = True
        pending_vectors.append(candidate)
        if len(pending_vectors) >= options.batch_size:
            pending_vectors = _flush_pending_vectors(stats, vector_index_arn, pending_vectors, options)
    if candidates:
        if wrote_any:
            result["status"] = "indexed"
        elif result["skippedExisting"] == len(candidates):
            result["status"] = "skipped_existing"
        elif options.dry_run:
            result["status"] = "prepared"
        else:
            result["status"] = "eligible"
    stats["noteResults"].append(result)
    return pending_vectors


def _maybe_report_progress(completed: int, total: int, stats: dict[str, Any], options: VectorIndexOptions) -> None:
    if not options.progress_every or completed % options.progress_every != 0:
        return
    _progress(
        f"vector-index {completed}/{total} refs; prepared={stats['vectorsPrepared']} "
        f"skipped={stats['vectorsSkippedExisting']} to_write={stats['vectorsToWrite']} written={stats['vectorsWritten']}"
    )


def _prepare_reference_vectors(
    text: str,
    reference: dict[str, Any],
    storage_path: str,
    options: VectorIndexOptions,
    reference_metadata_payload: dict[str, Any] | None = None,
    reference_summary_payload: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    vectors: list[dict[str, Any]] = []
    if options.include_source_vectors:
        source_vector = _prepare_source_vector(
            text,
            reference,
            storage_path,
            options,
            reference_metadata_payload=reference_metadata_payload,
            reference_summary_payload=reference_summary_payload,
        )
        if source_vector:
            vectors.append(source_vector)
    if options.include_passage_vectors:
        vectors.extend(
            _prepare_chunks(
                text,
                reference,
                storage_path,
                options,
                reference_metadata_payload=reference_metadata_payload,
                reference_summary_payload=reference_summary_payload,
            )
        )
    return vectors


def _prepare_note_vectors(
    message: dict[str, Any],
    relation: dict[str, Any],
    options: VectorIndexOptions,
) -> list[dict[str, Any]]:
    summary = _clean_text(str(message.get("summary") or ""))
    body = _clean_text(str(message.get("body") or ""))
    if not body:
        return []
    message_lineage_id = str(message.get("lineageId") or message.get("id") or "")
    about_kind = str(relation.get("objectKind") or "")
    about_lineage_id = str(relation.get("objectLineageId") or relation.get("objectId") or "")
    metadata = _base_note_metadata(message, relation, options)
    vectors: list[dict[str, Any]] = []
    if options.include_source_vectors and len(body) >= 30:
        digest = hashlib.sha256(
            f"{message_lineage_id}:{about_kind}:{about_lineage_id}:note_source".encode("utf-8")
        ).hexdigest()[:20]
        vectors.append(
            {
                "key": f"note-source-{digest}",
                "text": body,
                "metadata": {
                    **metadata,
                    "vectorKind": "note_source",
                    "summary": summary[:900],
                    "text": body[:2400],
                },
            }
        )
    if options.include_passage_vectors:
        for index, chunk in enumerate(_chunk_text(body, target_words=max(35, options.chunk_words // 3))):
            clean = _clean_text(chunk["text"])
            if len(clean) < 40:
                continue
            digest = hashlib.sha256(f"{message_lineage_id}:{about_kind}:{about_lineage_id}:{index}".encode("utf-8")).hexdigest()[:20]
            vectors.append(
                {
                    "key": f"note-passage-{digest}",
                    "text": clean,
                    "metadata": {
                        **metadata,
                        "vectorKind": "note_passage",
                        "summary": clean[:600],
                        "text": clean[:1800],
                        "chunkIndex": index,
                        "startChar": chunk.get("start"),
                        "endChar": chunk.get("end"),
                    },
                }
            )
            if len(vectors) >= (1 + max(1, options.max_chunks_per_reference // 2)):
                break
    return vectors


def _prepare_source_vector(
    text: str,
    reference: dict[str, Any],
    storage_path: str,
    options: VectorIndexOptions,
    reference_metadata_payload: dict[str, Any] | None = None,
    reference_summary_payload: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    clean = _clean_text(text)
    title = _reference_title(reference, reference_metadata_payload)
    subtitle = _reference_subtitle(reference, reference_metadata_payload)
    summary_text = str((reference_summary_payload or {}).get("summary") or "")
    source_text = _clean_text(
        "\n\n".join(
            part for part in (
                str(title),
                str(subtitle),
                summary_text,
                _authors_text(reference),
                str(reference.get("sourceUri") or ""),
                clean[:2400],
            )
            if part
        )
    )
    if len(source_text) < 80:
        return None
    return {
        "key": reference_summary_vector_key(str(reference.get("lineageId") or reference.get("id") or title)),
        "text": source_text,
        "metadata": {
            **_base_reference_metadata(
                reference,
                options,
                reference_metadata_payload=reference_metadata_payload,
                reference_summary_payload=reference_summary_payload,
            ),
            "vectorKind": "reference_summary",
            "summary": _truncate_filterable_metadata(source_text, MAX_FILTERABLE_SUMMARY_CHARS),
            "text": _truncate_filterable_metadata(source_text, MAX_FILTERABLE_METADATA_CHARS),
            "sourceUri": reference.get("sourceUri"),
            "storagePath": storage_path,
        },
    }


def reference_summary_vector_key(reference_lineage_id: str) -> str:
    digest = hashlib.sha256(reference_lineage_id.encode("utf-8")).hexdigest()[:20]
    return f"reference-summary-{digest}"


def _prepare_chunks(
    text: str,
    reference: dict[str, Any],
    storage_path: str,
    options: VectorIndexOptions,
    reference_metadata_payload: dict[str, Any] | None = None,
    reference_summary_payload: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    for index, chunk in enumerate(_chunk_text(text, target_words=options.chunk_words)):
        clean = _clean_text(chunk["text"])
        if len(clean) < 120:
            continue
        digest = hashlib.sha256(f"{reference.get('lineageId') or reference.get('id')}:{storage_path}:{index}".encode("utf-8")).hexdigest()[:20]
        chunks.append({
            "key": f"reference-passage-{digest}",
            "text": clean,
            "metadata": {
                **_base_reference_metadata(
                    reference,
                    options,
                    reference_metadata_payload=reference_metadata_payload,
                    reference_summary_payload=reference_summary_payload,
                ),
                "vectorKind": "reference_passage",
                "summary": _truncate_filterable_metadata(clean, MAX_FILTERABLE_SUMMARY_CHARS),
                "text": _truncate_filterable_metadata(clean, MAX_FILTERABLE_METADATA_CHARS),
                "sourceUri": reference.get("sourceUri"),
                "storagePath": storage_path,
                "chunkIndex": index,
                "startChar": chunk.get("start"),
                "endChar": chunk.get("end"),
            },
        })
        if len(chunks) >= options.max_chunks_per_reference:
            break
    return chunks


def _base_reference_metadata(
    reference: dict[str, Any],
    options: VectorIndexOptions,
    reference_metadata_payload: dict[str, Any] | None = None,
    reference_summary_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    title = _reference_title(reference, reference_metadata_payload)
    subtitle = _reference_subtitle(reference, reference_metadata_payload)
    summary_payload = reference_summary_payload or {}
    reference_summary = str(summary_payload.get("summary") or "")
    return {
        "kind": "reference",
        "id": reference.get("id"),
        "lineageId": reference.get("lineageId"),
        "referenceId": reference.get("id"),
        "referenceLineageId": reference.get("lineageId"),
        "corpusId": reference.get("corpusId"),
        "categorySetId": options.category_set_id,
        "title": _truncate_filterable_metadata(str(title), MAX_FILTERABLE_TITLE_CHARS),
        "subtitle": _truncate_filterable_metadata(str(subtitle), MAX_FILTERABLE_SUBTITLE_CHARS),
        "referenceSummary": _truncate_filterable_metadata(reference_summary, MAX_FILTERABLE_REFERENCE_SUMMARY_CHARS) if reference_summary else "",
        "referenceSummaryMaxTokens": summary_payload.get("maxTokens"),
        "referenceSummaryMessageId": summary_payload.get("messageId"),
        "referenceSummaryRelationId": summary_payload.get("relationId"),
        "referenceSummaryRelationTypeKey": summary_payload.get("relationTypeKey"),
        "referenceSummaryPromptVersion": summary_payload.get("promptVersion"),
        "referenceSummaryResolvedAt": summary_payload.get("resolvedAt"),
        "curationStatus": reference_curation_status(reference) or reference.get("curationStatus"),
        "curationStatusKey": reference.get("curationStatusKey"),
    }


def _truncate_filterable_metadata(value: str, limit: int) -> str:
    clean = _clean_text(value)
    if len(clean) <= limit:
        return clean
    if limit <= 1:
        return clean[:limit]
    return clean[: limit - 1].rstrip() + "…"


def _reference_metadata_payload_for_indexing(
    services: KnowledgeQueryServices,
    reference: dict[str, Any],
) -> dict[str, Any]:
    graph = services.graph
    corpus_text = services.corpus_text
    if not graph or not hasattr(graph, "graphql") or corpus_text is None:
        return {}
    reference_id = str(reference.get("id") or "")
    if not reference_id:
        return {}
    attachment = _reference_metadata_attachment(graph, reference_id)
    if not attachment:
        return {}
    storage_path = str(attachment.get("storagePath") or "")
    if not storage_path:
        return {}
    try:
        payload = corpus_text.read_text(storage_path)
    except Exception:
        return {}
    if not payload:
        return {}
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _reference_metadata_attachment(graph: GraphQLKnowledgeGraphProvider, reference_id: str) -> dict[str, Any] | None:
    next_token = None
    while True:
        payload = graph.graphql(
            LIST_MODEL_ATTACHMENTS_BY_OWNER_QUERY,
            {"ownerId": reference_id, "limit": 50, "nextToken": next_token},
        )
        connection = payload.get("listModelAttachmentsByOwnerRoleAndSortKey") or {}
        items = connection.get("items") or []
        candidates = [
            item
            for item in items
            if item
            and item.get("ownerKind") == "reference"
            and item.get("ownerId") == reference_id
            and item.get("role") == "metadata"
            and item.get("sortKey") == "metadata"
            and item.get("status") != "deleted"
            and item.get("storagePath")
        ]
        if candidates:
            return sorted(candidates, key=lambda item: str(item.get("updatedAt") or item.get("createdAt") or ""), reverse=True)[0]
        next_token = connection.get("nextToken")
        if not next_token:
            return None


def _reference_summary_payload_from_metadata(metadata_payload: dict[str, Any] | None) -> dict[str, Any]:
    payload = metadata_payload if isinstance(metadata_payload, dict) else {}
    summary = _clean_text(str(payload.get("summary") or ""))
    summary_resolution = payload.get("summary_resolution") if isinstance(payload.get("summary_resolution"), dict) else {}
    if not summary:
        return {}
    max_tokens = summary_resolution.get("summaryTokenBudget")
    if max_tokens is not None:
        try:
            max_tokens = int(max_tokens)
        except (TypeError, ValueError):
            max_tokens = None
    return {
        "summary": summary,
        "maxTokens": max_tokens,
        "promptVersion": summary_resolution.get("promptVersion"),
        "resolvedAt": summary_resolution.get("resolvedAt"),
    }


def _reference_summary_payload_for_indexing_legacy(
    services: KnowledgeQueryServices,
    reference: dict[str, Any],
) -> dict[str, Any]:
    graph = services.graph
    if not graph or not hasattr(graph, "list_incoming_relations") or not hasattr(graph, "resolve_anchor"):
        return {}
    reference_anchor = {
        **reference,
        "kind": "reference",
        "id": reference.get("id"),
        "lineageId": reference.get("lineageId") or reference.get("id"),
    }
    try:
        incoming = graph.list_incoming_relations(reference_anchor)  # type: ignore[union-attr]
    except Exception:
        return {}
    candidates: list[dict[str, Any]] = []
    for relation in incoming or []:
        if not isinstance(relation, dict):
            continue
        relation_key = str(relation.get("relationTypeKey") or relation.get("predicate") or "")
        token_match = SUMMARY_RELATION_RE.match(relation_key)
        if not token_match:
            continue
        if relation.get("relationState") not in {None, "", "current"}:
            continue
        if relation.get("subjectKind") != "message" or relation.get("objectKind") != "reference":
            continue
        message_id = relation.get("subjectId")
        if not message_id:
            continue
        try:
            message = graph.resolve_anchor(  # type: ignore[union-attr]
                {"kind": "message", "id": message_id, "lineageId": relation.get("subjectLineageId")}
            ) or {}
        except Exception:
            message = {}
        if message.get("messageKind") not in {None, "reference_summary"}:
            continue
        if message.get("messageDomain") not in {None, "summarization"}:
            continue
        if message.get("status") not in {None, "", "active"}:
            continue
        summary = _clean_text(str(message.get("summary") or ""))
        if not summary:
            continue
        candidates.append(
            {
                "summary": summary,
                "maxTokens": int(token_match.group(1)),
                "createdAt": str(message.get("createdAt") or relation.get("importedAt") or ""),
                "messageId": message.get("id") or message_id,
                "relationId": relation.get("id"),
                "relationTypeKey": relation_key,
            }
        )
    if not candidates:
        return {}
    return sorted(
        candidates,
        key=lambda item: (
            int(item.get("maxTokens") or 0),
            str(item.get("createdAt") or ""),
        ),
        reverse=True,
    )[0]


def _base_note_metadata(message: dict[str, Any], relation: dict[str, Any], options: VectorIndexOptions) -> dict[str, Any]:
    message_id = message.get("id")
    message_lineage_id = message.get("lineageId") or message_id
    about_kind = relation.get("objectKind")
    about_id = relation.get("objectId")
    about_lineage_id = relation.get("objectLineageId") or about_id
    metadata = {
        "kind": "message",
        "id": message_id,
        "lineageId": message_lineage_id,
        "messageId": message_id,
        "messageLineageId": message_lineage_id,
        "messageKind": message.get("messageKind"),
        "messageDomain": message.get("messageDomain"),
        "semanticLayer": message.get("semanticLayer") or "note",
        "searchVisibility": message.get("searchVisibility") or "default",
        "threadId": message.get("threadId"),
        "status": message.get("status"),
        "relationTypeKey": "note_about",
        "aboutKind": about_kind,
        "aboutId": about_id,
        "aboutLineageId": about_lineage_id,
        "categorySetId": options.category_set_id,
        "corpusId": options.corpus_id,
    }
    if about_kind == "reference":
        metadata["referenceId"] = about_id
        metadata["referenceLineageId"] = about_lineage_id
    return metadata


def _reference_title(reference: dict[str, Any], metadata_payload: dict[str, Any] | None = None) -> str:
    metadata = metadata_payload if isinstance(metadata_payload, dict) else {}
    if not metadata:
        raw_metadata = reference.get("metadata")
        if isinstance(raw_metadata, str):
            try:
                raw_metadata = json.loads(raw_metadata)
            except json.JSONDecodeError:
                raw_metadata = {}
        if isinstance(raw_metadata, dict):
            metadata = raw_metadata
    title = _clean_text(str(metadata.get("title") or ""))
    if title:
        return title
    fallback = _clean_text(str(object_title(reference) or reference.get("id") or "Reference"))
    return fallback or "Reference"


def _reference_subtitle(reference: dict[str, Any], metadata_payload: dict[str, Any] | None = None) -> str:
    metadata = metadata_payload if isinstance(metadata_payload, dict) else {}
    if not metadata:
        raw_metadata = reference.get("metadata")
        if isinstance(raw_metadata, str):
            try:
                raw_metadata = json.loads(raw_metadata)
            except json.JSONDecodeError:
                raw_metadata = {}
        if isinstance(raw_metadata, dict):
            metadata = raw_metadata
    subtitle = metadata.get("subtitle")
    if subtitle is None:
        subtitle = (
            metadata.get("papyrus", {}).get("title_subtitle", {}).get("subtitle")
            if isinstance(metadata.get("papyrus"), dict) and isinstance(metadata.get("papyrus", {}).get("title_subtitle"), dict)
            else None
        )
    subtitle_text = _clean_text(subtitle or "")
    title_text = _reference_title(reference, metadata)
    if subtitle_text and subtitle_text != title_text:
        return subtitle_text
    return ""


def _authors_text(reference: dict[str, Any]) -> str:
    authors = reference.get("authors")
    if isinstance(authors, list):
        return ", ".join(str(author) for author in authors if author)
    return str(authors or "")


ACCEPTED_STATUS = "accepted"
PENDING_STATUS = "pending"
INDEXABLE_STATUSES = (ACCEPTED_STATUS, PENDING_STATUS)


def reference_curation_status(reference: dict[str, Any]) -> str:
    """``accepted``, ``pending``, another status (``rejected``, ``archived``...) or "" when the row names none; read from ``curationStatus``, else from the
    suffix of ``curationStatusKey`` (``<corpusId>#<status>``)."""
    status = str(reference.get("curationStatus") or "").strip()
    if status:
        return status
    key = str(reference.get("curationStatusKey") or "")
    return key.rsplit("#", 1)[1] if "#" in key else ""


def _reference_is_accepted(reference: dict[str, Any]) -> bool:
    return reference.get("versionState") == "current" and reference_curation_status(reference) == ACCEPTED_STATUS


def _reference_is_indexable(reference: dict[str, Any]) -> bool:
    """A current Reference that is accepted or still pending. Pending ones are indexed as context only (their vectors carry ``curationStatus`` and every
    reader-facing query filters to accepted); rejected, archived and superseded ones are not indexed."""
    return reference.get("versionState") == "current" and reference_curation_status(reference) in INDEXABLE_STATUSES


def _reference_vector_lineage(vector: dict[str, Any]) -> str | None:
    metadata = vector.get("metadata") if isinstance(vector.get("metadata"), dict) else {}
    vector_kind = str(metadata.get("vectorKind") or "")
    if str(metadata.get("kind") or "") != "reference" and not vector_kind.startswith("reference_"):
        return None
    key = metadata.get("referenceLineageId") or metadata.get("lineageId") or metadata.get("referenceId") or metadata.get("id")
    return str(key) if key else None


def _stale_reference_vectors(existing_vectors: list[dict[str, Any]], all_references: list[dict[str, Any]]) -> dict[str, Any]:
    """What the index holds that no longer matches the References: ``delete`` is the keys to remove (the Reference is rejected, archived or has no
    current version, or it is not accepted and a passage vector remains), ``refresh`` is ``{key: new curation fields}`` for vectors whose stored
    ``curationStatus`` differs from the Reference's (a pending Reference accepted since, an accepted one sent back to pending, vectors written before the
    field existed). A Reference the graph does not list at all is left alone."""
    current: dict[str, dict[str, Any]] = {}
    known: set[str] = set()
    for reference in all_references:
        key = str(reference.get("lineageId") or reference.get("id") or "")
        if not key:
            continue
        known.add(key)
        if reference.get("versionState") == "current":
            current[key] = reference
    delete: list[str] = []
    refresh: dict[str, dict[str, Any]] = {}
    exclude_fields: dict[str, dict[str, Any]] = {}
    for vector in existing_vectors:
        key = vector.get("key")
        lineage = _reference_vector_lineage(vector)
        if not key or not lineage:
            continue
        reference = current.get(lineage)
        metadata = vector.get("metadata") if isinstance(vector.get("metadata"), dict) else {}
        if reference is None:
            if lineage in known:
                delete.append(str(key))
                if metadata.get("curationStatus") != "superseded":
                    exclude_fields[str(key)] = {"curationStatus": "superseded", "curationStatusKey": None}
            continue
        status = reference_curation_status(reference)
        if status not in INDEXABLE_STATUSES or (status != ACCEPTED_STATUS and metadata.get("vectorKind") == "reference_passage"):
            delete.append(str(key))
            marked = status if status not in INDEXABLE_STATUSES else "superseded"
            if status and metadata.get("curationStatus") != marked:
                exclude_fields[str(key)] = {"curationStatus": marked, "curationStatusKey": reference.get("curationStatusKey")}
        elif metadata.get("curationStatus") != status:
            refresh[str(key)] = {"curationStatus": status, "curationStatusKey": reference.get("curationStatusKey")}
    return {"delete": sorted(delete), "refresh": refresh, "exclude_fields": exclude_fields}


def _apply_status_reconciliation(vector_index_arn: str, stale: dict[str, Any], stats: dict[str, Any]) -> None:
    """Deletes the vectors of rejected or superseded References and rewrites the curation fields of the rest, keeping each vector's stored data (no
    embedding call, no cost)."""
    refresh = dict(stale["refresh"])
    if stale["delete"]:
        try:
            _delete_vectors(vector_index_arn, stale["delete"])
            stats["vectorsDeletedForStatus"] += len(stale["delete"])
        except Exception as error:  # noqa: BLE001
            code = str(((getattr(error, "response", None) or {}).get("Error") or {}).get("Code") or "")
            if "AccessDenied" not in code:
                raise
            # A role without s3vectors:DeleteVectors cannot remove them; marking them with the Reference's real status keeps them out of every
            # accepted-only query until a role that may delete runs the sync.
            stats["warnings"].append(f"s3vectors:DeleteVectors was denied for {len(stale['delete'])} vectors of non-indexable References; they were marked with their status instead")
            refresh.update(stale["exclude_fields"])
            stats["vectorsMarkedExcluded"] = len(stale["exclude_fields"])
    for keys in _batched_scalar(sorted(refresh), 100):
        rewritten = []
        for vector in _get_vectors(vector_index_arn, keys):
            fields = refresh.get(str(vector.get("key")))
            if fields is None or not (vector.get("data") or {}).get("float32"):
                continue
            metadata = {**(vector.get("metadata") or {}), **fields}
            if metadata.get("curationStatusKey") is None:
                metadata.pop("curationStatusKey", None)
            rewritten.append({"key": vector["key"], "data": vector["data"], "metadata": _sanitize_vector_metadata(metadata)})
        if rewritten:
            _put_vectors(vector_index_arn, rewritten)
            stats["vectorsStatusRefreshed"] += len(rewritten)


def _reference_identifiers(reference: dict[str, Any]) -> set[str]:
    return {str(reference.get("id") or ""), str(reference.get("lineageId") or ""), str(reference.get("externalItemId") or "")}


def _reference_matches(reference: dict[str, Any], reference_ids: Any) -> bool:
    """True when the Reference's id, lineage id or external id is one of ``reference_ids``. A set is asked once per Reference; a tuple of thousands of ids used to be
    walked for every Reference (8,000 ids by 10,000 References is 80 million comparisons, seconds of a small Lambda's CPU before the first read)."""
    return not _reference_identifiers(reference).isdisjoint(reference_ids)


def _list_references(graph: GraphQLKnowledgeGraphProvider) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    next_token = None
    while True:
        payload = graph.graphql(LIST_REFERENCES_QUERY, {"limit": 1000, "nextToken": next_token})
        connection = payload.get("listReferences") or {}
        records.extend(item for item in connection.get("items") or [] if item)
        next_token = connection.get("nextToken")
        if not next_token:
            return records


def _list_note_messages(graph: GraphQLKnowledgeGraphProvider) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    next_token = None
    while True:
        payload = graph.graphql(
            LIST_NOTE_MESSAGES_QUERY,
            {"messageKind": "note", "limit": 100, "nextToken": next_token},
        )
        connection = payload.get("listMessagesByKindAndCreatedAt") or {}
        records.extend(
            item for item in connection.get("items") or []
            if item and str(item.get("messageDomain") or "") == "knowledge"
        )
        next_token = connection.get("nextToken")
        if not next_token:
            return records


def _reference_key_set(references: list[dict[str, Any]]) -> set[str]:
    return {str(reference.get("lineageId") or reference.get("id")) for reference in references if reference.get("lineageId") or reference.get("id")}


def _indexed_reference_keys(vectors: list[dict[str, Any]]) -> set[str]:
    keys: set[str] = set()
    for vector in vectors:
        metadata = vector.get("metadata") if isinstance(vector.get("metadata"), dict) else {}
        vector_kind = str(metadata.get("vectorKind") or "")
        kind = str(metadata.get("kind") or "")
        if kind != "reference" and not vector_kind.startswith("reference_"):
            continue
        key = (
            metadata.get("referenceLineageId")
            or metadata.get("lineageId")
            or metadata.get("referenceId")
            or metadata.get("id")
        )
        if key:
            keys.add(str(key))
    return keys


def _indexed_note_message_keys(vectors: list[dict[str, Any]]) -> set[str]:
    keys: set[str] = set()
    for vector in vectors:
        metadata = vector.get("metadata") if isinstance(vector.get("metadata"), dict) else {}
        vector_kind = str(metadata.get("vectorKind") or "")
        kind = str(metadata.get("kind") or "")
        if kind != "message" and not vector_kind.startswith("note_"):
            continue
        if str(metadata.get("relationTypeKey") or "") != "note_about":
            continue
        if str(metadata.get("messageKind") or "") != "note":
            continue
        if str(metadata.get("messageDomain") or "") != "knowledge":
            continue
        key = metadata.get("messageLineageId") or metadata.get("lineageId") or metadata.get("messageId") or metadata.get("id")
        if key:
            keys.add(str(key))
    return keys


def _note_message_key_set(prepared_notes: list[dict[str, Any]]) -> set[str]:
    keys: set[str] = set()
    for entry in prepared_notes:
        if not _note_body_text(entry):
            continue
        message = entry.get("message") if isinstance(entry.get("message"), dict) else {}
        key = message.get("lineageId") or message.get("id")
        if key:
            keys.add(str(key))
    return keys


def _note_body_text(prepared_note: dict[str, Any]) -> str:
    message = prepared_note.get("message") if isinstance(prepared_note.get("message"), dict) else {}
    return _clean_text(str(message.get("body") or ""))


def _prepare_ontology_vectors(services: KnowledgeQueryServices) -> list[dict[str, Any]]:
    graph = services.graph
    corpus_text = services.corpus_text
    if not graph or not hasattr(graph, "graphql") or corpus_text is None:
        return []
    attachments = _list_ontology_attachments(graph)
    vectors: list[dict[str, Any]] = []
    for attachment in attachments:
        storage_path = str(attachment.get("storagePath") or "")
        if not storage_path:
            continue
        try:
            text = corpus_text.read_text(storage_path)  # type: ignore[union-attr]
        except Exception:
            continue
        if not text:
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        candidate = _ontology_vector_from_payload(attachment, payload)
        if candidate:
            vectors.append(candidate)
    return vectors


def _accepted_current(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [node for node in nodes if node and node.get("status") == "accepted" and node.get("versionState", "current") == "current"]


def _list_accepted_semantic_nodes(graph: Any) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    next_token = None
    while True:
        payload = graph.graphql(LIST_SEMANTIC_NODES_QUERY, {"limit": 100, "nextToken": next_token})
        connection = payload.get("listSemanticNodes") or {}
        for item in connection.get("items") or []:
            if item and item.get("status") == "accepted" and item.get("versionState", "current") == "current":
                nodes.append(item)
        next_token = connection.get("nextToken")
        if not next_token:
            return nodes


def _concept_card_text(node: dict[str, Any]) -> str:
    name = str(node.get("displayName") or "")
    aliases = [str(alias) for alias in node.get("aliases") or [] if alias]
    page_body = entity_body(name, str(node.get("nodeKind") or ""), aliases, node.get("description"), str(node.get("nodeKey") or ""))
    lead = page_body.split("::include", 1)[0].strip()
    alias_line = f"\nAlso known as: {', '.join(aliases)}." if aliases and "Also known as" not in lead else ""
    return f"{lead}\n\nKind: {kind_label(str(node.get('nodeKind') or ''))}.{alias_line}"


def _prepare_concept_card_vectors(graph: Any, concept_kinds: tuple[str, ...] | None = None, nodes: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Cards for ``nodes`` when given (the router's pass hands in only the concepts that changed), else for every accepted concept of the graph."""
    if nodes is None and (not graph or not hasattr(graph, "graphql")):
        return []
    vectors: list[dict[str, Any]] = []
    for node in (_accepted_current(nodes) if nodes is not None else _list_accepted_semantic_nodes(graph)):
        node_key = str(node.get("nodeKey") or "")
        if not node_key or not node.get("displayName"):
            continue
        if not is_concept(node.get("nodeKind"), node_key, concept_kinds):
            continue   # authors, comment and rating concepts, coverage questions and the like are not subjects to link a Reference to
        text = _concept_card_text(node)
        lineage_id = str(node.get("lineageId") or node.get("id") or "")
        hashtag = concept_hashtag(node_key)
        vectors.append({
            "key": f"{CONCEPT_CARD_KEY_PREFIX}{lineage_id}",
            "text": text,
            "metadata": {
                "kind": "semanticNode",
                "vectorKind": "concept_card",
                "nodeKey": node_key,
                "nodeKind": node.get("nodeKind"),
                "lineageId": lineage_id,
                "hashtag": hashtag,
                "contentHash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "text": _truncate_filterable_metadata(text, MAX_FILTERABLE_METADATA_CHARS),
            },
        })
    return vectors


def _link_explanation_key(relation_id: str) -> str:
    return f"{LINK_EXPLANATION_KEY_PREFIX}{relation_id}"


def _relation_metadata(relation: dict[str, Any]) -> dict[str, Any]:
    raw = relation.get("metadata")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or "{}")
        except json.JSONDecodeError:
            return {}
    return raw if isinstance(raw, dict) else {}


def _list_link_relations(graph: Any) -> list[dict[str, Any]]:
    relations: list[dict[str, Any]] = []
    next_token = None
    while True:
        payload = graph.graphql(LIST_LINK_RELATIONS_QUERY, {"newsroomFeedKey": global_key(LINK_EXPLANATION_FEED_KEY), "limit": 100, "nextToken": next_token})
        connection = payload.get("listSemanticRelationsByNewsroomFeedAndCreatedAt") or {}
        relations.extend(item for item in connection.get("items") or [] if item)
        next_token = connection.get("nextToken")
        if not next_token:
            return relations


def _link_explanation_text(relation: dict[str, Any]) -> str:
    """The editor's explanation of an accepted link, or "" when the edge carries none or is not an accepted, person-made Reference link or concept tag.
    ``current`` is a link a person made or confirmed; ``metadata.decision`` is ``accepted`` once decided, and a link a person made has provenance ``human``."""
    metadata = _relation_metadata(relation)
    if relation.get("relationState") != "current" or metadata.get("kind") not in LINK_EXPLANATION_EDGE_KINDS:
        return ""
    if not (metadata.get("decision") == "accepted" or (metadata.get("decision") in (None, "") and metadata.get("provenance") == "human")):
        return ""
    return _clean_text(str(metadata.get("note") or ""))


def _prepare_link_explanation_vector(relation: dict[str, Any], titles: dict[str, str], options: VectorIndexOptions, corpus_id: str) -> dict[str, Any]:
    """One vector for one explained link. Its text names both ends and the explanation so it stands alone. The metadata carries both lineage ids, the
    relation id, the predicate and who decided; ``curationStatus: accepted`` is set on purpose so the Reference filter lets it through whatever the scope asks,
    and ``audience: editor`` marks it as an internal note that no public reader query may return (services.S3VectorsProvider)."""
    metadata_row = _relation_metadata(relation)
    explanation = _link_explanation_text(relation)
    first = titles[f"{relation['subjectKind']}#{relation['subjectLineageId']}"]
    second = titles[f"{relation['objectKind']}#{relation['objectLineageId']}"]
    predicate = str(relation.get("predicate") or "related_to")
    text = f"Editor's explanation of a link between two items.\nLink: {first} ({predicate.replace('_', ' ')}) {second}\nExplanation: {explanation}"
    relation_id = str(relation["id"])
    metadata = {
        "kind": "semanticRelation",
        "vectorKind": LINK_EXPLANATION_VECTOR_KIND,
        "id": relation_id,
        "lineageId": relation_id,
        "relationId": relation_id,
        "relationKind": metadata_row.get("kind"),
        "predicate": predicate,
        "subjectKind": relation.get("subjectKind"),
        "subjectLineageId": relation.get("subjectLineageId"),
        "objectKind": relation.get("objectKind"),
        "objectLineageId": relation.get("objectLineageId"),
        "subjectTitle": _truncate_filterable_metadata(first, MAX_FILTERABLE_TITLE_CHARS),
        "objectTitle": _truncate_filterable_metadata(second, MAX_FILTERABLE_TITLE_CHARS),
        "title": _truncate_filterable_metadata(f"{first} / {second}", MAX_FILTERABLE_TITLE_CHARS),
        "decidedBy": metadata_row.get("decidedBy") or metadata_row.get("addedBy"),
        "decidedAt": metadata_row.get("decidedAt") or metadata_row.get("addedAt"),
        "audience": LINK_EXPLANATION_AUDIENCE,
        "curationStatus": "accepted",
        "corpusId": corpus_id,
        "categorySetId": options.category_set_id,
        "contentHash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "explanation": explanation[:1800],
        "text": text[:2400],
    }
    return {"key": _link_explanation_key(relation_id), "text": text, "metadata": metadata}


def _plan_link_explanations(graph: Any, all_references: list[dict[str, Any]], options: VectorIndexOptions) -> dict[str, Any]:
    """What the index should hold for explained links: ``candidates`` (vectors to hold, by key) and ``remove`` (relation ids whose vector must go: the link is
    rejected or no longer current, its note is cleared, or an end is no longer accepted). A link whose Reference end the graph does not list at all is left alone."""
    references = {str(ref.get("lineageId") or ref.get("id")): ref for ref in all_references if ref.get("versionState") == "current" and (ref.get("lineageId") or ref.get("id"))}
    nodes = {str(node.get("lineageId") or node.get("id")): node for node in _list_accepted_semantic_nodes(graph)}
    known_reference_ids = {str(ref.get("lineageId") or ref.get("id")) for ref in all_references if ref.get("lineageId") or ref.get("id")}
    candidates: dict[str, dict[str, Any]] = {}
    remove: set[str] = set()
    leave: set[str] = set()
    for relation in _list_link_relations(graph):
        relation_id = str(relation.get("id") or "")
        if not relation_id:
            continue
        if not _link_explanation_text(relation):
            remove.add(relation_id)
            continue
        titles: dict[str, str] = {}
        corpus_id = options.corpus_id
        verdict = "write"
        for side in ("subject", "object"):
            kind, lineage = str(relation.get(f"{side}Kind") or ""), str(relation.get(f"{side}LineageId") or "")
            if kind == "reference":
                reference = references.get(lineage)
                if reference is None:
                    verdict = "leave" if lineage not in known_reference_ids else "remove"
                    break
                if reference_curation_status(reference) != ACCEPTED_STATUS:
                    verdict = "remove"
                    break
                titles[f"{kind}#{lineage}"] = _reference_title(reference)
                corpus_id = corpus_id or str(reference.get("corpusId") or "")
            elif kind == "semanticNode":
                node = nodes.get(lineage)
                if node is None or not node.get("displayName"):
                    verdict = "remove"
                    break
                titles[f"{kind}#{lineage}"] = _clean_text(str(node["displayName"]))
            else:
                verdict = "remove"
                break
        if verdict == "write":
            if options.corpus_id and corpus_id != options.corpus_id:
                continue
            candidates[_link_explanation_key(relation_id)] = _prepare_link_explanation_vector(relation, titles, options, corpus_id)
        elif verdict == "remove":
            remove.add(relation_id)
        else:
            leave.add(relation_id)
    return {"candidates": candidates, "remove": remove - set(candidates), "leave": leave}


def _sync_link_explanations(
    graph: Any,
    all_references: list[dict[str, Any]],
    existing_vectors: list[dict[str, Any]],
    pending_vectors: list[dict[str, Any]],
    stats: dict[str, Any],
    vector_index_arn: str,
    options: VectorIndexOptions,
) -> list[dict[str, Any]]:
    """Keeps one vector per explained, accepted link current. The vector's own ``contentHash`` (ends' titles plus the explanation) and ``curationStatus`` are its
    watermark: an unchanged explanation costs nothing, a new or edited one is embedded and written, and the vector of a link later rejected or with its note
    cleared is deleted. A role without ``s3vectors:DeleteVectors`` (the router's) cannot delete, so the vector is re-marked ``curationStatus: withdrawn``,
    which every query filter excludes, until a role that may delete runs the sync."""
    if not hasattr(graph, "graphql"):
        return pending_vectors
    try:
        plan = _plan_link_explanations(graph, all_references, options)
    except Exception as error:  # noqa: BLE001 - a link read that fails must not delete anything or fail the Reference sync
        stats["warnings"].append(f"link explanations were not synced ({type(error).__name__}: {str(error)[:160]})")
        return pending_vectors
    existing = {
        str(vector["key"]): vector.get("metadata") or {}
        for vector in existing_vectors
        if str(vector.get("key") or "").startswith(LINK_EXPLANATION_KEY_PREFIX)
    }
    for key, candidate in plan["candidates"].items():
        stats["vectorsPrepared"] += 1
        stats["linkExplanationsPrepared"] += 1
        stored = existing.get(key) or {}
        if not options.force and stored.get("contentHash") == candidate["metadata"]["contentHash"] and stored.get("curationStatus") == "accepted":
            stats["vectorsSkippedExisting"] += 1
            stats["linkExplanationsSkippedUnchanged"] += 1
            continue
        stats["vectorsToWrite"] += 1
        stats["linkExplanationsToWrite"] += 1
        if not options.dry_run:
            pending_vectors.append(candidate)
            if len(pending_vectors) >= options.batch_size:
                pending_vectors = _flush_pending_vectors(stats, vector_index_arn, pending_vectors, options)
    stale = sorted(key for key, metadata in existing.items()
                   if str(metadata.get("relationId") or key[len(LINK_EXPLANATION_KEY_PREFIX):]) in plan["remove"] and key not in plan["candidates"])
    stats["linkExplanationsRemoved"] = len(stale)
    if stale and not options.dry_run:
        pending_vectors = _flush_pending_vectors(stats, vector_index_arn, pending_vectors, options)
        _remove_link_explanation_vectors(vector_index_arn, stale, existing, stats)
    return pending_vectors


def _remove_link_explanation_vectors(vector_index_arn: str, keys: list[str], existing: dict[str, dict[str, Any]], stats: dict[str, Any]) -> None:
    try:
        _delete_vectors(vector_index_arn, keys)
        stats["vectorsDeletedForStatus"] += len(keys)
        return
    except Exception as error:  # noqa: BLE001
        code = str(((getattr(error, "response", None) or {}).get("Error") or {}).get("Code") or "")
        if "AccessDenied" not in code:
            raise
    marked = [key for key in keys if existing.get(key, {}).get("curationStatus") != LINK_EXPLANATION_WITHDRAWN]
    stats["warnings"].append(f"s3vectors:DeleteVectors was denied for {len(keys)} link explanation vectors; they were marked {LINK_EXPLANATION_WITHDRAWN} instead")
    for batch in _batched_scalar(marked, 100):
        rewritten = []
        for vector in _get_vectors(vector_index_arn, batch):
            if not (vector.get("data") or {}).get("float32"):
                continue
            metadata = {**(vector.get("metadata") or {}), "curationStatus": LINK_EXPLANATION_WITHDRAWN}
            rewritten.append({"key": vector["key"], "data": vector["data"], "metadata": _sanitize_vector_metadata(metadata)})
        if rewritten:
            _put_vectors(vector_index_arn, rewritten)
            stats["linkExplanationsWithdrawn"] += len(rewritten)


def _list_ontology_attachments(graph: Any) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    next_token = None
    while True:
        payload = graph.graphql(LIST_MODEL_ATTACHMENTS_QUERY, {"limit": 100, "nextToken": next_token})
        connection = payload.get("listModelAttachments") or {}
        for item in connection.get("items") or []:
            if not item or item.get("status") in {"deleted", "aborted"}:
                continue
            role = str(item.get("role") or "")
            owner_kind = str(item.get("ownerKind") or "")
            if role == "ontology_relation_explanation" and owner_kind == "semanticRelation":
                records.append(item)
            elif role == "ontology_concept_profile" and owner_kind == "semanticNode":
                records.append(item)
        next_token = connection.get("nextToken")
        if not next_token:
            return records


def _ontology_vector_from_payload(attachment: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any] | None:
    output = payload.get("output") if isinstance(payload.get("output"), dict) else {}
    meaning = _clean_text(str(output.get("meaning") or payload.get("meaning") or ""))
    if len(meaning) < 30:
        return None
    role = str(attachment.get("role") or payload.get("artifactKind") or "")
    vector_kind = (
        "ontology_relation_explanation"
        if role == "ontology_relation_explanation"
        else "ontology_concept_profile"
        if role == "ontology_concept_profile"
        else ""
    )
    if not vector_kind:
        return None
    owner_kind = str(attachment.get("ownerKind") or "")
    owner_id = str(attachment.get("ownerId") or "")
    input_fingerprint = str(payload.get("inputFingerprint") or "")
    digest = hashlib.sha256(f"{owner_kind}:{owner_id}:{role}:{input_fingerprint}".encode("utf-8")).hexdigest()[:20]
    metadata = {
        "kind": owner_kind,
        "id": owner_id,
        "lineageId": attachment.get("ownerLineageId") or owner_id,
        "ownerKind": owner_kind,
        "ownerId": owner_id,
        "ownerLineageId": attachment.get("ownerLineageId") or owner_id,
        "ownerVersionKey": attachment.get("ownerVersionKey"),
        "vectorKind": vector_kind,
        "artifactKind": payload.get("artifactKind"),
        "inputFingerprint": input_fingerprint,
        "generatedAt": payload.get("generatedAt"),
        "confidence": output.get("confidence"),
        "summary": _truncate_filterable_metadata(meaning, MAX_FILTERABLE_SUMMARY_CHARS),
        "text": _truncate_filterable_metadata(meaning, MAX_FILTERABLE_METADATA_CHARS),
    }
    if vector_kind == "ontology_relation_explanation":
        metadata.update(
            {
                "relationId": payload.get("relationId") or owner_id,
                "relationTypeKey": payload.get("relationTypeKey"),
                "subjectKind": payload.get("subjectKind"),
                "objectKind": payload.get("objectKind"),
            }
        )
    if vector_kind == "ontology_concept_profile":
        metadata.update(
            {
                "conceptId": payload.get("conceptId") or owner_id,
                "conceptLineageId": payload.get("conceptLineageId") or attachment.get("ownerLineageId") or owner_id,
            }
        )
    return {"key": f"{vector_kind}-{digest}", "text": meaning, "metadata": metadata}


def _list_index_vectors(index_arn: str) -> list[dict[str, Any]]:
    import boto3  # type: ignore

    client = boto3.client("s3vectors", region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
    vectors: list[dict[str, Any]] = []
    next_token = None
    while True:
        kwargs: dict[str, Any] = {"indexArn": index_arn, "returnMetadata": True}
        if next_token:
            kwargs["nextToken"] = next_token
        response = client.list_vectors(**kwargs)
        vectors.extend(response.get("vectors") or [])
        next_token = response.get("nextToken")
        if not next_token:
            return vectors


# OpenAI's documented limits for text-embedding-3-small: 8191 tokens per input, 300,000 tokens summed over one request, 2048 inputs per request,
# and no empty input (HTTP 400). The Lambda zip carries no tokenizer, so the bounds below are in UTF-8 bytes: a token always covers at least one
# byte of the text, so tokens <= bytes for any text in any language, and a text of at most 8191 bytes can never exceed 8191 tokens. For English
# (about 4 bytes a token) that keeps roughly the first 2000 tokens of a text, which is far more than a passage or summary vector holds; the cost
# of the safe bound is paid only by the rare overlong text, and each truncation is counted in `embeddingInputsTruncated`.
EMBEDDING_MAX_INPUT_BYTES = 8191
EMBEDDING_MAX_REQUEST_BYTES = 300_000   # tokens <= bytes, so this keeps a request under the 300,000-token total
EMBEDDING_MAX_REQUEST_INPUTS = 2048


def _truncate_to_bytes(text: str, limit: int) -> str:
    return text.encode("utf-8")[:limit].decode("utf-8", errors="ignore")   # a cut inside a character is dropped, never sent as a broken one


def _embeddable(stats: dict[str, Any], candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Candidates the endpoint will accept: empty or whitespace-only texts are dropped (`embeddingInputsEmpty`), overlong ones are cut (`embeddingInputsTruncated`)."""
    kept = []
    for candidate in candidates:
        text = candidate.get("text")
        if not isinstance(text, str) or not text.strip():
            stats["embeddingInputsEmpty"] = stats.get("embeddingInputsEmpty", 0) + 1
            continue
        if len(text.encode("utf-8")) > EMBEDDING_MAX_INPUT_BYTES:
            stats["embeddingInputsTruncated"] = stats.get("embeddingInputsTruncated", 0) + 1
            text = _truncate_to_bytes(text, EMBEDDING_MAX_INPUT_BYTES)
            if not text.strip():
                stats["embeddingInputsEmpty"] = stats.get("embeddingInputsEmpty", 0) + 1
                continue
            candidate = {**candidate, "text": text}
        kept.append(candidate)
    return kept


def _embed(texts: list[str]) -> list[list[float]]:
    """Embeds `texts` in as many requests as the per-request limits need, in order."""
    embeddings: list[list[float]] = []
    group: list[str] = []
    size = 0
    for text in texts:
        weight = len(text.encode("utf-8"))
        if group and (size + weight > EMBEDDING_MAX_REQUEST_BYTES or len(group) >= EMBEDDING_MAX_REQUEST_INPUTS):
            embeddings.extend(_embed_request(group))
            group, size = [], 0
        group.append(text)
        size += weight
    if group:
        embeddings.extend(_embed_request(group))
    return embeddings


def _embed_request(texts: list[str]) -> list[list[float]]:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required to embed vectors")
    body = json.dumps({
        "model": os.environ.get("PAPYRUS_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL),
        "input": texts,
    }).encode("utf-8")
    request = urllib.request.Request(
        "https://api.openai.com/v1/embeddings",
        data=body,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:  # nosec B310 - fixed OpenAI endpoint
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"embeddings request failed: HTTP {error.code}: {_error_message(error)}") from error
    from .services import _record_embedding_usage
    _record_embedding_usage(payload)
    return [item["embedding"] for item in sorted(payload["data"], key=lambda entry: entry["index"])]


def _error_message(error: "urllib.error.HTTPError") -> str:
    """The `error.message` OpenAI sent with a failure (never the request, so never the key); falls back to the first 300 characters of the body."""
    try:
        raw = error.read().decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return str(error.reason or "no response body")
    try:
        message = (json.loads(raw).get("error") or {}).get("message")
    except (ValueError, AttributeError):
        message = None
    return str(message or raw or "empty response body")[:300]


def _sanitize_vector_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """S3 Vectors metadata must be strings, numbers, booleans, or arrays of scalars."""
    sanitized: dict[str, Any] = {}
    for key, value in metadata.items():
        if value is None:
            continue
        if isinstance(value, bool):
            sanitized[key] = value
        elif isinstance(value, (int, float)):
            sanitized[key] = value
        elif isinstance(value, str):
            sanitized[key] = value
        elif isinstance(value, list):
            items: list[Any] = []
            for item in value:
                if item is None:
                    continue
                if isinstance(item, (str, bool, int, float)):
                    items.append(item)
                else:
                    items.append(str(item))
            if items:
                sanitized[key] = items
        else:
            sanitized[key] = str(value)
    return sanitized


def _embed_and_put_vectors(index_arn: str, candidates: list[dict[str, Any]]) -> int:
    embeddings = _embed([candidate["text"] for candidate in candidates])
    vectors = []
    for candidate, embedding in zip(candidates, embeddings):
        vectors.append({
            "key": candidate["key"],
            "data": {"float32": embedding},
            "metadata": _sanitize_vector_metadata(candidate["metadata"]),
        })
    _put_vectors(index_arn, vectors)
    return len(vectors)


def _get_vectors(index_arn: str, keys: list[str]) -> list[dict[str, Any]]:
    import boto3  # type: ignore

    client = boto3.client("s3vectors", region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
    return list(client.get_vectors(indexArn=index_arn, keys=keys, returnData=True, returnMetadata=True).get("vectors") or [])


def _get_vector_metadata(index_arn: str, keys: list[str]) -> dict[str, dict[str, Any]]:
    """The stored metadata of the vectors that exist among ``keys`` (no vector data), 100 keys a call: how the incremental pass asks "is this one already there"
    without listing the index."""
    import boto3  # type: ignore

    client = boto3.client("s3vectors", region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
    found: dict[str, dict[str, Any]] = {}
    for batch in _batched_scalar(sorted(set(keys)), 100):
        for vector in client.get_vectors(indexArn=index_arn, keys=batch, returnData=False, returnMetadata=True).get("vectors") or []:
            found[str(vector.get("key"))] = dict(vector.get("metadata") or {})
    return found


def _query_reference_vectors(index_arn: str, lineage_id: str, query_data: list[float]) -> list[dict[str, Any]]:
    """Every vector of one Reference (summary, source, passages) as ``{"key", "metadata"}``, by a metadata-filtered query with the Reference's own summary vector
    as the query: no listing of the index. At most 100 come back, far more than a Reference holds (a summary and up to ``max_chunks_per_reference`` passages)."""
    import boto3  # type: ignore

    client = boto3.client("s3vectors", region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
    response = client.query_vectors(indexArn=index_arn, queryVector={"float32": query_data}, topK=100, filter={"referenceLineageId": {"$eq": lineage_id}}, returnMetadata=True)
    return [{"key": vector["key"], "metadata": dict(vector.get("metadata") or {})} for vector in response.get("vectors") or []]


def _put_vectors(index_arn: str, vectors: list[dict[str, Any]]) -> None:
    import boto3  # type: ignore

    client = boto3.client("s3vectors", region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
    client.put_vectors(indexArn=index_arn, vectors=vectors)


def _delete_vectors(index_arn: str, keys: list[str]) -> None:
    import boto3  # type: ignore

    client = boto3.client("s3vectors", region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
    for batch in _batched([{"key": key} for key in keys], 500):
        client.delete_vectors(indexArn=index_arn, keys=[item["key"] for item in batch])


def _batched(items: list[dict[str, Any]], batch_size: int) -> list[list[dict[str, Any]]]:
    return [items[index : index + batch_size] for index in range(0, len(items), batch_size)]


def _batched_scalar(items: list[str], batch_size: int) -> list[list[str]]:
    return [items[index : index + batch_size] for index in range(0, len(items), batch_size)]


def _progress(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _vector_index_from_outputs() -> str:
    try:
        with open("amplify_outputs.json", "r", encoding="utf-8") as handle:
            outputs = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return ""
    custom = outputs.get("custom") if isinstance(outputs, dict) else None
    knowledge_query = custom.get("knowledgeQuery") if isinstance(custom, dict) else None
    index_arn = knowledge_query.get("s3VectorIndexArn") if isinstance(knowledge_query, dict) else None
    return index_arn if isinstance(index_arn, str) else ""
