"""Steps for site-freshness-alerts.feature: the freshness check runs on a recording in-memory lock table; the wiring and the catalog are read
as data. The CDK resources themselves are synthesised by scripts/test-freshness-alarms.ts."""
from __future__ import annotations

import json
import re
from pathlib import Path

from behave import given, then, when
import yaml

from papyrus_content.projection.freshness import ITEM_PAGES_JOB, check, metric_line
from papyrus_content.projection.publish_jobs import JOB_INFIX, QUEUE_SUFFIX, PublishJobs

ROOT = Path(__file__).resolve().parents[2]
BUCKET = "site-bucket"
NOW = 2_000_000_000.0
FUNCTION = "amplify-site-content-actions"


class RecordingTable:
    """The lock table's items by key; records every call, so a scenario can say what was read and how."""

    def __init__(self) -> None:
        self.items: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []

    def get_item(self, Key, ConsistentRead=False):  # noqa: N803 - boto3's names
        self.calls.append(("GetItem", Key["publication"]))
        found = self.items.get(Key["publication"])
        return {"Item": dict(found)} if found is not None else {}

    def __getattr__(self, name):
        def refuse(*_args, **_kwargs):
            raise AssertionError(f"the freshness check called {name}; it may only GetItem")
        return refuse


def _site(context) -> RecordingTable:
    context.lock_table = RecordingTable()
    context.lock_table.items[f"{BUCKET}{QUEUE_SUFFIX}"] = {"publication": f"{BUCKET}{QUEUE_SUFFIX}", "items": set()}
    return context.lock_table


def _job(table: RecordingTable, item_id: str, **fields) -> None:
    key = f"{BUCKET}{JOB_INFIX}{item_id}"
    table.items[key] = {"publication": key, "jobId": f"job-{item_id}", "itemId": item_id, **fields}


def _ago(minutes: float) -> float:
    return NOW - minutes * 60


@given("a site whose publish-job ledger has no build waiting")
def step_quiet(context):
    _site(context)


@given("a site whose item-pages pass finished {minutes:d} minutes ago")
def step_pass_done(context, minutes):
    table = _site(context)
    _job(table, ITEM_PAGES_JOB, state="done", requestedAt=_ago(minutes + 20), startedAt=_ago(minutes + 10), finishedAt=_ago(minutes), updatedAt=_ago(minutes))


@given('a site with a Story "{item_id}" queued for its pages {minutes:d} minutes ago and never started')
def step_queued(context, item_id, minutes):
    table = _site(context)
    table.items[f"{BUCKET}{QUEUE_SUFFIX}"]["items"] = {item_id}
    # Lease-held retries touch a queued job (updatedAt) without building it: still late.
    _job(table, item_id, state="queued", requestedAt=_ago(minutes), updatedAt=_ago(1))


@given("a site whose item-pages pass was requested {requested:d} minutes ago and started its latest part {started:d} minutes ago")
def step_pass_progress(context, requested, started):
    table = _site(context)
    _job(table, ITEM_PAGES_JOB, state="running", requestedAt=_ago(requested), startedAt=_ago(started), updatedAt=_ago(started), resumeAfter="story-0400")


@given("a site whose item-pages pass was requested {minutes:d} minutes ago and failed")
def step_pass_failed(context, minutes):
    table = _site(context)
    _job(table, ITEM_PAGES_JOB, state="failed", requestedAt=_ago(minutes), startedAt=_ago(minutes - 5), finishedAt=_ago(minutes - 30), updatedAt=_ago(minutes - 30))


@when("the freshness check runs")
def step_run(context):
    context.lock_table.calls.clear()
    context.result = check(PublishJobs(context.lock_table, BUCKET), clock=lambda: NOW)
    context.metric = json.loads(metric_line(context.result, FUNCTION))


@then("the oldest unfinished build has waited {minutes:d} minutes")
def step_oldest(context, minutes):
    assert context.result["oldestMinutes"] == minutes, context.result


