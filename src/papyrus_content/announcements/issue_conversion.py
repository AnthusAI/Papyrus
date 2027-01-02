"""Convert the roundup issues the old rows hold into Announcements and Deliveries (PPY-1e75aa): the sent ones, and the drafts that never went.

Until the roundup moved onto the new records, an issue was a newsletter-table row ``ISSUE#<id>`` / ``META`` (list, kind, the issue Story, subject, status, who approved it and when,
the send time, the counts, the archive page), its rendered mail was ``ISSUE#<id>`` / ``RENDER`` (HTML and text), and one draft for each list and ISO week was kept by
``ROUNDUP#<listId>`` / ``PERIOD#<yyyy-ww>``. A roundup is now an Announcement whose once-only key is ``roundup:<list>:<period>`` (``records.roundup_key``) and one email Delivery.
This turns each **sent** issue into that, once:

* the period row becomes the once-only key (``2026-47`` is ``2026-W47``; an issue with no period row, a manual one, is ``roundup:<list>:issue-<id>``), so the weekly run finds the
  Announcement and makes nothing for a week that already went;
* the Announcement announces the issue Story at the version it has now, and its release time is the issue's send time;
* the email Delivery is ``sent``: its one attempt names the conversion, who approved it and when are on it (``approvedBy``, ``approvedAt``), its counts are the issue's counts, and its
  result address is the archive page;
* the words are files in S3 and never on a row: the issue Story's Markus body is the Delivery's first version, and the rendered mail (``html`` and ``text``) are kept as files of the
  Delivery (``render-html`` and ``render-text``). The ``RENDER`` attribute is not carried to the catalog.

**The drafts are converted too**, so every issue is one thing after the plugin stops writing the old rows: an issue that was a ``draft``, ``awaiting_approval`` or ``blocked`` (written, never sent) becomes the
same Announcement (its period is its once-only key, so the week's run finds it and makes no second) and a ``ready`` email Delivery with a hard approval and no approval of a version: the issue Story's title is
the subject heading of its words and its Markus body the rest, a file in S3. An approval the old row held is not carried (approve again, as the old send did after any edit). The old issue Story stays where it is as
a draft Story; the archive page is made from the words when the issue goes. ``stopped`` and ``cancelled`` issues are listed and left: they did not finish and nothing about them is recoverable by sending.

**Nothing about a reader is touched.** The per-reader ``SEND#`` ledger, the suppression rows, the subscribers and their consent evidence stay in the newsletter table exactly as
they are (this reads the table and never writes it), so the history of every address is where it was. Counts are checked against the issue's own after the conversion
(``check``), and a difference stops the run being called done.

**Sends are frozen for the window** (the same agreement as the Caducus move): ``run`` refuses while an issue is ``scheduled`` or ``sending``, naming each, because a send in flight
would be counted twice or not at all. Drafts and awaiting-approval issues are not sent issues: they are listed and left.

Run it once per site; running it again finds every Announcement and changes nothing (the same once-only keys, the same Delivery ids). A Delivery left ``drafted`` by a crash between
the two writes is finished by the next run, and it is made ``drafted`` first so nothing can send it in between.

``python -m papyrus_content.announcements.issue_conversion plan|run|check --newsletter-table T`` (``plan`` and ``run --dry-run`` read and print only; ``run`` needs ``--sends-frozen``); the
environment is the announce agent's: ``PAPYRUS_TENANT_ID`` names the sending account.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from papyrus_content.newsletter.store import _de, _ser

from . import records
from .counts import COUNT_KEYS
from .decisions import Announcements
from .deliveries import Plan
from .link_reads import StoryRef
from .records import ATTEMPT_SENT, DRAFTED, EMAIL, HARD, READY, SENT

BY = "issue-conversion"
POLICY = "converted from the issue rows (PPY-1e75aa)"
ROUNDUP, SENT_STATUS = "roundup", "sent"
IN_FLIGHT = ("scheduled", "sending")
DRAFT_STATUSES = ("draft", "awaiting_approval", "blocked")
PERIOD_PREFIX, ROUNDUP_PREFIX = "PERIOD#", "ROUNDUP#"
RENDER_HTML, RENDER_TEXT = "render-html", "render-text"
OLD_PERIOD = re.compile(r"^(\d{4})-(\d{2})$")


class SendsNotFrozen(RuntimeError):
    """An issue is being sent: a conversion now would count it twice or not at all."""


@dataclass(frozen=True)
class Issue:
    """One roundup issue as the newsletter table keeps it: the fields the conversion reads, and its period when the weekly run claimed one."""

    issue_id: str
    list_id: str
    status: str
    item_id: str
    subject: str
    send_at: str
    sent_at: str
    approved_by: str
    approved_at: str
    counts: Mapping[str, int]
    archive_url: str
    created_at: str
    period: str | None = None

    @property
    def key(self) -> str:
        return records.roundup_key(self.list_id, new_period(self.period) if self.period else f"issue-{self.issue_id}")


def new_period(period: str) -> str:
    """``2026-47`` (the old ``<yyyy-ww>``) as ``2026-W47`` (the list's period, ``list_cadence.announce.local_period``)."""
    found = OLD_PERIOD.match(period)
    if not found:
        raise ValueError(f"A roundup period is <yyyy-ww>; {period!r} is not.")
    return f"{found.group(1)}-W{found.group(2)}"


@dataclass
class Found:
    """What the conversion finds: the sent issues to convert, the drafts to carry over, the ones in flight (which stop a run) and the ones left."""

    convert: list[Issue] = field(default_factory=list)
    drafts: list[Issue] = field(default_factory=list)
    in_flight: list[Issue] = field(default_factory=list)
    left: list[Issue] = field(default_factory=list)


def read_periods(client: Any, table: str, list_ids: Sequence[str]) -> dict[str, str]:
    """``{issue id: period}`` from the period rows of the given lists: one query on each list's partition, never a scan."""
    found: dict[str, str] = {}
    for list_id in list_ids:
        start: dict[str, Any] | None = None
        while True:
            page = client.query(TableName=table, KeyConditionExpression="pk = :p AND begins_with(sk, :s)",
                                ExpressionAttributeValues=_ser({":p": ROUNDUP_PREFIX + list_id, ":s": PERIOD_PREFIX}), ConsistentRead=True, **({"ExclusiveStartKey": start} if start else {}))
            for raw in page.get("Items", []):
                row = _de(raw)
                found[str(row["issueId"])] = str(row["sk"])[len(PERIOD_PREFIX):]
            start = page.get("LastEvaluatedKey")
            if not start:
                break
    return found


def issue_of(row: Mapping[str, Any], periods: Mapping[str, str]) -> Issue:
    return Issue(issue_id=str(row["issueId"]), list_id=str(row["listId"]), status=str(row.get("status") or ""), item_id=str(row.get("itemId") or ""), subject=str(row.get("subject") or ""),
                 send_at=str(row.get("sendAt") or ""), sent_at=str(row.get("sentAt") or ""), approved_by=str(row.get("approvedBy") or ""), approved_at=str(row.get("approvedAt") or ""),
                 counts={name: int((row.get("counts") or {}).get(name) or 0) for name in COUNT_KEYS}, archive_url=str(row.get("archiveUrl") or ""), created_at=str(row.get("createdAt") or ""),
                 period=periods.get(str(row["issueId"])))


def plan(rows: Sequence[Mapping[str, Any]], periods: Mapping[str, str]) -> Found:
    """Sort the roundup issues: sent ones and drafts convert, ``scheduled`` and ``sending`` ones are in flight, the rest are left. Nothing is read or written."""
    found = Found()
    for row in sorted((row for row in rows if row.get("kind") == ROUNDUP), key=lambda row: (str(row.get("listId")), str(row.get("createdAt")), str(row["issueId"]))):
        issue = issue_of(row, periods)
        (found.convert if issue.status == SENT_STATUS else found.drafts if issue.status in DRAFT_STATUSES else found.in_flight if issue.status in IN_FLIGHT else found.left).append(issue)
    return found


@dataclass
class Result:
    announcements: int = 0     # made by this run
    deliveries_sent: int = 0
    drafts: int = 0            # draft issues made into ready Deliveries by this run
    unchanged: int = 0         # issues whose Announcement and finished Delivery were already there
    mismatches: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"announcements": self.announcements, "deliveriesSent": self.deliveries_sent, "drafts": self.drafts, "unchanged": self.unchanged, "mismatches": list(self.mismatches)}


