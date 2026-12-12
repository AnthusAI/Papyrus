"""The monitor-stories queue: the daily task plans, a worker drafts one step per message (src/papyrus_content/ideas/story_plan.py,
features_backend/monitoring/monitoring-stories-queue.feature). The model, the pages, the backends, the queue and the clock are fakes; nothing here reaches the network."""
from __future__ import annotations

import io
import json
import sys
from contextlib import redirect_stdout
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_monitoring_router as tr  # noqa: E402
from ideas_fixtures import NOW  # noqa: E402
from monitor_stories_spend_fixture import monitor_stories_spend  # noqa: E402
from test_monitor_stories import pages  # noqa: E402
from test_monitoring_packs import PACKS_ON, FilingRecorder, RouterModel, pack_world  # noqa: E402
from test_monitoring_stories import PUBLICATION, fake_idea_sink, iam_auth, quiet_gate, router  # noqa: E402,F401  (the autouse fixtures of the daily task's tests)

from papyrus_content.ideas import connections as connection_rules, story_plan  # noqa: E402
from papyrus_content.ideas.items import ItemStore  # noqa: E402
from papyrus_content.ideas.synthesis import SynthesisError  # noqa: E402
from fake_client import FakeAuthoringClient  # noqa: E402
import papyrus_content.monitoring_router as mr  # noqa: E402
from papyrus_content.monitoring_router import handle_story_queue, is_story_queue_event, run_router  # noqa: E402

QUEUE_URL = "https://sqs.example/papyrus-monitoring-stories.fifo"


