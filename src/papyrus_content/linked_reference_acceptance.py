"""A Reference that a person linked to something is accepted (Ryan, 2026-12-05).

Linking a Reference to a Story (as a source, a citation or a "see also"), tagging it with a concept, or linking it to another Reference is an editor using
it, so a pending Reference that gets such a link is accepted on the spot. Nobody has to visit the References queue to approve a source they already cite.

A link counts only when it is a confirmed edge (``relationState`` ``current``) of one of ``ASSOCIATION_PREDICATES``, written by no classifier, whose
other end is a Story, an Assignment, a concept or another Reference. Machine bookkeeping is never a link: a Cyclotron decision, a quality rating, an
identifier, an extracted mention, a summary, or a suggested link nobody confirmed. A link an agent made for the newsroom (provenance ``derived``)
counts, because agents act for the editors.

The acceptance is the same record an automatic accept leaves (``auto_accept.accept_reference_automatically``): ``curationStatusUpdatedBy`` is
``auto:linked`` and the vote's actor kind is ``rule``, so the Cyclotron never learns from it as an editor's label, and an editor can still Reject it.
A Reference already accepted, rejected or archived is left alone, and so is one an editor deliberately reopened.

Every write path reaches this through the SemanticRelation table's stream (amplify/functions/linked-reference-acceptance), so the console, the CLI,
MCP tools and imports all behave the same. ``papyrus references accept-linked`` applies the same rule to References linked before the rule existed.
"""
from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .auto_accept import accept_reference_automatically
from .reference_vote import LINKED_ACTOR
from .reference_vote import RULE

ASSOCIATION_PREDICATES = frozenset({"uses_evidence", "cites", "see_also", "tagged_with", "related_to", "supports", "contradicts", "derived_from"})
REFERENCE_KIND = "reference"
LINKING_COUNTERPART_KINDS = frozenset({"item", "assignment", "semanticNode", REFERENCE_KIND})
MACHINE_PROVENANCES = frozenset({"suggested"})
ACTOR_LABEL = "Linked Reference (automatic)"


@dataclass(frozen=True)
class ReferenceAssociation:
    reference_lineage_id: str
    counterpart_kind: str
    counterpart_lineage_id: str
    predicate: str
    relation_id: str


def _metadata_of(relation: Mapping[str, Any]) -> dict[str, Any]:
    metadata = relation.get("metadata")
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata or "{}")
        except json.JSONDecodeError:
            return {}
    return dict(metadata) if isinstance(metadata, Mapping) else {}


def _written_by_a_machine(relation: Mapping[str, Any]) -> bool:
    if str(relation.get("classifierId") or "").strip():
        return True
    metadata = _metadata_of(relation)
    return str(metadata.get("provenance") or "").strip() in MACHINE_PROVENANCES


def associations_of_relation(relation: Mapping[str, Any] | None) -> list[ReferenceAssociation]:
    """The References this edge links to something a person cares about, or nothing when the edge is not such a link."""
    if not relation or relation.get("relationState") != "current":
        return []
    predicate = str(relation.get("predicate") or relation.get("relationTypeKey") or "").strip()
    if predicate not in ASSOCIATION_PREDICATES or _written_by_a_machine(relation):
        return []
    subject_kind, object_kind = str(relation.get("subjectKind") or ""), str(relation.get("objectKind") or "")
    subject_lineage_id = str(relation.get("subjectLineageId") or relation.get("subjectId") or "")
    object_lineage_id = str(relation.get("objectLineageId") or relation.get("objectId") or "")
    relation_id = str(relation.get("id") or "")
    associations: list[ReferenceAssociation] = []
    if subject_kind == REFERENCE_KIND and object_kind in LINKING_COUNTERPART_KINDS and subject_lineage_id:
        associations.append(ReferenceAssociation(subject_lineage_id, object_kind, object_lineage_id, predicate, relation_id))
    if object_kind == REFERENCE_KIND and subject_kind in LINKING_COUNTERPART_KINDS and object_lineage_id:
        associations.append(ReferenceAssociation(object_lineage_id, subject_kind, subject_lineage_id, predicate, relation_id))
    return associations


def acceptance_reason(association: ReferenceAssociation) -> str:
    counterpart_name = {"item": "Story", "assignment": "Assignment", "semanticNode": "concept", REFERENCE_KIND: "Reference"}.get(
        association.counterpart_kind, association.counterpart_kind)
    return f"Accepted because it is linked to {counterpart_name} {association.counterpart_lineage_id} ({association.predicate})."


