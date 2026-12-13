"""Steps for features_backend/references/topic-scope-index.feature. Everything is in memory: no network, no AWS, no model."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.reference_citation_stubs import retired_fields  # noqa: E402
from papyrus_content.reference_feed_backfill import backfill_feed_keys  # noqa: E402
from papyrus_content.reference_feed_keys import feed_keys, topic_scope_patch  # noqa: E402
from papyrus_content.topic_scope import read_scope  # noqa: E402

CORPUS = "knowledge-corpus-example-site"
QUARTER = ("2026-04-01", "2026-06-30")


class Backend:
    """A publication's Reference table with its topic scope index, counting every read."""

    def __init__(self):
        self.rows, self.reads, self.written = {}, [], []

    def list_by_index(self, index, key, *, sort_condition=None, **_):
        self.reads.append((index, key))
        if index == "referencesByTopicScopeAndTopicDate":
            low, high = sort_condition["between"]
            rows = [row for row in self.rows.values() if row.get("topicScopeKey") == key and low <= row["topicDate"] <= high]
            return [{name: row[name] for name in ("id", "lineageId", "versionNumber", "contentHash", "topicScopeKey", "topicDate", "sourcePublishedAt") if name in row} for row in rows]
        if index == "newsroomSectionsByEnabledStatus":
            return [{"id": section} for section in ("security", "policy")] if key == "enabled" else []
        if index == "referencesByCurationStatusKey":
            return [dict(row) for row in self.rows.values() if f"{row['corpusId']}#{row['curationStatus']}" == key]
        if index == "referenceAttachmentsByReferenceLineageAndSortKey":
            return []
        raise AssertionError(f"an unexpected read: {index}")

    def list_records(self, model):
        raise AssertionError(f"the {model} table was listed")

    def reference_null_typed_fields(self, index, key, fields):
        return {}   # nothing here is stored as the NULL type

    def get_record(self, model, record_id):
        row = self.rows.get(record_id)
        return dict(row) if row else None

    def update_record(self, model, payload):
        self.written.append(dict(payload))
        self.rows[payload["id"]].update(payload)

    def list_semantic_relations_by_subject_state(self, key):
        return []


def world(context):
    if getattr(context, "scope", None) is None:
        context.scope = type("State", (), {"backend": Backend(), "found": None, "counts": []})()
    return context.scope


def add(context, number, *, day, section=None, status="accepted", indexed=True, state="current"):
    row = {"id": f"reference-r{number}-v1", "lineageId": f"reference-r{number}", "versionNumber": 1, "versionState": state, "corpusId": CORPUS, "curationStatus": status,
           "curationStatusKey": f"{CORPUS}#{status}", "createdAt": "2026-10-28T12:00:00Z", "contentHash": f"hash-{number}"}
    if day:
        row["sourcePublishedAt"] = day
    if section:
        row["curationSectionId"] = section
    keys = feed_keys(row)
    row.update({name: value for name, value in keys.items() if indexed or name not in ("topicScopeKey", "topicDate")})
    world(context).backend.rows[row["id"]] = row
    return row


def count(context):
    return len(world(context).backend.rows)


@given("accepted References in Security dated across two years")
def step_security(context):
    for day in ("2025-05-10", "2025-12-31", "2026-03-31", "2026-04-01", "2026-05-15", "2026-06-30T23:59:59Z", "2026-07-01"):
        add(context, count(context), day=day, section="security")


@given("accepted References in Policy and in no Section dated in the same quarter")
def step_policy(context):
    add(context, count(context), day="2026-04-20", section="policy")
    add(context, count(context), day="2026-05-20")


@when("Security is read for one quarter")
def step_read_security(context):
    state = world(context)
    state.backend.reads.clear()
    state.found = read_scope(state.backend, site="example-site", section_id="security", from_day=QUARTER[0], to_day=QUARTER[1])


@when("the publication is read for the same quarter")
def step_read_publication(context):
    state = world(context)
    state.backend.reads.clear()
    state.found = read_scope(state.backend, site="example-site", from_day=QUARTER[0], to_day=QUARTER[1])