class FakeSqs:
    """Records what is sent to the story queue."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send_message_batch(self, QueueUrl, Entries):
        assert QueueUrl == QUEUE_URL
        self.sent += [{"body": json.loads(entry["MessageBody"]), "group": entry["MessageGroupId"], "dedup": entry["MessageDeduplicationId"]} for entry in Entries]
        return {"Successful": [{"Id": entry["Id"]} for entry in Entries]}


def plan(store, client, sqs, *, now=NOW, time_left=lambda: 1e9, spend=None, plan_id=None):
    """The daily task for the example publication, with the story queue; returns the log lines by name. With ``plan_id`` it is the follow-up of that plan."""
    endpoints = {tr.ENDPOINT.replace("abc123", "api0"): client}
    out = io.StringIO()
    with redirect_stdout(out):
        result = run_router(store, "hn", now=now.timestamp(), task="monitor-stories", appsync=lambda endpoint: endpoints[endpoint], deliver=tr.Delivery(),
                            time_left=time_left, publication_id=PUBLICATION, story_queue=(sqs, QUEUE_URL), story_transport=None,
                            monitor_stories_spend=spend or monitor_stories_spend(), plan_id=plan_id)
    lines = [json.loads(line) for line in out.getvalue().splitlines() if line.startswith('{"monitorStories"')]
    return result, {line["publicationId"]: line for line in lines}


def event_for(messages, *, receives=1):
    return {"Records": [{"eventSource": "aws:sqs", "messageId": f"m-{number}", "body": json.dumps(message["body"]), "attributes": {"ApproximateReceiveCount": str(receives)}}
                        for number, message in enumerate(messages)]}


def work(store, client, model, sqs_messages, *, receives=1, fetch=None, spend=None):
    """Hands the messages to the story worker one at a time (a FIFO queue with one group does the same); returns the log lines and the failures."""
    endpoints = {tr.ENDPOINT.replace("abc123", "api0"): client}
    out, failures = io.StringIO(), []
    spend = spend or monitor_stories_spend()
    with redirect_stdout(out):
        for message in sqs_messages:
            response = handle_story_queue(store, event_for([message], receives=receives), spend=spend, appsync=lambda endpoint: endpoints[endpoint], transport=model, explorer=None,
                                          fetch=fetch or pages(1, 2), gate_for=lambda client: __import__("test_idea_items").FakeGate())
            failures += response["batchItemFailures"]
    return [json.loads(line) for line in out.getvalue().splitlines() if line.startswith("{")], failures


@pytest.fixture
def world_of_two(monkeypatch):
    """A site with one context pack and one single item that the signals single out, and the recorder that stands in for filing a pack idea."""
    filing = FilingRecorder(monkeypatch)
    return pack_world(2, lively=(1,)), filing


def test_the_daily_task_only_plans_it_queues_each_step_and_asks_the_model_for_nothing(world_of_two):
    client, filing = world_of_two
    table, store = router(settings={PUBLICATION: PACKS_ON})
    sqs = FakeSqs()
    model = RouterModel()
    result, lines = plan(store, client, sqs)
    line = lines[PUBLICATION]
    assert line["status"] == "planned" and line["drafted"] == 0 and line["stoppedBy"] is None
    assert line["planned"]["steps"] == 2 and (line["planned"]["packs"], line["planned"]["items"]) == (1, 1) and line["planned"]["queued"] == 2
    assert [message["body"]["step"] for message in sqs.sent] == [1, 2]
    assert {message["group"] for message in sqs.sent} == {PUBLICATION}   # one message group per publication: its steps run one at a time, in order
    assert len({message["dedup"] for message in sqs.sent}) == 2
    assert model.order == [] and not filing.filed and not client.filed and not client.reviews   # nothing was drafted, filed or reviewed by the plan


def test_each_step_is_drafted_by_its_own_invocation_and_the_plan_ends_with_one_review_and_one_summary(world_of_two):
    client, filing = world_of_two
    table, store = router(settings={PUBLICATION: PACKS_ON})
    sqs = FakeSqs()
    model = RouterModel()
    plan(store, client, sqs)
    lines, failures = work(store, client, model, sqs.sent)
    assert not failures
    assert model.order == ["pack", "item"]   # the plan's order: the acceptance pack is more surprising than the item
    assert len(filing.filed) == 2 and len(client.filed) == 1
    steps = [line for line in lines if "monitorStoriesStep" in line]
    assert [(line["step"], line["kind"], line["monitorStoriesStep"], line["drafted"]) for line in steps] == [(1, "pack", "drafted", 2), (2, "item", "drafted", 1)]
    [finished] = [line for line in lines if line.get("monitorStories") == "finished"]
    assert (finished["steps"], finished["drafted"], finished["failedSteps"], finished["status"]) == (2, 3, 0, "complete")
    assert len(client.reviews) == 1   # one soft review for the plan, whatever number of steps filed ideas
    [review] = client.reviews.values()
    links = json.loads(review["links"])
    assert len(links) == 3 and review["reason"] == "3 new monitor story drafts to review" and review["id"].startswith("rr-batch-monitor-stories-run-")


def test_a_redelivered_step_is_not_drafted_twice(world_of_two):
    client, filing = world_of_two
    table, store = router(settings={PUBLICATION: PACKS_ON})
    sqs = FakeSqs()
    model = RouterModel()
    plan(store, client, sqs)
    work(store, client, model, sqs.sent)
    asked = len(model.order)
    lines, failures = work(store, client, model, sqs.sent)
    assert len(model.order) == asked and not failures and [line["storyStep"] for line in lines if "storyStep" in line] == ["already", "already"]


def test_a_failed_step_is_tried_again_by_the_queue_and_the_work_of_the_others_is_kept(world_of_two):
    client, filing = world_of_two
    table, store = router(settings={PUBLICATION: PACKS_ON})
    sqs = FakeSqs()
    model = RouterModel()
    plan(store, client, sqs)

    class Down(RouterModel):
        broken = True

        def __call__(self, url, headers, payload):
            if self.broken and payload["instructions"].startswith("You propose story ideas for a publication from a theme"):
                raise SynthesisError("the model is overloaded")
            return super().__call__(url, headers, payload)

    flaky = Down()
    lines, failures = work(store, client, flaky, sqs.sent)
    assert [failure["itemIdentifier"] for failure in failures] == ["m-0"]   # the pack's step is delivered again; the item's step was not held up by it
    assert len(client.filed) == 1 and not filing.filed
    flaky.broken = False
    lines, failures = work(store, client, flaky, sqs.sent[:1], receives=2)
    assert not failures and len(filing.filed) == 2
    assert any(line.get("monitorStories") == "finished" for line in lines)


def test_a_step_that_fails_its_last_try_leaves_a_record_so_the_plan_still_finishes(world_of_two):
    client, filing = world_of_two
    table, store = router(settings={PUBLICATION: PACKS_ON})
    sqs = FakeSqs()
    plan(store, client, sqs)

    class Down(RouterModel):
        def __call__(self, url, headers, payload):
            if payload["instructions"].startswith("You propose story ideas for a publication from a theme"):
                raise SynthesisError("the model is overloaded")
            return super().__call__(url, headers, payload)

    lines, failures = work(store, client, Down(), sqs.sent, receives=story_plan.MAXIMUM_RECEIVES)
    assert [failure["itemIdentifier"] for failure in failures] == ["m-0"]   # the queue parks it in the dead-letter queue
    [finished] = [line for line in lines if line.get("monitorStories") == "finished"]
    assert finished["status"] == "complete_with_failures" and finished["failedSteps"] == 1 and finished["drafted"] == 1


def test_the_next_days_task_waits_for_a_plan_that_is_still_running_and_then_plans_only_what_remains(world_of_two):
    client, filing = world_of_two
    table, store = router(settings={PUBLICATION: PACKS_ON})
    sqs = FakeSqs()
    plan(store, client, sqs)
    _, lines = plan(store, client, sqs, now=NOW + timedelta(days=1))
    assert lines[PUBLICATION]["status"] == "waiting" and lines[PUBLICATION]["plan"] == {"planId": lines[PUBLICATION]["plan"]["planId"], "total": 2, "done": 0}
    assert len(sqs.sent) == 2   # nothing was queued twice
    work(store, client, RouterModel(), sqs.sent)
    again = FakeSqs()
    _, lines = plan(store, client, again, now=NOW + timedelta(days=1))
    assert lines[PUBLICATION]["status"] == "planned"
    assert [message["body"]["step"] for message in again.sent] == [1]   # the item is drafted (a story draft cites it): only the pack is offered again
    first = store.get_any("hn", story_plan.entry_key(PUBLICATION, lines[PUBLICATION]["planned"]["planId"], 1))
    assert first["kind"] == "pack" 


def test_a_quiet_site_plans_nothing_and_finishes_at_once():
    table, store = router(settings={PUBLICATION: PACKS_ON})
    sqs = FakeSqs()
    client = pack_world(0, burst=0)
    _, lines = plan(store, client, sqs)
    assert lines[PUBLICATION]["planned"]["steps"] == 0 and not sqs.sent
    assert store.get_any("hn", story_plan.pointer_key(PUBLICATION))["finalized"] is True   # the next day's task is not held up by an empty plan


def test_the_vector_pass_runs_even_when_the_plan_is_waiting(world_of_two, monkeypatch):
    client, filing = world_of_two
    table, store = router(settings={PUBLICATION: PACKS_ON})
    plan(store, client, FakeSqs())
    ran = []
    import papyrus_content.monitoring_vectors as vectors

    real = vectors.run_vector_pass
    monkeypatch.setattr(vectors, "run_vector_pass", lambda *args, **kwargs: ran.append(1) or real(*args, **kwargs))
    plan(store, client, FakeSqs(), now=NOW + timedelta(days=1))
    assert ran


def test_a_router_with_no_story_queue_still_drafts_in_process(world_of_two):
    client, filing = world_of_two
    table, store = router(settings={PUBLICATION: PACKS_ON})
    out = io.StringIO()
    endpoints = {tr.ENDPOINT.replace("abc123", "api0"): client}
    from functools import partial

    from papyrus_content.monitoring_stories import run_publication

    with redirect_stdout(out):
        run_router(store, "hn", now=NOW.timestamp(), task="monitor-stories", appsync=lambda endpoint: endpoints[endpoint], deliver=tr.Delivery(), publication_id=PUBLICATION,
                   story_transport=RouterModel(), story_drafter=partial(run_publication, fetch=pages(1, 2), explorer=None), monitor_stories_spend=monitor_stories_spend())
    line = next(json.loads(l) for l in out.getvalue().splitlines() if l.startswith('{"monitorStories"'))
    assert line["drafted"] == 3 and line["status"] == "complete"


# --- what a step carries ---------------------------------------------------------------------------------------------


def test_a_pack_survives_the_trip_through_the_plan(world_of_two):
    from papyrus_content.ideas.context import load_context
    from papyrus_content.ideas.signal_queue import prepare_signal_run
    from ideas_fixtures import NOW as now

    client, _ = world_of_two
    run = prepare_signal_run(client, site=PUBLICATION, context=load_context(client, now=now), now=now, signals=None, single_items=True)
    pack = run.packs[0]
    assert story_plan.pack_from_json(json.loads(json.dumps(story_plan.pack_to_json(pack)))) == pack
    assert story_plan.decode(story_plan.encode({"a": [1, "é"]})) == {"a": [1, "é"]}


# --- a plan too big for one row ---------------------------------------------------------------------------------------------


DYNAMODB_ITEM_LIMIT = 400 * 1024


def very_large_plan(count):
    """A plan with no steps and ``count`` candidates and ratings, ids that do not compress and titles of about 80 characters (PPY-9a8072), in the shape ``QueuePlanner`` is given."""
    import random
    import uuid
    from types import SimpleNamespace

    generator = random.Random(9)
    ids = lambda: str(uuid.UUID(int=generator.getrandbits(128)))   # noqa: E731
    words = ["".join(generator.choices("abcdefghijklmnopqrstuvwxyz", k=generator.randint(3, 9))) for _ in range(3000)]
    ratings = [SimpleNamespace(reference_id=ids(), lineage_id=ids(), title=" ".join(generator.choices(words, k=11))[:80], stars=generator.randint(1, 5), status="accepted")
               for _ in range(count)]
    candidates = [SimpleNamespace(lineage_id=ids()) for _ in range(count)]
    return SimpleNamespace(steps=[], knowledge=SimpleNamespace(neighbour_cut=None), signal_run=SimpleNamespace(concept_nodes={}, inputs=SimpleNamespace(ratings=ratings)), proposals=[], candidates=candidates, context={},
                           covered=[], run={"inputs": {"ratings": count}, "duplicateCut": {"threshold": 0.5}}), ratings, candidates


def stored_row_sizes(table):
    return [len(json.dumps(row, default=str)) for row in table.items.values() if row["sk"].startswith(f"STORYPLAN#{PUBLICATION}#")]


def test_a_plan_with_a_head_far_past_400_kb_is_stored_in_rows_that_fit_and_finishes_with_every_candidate_and_rating():
    from datetime import datetime, timezone

    table, store = router(settings={PUBLICATION: PACKS_ON})
    plan_input, ratings, candidates = very_large_plan(6000)
    assert len(json.dumps({"c": [c.lineage_id for c in candidates], "r": [vars(r) for r in ratings]})) > 3 * DYNAMODB_ITEM_LIMIT   # the old head, as plain lists
    planner = story_plan.QueuePlanner(store, "hn", PUBLICATION, "plan-big", sqs=FakeSqs(), queue_url=QUEUE_URL, now=NOW.timestamp())
    planner(plan_input)
    sizes = stored_row_sizes(table)
    assert sizes and max(sizes) < DYNAMODB_ITEM_LIMIT, max(sizes)
    head = store.get_any("hn", story_plan.head_key(PUBLICATION, "plan-big"))
    assert head["ratingParts"] > 1   # the ratings did not compress into one row, so they are chunked
    assert story_plan.read_parts(store, "hn", PUBLICATION, "plan-big", "candidates", int(head["candidateParts"])) == [c.lineage_id for c in candidates]
    read_ratings = story_plan.read_parts(store, "hn", PUBLICATION, "plan-big", "ratings", int(head["ratingParts"]))
    assert [(row["referenceId"], row["title"], row["stars"]) for row in read_ratings] == [(r.reference_id, r.title, r.stars) for r in ratings]
    lines = []
    summary = story_plan.finish_if_complete(store, "hn", {"publicationId": PUBLICATION}, "plan-big", client=None, now=datetime.fromtimestamp(NOW.timestamp(), timezone.utc),
                                            emit=lines.append)
    assert summary["candidates"] == 6000 and summary["status"] == "complete", summary


def test_a_small_list_is_one_part_and_a_missing_part_row_is_an_error_not_a_shorter_plan():
    table, store = router(settings={PUBLICATION: PACKS_ON})
    plan_input, _, candidates = very_large_plan(3)
    story_plan.QueuePlanner(store, "hn", PUBLICATION, "plan-small", sqs=FakeSqs(), queue_url=QUEUE_URL, now=NOW.timestamp())(plan_input)
    assert story_plan.read_parts(store, "hn", PUBLICATION, "plan-small", "candidates", 1) == [c.lineage_id for c in candidates]
    with pytest.raises(RuntimeError):
        story_plan.read_parts(store, "hn", PUBLICATION, "plan-small", "candidates", 2)


# --- the filing error ------------------------------------------------------------------------------------------------


def test_linking_the_references_of_a_new_idea_does_not_depend_on_the_lineage_index_having_caught_up():
    """The index is eventually consistent: asked for just after the story was created it can answer with nothing, which raised 'No story found for lineage'."""
    from papyrus_content.ideas.items import file_idea_item
    from test_idea_items import draft
    from test_story_from_reference import backend, reader
    from test_story_from_reference import NOW as when

    class LaggingIndex:
        def __init__(self, inner) -> None:
            self.inner = inner

        def __getattr__(self, name):
            return getattr(self.inner, name)

        def list_by_index(self, index, key):
            return [] if index == "itemsByLineageAndVersion" else self.inner.list_by_index(index, key)

    inner = backend()
    result = file_idea_item(LaggingIndex(inner), draft(), now=when, source_text_reader=reader)
    assert result["created"] and result["linked"] == ["reference-clef"]
    assert inner.tables["SemanticRelation"]


def test_a_story_message_is_told_from_a_suggestion_message():
    story = {"Records": [{"eventSource": "aws:sqs", "body": json.dumps(story_plan.step_message("hn", "p", "plan", 1))}]}
    suggestion = {"Records": [{"eventSource": "aws:sqs", "body": json.dumps({"v": 1, "monitorId": "hn", "publicationId": "p", "referenceLineageId": "r", "contentHash": "h"})}]}
    assert is_story_queue_event(story) and not is_story_queue_event(suggestion) and not is_story_queue_event({"task": "monitor-stories"})


# --- the worker's grants -------------------------------------------------------------------------------------------------


def story_worker_policy():
    import re

    text = (Path(__file__).resolve().parents[3] / "infra" / "monitoring" / "papyrus-monitoring.yaml").read_text()
    start = text.index("  StoryWorkerRole:")
    role = text[start:text.index("\n\n  StoryWorkerFunction:", start)]
    return {(kind, field) for kind, field in re.findall(r"apis/\*/types/(Query|Mutation)/fields/(\w+)\"", role)}


FILING_AND_GATE = {("Query", name) for name in ("getItem", "getPublishedItem", "getReference", "getSemanticRelation", "itemByTenantSlug", "listItemsByLineageAndVersion", "listNewsroomSections",
                                                "listReferencesByLineageAndVersion", "getEditorialCheckSettings", "getEditorialContext", "getEditorialCheckRun", "listEditorialFeedbacks",
                                                "listEditorialPolicies", "getReviewRequest", "listItemsByParentAndOrder", "listAssignmentsByItemLineageAndCreatedAt",
                                                "listReferenceAttachmentsByReferenceLineageAndSortKey")} | {
    ("Mutation", name) for name in ("createItem", "updateItem", "createSemanticRelation", "updateSemanticRelation", "createEditorialCheckRun", "updateEditorialCheckRun",
                                    "createReviewRequest", "updateReviewRequest")}
SMALL_CONFIGURATION_TABLES = {"NewsroomSection"}   # the section vocabulary: a handful of rows, granted to the worker as listNewsroomSections


class StrictStepClient(FakeAuthoringClient):
    """The site's backend as a step sees it, with the real ``ItemStore`` and filing code on top: a table of tables that holds a lot of other Items, and that REFUSES any
    read of a whole table (``list_records``) apart from the small configuration tables, so a step that scans the site fails here as it fails with the worker's role."""

    def list_records(self, model_name):
        assert model_name in SMALL_CONFIGURATION_TABLES, f"a step listed the whole {model_name} table"
        return super().list_records(model_name)

    def list_published_item_summaries(self):
        raise AssertionError("a step listed every published item")


