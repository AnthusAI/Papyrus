"""Making the period's issue when the list's working document is a Story (PPY-2c29e5).

The list's tick (``announce.announce_period``) and the assembler both come here, so the same once-only key ``roundup:<list>:<period>`` finds the same Announcement, the same email Delivery
and the same issue Story whichever of them runs first, and a retry makes none of the three twice. The Story is made first (a conditional create at the id the key gives), then the
Announcement and the email draft; the draft's words are rendered from the Story (``issue_story.sync``) and follow it from then on.
"""
from __future__ import annotations

from typing import Any, Mapping

from papyrus_content.announcements import edit_windows, issue_story, records
from papyrus_content.announcements.decisions import Announcements, Outcome

from .announce import ROUNDUP, email_plan, local_period, settings_of


def issue_title(entry: Mapping[str, Any], scheduled_time: str) -> str:
    return f"{entry['name']}: {local_period(entry, scheduled_time)}"


def make_issue(announcements: Announcements, entry: Mapping[str, Any], key: str, rung: str, release_at: str, *, list_id: str, account_id: str, by: str, now: str, trigger: str,
               edit_settings: Any = None) -> tuple[Outcome, dict[str, Any], str]:
    """The period's Announcement, its email Delivery and its issue Story, once. Returns ``(outcome, delivery, story lineage)``. The Delivery's words are the Story's, rendered."""
    deliveries = announcements.deliveries
    documents = deliveries.documents
    lineage, _ = issue_story.ensure_story(deliveries.client, key, title=issue_title(entry, release_at), section=None, issue_type=entry["issueType"], by=by, now=now)
    plan = email_plan("", rung, [list_id], account_id=account_id, drafted_by=by, state=records.DRAFTED)
    release, plans = edit_windows.apply(settings_of(edit_settings), ROUNDUP, [plan], now=now, release_at=release_at)
    outcome = announcements.announce(dedupe_key=key, kind=ROUNDUP, stories=[], plans=plans, created_by=by, trigger=trigger, release_at=release, now=now, stories_optional=True)
    (delivery,) = [row for row in outcome.deliveries if row["channel"] == records.EMAIL and row["accountId"] == account_id]
    if not delivery.get("textKey"):
        delivery = issue_story.sync(deliveries, documents, delivery["id"], by=by, now=now, lineage=lineage)
        if delivery.get("state") == records.DRAFTED and delivery.get("textKey"):
            delivery = deliveries.mark_ready(delivery, by=by, now=now)
    return outcome, delivery, lineage
