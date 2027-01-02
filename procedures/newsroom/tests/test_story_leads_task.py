"""The router's story leads task (src/papyrus_content/monitoring_stories.py write_story_leads; features_backend/ideas/story-lead-reads.feature): the whole publication is
read in an invocation of its own, the file is written or the run fails where people see it. The backends, the bucket, the index and the clock are fakes."""
from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_monitoring_router as tr  # noqa: E402
from ideas_fixtures import NOW, entity, reference, relevance  # noqa: E402
from monitor_stories_spend_fixture import monitor_stories_spend  # noqa: E402
from test_monitor_stories_queue import QUEUE_URL, FakeSqs  # noqa: E402
from test_monitoring_packs import FieldRecorder, PackWorld, idea_policy_fields, pack_world  # noqa: E402
from test_monitoring_stories import PUBLICATION, iam_auth, quiet_gate, router  # noqa: E402,F401  (the autouse fixtures of the daily task's tests)

from papyrus_content.ideas import lead_file  # noqa: E402
from papyrus_content.ideas.context import current_story_rows, load_context  # noqa: E402
from papyrus_content.ideas.signal_inputs import SignalsCutShort, load_signal_inputs  # noqa: E402
from papyrus_content.ideas.signal_queue import prepare_signal_run  # noqa: E402
import papyrus_content.monitoring_router as mr  # noqa: E402
import papyrus_content.monitoring_stories as ms  # noqa: E402

BUCKET = "example-site-storage"
SETTINGS = {"contextPacks": {"enabled": True}, "storageBucketName": BUCKET}
ENDPOINT = tr.ENDPOINT.replace("abc123", "api0")


class Bucket:
    """A storage bucket as the router's role sees it: it may get and put the object, and S3 answers 403 about a missing one because the role cannot list."""

    def __init__(self, exists=True) -> None:
        self.exists, self.objects, self.puts = exists, {}, 0

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise Exception("An error occurred (403) when calling the HeadObject operation: Forbidden")
        return {"Metadata": self.objects[Key]["Metadata"]}

    def put_object(self, Bucket, Key, Body, ContentType, Metadata):
        if not self.exists:
            raise Exception("An error occurred (NoSuchBucket) when calling the PutObject operation: The specified bucket does not exist")
        self.puts += 1
        self.objects[Key] = {"Body": Body, "Metadata": Metadata}

    def document(self):
        return json.loads(self.objects[lead_file.KEY]["Body"])


class WholeWorld(PackWorld):
    """The pack world with the client's batched index reads, counted."""

    @property
    def batches(self):
        return len(self.asked)   # one list, shared with the copies the worker threads read through

    def index_many(self, index, keys, **_):
        self.asked.append(index)
        assert len(keys) <= 25
        read = {"semanticRelationsBySubjectState": self.list_semantic_relations_by_subject_state, "semanticRelationsByObjectState": self.list_semantic_relations_by_object_state,
                "referenceAttachmentsByReferenceLineageAndSortKey": self.list_reference_attachments_by_lineage}[index]
        return {key: read(key) for key in dict.fromkeys(keys) if key}

    def index_page_newest_first(self, index, key, *, limit, next_token=None):
        assert (index, key) == ("itemsByVersionStateForList", "current")
        rows, start = [row for row in self.stories if row.get("versionState") == key], int(next_token or 0)
        return rows[start:start + 2], str(start + 2) if start + 2 < len(rows) else None

    def graphql(self, query, variables=None):
        assert "listItems" not in query, "the leads task read the whole Item table"
        return super().graphql(query, variables)


def whole_world(pending=0):
    client = pack_world(2, lively=(1,))
    client.__class__, client.asked = WholeWorld, []
    for number in range(500, 500 + pending):
        row = {**reference(number, status="pending"), "predictedAcceptProbability": 0.9}
        client.references.append(row)
        client.relations[row["lineageId"]] = [relevance(row), entity(row, "concept-voice")]
    return client


def publication(**settings):
    return {"publicationId": PUBLICATION, "corpusKey": PUBLICATION, "monitorStories": {**SETTINGS, **settings}}


def write(client, bucket, *, out_of_time=lambda: False, now=NOW, **settings):
    return ms.write_story_leads(client, publication(**settings), now=now, out_of_time=out_of_time, s3=bucket)


