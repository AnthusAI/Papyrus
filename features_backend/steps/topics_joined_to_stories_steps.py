"""Steps for features_backend/references/topics-joined-to-stories.feature and the topic hints. Everything is in memory: no network, no AWS, no model."""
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
from papyrus_content.hints import Facts, select  # noqa: E402
from papyrus_content.mcp_topics import StaffTopics  # noqa: E402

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
    def __init__(self, relations, versions):
        self.relations, self.versions, self.asked = relations, versions, []

    def index_many(self, index, keys, *, limit=100):
        self.asked.append((index, len(keys)))
        source = self.relations if index == "semanticRelationsByObjectState" else self.versions
        return {key: source.get(key, []) for key in keys}


class Tools(StaffTopics):
    groups = frozenset({"editor"})
    search_document_not_wired = False

    def __init__(self, bucket, client):
        self.client = client
        self.search_store = type("Reader", (), {"s3": bucket, "bucket": "b"})()

    def _require_staff(self, principal):
        return None

    def _reference_scope(self):
        return None


def link(story, role="cited"):
    return {"predicate": "uses_evidence", "subjectKind": "item", "subjectLineageId": story, "metadata": f'{{"role": "{role}"}}'}


def store_analysis(context, topics, relations, versions):
    """Store a finished analysis whose topics hold the given members (``{topic id: [(lineage, source day)]}``)."""
    bucket = Bucket()
    store = topic_runs.Store(bucket, "b")
    rows, report_topics = [], []
    for topic_id, members in topics.items():
        for lineage, day in members:
            rows.append({"id": lineage, "lineageId": lineage, "versionNumber": 1, "sourcePublishedAt": day, "topicDate": day, "datedBy": "source", "title": lineage, "url": lineage})
        report_topics.append({"topic_id": topic_id, "label": f"Topic {topic_id}", "label_source": "llm", "keywords": [{"keyword": f"k{topic_id}", "score": 1}], "document_count": len(members), "document_ids": [m[0] for m in members]})
    analysis = topic_analysis.build_analysis({"topics": report_topics}, rows, {row["id"]: [1.0, 0.0] for row in rows}, site="s", scope="the whole publication", first="2026-04-01", last="2026-06-30", period="quarter",
                                             requested_sample=2000, ready_in_scope=len(rows), seed="k", sample_digest="d", now=__import__("datetime").datetime(2026, 7, 1))
    run = {"runId": "topics-1", "status": "pending", "paramsDigest": "p"}
    topic_runs.finish_run(store, run, analysis, usage={})
    context.tools, context.client = Tools(bucket, Client(relations, versions)), None
    context.client = context.tools.client


@given("topic A has members linked to a Story and topic B has none")
def step_a_b(context):
    store_analysis(context, {0: [("a1", "2026-04-02"), ("a2", "2026-04-03")], 1: [("b1", "2026-04-04")]}, {"reference#a1#current": [link("story-1")]},
                   {"story-1": [{"versionNumber": 1, "stage": "reporting", "status": "draft", "versionCreatedAt": "2026-05-01T00:00:00Z"}]})


@when('an agent calls "topics list --uncovered"')
def step_list_uncovered(context):
    context.answer = context.tools.topics_list(PRINCIPAL, run="topics-1", uncovered=True)


@then("only topic B is returned, with its representative References")
def step_only_b(context):
    topics = context.answer["topics"]
    assert [t["topicId"] for t in topics] == [1] and topics[0]["representatives"][0]["lineageId"] == "b1", context.answer


@then("the links were read for the sampled members only, in batches")
def step_batches(context):
    assert context.client.asked[0] == ("semanticRelationsByObjectState", 3), context.client.asked   # the three sampled members, one call (sent 25 to a request)
    assert len(context.client.asked) == 2   # then the one linked Story's versions


@given("a topic with a linked Story and two members dated after the Story's last version")
def step_new_evidence(context):
    store_analysis(context, {0: [("a1", "2026-04-02"), ("n1", "2026-06-01"), ("n2", "2026-06-02")]}, {"reference#a1#current": [link("story-1", "based_on")]},
                   {"story-1": [{"versionNumber": 2, "stage": "reporting", "status": "draft", "versionCreatedAt": "2026-05-01T00:00:00Z"}]})


@given("a topic whose only linked Story was spiked")
def step_spiked(context):
    store_analysis(context, {0: [("a1", "2026-04-02")]}, {"reference#a1#current": [link("story-1")]},
                   {"story-1": [{"versionNumber": 1, "stage": "idea", "status": "declined", "versionCreatedAt": "2026-05-01T00:00:00Z"}]})


@when("the topic is shown")
def step_show(context):
    context.answer = context.tools.topics_show(PRINCIPAL, id="0", run="topics-1")


@then("those two are listed as new evidence with a link to the Story")
def step_evidence(context):
    evidence = context.answer["topic"]["newEvidence"]
    assert sorted(e["referenceLineageId"] for e in evidence) == ["n1", "n2"] and {e["storyLineageId"] for e in evidence} == {"story-1"}, evidence


@then("the topic shows the Story and its stage, and is not listed as uncovered")
def step_spiked_then(context):
    topic = context.answer["topic"]
    assert topic["covered"] is True and topic["stories"][0]["stage"] == "idea" and topic["stories"][0]["status"] == "declined"
    assert context.tools.topics_list(PRINCIPAL, run="topics-1", uncovered=True)["topics"] == []


@given('the answer to "topics show" is a topic that {situation}')
def step_hint_answer(context, situation):
    if situation == "no Story covers":
        context.answer = {"topic": {"label": "T", "covered": False, "representatives": [{"lineageId": "l1"}], "newEvidence": [], "stories": []}}
    else:
        context.answer = {"topic": {"label": "T", "covered": True, "representatives": [], "stories": [{}], "newEvidence": [{"storyLineageId": "story-9", "referenceLineageId": "r-9"}]}}


@when('the hints for "topics show" are chosen')
def step_hints(context):
    context.found = select(Facts("topics show", result=context.answer, surface="mcp", runnable=lambda verb: True))
