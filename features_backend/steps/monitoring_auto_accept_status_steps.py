"""Auto-accept status per site (features_backend/monitoring/monitoring-auto-accept-status.feature). The pass is the real one over the fakes of reference_automatic_acceptance_steps."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "procedures" / "newsroom" / "tests"))

import monitoring_view_fixture as fx  # noqa: E402
import test_monitoring_router as tr  # noqa: E402
from papyrus_content import monitoring_view as mv  # noqa: E402
from papyrus_content.auto_accept_status import status_sk  # noqa: E402
from papyrus_content.mcp_automation_commands_test import Client, answered, as_tool, staff, AGENT  # noqa: E402
from papyrus_content.monitoring_view_cli import summarize_overview  # noqa: E402

from ideas_fixtures import NOW  # noqa: E402
from reference_automatic_acceptance_steps import add, world  # noqa: E402


def served(context, publication="anth-us"):
    """What the Monitoring view serves an editor of the publication's site: the stored rows of the monitoring table, read by key."""
    held = world(context)
    index = tr.PUBS.index(publication)
    endpoint = tr.ENDPOINT.replace("abc123", f"api{index}")
    rows = [mv._clean(dict(row)) for row in held.table.items.values() if row["pk"] == "MONITOR#hn"]
    store = fx.FakeViewStore(rows)
    out = mv.handle({"fieldName": "monitoringOverview", "arguments": {"scope": "publication"}, "identity": {"groups": ["editor"], "sub": "u1"}},
                    env={"PAPYRUS_GRAPHQL_ENDPOINT": endpoint}, store_factory=fx.only_hn(store))
    assert out.get("state") == "ready", out
    [row] = out["autoAccept"]
    context.overview, context.status = out, row
    return row


@given("another pending Reference arrives that the Cyclotron judged relevant with {percent:d}% confidence")
@when("another pending Reference arrives that the Cyclotron judged relevant with {percent:d}% confidence")
def step_another(context, percent):
    world(context).target = add(context, status="pending", actor="papyrus-monitoring-worker", verdict=percent / 100, created_days_ago=2)


@then("an editor of \"{publication}\"'s site is served an active status with {votes:d} votes, a bar of {bar:d}%, {accepted:d} accepted and {older:d} older pending")
def step_active(context, publication, votes, bar, accepted, older):
    row = served(context, publication)
    assert row["state"] == "active" and row["publicationId"] == publication, row
    assert (row["votes"], round(row["bar"] * 100), row["accepted"], row["olderPending"]) == (votes, bar, accepted, older), row


@then("an editor of \"{publication}\"'s site is served a status with {total:d} accepted in all and {last:d} in the last run")
def step_total(context, publication, total, last):
    row = served(context, publication)
    assert (row["acceptedTotal"], row["accepted"]) == (total, last), row


@then("the status counts from the time of the first run")
def step_counts_from(context):
    row = context.status
    first_run = NOW.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    assert row["trackedSince"] == first_run and row["checkedAt"] > first_run, row
    assert f"since {row['trackedSince']}" in row["summary"], row


@then('the status says "{words}"')
def step_says(context, words):
    row = getattr(context, "status", None) or served(context)
    assert words in row["summary"], (words, row["summary"])


@then('there is no status row for "{publication}"')
def step_no_row(context, publication):
    assert ("MONITOR#hn", status_sk(publication)) not in world(context).table.items


@then("an editor of \"{publication}\"'s site is told the sliding scale has not run yet")
def step_waiting(context, publication):
    row = served(context, publication)
    assert row["state"] == "waiting" and "has not run yet" in row["summary"] and "votes" not in row, row


@then("an editor of \"{publication}\"'s site is told automatic acceptance is turned off")
def step_off(context, publication):
    row = served(context, publication)
    assert row["state"] == "off" and "turned off" in row["summary"], row


@then("an editor of \"{publication}\"'s site is told the monitor delivers by a fixed rule")
def step_rule(context, publication):
    row = served(context, publication)
    assert row["state"] == "rule" and "fixed rule" in row["summary"] and "bar" not in row, row


@then('"papyrus monitors list" carries the same status row the Monitoring view serves')
def step_cli(context):
    served(context)
    client = Client(MonitoringOverview=lambda variables: answered("monitoringOverview", context.overview))
    listed = as_tool(AGENT, "monitors_list", {}, staff(client))
    assert listed["autoAccept"] == context.overview["autoAccept"], listed


@then("the monitors list over MCP carries the same status row")
def step_mcp(context):
    from features_backend.fixtures.tool_session import call_tool
    client = Client(MonitoringOverview=lambda variables: answered("monitoringOverview", context.overview))
    answer = call_tool(AGENT, "papyrus", {"command": "monitors list"}, staff=staff(client))["result"]
    assert answer["autoAccept"] == context.overview["autoAccept"], answer


@then('the command line\'s overview prints a line for "{publication}" with its bar and what would move it')
def step_overview_line(context, publication):
    text = summarize_overview(context.overview)
    line = next(line for line in text.splitlines() if line.strip().startswith(publication))
    assert "40 editor votes, bar 94%" in line and "at 53 votes it reaches 93% (13 more)" in line, line
