"""A blocked draft asks for help once (design section 13.3, change L).

When the checks on a Delivery's words fail, the Delivery is blocked (``Deliveries.block_draft``) and one review request, a flag, is raised for the editor. It is one for each
**Announcement**, not for each channel: its id is made from the Announcement's id, so a second channel's failed check, or the same check run again, finds the first flag.
A flag waits for nobody; the machine redrafts only when an input changes (the Story, the guidelines), never in a loop.

The Announcements list and the Story drawer read the flag with one get by that id: ``open_flag``. Nothing lists the review requests.
"""
from __future__ import annotations

import hashlib
from typing import Any, Mapping

from . import check_revision
from .deliveries import Deliveries
from .link_guard import LINK_BLOCKED_CODE
from .records import BLOCKED, BUDGET_REACHED_CODE, CHECK_FAILED_CODE, PAUSED_CODE, json_list

FLAG_SUBJECT = "announcement"
FLAG_RAISER = "announce"
FLAG_PREFIX = "blocked-draft-"
#: The name of the line among a Delivery's checks that records what the draft was written under (the Story's version, the guidelines, the examples and the site origin).
INPUTS = "inputs"


def flag_id(announcement_id: str) -> str:
    """One flag for one Announcement."""
    return FLAG_PREFIX + hashlib.sha256(announcement_id.encode("utf-8")).hexdigest()[:24]


def block_and_flag(deliveries: Deliveries, row: Mapping[str, Any], *, problems: list[str], by: str, now: str | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Block a draft whose checks failed and raise the Announcement's flag. Returns the blocked Delivery and the flag (the first one, when it was raised already)."""
    from ..review_requests import raise_review

    note = "the checks on its words failed: " + "; ".join(problems) if problems else "the checks on its words failed"
    blocked = deliveries.block_draft(row, by=by, note=note, now=now)
    request = raise_review(
        deliveries.client, subject={"type": FLAG_SUBJECT, "id": row["announcementId"]}, mode="flag", raised_by=FLAG_RAISER, request_id=flag_id(row["announcementId"]),
        reason=f"A draft was blocked: {note}.", ask=f"{row['channel']} {row['accountId']}: the words did not pass their checks, so nothing will be sent. Look at the draft and decide what should go out.",
    )
    return blocked, request


def open_flag(client: Any, announcement_id: str) -> dict[str, Any] | None:
    """The Announcement's flag while it is open, from one get by its id; None when it was never raised or has been answered."""
    from ..review_requests import read_review

    row = client.get_record("ReviewRequest", flag_id(announcement_id))
    request = read_review(row) if row else None
    return request if request and request["state"] == "open" else None


def blocked_for_check(row: Mapping[str, Any]) -> bool:
    return row.get("state") == BLOCKED and row.get("blockedReason") == CHECK_FAILED_CODE


def blocked_for_link(row: Mapping[str, Any]) -> bool:
    """Blocked at send time because the link or share image could not be verified. The reason is the code and what the guard said after it."""
    return row.get("state") == BLOCKED and str(row.get("blockedReason") or "").startswith(LINK_BLOCKED_CODE)


def recorded_origin(row: Mapping[str, Any]) -> str | None:
    """The site origin the link of this Delivery was last built or checked under, or None when none was recorded (a Delivery from before it was recorded)."""
    entry = next((check for check in json_list(row.get("checks")) if check.get("name") == INPUTS), None)
    return entry.get("siteOrigin") if entry and "siteOrigin" in entry else None


def recorded_checks(row: Mapping[str, Any]) -> str | None:
    """The version of the checks (``check_revision``) that last judged this Delivery, or None when none was recorded (a Delivery from before it was recorded)."""
    entry = next((check for check in json_list(row.get("checks")) if check.get("name") == INPUTS), None)
    return entry.get("checks") if entry else None


def judged_by_current_checks(row: Mapping[str, Any]) -> bool:
    """Whether the checks that last judged this Delivery are the ones the code has now. A Delivery recorded under none was judged by an earlier version, so it is not."""
    return recorded_checks(row) == check_revision.current()


def record_origin(deliveries: Deliveries, row: Mapping[str, Any], origin: str, *, by: str, now: str | None = None) -> dict[str, Any]:
    """Write the origin a link check ran under, and the version of the checks, among the Delivery's recorded inputs, so the next wake can tell whether the site's configuration or the checks changed since. One conditional write."""
    checks = [dict(check) for check in json_list(row.get("checks"))]
    entry = next((check for check in checks if check.get("name") == INPUTS), None)
    revision = check_revision.current()
    if entry is None:
        checks.append({"name": INPUTS, "passed": True, "siteOrigin": origin, "checks": revision})
    elif entry.get("siteOrigin") == origin and entry.get("checks") == revision:
        return dict(row)
    else:
        entry["siteOrigin"], entry["checks"] = origin, revision
    return deliveries._change(row, {"checks": checks}, by=by, note="recorded the site origin and the version of the checks the link check ran under", now=now)


def next_step(row: Mapping[str, Any]) -> str:
    """What a person can do that moves this blocked Delivery on, for the reason it is blocked. Only commands that act on that reason are named."""
    reason = str(row.get("blockedReason") or "")
    delivery = row.get("id") or "<delivery>"
    if reason == CHECK_FAILED_CODE:
        return (f"Edit its words with `papyrus announcements save-revision {delivery} --replaces {row.get('version') or 1}`, then let them go with "
                f"`papyrus announcements set-delivery-review {delivery} --approval none`; or edit the Story or the writing guidelines, and the announce agent drafts it again the next time it wakes for the Story. After a fix to the checks themselves, `papyrus procedures wake announce --subject <story> --reason <why>` wakes it now and it is judged again under the new checks. "
                "`papyrus announcements retry` only tries a failed Delivery again.")
    if reason.startswith(LINK_BLOCKED_CODE):
        return ("Fix what the reason names (the site's public address, the Story's page or its share image). The link is checked again the next time the announce agent wakes for the Story "
                "after the site's public address, the Story, the words or the checks changed (after a fix to the checks, `papyrus procedures wake announce --subject <story> --reason <why>` wakes it now). `papyrus announcements retry` only tries a failed Delivery again.")
    if reason == PAUSED_CODE:
        return "Run `papyrus announcements resume`: it puts the paused Deliveries back to ready."
    if reason == BUDGET_REACHED_CODE:
        return ("Raise the budget with `papyrus announcements set-budget --amount <dollars>` or wait for the next billing cycle, then run `papyrus announcements resume`.")
    return f"Run `papyrus announcements explain --delivery {delivery}` to see what it waits for. `papyrus announcements retry` only tries a failed Delivery again."