def _at(issue: Issue, now: str) -> str:
    return records.utc(issue.sent_at) or records.utc(issue.send_at) or records.utc(issue.created_at) or now


def convert(found: Found, announcements: Announcements, *, read_render: Callable[[str], Mapping[str, Any] | None], read_item: Callable[[str], Mapping[str, Any] | None],
            account_id: str, now: str | None = None) -> Result:
    """Make each sent issue's Announcement and its finished email Delivery. ``read_render(issue id)`` is the ``RENDER`` row and ``read_item(item id)`` the issue Story's Item row.

    Refuses while an issue is being sent (``SendsNotFrozen``). Writes nothing about a reader."""
    if found.in_flight:
        raise SendsNotFrozen("Sends are not frozen: " + ", ".join(f"{issue.issue_id} ({issue.list_id}) is {issue.status}" for issue in found.in_flight)
                             + ". Let them finish, or stop them, and run it again.")
    result = Result()
    now = now or records.now_iso()
    for issue in found.convert:
        item = read_item(issue.item_id) if issue.item_id else None
        rendered = read_render(issue.issue_id) or {}
        words = str((item or {}).get("bodyMarkus") or rendered.get("text") or "")
        at = _at(issue, now)
        stories = [StoryRef(str(item.get("lineageId") or item["id"]), str(item["id"]), int(item.get("versionNumber") or 1))] if item else []
        # Drafted, never ready: nothing may send it between the two writes.
        draft = Plan(channel=EMAIL, account_id=account_id, approval=HARD, approval_policy=POLICY, text=words, audience=(issue.list_id,), drafted_by="machine", state=DRAFTED)
        outcome = announcements.announce(dedupe_key=issue.key, kind=ROUNDUP, stories=stories, plans=[draft], created_by=BY, trigger="conversion", release_at=records.utc(issue.send_at) or at, now=now,
                                         stories_optional=not stories)
        assert outcome is not None
        if outcome.created:
            result.announcements += 1
        (delivery,) = [row for row in outcome.deliveries if row["channel"] == EMAIL and row["accountId"] == account_id]
        if delivery["state"] != DRAFTED:
            result.unchanged += 1
            continue
        files = announcements.deliveries.files
        for name, body in ((RENDER_HTML, rendered.get("html")), (RENDER_TEXT, rendered.get("text"))):
            if body:
                files.put(delivery["id"], str(body), now=now, name=name)
        entry = {"number": 1, "at": at, "outcome": ATTEMPT_SENT, "closedAt": at, "by": BY, "version": 1, "note": f"sent as the issue {issue.issue_id} before roundups were Announcements"}
        announcements.deliveries._change(delivery, {"attempts": [entry], "state": SENT, "approvedVersion": 1, "approvedBy": issue.approved_by or BY, "approvedAt": records.utc(issue.approved_at) or at,
                                                     "counts": dict(issue.counts), "resultUrl": issue.archive_url or None},
                                         by=BY, note="converted: the issue was sent before roundups were Announcements", now=now)
        result.deliveries_sent += 1
        row = announcements.get(outcome.announcement["id"])
        if row and row["state"] == records.PLANNED:
            announcements.release(row, max(now, at), by=BY)
    for issue in found.drafts:
        item = read_item(issue.item_id) if issue.item_id else None
        words = draft_words(issue, item)
        at = _at(issue, now)
        stories = [StoryRef(str(item.get("lineageId") or item["id"]), str(item["id"]), int(item.get("versionNumber") or 1))] if item else []
        plan = Plan(channel=EMAIL, account_id=account_id, approval=HARD, approval_policy=POLICY, text=words, audience=(issue.list_id,), drafted_by="machine", state=READY)
        outcome = announcements.announce(dedupe_key=issue.key, kind=ROUNDUP, stories=stories, plans=[plan], created_by=BY, trigger="conversion", release_at=at, now=now, stories_optional=not stories)
        assert outcome is not None
        if outcome.created:
            result.announcements += 1
            result.drafts += 1
        else:
            result.unchanged += 1
    result.mismatches = check(found.convert, announcements, account_id=account_id) + check_drafts(found.drafts, announcements, account_id=account_id)
    return result


