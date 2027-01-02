"""Steps for features_backend/references/topic-cluster-context.feature. Everything is in memory: no network, no AWS, no model."""
from __future__ import annotations

import sys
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

PRINCIPAL = Principal(kind="user", subject="agent-1", is_agent=True)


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


class Client:
    def __init__(self, pending, relations, versions):
        self.pending, self.relations, self.versions = pending, relations, versions

    def list_by_index(self, index, key, **options):
        assert index == "referencesByFeedStateAndArrival" and key.endswith("#unrated"), (index, key)
        return list(self.pending)

    def index_many(self, index, keys, *, limit=100):
        source = self.relations if index == "semanticRelationsByObjectState" else self.versions
        return {key: source.get(key, []) for key in keys}


class Tools(StaffTopics):
    groups = frozenset({"editor"})
    search_document_not_wired = False

    def __init__(self, bucket, client, vectors):
        self.client = client
        self.search_store = type("Reader", (), {"s3": bucket, "bucket": "b"})()
        self.vectors, self.reads = vectors, []
        self.vector_data_reader = self.read

    def read(self, keys):
        self.reads.extend(keys)
        return [{"key": key, "data": {"float32": self.vectors[key]}} for key in keys if key in self.vectors]

    def _require_staff(self, principal):
        return None

    def _reference_scope(self):
        return None


def setup(context, *, pending, pending_vectors, relations=None, versions=None, members=None):
    import papyrus_content.editorial_context as editorial

    original = editorial.hosted_publication
    context.add_cleanup(lambda: setattr(editorial, "hosted_publication", original))   # a patch that outlived its scenario broke every later one that reads the publication
    editorial.hosted_publication = lambda client, *arguments, **options: {"key": "s", "corpusId": "corpus"}
    bucket = Bucket()
    store = topic_runs.Store(bucket, "b")
    members = members or [("a1", [1.0, 0.0]), ("a2", [0.9, 0.1]), ("a3", [0.95, 0.05])]
    rows = [{"id": lineage, "lineageId": lineage, "versionNumber": 1, "sourcePublishedAt": "2026-04-02", "title": lineage, "url": lineage} for lineage, _ in members]
    report = {"topics": [{"topic_id": 0, "label": "Agents", "label_source": "llm", "keywords": [{"keyword": "agent", "score": 1}], "document_count": len(members), "document_ids": [m[0] for m in members]}]}
    analysis = topic_analysis.build_analysis(report, rows, dict(members), site="s", scope="the whole publication", first="2026-04-01", last="2026-06-30", period="quarter", requested_sample=2000,
                                             ready_in_scope=len(members), seed="k", sample_digest="d", now=__import__("datetime").datetime(2026, 7, 1))
    topic_runs.finish_run(store, {"runId": "topics-1", "status": "pending", "paramsDigest": "p", "site": "s", "scope": "the whole publication", "sectionId": None}, analysis, usage={})
    vectors = {vector_key(lineage): vector for lineage, vector in members}
    vectors.update({vector_key(lineage): vector for lineage, vector in pending_vectors.items()})
    context.bucket = bucket
    context.tools = Tools(bucket, Client(pending, relations or {}, versions or {}), vectors)


def pending_row(lineage):
    return {"lineageId": lineage, "versionNumber": 1, "feedArrivalAt": "2026-12-01T00:00:00Z"}


@given("a finished analysis with a cluster of 3 accepted References and 2 pending References, one near the cluster and one far from it")
def step_near_far(context):
    setup(context, pending=[pending_row("near"), pending_row("far")], pending_vectors={"near": [0.97, 0.03], "far": [0.0, 1.0]})


@given("a cluster of 5 close accepted References and 1 outlier, and a pending Reference between the close ones and the outlier")
def step_outlier(context):
    close = [("a1", [1.0, 0.0]), ("a2", [0.95, 0.05]), ("a3", [0.9, 0.1]), ("a4", [0.97, 0.03]), ("a5", [0.99, 0.01])]
    setup(context, pending=[pending_row("between")], pending_vectors={"between": [0.6, 0.4]}, members=close + [("a6", [0.2, 1.0])])


