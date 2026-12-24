from __future__ import annotations

from datetime import datetime, timedelta, timezone

from behave import given, then, when

from papyrus_content import announce_recovery
from papyrus_content.announcements import blocked_drafts
from papyrus_content.announcements.recovery_window import LEFT_ALONE_WORDS
from papyrus_content.announcements.x_announce import XAnnouncer, XServices

NOW = datetime(2026, 12, 24, 6, 0, tzinfo=timezone.utc)


class RunRecords:
    def __init__(self):
        self.runs, self.acknowledged = {}, []

    def add(self, run_id, story, hours_ago):
        requested = (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
        wake = {"wakeKey": f"announce|{story}|3|stage_entered", "procedureKey": "announce",
                "input": {"story": story, "version": "3", "change": "stage_entered", "stage": "published"},
                "trigger": {"kind": "event", "automationId": "announce", "summary": f"Story {story} entered published"}}
        self.runs[run_id] = {"id": run_id, "outcome": "failed", "responsibility": "announce", "requestedAt": requested, "wake": wake}

    def get_record_with_fields(self, model, record_id, fields):
        run = self.runs[record_id]
        return {"id": record_id, "requestedAt": run["requestedAt"], "wake": run["wake"], "attentionKey": "attention"}

    def update_record(self, model, fields):
        self.acknowledged.append(fields["id"])


class NoAnnouncements:
    def by_dedupe_key(self, key):
        return None


@given("the announce agent's run for a Story failed an hour ago and the Story has no Announcement")
def failed_an_hour_ago(context):
    context.records = RunRecords()
    context.records.add("run-recent-0000000000", "story-1", 1)


@given("the announce agent's run for a Story failed 49 hours ago and the Story has no Announcement")
def failed_long_ago(context):
    context.records = RunRecords()
    context.records.add("run-old-000000000000", "story-1", 49)


@given("the announce agent's runs for {count:d} Stories failed in the last day")
def failed_many(context, count):
    context.records = RunRecords()
    for number in range(count):
        context.records.add(f"run-{number}-00000000000", f"story-{number}", 20 - number)


@when("the hygiene sweep recovers failed announce runs")
def recover(context):
    context.sent = []
    attention = [{key: value for key, value in run.items() if key != "wake"} for run in context.records.runs.values()]
    context.woken = announce_recovery.recover(context.records, announcements=NoAnnouncements(), attention_runs=attention, send=context.sent.append, now=NOW)


@then("the Story's wake is sent again under a key of its own and the failed run is off the attention list")
def woken_once(context):
    assert len(context.sent) == 1 and "+recovered-" in context.sent[0]["wakeKey"], context.sent
    assert context.records.acknowledged == ["run-recent-0000000000"]


@then("no wake is sent again for the Story")
def nothing_sent(context):
    assert context.sent == []


@then("{count:d} wakes are sent for the {same:d} newest Stories")
def newest_only(context, count, same):
    assert len(context.sent) == count == same
    assert [entry["story"] for entry in context.woken] == ["story-4", "story-3", "story-2"]


@given("an X post drafted {days:d} days ago and blocked by its link check")
def old_blocked_post(context, days):
    created = (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    context.existing = {"id": "delivery-1", "state": "blocked", "createdAt": created}


@when("the Story wakes the announce agent")
def story_wakes(context):
    from papyrus_content.announcements import x_announce

    context.rechecks = []
    for module, name, replacement in ((x_announce, "recheck_link", lambda *args, **kwargs: context.rechecks.append(1) or ({}, "checked again")),
                                      (x_announce, "finish", lambda deliveries, row, settings, **kwargs: row),
                                      (x_announce, "settings_view", lambda services: {}),
                                      (blocked_drafts, "blocked_for_check", lambda row: False),
                                      (blocked_drafts, "blocked_for_link", lambda row: True)):
        context.add_cleanup(setattr, module, name, getattr(module, name))
        setattr(module, name, replacement)
    services = XServices(settings=lambda: {}, connection=lambda: {}, story=lambda lineage: None, site_origin=lambda: "https://news.example", guidelines_for=lambda story: "")
    announcer = XAnnouncer(services, type("Announcements", (), {"deliveries": None})(), None)
    considered = type("Considered", (), {"prepared": None, "existing": context.existing, "lineage": "story"})()
    context.said = announcer.finished(considered, None, now=NOW.strftime("%Y-%m-%dT%H:%M:%SZ"))[0]


@then("the post stays blocked and the run says it is left alone for a person to resume")
def left_alone(context):
    assert context.said == [f"x: blocked link check, {LEFT_ALONE_WORDS}"] and context.rechecks == []


@given("an overdue X post drafted 15 days ago that no person released and an overdue X post drafted an hour ago")
def two_overdue_posts(context):
    old = {"id": "announcement-1#x#a#g1", "channel": "x", "createdAt": (NOW - timedelta(days=15)).strftime("%Y-%m-%dT%H:%M:%SZ"), "dueAt": "2026-12-24T01:19:00Z",
           "approvedBy": "system", "state": "ready", "approval": "soft"}
    context.overdue_posts = [old, {**old, "id": "announcement-2#x#a#g1", "createdAt": (NOW - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")}]


@when("the hygiene sweep wakes overdue records again")
def wake_overdue(context):
    from papyrus_content import overdue, review_requests

    context.add_cleanup(setattr, overdue, "overdue_deliveries", overdue.overdue_deliveries)
    context.add_cleanup(setattr, overdue, "overdue_review_deadlines", overdue.overdue_review_deadlines)
    context.add_cleanup(setattr, review_requests, "raise_review", review_requests.raise_review)
    overdue.overdue_deliveries = lambda client, now: context.overdue_posts
    overdue.overdue_review_deadlines = lambda client, now: []
    context.flagged, context.sent = [], []
    review_requests.raise_review = lambda client, **kwargs: context.flagged.append(kwargs["subject"]["id"])
    client = type("Client", (), {"get_record": lambda self, model, record_id: None})()
    overdue.recover(client, deliveries=None, wake_request=lambda row: {"wakeKey": f"timer|{row['id']}"}, send=context.sent.append, review_deadline_wake_request=None, now=NOW)


@then("only the recent post's wake is sent and both get their flag")
def only_recent(context):
    assert context.sent == [{"wakeKey": "timer|announcement-2#x#a#g1"}] and context.flagged == ["announcement-1#x#a#g1", "announcement-2#x#a#g1"]