def draft_words(issue: Issue, item: Mapping[str, Any] | None) -> str:
    """The words of a draft: the issue Story's title as the subject heading, then its Markus body (the issue's own subject when the Story is gone)."""
    from papyrus_content.newsletter.issue_records import join_words

    subject = str((item or {}).get("title") or (item or {}).get("headline") or issue.subject)
    return join_words(subject, str((item or {}).get("bodyMarkus") or ""))


def check_drafts(issues: Sequence[Issue], announcements: Announcements, *, account_id: str) -> list[str]:
    """What differs between each converted draft and its Delivery: it must exist, be a draft a person still has to approve, and be about its list."""
    problems: list[str] = []
    for issue in issues:
        decision = announcements.by_dedupe_key(issue.key)
        rows = [row for row in announcements.deliveries.for_announcement(decision["id"]) if row["channel"] == EMAIL and row["accountId"] == account_id] if decision else []
        if not rows:
            problems.append(f"{issue.issue_id}: no email Delivery for the draft {issue.key}")
            continue
        row = max(rows, key=lambda each: int(each["generation"]))
        if row.get("state") not in (READY, DRAFTED, SENT) or (row.get("state") != SENT and row.get("approvedVersion") is not None):
            problems.append(f"{issue.issue_id}: the draft {issue.key} is {row.get('state')} with an approval; a converted draft waits for a person's approval")
        if list(row.get("audience") or []) != [issue.list_id]:
            problems.append(f"{issue.issue_id}: the Delivery's list is {row.get('audience')!r}, the issue's is {issue.list_id!r}")
    return problems