@given("a cluster whose members are linked to a published 4-star Story and to a draft Story")
def step_stories(context):
    setup(context, pending=[], pending_vectors={}, relations={"reference#a1#current": [{"predicate": "uses_evidence", "subjectKind": "item", "subjectLineageId": "s-pub", "metadata": "{}"},
                                                                                        {"predicate": "uses_evidence", "subjectKind": "item", "subjectLineageId": "s-draft", "metadata": "{}"}]},
          versions={"s-pub": [{"versionNumber": 1, "status": "published", "stage": "published", "headline": "Published one", "starRating": 4}],
                    "s-draft": [{"versionNumber": 1, "status": "draft", "stage": "reporting", "headline": "Draft one", "starRating": 5}]})


@given("a pending Reference with no summary vector")
def step_no_vector(context):
    setup(context, pending=[pending_row("novec")], pending_vectors={})


@when('an agent calls "topics context"')
def step_context(context):
    context.answer = context.tools.topics_context(PRINCIPAL, run="topics-1")


@when('an agent calls "topics context" twice')
def step_context_twice(context):
    context.tools.topics_context(PRINCIPAL, run="topics-1")
    context.tools.reads.clear()
    context.answer = context.tools.topics_context(PRINCIPAL, run="topics-1")


@then("the near pending Reference is inside the cluster and the far one is outside every cluster")
def step_inside_outside(context):
    assert context.answer["clusters"][0]["pending"] == 1 and context.answer["outsideEveryCluster"] == 1, context.answer
    from papyrus_content import topic_context

    document = topic_context.read_context(topic_runs.Store(context.bucket, "b"))
    assert document["pending"]["near"]["inside"] is True and document["pending"]["far"]["inside"] is False, document["pending"]


@then("the pending Reference is outside every cluster because the outlier does not set the cluster's reach")
def step_outlier_outside(context):
    assert context.answer["outsideEveryCluster"] == 1 and context.answer["clusters"][0]["pending"] == 0, context.answer


@then("the cluster lists the published Story with 4 stars and not the draft")
def step_story_list(context):
    stories = context.answer["clusters"][0]["stories"]
    assert [(s["title"], s["stars"]) for s in stories] == [("Published one", 4)], stories


@then("the second call read no pending Reference vector and no cluster member vector")
def step_no_reads(context):
    assert context.tools.reads == [] and context.answer["pendingRead"] == 0, (context.tools.reads, context.answer)


@then("it is counted as without a vector and is not placed")
def step_counted(context):
    assert context.answer["pendingWithoutVector"] == 1 and context.answer["pendingPlaced"] == 0, context.answer


# --- the context text (slice B) ------------------------------------------------------------------------

from papyrus_content import topic_context_text  # noqa: E402


def _document(stories):
    return {"topics": [{"topicId": 0, "label": "Agent security", "centre": [1.0, 0.0], "extent": 0.9, "accepted": 12, "pending": 3, "stories": stories}]}


@given("a stored context with a cluster that has a published 4-star Story, 12 accepted References and 3 pending")
def step_doc(context):
    context.document = _document([{"title": "Prompt injection, explained", "stars": 4}])


@given("a stored context whose cluster has 200 published Stories")
def step_many(context):
    context.document = _document([{"title": f"Story number {n}", "stars": 3} for n in range(200)])


@when("the context text is written for an item vector inside that cluster")
def step_text_inside(context):
    context.said = topic_context_text.describe(context.document, [0.99, 0.05])


@when("the context text is written for an item vector far from every cluster")
def step_text_outside(context):
    context.said = topic_context_text.describe(context.document, [0.0, 1.0])


@when("the context text is written with a small budget")
def step_text_small(context):
    context.said = topic_context_text.describe(context.document, [1.0, 0.0], limit=400)


@then("it names the cluster, lists the Story with 4 stars, and gives 12 accepted and 3 pending")
def step_text_ok(context):
    assert "Agent security" in context.said and "Prompt injection, explained (4 stars)" in context.said and "accepted References in it: 12; pending in it: 3" in context.said, context.said


@then("it says the item is outside every cluster of our accepted References")
def step_text_out(context):
    assert context.said.startswith("outside every cluster of our accepted References"), context.said


@then('the text fits the budget and ends its Story list with "more"')
def step_text_cut(context):
    assert len(context.said.encode()) <= 400 and "more; accepted References in it" in context.said, context.said
