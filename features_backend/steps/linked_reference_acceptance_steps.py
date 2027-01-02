"""Linked References are accepted (features_backend/references/linked-reference-acceptance.feature). The backend is a fake."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
CONSUMER_HANDLER_PATH = REPO_ROOT / "amplify" / "functions" / "linked-reference-acceptance" / "handler.py"
for entry in (REPO_ROOT / "src",):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.linked_reference_acceptance import accept_linked_references_in_corpus  # noqa: E402

NOW = "2026-12-05T12:00:00Z"
KIND_OF_COUNTERPART = {"Story": "item", "concept": "semanticNode", "Reference": "reference"}


class LinkedReferenceBackend:
    def __init__(self):
        self.references: dict[str, dict] = {}
        self.relations: list[dict] = []
        self.summary_deltas: list[dict] = []

    def get_record(self, model_name, record_id):
        assert model_name == "Reference", model_name
        row = self.references.get(record_id)
        return dict(row) if row else None

    def list_by_index(self, index_name, key, **_):
        if index_name == "referencesByLineageAndVersion":
            return [dict(row) for row in self.references.values() if row["lineageId"] == key]
        assert index_name == "referencesByCurationStatusKey", index_name
        return [dict(row) for row in self.references.values() if f"{row['corpusId']}#{row['curationStatus']}" == key]

    def index_many(self, index_name, keys, **_):
        side = {"semanticRelationsBySubjectState": "subjectStateKey", "semanticRelationsByObjectState": "objectStateKey"}[index_name]
        return {key: [dict(relation) for relation in self.relations if relation[side] == key] for key in keys}

    def update_record(self, model_name, payload):
        assert model_name == "Reference", model_name
        self.references[payload["id"]].update(payload)

    def update_newsroom_summary(self, delta, *, actor_label=None, reason=None):
        self.summary_deltas.append(delta)
        return {}


def relation(predicate, subject_kind, subject_lineage_id, object_kind, object_lineage_id, *, state="current", classifier_id=None, provenance=None):
    return {
        "id": f"relation-{predicate}-{subject_lineage_id}-{object_lineage_id}", "relationState": state, "predicate": predicate,
        "subjectKind": subject_kind, "subjectId": subject_lineage_id, "subjectLineageId": subject_lineage_id,
        "objectKind": object_kind, "objectId": object_lineage_id, "objectLineageId": object_lineage_id,
        "subjectStateKey": f"{subject_kind}#{subject_lineage_id}#{state}", "objectStateKey": f"{object_kind}#{object_lineage_id}#{state}",
        "classifierId": classifier_id, "metadata": json.dumps({"provenance": provenance} if provenance else {}),
    }


def stream_image(row):
    def typed(value):
        if value is None:
            return {"NULL": True}
        return {"S": str(value)}
    return {name: typed(value) for name, value in row.items()}


def linked_reference_consumer():
    import importlib.util

    specification = importlib.util.spec_from_file_location("linked_reference_acceptance_function_handler", CONSUMER_HANDLER_PATH)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def deliver(context, row):
    linked_reference_consumer().handler({"Records": [{"eventName": "INSERT", "dynamodb": {"SequenceNumber": "1", "NewImage": stream_image(row)}}]}, client=context.backend)


def backend_of(context):
    if not hasattr(context, "backend"):
        context.backend = LinkedReferenceBackend()
    return context.backend


@given('the newsroom holds a pending Reference "{reference_id}" in corpus "{corpus_id}"')
def step_pending_reference(context, reference_id, corpus_id):
    backend_of(context).references[reference_id] = {
        "id": reference_id, "lineageId": reference_id, "versionNumber": 1, "versionState": "current", "corpusId": corpus_id,
        "curationStatus": "pending", "curationStatusKey": f"{corpus_id}#pending", "title": f"Title of {reference_id}"}


@given('"{reference_id}" was rejected earlier by an editor')
def step_rejected(context, reference_id):
    row = backend_of(context).references[reference_id]
    row.update({"curationStatus": "rejected", "curationStatusKey": f"{row['corpusId']}#rejected", "curationStatusUpdatedBy": "user:editor"})


@given('Story "{story_id}" already uses the source "{reference_id}"')
def step_existing_citation(context, story_id, reference_id):
    backend_of(context).relations.append(relation("uses_evidence", "item", story_id, "reference", reference_id))


@when('the relation stream delivers a new current "{predicate}" link from Story "{story_id}" to "{reference_id}"')
def step_story_link(context, predicate, story_id, reference_id):
    deliver(context, relation(predicate, "item", story_id, "reference", reference_id))


@when('the relation stream delivers a new current "{predicate}" link from "{reference_id}" to {counterpart_name} "{counterpart_id}" written by classifier "{classifier_id}"')
def step_classifier_link(context, predicate, reference_id, counterpart_name, counterpart_id, classifier_id):
    deliver(context, relation(predicate, "reference", reference_id, KIND_OF_COUNTERPART[counterpart_name], counterpart_id, classifier_id=classifier_id))


@when('the relation stream delivers a new current "{predicate}" link from "{reference_id}" to {counterpart_name} "{counterpart_id}"')
def step_reference_link(context, predicate, reference_id, counterpart_name, counterpart_id):
    deliver(context, relation(predicate, "reference", reference_id, KIND_OF_COUNTERPART[counterpart_name], counterpart_id))


@when('the relation stream delivers a new suggested "{predicate}" link from "{reference_id}" to {counterpart_name} "{counterpart_id}"')
def step_suggested_link(context, predicate, reference_id, counterpart_name, counterpart_id):
    deliver(context, relation(predicate, "reference", reference_id, KIND_OF_COUNTERPART[counterpart_name], counterpart_id,
                              state="suggested", provenance="suggested"))


@when('the linked-reference backfill runs for corpus "{corpus_id}"')
def step_backfill(context, corpus_id):
    context.backfill = accept_linked_references_in_corpus(backend_of(context), corpus_id, dry_run=False, now=NOW)


@when('the linked-reference backfill runs for corpus "{corpus_id}" as a dry run')
def step_backfill_dry_run(context, corpus_id):
    context.backfill = accept_linked_references_in_corpus(backend_of(context), corpus_id, dry_run=True, now=NOW)


@then('"{reference_id}" now stands accepted by "{actor}" with a rule vote')
def step_accepted(context, reference_id, actor):
    row = context.backend.references[reference_id]
    assert row["curationStatus"] == "accepted", row
    assert row["curationStatusKey"] == f"{row['corpusId']}#accepted", row
    assert row["curationStatusUpdatedBy"] == actor, row
    assert row["curationActorKind"] == "rule", row


@then('the acceptance reason says it is linked to Story "{story_id}" by "{predicate}"')
def step_reason(context, story_id, predicate):
    reason = context.backend.references["ref-a"]["curationStatusReason"]
    assert f"Story {story_id}" in reason and predicate in reason, reason


@then('the linked acceptance moves the newsroom summary by {count:d} Reference of "{corpus_id}" from pending to accepted')
def step_summary(context, count, corpus_id):
    assert context.backend.summary_deltas == [{
        "source": "incremental", "referenceStatusDeltas": {"pending": -count, "accepted": count},
        "facetDeltas": {"references": {"statusByCorpus": {corpus_id: {"pending": -count, "accepted": count}}}}}], context.backend.summary_deltas


@then('"{reference_id}" still stands {status}')
def step_stays(context, reference_id, status):
    row = context.backend.references[reference_id]
    assert row["curationStatus"] == status, row
    assert "curationActorKind" not in row or row.get("curationStatusUpdatedBy") != "auto:linked", row


@then('the linked-reference backfill reports {pending:d} pending, {linked:d} linked and {accepted:d} accepted')
def step_backfill_counts(context, pending, linked, accepted):
    result = context.backfill
    assert (result["pending"], result["linkedReferences"], result["accepted"]) == (pending, linked, accepted), result