@then("the freshness metric line reports {minutes:d} minutes and {count:d} unfinished builds for the content-actions function")
def step_metric(context, minutes, count):
    line = context.metric
    directive = line["_aws"]["CloudWatchMetrics"][0]
    assert directive["Namespace"] == "Papyrus/Projection" and directive["Dimensions"] == [["FunctionName"]]
    assert {metric["Name"] for metric in directive["Metrics"]} == {"UnbuiltPublishMinutes", "UnbuiltPublishes", "UnbuiltStoryMinutes", "UnbuiltStories", "ItemPagesPassMinutes"}
    assert line["FunctionName"] == FUNCTION
    assert line["UnbuiltPublishMinutes"] == minutes and line["UnbuiltPublishes"] == count, line


@then('the waiting builds name "{item_id}"')
def step_names(context, item_id):
    assert [entry["itemId"] for entry in context.result["waiting"]] == [item_id], context.result
    assert context.metric["freshness"]["waiting"][0]["itemId"] == item_id


@then("that is at or above the alarm's threshold of {threshold:d} minutes")
def step_threshold(context, threshold):
    source = (ROOT / "amplify/publication/freshness-alarms.ts").read_text()
    assert re.search(rf"export const UNBUILT_MINUTES_THRESHOLD = {threshold};", source)
    assert context.result["oldestMinutes"] >= threshold


@then('the lock table was read only with GetItem, for the build queue, the item-pages pass and "{item_id}"')
def step_reads(context, item_id):
    assert {operation for operation, _key in context.lock_table.calls} == {"GetItem"}
    assert sorted(key for _operation, key in context.lock_table.calls) == sorted(
        [f"{BUCKET}{QUEUE_SUFFIX}", f"{BUCKET}{JOB_INFIX}{ITEM_PAGES_JOB}", f"{BUCKET}{JOB_INFIX}{item_id}"]
    ), context.lock_table.calls


@given("the site backend source")
def step_source(context):
    context.backend = (ROOT / "amplify/site-backend.ts").read_text()
    context.alarms_source = (ROOT / "amplify/publication/freshness-alarms.ts").read_text()
    context.catalog = yaml.safe_load((ROOT / "infra/monitoring/alarm-catalog.yaml").read_text())


@then("each site with a projection gets the dead-letter growth alarm and the published-pages freshness check")
def step_wired(context):
    block = context.backend.split("if (s3ProjectionPublication !== undefined) {", 1)[1].split("\n  }\n", 1)[0]
    assert "addProjectionDeadLetterGrowthAlarm(" in block and "addPublishedPagesFreshness(" in block, block
    assert "if (!sharedTier) {" in block, "the shared tier names its own alarms (shared-stack/alarms.ts)"
    assert not re.search(r"addAlarmAction|addOkAction|alarmActions", context.alarms_source), "the alarms have no action: the operator listener hears them"


@then("the operator catalog explains the freshness alarm, the dead-letter growth alarm and the scheduled-publishing dead-letter alarm by name")
def step_catalog(context):
    names = {
        "PublishedPagesBehindAlarm": "amplify-d1abc-main-branch-1a2b3c-sitefreshness0A1B2C3D-XYZ-PublishedPagesBehindAlarm1234ABCD-Q1w2E3r4",
        "ProjectionDeadLetterGrowthAlarm": "amplify-d1abc-main-branch-1a2b3c-s3projection7F93AA9D-XYZ-ProjectionDeadLetterGrowthAlarm1234ABCD-Q1w2E3r4",
        "ScheduledPublishingDeadLetterAlarm": "amplify-d1abc-main-branch-1a2b3c-data7552DF31-XYZ-ScheduledPublishingDeadLetterAlarm62279AB8-Q1w2E3r4",
    }
    for construct, alarm_name in names.items():
        entry = next((e for e in context.catalog["alarms"] if re.match(e["pattern"], alarm_name)), None)
        assert entry is not None and construct in entry["pattern"], f"no catalog entry for {construct}"
        assert re.match(entry["pattern"], alarm_name).group("site") == "d1abc"
        assert entry["what"] and entry["impact"] and entry["next"]
