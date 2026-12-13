"""Steps for features_backend/references/topic-scope-dry-run.feature. Everything is in memory: no network, no AWS, no model."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import topic_sample  # noqa: E402
from papyrus_content.reference_feed_keys import feed_keys  # noqa: E402
from papyrus_content.topic_dry_run import dry_run, vector_key  # noqa: E402

CORPUS = "knowledge-corpus-example-site"
QUARTER = ("2026-04-01", "2026-06-30")


class Backend:
    """The Reference table's topic scope index and the sections index in memory; any other read fails the scenario."""

    def __init__(self):
        self.rows, self.reads = {}, []

    def list_by_index(self, index, key, *, sort_condition=None, **_):
        self.reads.append(("index", index))
        if index == "newsroomSectionsByEnabledStatus":
            return [{"id": "security"}, {"id": "policy"}] if key == "enabled" else []
        assert index == "referencesByTopicScopeAndTopicDate", index
        low, high = sort_condition["between"]
        return [{name: row[name] for name in ("id", "lineageId", "versionNumber", "contentHash", "topicScopeKey", "topicDate", "sourcePublishedAt") if name in row}
                for row in self.rows.values() if row.get("topicScopeKey") == key and low <= row["topicDate"] <= high]

    def list_records(self, model):
        raise AssertionError(f"the {model} table was listed")


def world(context):
    if getattr(context, "dry", None) is None:
        context.dry = type("State", (), {"backend": Backend(), "vectors": {}, "vector_reads": [], "answer": None, "answers": [], "saved": None, "count": 0})()
    return context.dry


def add(context, *, day, section, vector=True, metadata=None, arrived=None):
    state = world(context)
    number = state.count
    state.count += 1
    row = {"id": f"reference-r{number}-v1", "lineageId": f"reference-r{number}", "versionNumber": 1, "versionState": "current", "corpusId": CORPUS, "curationStatus": "accepted",
           "curationSectionId": section, "contentHash": f"hash-{number}", **({"sourcePublishedAt": day} if day else {"feedArrivalAt": arrived, "createdAt": arrived})}
    row.update(feed_keys(row))
    state.backend.rows[row["id"]] = row
    if vector:
        # What the vector writer stores for a Reference with no extracted text: summary text from a curation attachment and no summary Message id.
        state.vectors[vector_key(row["lineageId"])] = metadata if metadata is not None else {"vectorKind": "reference_summary", "summarySource": "curation", "summary": f"Summary {number}."}
    return row


def read_vectors(context):
    state = world(context)

    def read(keys):
        state.vector_reads.append(list(keys))
        return {key: state.vectors[key] for key in keys if key in state.vectors}
    return read


def ask(context, *, section=None, first=QUARTER[0], last=QUARTER[1], period="quarter", sample=2000, seed="seed"):
    state = world(context)
    state.backend.reads.clear()
    state.vector_reads.clear()
    state.answer, state.saved = dry_run(state.backend, site="example-site", corpus_id=CORPUS, section_id=section, first=first, last=last, period=period, sample=sample, seed=seed,
                                        read_vectors=read_vectors(context))
    state.answers.append(state.answer)
    return state.answer


@given("ready References in Security and in Policy dated this quarter")
def step_two_sections(context):
    for day in ("2026-04-02", "2026-05-10", "2026-06-20"):
        add(context, day=day, section="security")
    for day in ("2026-04-03", "2026-05-11"):
        add(context, day=day, section="policy")


@given("ready References in Security dated across two years")
def step_two_years(context):
    for day in ("2025-05-10", "2026-02-28", "2026-03-01", "2026-04-15", "2026-05-31", "2026-06-01", "2027-01-05"):
        add(context, day=day, section="security")


@given("an accepted Reference in Security with no vector")
def step_no_vector(context):
    add(context, day="2026-05-12", section="security", vector=False)


@given("an accepted Reference in Security whose summary vector carries no summary text")
def step_no_text(context):
    add(context, day="2026-05-13", section="security", metadata={"vectorKind": "reference_summary", "summarySource": "curation", "summary": "  "})


