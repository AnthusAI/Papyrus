"""What a periodic list has already sent and what it has not (slice N3, PPY-b71153).

An item is eligible for a list's next issue when it qualified since the list's last *sent* Delivery, not in "this calendar period". So the boundary a run needs is the
time of that Delivery, and the issues that need cancelling are the earlier ones of the list that never went: when the next period's Announcement is made, each is
cancelled with a reason and its items are eligible again (they qualified after the last sent issue, and that has not changed).

A list that never sent an issue has no such Delivery, so its window is its own cadence period before the issue (``window_start``).

Both come from one read of the sending account's Deliveries, newest first. It reads past the list's last sent one only as far as the sent one before it, to find the
issues that never went and now sit behind the last sent issue (``History.behind``): nothing else cancels them, and they must not be approvable, because their Stories went in a later issue. A periodic list's id is in the audience of its own
issues only (an every-item message names every-item lists), so the audience says whose Delivery it is.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping

from papyrus_content.announcements import records
from papyrus_content.announcements.decisions import UNSENT_STATES, Announcements
from papyrus_content.announcements.deliveries import Deliveries

from .period import period_start

CHANNEL = "email"
CARRIED_FORWARD = "not released before the next period; items carried forward"


@dataclass(frozen=True)
class History:
    """``last_sent_at``: when the list's last sent issue went (None when it never sent one), or when its attempt opened when that attempt has no answer yet, because
    its items are on their way. ``unsent``: the Deliveries of the list's later issues that have not gone, newest first."""

    last_sent_at: str | None
    unsent: tuple[dict[str, Any], ...]
    #: When the list's earliest issue of any state was made, for a list that never sent one (None otherwise): the first issue's window is anchored there.
    first_issue_at: str | None = None
    #: The list's unsent issues older than its last sent one (and newer than the sent one before it): their Stories went out in a later issue, so they are cancelled, never approved.
    behind: tuple[dict[str, Any], ...] = ()


def sent_at(row: Mapping[str, Any]) -> str:
    """When a sent Delivery's attempt closed as sent."""
    closed = [entry["closedAt"] for entry in records.attempt_log(row) if entry.get("outcome") == records.ATTEMPT_SENT and entry.get("closedAt")]
    if not closed:
        raise records.RecordError(f"{row['id']} is sent but no attempt of it closed as sent.")
    return str(closed[-1])


def read_history(deliveries: Deliveries, account_id: str, list_id: str) -> History:
    unsent: list[dict[str, Any]] = []
    behind: list[dict[str, Any]] = []
    earliest: str | None = None
    last_sent: str | None = None
    for row in deliveries.for_account(CHANNEL, account_id):
        if list_id not in (row.get("audience") or ()):
            continue
        if row.get("createdAt") and (earliest is None or str(row["createdAt"]) < earliest):
            earliest = str(row["createdAt"])
        state = row.get("state")
        if state in (records.SENT, records.SENDING):
            if last_sent is not None:
                break   # the sent issue before the last one: what is behind that was settled by an earlier run
            if state == records.SENT:
                last_sent = sent_at(row)
            else:
                attempt = records.open_attempt_of(row)
                if attempt is None:
                    raise records.RecordError(f"{row['id']} is sending and has no open attempt.")
                last_sent = str(attempt["at"])
        elif state in UNSENT_STATES:
            (unsent if last_sent is None else behind).append(row)
    if last_sent is not None:
        return History(last_sent, tuple(unsent), behind=tuple(behind))
    return History(None, tuple(unsent), earliest)


def window_start(entry: Mapping[str, Any], history: History, moment: datetime) -> str:
    """Where the Stories an issue is made of begin: the list's last sent issue, or, when it never sent one, one of the list's own periods before ``moment`` (the last 7 days for a
    weekly list, the last day for a daily one, counted on the list's own calendar: ``period.period_start``). The first issue is the period it covers, never the whole archive, and
    no number of days is set anywhere: the cadence says it. An issue that never went is cancelled and its Stories carried forward, so a list that has made an issue before keeps the
    window of its earliest one, counted from when that issue was made: the Stories of a cancelled or stopped first issue are not dropped by the next."""
    start = period_start(entry, moment)
    if history.first_issue_at:
        start = min(start, period_start(entry, datetime.fromisoformat(records.utc(history.first_issue_at).replace("Z", "+00:00"))))
    return history.last_sent_at or records.utc(start)


def carry_forward(announcements: Announcements, history: History, current_key: str, scheduled_time: str, *, by: str, now: str | None = None) -> tuple[str, ...]:
    """Cancel the list's earlier issues that never went, including those behind its last sent issue, each with the reason; return the once-only keys of the Announcements cancelled. The issue being made is not
    one of them, and neither is a later one."""
    current = records.announcement_id(current_key)
    cancelled: list[str] = []
    for delivery in (*history.unsent, *history.behind):
        if delivery["announcementId"] == current:
            continue
        announcement = announcements.get(delivery["announcementId"])
        if announcement is None or announcement.get("state") not in (records.PLANNED, records.RELEASED):
            continue
        if max(announcement["releaseAt"], str(delivery.get("releaseAt") or "")) >= records.utc(scheduled_time):
            continue   # its time has not come, or a person moved its email to a later one
        announcements.cancel_unsent(announcement, reason=CARRIED_FORWARD, by=by, now=now)
        cancelled.append(announcement["dedupeKey"])
    return tuple(cancelled)