def check(issues: Sequence[Issue], announcements: Announcements, *, account_id: str) -> list[str]:
    """What differs between each converted issue and its Delivery: its state, its counts, its archive address, its approver. Empty when everything matches. Run it before sends resume."""
    problems: list[str] = []
    for issue in issues:
        decision = announcements.by_dedupe_key(issue.key)
        if decision is None:
            problems.append(f"{issue.issue_id}: no Announcement {issue.key}")
            continue
        rows = [row for row in announcements.deliveries.for_announcement(decision["id"]) if row["channel"] == EMAIL and row["accountId"] == account_id]
        if not rows:
            problems.append(f"{issue.issue_id}: {issue.key} has no email Delivery")
            continue
        row = max(rows, key=lambda each: int(each["generation"]))
        found = {"state": row.get("state"), "counts": {name: int(records.json_object(row.get("counts")).get(name) or 0) for name in COUNT_KEYS}, "resultUrl": row.get("resultUrl") or "",
                 "approvedBy": row.get("approvedBy") or ""}
        wanted = {"state": SENT, "counts": dict(issue.counts), "resultUrl": issue.archive_url, "approvedBy": issue.approved_by or BY}
        problems += [f"{issue.issue_id}: {name} is {found[name]!r} on the Delivery and {wanted[name]!r} on the issue" for name in wanted if found[name] != wanted[name]]
    return problems


