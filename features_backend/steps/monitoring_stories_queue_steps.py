"""The monitor-stories queue (features_backend/monitoring/monitoring-stories-queue.feature). The model, the pages, the backends and the queue are fakes."""
from __future__ import annotations

import json
import os
import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))
sys.path.insert(0, str(REPO_ROOT / "procedures" / "newsroom" / "tests"))

import test_monitor_stories_queue as queue  # noqa: E402
from monitor_stories_spend_fixture import SiteOfRecord, monitor_stories_spend  # noqa: E402
from papyrus_content.spend_brake_test import HaltableTable  # noqa: E402
import test_monitoring_stories as tms  # noqa: E402
from ideas_fixtures import NOW, reference  # noqa: E402
from test_monitor_stories import MonitorClient, StoryModel, decision, pages, provenance, with_editors_reasons  # noqa: E402

from papyrus_content.ideas import story_plan  # noqa: E402
from papyrus_content.ideas.synthesis import SynthesisError  # noqa: E402


def state(context):
    return context.queue


class FlakyModel(StoryModel):
    """Fails the first drafting request while ``broken`` is set."""

    broken = False

    def __call__(self, url, headers, payload):
        if self.broken and not self.requests:
            self.requests.append(payload)
            raise SynthesisError("the model is overloaded")
        return super().__call__(url, headers, payload)


@given('a router with the publication "{publication}", the story queue and no monitorStories setting')
def step_router(context, publication):
    os.environ["PAPYRUS_GRAPHQL_AUTH"] = "iam"
    from unittest import mock

    from fake_idea_store import FakeIdeaStore
    from test_idea_items import FakeGate

    mock.patch("papyrus_content.ideas.gate.HumanusGate.for_client", classmethod(lambda cls, client, **options: FakeGate())).start()
    mock.patch("papyrus_content.ideas.items.ItemStore", lambda client, **options: FakeIdeaStore(client, gate=options.get("gate"))).start()
    context.add_cleanup(mock.patch.stopall)
    table, store = tms.router((publication,))
    context.queue = SimpleNamespace(table=table, store=store, publication=publication, sqs=queue.FakeSqs(), model=FlakyModel(), lines=[], plans=[], failures=[], logs=[],
                                    client=MonitorClient(references=[], incoming={}, relations={}, sections=("Analysis", "Tools")), taken=0,
                                    ledger=HaltableTable(), site=SiteOfRecord(), clock=[NOW])
    held = context.queue
    held.spend = monitor_stories_spend(ledger=held.ledger, site=held.site, clock=lambda: held.clock[0])   # one site, one ledger and one clock for every run of a scenario


def add(client, count, status="accepted", monitor="hn"):
    for _ in range(count):
        number = len(client.references) + 1
        row = reference(number, status=status, days_ago=number)
        client.references.append(row)
        provenance(row, monitor)
        client.relations[row["lineageId"]] = [decision(row, 0.5)]


@given('{count:d} accepted References for the queued run')
def step_accepted(context, count):
    add(state(context).client, count, "accepted", "hn")


@given("the model fails on the first story")
def step_model_fails(context):
    state(context).model.broken = True


def plan_clock(held):
    """The time the router has for this plan: all there is, unless the scenario limits it."""
    return held.limit(held) if getattr(held, "limit", None) else (lambda: 1e9)


@when("the router plans its daily monitor stories")
def step_plan(context):
    held = state(context)
    with_editors_reasons(held.client)
    _, lines = queue.plan(held.store, held.client, held.sqs, now=held.clock[0], spend=held.spend, time_left=plan_clock(held))
    held.lines.append(lines[held.publication])


@when("the router plans its daily monitor stories the next day")
def step_plan_next_day(context):
    held = state(context)
    held.next_sqs = queue.FakeSqs()
    held.clock[0] = held.clock[0] + timedelta(days=1)
    _, lines = queue.plan(held.store, held.client, held.next_sqs, now=held.clock[0], spend=held.spend, time_left=plan_clock(held))
    held.lines.append(lines[held.publication])