def many_other_items(count=120):
    """Stories people wrote, ideas the pipeline made and checklist steps, in every stage: the table a step must not read."""
    stages = ("idea", "reporting", "copywriting", "published", "spiked", "held")
    rows = []
    for number in range(count):
        rows.append({"id": f"item-other-{number}-v1", "lineageId": f"item-other-{number}", "versionState": "current", "versionNumber": 1, "type": "article",
                     "stage": stages[number % len(stages)], "title": f"Another story {number}", "status": "draft", "section": "analysis",
                     "frontMatterYaml": "title: Another\n" if number % 2 else "generated:\n  origin: monitor\n  targets: []\n"})
    rows.append({"id": "item-subtask-1-v1", "lineageId": "item-subtask-1", "versionState": "current", "versionNumber": 1, "type": "sub-task", "stage": "idea", "title": "A step"})
    return rows


def strict_world_of(world):
    """A StrictStepClient holding the monitored world's References, its sections and many other Items."""
    client = StrictStepClient()
    client.tables["Reference"] = {row["id"]: row for row in world.references}
    client.tables["NewsroomSection"] = {section["id"]: dict(section) for section in world.sections}
    client.tables["Item"] = {row["id"]: row for row in many_other_items()}
    return client


@pytest.fixture
def real_filing(monkeypatch):
    """The step files through the real ItemStore and the real ``file_idea_item`` (the daily tests' autouse fixtures replace both with recording doubles, which is how the
    scan of the Item table went unseen)."""
    monkeypatch.setattr("papyrus_content.ideas.items.ItemStore", ItemStore)


