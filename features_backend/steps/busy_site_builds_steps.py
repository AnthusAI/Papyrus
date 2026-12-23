"""Steps for features_backend/platform/busy-site-builds.feature, over the publish-job fakes of procedures/newsroom/tests/test_publish_jobs.py."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures/newsroom/tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from procedures.newsroom.tests.test_publish_jobs import AsynchronousPublishTest, handler  # noqa: E402


@given("a Story was published while another build held the site")
def published(context) -> None:
    case = AsynchronousPublishTest("test_a_retry_that_finds_the_site_still_busy_leaves_the_story_queued_and_is_not_a_failure")
    case.setUp()
    context.add_cleanup(case.tearDown)
    context.add_cleanup(case.doCleanups)
    case.publish()
    case.lease.held_by_other = True
    context.busy_case = case


@when("its build finds the site busy, and so does the retry")
def busy_twice(context) -> None:
    case = context.busy_case
    with case.assertRaises(handler.ProjectionTaskFailed):
        handler.handler({"projectionTask": case.scheduled[0]}, None)
    context.retry_answer = handler.handler({"projectionTask": case.scheduled[0]}, None)


@then("the retry is not a failure and the Story is still queued")
def still_queued(context) -> None:
    assert context.retry_answer == {"ok": True, "queued": True}, context.retry_answer
    assert context.busy_case.jobs.queued_items() == {"story-1"}


@then("the Story's pages are built once the site is free")
def built(context) -> None:
    case = context.busy_case
    case.lease.held_by_other = False
    handler.handler({"projectionTask": {"task": "drain"}}, None)
    assert case.projected == ["story-1"] and case.jobs.queued_items() == set(), case.projected


@when("its build finds the site busy making that same Story")
def busy_with_it(context) -> None:
    case = context.busy_case
    jobs = handler.publish_jobs_from_environment()   # with the clock the function reads
    jobs.take("story-1")
    jobs.start("story-1", case.scheduled[0]["jobId"])
    context.retry_answer = handler.handler({"projectionTask": case.scheduled[0]}, None)


@then("the task ends without a failure and the Story is not built twice")
def covered(context) -> None:
    assert context.retry_answer["ok"] is True and context.busy_case.jobs.queued_items() == set(), context.retry_answer


@when('a "{item_type}" record is saved')
def record_saved(context, item_type: str) -> None:
    from papyrus_content.projection.draft_trigger import draft_preview_task

    row = {"id": f"item-{item_type}-1-v1", "lineageId": f"item-{item_type}-1", "versionState": "current", "metadata": "{}"}
    assert draft_preview_task(None, {**row, "type": "article"}), "a Story's change must still ask for one"
    context.preview_task = draft_preview_task(None, {**row, "type": item_type})


@then("no draft preview is asked for")
def no_preview(context) -> None:
    assert context.preview_task is None, context.preview_task