def work(held, messages, receives=1):
    logs, failures = queue.work(held.store, held.client, held.model, messages, receives=receives, fetch=pages(*range(1, 60)), spend=held.spend)
    held.logs += logs
    held.failures += failures


@when("the story worker takes every step off the queue")
def step_work(context):
    held = state(context)
    work(held, held.sqs.sent)


@when("the story worker takes every step off the queue again")
def step_work_again(context):
    held = state(context)
    work(held, held.sqs.sent)


@when("the story worker takes every step off the queue on its last try")
def step_work_last(context):
    held = state(context)
    work(held, held.sqs.sent, receives=story_plan.MAXIMUM_RECEIVES)


@when("the story worker takes only the first step off the queue")
def step_work_first(context):
    held = state(context)
    work(held, held.sqs.sent[:1])


@when("the story worker takes every remaining step off the queue")
def step_work_rest(context):
    held = state(context)
    work(held, held.sqs.sent[1:])


@when("the model recovers and the story worker takes step 1 again")
def step_recover(context):
    held = state(context)
    held.model.broken = False
    held.failures = []
    work(held, held.sqs.sent[:1], receives=2)


@when("a fourth accepted Reference arrives")
def step_fourth(context):
    add(state(context).client, 1)


@given("the story index answers nothing for a story created a moment ago")
def step_lagging(context):
    from test_story_from_reference import backend

    inner = backend()

    class Lagging:
        def __getattr__(self, name):
            return getattr(inner, name)

        def list_by_index(self, index, key):
            return [] if index == "itemsByLineageAndVersion" else inner.list_by_index(index, key)

    context.lagging = SimpleNamespace(inner=inner, client=Lagging())


@when('an idea is filed for the Reference "{lineage}"')
def step_file_idea(context, lineage):
    from test_idea_items import draft
    from test_story_from_reference import NOW as when_, reader

    from papyrus_content.ideas.items import file_idea_item

    context.lagging.error = None
    try:
        context.lagging.result = file_idea_item(context.lagging.client, draft(), now=when_, source_text_reader=reader)
    except ValueError as error:
        context.lagging.error = error


@then("no story draft is filed and the model is not asked")
def step_nothing(context):
    held = state(context)
    assert not held.client.filed and not held.model.requests, (len(held.client.filed), len(held.model.requests))


@then('{count:d} steps are on the story queue, in the message group "{group}"')
def step_on_queue(context, count, group):
    held = state(context)
    assert len(held.sqs.sent) == count and {message["group"] for message in held.sqs.sent} == {group}, held.sqs.sent


@then('the log line for "{publication}" says planned {count:d} steps and stoppedBy none')
def step_planned_line(context, publication, count):
    line = state(context).lines[-1]
    assert line["status"] == "planned" and line["planned"]["steps"] == count and line["stoppedBy"] is None and line["drafted"] == 0, line


@then("{count:d} story drafts are filed by the workers, one per Reference")
def step_filed(context, count):
    client = state(context).client
    assert len(client.filed) == count, len(client.filed)
    assert len({json.loads(row["evidence"])["source"] for row in client.filed}) == count and all("example" in json.loads(row["evidence"])["source"] for row in client.filed)


@then("one soft review request holds the {count:d} ideas")
def step_review(context, count):
    client = state(context).client
    assert len(client.reviews) == 1, len(client.reviews)
    [review] = client.reviews.values()
    assert len(json.loads(review["links"])) == count, review["links"]


@then("the worker logs that the plan finished with {drafted:d} drafted and no failed step")
def step_finished(context, drafted):
    [finished] = [line for line in state(context).logs if line.get("monitorStories") == "finished"]
    assert finished["drafted"] == drafted and finished["failedSteps"] == 0 and finished["status"] == "complete", finished