def planned_world():
    """The daily task's plan for a pack and a single item (made with the recording doubles, as the daily task's own tests do), and the steps it queued."""
    world = pack_world(2, lively=(1,))
    table, store = router(settings={PUBLICATION: PACKS_ON})
    sqs = FakeSqs()
    plan(store, world, sqs)
    return world, store, sqs


def test_a_step_never_lists_a_table_and_the_worker_role_grants_every_field_it_asks_for(monkeypatch):
    from field_recorder import FieldRecorder

    world, store, sqs = planned_world()
    monkeypatch.setattr("papyrus_content.ideas.items.ItemStore", ItemStore)
    client = strict_world_of(world)
    recorder = FieldRecorder(client)
    lines, failures = work(store, recorder, RouterModel(), sqs.sent)
    assert not failures, failures
    steps = [line for line in lines if "monitorStoriesStep" in line]
    assert [(line["kind"], line["monitorStoriesStep"]) for line in steps] == [("pack", "drafted"), ("item", "drafted")]   # the whole path ran: read, dedupe, filing, linking
    filed = [row for row in client.tables["Item"].values() if row["id"].startswith("item-idea-")]
    assert len(filed) == 3 and all(row["stage"] == "idea" for row in filed)   # two ideas from the pack and one from the item
    assert not any(call[0] == "list" and call[1] == "Item" for call in client.calls)
    assert not set(recorder.unbounded) - SMALL_CONFIGURATION_TABLES, recorder.unbounded
    granted = story_worker_policy()
    assert recorder.fields <= granted, sorted(recorder.fields - granted)
    assert not {name for _, name in recorder.fields} & {"listItems", "listItemsByStageAndUpdatedAt"}   # nor does it read the site's stories by stage: the plan handed it the ideas
    assert FILING_AND_GATE <= granted, sorted(FILING_AND_GATE - granted)
    assert not {field for _, field in granted} & {"listReferences", "listItems", "listReviewRequests", "listMessageThreads", "listSemanticNodes", "listReferencesByCurationStatusKeyAndUpdatedAt"}


