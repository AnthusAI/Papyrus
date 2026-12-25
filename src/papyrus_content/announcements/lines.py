"""What the Story drawer and the Announcements list read (PPY-e4ae3a): one line for each Delivery, in words and marks, never colour alone.

Everything here is a read, and every read is an index or a get (``docs/announcement-records.md``):

* **A Story's Announcements** are read through the ``announces`` relation (``Announcements.for_story``): one query on the object-state index, then one Announcement get and
  one Deliveries query for each. The drawer shows one line for each live Delivery under the Announcement that decided it.
* **The list** reads the Announcements newest first from the planned-by-release-time index (one partition for each state, merged), each one's Deliveries from the
  Deliveries index, and what is overdue from the sparse due index. No table is listed and no subscription is open.

The words are said here once, so the console, ``papyrus announcements`` and the agents' tools show the same sentence; ``mark`` is the name of a Lucide icon, which the
console draws beside the words. The approval reads as ``review_policy.approval_label`` says it.

**Overdue** is a Delivery whose ``dueAt`` has passed and which has no attempt: the schedule did not wake it. **Outcome unknown** is a Delivery with an attempt that has no
answer (``started`` or ``unknown``): until Caducus's record settles it (``attempts.Attempts.settle``) the list says so, and no clock decides. The blocked-draft flag is
read once for each Announcement (``blocked_drafts.open_flag``).
"""
from __future__ import annotations

import logging
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterator, Mapping

from ..operator_errors import GraphQLRequestError
from ..tenancy import row_belongs_to_tenant
from . import delivery_text as dt
from . import issue_story, link_reads
from .attempts import shown
from .blocked_drafts import blocked_for_check, open_flag
from .decisions import Announcements
from .deliveries import Deliveries
from .records import (
    json_list, blocked_reason_words, ANNOUNCEMENT_STATES, BLOCKED, DELIVERY_WITHDRAWN, DRAFTED, DRY_RUN, EMAIL, FAILED, LIVE_STATES, READY, SENDING, SENT, SUPERSEDED, attempt_log, open_attempt_of, utc,
)
from .approval_words import MARKS as APPROVAL_MARKS, approval_label

#: (Lucide icon, words) of each Delivery state.
STATE_SHOWN: dict[str, tuple[str, str]] = {
    DRAFTED: ("pencil-line", "Draft"),
    READY: ("calendar-check", "Ready"),
    SENDING: ("send", "Sending"),
    BLOCKED: ("ban", "Blocked"),
    SENT: ("circle-check", "Sent"),
    FAILED: ("circle-x", "Failed"),
    DRY_RUN: ("flask-conical", "Dry run: not sent"),
    DELIVERY_WITHDRAWN: ("undo-2", "Withdrawn"),
    SUPERSEDED: ("replace", "Superseded by a correction"),
}
OVERDUE_WORDS, OVERDUE_MARK = "Overdue", "clock-alert"
UNKNOWN_WORDS, UNKNOWN_MARK = "Outcome unknown", "circle-help"
FLAG_MARK = "flag"
#: A Delivery's review is shown while it can still go or has gone; not for one that never will.
REVIEW_SHOWN_IN = (*LIVE_STATES, SENT, FAILED)
CHECK_FAILED_WORDS, CHECK_FAILED_MARK = "The checks on its words failed", "shield-alert"
#: Every mark (a Lucide icon name) a line, an attention item or a flag can say; the console draws each one (``components/announcement-marks.tsx``).
#: The edit window, who last edited the words and whether a person has touched them, each in words and a mark (PPY-9c6b89).
EDITING_OPEN = ("pencil", "Editing open")
EDITING_LOCKED = ("lock", "Locked: this version goes")
EDITING_CLOSED = ("lock", "Editing closed")
TOUCHED_BY_PERSON = ("user-pen", "A person has edited it")
UNTOUCHED = ("bot", "No person has edited it")
MARKS = (*(mark for mark, _ in STATE_SHOWN.values()), OVERDUE_MARK, UNKNOWN_MARK, FLAG_MARK, CHECK_FAILED_MARK, *APPROVAL_MARKS,
         EDITING_OPEN[0], EDITING_LOCKED[0], TOUCHED_BY_PERSON[0], UNTOUCHED[0])


def is_overdue(row: Mapping[str, Any], now: str) -> bool:
    """Due and untouched: the earliest pending time has passed (it is before now, not at it) and no attempt was ever opened."""
    return row.get("state") in LIVE_STATES and bool(row.get("dueAt")) and str(row["dueAt"]) < utc(now) and not attempt_log(row)


