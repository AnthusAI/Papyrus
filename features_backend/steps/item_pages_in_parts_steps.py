from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures/newsroom/tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.publish_jobs import DONE, QUEUED  # noqa: E402
from procedures.newsroom.tests.test_publish_jobs import AsynchronousPublishTest, handler, published_story  # noqa: E402

PASS = "__item-pages__"
STOPPED_AT = "story-5"


def _harness(context) -> AsynchronousPublishTest:
    """The publish-jobs unit tests' harness: moto's lock table, the fake newsroom client, recorders in place of the page builds."""
    case = AsynchronousPublishTest("test_the_publish_answers_with_a_job_and_builds_nothing_itself")
    case.setUp()
    context.add_cleanup(case.tearDown)
    case.addCleanup = context.add_cleanup   # the replaced item-pages build is undone with the scenario
    case.fake_item_pages(stop_at=STOPPED_AT)
    return case


def _invocation(seconds: float):
    return SimpleNamespace(get_remaining_time_in_millis=lambda: seconds * 1000)


@given("a site that keeps build records, with an item-pages pass waiting")
def step_pass_waiting(context) -> None:
    context.parts_case = _harness(context)
    handler.schedule_item_pages(None)
    context.pass_task = context.parts_case.scheduled[0]


@when("the pass runs in a function with no time to spare")
def step_pass_out_of_time(context) -> None:
    result = handler.handler({"projectionTask": context.pass_task}, _invocation(handler.DRAIN_RESERVE_SECONDS))
    assert result["ok"], result


@then("the lease is let go normally")
def step_lease_released(context) -> None:
    lease = context.parts_case.lease
    assert lease.depth == 0 and lease.holds == 1, (lease.depth, lease.holds)


@then("the pass waits in the queue to go on after the last item it rendered")
def step_pass_paused(context) -> None:
    status = context.parts_case.jobs_status(PASS)
    assert (status["state"], status.get("resumeAfter")) == (QUEUED, STOPPED_AT), status
    assert PASS in context.parts_case.jobs.queued_items()


@then("a fresh function is asked to go on with it")
def step_handed_on(context) -> None:
    assert context.parts_case.scheduled[-1] == {"task": "drain"}, context.parts_case.scheduled


@when("that function runs with time to spare")
def step_next_part(context) -> None:
    handler.handler({"projectionTask": {"task": "drain"}}, _invocation(900))


@then("it goes on after that item and the pass is done")
def step_pass_done(context) -> None:
    assert context.parts_case.item_page_parts == [None, STOPPED_AT], context.parts_case.item_page_parts
    assert context.parts_case.jobs_status(PASS)["state"] == DONE


@when("a publish asks for the pass again while it waits part way")
def step_asked_again(context) -> None:
    context.tasks_before = len(context.parts_case.scheduled)
    handler.schedule_item_pages("story-1")


@then("no second pass is started")
def step_no_second(context) -> None:
    assert len(context.parts_case.scheduled) == context.tasks_before, context.parts_case.scheduled
    assert context.parts_case.jobs_status(PASS).get("resumeAfter") == STOPPED_AT, "the part already done is kept"


@when("the pass is finished")
def step_pass_finished(context) -> None:
    handler.handler({"projectionTask": {"task": "drain"}}, _invocation(900))


@then("it waits in the queue to run again from the first item")
def step_rerun_queued(context) -> None:
    status = context.parts_case.jobs_status(PASS)
    assert status["state"] == QUEUED and "resumeAfter" not in status and "rerun" not in status, status
    assert PASS in context.parts_case.jobs.queued_items()


@then("the pass is done after a part from where it stopped and one whole pass")
def step_rerun_done(context) -> None:
    assert context.parts_case.item_page_parts == [None, STOPPED_AT, None], context.parts_case.item_page_parts
    assert context.parts_case.jobs_status(PASS)["state"] == DONE


@given("a story queued after it")
def step_story_after(context) -> None:
    published_story(context.parts_case.client, "story-2")
    context.parts_case.queue("story-2")


@when("the queue is built")
def step_drain(context) -> None:
    handler.handler({"projectionTask": {"task": "drain"}}, None)


@when("the pass's own task runs")
def step_pass_task(context) -> None:
    handler.handler({"projectionTask": context.pass_task}, None)


@given("the next item-pages part fails")
def step_part_fails(context) -> None:
    patcher = mock.patch.object(handler, "project_item_pages", side_effect=RuntimeError("GraphQL request failed: 10000 millis"))
    patcher.start()
    context.add_cleanup(patcher.stop)
    context.tasks_before = len(context.parts_case.scheduled)


@then("the pass is asked for again as an item-pages task, never as a story")
def step_retried_as_pass(context) -> None:
    retries = context.parts_case.scheduled[context.tasks_before:]
    assert {"task": "item-pages"} in retries, retries
    assert not any(task.get("itemId") == PASS for task in retries), retries


@then("the story is built first and the pass after it")
def step_story_first(context) -> None:
    assert context.parts_case.projected == ["story-2", PASS], context.parts_case.projected


@given("a site that keeps build records where a story takes five minutes to build")
def step_slow_site(context) -> None:
    context.parts_case = _harness(context)
    clock = SimpleNamespace(now=0.0)
    case = context.parts_case

    def slow_project(projection, item_id, unpublished=False):
        clock.now += 300
        return case.project(projection, item_id, unpublished)

    for patcher in (mock.patch.object(handler, "time", SimpleNamespace(monotonic=lambda: clock.now, time=lambda: 1_000_000.0 + clock.now)), mock.patch.object(handler, "project", side_effect=slow_project)):
        patcher.start()
        context.add_cleanup(patcher.stop)


@given("three stories published, the second and third queued behind the first")
def step_three_stories(context) -> None:
    case = context.parts_case
    for item_id in ("story-2", "story-3"):
        published_story(case.client, item_id)
    case.publish("story-1")
    case.queue("story-2")
    case.queue("story-3")


@when("the first story's build runs in a fifteen-minute function")
def step_first_build(context) -> None:
    handler.handler({"projectionTask": context.parts_case.scheduled[0]}, _invocation(900))


@then("it builds the first two stories and leaves the third queued")
def step_two_built(context) -> None:
    case = context.parts_case
    assert case.projected == ["story-1", "story-2"], case.projected
    assert case.jobs_status("story-3")["state"] == QUEUED
    assert "story-3" in case.jobs.queued_items()