def test_a_store_given_its_plans_ideas_reads_nothing_to_know_the_existing_ideas():
    client = StrictStepClient()
    client.tables["Item"] = {row["id"]: row for row in many_other_items()}
    ideas = [{"id": "item-idea-1", "title": "An idea", "summary": "", "state": "draft", "targets": "[]"}]
    assert ItemStore(client, drafts=ideas).story_drafts() == ideas and client.calls == []


def test_the_idea_rows_the_plan_reads_come_from_the_stage_indexes_not_the_item_table():
    client = StrictStepClient()
    client.tables["Item"] = {row["id"]: row for row in many_other_items()}
    from papyrus_content.ideas.items import idea_rows

    rows = idea_rows(client)   # StrictStepClient raises on list_records("Item")
    assert rows == [] or all(row["kind"] == "story_draft" for row in rows)
    assert not [call for call in client.calls if call[0] == "list"]
    assert {call[2] for call in client.calls if call[0] == "list_by_index"} == {"idea", "assignment", "reporting", "copywriting", "illustration", "typesetting", "held", "spiked"}


# --- a plan is bounded by its time, not by the corpus (PPY-a8e87b) ------------------------------------------------------------


def linked_world(count):
    """``count`` accepted, monitored References, each linked to the next by a confirmed link an editor explained, behind a client that counts what it is asked by index."""
    from collections import Counter

    from test_idea_more_than_summary import LinkedClient, link
    from test_monitor_stories import world as monitored_world, with_editors_reasons

    rows, base = monitored_world(count)

    class Counting(LinkedClient):
        reads = Counter()

        def list_by_index(self, index, key):
            self.reads[index] += 1
            return super().list_by_index(index, key)

    client = Counting(references=rows, relations=base.relations, feed=[link(first, second, state="current", score=None, note="Both cover the same vendor.")
                                                                         for first, second in zip(rows, rows[1:])])
    with_editors_reasons(client)
    return client


