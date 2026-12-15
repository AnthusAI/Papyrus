from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures/newsroom/tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import mcp_story_commands_test as connector  # noqa: E402
from procedures.newsroom.tests import test_rerender_jobs as support  # noqa: E402

KEY = "rerender#story#story-1#purge#"


def ask_site(context, answer: dict) -> None:
    context.site = connector.Site(refreshSitePages=json.dumps({"ok": True, "operation": "site_rerender_pages", **answer}))


@given("a site that schedules page re-renders as jobs")
def step_schedules(context) -> None:
    ask_site(context, {"scheduled": True, "jobKey": KEY, "job": {"jobId": "job-1", "state": "queued"}})


@given("a site whose re-render job failed because the projection lease was held")
def step_failed(context) -> None:
    reason = "Projection lease for the site is held by another projection"
    ask_site(context, {"jobKey": KEY, "job": {"state": "failed", "error": reason, "rendered": {"ok": False, "count": 0, "errors": [reason]}}})


@given("a site whose re-render job is still running")
def step_running(context) -> None:
    ask_site(context, {"jobKey": KEY, "job": {"state": "running"}})


@when("an agent refreshes the page of the Story over the connector")
def step_refresh(context) -> None:
    context.answer = connector.staff(context.site).story_refresh_page(connector.EDITOR, lineageId="story-1")


@when("an agent asks how the page re-render of the Story ended")
def step_status(context) -> None:
    context.answer = connector.staff(context.site).story_page_status(connector.EDITOR, lineageId="story-1", jobKey=KEY)


@then("the answer names the job key and the command that says how it ended")
def step_names_key(context) -> None:
    assert context.answer["jobKey"] == KEY and "papyrus stories page status story-1 --job-key" in context.answer["check"], context.answer


@then("the connector asked the site once and did not ask how the job stood")
def step_asked_once(context) -> None:
    payloads = [json.loads(variables["input"]) for query, variables in context.site.requests if "refreshSitePages(" in query]
    assert len(payloads) == 1 and "jobStatus" not in payloads[0], payloads


@then('the state is "{state}"')
def step_state(context, state: str) -> None:
    assert context.answer["state"] == state, context.answer


@then("the reason mentions the projection lease")
def step_reason(context) -> None:
    assert "lease" in context.answer["reason"].lower(), context.answer


@given("a function invocation with {seconds:d} seconds left")
def step_invocation(context, seconds: int) -> None:
    context.lambda_context = mock.Mock(get_remaining_time_in_millis=lambda: seconds * 1000)
    context.asked = []


@when("a scheduled page re-render task starts")
def step_task(context) -> None:
    handler, service = support.handler, support.FakeService(support.WROTE)
    with mock.patch.object(handler, "refresh_service", side_effect=lambda client, who="x", lease_wait=None: context.asked.append(lease_wait) or service), \
            mock.patch.object(handler, "publish_jobs_from_environment", return_value=None):
        handler.run_page_refresh_rerender_task(object(), {"scope": "story", "storyLineageId": support.LINEAGE, "invalidate": False}, context.lambda_context)


@then("it waits for the projection lease for the time left less the drain reserve")
def step_waits(context) -> None:
    assert abs(context.asked[0] - (900 - support.handler.DRAIN_RESERVE_SECONDS)) < 2, context.asked
