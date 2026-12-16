from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures/newsroom/tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from procedures.newsroom.tests.test_deploy_render_queued import DeployRenderQueuedTest, handler  # noqa: E402


def _case(context) -> DeployRenderQueuedTest:
    if getattr(context, "queued_case", None) is None:
        case = DeployRenderQueuedTest("test_a_free_lease_renders_at_once_as_before")
        case.setUp()
        context.add_cleanup(case.tearDown)
        context.queued_case = case
    return context.queued_case


@given("another projection holds the site's lease")
def lease_held(context) -> None:
    _case(context).lease.held_by_other = True


@when("the deploy render task meets it")
@given("the deploy render task met it")
def meet_lease(context) -> None:
    context.queued_answer = _case(context).deploy()


@when("the lease is free and the queued render's task runs")
def run_queued(context) -> None:
    case = _case(context)
    case.lease.held_by_other = False
    handler.handler({"projectionTask": case.scheduled[0]}, None)


@then("the deploy-render task did not fail")
def did_not_fail(context) -> None:
    assert context.queued_answer["ok"] is True, context.queued_answer


@then("the result says the render was queued")
def says_queued(context) -> None:
    answer = context.queued_answer
    assert "another projection holds the lease" in answer["queued"] and "skipped" not in answer, answer


@then("the deploy render is waiting in the build queue")
def waiting(context) -> None:
    case = _case(context)
    assert case.jobs.queued_items() == {handler.DEPLOY_RENDER_JOB} and case.shell_runs == 0
    assert [task["task"] for task in case.scheduled] == ["deploy-render-shell"], case.scheduled


@then("the drift alarm is told once")
def alarm_told(context) -> None:
    lines = [json.loads(line) for line in _case(context).printed if line.startswith("{") and "DeployRenderDrift" in line]
    assert len(lines) == 1 and lines[0]["DeployRenderDrift"] == 1 and "queued" in lines[0]["deployRender"], lines


@then("the site's shell was rendered once")
def rendered_once(context) -> None:
    assert _case(context).shell_runs == 1


@then("the item pages are queued behind it")
def item_pages(context) -> None:
    assert _case(context).projected == ["__item-pages__"]


@then("the drain order is the deploy render, then stories, then the item pages")
def order(context) -> None:
    assert handler.drain_order(handler.DEPLOY_RENDER_JOB) < handler.drain_order("story-2") < handler.drain_order(handler.ITEM_PAGES_JOB)
