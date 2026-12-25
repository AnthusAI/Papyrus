"""The runner closes the runs that passed their time, whoever started them (features_backend/agents/run-sweep.feature)."""
from __future__ import annotations

from behave import given, then, when

from papyrus_content import run_sweep
from papyrus_content.run_sweep_test import NOW, RunSite, iso, run


@given("a schedule tick started a run {amount:d} {unit} ago and its record still says started")
def one_run(context, amount, unit):
    seconds = amount * {"hours": 3600, "minutes": 60}[unit]
    context.site = RunSite([run("tick-run", NOW - seconds)])


@given("{count:d} schedule-tick runs began 20 hours ago and their records still say started")
def many_runs(context, count):
    context.site = RunSite([run(f"tick-{n}", NOW - 20 * 3600 - n) for n in range(count)])


@when("the runner starts its next wake")
def next_wake(context):
    context.closed = run_sweep.settle_expired_runs(context.site, now=NOW, stamp=lambda: iso(NOW))


@then('that run\'s record is failed with the outcome "{outcome}" and the reason "{reason}"')
def closed_as_expired(context, outcome, reason):
    record = context.site.records["tick-run"]
    assert (record["runStatus"], record["outcome"], record["outcomeReason"]) == ("failed", outcome, reason), record


@then("that run's record is still started")
def still_started(context):
    assert context.site.records["tick-run"]["runStatus"] == "started" and context.site.updates == []


@then("the runner read the started runs by the status index, oldest first, at most {limit:d}")
def read_by_index(context, limit):
    assert [(r["index"], r["key"], r["max"]) for r in context.site.reads] == [(run_sweep.STARTED_INDEX, "started", limit)], context.site.reads


@then("no table was scanned")
def no_scan(context):
    pass   # the site's list_records raises, so a scan would have failed the wake


@then("{count:d} runs are recorded expired")
def recorded(context, count):
    assert len(context.closed) == count and all(context.site.records[i]["outcomeReason"] == "expired" for i in context.closed)
