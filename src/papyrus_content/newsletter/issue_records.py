"""A roundup issue as the Announcement and Delivery records say it (docs/newsletter.md, "Roundup issues are Announcements and Deliveries").

There is no ``ISSUE#`` or ``ROUNDUP#`` row. An issue is an Announcement whose once-only key is ``roundup:<list>:<period>`` (``records.roundup_key``) and one email Delivery whose
words are a file in S3. What the newsroom panel calls the issue's id is the Delivery's id. This module is the pure side: the words' convention, the period, the issue's status as the
panel names it, and the summary the panel reads. It reads and writes nothing.

**The words.** The Delivery's Markus begins with the subject as a level-one heading (``# Subject``), then the body. The heading is the mail's subject and is not repeated in the
body. A Delivery whose words have no such heading is sent under the list's name.

**The status** is the Delivery's state in the words the panel has always used: ``draft`` (words, not approved), ``scheduled`` (approved, waiting for its time), ``sending``, ``sent``,
``blocked``, ``stopped`` (an attempt a person stopped, or one that failed) and ``cancelled`` (withdrawn or replaced).
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any, Mapping

from papyrus_content.announcements import records
from papyrus_content.announcements.counts import COUNT_KEYS, counts_of

SUBJECT_LINE = re.compile(r"\A\s*#[ \t]+(?P<subject>[^\n]+?)[ \t]*(?:\n|\Z)")
SUMMARY_FIELDS = (
    "issueId", "announcementId", "listId", "kind", "subject", "status", "sendAt", "approvedBy", "approvedAt", "sentAt", "counts", "note", "archiveUrl", "createdAt", "updatedAt",
)
ISSUE_ID = re.compile(r"[A-Za-z0-9#:_.-]{1,200}")
EDITED_NOTE = "edited after approval; approve again"
LEDGER_TOKEN_LENGTH = 16


def one_line(value: str) -> str:
    return " ".join(value.split())


def ledger_token(delivery_id: str) -> str:
    """The name of the Delivery's send ledger (``ISSUE#<token>``): 16 hex characters, so it is also a legal mail tag. One ledger for every attempt of the Delivery, so a resumed
    send skips the readers an earlier attempt already handled."""
    return hashlib.sha256(delivery_id.encode("utf-8")).hexdigest()[:LEDGER_TOKEN_LENGTH]


def period_key(moment: datetime) -> str:
    """The list's period a weekly roundup belongs to, in the list's own zone: ``2026-W47`` (``list_cadence.announce.local_period``)."""
    year, week, _day = moment.isocalendar()
    return f"{year}-W{week:02d}"


def split_words(text: str, fallback_subject: str) -> tuple[str, str]:
    """``(subject, body)`` of an issue's words: the level-one heading is the subject and the rest is the body."""
    found = SUBJECT_LINE.match(text or "")
    if found is None:
        return one_line(fallback_subject), (text or "").strip("\n") + "\n" if text else ""
    return one_line(found["subject"]), text[found.end():].lstrip("\n")


def join_words(subject: str, body: str) -> str:
    return f"# {one_line(subject)}\n\n{body.strip(chr(10))}\n"


def sent_at(row: Mapping[str, Any]) -> str | None:
    """When the Delivery's last attempt closed as sent."""
    closed = [entry["closedAt"] for entry in records.attempt_log(row) if entry.get("outcome") == records.ATTEMPT_SENT and entry.get("closedAt")]
    return str(closed[-1]) if closed else None


def edited_since_approval(row: Mapping[str, Any]) -> bool:
    """A version newer than the approved one exists: the approval is of words that are no longer the newest."""
    from papyrus_content.announcements import delivery_text

    return row.get("approvedVersion") is not None and int(row["approvedVersion"]) != delivery_text.sendable_number(row)


def status_of(row: Mapping[str, Any]) -> str:
    state = row.get("state")
    if state == records.SENDING:
        return "sending"
    if state == records.SENT:
        return "sent"
    if state == records.BLOCKED:
        return "blocked"
    if state == records.FAILED:
        return "stopped"
    if state in (records.DELIVERY_WITHDRAWN, records.SUPERSEDED, records.DRY_RUN):
        return "cancelled"
    approved = row.get("approvedVersion") is not None and not edited_since_approval(row)
    return "scheduled" if state == records.READY and approved else "draft"


def note_of(row: Mapping[str, Any]) -> str | None:
    if row.get("state") == records.BLOCKED and row.get("blockedReason"):
        return str(row["blockedReason"])
    if row.get("state") in records.BEFORE_SEND_STATES and edited_since_approval(row):
        return EDITED_NOTE
    open_attempt = records.open_attempt_of(row)
    if row.get("state") == records.FAILED:
        last = records.attempt_log(row)[-1] if records.attempt_log(row) else {}
        return str(last.get("code") or "the send did not finish")
    return str(open_attempt["note"]) if open_attempt and open_attempt.get("note") else None


def summary(row: Mapping[str, Any], list_name: str | None = None) -> dict[str, Any]:
    """The issue as the panel lists it (``issues.SUMMARY_FIELDS``): the Delivery's facts in the issue's words. Absent facts are omitted."""
    audience = list(row.get("audience") or [])
    approved = row.get("approvedVersion") is not None
    out: dict[str, Any] = {
        "issueId": row["id"], "announcementId": row.get("announcementId"), "listId": audience[0] if audience else "", "kind": "roundup", "status": status_of(row),
        "sendAt": row.get("releaseAt"), "sentAt": sent_at(row), "counts": counts_of(row) if row.get("counts") else {name: 0 for name in COUNT_KEYS}, "note": note_of(row),
        "archiveUrl": row.get("resultUrl"), "createdAt": row.get("createdAt"), "updatedAt": row.get("updatedAt"),
    }
    if approved:
        out["approvedBy"], out["approvedAt"] = row.get("approvedBy"), row.get("approvedAt")
    if list_name:
        out["listName"] = list_name
    return {name: value for name, value in out.items() if value not in (None, "")} | {"counts": out["counts"]}
