"""Steps for features_backend/references/topic-analysis.feature. Everything is in memory: no network, no AWS, no model."""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import topic_analysis, topic_runs  # noqa: E402
from papyrus_content.command_runner import Principal  # noqa: E402
from papyrus_content.mcp_topics import StaffTopics  # noqa: E402
from papyrus_content.topic_dry_run import vector_key  # noqa: E402
from papyrus_content.topics_commands import PaidWorkWaits, fit_run  # noqa: E402

PRINCIPAL = Principal(kind="user", subject="agent-1", is_agent=True)
TODAY = date(2026, 12, 12)


class Bucket:
    def __init__(self):
        self.objects = {}

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise Exception("NoSuchKey")
        body = self.objects[Key]
        return {"Body": type("Body", (), {"read": lambda _: body})()}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[Key] = Body


class Tools(StaffTopics):
    groups = frozenset({"editor"})
    client = object()
    search_document_not_wired = False

    def __init__(self, bucket):
        self.search_store = type("Reader", (), {"s3": bucket, "bucket": "b"})()
        self.vector_metadata_reader = lambda keys: {key: {"summarySource": "curation", "summary": "A summary."} for key in keys}

    def _require_staff(self, principal):
        return None

    def _reference_scope(self):
        return None


def world(context):
    if getattr(context, "analysis", None) is None:
        from papyrus_content import editorial_context, mcp_topics, story_reference_list, topic_scope
        context.analysis = type("State", (), {"bucket": Bucket(), "scope_rows": [], "run": None, "fit_input": None, "answers": [], "listed": None, "report": None})()
        originals = (editorial_context.hosted_publication, editorial_context.find_section, story_reference_list.list_time_zone, topic_scope.read_scope, mcp_topics._today)

        def restore():
            editorial_context.hosted_publication, editorial_context.find_section, story_reference_list.list_time_zone, topic_scope.read_scope, mcp_topics._today = originals

        context.add_cleanup(restore)
        editorial_context.hosted_publication = lambda client: {"key": "site", "corpusId": "knowledge-corpus-site"}
        editorial_context.find_section = lambda client, value: {"id": "security"} if value == "security" else None
        story_reference_list.list_time_zone = lambda *a, **k: "UTC"
        topic_scope.read_scope = lambda *a, **k: list(context.analysis.scope_rows)
        mcp_topics._today = lambda zone: TODAY
    return context.analysis


def references(count, start="2026-10-01", spread=60):
    first = date.fromisoformat(start)
    return [{"id": f"r{n}", "lineageId": f"l{n}", "versionNumber": 1, "sourcePublishedAt": (first + timedelta(days=n % spread)).isoformat(), "topicDate": (first + timedelta(days=n % spread)).isoformat(), "title": f"t{n}", "url": f"u{n}"} for n in range(count)]


def stand_in_fit(topics):
    """What Biblicus would return for the documents: ``topics`` is a list of member id lists."""
    def fit(documents, vectors, *, sample, work_dir):
        state = fit.state
        state.fit_input = {"documents": list(documents), "vectors": dict(vectors)}
        lineage = {row["id"]: row["lineageId"] for row in state.scope_rows}   # the fit's document id is the Reference's lineage id
        return {"topics": [{"topic_id": index, "label": f"Topic {index}", "label_source": "llm", "keywords": [{"keyword": f"k{index}", "score": 1.0}], "document_count": len(ids),
                            "document_ids": [lineage[i] for i in ids]} for index, ids in enumerate(topics)] + ([{"topic_id": -1, "label": "-1_x", "keywords": [], "document_count": fit.outliers, "document_ids": []}] if fit.outliers else []),
                "representation_model": {"model": "gpt-6-luna", "calls": len(topics), "input_tokens": 100, "output_tokens": 10, "cached_input_tokens": 0, "tokens_known": True}}
    fit.outliers = 0
    return fit


def vector_reader(rows):
    table = {vector_key(row["lineageId"]): {"key": vector_key(row["lineageId"]), "data": {"float32": [1.0, 0.0]}, "metadata": {"referenceSummary": f"summary {row['id']}", "title": row["title"], "sourceUri": row["url"]}} for row in rows}
    return lambda keys: [table[key] for key in keys if key in table]


@given("a Section with sampled References and a stored fit")
def step_section(context):
    state = world(context)
    state.scope_rows = references(30)
    state.fit = stand_in_fit([[row["id"] for row in state.scope_rows[:15]], [row["id"] for row in state.scope_rows[15:]]])
    state.fit.state = state


