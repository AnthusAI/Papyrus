"""Invariant checks for the Announcement and Delivery writes that cannot be one transaction (PPY-9922b2, slice J6; design section 17.2).

A correction is three ordered conditional writes that a retry finishes, because AppSync has no transaction across writes (``Deliveries.supersede``). A crash between
them leaves a state the records can show. Whenever the announce agent wakes for an Announcement, ``check`` reads that Announcement's Deliveries (one index read, never a
table) and puts right whatever it can, so a half-finished correction is completed on the next wake and no second post is made:

* a successor Delivery whose predecessor is not marked superseded: **finished** (the predecessor is marked superseded, pointing forward);
* a superseded Delivery still in the due index: **cleared** (it waits for nothing);
* a successor with no ``supersedes`` relation: the relation is **written**;
* two generations of one channel and account that are both not superseded and that no correction links: **flagged** with the two Delivery ids (a wake cannot say which
  is right; the attempt guard never opens an attempt on the lower one, ``attempts.Attempts.structural_refusal``);
* a Delivery that may still be sent whose words file is missing or does not match its hash: **flagged** (``attempts.Attempts.words_refusal`` refuses to send it too).

Anything a wake cannot finish is a flag (a review request in the ``flag`` mode, one for each problem, found again by its id), and a flag is what Today lists under Needs
attention with the Delivery ids in its words (``today_attention.py``). Raising it again finds the first, so a second wake adds nothing.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from .deliveries import Conflict, Deliveries
from .records import BLOCKED, DRAFTED, READY, SUPERSEDED, SUPERSEDES, now_iso

RAISER = "announce"
SUBJECT = "delivery"

#: What a check found, as the run record names it.
FINISHED_CORRECTION, CLEARED_DUE, WROTE_RELATION = "finished_correction", "cleared_due_index", "wrote_supersedes_relation"
TWO_LIVE_GENERATIONS, MISSING_PREDECESSOR, WORDS_MISSING, WORDS_MISMATCH, CONFLICTING_CORRECTION = (
    "two_live_generations", "missing_predecessor", "words_file_missing", "words_file_mismatch", "conflicting_correction")
#: The Deliveries whose words must be in S3 and match their hash: the ones that may still be sent.
WORDS_CHECKED_STATES = (DRAFTED, READY, BLOCKED)


@dataclass(frozen=True)
class Finding:
    """One thing a check found. ``fixed`` says the wake put it right; otherwise ``flag`` is the request that shows it on Today. ``deliveries`` are the ids involved (the two of a
    pair, the lower generation first)."""

    kind: str
    deliveries: tuple[str, ...]
    fixed: bool
    flag: str | None = None

    def as_record(self) -> dict[str, Any]:
        return {"kind": self.kind, "deliveries": list(self.deliveries), "fixed": self.fixed, **({"flag": self.flag} if self.flag else {})}


@dataclass
class Report:
    announcement: str
    findings: list[Finding] = field(default_factory=list)

    @property
    def fixed(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.fixed]

    @property
    def flagged(self) -> list[Finding]:
        return [finding for finding in self.findings if not finding.fixed]

    def as_record(self) -> dict[str, Any]:
        return {"announcement": self.announcement, "checked": True, "fixed": [finding.as_record() for finding in self.fixed], "flagged": [finding.as_record() for finding in self.flagged]}


WordsProblem = Callable[[Mapping[str, Any]], "str | None"]


def flag_id(kind: str, deliveries: tuple[str, ...]) -> str:
    """One flag for one kind of problem and the Deliveries it is about, so raising it again finds the first."""
    return "invariant-" + hashlib.sha256("\n".join([kind, *deliveries]).encode("utf-8")).hexdigest()[:24]


def check(deliveries: Deliveries, announcement: str, *, words_problem: WordsProblem, by: str = RAISER, now: str | None = None) -> Report:
    """Read one Announcement's Deliveries and finish what a crash left half done; flag what cannot be finished.

    ``words_problem(row)`` says why a Delivery's words cannot go out (missing file, a hash that does not match) or None: ``attempts.Attempts.words_refusal``, the same test the
    attempt guard makes. The check changes no Delivery that is not part of a problem, and running it again after it finished changes nothing."""
    now = now or now_iso()
    report = Report(announcement)
    rows = {row["id"]: row for row in deliveries.for_announcement(announcement)}
    groups: dict[tuple[str, str], list[str]] = {}
    for row in rows.values():
        groups.setdefault((row["channel"], row["accountId"]), []).append(row["id"])
    for ids in groups.values():
        ordered = sorted(ids, key=lambda row_id: int(rows[row_id]["generation"]))
        for row_id in ordered:
            successor = rows[row_id]
            if successor.get("supersedes"):
                _correction(deliveries, rows, successor, report, by=by, now=now)
        _uncorrected_pairs(deliveries, rows, ordered, report, by=by)
        for row_id in ordered:
            _due_index(deliveries, rows, rows[row_id], report, by=by, now=now)
        _words(deliveries, rows, ordered, words_problem, report, by=by)
    return report


def _flag(deliveries: Deliveries, report: Report, kind: str, ids: tuple[str, ...], reason: str, by: str) -> None:
    from ..review_requests import raise_review

    request = raise_review(
        deliveries.client, subject={"type": SUBJECT, "id": ids[-1]}, mode="flag", raised_by=by or RAISER, request_id=flag_id(kind, ids), reason=reason,
        ask=f"Look at {' and '.join(ids)}, then decide what should go out. Nothing was sent for them.")
    report.findings.append(Finding(kind, ids, False, request["id"]))


def _correction(deliveries: Deliveries, rows: dict[str, dict[str, Any]], successor: dict[str, Any], report: Report, *, by: str, now: str) -> None:
    """A successor and its predecessor: the predecessor is marked superseded and the ``supersedes`` relation exists, or the wake finishes both."""
    old = rows.get(successor["supersedes"])
    ids = (successor["supersedes"], successor["id"])
    if old is None:
        _flag(deliveries, report, MISSING_PREDECESSOR, (successor["id"],),
              f"{successor['id']} says it corrects {successor['supersedes']}, which is not among this Announcement's Deliveries, so the correction cannot be finished", by)
        return
    if old.get("supersededBy") not in (None, successor["id"]):
        _flag(deliveries, report, CONFLICTING_CORRECTION, ids,
              f"{old['id']} was corrected by {old['supersededBy']}, and {successor['id']} says it corrects it too: two corrections of one Delivery, which no wake can reconcile", by)
        return
    if old.get("state") != SUPERSEDED or old.get("supersededBy") != successor["id"]:
        try:
            deliveries.finish_correction(old, successor, by=by, now=now)
        except Conflict:
            return   # somebody else is writing it right now: the next wake looks again
        rows[old["id"]] = deliveries.get(old["id"]) or old
        report.findings.append(Finding(FINISHED_CORRECTION, ids, True))
        return
    if not _has_relation(deliveries, successor["id"], old["id"]):
        from . import links

        links.supersedes(deliveries.client, successor["id"], old["id"], now=now)
        report.findings.append(Finding(WROTE_RELATION, ids, True))


def _has_relation(deliveries: Deliveries, successor: str, old: str) -> bool:
    """Whether the ``supersedes`` relation of a correction exists: one get of the relation's own id."""
    from . import links

    return deliveries.client.get_record(links.MODEL, links.link_id(SUPERSEDES, successor, old)) is not None


