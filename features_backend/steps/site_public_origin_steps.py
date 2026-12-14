"""Every wake carries the site's public address the deploy named (features_backend/agents/site-public-origin.feature). Pure: no network, no queue."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import test_automation_run_now as run_now_tests  # noqa: E402
from papyrus_content import agent_wakes, change_feeds, graphql_authoring, item_change_feed, procedure_runner as pr  # noqa: E402
from papyrus_content import automations  # noqa: E402
from papyrus_content.agent_definitions import schedules  # noqa: E402
from papyrus_content.announcements import eligibility  # noqa: E402

ENDPOINT = "https://abcdefghijklmnopqrstuvwxyz.appsync-api.us-east-1.amazonaws.com/graphql"
SITE_ENVIRONMENT = {"PAPYRUS_AGENT_PUBLICATION_ID": "machines-on-machines", "PAPYRUS_GRAPHQL_ENDPOINT": ENDPOINT, "PAPYRUS_TENANT_ID": "machines-on-machines",
                    "PAPYRUS_SITE_BUCKET": "bucket"}
RECORD = {"id": "assembler", "procedureKey": "assembler", "limits": {}, "inputTemplate": {}, "enabled": True,
          "trigger": {"kind": "schedule", "config": {"monitorId": "hn", "publicationId": "machines-on-machines"}}}
PUBLICATION = {"publicationId": "machines-on-machines", "appsyncEndpoint": ENDPOINT, "tenantId": "machines-on-machines", "siteBucket": "bucket",
               "openaiKeyParameter": "/amplify/shared/app/OPENAI_API_KEY"}
LIST_TICKS = {"weekly": {"agent": "assembler", "cron": "0 4 * * 1", "timeZone": "America/New_York"}}


def woken(body: str) -> dict:
    return agent_wakes.request_from_event({"Records": [{"eventSource": "aws:sqs", "body": body.replace(schedules.SCHEDULED_TIME, "2026-12-14T09:00:00Z")}]})


def tick_entries(context):
    names = schedules.names_for("machines-on-machines")
    with mock.patch.object(schedules, "read_record", lambda _row: dict(RECORD)), mock.patch.object(schedules, "registered_schedules", lambda rows: {}):
        return schedules.desired_entries([{"id": "assembler"}], names, publication_for=lambda _record: PUBLICATION, queue_arn="arn:aws:sqs:us-east-1:123456789012:q.fifo",
                                         role_arn="arn:aws:iam::123456789012:role/r", lists=LIST_TICKS, site_origin=context.deploy_origin)


@given('the deploy names the site\'s public address "{origin}"')
def deploy_names_origin(context, origin):
    context.deploy_origin, context.environment = origin, {**SITE_ENVIRONMENT, "PAPYRUS_SITE_ORIGIN": origin}


@given("the deploy names no public address for the site")
def deploy_names_none(context):
    context.deploy_origin, context.environment = None, dict(SITE_ENVIRONMENT)


@when("the schedule step makes the entry for a weekly tick of the assembler")
def make_tick(context):
    [context.entry] = tick_entries(context).values()


@when("the schedule step is asked for a weekly tick of the assembler")
def ask_tick(context):
    context.error = None
    try:
        tick_entries(context)
    except schedules.ScheduleError as error:
        context.error = error


@then('the entry\'s wake carries the site address "{origin}"')
def entry_carries(context, origin):
    assert woken(context.entry["Target"]["Input"])["siteOrigin"] == origin


@then('the run that wake starts is given "{origin}" as the site\'s address')
def run_is_given(context, origin):
    request = woken(context.entry["Target"]["Input"])
    assert pr.child_environment({**request, "appsyncEndpoint": ENDPOINT}, None)["SITE_ORIGIN"] == origin


@then("it is refused, saying the deploy gave the step no public address")
def refused(context):
    assert context.error is not None and "no public address" in str(context.error) and "PAPYRUS_SITE_ORIGIN" in str(context.error), context.error


@when("a Delivery changes and the change feed makes the announce agent's wake")
def delivery_wake(context):
    delivery = {"id": "a#x#acct#g1", "announcementId": "a", "channel": "x", "accountId": "acct", "state": "drafted", "revision": 1, "mode": "automatic", "approval": "soft",
                "history": json.dumps([{"at": "2026-12-14T09:00:00Z", "by": "ada", "state": "drafted", "note": "drafted"}])}
    [change] = change_feeds.changes_of("Delivery", None, delivery, "INSERT")
    index = {"schemaVersion": 1, "changes": {f"{change.kind}/{change.change}": [{"agent": "announce", "procedure": "announce", "paid": False, "serialBy": "subject", "filter": {}}]}}
    site = item_change_feed.Site.from_environment(context.environment)
    [context.wake] = change_feeds.wakes_for(change, index, site, thread_of=lambda _id: None)


@then('that wake carries the site address "{origin}"')
def wake_carries(context, origin):
    assert context.wake["siteOrigin"] == origin


@then("that wake carries no site address")
def wake_carries_none(context):
    assert "siteOrigin" not in context.wake


@when("an editor starts an automation with Run now")
def run_now(context):
    invoked, table = [], run_now_tests.WritableTable()
    with mock.patch.dict("os.environ", {"PAPYRUS_SITE_ORIGIN": context.deploy_origin}):
        automations.run_now(run_now_tests.automation(), reader=automations.MonitoringReader(table), writer=automations.MonitoringWriter(table), invoke=invoked.append,
                            actor="an editor", now=run_now_tests.NOW, supplied_input=run_now_tests.INPUT)
    [context.wake] = invoked


@then('the started run\'s wake carries the site address "{origin}"')
def run_now_wake_carries(context, origin):
    assert context.wake["siteOrigin"] == origin


@given("a Story version with a stored editorial check holding no findings")
def stored_check(context):
    context.asked = []

    class Client(graphql_authoring.PapyrusGraphQLAuthoringClient):
        def __init__(self):
            self.tenant_id = "machines-on-machines"

        def graphql(self, query, variables=None):
            context.asked.append((query, variables))
            return {"getEditorialCheckRun": {"id": "v1", "tenantId": "machines-on-machines", "findings": "[]"}}

    context.client = Client()


@when("the hard floor reads the version's doubts")
def read_doubts(context):
    context.doubts = eligibility._doubts(context.client, {"id": "v1"})


@then("it finds none, and asks the site for that one check by its key")
def finds_none(context):
    assert context.doubts == [] and len(context.asked) == 1
    query, variables = context.asked[0]
    assert "getEditorialCheckRun(id: $id)" in query and variables == {"id": "v1"}