@then('the answer counts it under "no text" and does not sample it')
def step_counts_no_text(context):
    answer = world(context).answer
    assert answer["leftOut"] == {"no text": 1} and answer["ready"] == 5 and answer["inScope"] == 6, answer


@then("the Reference whose summary came from curation, with no summary Message id, is counted ready")
def step_curation_ready(context):
    answer = world(context).answer
    assert answer["ready"] == answer["inScope"] and answer["ready"] > 0 and not answer["leftOut"], answer


@given("{count:d} ready References in scope")
def step_scope(context, count):
    for number in range(count):
        add(context, day=f"2026-04-{number % 28 + 1:02d}", section="security")


@given("6,000 ready References in scope, 60 on a quiet day and 600 on a busy day")
def step_big(context):
    layout = {"2026-04-01": 60, "2026-04-02": 600, "2026-04-03": 3000, "2026-04-04": 2340}
    for day, count in layout.items():
        for _ in range(count):
            add(context, day=day, section="security")


@given("a Section with twelve ready References this week")
def step_thin(context):
    for number in range(12):
        add(context, day=f"2026-12-{6 + number % 7:02d}", section="security")
    for number in range(5):
        add(context, day=f"2026-12-{6 + number:02d}", section="policy")
    add(context, day="2026-10-01", section="security")


@when('an editor asks "topics model --section security --period quarter --dry-run"')
def step_ask_security(context):
    ask(context, section="security")


@when("the same is asked with no Section")
def step_ask_all(context):
    ask(context)


@when('an editor asks with "--from 2026-03-01 --to 2026-05-31"')
def step_ask_custom(context):
    ask(context, section="security", first="2026-03-01", last="2026-05-31", period="custom")


@when("a sample of 2,000 is asked for")
def step_ask_2000(context):
    ask(context, section="security", first="2026-04-01", last="2026-04-30", period="month")


@when("a sample of 2,000 is asked for twice with an unchanged scope")
def step_ask_twice(context):
    ask(context, section="security", first="2026-04-01", last="2026-04-30", period="month")
    ask(context, section="security", first="2026-04-01", last="2026-04-30", period="month")


@when("a sample of 2,000 is asked for and saved")
def step_ask_saved(context):
    ask(context, section="security", first="2026-04-01", last="2026-04-30", period="month")


@when("a sampled Reference is revised and an older article is imported")
def step_change(context):
    state = world(context)
    revised = next(iter(state.backend.rows.values()))
    state.backend.rows[revised["id"]] = {**revised, "id": revised["id"].replace("-v1", "-v2"), "versionNumber": 2}
    add(context, day="2026-04-01", section="security")
    state.imported = f"reference-r{state.count - 1}-v1"


@when("a week of that Section is asked for")
def step_ask_week(context):
    ask(context, section="security", first="2026-12-06", last="2026-12-12", period="week")


@then("the counts cover Security's References only")
def step_security_only(context):
    answer = world(context).answer
    assert answer["inScope"] == 3 and answer["ready"] == 3 and answer["sectionId"] == "security", answer


@then("the counts cover both Sections")
def step_both(context):
    answer = world(context).answer
    assert answer["inScope"] == 5 and answer["ready"] == 5 and answer["scope"] == "the whole publication", answer


@then("no fit starts and no model is called")
def step_no_fit(context):
    answer = world(context).answer
    assert answer["dryRun"] is True and "sampled" in answer   # the answer is counts; there is no model anywhere in the path and no write


@then("only References placed in that range are counted")
def step_range(context):
    state = world(context)
    assert [day["day"] for day in state.answer["perDay"]] == ["2026-03-01", "2026-04-15", "2026-05-31"], state.answer["perDay"]


@then('the answer counts it under "no vector" and does not sample it')
def step_counts_no_vector(context):
    answer = world(context).answer
    assert answer["leftOut"] == {"no vector": 1} and answer["ready"] == 5 and answer["inScope"] == 6, answer