def delivery_line(row: Mapping[str, Any], now: str) -> dict[str, Any]:
    """One Delivery as one line: its state, its review, its waits, its attempts, and what needs a person's eye."""
    state = str(row.get("state"))
    mark, words = STATE_SHOWN.get(state, ("circle-dashed", state))
    if state == BLOCKED and row.get("blockedReason"):
        words = f"Blocked: {blocked_reason_words(row)}"
    log = attempt_log(row)
    last = log[-1] if log else None
    attention: list[dict[str, str]] = []
    if is_overdue(row, now):
        attention.append({"kind": "overdue", "words": OVERDUE_WORDS, "mark": OVERDUE_MARK, "since": str(row["dueAt"])})
    unanswered = open_attempt_of(row)
    if unanswered is not None:
        attention.append({"kind": "outcome_unknown", "words": UNKNOWN_WORDS, "mark": UNKNOWN_MARK, "since": str(unanswered.get("at") or "")})
    if blocked_for_check(row):
        attention.append({"kind": "check_failed", "words": CHECK_FAILED_WORDS, "mark": CHECK_FAILED_MARK, "since": str(row.get("updatedAt") or "")})
    line: dict[str, Any] = {
        "id": row["id"], "announcementId": row["announcementId"], "channel": row["channel"], "accountId": row["accountId"], "generation": int(row.get("generation") or 1),
        "state": state, "words": words, "mark": mark,
        "approval": approval_label(row) if state in REVIEW_SHOWN_IN else None,
        "releaseAt": row.get("releaseAt"), "lockAt": row.get("lockAt"), "dueAt": row.get("dueAt"),
        "waitingFor": row.get("waitingFor"), "nextAttemptAt": row.get("nextAttemptAt"), "blockedReason": row.get("blockedReason"),
        "attempts": len(log), "lastAttempt": _attempt(last) if last else None, "attemptLog": [_attempt(entry) for entry in log],
        "cost": cost_of(row), "checksPassed": checks_passed(row),
        "resultUrl": row.get("resultUrl"), "attention": attention, "rule": matched_rule(row),
        "editing": editing_of(row), "lastEditor": last_editor_of(row), "humanTouched": human_touched_of(row),
    }
    return line


#: The checks on a draft's words, in the words a person reads. The record of how hashtags were chosen and the record of what the draft was written under are not checks.
CHECK_WORDS = {"length": "Fits X", "markup": "No invented markup", "repeats": "Does not repeat the last post", "rules": "Follows the writing guidelines", "facts": "Every claim is in the Story"}


def checks_passed(row: Mapping[str, Any]) -> list[dict[str, str]]:
    """The checks this Delivery's words passed, in the order they ran, each as its name and words. A failed check is not listed (it is why the draft was blocked)."""
    return [{"name": str(check["name"]), "words": CHECK_WORDS[str(check["name"])]} for check in json_list(row.get("checks"))
            if check.get("passed") is True and str(check.get("name")) in CHECK_WORDS]


def cost_of(row: Mapping[str, Any]) -> dict[str, str] | None:
    """What this Delivery cost X, as the decimal dollars Caducus charged and as words; None while nothing was charged (a Delivery that has not gone, or one that never will)."""
    if row.get("cost") is None:
        return None
    amount = Decimal(str(row["cost"]))
    return {"amount": str(row["cost"]), "words": "No charge" if amount == 0 else f"${amount.quantize(Decimal('0.01'), ROUND_HALF_UP) if amount >= Decimal('0.01') else amount.normalize():f}"}


def editing_of(row: Mapping[str, Any]) -> dict[str, Any]:
    """Whether the words can still be edited: ``open`` until the lock time (the console adds when), ``locked`` once a version is locked to go, ``closed`` once the Delivery is
    no longer live. The time is the one the Delivery has: its lock time, else its release time."""
    if row.get("state") not in LIVE_STATES:
        mark, words = EDITING_CLOSED
        return {"state": "closed", "words": words, "mark": mark, "until": None}
    if row.get("lockedVersion") is not None:
        mark, words = EDITING_LOCKED
        return {"state": "locked", "words": f"{words} (version {int(row['lockedVersion'])})", "mark": mark, "until": None}
    mark, words = EDITING_OPEN
    return {"state": "open", "words": words, "mark": mark, "until": row.get("lockAt") or row.get("releaseAt")}


