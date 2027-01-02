"""The deliver side of email for one site: every email Delivery whose time has come goes through its account's one worker to Caducus (``email_channel.CaducusEmail``).

``CaducusEmail`` is built over the router and delivery log of the site's own notifications function (``notifications.runtime``), so a site without the email queue has none and
nothing is sent: an email Delivery waits, as a due Delivery of any channel does when its channel is not wired. A Delivery that may not go yet (its release or lock time, an edit
window, an approval) is left for its own timer's wake (``attempts.NotReleasable``).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable, Mapping

from .attempts import AccountWorker, LastPosts, NotReleasable, send_unless_taken
from .deliveries import Deliveries
from .email_channel import CaducusEmail
from .records import EMAIL, LANDING_PAGE, QUIET_HOURS, now_iso, utc
from .settings import spacing_minutes

BY = "deliver"


def send_due_email(deliveries: Deliveries, email: CaducusEmail | Callable[[], CaducusEmail | None] | None, now: str | None = None, *, settings: Callable[[], Mapping[str, Any]] | None = None,
                   posts: LastPosts | None = None, quiet_until: Callable[[Mapping[str, Any], datetime], datetime | None] | None = None,
                   before_send: Callable[[Mapping[str, Any], str], bool] | None = None, too_late: Callable[[Mapping[str, Any], str], bool] | None = None, retry_minutes: int = 5) -> list[dict[str, Any]]:
    """Send the email Deliveries that are due, each through the worker of its own account. Returns each Delivery as written; empty where the site has no email channel.

    They go in the order they became due and, among those due together (the messages a night's quiet hours held, released at one moment), in the order they were made, so held
    messages reach readers in the order the Stories went live. ``settings`` reads the owner's announcement settings and ``posts`` is the account's last-send record: an account
    with spacing set (``email#<account>``) is held until the spacing has passed since its last message, as an X account is, and the Delivery keeps its place
    (``waitingFor: post spacing``). With no spacing set nothing is recorded or held.

    ``quiet_until`` answers, for a Delivery and the moment, when the quiet hours of the lists it goes to end, or None outside them (``list_cadence.quiet_hours``). A Delivery that is due
    inside them is not sent: it waits (``waitingFor: quiet hours``, ``nextAttemptAt`` the end) and is due then, whatever held it until now, a release time, a lock or a person's
    approval. Checked here, where the message goes, so nothing reaches a reader inside quiet hours whichever way it became ready.

    ``before_send(row, now)`` is the last check of an issue that points to a landing page (``list_cadence.issue_page.gate``): it measures the issue again, publishes the page and confirms the site lists
    it at the address in the email. It answers False when that is not so yet, and the Delivery waits (``waitingFor: landing page``) and is tried again ``retry_minutes`` later.

    ``too_late(row, now)`` (``list_cadence.late_issue.guard``) is asked after quiet hours and before anything else: it answers True when it blocked an issue that is far past its time, and the
    Delivery is left for a person."""
    if email is None:
        return []
    now = now or now_iso()
    due = sorted((row for row in deliveries.due(now) if row["channel"] == EMAIL), key=lambda row: (str(row.get("dueAt") or ""), str(row.get("releaseAt") or ""), str(row["id"])))
    if due and callable(email):
        email = email()   # the runner asks the site for its email channel only when an email Delivery is due, so a site that has none is asked nothing on every other wake
    if email is None or not due:
        return []
    takes = getattr(email, "takes", lambda row: True)
    due = [row for row in due if takes(row)]
    document = settings() if settings is not None and due else {}
    sent = []
    moment = datetime.fromisoformat(utc(now).replace("Z", "+00:00"))
    for row in due:
        end = quiet_until(row, moment) if quiet_until is not None else None
        if end is not None:
            if row.get("waitingFor") != QUIET_HOURS or row.get("nextAttemptAt") != utc(end):
                deliveries.wait_until(row, utc(end), QUIET_HOURS, by=BY, now=now)
            continue
        if too_late is not None and too_late(row, now):
            continue
        if before_send is not None and not before_send(row, now):
            later = utc((datetime.fromisoformat(utc(now).replace("Z", "+00:00")) + timedelta(minutes=retry_minutes)).isoformat())
            deliveries.wait_until(row, later, LANDING_PAGE, by=BY, now=now)
            continue
        minutes = spacing_minutes(document, EMAIL, row["accountId"])
        worker = AccountWorker(deliveries, email, EMAIL, row["accountId"], spacing_minutes=minutes, posts=posts if minutes else None)
        try:
            written = send_unless_taken(deliveries, row["id"], lambda: worker.send(row["id"], by=BY, now=now))   # another runner sweeping the same moment may take it first
        except NotReleasable:
            continue
        if written is not None:
            release_announcement(deliveries, written, now)
            sent.append(written)
    return sent


def release_announcement(deliveries: Deliveries, row: Mapping[str, Any], now: str) -> None:
    """The Announcement of a Delivery that is on its way is released: Today lists the sends of the released Announcements (``sends.sends_of_day``), and nothing else marks it."""
    from .decisions import Announcements
    from .deliveries import Conflict
    from .records import PLANNED

    announcements = Announcements(deliveries.client, deliveries)
    announcement = announcements.get(row["announcementId"])
    if announcement is not None and announcement.get("state") == PLANNED:
        try:
            announcements.went(announcement, now, by=BY)
        except Conflict:
            pass   # another runner released it between the read and the write