@then("the worker logs that the plan finished with {drafted:d} drafted and {failed:d} failed step")
def step_finished_failed(context, drafted, failed):
    [finished] = [line for line in state(context).logs if line.get("monitorStories") == "finished"]
    assert finished["drafted"] == drafted and finished["failedSteps"] == failed and finished["status"] == "complete_with_failures", finished


@then("the model was asked to draft {count:d} stories in all")
def step_asked(context, count):
    assert len(state(context).model.drafting) == count, len(state(context).model.drafting)


@then("the queue is asked to deliver step {step:d} again and {count:d} story draft is filed")
def step_redeliver(context, step, count):
    held = state(context)
    assert [failure["itemIdentifier"] for failure in held.failures] == [f"m-{step - 1}"] or len(held.failures) == 1, held.failures
    assert len(held.client.filed) == count


@then('the log line for "{publication}" says the earlier plan is still being drafted')
def step_waiting(context, publication):
    line = state(context).lines[-1]
    assert line["status"] == "waiting" and line["plan"]["done"] == 0, line


@then("the second plan has {count:d} step")
def step_second_plan(context, count):
    line = state(context).lines[-1]
    assert line["status"] == "planned" and line["planned"]["steps"] == count, line


@then('the idea is filed and linked to "{lineage}" and no "No story found for lineage" error is raised')
def step_linked(context, lineage):
    held = context.lagging
    assert held.error is None, held.error
    assert held.result["created"] and held.result["linked"] == [lineage]


@then("the worker handled {count:d} steps, one invocation each, and logs that the plan finished with {drafted:d} drafted and no failed step")
def step_one_each(context, count, drafted):
    held = state(context)
    assert len([line for line in held.logs if "monitorStoriesStep" in line]) == count == len(held.sqs.sent)
    step_finished(context, drafted)


@given("the site holds {count:d} other Items in every stage, and refuses to list a table")
def step_strict(context, count):
    held = state(context)
    held.strict_items = count


@when("the story worker takes every step off the queue and files for real")
def step_work_for_real(context):
    from unittest import mock

    from field_recorder import FieldRecorder

    held = state(context)
    held.strict = queue.strict_world_of(held.client)
    held.strict.tables["Item"] = {row["id"]: row for row in queue.many_other_items(held.strict_items)}
    held.recorder = FieldRecorder(held.strict)
    with mock.patch("papyrus_content.ideas.items.ItemStore", queue.ItemStore):   # the real class, imported before the scenario replaced it
        logs, failures = queue.work(held.store, held.recorder, held.model, held.sqs.sent, fetch=pages(*range(1, 60)), spend=held.spend)
    held.logs += logs
    held.failures += failures
    assert not failures, (failures, logs)


@then("{count:d} ideas are filed as Items at the idea stage")
def step_items_filed(context, count):
    filed = [row for row in state(context).strict.tables["Item"].values() if row["id"].startswith("item-idea-")]
    assert len(filed) == count and all(row["stage"] == "idea" for row in filed), filed


@then("no step read a whole table")
def step_no_scan(context):
    held = state(context)
    assert not set(held.recorder.unbounded) - queue.SMALL_CONFIGURATION_TABLES, held.recorder.unbounded


@then("every field the steps asked of the site is granted to the story worker's role")
def step_granted(context):
    held = state(context)
    granted = queue.story_worker_policy()
    assert held.recorder.fields <= granted, sorted(held.recorder.fields - granted)


@then("the story worker's role grants no listing of Items or of review requests")
def step_no_list_grant(context):
    assert not {field for _, field in queue.story_worker_policy()} & {"listItems", "listReviewRequests"}


@then("the plan's head row holds the existing ideas")
def step_head(context):
    held = state(context)
    plan_id = held.sqs.sent[0]["body"]["planId"]
    head = held.store.get_any("hn", story_plan.head_key(held.publication, plan_id))
    assert isinstance(story_plan.decode(head["proposals"]), list)


@then("no step asked for the site's stories by stage")
def step_no_stage_read(context):
    assert not {name for _, name in state(context).recorder.fields} & {"listItems", "listItemsByStageAndUpdatedAt"}