def render(found: Found) -> str:
    lines = [f"{len(found.convert)} sent issues and {len(found.drafts)} drafts to convert, {len(found.in_flight)} in flight, {len(found.left)} left as they are."]
    lines += [f"  convert draft {issue.issue_id}: {issue.key} ({issue.list_id}, {issue.status})" for issue in found.drafts]
    lines += [f"  convert {issue.issue_id}: {issue.key} ({issue.list_id}, sent {issue.sent_at or 'at an unknown time'}, {issue.counts.get('sent', 0)} sent)" for issue in found.convert]
    lines += [f"  IN FLIGHT {issue.issue_id}: {issue.list_id} is {issue.status}; sends must be frozen before the run" for issue in found.in_flight]
    lines += [f"  left {issue.issue_id}: {issue.list_id} is {issue.status}" for issue in found.left]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None, *, environment: Mapping[str, str] = os.environ, client_factory: Callable[[], Any] | None = None, table_client: Any = None, out: Any = None, announcements: Announcements | None = None) -> int:
    out = out or sys.stdout
    parser = argparse.ArgumentParser(prog="python -m papyrus_content.announcements.issue_conversion", description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("plan", "run", "check"))
    parser.add_argument("--newsletter-table", required=True, help="the site's newsletter DynamoDB table")
    parser.add_argument("--dry-run", action="store_true", help="read and print only")
    parser.add_argument("--sends-frozen", action="store_true", help="the agreed freeze of the site's newsletter sends is on (needed to write)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    from papyrus_content.newsletter.legacy_issue_rows import LegacyIssueRows
    from papyrus_content.newsletter.store import Store

    store = Store(args.newsletter_table, table_client)
    issues = LegacyIssueRows(store)
    rows = [row for row in issues.list_all() if row.get("kind") == ROUNDUP]
    found = plan(rows, read_periods(store.client, args.newsletter_table, sorted({str(row["listId"]) for row in rows})))
    if args.command == "plan" or (args.command == "run" and args.dry_run):
        out.write((json.dumps({"convert": [issue.key for issue in found.convert], "drafts": [issue.key for issue in found.drafts], "inFlight": [issue.issue_id for issue in found.in_flight], "left": [issue.issue_id for issue in found.left]}, indent=2) if args.json
                   else render(found)) + "\n")
        return 1 if args.command == "run" and found.in_flight else 0
    if args.command == "run" and not args.sends_frozen:
        parser.error("run writes: pass --sends-frozen to say the freeze of the site's newsletter sends is on (plan and run --dry-run only read)")
    account = (environment.get("PAPYRUS_TENANT_ID") or "").strip()
    if not account:
        parser.error("run and check read the Announcements: PAPYRUS_TENANT_ID names the site's sending account")
    if client_factory is None:
        from papyrus_content.graphql_authoring import create_authoring_client

        def client_factory() -> Any:
            return create_authoring_client()[0]
    client = client_factory()
    announcements = announcements or Announcements(client)   # a spec hands over the records and the words' files it runs over
    if args.command == "check":
        problems = check(found.convert, announcements, account_id=account) + check_drafts(found.drafts, announcements, account_id=account)
        out.write(("\n".join(problems) if problems else f"{len(found.convert)} sent issues and {len(found.drafts)} drafts match their Deliveries.") + "\n")
        return 1 if problems else 0
    try:
        result = convert(found, announcements, read_render=issues.get_render, read_item=lambda item_id: client.get_record("Item", item_id), account_id=account)
    except SendsNotFrozen as refused:
        out.write(str(refused) + "\n")
        return 1
    out.write((json.dumps(result.as_dict()) if args.json else f"Made {result.announcements} Announcements: {result.deliveries_sent} sent, {result.drafts} drafts, {result.unchanged} already converted, {len(result.mismatches)} counts or addresses differ.") + "\n")
    return 1 if result.mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
