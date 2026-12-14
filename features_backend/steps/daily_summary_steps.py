"""The daily summary list (features_backend/announcements/daily-summary.feature, PPY-3b928d): the weekly assembler's scenarios over a list whose cadence is daily."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import newsletter_assembler_steps as assembler_steps  # noqa: E402

DAILY_KEY = "roundup:daily:2026-11-18"


@given('a daily list that sends at 07:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "{rung}"')
def daily_list(context, rung):
    assembler_steps._open(context, rung, "delivery", list_id="daily", cadence="daily", send_at={"time": "07:00"}, key=DAILY_KEY, now="2026-11-17T21:00:00Z")


def _row(context):
    return assembler_steps._issue_row(context)


@then("the coming issue is not approved by anybody")
def not_approved(context):
    assert not context.deliveries.is_approved(_row(context)), _row(context)


@then('the coming issue may not go at "{moment}" because "{why}"')
def may_not_go(context, moment, why):
    ok, reason = context.deliveries.releasable(_row(context), moment)
    assert not ok and reason == why, (ok, reason)


@then('the coming issue may go at "{moment}"')
def may_go(context, moment):
    ok, reason = context.deliveries.releasable(_row(context), moment)
    assert ok, reason


@when('the person "{who}" stops the coming issue')
def stops(context, who):
    announcement = context.announcements.by_dedupe_key(context.asm_key)
    context.stopped_key = context.asm_key
    context.announcements.cancel(announcement, by=who, now=context.now)


@then("the coming issue is withdrawn and will not go")
def withdrawn(context):
    announcement = context.announcements.by_dedupe_key(context.stopped_key)
    assert announcement["state"] == "cancelled", announcement
    rows = context.deliveries.for_announcement(announcement["id"])
    assert rows and all(row["state"] == "withdrawn" for row in rows), rows
    assert not context.deliveries.releasable(rows[-1], "2026-11-19T00:00:00Z")[0]


@when('the person "{who}" approves the coming issue as it stands')
def approves(context, who):
    row = _row(context)
    context.deliveries.approve(row, version=int(row["version"]), by=who, now=context.now)


@then("the Delivery's words are the only document of the coming issue")
def only_document(context):
    entry = context.asm_lists["lists"]["daily"]
    row = _row(context)
    assert entry["workingDocument"] == "delivery" and "issueType" not in entry, entry
    assert context.deliveries.text(row), row