def test_the_whole_read_finds_the_leads_the_one_by_one_read_finds_in_a_twenty_fifth_of_the_requests():
    one_by_one, whole = whole_world(pending=300), whole_world(pending=300)
    one_by_one.__class__ = PackWorld
    slow = prepare_signal_run(one_by_one, site=PUBLICATION, context=load_context(one_by_one, now=NOW), now=NOW, signals=None, single_items=False)
    rows = current_story_rows(whole)
    fast = prepare_signal_run(whole, site=PUBLICATION, context=load_context(whole, now=NOW, story_rows=rows), now=NOW, signals=None, single_items=False, whole=True, story_rows=rows)
    assert slow.inputs == fast.inputs and slow.packs == fast.packs and fast.packs
    assert 2 * (len(whole.references) // 25) <= whole.batches <= 4 * (len(whole.references) // 25 + 2)   # the links from both ends, then the summaries of the leads' References


def test_a_whole_read_the_time_stops_raises_and_the_plans_read_keeps_what_it_has():
    with pytest.raises(SignalsCutShort, match="300 of 300 pending References unread"):
        load_signal_inputs(whole_world(pending=300), site=PUBLICATION, now=NOW, out_of_time=lambda: True, whole=True)
    assert len(load_signal_inputs(whole_world(pending=300), site=PUBLICATION, now=NOW, out_of_time=lambda: True, story_rows=[]).pending_context) == 300


def test_an_unreadable_link_feed_fails_a_whole_read_and_costs_the_plan_only_the_tags():
    class NoFeed(WholeWorld):
        def iterate_newest_first(self, *args, **kwargs):
            raise RuntimeError("AccessDenied")

    client = whole_world()
    client.__class__ = NoFeed
    assert load_signal_inputs(client, site=PUBLICATION, now=NOW, story_rows=[]).votes
    with pytest.raises(RuntimeError, match="AccessDenied"):
        load_signal_inputs(client, site=PUBLICATION, now=NOW, whole=True)


def test_the_first_write_goes_through_though_s3_answers_403_about_the_missing_file_and_an_unchanged_day_is_left_alone():
    bucket = Bucket()
    line = write(whole_world(pending=3), bucket)
    assert (line["status"], line["leadsFile"], line["leads"]) == ("complete", "written", 1)
    stored = bucket.document()
    assert [lead["anchor"] for lead in stored["leads"]] == ["concept-voice"] and stored["producedAt"].startswith(NOW.strftime("%Y-%m-%d"))
    assert "pending" in {row["status"] for row in stored["leads"][0]["references"]}
    assert write(whole_world(pending=3), bucket)["leadsFile"] == "unchanged" and bucket.puts == 1


@pytest.mark.parametrize("client, bucket, options, reason", [
    (lambda: whole_world(pending=3), Bucket(), {"out_of_time": lambda: True}, "the time ran out"),
    (whole_world, Bucket(exists=False), {}, "NoSuchBucket"),
    (whole_world, Bucket(), {"storageBucketName": None}, "no storageBucketName"),
])
def test_a_day_without_a_file_is_a_failure_with_its_reason_and_nothing_is_stored(client, bucket, options, reason):
    line = write(client(), bucket, **options)
    assert line["status"] == "failed" and reason in line["reason"] and not bucket.objects


def test_a_vector_index_that_cannot_be_read_fails_the_task_instead_of_storing_leads_without_the_cluster_signal(monkeypatch):
    class Gone:
        def get_vector(self, key):
            raise RuntimeError("NotFoundException: The specified index could not be found")

    monkeypatch.setattr("papyrus_content.monitoring_vectors.vector_provider_for", lambda policy: Gone())
    arn, bucket = "arn:aws:s3vectors:us-east-1:123456789012:bucket/gone/index/gone", Bucket()
    line = write(whole_world(), bucket, vectorIndexArn=arn)
    assert line["status"] == "failed" and "NotFoundException" in line["reason"] and not bucket.objects
    assert write(whole_world(), bucket, vectorIndexArn=arn, contextPacks={"enabled": True, "signals": ["acceptance"]})["status"] == "complete"   # a site without the signal needs no index


def test_a_publication_with_its_leads_turned_off_writes_nothing_and_is_not_a_failure():
    bucket = Bucket()
    assert write(whole_world(), bucket, contextPacks={"enabled": False})["status"] == "disabled" == write(whole_world(), bucket, enabled=False)["status"] and not bucket.objects


def test_every_graphql_field_the_task_asks_for_is_granted_to_the_router():
    recorder = FieldRecorder(whole_world(pending=3))
    assert write(recorder, Bucket())["status"] == "complete"
    per_api = {("Query", "itemBySlug"), ("Query", "listNewsroomSections"), ("Query", "listStoryDrafts")}
    named = {("Query", "listItemsByVersionStateAndUpdatedAt"), ("Query", "listSemanticRelationsBySubjectState"), ("Query", "listSemanticRelationsByObjectState")}   # what the batched reads ask for
    assert (recorder.fields | named) <= idea_policy_fields() | per_api


# --- the router's task: the receipt, the flag, the lock -----------------------------------------------------------------------------------


def run_task(store, client, bucket, monkeypatch, *, now=NOW, time_left=lambda: 1e9, **options):
    monkeypatch.setattr("boto3.client", lambda name, **_: bucket)
    return mr.run_router(store, "hn", now=now.timestamp(), task="story-leads", publication_id=PUBLICATION, appsync=lambda endpoint: {ENDPOINT: client}[endpoint],
                         deliver=tr.Delivery(), time_left=time_left, **options)


def receipts(table):
    return [row for key, row in sorted(table.items.items()) if key[1].startswith("ROUTERUN#")]


def test_a_failed_day_is_a_failed_run_on_the_monitoring_page_and_one_open_flag_that_the_next_good_day_closes(monkeypatch):
    from papyrus_content.monitoring_view import _router_run

    table, store = router(settings={PUBLICATION: SETTINGS})
    client, bucket = whole_world(pending=3), Bucket()
    for day in (0, 1):
        result = run_task(store, client, bucket, monkeypatch, now=NOW + timedelta(days=day), time_left=lambda: 60)
        assert result["status"] == "failed" and result["storyLeads"][PUBLICATION]["flag"]["status"] == ("raised", "already_open")[day]
    listed = [_router_run(row) for row in receipts(table)]
    assert [(row["status"], row["errorCount"]) for row in listed] == [("failed", 1)] * 2
    assert receipts(table)[0]["errors"][0]["publicationId"] == PUBLICATION and "the time ran out" in receipts(table)[0]["errors"][0]["message"]
    [flag] = client.reviews.values()
    assert flag["mode"] == "flag" and flag["state"] == "open" and "were not written" in flag["reason"] and not bucket.objects
    result = run_task(store, client, bucket, monkeypatch, now=NOW + timedelta(days=2))
    assert result["status"] == "complete" and result["storyLeads"][PUBLICATION]["flag"]["status"] == "acknowledged" and bucket.document()["leads"]
    assert [row["state"] for row in client.reviews.values()] != ["open"]
    assert client.filed == []   # no idea was filed


def test_two_leads_tasks_of_one_publication_do_not_run_at_once_and_one_does_not_wait_for_the_plan(monkeypatch):
    table, store = router(settings={PUBLICATION: SETTINGS})
    assert store.acquire_router_lock("hn", "the plan", NOW.timestamp(), sk=f"{mr.MONITOR_STORIES_LOCK_PREFIX}{PUBLICATION}")
    assert run_task(store, whole_world(), Bucket(), monkeypatch)["status"] == "complete"
    assert store.acquire_router_lock("hn", "another", NOW.timestamp(), sk=f"{mr.STORY_LEADS_LOCK_PREFIX}{PUBLICATION}")
    assert run_task(store, whole_world(), Bucket(), monkeypatch)["status"] == "locked"


def test_a_dry_run_router_writes_no_leads(monkeypatch):
    table, store = router(settings={PUBLICATION: SETTINGS})
    table.put_item({**table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"], "mode": "dry-run"})
    bucket = Bucket()
    assert "storyLeads" not in run_task(store, whole_world(), bucket, monkeypatch) and not bucket.objects


# --- the daily run starts it --------------------------------------------------------------------------------------------------------------


def daily(store, client, started, *, spend=None, planner=ms.plan_publication, plan_id=None, now=NOW):
    return mr.run_router(store, "hn", now=now.timestamp(), task="monitor-stories", publication_id=PUBLICATION, appsync=lambda endpoint: {ENDPOINT: client}[endpoint], deliver=tr.Delivery(),
                         story_queue=(FakeSqs(), QUEUE_URL), monitor_stories_spend=spend or monitor_stories_spend(), story_planner=planner, plan_id=plan_id,
                         start_story_leads=started.append)["monitorStories"][PUBLICATION]


def test_the_daily_run_starts_the_leads_once_and_writes_no_file_itself(monkeypatch):
    monkeypatch.setattr("boto3.client", lambda *args, **kwargs: pytest.fail("the plan opened a bucket"))
    table, store = router(settings={PUBLICATION: SETTINGS})
    started = []
    line = daily(store, pack_world(2, lively=(1,)), started)
    assert started == [PUBLICATION] and line["status"] == "planned" and "leadsFile" not in line


def test_the_leads_are_started_after_the_vector_pass_and_before_the_plan_reads(monkeypatch):
    order = []
    import papyrus_content.monitoring_vectors as vectors

    real = vectors.run_vector_pass
    monkeypatch.setattr(vectors, "run_vector_pass", lambda *args, **kwargs: (order.append("vectors"), real(*args, **kwargs))[1])
    monkeypatch.setattr("papyrus_content.ideas.context.load_context", lambda *args, **kwargs: (order.append("plan"), load_context(*args, **kwargs))[1])
    table, store = router(settings={PUBLICATION: SETTINGS})
    daily(store, pack_world(2, lively=(1,)), type("Started", (), {"append": lambda self, pid: order.append("leads")})())
    assert order == ["vectors", "leads", "plan"]


def test_the_leads_are_the_days_whatever_the_plan_does():
    table, store = router(settings={PUBLICATION: SETTINGS})
    client, started = pack_world(2, lively=(1,)), []
    daily(store, client, started)
    assert daily(store, client, started, now=NOW + timedelta(days=1))["status"] == "waiting" and len(started) == 2   # the earlier plan is still being drafted

    def broken(*args, **kwargs):
        raise RuntimeError("the vector pass failed")

    assert daily(store, client, started, planner=broken)["status"] == "failed" and len(started) == 3
    from decimal import Decimal

    at_budget = daily(store, client, started, spend=monitor_stories_spend(budget=Decimal("0")))
    assert "planned" not in at_budget and len(started) == 4   # the site is at its budget: the plan waits, and the leads cost nothing


def test_a_follow_up_of_a_plan_starts_no_second_leads_task():
    table, store = router(settings={PUBLICATION: SETTINGS})
    started = []
    daily(store, pack_world(2, lively=(1,)), started, plan_id="monitor-stories-run-earlier")
    assert started == []


def test_a_leads_task_that_cannot_be_started_raises_the_flag_and_the_plan_goes_on():
    table, store = router(settings={PUBLICATION: SETTINGS})
    client = pack_world(2, lively=(1,))

    class Refused:
        def append(self, pid):
            raise RuntimeError("TooManyRequestsException")

    assert daily(store, client, Refused())["status"] == "planned"
    [flag] = client.reviews.values()
    assert "could not be started" in flag["reason"]


def test_the_handler_starts_the_leads_task_in_an_invocation_of_its_own(monkeypatch):
    calls, seen = [], {}
    monkeypatch.setenv("TABLE_NAME", "t")
    monkeypatch.setattr("boto3.resource", lambda name: type("R", (), {"Table": lambda self, table: object()})())
    monkeypatch.setattr("boto3.client", lambda name, **_: type("C", (), {"invoke": lambda self, **kw: calls.append(kw)})())
    monkeypatch.setattr(mr, "monitor_stories_spend_for", lambda store, event: None)
    monkeypatch.setattr(mr, "run_router", lambda *args, **kwargs: seen.update(kwargs) or {"status": "skipped"})
    context = type("Ctx", (), {"invoked_function_arn": "arn:router", "get_remaining_time_in_millis": lambda self: 600_000})()
    mr.handler({"task": "monitor-stories", "monitorId": "web-distinctive", "publicationId": "distinctive"}, context)
    seen["start_story_leads"]("distinctive")
    [call] = calls
    assert (call["FunctionName"], call["InvocationType"]) == ("arn:router", "Event")
    assert json.loads(call["Payload"]) == {"task": "story-leads", "monitorId": "web-distinctive", "publicationId": "distinctive"}


def test_the_task_named_by_hand_without_a_publication_fans_out():
    table, store = router((PUBLICATION, "off-site"), {PUBLICATION: SETTINGS, "off-site": {"enabled": False}})
    started = []
    assert mr.run_router(store, "hn", now=NOW.timestamp(), task="story-leads", fan_out=started.append)["status"] == "fanned-out" and started == [PUBLICATION]


# --- the summaries of a big pack -----------------------------------------------------------------------------------------------------------


def test_the_batched_summaries_are_the_ones_read_one_by_one_from_messages_and_from_attachments():
    from papyrus_content.ideas.signal_queue import ReferenceSummaries, WholeSummaries

    client = whole_world()
    lineages = [row["lineageId"] for row in client.references]
    client.messages["m-summary"] = {"id": "m-summary", "messageKind": "reference_summary", "status": "active", "summary": "Written by the summarizer."}
    client.incoming = {lineages[0]: [{"relationState": "current", "relationTypeKey": "reference_summary_200_tokens", "subjectKind": "message", "subjectId": "m-summary"}]}
    client.get_records_by_id = lambda model, ids: {key: client.messages[key] for key in ids if key in client.messages}
    whole, plain = WholeSummaries(client), ReferenceSummaries(client)
    whole.read_many(lineages)
    batches = client.batches
    assert {lineage: whole.get(lineage) for lineage in lineages} == {lineage: plain.get(lineage) for lineage in lineages}
    assert whole.get(lineages[0]) == "Written by the summarizer." and client.batches == batches == 2 * -(-len(lineages) // 25)
    with pytest.raises(SignalsCutShort, match="summaries"):
        WholeSummaries(client, out_of_time=lambda: True).read_many(lineages)


def test_a_vector_index_read_stops_when_the_time_is_out():
    with pytest.raises(SignalsCutShort, match="vector index"):
        ms.TimedVectorIndex(object(), lambda: True).get_vector("key")


def test_the_closest_match_among_the_indexs_neighbours_joins_the_pairs_the_full_comparison_joins():
    import random

    from papyrus_content.ideas.context_packs import dot, typical_neighbour_pairs, unit

    seeded = random.Random(7)
    centres = [[seeded.gauss(0, 1) for _ in range(16)] for _ in range(5)]
    vectors = {f"r{number}": unit([value + seeded.gauss(0, 0.6) for value in centres[number % 5]]) for number in range(60)}
    ranked = {name: sorted((other for other in vectors if other != name), key=lambda other: -dot(vectors[name], vectors[other])) for name in vectors}
    candidates = {name: tuple(others[:8]) for name, others in ranked.items()}
    candidates["r3"] = ()   # one for which the index returned only older References: compared with every recent one
    mutual = {(first, second): dot(vectors[first], vectors[second]) for first in vectors for second in ranked[first][:8] if first < second and first in ranked[second][:8]}
    assert typical_neighbour_pairs(mutual, vectors, candidates) == typical_neighbour_pairs(mutual, vectors) != {}


def test_the_graph_read_by_several_workers_is_the_one_read_one_by_one_and_asks_the_index_with_plain_lists():
    from papyrus_content.ideas.context_packs import dot, load_vector_graph, unit
    from papyrus_knowledge_query.vector_index import reference_summary_vector_key

    class Index:
        stored = {f"r{number}": [1.0 + number % 3, 0.1 * number, 2.0] for number in range(12)}

        def get_vector(self, key):
            return {reference_summary_vector_key(name): vector for name, vector in self.stored.items()}[key]

        def query_by_vector(self, vector, top_k, metadata_filter):
            assert type(vector) is list   # botocore refuses any other sequence
            return [{"metadata": {"referenceLineageId": name}, "distance": 1.0 - dot(vector, unit(other))} for name, other in self.stored.items()]

    names = list(Index.stored)
    one, many = (load_vector_graph(Index(), names[:9], set(names[9:]), workers=workers) for workers in (1, 8))
    assert one.mutual == many.mutual != {} and one.older == many.older and one.nearest == many.nearest
    assert {name: list(vector) for name, vector in many.vectors.items()} == dict(one.vectors)