def ask(context, **flags):
    state = world(context)
    answer = Tools(state.bucket).topics_model(PRINCIPAL, **flags)
    state.answers.append(answer)
    return answer


def fit_and_list(context):
    state = world(context)
    answer = state.answers[-1] if state.answers else ask(context, section="security", period="quarter")
    store = topic_runs.Store(state.bucket, "b")
    fit_run(store, answer["runId"], read_vectors=vector_reader(state.scope_rows), fit=state.fit)
    state.listed = Tools(state.bucket).topics_list(PRINCIPAL, run=answer["runId"])
    return state.listed


@when('an agent asks "topics model --section security --period quarter"')
def step_ask(context):
    ask(context, section="security", period="quarter")


@when('an agent asks "topics model --section security --period quarter" twice')
def step_ask_twice(context):
    state = world(context)
    ask(context, section="security", period="quarter")
    state.writes_before = len(state.bucket.objects)
    ask(context, section="security", period="quarter")


@then("it gets a run id without waiting and the run is pending")
def step_pending(context):
    answer = world(context).answers[-1]
    assert answer["runId"].startswith("topics-") and answer["status"] == "pending", answer


@then('when an operator fits the run, "topics list --run RUN" returns labelled topics with representative References')
def step_fit_then_list(context):
    listed = fit_and_list(context)
    assert listed["status"] == "finished" and [t["label"] for t in listed["topics"]] == ["Topic 0", "Topic 1"] and all(len(t["representatives"]) == 3 for t in listed["topics"]), listed


@then("the fit was given the stored vectors and embedded nothing")
def step_stored_vectors(context):
    given = world(context).fit_input
    assert given and len(given["vectors"]) == len(given["documents"]) == 30 and all(v == [1.0, 0.0] for v in given["vectors"].values())


@then("the recorded sample holds only that Section's References")
def step_only_section(context):
    state = world(context)
    sample = topic_runs.Store(state.bucket, "b").get(topic_runs.run_key(state.answers[-1]["runId"], "sample.json"))
    assert {v["lineageId"] for v in sample["versions"]} == {row["lineageId"] for row in state.scope_rows}   # the scope read asked for Security alone and returned these


@when("the run is fitted and listed")
def step_fit_listed(context):
    state = world(context)
    ask(context, section="security", period="quarter")
    fit_and_list(context)


@then('every count reads "of the N sampled" with the fraction and the scope total')
def step_counts(context):
    listed = world(context).listed
    assert "of the 30 sampled" in listed["counts"] and "of 30 ready in scope" in listed["counts"] and all(t["counts"].endswith(listed["counts"]) for t in listed["topics"]), listed


@given("a fitted year analysis where one topic's members cluster in its last days")
def step_trend(context):
    state = world(context)
    steady = references(180, start="2025-12-13", spread=365)
    burst = [{"id": f"b{n}", "lineageId": f"lb{n}", "versionNumber": 1, "sourcePublishedAt": (TODAY - timedelta(days=n % 5)).isoformat(), "topicDate": (TODAY - timedelta(days=n % 5)).isoformat(), "title": "b", "url": "b"} for n in range(60)]
    state.scope_rows = steady + burst
    state.fit = stand_in_fit([[r["id"] for r in steady], [r["id"] for r in burst]])
    state.fit.state = state
    ask(context, period="year")
    fit_and_list(context)


@then("that topic reports its window and corrected significance as rising")
def step_rising(context):
    trend = next(t for t in world(context).listed["topics"] if t["count"] == 60)["trend"]
    assert trend["direction"] == "rising" and trend["window"]["correctedPValue"] <= 0.01 and trend["window"]["windowDays"] <= 8, trend


@then("a steady topic shows no direction")
def step_steady(context):
    assert next(t for t in world(context).listed["topics"] if t["count"] == 180)["trend"]["direction"] == "none"


@when('an agent asks for the same Section for "week" and for "year"')
def step_week_year(context):
    ask(context, section="security", period="week")
    ask(context, section="security", period="year")


@then("the two requests are two runs, each stored under its own parameters")
def step_two_runs(context):
    state = world(context)
    week, year = state.answers[-2:]
    store = topic_runs.Store(state.bucket, "b")
    assert week["runId"] != year["runId"]
    assert topic_runs.read_run(store, week["runId"])["period"]["label"] == "week" and topic_runs.read_run(store, year["runId"])["period"]["label"] == "year"