@then("only that quarter's References are returned")
def step_only_quarter(context):
    days = [row["topicDate"] for row in world(context).found]
    assert days == ["2026-04-01", "2026-05-15", "2026-06-30T23:59:59Z"], days   # both ends are in, and a time on the last day is in


@then("References from every Section and from no Section are returned")
def step_every_section(context):
    sections = {row["topicScopeKey"] for row in world(context).found}
    assert sections == {f"{CORPUS}#security", f"{CORPUS}#policy", f"{CORPUS}#none"}, sections


@then("the Reference table is not listed")
def step_not_listed(context):
    assert all(index == "newsroomSectionsByEnabledStatus" or index == "referencesByTopicScopeAndTopicDate" for index, _ in world(context).backend.reads), world(context).backend.reads


@then("the reads are index queries only, one for each partition asked for")
def step_index_only(context):
    reads = world(context).backend.reads
    assert reads == [("referencesByTopicScopeAndTopicDate", f"{CORPUS}#security")], reads


@given("a pending Reference, a rejected one and an archived one")
def step_unwanted(context):
    add(context, 1, day="2026-04-10", section="security", status="pending")
    add(context, 2, day="2026-04-10", section="security", status="rejected")
    add(context, 3, day="2026-04-10", section="security", status="archived")


@then("none of them has the key")
def step_no_key(context):
    assert not any("topicScopeKey" in row for row in world(context).backend.rows.values()), world(context).backend.rows


@given("an accepted Reference with no source date")
def step_no_date(context):
    add(context, 1, day=None, section="security")


@then("it is read on its arrival date")
def step_no_date_then(context):
    state = world(context)
    (found,) = read_scope(state.backend, site="example-site", from_day="2026-10-28", to_day="2026-10-28")
    assert found["topicDate"] == "2026-10-28T12:00:00.000Z" and found["topicScopeKey"] == f"{CORPUS}#security", found
    assert read_scope(state.backend, site="example-site", from_day="1900-01-01", to_day="2026-10-27") == []


@when("an accepted Reference moves from Security to Policy")
def step_moves(context):
    state = world(context)
    row = next(row for row in state.backend.rows.values() if row["sourcePublishedAt"] == "2026-05-15")
    state.moved = row["id"]
    state.backend.update_record("Reference", {"id": row["id"], "curationSectionId": "policy", **topic_scope_patch(row, curationSectionId="policy")})


@then("it is read under Policy and no longer under Security")
def step_moved_then(context):
    state = world(context)
    under = lambda section: [row["id"] for row in read_scope(state.backend, site="example-site", section_id=section, from_day=QUARTER[0], to_day=QUARTER[1])]   # noqa: E731
    assert state.moved in under("policy") and state.moved not in under("security")


@when("an accepted Reference is archived")
def step_archived(context):
    state = world(context)
    row = next(row for row in state.backend.rows.values() if row["sourcePublishedAt"] == "2026-05-15")
    state.moved = row["id"]
    state.backend.update_record("Reference", retired_fields(row, now="2026-12-12T00:00:00Z") | {"id": row["id"]})


@then("it is no longer read under Security")
def step_archived_then(context):
    state = world(context)
    assert state.moved not in [row["id"] for row in read_scope(state.backend, site="example-site", section_id="security", from_day=QUARTER[0], to_day=QUARTER[1])]


@given("accepted References written before the index existed")
def step_before(context):
    for day in ("2026-04-01", "2026-05-15"):
        row = add(context, count(context), day=day, section="security", indexed=False)
        for name in ("feedStateKey", "feedArrivalAt", "predictionSortKey"):
            assert name in row


@when("the backfill runs twice")
def step_backfill(context):
    state = world(context)
    state.runs = []
    for _ in range(2):
        state.backend.written.clear()
        counts = backfill_feed_keys(state.backend, corpus_id=CORPUS)
        state.runs.append((counts, list(state.backend.written)))


@then("the first run sets their keys and the second writes nothing")
def step_backfill_then(context):
    (first, first_writes), (second, second_writes) = world(context).runs
    assert first["written"] == 2 and {write["topicScopeKey"] for write in first_writes} == {f"{CORPUS}#security"}, first_writes
    assert second["written"] == 0 and second_writes == [], second_writes