@given("a plan of {count:d} candidates and {ratings:d} ratings, far more than one table row can hold")
def step_very_large_plan(context, count, ratings):
    assert count == ratings
    held = state(context)
    held.big, held.big_ratings, held.big_candidates = queue.very_large_plan(count)


@when("the router stores the plan")
def step_store_big_plan(context):
    held = state(context)
    story_plan.QueuePlanner(held.store, "hn", held.publication, "plan-big", sqs=queue.FakeSqs(), queue_url=queue.QUEUE_URL, now=NOW.timestamp())(held.big)


@then("no row of the plan is near DynamoDB's 400 KB item limit")
def step_rows_fit(context):
    sizes = queue.stored_row_sizes(state(context).table)
    assert sizes and max(sizes) < queue.DYNAMODB_ITEM_LIMIT, max(sizes)


@then("the ratings are held in more than one row")
def step_chunked(context):
    held = state(context)
    assert held.store.get_any("hn", story_plan.head_key(held.publication, "plan-big"))["ratingParts"] > 1


@then("the worker that finishes the plan reads back all {count:d} candidates and all {ratings:d} ratings")
def step_read_back(context, count, ratings):
    from datetime import timezone

    held = state(context)
    head = held.store.get_any("hn", story_plan.head_key(held.publication, "plan-big"))
    read = lambda name, parts: story_plan.read_parts(held.store, "hn", held.publication, "plan-big", name, int(parts))   # noqa: E731
    assert read("candidates", head["candidateParts"]) == [item.lineage_id for item in held.big_candidates]
    assert [row["referenceId"] for row in read("ratings", head["ratingParts"])] == [rating.reference_id for rating in held.big_ratings]
    summary = story_plan.finish_if_complete(held.store, "hn", {"publicationId": held.publication}, "plan-big", client=None, now=NOW.astimezone(timezone.utc), emit=lambda line: None)
    assert summary["candidates"] == count and summary["status"] == "complete", summary


@given("{count:d} accepted References for the queued run, each linked to the next")
def step_linked(context, count):
    state(context).client = queue.linked_world(count)


@then("the plan asked for no neighbour of any item and stored each item's links with its step")
def step_no_neighbour(context):
    held = state(context)
    assert held.client.reads[queue.NEIGHBOUR_READ] == 0, held.client.reads
    held.feed_reads = held.client.reads[queue.FEED_READ]
    plan_id = held.lines[-1]["planned"]["planId"]
    first = story_plan.decode(held.store.get_any("hn", story_plan.entry_key(held.publication, plan_id, 1))["payload"])
    assert first["links"]["confirmed"] and "connections" not in first, first


@then("that step read the neighbours of its own item and did not read the link feed again")
def step_step_reads_own(context):
    held = state(context)
    assert 0 < held.client.reads[queue.NEIGHBOUR_READ] <= 2 and held.client.reads[queue.FEED_READ] == held.feed_reads, held.client.reads


@given("the router has no time left for a plan to write")
@when("the router has no time left for a plan to write")
def step_no_time(context, ):
    from unittest import mock

    state(context).reserve_patch = mock.patch("papyrus_content.monitoring_router.PLAN_RESERVE_SECONDS", 2e9)
    state(context).reserve_patch.start()


@when("the router has its time again")
def step_time_again(context):
    state(context).reserve_patch.stop()


@then("no step is queued and the plan is stored with no step, still being planned")
def step_stored_without_step(context):
    held = state(context)
    plan_id = held.lines[0]["planned"]["planId"]
    head = held.store.get_any("hn", story_plan.head_key(held.publication, plan_id))
    pointer = held.store.get_any("hn", story_plan.pointer_key(held.publication))
    assert not held.sqs.sent and not [key for key in held.table.items if "#E#" in key[1]], held.table.items.keys()
    assert (head["total"], head["planning"], pointer["planId"], pointer["finalized"]) == (0, "open", plan_id, False), (head, pointer)
    assert story_plan.open_plan(held.store, "hn", held.publication)["planning"] is True