@then("the second answer is the stored run and nothing new is written")
def step_stored(context):
    state = world(context)
    first, second = state.answers[-2:]
    assert second["stored"] is True and second["runId"] == first["runId"] and len(state.bucket.objects) == state.writes_before


@given("a fit where most documents fall in the outlier topic")
def step_outliers(context):
    state = world(context)
    state.scope_rows = references(30)
    state.fit = stand_in_fit([[row["id"] for row in state.scope_rows[:3]]])
    state.fit.outliers = 27
    state.fit.state = state
    ask(context, section="security", period="quarter")
    fit_and_list(context)


@then('the run ends "not enough to cluster" with its counts')
def step_not_enough(context):
    listed = world(context).listed
    assert listed["outcome"] == "not enough to cluster" and listed["topics"] == [] and "sampled" in listed["counts"] and "fell in no topic" in listed["note"], listed


@then("every representative Reference of a topic is one of its sampled members")
def step_representatives(context):
    state = world(context)
    store = topic_runs.Store(state.bucket, "b")
    analysis = topic_runs.read_analysis(store, state.answers[-1]["runId"])
    for topic in analysis["topics"]:
        members = {m["lineageId"] for m in topic["members"]}
        assert all(rep["lineageId"] in members for rep in topic["representatives"])


@then("nothing was written outside the topics folder of the site's storage")
def step_only_topics(context):
    assert all(key.startswith("topics/") for key in world(context).bucket.objects), list(world(context).bucket.objects)


@given("the site has reached its weekly AI budget")
def step_budget(context):
    world(context).brake = lambda: "budget_reached: the site's budget for this week is reached"


@when("an operator tries to fit the run")
def step_try_fit(context):
    state = world(context)
    state.waited = None
    state.fit.called = False
    inner = state.fit

    def tracked(*args, **kwargs):
        inner.called = True
        return inner(*args, **kwargs)

    try:
        fit_run(topic_runs.Store(state.bucket, "b"), state.answers[-1]["runId"], read_vectors=vector_reader(state.scope_rows), fit=tracked, before=state.brake)
    except PaidWorkWaits as waiting:
        state.waited = str(waiting)


@then("no fit starts and the run stays pending with the reason")
def step_waits(context):
    state = world(context)
    assert state.waited and "budget_reached" in state.waited and state.fit.called is False
    assert topic_runs.read_run(topic_runs.Store(state.bucket, "b"), state.answers[-1]["runId"])["status"] == "pending"


@then("the label calls are counted in the ledger once when a fit does run")
def step_counted(context):
    state = world(context)
    counted = []
    fit_run(topic_runs.Store(state.bucket, "b"), state.answers[-1]["runId"], read_vectors=vector_reader(state.scope_rows), fit=state.fit, before=lambda: None, count=lambda *args: counted.append(args))
    assert len(counted) == 1 and counted[0][1] == 2 and counted[0][2] > 0


@given("a Section with sampled References, ten of which have no source publication date")
def step_undated(context):
    state = world(context)
    state.scope_rows = references(30)
    for row in state.scope_rows[:10]:
        row["sourcePublishedAt"] = None   # placed by the day it arrived: the scope index gives it a topic date all the same
    state.fit = stand_in_fit([[row["id"] for row in state.scope_rows[:15]], [row["id"] for row in state.scope_rows[15:]]])
    state.fit.state = state


@then("the analysis says 20 were placed by source date and 10 by arrival date")
def step_placed(context):
    listed = world(context).listed
    assert listed["placedBy"] == {"source": 20, "arrival": 10}, listed["placedBy"]
    assert "10 of the 30 sampled" in listed["datePlacement"] and "arrival" in listed["datePlacement"], listed["datePlacement"]


@when("a fit is configured")
def step_configured(context):
    context.configuration = topic_analysis.analysis_configuration(sample=2000, vectors_path="v.json", dimension=3)


@then("the label model is shown 8 documents with the keywords and asked for the theme they share, never one document's event")
def step_label_prompt(context):
    label = context.configuration["bertopic_analysis"]["representation_model"]
    assert label["nr_docs"] == 8, label
    assert "[KEYWORDS]" in label["prompt_template"] and "[DOCUMENTS]" in label["prompt_template"], label
    assert "theme these documents share" in label["prompt_template"] and "never one document's event" in label["prompt_template"], label
