"""A newsletter issue that is far past its time does not go by itself.

An issue is a promise about a moment ("Monday at 4 AM"). When the machine was down, or the issue sat waiting for a person, and the moment is long gone, sending it on the next sweep
would put last week's issue in a reader's inbox at an hour nobody chose. So an issue of a roundup list that is more than ``MAXIMUM_LATENESS`` past its time is blocked, one flag asks a
person, and it waits. A person who still wants it to go moves its time (``announcements schedule``), which also makes it ready again; approving it again does the same.

A wait the machine chose itself (quiet hours, post spacing) is not lateness: the time counted from is the end of that wait. A wait for the landing page is not a chosen wait.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable, Mapping

from papyrus_content.announcements.attempts import flag_id
from papyrus_content.announcements.records import DRAFTED, LANDING_PAGE, READY, utc

BY = "newsletter-lateness-guard"
FLAG_SUBJECT = "announcement"
MAXIMUM_LATENESS = timedelta(hours=3)
BLOCKED_REASON = "the issue is more than three hours past its time"


def moment_of(text: Any) -> datetime:
    return datetime.fromisoformat(utc(str(text)).replace("Z", "+00:00"))


def time_it_was_due(row: Mapping[str, Any]) -> datetime | None:
    """The latest time the row itself says it should have gone: its release time, or the end of a wait the machine chose."""
    times = [row.get("releaseAt")]
    if row.get("waitingFor") != LANDING_PAGE:
        times.append(row.get("nextAttemptAt"))
    known = [moment_of(each) for each in times if each]
    return max(known) if known else None


def is_roundup_issue(lists: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    return any((lists.get(list_id) or {}).get("template") == "roundup" for list_id in (row.get("audience") or ()))


def lateness_of(row: Mapping[str, Any], now: str) -> timedelta:
    due = time_it_was_due(row)
    return timedelta(0) if due is None else moment_of(now) - due


def late_flag_id(row: Mapping[str, Any]) -> str:
    """One flag for the issue and the release time it missed, so an issue that is late again at a new time asks again."""
    return flag_id(str(row["id"]), f"late for {row.get('releaseAt')}")


def answer_flag(client: Any, row: Mapping[str, Any], *, by: str, new_release: str) -> None:
    """A person gave the late issue a new time: the flag that asked for one is acknowledged. ``row`` is the issue as it was before the move."""
    from papyrus_content.review_requests import ReviewError, answer_review, read_review

    raised = client.get_record("ReviewRequest", late_flag_id(row))
    if not raised or read_review(raised)["state"] != "open":
        return
    try:
        answer_review(client, raised["id"], decision="acknowledge", by=by, feedback=f"The issue has a new time: {new_release}.")
    except ReviewError:   # someone else answered it in between
        return


def guard(deliveries: Any, *, lists: Callable[[], Mapping[str, Any]]) -> Callable[[Mapping[str, Any], str], bool]:
    """The send step's lateness check: True when it blocked the row (and asked a person), so the send step leaves it alone."""
    from papyrus_content.review_requests import raise_review

    def blocked_for_lateness(row: Mapping[str, Any], now: str) -> bool:
        if row.get("state") not in (DRAFTED, READY) or not is_roundup_issue(lists(), row) or lateness_of(row, now) <= MAXIMUM_LATENESS:
            return False
        due = time_it_was_due(row)
        deliveries.block(row, BLOCKED_REASON, by=BY, now=now)
        raise_review(
            deliveries.client, subject={"type": FLAG_SUBJECT, "id": row["announcementId"]}, mode="flag", raised_by=BY, request_id=late_flag_id(row),
            reason=f"This issue was due {due.isoformat() if due else 'earlier'} and had not gone by {utc(now)}, so it did not go by itself.",
            ask=f"{row['id']}: if the issue should still go, move its time with `papyrus announcements schedule`, which also makes it ready again; otherwise cancel it.",
        )
        return True

    return blocked_for_lateness