def _uncorrected_pairs(deliveries: Deliveries, rows: dict[str, dict[str, Any]], ordered: list[str], report: Report, *, by: str) -> None:
    """Two generations of one channel and account that are both still not superseded after the corrections were finished: nothing says which is right."""
    live = [row_id for row_id in ordered if rows[row_id].get("state") != SUPERSEDED]
    if len(live) > 1:
        for lower, higher in zip(live, live[1:]):
            _flag(deliveries, report, TWO_LIVE_GENERATIONS, (lower, higher),
                  f"{lower} and {higher} are two generations of one channel and account and neither is marked superseded; the higher is the only one that may go, and a person decides what should", by)


def _due_index(deliveries: Deliveries, rows: dict[str, dict[str, Any]], row: dict[str, Any], report: Report, *, by: str, now: str) -> None:
    """A superseded Delivery waits for nothing, so it is not in the due index."""
    if row.get("state") == SUPERSEDED and (row.get("dueKey") or row.get("dueAt")):
        try:
            rows[row["id"]] = deliveries.clear_due(row, by=by, now=now)
        except Conflict:
            return
        report.findings.append(Finding(CLEARED_DUE, (row["id"],), True))


def _words(deliveries: Deliveries, rows: dict[str, dict[str, Any]], ordered: list[str], words_problem: WordsProblem, report: Report, *, by: str) -> None:
    """The newest generation, when it may still be sent, has its words file and the file is the one its hash names. A lower generation never goes, so its file is not read."""
    row = rows[ordered[-1]]
    if row.get("state") not in WORDS_CHECKED_STATES or not row.get("textKey"):
        return
    problem = words_problem(row)
    if problem:
        kind = WORDS_MISSING if "missing" in problem else WORDS_MISMATCH
        _flag(deliveries, report, kind, (row["id"],), f"{row['id']} is not sent: {problem}", by)
