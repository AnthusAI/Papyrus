"""Roundup issues read from the announcement records, on any site (PPY-e490d0).

A roundup issue is an email Delivery of an Announcement whose once-only key is ``roundup:<list>:<period>`` (``records.roundup_key``); the Delivery's audience is the one list and its id is the
issue's id. These reads go through the operations every ``papyrus announcements`` command uses (the site's own Delivery records and list settings), so they need no plugin: a site that sends
through ``notifications`` has the same records as one that sends through ``newsletter``. ``issues list`` and ``issues show`` are these reads; ``deliveries test-send`` builds its request from them
(``trial_input``).
"""
from __future__ import annotations

from typing import Any, Iterator, Mapping

from . import records
from .deliveries import Deliveries


class IssueRefused(Exception):
    """A refusal in the caller's words. ``kind`` is ``not_found`` or ``invalid``."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def lists_of(client: Any) -> Mapping[str, Mapping[str, Any]]:
    """The site's list settings: each list's name, cadence, time zone and template."""
    from papyrus_content.agent_definitions.cli import list_settings_store_for_site

    tenant = getattr(client, "tenant_id", None)
    if not tenant:
        raise IssueRefused("invalid", "The site's tenant is not known, so its lists cannot be read: set PAPYRUS_TENANT_ID.")
    return list_settings_store_for_site(client).read(str(tenant)).document["lists"]


def is_issue(row: Mapping[str, Any], lists: Mapping[str, Mapping[str, Any]]) -> bool:
    from papyrus_content.list_cadence import roundup_email

    return row.get("channel") == records.EMAIL and roundup_email.roundup_lists(lists, row.get("audience") or ())


def _name(row: Mapping[str, Any], lists: Mapping[str, Mapping[str, Any]]) -> str | None:
    audience = row.get("audience") or [""]
    return (lists.get(audience[0]) or {}).get("name")


def listing(client: Any, *, list_id: str | None = None, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    """The site's roundup issues, newest first, as the panel summarises them (``newsletter.issue_records.summary``). Reading stops at ``limit``."""
    from papyrus_content.newsletter.issue_records import status_of, summary

    tenant = getattr(client, "tenant_id", None)
    lists = lists_of(client)
    found: list[dict[str, Any]] = []
    rows: Iterator[dict[str, Any]] = Deliveries(client).for_account(records.EMAIL, str(tenant))
    for row in rows:
        if not is_issue(row, lists):
            continue
        if list_id and (row.get("audience") or [""])[0] != list_id:
            continue
        if status and status_of(row) != status:
            continue
        found.append(summary(row, _name(row, lists)))
        if len(found) >= limit:
            break
    return found


def _issue(client: Any, delivery: str) -> tuple[Deliveries, dict[str, Any], Mapping[str, Mapping[str, Any]]]:
    deliveries = Deliveries(client)
    row = deliveries.get(delivery)
    lists = lists_of(client)
    if row is None or not is_issue(row, lists):
        raise IssueRefused("not_found", f"{delivery} is not an issue of a roundup list. Read the ids from issues list.")
    return deliveries, row, lists


def show(client: Any, delivery: str) -> dict[str, Any]:
    """One issue: its summary, whether it was edited after approval, and its entries."""
    from papyrus_content.list_cadence import roundup_email
    from papyrus_content.newsletter.issue_records import edited_since_approval, summary

    deliveries, row, lists = _issue(client, delivery)
    out = summary(row, _name(row, lists))
    if row.get("approvedVersion") is not None:
        out["contentHash"], out["editedSinceApproval"] = row.get("contentHash"), edited_since_approval(row)
    words = deliveries.text(row)
    if words:
        try:
            issue = roundup_email.parse(words)
        except roundup_email.RoundupError:
            return out
        out["entries"] = [entry.title or "(note)" for entry in issue.entries]
        if issue.intro:
            out["intro"] = issue.intro
    return out


def trial_input(client: Any, delivery: str) -> dict[str, Any]:
    """What the site's test-send operation is given: the issue's newest words, its list as the site's list settings hold it, and its release time. The recipient is never part of it; the operation reads it from the caller's verified claims."""
    from papyrus_content.list_cadence import roundup_email

    deliveries, row, lists = _issue(client, delivery)
    words = deliveries.text(row)
    if not words or not words.strip():
        raise IssueRefused("invalid", f"{delivery} has no words yet, so there is nothing to test.")
    try:
        if not roundup_email.parse(words).entries:
            raise IssueRefused("invalid", f"{delivery} has no entries yet, so there is nothing to test.")
    except roundup_email.RoundupError as error:
        raise IssueRefused("invalid", str(error)) from error
    list_id = (row.get("audience") or [""])[0]
    entry = lists[list_id]
    return {"issueId": delivery, "listId": list_id, "list": {key: entry[key] for key in ("name", "cadence", "timeZone")}, "words": words, "releaseAt": str(row["releaseAt"])}
