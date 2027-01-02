"""A waiting monitor item can be closed on purpose (features_backend/agents/skip-trigger-row.feature)."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
from papyrus_content.trigger_skip import SkipRefused, skip_trigger_row  # noqa: E402
from test_procedure_runner import TriggerTable  # noqa: E402

PROVENANCE = {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "anthropic", "agentProduct": "claude-code", "modelName": "claude-sonnet-5-5",
              "modelVersionStatus": "unavailable"}
SOURCES = {"deferred": ("1-A", "deferred"), "refused": ("2-B", "notRunnable"), "started": ("3-C", "started"), "completed": ("4-D", "completed")}


class ConditionalTable(TriggerTable):
    def update_item(self, Key, UpdateExpression, ExpressionAttributeNames, ExpressionAttributeValues, ConditionExpression=None, **_):
        item = self.items[(Key["pk"], Key["sk"])]
        if ConditionExpression and item["status"] != ExpressionAttributeValues[":was"]:
            raise RuntimeError("ConditionalCheckFailedException")
        for name, value in (("status", ":skipped"), ("reason", ":reason"), ("skippedBy", ":by"), ("skippedAt", ":at"), ("skippedProvenance", ":prov")):
            item[name] = ExpressionAttributeValues[value]


def row_of(context, kind):
    return context.skip_table.items[("MONITOR#ttab", f"TRIGGER#distinctive#distinctive.ttab.ruling-analysis#{SOURCES[kind][0]}")]


@given("the TTAB monitor has trigger rows for four rulings: one deferred, one refused by the runner, one started and one completed")
def rows(context):
    context.skip_table = ConditionalTable()
    for source, status in SOURCES.values():
        context.skip_table.put_item({"pk": "MONITOR#ttab", "sk": f"TRIGGER#distinctive#distinctive.ttab.ruling-analysis#{source}", "sourceId": source,
                                     "procedureKey": "distinctive.ttab.ruling-analysis", "status": status})
    context.refusal = None


def skip(context, source, reason, apply=True):
    context.refusal = None
    try:
        context.result = skip_trigger_row(context.skip_table, "ttab", source, reason, actor="agent: claude-sonnet-5-5", provenance=PROVENANCE,
                                          now="2026-12-12T15:00:00Z", apply=apply)
    except SkipRefused as error:
        context.refusal = str(error)


@when('an agent skips the {kind} ruling with the reason "{reason}"')
def skips(context, kind, reason):
    skip(context, SOURCES[kind][0], reason)


@when("an agent skips the deferred ruling with no reason")
def no_reason(context):
    skip(context, SOURCES["deferred"][0], "")


@when("an agent dry-runs skipping the deferred ruling")
def dry(context):
    skip(context, SOURCES["deferred"][0], "Analyzed by hand", apply=False)


@when("an agent skips a ruling the monitor never delivered")
def unknown(context):
    skip(context, "9-Z", "No such ruling")


@then('the row says skipped with that reason')
def skipped(context):
    assert context.refusal is None, context.refusal
    kind = "deferred" if context.result["sourceId"] == "1-A" else "refused"
    row = row_of(context, kind)
    assert row["status"] == "skipped" and row["reason"].startswith("Analyzed by hand-started run"), row


@then("the row records who skipped it, when, and the agent's provenance")
def recorded(context):
    row = row_of(context, "deferred")
    assert row["skippedBy"] == "agent: claude-sonnet-5-5" and row["skippedAt"] == "2026-12-12T15:00:00Z" and row["skippedProvenance"]["actorKind"] == "agent"


@then("the row still says {status}")
def still(context, status):
    kind = next(kind for kind, (_, was) in SOURCES.items() if was == status)
    assert row_of(context, kind)["status"] == status


@then("the skip is refused saying the row is {status}, not waiting")
def refused_status(context, status):
    assert context.refusal and f"is {status}, not waiting" in context.refusal, context.refusal


@then("the skip is refused saying it needs a reason")
def refused_reason(context):
    assert context.refusal and "needs a reason" in context.refusal


@then("the skip is refused saying there is no trigger row")
def refused_missing(context):
    assert context.refusal and "no trigger row" in context.refusal