def last_editor_of(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """Who saved the newest version of the words, and when; None for a draft that has no words yet."""
    entry = dt.head_entry(row) if row.get("version") is not None else None
    if entry is None:
        return None
    by, owner = str(entry.get("by") or ""), str(entry.get("owner") or dt.MACHINE)
    words = f"Last edited by {by}" if owner == dt.HUMAN else "Last drafted by the machine"
    return {"by": by, "owner": owner, "version": int(entry["number"]), "at": entry.get("at"), "words": words}


def human_touched_of(row: Mapping[str, Any]) -> dict[str, Any]:
    """Whether any person has changed the words in any version, kept or since replaced. A person's save is a version owned by a person."""
    touched = any(entry.get("owner") == dt.HUMAN for entry in dt.versions_of(row))
    mark, words = TOUCHED_BY_PERSON if touched else UNTOUCHED
    return {"touched": touched, "words": words, "mark": mark}


def matched_rule(row: Mapping[str, Any]) -> str | None:
    """The rule that announced this Delivery's Story, in words, as the draft's inputs recorded it (``x_announce.inputs_of``); None for a Delivery drafted before it was recorded or one
    no rule decided."""
    from .x_announce import recorded_inputs

    return (recorded_inputs(row) or {}).get("rule")


def _attempt(entry: Mapping[str, Any]) -> dict[str, Any]:
    mark, words = shown(entry)
    return {"number": int(entry.get("number") or 0), "at": entry.get("at"), "outcome": entry["outcome"], "code": entry.get("code"), "words": words, "mark": mark,
            "postId": entry.get("postId"), "url": entry.get("url"), "message": entry.get("code")}


def _flag(client: Any, announcement_id: str) -> dict[str, Any] | None:
    found = open_flag(client, announcement_id)
    if found is None:
        return None
    return {"id": found["id"], "words": "Review requested: a draft was blocked", "mark": FLAG_MARK, "reason": found["reason"], "ask": found.get("ask"), "raisedAt": found.get("raisedAt")}


def announcement_status(announcement: Mapping[str, Any], deliveries: list[dict[str, Any]]) -> tuple[str, str]:
    """What an Announcement honestly is, as ``(status, words)``. Its stored ``state`` is the lifecycle (``planned`` until the release step runs, which a blocked Delivery holds back), so an
    Announcement whose live Deliveries are all blocked says ``blocked`` and why, instead of ``planned`` for days. Any other Announcement is its stored state."""
    state = str(announcement["state"])
    if state in ("planned", "released") and deliveries and all(row.get("state") == BLOCKED for row in deliveries):
        reasons = sorted({blocked_reason_words(row) or "waiting" for row in deliveries})
        return "blocked", "Blocked: " + "; ".join(reasons)
    return state, state.capitalize()


def announcement_entry(client: Any, announcement: Mapping[str, Any], deliveries: list[dict[str, Any]], now: str, *, version_looked_at: int | None = None) -> dict[str, Any]:
    """An Announcement and one line for each of its live Deliveries, with its one blocked-draft flag when that is open. Lines come in channel order."""
    ordered = sorted(deliveries, key=lambda row: (str(row["channel"]), str(row["accountId"])))
    return {
        "id": announcement["id"], "kind": announcement["kind"], "state": announcement["state"], "status": announcement_status(announcement, ordered)[0],
        "statusWords": announcement_status(announcement, ordered)[1], "releaseAt": announcement["releaseAt"], "trigger": announcement.get("trigger"),
        "createdBy": announcement.get("createdBy"), "versionLookedAt": version_looked_at,
        "reviewFlag": _flag(client, announcement["id"]) if any(blocked_for_check(row) for row in ordered) else None,
        "deliveries": [delivery_line(row, now) for row in ordered],
    }


def story_entries(client: Any, lineage_id: str, now: str) -> list[dict[str, Any]]:
    """Where a Story was announced: each Announcement that announces it, newest release first, one line for each live Delivery. Read through the relation."""
    found = Announcements(client).for_story(lineage_id)
    entries = [announcement_entry(client, item["announcement"], item["deliveries"], now, version_looked_at=item["versionLookedAt"]) for item in found]
    return sorted(entries, key=lambda entry: entry["releaseAt"], reverse=True)


# --- the list ---------------------------------------------------------------------------------------------------------------------------------------


def _newest_first(client: Any, before: str | None) -> Iterator[dict[str, Any]]:
    """Every Announcement newest release first: one partition of the planned-by-release-time index for each state, merged by release time, each read lazily one page at a
    time, so stopping early fetches nothing more. ``before`` starts below a release time, as a key condition on the index."""
    from heapq import merge

    streams = [client.iterate_newest_first("announcementDecisionsByState", state, sort_before=before) for state in ANNOUNCEMENT_STATES]
    yield from merge(*streams, key=lambda row: (str(row["releaseAt"]), str(row["id"])), reverse=True)


def _titles(client: Any, announcement_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """The Stories of each Announcement with their titles, for a page at once: the relations and the Story rows in batched requests (25 to one request), never one each."""
    links = link_reads.stories_of_announcements(client, list(dict.fromkeys(announcement_ids)))
    items = client.get_many("Item", [link["objectId"] for found in links.values() for link in found if link.get("objectId")])
    return {announcement_id: [{"lineageId": link["objectLineageId"], "title": str((items.get(link.get("objectId") or "") or {}).get("title") or link["objectLineageId"]),
                               "versionLookedAt": link.get("objectVersionNumber")} for link in found]
            for announcement_id, found in links.items()}


def _working_issues(client: Any, rows: list[dict[str, Any]]) -> dict[str, str]:
    """Verify explicit email-to-issue links in the same tenant, with one batched index lookup."""
    linked = {row["id"]: issue_story.working_story_of(row) for row in rows if row["channel"] == EMAIL}
    lineages = list(dict.fromkeys(lineage for lineage in linked.values() if isinstance(lineage, str) and lineage))
    if not lineages:
        return {}
    try:
        found = client.index_many("itemsByLineageAndVersion", lineages, fields="lineageId tenantId")
    except GraphQLRequestError:
        # This is a secondary link only. Never show an unverified Story or hide existing Delivery links.
        logging.getLogger(__name__).warning("Could not verify working issue links; keeping Delivery links only.")
        return {}
    tenant = getattr(client, "tenant_id", None)
    return {delivery: lineage for delivery, lineage in linked.items()
            if lineage and any(item.get("lineageId") == lineage and row_belongs_to_tenant("Item", tenant, item)
                               for item in found.get(lineage, []))}


def recent(client: Any, now: str, *, limit: int, before: str | None = None, with_text: bool = False) -> dict[str, Any]:
    """The Announcements list: a page of Announcements newest first, and every Delivery that is overdue.

    ``limit`` is the size of a page, not a cap on what exists. A page ends where the release time changes, so Announcements released at the same moment (a roundup for
    each list) are never split between two pages. ``next`` is the release time of the last Announcement shown: ask for ``before`` it and the index starts below it; it is
    None on the last page. ``overdue`` is read from the sparse due index, so it holds only what is due and untouched, however old the Announcement.

    The page's Deliveries, relations and Story titles are read in batched requests (``index_many``, ``get_many``: 25 keys to one request), so a page costs a handful of
    requests whatever its size; one request per Announcement made a full page outlast the function's time and the console's list failed (Machines on Machines, 2026-12-12).

    ``with_text`` adds each Delivery's words (``Deliveries.sent_text``: what went, or is locked to go, else the newest draft). Words are files, one read each, so the console's list does not ask."""
    deliveries = Deliveries(client)
    rows: list[dict[str, Any]] = []
    more = False
    for row in _newest_first(client, before):
        if len(rows) >= limit and str(row["releaseAt"]) != str(rows[-1]["releaseAt"]):
            more = True
            break
        rows.append(row)
    ids = [str(row["id"]) for row in rows]
    live = deliveries.live_for_announcements(ids)
    titles = _titles(client, ids)
    page = [{**announcement_entry(client, row, live[str(row["id"])], now), "stories": titles[str(row["id"])]} for row in rows]
    due = [row for row in deliveries.due(now) if is_overdue(row, now)]
    overdue = [delivery_line(row, now) for row in due]
    working = _working_issues(client, [*due, *(row for group in live.values() for row in group)])
    for line in [*overdue, *(line for entry in page for line in entry["deliveries"])]:
        if line["id"] in working:
            line["workingIssueLineage"] = working[line["id"]]
    if with_text:
        words = {row["id"]: deliveries.sent_text(row) for row in {row["id"]: row for row in [*due, *(row for group in live.values() for row in group)]}.values()}
        for line in [*overdue, *(line for entry in page for line in entry["deliveries"])]:
            line["text"] = words[line["id"]]
    return {"announcements": page, "overdue": overdue, "next": page[-1]["releaseAt"] if more else None}


def scheduled(client: Any, now: str, *, limit: int, before: str | None = None, after: str | None = None) -> dict[str, Any]:
    """The Deliveries waiting for a time, soonest first: each one's line, the Stories it announces and its words. ``next`` is the due time of the last one shown when more wait
    (pass it as ``after``); None on the last page. The due index holds only a Delivery with something pending, so no table is listed."""
    deliveries = Deliveries(client)
    rows = [row for row in deliveries.upcoming(now, after=after, before=before) if row.get("state") in LIVE_STATES]
    page = rows[:limit]
    titles = _titles(client, [str(row["announcementId"]) for row in page])
    scheduled_lines = [{**delivery_line(row, now), "stories": titles[str(row["announcementId"])], "text": deliveries.text(row)} for row in page]
    return {"scheduled": scheduled_lines, "next": str(page[-1]["dueAt"]) if len(rows) > limit else None}
