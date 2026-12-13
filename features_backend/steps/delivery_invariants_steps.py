"""The invariant checks on an Announcement's Deliveries (features_backend/announcements/delivery-invariants.feature, PPY-9922b2).

They run over the same fake backend and words store as the other Delivery specs, and over the real ``invariants.check`` with the attempt guard's own test for the words.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import step, then

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content.announcements import invariants, records  # noqa: E402
from papyrus_content.announcements.attempts import Attempts  # noqa: E402
from papyrus_content.announcements.deliveries import Plan  # noqa: E402

from announcement_records_steps import delivery_row  # noqa: E402


def flags(context):
    return [row for row in context.backend.rows("ReviewRequest") if row["mode"] == "flag"]


@step('the superseded generation {generation:d} of "{channel:Q}" "{account:Q}" is back in the due index')
def back_in_due_index(context, generation, channel, account):
    row = delivery_row(context, channel, account, generation)
    assert row["state"] == "superseded", row["state"]
    context.backend.update_record("Delivery", {"id": row["id"], "dueKey": records.due_key(), "dueAt": "2026-11-17T09:00:00Z"})


@step('generation {generation:d} of "{channel:Q}" "{account:Q}" is written with the words "{words}" and no link to the generation below it')
def unlinked_generation(context, generation, channel, account, words):
    old = delivery_row(context, channel, account, generation - 1)
    plan = Plan(channel=channel, account_id=account, approval=old["approval"], approval_policy=old["approvalPolicy"], text=words)
    context.deliveries.create(old["announcementId"], plan, release_at=old["releaseAt"], by="crash", now=context.now, generation=generation)


@step('a wake checks the Announcement of the Delivery "{channel:Q}" "{account:Q}"')
@step('a wake checks the Announcement of the Delivery "{channel:Q}" "{account:Q}" again')
def wake_checks(context, channel, account):
    announcement = delivery_row(context, channel, account)["announcementId"]
    context.writes_before = len(context.backend.writes)
    context.report = invariants.check(context.deliveries, announcement, words_problem=Attempts(context.deliveries).words_refusal, now=context.now)


@then("the check changed nothing")
def changed_nothing(context):
    assert len(context.backend.writes) == context.writes_before, context.backend.writes[context.writes_before:]
    assert context.report.findings == [], context.report.as_record()


@then('the check finished the correction of generation {older:d} by generation {newer:d} of "{channel:Q}" "{account:Q}"')
def finished(context, older, newer, channel, account):
    ids = (delivery_row(context, channel, account, older)["id"], delivery_row(context, channel, account, newer)["id"])
    assert [found.deliveries for found in context.report.fixed if found.kind == invariants.FINISHED_CORRECTION] == [ids], context.report.as_record()


@then('the check wrote the supersedes relation of generation {newer:d} of "{channel:Q}" "{account:Q}"')
def wrote_relation(context, newer, channel, account):
    assert [found.kind for found in context.report.fixed] == [invariants.WROTE_RELATION], context.report.as_record()


@then('the check took generation {generation:d} of "{channel:Q}" "{account:Q}" out of the due index')
def took_out(context, generation, channel, account):
    row = delivery_row(context, channel, account, generation)
    assert [(found.kind, found.deliveries) for found in context.report.fixed] == [(invariants.CLEARED_DUE, (row["id"],))], context.report.as_record()


@then("the check flagged nothing")
def flagged_nothing(context):
    assert context.report.flagged == [] and flags(context) == [], (context.report.as_record(), flags(context))


@then('exactly 1 flag names generation {older:d} and generation {newer:d} of "{channel:Q}" "{account:Q}"')
def flag_names_both(context, older, newer, channel, account):
    ids = (delivery_row(context, channel, account, older)["id"], delivery_row(context, channel, account, newer)["id"])
    found = [row for row in flags(context) if all(delivery in row["reason"] + row["ask"] for delivery in ids)]
    assert len(found) == 1 and found[0]["state"] == "open", flags(context)
    assert [finding.deliveries for finding in context.report.flagged] == [ids], context.report.as_record()


@then('exactly 1 flag says the words of the Delivery "{channel:Q}" "{account:Q}" cannot go out because "{why:Q}"')
def flag_says_words(context, channel, account, why):
    row = delivery_row(context, channel, account)
    found = [flag for flag in flags(context) if json.loads(flag["subject"]) == {"type": "delivery", "id": row["id"]} and why in flag["reason"]]
    assert len(found) == 1, flags(context)


@then('Needs attention on Today lists {count:d} flag naming generation {older:d} and generation {newer:d} of "{channel:Q}" "{account:Q}"')
def attention_lists(context, count, older, newer, channel, account):
    from papyrus_content import review_requests, today_attention

    ids = (delivery_row(context, channel, account, older)["id"], delivery_row(context, channel, account, newer)["id"])
    open_requests = [review_requests.read_review(row) for row in flags(context) if row["state"] == "open"]
    listed = today_attention.needs_attention([], [], open_requests, "America/New_York", "2026-11-17")
    named = [line for line in listed if all(delivery in line["reason"] + str(line["ask"]) for delivery in ids)]
    assert len(named) == count, listed
    assert all(line["mark"] and line["modeWords"] == "Flag" for line in named), named