@then("nothing of the plan is stored and no step is queued")
def step_nothing_stored(context):
    held = state(context)
    assert not held.sqs.sent and not [key for key in held.table.items if "STORYPLAN" in key[1] or "storyPlan" in key[1]], held.table.items.keys()
    assert story_plan.open_plan(held.store, "hn", held.publication) is None


@then('the log line for "{publication}" says stopped by time with {count:d} steps left unplanned')
def step_stopped_unplanned(context, publication, count):
    line = state(context).lines[-1]
    assert (line["status"], line["stoppedBy"], line["planned"]["steps"], line["planned"]["unplanned"]) == ("stopped", "time", 0, count), line


@given("a plan writes {size:d} steps to a request, and has the time for one request")
def step_small_requests(context, size):
    from unittest import mock

    mock.patch.object(story_plan, "ROW_BATCH", size).start()
    state(context).limit = lambda held: queue.time_for_one_request(held.table)


@then('the log line for "{publication}" says stopped by time with {planned:d} steps planned and {left:d} left unplanned')
def step_stopped_prefix(context, publication, planned, left):
    line = state(context).lines[-1]
    assert (line["status"], line["stoppedBy"], line["planned"]["steps"], line["planned"]["unplanned"]) == ("stopped", "time", planned, left), line


@when("the router plans and the story worker drafts, day after day, until nothing is left")
def step_day_after_day(context):
    held = state(context)
    held.sizes = []
    for _ in range(10):
        if len(held.client.filed) == 8:
            break
        held.sqs = queue.FakeSqs()
        with_editors_reasons(held.client)
        _, lines = queue.plan(held.store, held.client, held.sqs, now=held.clock[0], spend=held.spend, time_left=plan_clock(held))
        held.lines.append(lines[held.publication])
        held.sizes.append(lines[held.publication]["planned"]["steps"])
        work(held, held.sqs.sent)
        held.clock[0] = held.clock[0] + timedelta(days=1)


@then("the plans had {sizes} steps")
def step_plan_sizes(context, sizes):
    wanted = [int(part) for part in sizes.replace(" and ", ",").split(",")]
    assert state(context).sizes == wanted, state(context).sizes


@then("the second plan has {count:d} steps of the {left:d} that were left, and is stopped by time again")
def step_second_prefix(context, count, left):
    line = state(context).lines[-1]
    assert (line["status"], line["planned"]["steps"], line["candidates"]) == ("stopped", count, left), line


# --- the follow-ups of a plan the time stopped (PPY-a8e87b; features_backend/monitoring/monitoring-stories-continuation.feature) ---------


def follow_ups_of(held):
    """What the router's handler would start after the last run: the payloads ``plan_follow_ups`` makes of the last result."""
    from papyrus_content.monitoring_router import plan_follow_ups

    return plan_follow_ups({"monitorStories": {held.publication: held.lines[-1]}}, "hn")


def run_follow_up(held, plan_id):
    with_editors_reasons(held.client)
    _, lines = queue.plan(held.store, held.client, held.sqs, now=held.clock[0], spend=held.spend, time_left=plan_clock(held), plan_id=plan_id)
    held.lines.append(lines[held.publication])


def plan_rows(held):
    return {key: json.dumps(value, default=str, sort_keys=True) for key, value in held.table.items.items() if any(word in key[1] for word in ("STORYPLAN", "STORYDONE", "storyPlan"))}


@then("a follow-up for that plan is asked for")
def step_follow_up_asked(context):
    held = state(context)
    [payload] = follow_ups_of(held)
    assert payload == {"task": "monitor-stories", "monitorId": "hn", "publicationId": held.publication, "planId": held.lines[0]["planned"]["planId"]}, payload


@then("no follow-up is asked for")
def step_no_follow_up(context):
    assert follow_ups_of(state(context)) == []