NEIGHBOUR_READ = "referencesByLineageAndVersion"
FEED_READ = "semanticRelationsByNewsroomFeedAndCreatedAt"


def test_the_plan_makes_no_request_for_any_neighbour_and_each_step_reads_only_its_own():
    client = linked_world(12)
    table, store = router()
    sqs = FakeSqs()
    _, lines = plan(store, client, sqs)
    assert lines[PUBLICATION]["planned"]["steps"] == 12 and client.reads[NEIGHBOUR_READ] == 0   # the 1,100 neighbours of the 2026-12-02 plan took most of its ten minutes
    feed_reads = client.reads[FEED_READ]
    assert feed_reads <= 2   # the signals' read and the plan's one read of the links: not one per step
    first = story_plan.decode(store.get_any("hn", story_plan.entry_key(PUBLICATION, lines[PUBLICATION]["planned"]["planId"], 1))["payload"])
    assert first["kind"] == "item" and first["links"]["confirmed"] and "connections" not in first   # the plan stores the item's links, not its neighbours
    work(store, client, RouterModel(), sqs.sent[:1])
    assert 0 < client.reads[NEIGHBOUR_READ] <= 2 and client.reads[FEED_READ] == feed_reads   # the step read the neighbours of its item, and no feed


def test_a_step_builds_the_connections_the_plan_used_to_store():
    client = linked_world(3)
    table, store = router()
    sqs = FakeSqs()
    plan(store, client, sqs)
    model = RouterModel()
    lines, _ = work(store, client, model, sqs.sent, fetch=pages(*range(1, 60)))
    assert len(client.filed) == 3, [{key: line[key] for key in ("step", "monitorStoriesStep", "skipped", "invalid")} for line in lines if "monitorStoriesStep" in line]
    assert any("Both cover the same vendor." in json.dumps(request) for request in model.drafting)   # the editors' explanation of a link reached the writer through the step


def written_steps(table):
    return sorted(key for batch in table.batches for key in batch if "#E#" in key)


def test_a_plan_that_has_no_time_for_its_first_write_is_stored_with_no_step_and_asks_for_a_follow_up(monkeypatch):
    monkeypatch.setattr("papyrus_content.monitoring_router.PLAN_RESERVE_SECONDS", 2e9)
    client = linked_world(4)
    table, store = router()
    sqs = FakeSqs()
    _, lines = plan(store, client, sqs)
    line = lines[PUBLICATION]
    plan_id = line["planned"]["planId"]
    assert (line["status"], line["stoppedBy"], line["planned"]["steps"], line["planned"]["unplanned"]) == ("stopped", "time", 0, 4)
    assert not sqs.sent and not written_steps(table)   # no step row and no message
    head = store.get_any("hn", story_plan.head_key(PUBLICATION, plan_id))
    assert (head["total"], head["planning"], head["stoppedBy"]) == (0, "open", "time")   # the plan is stored, still being planned
    assert store.get_any("hn", story_plan.pointer_key(PUBLICATION))["finalized"] is False
    assert story_plan.open_plan(store, "hn", PUBLICATION)["planning"] is True
    assert mr.plan_follow_ups({"monitorStories": {PUBLICATION: line}}, "hn") == [{"task": "monitor-stories", "monitorId": "hn", "publicationId": PUBLICATION, "planId": plan_id}]


def test_the_follow_up_of_a_plan_stored_with_no_step_writes_its_steps_and_the_plan_finishes(monkeypatch):
    monkeypatch.setattr("papyrus_content.monitoring_router.PLAN_RESERVE_SECONDS", 2e9)
    client = linked_world(4)
    table, store = router()
    _, lines = plan(store, client, FakeSqs())
    plan_id = lines[PUBLICATION]["planned"]["planId"]
    monkeypatch.setattr("papyrus_content.monitoring_router.PLAN_RESERVE_SECONDS", 30)   # the time is back
    follow = FakeSqs()
    _, lines = plan(store, client, follow, plan_id=plan_id)
    line = lines[PUBLICATION]
    assert line["planned"]["steps"] == 4 and line["planned"]["resumed"] is True and "continuePlan" not in line
    assert [message["body"]["step"] for message in follow.sent] == [1, 2, 3, 4]
    assert store.get_any("hn", story_plan.head_key(PUBLICATION, plan_id))["planning"] == "closed"
    logs, failures = work(store, client, RouterModel(), follow.sent, fetch=pages(*range(1, 60)))
    assert not failures and len(client.filed) == 4 and [row for row in logs if row.get("monitorStories") == "finished"]


def test_a_follow_up_of_a_plan_stored_with_no_step_that_still_has_no_time_writes_nothing_and_asks_for_none(monkeypatch):
    monkeypatch.setattr("papyrus_content.monitoring_router.PLAN_RESERVE_SECONDS", 2e9)
    client = linked_world(4)
    table, store = router()
    _, lines = plan(store, client, FakeSqs())
    plan_id = lines[PUBLICATION]["planned"]["planId"]
    before = dict(table.items)
    _, lines = plan(store, client, FakeSqs(), plan_id=plan_id)
    line = lines[PUBLICATION]
    assert (line["status"], line["stoppedBy"], line["planned"]["steps"], line["planned"]["unplanned"]) == ("stopped", "time", 0, 4)
    assert mr.plan_follow_ups({"monitorStories": {PUBLICATION: line}}, "hn") == []   # progress or stop: the next daily task resumes from the pointer
    assert [key for key in table.items if "STORYPLAN" in key[1] and key not in before] == []
    monkeypatch.setattr("papyrus_content.monitoring_router.PLAN_RESERVE_SECONDS", 30)   # the time is back
    _, lines = plan(store, client, FakeSqs(), now=NOW + timedelta(days=1))   # the next daily task finds the open plan by its pointer and continues it
    assert lines[PUBLICATION]["planned"]["planId"] == plan_id and lines[PUBLICATION]["planned"]["steps"] == 4