def first_association_of_each_reference(associations: Iterable[ReferenceAssociation]) -> list[ReferenceAssociation]:
    first_association_by_lineage: dict[str, ReferenceAssociation] = {}
    for association in associations:
        first_association_by_lineage.setdefault(association.reference_lineage_id, association)
    return list(first_association_by_lineage.values())


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"


def current_reference_of_lineage(client: Any, reference_lineage_id: str) -> dict[str, Any] | None:
    from .story_reporting import current_reference

    return current_reference(client, reference_lineage_id)


def accept_linked_references(client: Any, associations: Iterable[ReferenceAssociation], *, now: str | None = None,
                             dry_run: bool = False) -> dict[str, Any]:
    """Accept each pending Reference among ``associations`` once. Counts, and the References accepted (or that would be, with ``dry_run``)."""
    stamp = now or _now()
    first_association_by_lineage = {association.reference_lineage_id: association for association in first_association_of_each_reference(associations)}
    accepted_count_by_corpus: dict[str, int] = defaultdict(int)
    accepted: list[dict[str, Any]] = []
    totals = {"linkedReferences": len(first_association_by_lineage), "accepted": 0, "notPending": 0, "missing": 0}
    for reference_lineage_id, association in first_association_by_lineage.items():
        reference = current_reference_of_lineage(client, reference_lineage_id)
        if reference is None:
            totals["missing"] += 1
            continue
        if reference.get("versionState") != "current" or reference.get("curationStatus") != "pending":
            totals["notPending"] += 1
            continue
        reason = acceptance_reason(association)
        if not dry_run and not accept_reference_automatically(
                client, reference, reason=reason, evidence={"relationId": association.relation_id}, now=stamp,
                actor=LINKED_ACTOR, actor_kind=RULE):
            totals["notPending"] += 1
            continue
        totals["accepted"] += 1
        accepted_count_by_corpus[str(reference.get("corpusId") or "")] += 1
        accepted.append({"referenceId": reference["id"], "lineageId": reference_lineage_id, "title": reference.get("title"), "reason": reason})
    if not dry_run:
        _record_summary_deltas(client, accepted_count_by_corpus)
    return {**totals, "dryRun": dry_run, "references": accepted}


def _record_summary_deltas(client: Any, accepted_count_by_corpus: Mapping[str, int]) -> None:
    from .auto_accept import record_summary_after_accepts

    for corpus_id, accepted_count in accepted_count_by_corpus.items():
        if corpus_id and accepted_count:
            record_summary_after_accepts(client, corpus_id, accepted_count, reason="Linked References accepted.")


def handle_relation_changes(events: list[dict[str, Any]], client: Any, *, now: str | None = None) -> dict[str, Any]:
    """``events`` are ``{"event": INSERT|MODIFY|REMOVE, "old": row|None, "new": row|None}`` from the SemanticRelation stream.

    Only an edge that has just become a link counts (a new one, or one that was not a link before this change), so the consumer's own writes and
    unrelated edits to an existing edge cost one comparison."""
    associations: list[ReferenceAssociation] = []
    for event in events:
        if event.get("event") == "REMOVE":
            continue
        already_linked = {association.reference_lineage_id for association in associations_of_relation(event.get("old"))}
        associations.extend(association for association in associations_of_relation(event.get("new"))
                            if association.reference_lineage_id not in already_linked)
    if not associations:
        return {"linkedReferences": 0, "accepted": 0, "notPending": 0, "missing": 0, "dryRun": False, "references": []}
    return accept_linked_references(client, associations, now=now)


def associations_of_pending_references(client: Any, corpus_id: str) -> tuple[list[dict[str, Any]], list[ReferenceAssociation]]:
    """Every current pending Reference of the corpus, and the links (either direction) that make any of them linked."""
    from .auto_accept import current_references
    from .batched_reads import current_relation_key

    pending_references = current_references(client, corpus_id, "pending")
    state_keys = [key for reference in pending_references if (key := current_relation_key(reference))]
    relations_by_key: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for index_name in ("semanticRelationsBySubjectState", "semanticRelationsByObjectState"):
        for key, rows in client.index_many(index_name, state_keys).items():
            relations_by_key[key].extend(rows)
    pending_lineage_ids = {str(reference.get("lineageId")) for reference in pending_references}
    associations = [association for rows in relations_by_key.values() for relation in rows
                    for association in associations_of_relation(relation) if association.reference_lineage_id in pending_lineage_ids]
    return pending_references, associations


def accept_linked_references_in_corpus(client: Any, corpus_id: str, *, dry_run: bool, now: str | None = None) -> dict[str, Any]:
    pending_references, associations = associations_of_pending_references(client, corpus_id)
    result = accept_linked_references(client, associations, now=now, dry_run=dry_run)
    return {"corpusId": corpus_id, "pending": len(pending_references), **result}