@when("the follow-ups run until none is asked for")
def step_follow_ups_until_none(context):
    held = state(context)
    held.sizes = [held.lines[0]["planned"]["steps"]]
    for _ in range(20):
        asked = follow_ups_of(held)
        if not asked:
            break
        run_follow_up(held, asked[0]["planId"])
        held.sizes.append(held.lines[-1]["planned"]["steps"])
    else:
        raise AssertionError("the follow-ups never ended")


@when("the follow-up runs")
def step_follow_up_runs(context):
    held = state(context)
    run_follow_up(held, held.lines[0]["planned"]["planId"])


@when("the follow-up for that plan runs again")
def step_follow_up_again(context):
    held = state(context)
    held.before = (plan_rows(held), len(held.table.batches), len(held.sqs.sent))
    run_follow_up(held, held.lines[0]["planned"]["planId"])


@then("the invocations wrote {sizes} steps of one plan")
def step_invocation_sizes(context, sizes):
    held = state(context)
    assert held.sizes == [int(part) for part in sizes.replace(" and ", ",").split(",")], held.sizes
    assert {line["planned"]["planId"] for line in held.lines} == {held.lines[0]["planned"]["planId"]}, [line["planned"]["planId"] for line in held.lines]


def queued_steps(held):
    return [(message["body"]["planId"], message["body"]["step"]) for message in held.sqs.sent]


@then("the story queue holds steps 1 to {last:d} of that one plan, each once")
def step_queue_holds(context, last):
    held = state(context)
    assert queued_steps(held) == [(held.lines[0]["planned"]["planId"], number) for number in range(1, last + 1)], queued_steps(held)
    assert len({message["dedup"] for message in held.sqs.sent}) == last


@then("the plan has not finished")
def step_not_finished(context):
    assert not [line for line in state(context).logs if line.get("monitorStories") == "finished"]


@then("the log line for \"{publication}\" says it continued the plan of the first run, with {count:d} steps planned")
def step_continued(context, publication, count):
    held = state(context)
    line = held.lines[-1]
    assert line["planned"]["planId"] == held.lines[0]["planned"]["planId"] and line["planned"]["resumed"] is True and line["planned"]["steps"] == count, line


@then("the story queue holds steps 1 to {last:d} of that one plan, each once, across both runs")
def step_queue_holds_across(context, last):
    held = state(context)
    sent = held.sqs.sent + held.next_sqs.sent
    assert sorted(message["body"]["step"] for message in sent) == list(range(1, last + 1)) and len({message["body"]["planId"] for message in sent}) == 1, sent


@given("the router has time for the vector pass and nothing after it")
def step_vector_only(context):
    from unittest import mock

    import papyrus_content.ideas.context as context_module
    import papyrus_content.monitoring_vectors as vectors

    held = state(context)
    done = []
    real_pass, real_context = vectors.run_vector_pass, context_module.load_context

    def vector_pass(*args, **kwargs):
        try:
            return real_pass(*args, **kwargs)
        finally:
            done.append(True)

    mock.patch.object(vectors, "run_vector_pass", vector_pass).start()
    held.load_context = mock.patch.object(context_module, "load_context", wraps=real_context).start()
    held.limit = lambda held: (lambda: 1.0 if done else 1e9)


@then("the plan did not read the site's context")
def step_context_not_read(context):
    assert state(context).load_context.call_count == 0


@then('the log line for "{publication}" says it stopped by time before the context')
def step_stopped_before_context(context, publication):
    line = state(context).lines[-1]
    assert (line["status"], line["stoppedBy"], line["planned"]["stage"], line["planned"]["steps"]) == ("stopped", "time", "context", 0), line


@then("the follow-up wrote no row, queued no step and says the plan has finished")
def step_follow_up_nothing_finished(context):
    nothing_new(state(context), "the plan has finished")


def nothing_new(held, reason):
    line = held.lines[-1]
    assert (line["status"], line["reason"]) == ("complete", reason), line
    assert (plan_rows(held), len(held.table.batches), len(held.sqs.sent)) == held.before, "the follow-up changed the plan's rows or the queue"
