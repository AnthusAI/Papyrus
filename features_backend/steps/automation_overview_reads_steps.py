"""An automation's overview reads its runs in batches and only what it shows (features_backend/agents/automation-overview-reads.feature)."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

TESTS = Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"
sys.path.insert(0, str(TESTS))
import automation_fixture as fx  # noqa: E402
from fake_client import FakeAuthoringClient  # noqa: E402
from papyrus_content import automations as au  # noqa: E402

ATTACHMENTS = "modelAttachmentsByOwnerRoleAndSortKey"


class OneAtATime(FakeAuthoringClient):
    get_many = None
    index_many = None


def overview(client, **kwargs):
    return au.automation_history(au.read_record(fx.automation_row()), reader=au.MonitoringReader(fx.FakeMonitoringTable()), client=client, **kwargs)


@given("a site whose TTAB automation has recent runs and one run started outside it")
def site(context):
    context.client = fx.site_client()
    context.baseline = [run["sourceId"] for run in overview(fx.site_client())["runs"]]


@given("the site's backend cannot batch reads")
def cannot_batch(context):
    context.client = OneAtATime({"ProcedureRun": fx.site_client().tables["ProcedureRun"].values()})


@when("an editor opens the TTAB automation's overview")
def opens(context):
    context.refusal = None
    try:
        context.result = overview(context.client)
    except au.AutomationError as error:
        context.refusal = str(error)


@when("an editor opens the TTAB automation's overview showing {limit:d} run")
def opens_limited(context, limit):
    context.result = overview(context.client, limit=limit)


@then("the runs were read in {count:d} batched request")
def one_batch(context, count):
    assert [call[0] for call in context.client.calls].count("get_many") == count, context.client.calls


@then("no run's attachments were listed one run at a time")
def no_single_listing(context):
    assert not [call for call in context.client.calls if call[0] == "list_by_index" and call[1] == ATTACHMENTS], context.client.calls


@then("the outside run's attachments were listed")
def outside_listed(context):
    assert any("run-outside" in call[2] for call in context.client.calls if call[0] == "index_many" and call[1] == ATTACHMENTS)


@then("no attachments were listed for a run the overview cuts")
def none_cut(context):
    shown = {run["runId"] for run in context.result["runs"]} | {run["runId"] for run in context.result["outsideRuns"]}
    listed = {run_id for call in context.client.calls if call[0] == "index_many" and call[1] == ATTACHMENTS for run_id in call[2]}
    assert listed <= shown, (listed, shown)


@then("the overview is refused saying it cannot read runs in batches")
def refused(context):
    assert context.refusal and "cannot read runs in batches" in context.refusal, context.refusal


@then("no run was read on its own")
def not_alone(context):
    assert not [call for call in context.client.calls if call[0] == "get"], context.client.calls
