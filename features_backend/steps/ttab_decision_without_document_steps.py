"""A TTAB decision with no document yet (features_backend/monitoring/ttab-decision-without-document.feature)."""
from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
import test_monitoring_ttab as tt  # noqa: E402
from test_monitoring_router import FakeTable  # noqa: E402
from papyrus_content.monitoring_cloud import DynamoStore, run_collection  # noqa: E402

WAITING = tt.decision(None, 91286343, "FVDED, LLC v. Faded Culture Studio LLC", "Opposition Dismissed")
POSTED = {**WAITING, "documentId": "/legal-proceeding/91286343/decision/OPP_30.pdf"}


@given("the TTAB monitor is due and its search lists two decisions with documents and one decided proceeding with no document")
def due(context):
    context.monitor_table, context.rows = FakeTable(), [tt.WEMBY, tt.OVERLAND, WAITING]
    context.monitor_table.put_item(tt.TTAB_CONFIG)


def collect(context, now):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        context.result = run_collection(DynamoStore(context.monitor_table), "ttab", fetch=lambda url, body: tt.search_response(*context.rows), now=now)
    context.log = out.getvalue()


@when("the TTAB monitor collects")
@given("the TTAB monitor has collected")
def collects(context):
    collect(context, tt.NOW)


@when("the Reading Room lists the document of that proceeding and the monitor collects again")
def collects_again(context):
    context.rows = [tt.WEMBY, tt.OVERLAND, POSTED]
    collect(context, tt.NOW + 2 * tt.DAY)


@then("the check is complete with {count:d} new decisions and no errors")
@then("the check is complete with {count:d} new decision and no errors")
def complete(context, count):
    assert context.result["status"] == "complete" and context.result["new"] == count and not context.result.get("errors"), context.result


@then("the monitor's log names the proceeding that has no document")
def logged(context):
    lines = [json.loads(line) for line in context.log.splitlines() if line.startswith("{")]
    assert any(line.get("monitor") == "ttab_decision_without_document" and line["proceedings"] == ["91286343"] for line in lines), context.log
