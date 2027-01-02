"""Steps for features_backend/references/reference-null-index-keys.feature. Everything is in memory: no network, no AWS, no model."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content.catalog import reference_record  # noqa: E402
from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient  # noqa: E402
from papyrus_content.reference_feed_backfill import backfill_feed_keys  # noqa: E402
from papyrus_content.reference_feed_keys import REFERENCE_INDEX_KEY_FIELDS  # noqa: E402

CORPUS = "knowledge-corpus-example-site"
ROW_ID = "reference-r1-v1"


class RecordingClient(PapyrusGraphQLAuthoringClient):
    """The real client, with the network replaced by a list of the requests it would send."""

    def __init__(self):
        super().__init__("https://example.org/graphql", header_factory=lambda body: {}, tenant_id=None, site_tenant=False)
        self.requests = []

    def graphql(self, query, variables=None):
        self.requests.append(variables)
        return {}


class NullStoringBackend:
    """A Reference table that behaves like DynamoDB with a secondary index on ``sourcePublishedAt``: a row that stores the NULL type there is refused every
    update except the one that removes the attribute. A stored NULL reads back as null, exactly like an absent attribute."""

    def __init__(self):
        self.rows, self.nulls, self.written = {}, {}, []

    def reference_null_typed_fields(self, index, key, fields):
        return {row_id: sorted(names) for row_id, names in self.nulls.items() if names and self.rows[row_id]["curationStatusKey"] == key}

    def list_by_index(self, index, key):
        if index == "referenceAttachmentsByReferenceLineageAndSortKey":
            return []
        assert index == "referencesByCurationStatusKey", index
        return [{**row, **{name: None for name in self.nulls.get(row["id"], ())}} for row in self.rows.values() if row["curationStatusKey"] == key]

    def get_record(self, model, record_id):
        return dict(self.rows[record_id]) if record_id in self.rows else None

    def list_semantic_relations_by_subject_state(self, key):
        return []

    def update_record(self, model, payload):
        row_id, stored_nulls = payload["id"], self.nulls.get(payload["id"], set())
        removed = {name for name in stored_nulls if name in payload and payload[name] is None}
        if stored_nulls - removed and any(value is not None for name, value in payload.items() if name != "id"):
            raise RuntimeError("The update expression attempted to update the secondary index key to unsupported type")
        self.written.append(dict(payload))
        self.nulls[row_id] = stored_nulls - removed
        self.rows[row_id].update({name: value for name, value in payload.items() if value is not None})
        for name, value in payload.items():
            if value is None:
                self.rows[row_id].pop(name, None)


def state(context):
    if getattr(context, "null_keys", None) is None:
        context.null_keys = type("State", (), {"client": RecordingClient(), "backend": NullStoringBackend(), "counts": []})()
    return context.null_keys


@given("a source with no publication date")
def step_source(context):
    state(context).item = {"item_id": "item-1", "title": "A paper", "source_uri": "https://example.org/paper", "media_type": "text/html"}


@when("it is registered as a Reference and created through the backend client")
def step_create(context):
    held = state(context)
    now = "2026-12-12T12:00:00Z"
    record = reference_record(held.item, {"corpusId": CORPUS, "importRunId": "run-1", "now": now, "actor": "test", "tenantId": None})
    held.client.create_record("Reference", record["expected"])


@then("the create request names no sourcePublishedAt")
def step_no_source_date(context):
    (variables,) = state(context).client.requests
    assert "sourcePublishedAt" not in variables["input"], variables["input"]


@then("the create request names no index key attribute with a null value")
def step_no_null_keys(context):
    (variables,) = state(context).client.requests
    nulls = [name for name in REFERENCE_INDEX_KEY_FIELDS if name in variables["input"] and variables["input"][name] is None]
    assert nulls == [], nulls


@given("an accepted Reference whose source date is stored as a NULL and that has no feed keys")
def step_stored_null(context):
    held = state(context)
    held.backend.rows[ROW_ID] = {"id": ROW_ID, "lineageId": "reference-r1", "versionNumber": 1, "versionState": "current", "corpusId": CORPUS,
                                 "curationStatus": "accepted", "curationStatusKey": f"{CORPUS}#accepted", "createdAt": "2026-10-28T12:00:00Z"}
    held.backend.nulls[ROW_ID] = {"sourcePublishedAt"}


def run(context, **kwargs):
    held = state(context)
    held.counts.append(backfill_feed_keys(held.backend, corpus_id=CORPUS, **kwargs))


@when("the feed key backfill runs")
def step_run(context):
    run(context)


@when("the feed key backfill runs again")
def step_run_again(context):
    state(context).backend.written.clear()
    run(context)


@when("the feed key backfill runs as a dry run")
def step_dry(context):
    run(context, dry_run=True)


@then("the source date attribute is gone from the row")
def step_gone(context):
    backend = state(context).backend
    assert "sourcePublishedAt" not in backend.rows[ROW_ID] and not backend.nulls[ROW_ID], (backend.rows[ROW_ID], backend.nulls)


@then("the row has its feed keys")
def step_keys(context):
    row = state(context).backend.rows[ROW_ID]
    assert row["feedStateKey"] == f"{CORPUS}#rated" and row["feedArrivalAt"] and row["predictionSortKey"], row


@then("the run counts one null key removed")
def step_counted(context):
    assert state(context).counts[0]["nullKeysRemoved"] == 1, state(context).counts[0]


@then("the second run wrote nothing and removed no null key")
def step_second(context):
    held = state(context)
    assert held.backend.written == [] and held.counts[1]["nullKeysRemoved"] == 0 and held.counts[1]["written"] == 0, (held.backend.written, held.counts[1])


@then("the dry run counts one null key removed")
def step_dry_count(context):
    assert state(context).counts[0]["nullKeysRemoved"] == 1 and state(context).counts[0]["written"] == 0, state(context).counts[0]


@then("the dry run wrote nothing and left the NULL stored")
def step_dry_nothing(context):
    assert state(context).backend.written == [] and state(context).backend.nulls[ROW_ID] == {"sourcePublishedAt"}

