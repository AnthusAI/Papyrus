"""Quiet hours and spacing for an every-item list (features_backend/announcements/quiet-hours.feature, PPY-769d1b).

The site, its list settings, its announcement records and the Story wake are those of list-cadence.feature (list_cadence_steps.py). The email channel is the fake channel of the
attempt specs (it dedupes on the event id like Caducus), reached through ``send_due_email``, the step that sends what is due."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import list_cadence_steps as cadence  # noqa: E402
from papyrus_content.announcements import records  # noqa: E402
from papyrus_content.announcements.attempts_fakes import FakeChannel  # noqa: E402
from papyrus_content.announcements.email_delivery import send_due_email  # noqa: E402
from papyrus_content.announcements.spend import SpendLedger  # noqa: E402
from papyrus_content.list_cadence.quiet_hours import latest_quiet_end  # noqa: E402
from papyrus_content.spend_ledger_test import FakeLedgerTable  # noqa: E402


def _entry(context, **changes):
    entry = cadence.list_entry("each", **changes.pop("shape", {}))
    entry.update(changes)
    return entry


@given('the every-item list "{list_id:Q}" with quiet hours from "{start}" until "{end}" in "{zone}"')
def each_with_quiet_hours(context, list_id, start, end, zone):
    cadence.save(context, "ryan", list_id, _entry(context, quietHours={"from": start, "until": end, "timeZone": zone}), "Set up in the scenario")
    assert context.error is None, context.error


@given('the every-item list "{list_id:Q}" for the section "{section:Q}" with quiet hours from "{start}" until "{end}" in "{zone}"')
def each_with_quiet_hours_for_section(context, list_id, section, start, end, zone):
    cadence.save(context, "ryan", list_id, _entry(context, shape={"sections": [section]}, quietHours={"from": start, "until": end, "timeZone": zone}), "Set up in the scenario")
    assert context.error is None, context.error


@when('ryan saves the every-item list "{list_id:Q}" with quiet hours from "{start}" until "{end}" in "{zone}"')
def saves_each(context, list_id, start, end, zone):
    cadence.save(context, "ryan", list_id, _entry(context, quietHours={"from": start, "until": end, "timeZone": zone}), "Set up in the scenario")


@when('ryan saves the daily list "{list_id}" with quiet hours from "{start}" until "{end}" in "{zone}"')
def saves_daily(context, list_id, start, end, zone):
    entry = cadence.list_entry("daily", time="07:00", zone="America/New_York")
    entry["quietHours"] = {"from": start, "until": end, "timeZone": zone}
    cadence.save(context, "ryan", list_id, entry, "Set up in the scenario")


@given('the owner sets the email spacing of "{account}" to {minutes:d} minutes')
def spacing(context, account, minutes):
    context.spacing_document = {"spacing": {f"email#{account}": minutes}}


class FakeEmail(FakeChannel):
    """Caducus's email channel as the attempt specs have it, with the delivery log's per-reader rows empty (the counts are not what this spec is about)."""

    def records(self, event_id):
        return []


def _channel(context):
    if getattr(context, "email_channel", None) is None:
        context.email_channel = FakeEmail(context.announcements.deliveries)
        context.email_posts = SpendLedger(FakeLedgerTable(), "site").for_channel(records.EMAIL)
    return context.email_channel


def _row(context, key):
    announcement = records.announcement_id(key)
    (row,) = [row for row in context.backend.rows("Delivery") if row["announcementId"] == announcement and row["channel"] == records.EMAIL]
    return dict(context.announcements.deliveries.get(row["id"]))


@when('the due email is sent at "{moment}"')
def send(context, moment):
    channel = _channel(context)
    lists = context.lists.read(context.site_id).document["lists"]
    context.sent_now = send_due_email(context.announcements.deliveries, channel, moment, settings=lambda: getattr(context, "spacing_document", {}), posts=context.email_posts,
                                      quiet_until=lambda row, at: latest_quiet_end(lists, row.get("audience") or (), at))


@then('the email Delivery of "{key}" is ready and waiting for "{waiting}" until "{until}"')
def waiting(context, key, waiting, until):
    row = _row(context, key)
    assert (row["state"], row.get("waitingFor"), row.get("nextAttemptAt"), row.get("dueAt")) == ("ready", waiting, until, until), row


@then('the email Delivery of "{key}" waits for nothing')
def waits_for_nothing(context, key):
    row = _row(context, key)
    assert not row.get("waitingFor") and not row.get("nextAttemptAt"), row


@then('the email Delivery of "{key}" is not due at "{moment}"')
def not_due(context, key, moment):
    row = _row(context, key)
    assert row["id"] not in [due["id"] for due in context.announcements.deliveries.due(moment)], row


@then('the email Delivery of "{key}" is due at "{moment}"')
def due(context, key, moment):
    row = _row(context, key)
    assert row["id"] in [due["id"] for due in context.announcements.deliveries.due(moment)], row


@then('the email Delivery of "{key}" is sent')
def is_sent(context, key):
    assert _row(context, key)["state"] == "sent", _row(context, key)


@then('the email Delivery of "{key}" has {count:d} attempts')
def attempts(context, key, count):
    assert len(records.attempt_log(_row(context, key))) == count


@then("the due email step sent nothing")
def nothing_sent(context):
    assert context.sent_now == [], context.sent_now


@then('the emails sent so far are "{names}"')
def sent_so_far(context, names):
    sent = [row for row in context.backend.rows("Delivery") if row["channel"] == records.EMAIL and row["state"] == "sent"]
    in_order = sorted(sent, key=lambda row: records.attempt_log(row)[0]["number"] and (records.attempt_log(row)[0]["at"], records.attempt_log(row)[0]["eventId"]))
    announcements = {row["id"]: row["dedupeKey"] for row in context.backend.rows("AnnouncementDecision")}
    got = [announcements[row["announcementId"]].split(":", 1)[1] for row in in_order]
    assert got == [name.strip() for name in names.split(",")], got