def test_a_plan_with_nothing_unplanned_and_no_step_asks_for_no_follow_up():
    client = linked_world(0)
    table, store = router()
    _, lines = plan(store, client, FakeSqs())
    line = lines[PUBLICATION]
    assert line["planned"]["steps"] == 0 and mr.plan_follow_ups({"monitorStories": {PUBLICATION: line}}, "hn") == []
    assert story_plan.open_plan(store, "hn", PUBLICATION) is None


def time_for_one_request(table):
    """A clock that has time until the first request of step rows has been written, and then none: the plan is stopped by the time, between two requests."""
    already = len(written_steps(table))
    return lambda: 1e9 if len(written_steps(table)) == already else 1.0


SMALL_REQUEST = 3   # steps per request here, so that the 8 stories the model can write make a plan of several requests


def test_a_plan_the_time_stops_commits_the_steps_it_wrote_and_offers_the_rest_to_the_next_plan(monkeypatch):
    monkeypatch.setattr(story_plan, "ROW_BATCH", SMALL_REQUEST)
    client = linked_world(8)
    table, store = router()
    sqs = FakeSqs()
    _, lines = plan(store, client, sqs, time_left=time_for_one_request(table))
    line = lines[PUBLICATION]
    assert (line["status"], line["stoppedBy"]) == ("stopped", "time")
    assert (line["planned"]["steps"], line["planned"]["queued"], line["planned"]["unplanned"]) == (SMALL_REQUEST, SMALL_REQUEST, 8 - SMALL_REQUEST)
    assert len(written_steps(table)) == SMALL_REQUEST == len(sqs.sent)   # every written step is queued, and no step beyond the head's total exists
    head = store.get_any("hn", story_plan.head_key(PUBLICATION, line["planned"]["planId"]))
    assert head["total"] == SMALL_REQUEST and head["stoppedBy"] == "time"
    assert story_plan.open_plan(store, "hn", PUBLICATION)["total"] == SMALL_REQUEST


def test_a_plan_larger_than_one_invocation_can_write_is_drafted_in_full_by_the_plans_that_follow_it(monkeypatch):
    monkeypatch.setattr(story_plan, "ROW_BATCH", SMALL_REQUEST)
    client = linked_world(8)
    table, store = router()
    model = RouterModel()
    sizes, day = [], 0
    while len(client.filed) < 8:
        sqs = FakeSqs()
        _, lines = plan(store, client, sqs, now=NOW + timedelta(days=day), time_left=time_for_one_request(table))   # every plan has time for one request of steps and no more
        sizes.append(lines[PUBLICATION]["planned"]["steps"])
        work(store, client, model, sqs.sent, fetch=pages(*range(1, 60)))
        day += 1
        assert day < 10, (sizes, len(client.filed))
    assert sizes == [3, 3, 2] and len({row["evidence"] for row in client.filed}) == 8   # each plan moved the work on, and no Reference was drafted twice


# --- a plan too long for one invocation continues in follow-ups (PPY-a8e87b) -------------------------------------------------------


def first_plan_of_eight(monkeypatch):
    monkeypatch.setattr(story_plan, "ROW_BATCH", SMALL_REQUEST)
    client = linked_world(8)
    table, store = router()
    sqs = FakeSqs()
    _, lines = plan(store, client, sqs, time_left=time_for_one_request(table))
    return client, table, store, sqs, lines[PUBLICATION]


def test_a_plan_the_time_stopped_asks_for_a_follow_up_with_its_id_and_an_open_head_that_no_worker_finishes(monkeypatch):
    client, table, store, sqs, line = first_plan_of_eight(monkeypatch)
    assert mr.plan_follow_ups({"monitorStories": {PUBLICATION: line}}, "hn") == [
        {"task": "monitor-stories", "monitorId": "hn", "publicationId": PUBLICATION, "planId": line["planned"]["planId"]}]
    head = store.get_any("hn", story_plan.head_key(PUBLICATION, line["planned"]["planId"]))
    assert head["planning"] == "open" and story_plan.open_plan(store, "hn", PUBLICATION)["planning"] is True
    logs, failures = work(store, client, RouterModel(), sqs.sent, fetch=pages(*range(1, 60)))
    assert not failures and not [row for row in logs if row.get("monitorStories") == "finished"]   # every step so far is done and the plan is not


