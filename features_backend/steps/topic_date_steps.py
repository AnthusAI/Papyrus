"""Steps for features_backend/references/topic-date.feature. Everything is in memory: no network, no AWS, no model."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.reference_feed_backfill import backfill_feed_keys  # noqa: E402
from papyrus_content.reference_feed_keys import feed_keys, topic_date, topic_date_basis, topic_scope_patch  # noqa: E402
from papyrus_content.records import _feed_keys_for_new_version  # noqa: E402

CORPUS = "knowledge-corpus-example-site"


class Backend:
    """A publication's Reference table in memory, recording every write."""

    def __init__(self):
        self.rows, self.written = {}, []

    def list_by_index(self, index, key, **_):
        if index == "referencesByCurationStatusKey":
            return [dict(row) for row in self.rows.values() if f"{row['corpusId']}#{row['curationStatus']}" == key]
        if index == "referenceAttachmentsByReferenceLineageAndSortKey":
            return []
        raise AssertionError(f"an unexpected read: {index}")

    def reference_null_typed_fields(self, index, key, fields):
        return {}

    def update_record(self, model, payload):
        self.written.append(dict(payload))
        self.rows[payload["id"]].update(payload)

    def list_semantic_relations_by_subject_state(self, key):
        return []


def state(context):
    if getattr(context, "topic_date", None) is None:
        context.topic_date = type("State", (), {"backend": Backend(), "row": None, "patch": None, "runs": []})()
    return context.topic_date


def reference(number=1, **fields):
    return {"id": f"reference-r{number}-v1", "lineageId": f"reference-r{number}", "versionNumber": 1, "versionState": "current", "corpusId": CORPUS,
            "curationStatus": "accepted", "curationStatusKey": f"{CORPUS}#accepted", **fields}


def held(row):
    return {**row, **{name: value for name, value in feed_keys(row).items() if name in ("topicScopeKey", "topicDate")}}


@given('an accepted Reference published on "{day}"')
def step_published(context, day):
    state(context).row = reference(sourcePublishedAt=day, createdAt="2026-10-28T12:00:00Z")


@given('an accepted Reference with no source date that arrived on "{arrival}"')
def step_undated(context, arrival):
    state(context).row = reference(feedArrivalAt=arrival, createdAt=arrival)


@given('an accepted Reference whose source date is "{text}" that arrived on "{arrival}"')
def step_prose_date(context, text, arrival):
    state(context).row = reference(sourcePublishedAt=text, feedArrivalAt=arrival, createdAt=arrival)


@given('an undated accepted Reference created on "{created}" that arrived on "{arrival}"')
def step_arrived_and_created(context, created, arrival):
    state(context).row = reference(feedArrivalAt=arrival, createdAt=created)


@given('a pending Reference with no source date that arrived on "{arrival}"')
def step_pending(context, arrival):
    state(context).row = reference(curationStatus="pending", curationStatusKey=f"{CORPUS}#pending", feedArrivalAt=arrival, createdAt=arrival)


@given('an accepted Reference published on "{day}" that holds its key and topic date')
def step_holds(context, day):
    state(context).row = held(reference(sourcePublishedAt=day, createdAt="2026-10-28T12:00:00Z"))


@given('an accepted Reference with no source date that arrived on "{arrival}" and holds its key and topic date')
def step_undated_holds(context, arrival):
    state(context).row = held(reference(feedArrivalAt=arrival, createdAt=arrival))


@given('a new accepted Reference with no source date that arrived on "{arrival}"')
def step_new(context, arrival):
    state(context).row = reference(createdAt=arrival)


@then('its topic date is "{expected}" and it is placed by its {basis} date')
def step_topic_date(context, expected, basis):
    row = state(context).row
    assert topic_date(row) == expected, topic_date(row)
    assert topic_date_basis(row) == basis, topic_date_basis(row)


@when("the topic date Reference is accepted")
def step_accepted(context):
    s = state(context)
    s.patch = topic_scope_patch(s.row, curationStatus="accepted")


@when("the topic date Reference is rejected")
def step_rejected(context):
    s = state(context)
    s.patch = topic_scope_patch(s.row, curationStatus="rejected")