@then("the answer says stale vectors and missing text are checked when the fit reads the sampled summaries")
def step_checked_later(context):
    assert "found when the fit reads the sampled summaries" in world(context).answer["note"]


@when("a sample of {sample:d} is asked for")
def _unused(context, sample):   # pragma: no cover - the literal step above takes precedence
    ask(context, section="security", first="2026-04-01", last="2026-04-30", period="month", sample=sample)


@then("all 800 are taken and the fraction is 1")
def step_whole(context):
    answer = world(context).answer
    assert answer["sampled"] == 800 and answer["fraction"] == 1.0, answer


@then("the quiet day gives 20 and the busy day gives 200")
def step_quiet_busy(context):
    per_day = {entry["day"]: entry for entry in world(context).answer["perDay"]}
    assert (per_day["2026-04-01"]["sampled"], per_day["2026-04-02"]["sampled"]) == (20, 200), per_day


@then("the sample is exactly 2,000")
def step_exact(context):
    answer = world(context).answer
    assert answer["sampled"] == 2000 and abs(answer["fraction"] - 1 / 3) < 1e-6, answer
    assert "of the 2000 sampled" in answer["counts"] and "6000 ready" in answer["counts"], answer["counts"]


@then("the same Reference versions are taken")
def step_same(context):
    first, second = [a for a in world(context).answers[-2:]]
    assert first["perDay"] == second["perDay"] and first["seed"] == second["seed"]
    # the saved sample of each run is the same list of versions
    state = world(context)
    again, saved_again = dry_run(state.backend, site="example-site", corpus_id=CORPUS, section_id="security", first="2026-04-01", last="2026-04-30", period="month", sample=2000, seed=first["seed"],
                                 read_vectors=read_vectors(context))
    assert topic_sample.replay(saved_again) == topic_sample.replay(state.saved)


@then("replaying the saved sample returns the original versions")
def step_replay(context):
    state = world(context)
    ids = topic_sample.replay(state.saved)
    assert len(ids) == 2000 and all(identifier.endswith("-v1") for identifier in ids)


@then("the later import is not in it")
def step_import_not_in(context):
    state = world(context)
    assert state.imported not in topic_sample.replay(state.saved)


@then("the answer gives the count of twelve")
def step_twelve(context):
    answer = world(context).answer
    assert answer["ready"] == 12 and answer["sampled"] == 12 and answer["fraction"] == 1.0, answer


@then("no Reference from another Section or period is added")
def step_not_added(context):
    answer = world(context).answer
    assert answer["inScope"] == 12 and {entry["day"][:7] for entry in answer["perDay"]} == {"2026-12"}, answer


@then("the reads are scope index queries and vector metadata reads, no table listing and no Reference text")
def step_reads(context):
    state = world(context)
    assert {kind for kind, _ in state.backend.reads} == {"index"} and {name for _, name in state.backend.reads} == {"referencesByTopicScopeAndTopicDate"}, state.backend.reads
    assert state.vector_reads and all(len(batch) <= 100 for batch in state.vector_reads), state.vector_reads


@given("two ready References in Security with no source publication date that arrived this quarter")
def step_undated(context):
    for arrived in ("2026-04-05T10:00:00.000Z", "2026-06-30T23:30:00.000Z"):
        add(context, day=None, section="security", arrived=arrived)


@then("both are in scope and the answer says they were placed by their arrival date")
def step_placed_by_arrival(context):
    answer = world(context).answer
    assert answer["inScope"] == 7 and answer["ready"] == 7, answer
    assert answer["placedBy"]["inScope"] == {"source": 5, "arrival": 2} and answer["placedBy"]["sampled"] == {"source": 5, "arrival": 2}, answer["placedBy"]
    assert "Placed by arrival date" in answer["datePlacement"] and "2 of the 7 sampled" in answer["datePlacement"], answer["datePlacement"]
    assert {day["day"] for day in answer["perDay"]} >= {"2026-04-05", "2026-06-30"}, answer["perDay"]   # the last day's late hour is in the period