def test_the_follow_up_that_finds_nothing_left_closes_the_plan_and_finishes_it_when_its_steps_are_done(monkeypatch):
    client = linked_world(3)
    table, store = router()
    sqs = FakeSqs()
    _, lines = plan(store, client, sqs)
    plan_id = lines[PUBLICATION]["planned"]["planId"]
    head_sk = story_plan.head_key(PUBLICATION, plan_id)
    store.put_any("hn", {**store.get_any("hn", head_sk), "planning": "open"})   # as if the reading of the publication had been cut short
    logs, _ = work(store, client, RouterModel(), sqs.sent, fetch=pages(*range(1, 60)))
    assert not [row for row in logs if row.get("monitorStories") == "finished"]
    _, lines = plan(store, client, FakeSqs(), plan_id=plan_id)
    line = lines[PUBLICATION]
    assert line["planned"]["steps"] == 0 and line["planned"]["resumed"] is True and "stoppedBy" not in line["planned"] and line.get("curationFlag") is not None
    assert store.get_any("hn", head_sk)["planning"] == "closed"
    assert story_plan.open_plan(store, "hn", PUBLICATION) is None
    assert store.get_any("hn", story_plan.final_key(PUBLICATION, plan_id))


def test_a_row_a_dead_invocation_wrote_beyond_the_head_is_written_again_by_the_follow_up(monkeypatch):
    client, table, store, sqs, line = first_plan_of_eight(monkeypatch)
    plan_id = line["planned"]["planId"]
    orphan = story_plan.entry_key(PUBLICATION, plan_id, SMALL_REQUEST + 1)
    store.put_any("hn", {"pk": "MONITOR#hn", "sk": orphan, "kind": "item", "subject": "item:stale", "payload": story_plan.encode({"subject": "item:stale"})})
    follow = FakeSqs()
    plan(store, client, follow, plan_id=plan_id, time_left=lambda: 1e9)
    assert [message["body"]["step"] for message in follow.sent] == list(range(SMALL_REQUEST + 1, 9))
    assert store.get_any("hn", orphan)["subject"] != "item:stale"
    assert story_plan.resume_state(store, "hn", PUBLICATION, plan_id)["head"]["total"] == 8


def test_a_follow_up_for_a_plan_that_is_gone_replaced_or_planned_in_full_does_nothing(monkeypatch):
    client, table, store, sqs, line = first_plan_of_eight(monkeypatch)
    plan_id = line["planned"]["planId"]
    before = dict(table.items)
    assert story_plan.follow_up_state(store, "hn", PUBLICATION, "no-such-plan") == ("gone", None)
    del table.items[("MONITOR#hn", story_plan.pointer_key(PUBLICATION))]   # an operator cleared the pointer, and a newer plan took it
    store.put_any("hn", {"pk": "MONITOR#hn", "sk": story_plan.pointer_key(PUBLICATION), "planId": "a-newer-plan", "total": 1, "finalized": False})
    assert story_plan.follow_up_state(store, "hn", PUBLICATION, plan_id) == ("replaced", None)
    store.put_any("hn", {"pk": "MONITOR#hn", "sk": story_plan.pointer_key(PUBLICATION), "planId": plan_id, "total": 3, "finalized": False})
    store.put_any("hn", {**store.get_any("hn", story_plan.head_key(PUBLICATION, plan_id)), "planning": "closed"})
    assert story_plan.follow_up_state(store, "hn", PUBLICATION, plan_id) == ("planned", None)
    assert [key for key in table.items if key not in before and "STORYPLAN" in key[1]] == []


def test_a_plan_id_belongs_only_to_one_publications_monitor_stories_run(monkeypatch):
    table, store = router()
    assert run_router(store, "hn", now=1, task="monitor-stories", plan_id="p")["status"] == "error"
    assert run_router(store, "hn", now=1, task="auto-accept", publication_id=PUBLICATION, plan_id="p")["status"] == "error"


def test_the_handler_starts_each_follow_up_after_the_run_released_its_lock(monkeypatch):
    started, order = [], []
    line = {"status": "stopped", "continuePlan": "plan-1"}
    monkeypatch.setattr(mr, "run_router", lambda store, monitor_id, **options: order.append("run") or {"monitorStories": {PUBLICATION: line, "quiet-site": {"status": "complete"}}, "status": "complete"})
    monkeypatch.setattr(mr, "invoke_self", lambda context, payload: order.append("invoke") or started.append(payload))
    monkeypatch.setattr(mr, "RouterStore", lambda t: None)
    for name in ("monitor_stories_spend_for", "lambda_story_transport", "lambda_openai_key", "story_queue_from_environment", "suggest_queue_from_environment"):
        monkeypatch.setattr(mr, name, lambda *args, **kwargs: None)
    monkeypatch.setitem(sys.modules, "boto3", type("B", (), {"resource": staticmethod(lambda n: type("R", (), {"Table": staticmethod(lambda t: None)})()),
                                                              "client": staticmethod(lambda n: None)}))
    monkeypatch.setenv("TABLE_NAME", "t")
    monkeypatch.setattr(mr.agent_wakes, "wake_sender", lambda: None)
    mr.handler({"task": "monitor-stories", "monitorId": "hn", "publicationId": PUBLICATION}, None)
    assert started == [{"task": "monitor-stories", "monitorId": "hn", "publicationId": PUBLICATION, "planId": "plan-1"}] and order == ["run", "invoke"]
    with pytest.raises(ValueError):
        mr.handler({"task": "monitor-stories", "monitorId": "hn", "publicationId": PUBLICATION, "planId": 7}, None)