@when("the topic date Reference moves to the Policy Section")
def step_moves(context):
    s = state(context)
    s.patch = topic_scope_patch(s.row, curationSectionId="policy")


@then('its patch sets the key and the topic date "{expected}"')
def step_sets(context, expected):
    assert state(context).patch == {"topicScopeKey": f"{CORPUS}#none", "topicDate": expected}, state(context).patch


@then("its patch clears the key and the topic date")
def step_clears(context):
    assert state(context).patch == {"topicScopeKey": None, "topicDate": None}, state(context).patch


@then('its patch moves the key to Policy and keeps the topic date "{expected}"')
def step_moved(context, expected):
    assert state(context).patch == {"topicScopeKey": f"{CORPUS}#policy", "topicDate": expected}, state(context).patch


@when("a new version of the topic date Reference is written later")
def step_new_version(context):
    s = state(context)
    next_reference = {"id": "reference-r1-v2", "lineageId": "reference-r1", "versionNumber": 2, "versionState": "current", "corpusId": CORPUS,
                      "curationStatus": "accepted", "createdAt": "2026-11-20T00:00:00Z"}
    s.new_version = _feed_keys_for_new_version(next_reference, s.row | {"feedArrivalAt": s.row["feedArrivalAt"]})


@then('the new version has the same topic date "{expected}"')
def step_same(context, expected):
    assert state(context).new_version["topicDate"] == expected, state(context).new_version


@then('its feed keys include the topic scope key and the topic date "{expected}"')
def step_feed_keys(context, expected):
    keys = feed_keys(state(context).row)
    assert keys["topicScopeKey"] == f"{CORPUS}#none" and keys["topicDate"] == expected, keys


def add_unkeyed(context, number, **fields):
    row = reference(number, **{"createdAt": "2026-10-28T12:00:00Z", **fields})
    keys = feed_keys(row)
    row.update({name: value for name, value in keys.items() if name not in ("topicScopeKey", "topicDate")})   # written before the topic date existed
    state(context).backend.rows[row["id"]] = row
    return row


@given("accepted References written before the topic date existed, two dated and one with no source date")
def step_before(context):
    add_unkeyed(context, 1, sourcePublishedAt="2026-03-14")
    add_unkeyed(context, 2, sourcePublishedAt="2026-04-20T10:00:00Z")
    add_unkeyed(context, 3)


def run_backfill(context, times):
    s = state(context)
    s.runs = []
    for _ in range(times):
        s.backend.written.clear()
        s.runs.append((backfill_feed_keys(s.backend, corpus_id=CORPUS), list(s.backend.written)))


@when("the topic date backfill runs twice")
def step_twice(context):
    run_backfill(context, 2)


@when("the topic date backfill runs once")
def step_once(context):
    run_backfill(context, 1)


@then("the first run sets the key and topic date on all three and counts one placed by arrival")
def step_first(context):
    (counts, writes), _ = state(context).runs
    assert counts["written"] == 3 and counts["topicDatesChanged"] == 3 and counts["topicDatesFromArrival"] == 1, counts
    assert all(write["topicScopeKey"] == f"{CORPUS}#none" and write["topicDate"] for write in writes), writes


@then("the second topic date run writes nothing")
def step_second(context):
    _, (counts, writes) = state(context).runs
    assert counts["written"] == 0 and writes == [], (counts, writes)


@given('an accepted Reference placed by its arrival date whose source date is then repaired to "{day}"')
def step_repaired(context, day):
    row = add_unkeyed(context, 1, feedArrivalAt="2026-04-02T09:15:00.000Z", createdAt="2026-04-02T09:15:00.000Z")
    row.update(held(row))
    assert row["topicDate"] == "2026-04-02T09:15:00.000Z"
    row["sourcePublishedAt"] = day


@then('its topic date becomes "{day}"')
def step_becomes(context, day):
    s = state(context)
    (counts, writes), = s.runs
    assert counts["topicDatesChanged"] == 1 and writes[0]["topicDate"] == day, (counts, writes)
