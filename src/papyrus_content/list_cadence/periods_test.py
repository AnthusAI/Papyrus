"""Unsent issues behind a list's last sent issue are cancelled, not left to be approved (PPY-29311c)."""
from papyrus_content.announcements import records
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.deliveries import Deliveries, Plan
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles, RecordsBackend
from papyrus_content.announcements.links import StoryRef

from .periods import CARRIED_FORWARD, carry_forward, read_history

LIST = "daily"


def _announcements():
    backend = RecordsBackend()
    return Announcements(backend, Deliveries(backend, MemoryDeliveryFiles(backend)))


class _WithSent:
    """The account's Deliveries with sent issues put among them, newest first (a send needs a worker and an approval; only the order and the states matter here)."""

    def __init__(self, deliveries, sent_days):
        self.deliveries, self.sent = deliveries, sent_days

    def for_account(self, channel, account_id):
        rows = [dict(row) for row in self.deliveries.for_account(channel, account_id)]
        rows += [{"id": f"sent-{day}", "audience": (LIST,), "state": records.SENT, "createdAt": f"2026-12-{day}T12:00:00Z", "releaseAt": f"2026-12-{day}T12:00:00Z",
                  "attempts": [{"outcome": records.ATTEMPT_SENT, "closedAt": f"2026-12-{day}T12:05:00Z", "at": f"2026-12-{day}T12:01:00Z"}]} for day in self.sent]
        return iter(sorted(rows, key=lambda row: str(row.get("releaseAt") or row["createdAt"]), reverse=True))


def _issue(announcements, day):
    plan = Plan(channel="email", account_id="acct", approval="none", approval_policy="rung prepare (list daily)", text=f"words {day}", audience=(LIST,))
    at = f"2026-12-{day}T12:00:00Z"
    made = announcements.announce(dedupe_key=f"roundup:daily:2026-12-{day}", kind="roundup", stories=[StoryRef(f"s{day}", f"s{day}-v1", 1)], plans=[plan],
                                  created_by="bot", trigger="schedule", release_at=at, now=at)
    return made


def test_unsent_issues_behind_the_last_sent_issue_are_cancelled_with_the_reason():
    announcements = _announcements()
    older = [_issue(announcements, day) for day in ("16", "17", "18")]
    history = read_history(_WithSent(announcements.deliveries, ["22"]), "acct", LIST)
    assert len(history.behind) == 3 and history.unsent == ()
    cancelled = carry_forward(announcements, history, "roundup:daily:2026-12-24", "2026-12-24T12:00:00Z", by="bot", now="2026-12-23T12:00:00Z")
    assert sorted(cancelled) == ["roundup:daily:2026-12-16", "roundup:daily:2026-12-17", "roundup:daily:2026-12-18"]
    for made in older:
        row = announcements.get(made.announcement["id"])
        assert row["state"] == records.CANCELLED and records.json_list(row["history"])[-1]["note"] == CARRIED_FORWARD


def test_the_read_stops_at_the_sent_issue_before_the_last_one():
    announcements = _announcements()
    _issue(announcements, "10")   # behind an earlier sent issue: an earlier run settled it
    _issue(announcements, "16")
    history = read_history(_WithSent(announcements.deliveries, ["12", "22"]), "acct", LIST)
    assert [row["announcementId"] for row in history.behind] == [announcements.by_dedupe_key("roundup:daily:2026-12-16")["id"]]
