"""Roundup issues on the Announcement and Delivery records, and the newsroom operations on them (docs/newsletter.md).

An issue is an Announcement (once-only key ``roundup:<list>:<period>``) and one email Delivery; the issue's id is the Delivery's id. The words are a file in S3, approval and its time are the
Delivery's (``approvedVersion``, ``releaseAt``), its counts and its archive address are the Delivery's too, and the attempt that sends it is the Delivery's attempt log
(``announcements.attempts``). Nothing about an issue is a row of the newsletter table except the per-reader send ledger (``ledger.py``), which holds the readers.

Statuses (``issue_records.status_of``): draft, scheduled, sending, sent, blocked, stopped, cancelled. A roundup is born ``draft``: words, no approval. Alerts are not issues: an alert is the
email Delivery of an Announcement (``list_cadence/announce.py``).
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from papyrus_content.announcements import records
from papyrus_content.announcements.attempts import AccountWorker, Attempts, AttemptClosed
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.deliveries import Conflict
from papyrus_content.announcements.records import RecordError

from . import addresses
from ..staff_groups import STAFF_GROUPS
from .compose import render
from .issue_records import ISSUE_ID, edited_since_approval, ledger_token, split_words, status_of, summary as record_summary
from .ledger import SendLedger
from .plugin_email import PluginEmail
from .store import Store, iso

Response = dict[str, Any]

APPROVABLE = ("draft", "scheduled", "blocked")  # blocked: fixed at its cause, then approved again
EDITORS = STAFF_GROUPS
ADMINS = frozenset({"admin"})
BY = "newsletter"


def reply(status_code: int, **body: Any) -> Response:
    return {"statusCode": status_code, "body": body}


def failure(status_code: int, error: str, message: str = "") -> Response:
    return reply(status_code, ok=False, error=error, message=message or error.replace("_", " "))


FORBIDDEN = failure(403, "forbidden", "This needs a different role.")


def groups_of(event: Mapping[str, Any]) -> set[str]:
    groups = (event.get("identity") or {}).get("groups")  # AppSync's verified list; a bare string is malformed, not a group
    return {group for group in groups if isinstance(group, str)} if isinstance(groups, list) else set()


def allowed(event: Mapping[str, Any], roles: frozenset[str]) -> bool:
    """The caller's role, taken from the identity claims AppSync verified (the AppSync rule is the first check, this the second)."""
    return bool(groups_of(event) & roles)


def actor_of(event: Mapping[str, Any]) -> str:
    identity = event.get("identity") or {}
    value = identity.get("username") or identity.get("sub") or ""
    return str(value)[:200]


def input_of(event: Mapping[str, Any]) -> dict[str, Any]:
    raw = event.get("input")
    if isinstance(raw, (str, bytes)):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


def parse_time(value: Any) -> float | None:
    """An ISO 8601 time (``Z`` or an offset; no zone means UTC) or epoch seconds, as epoch seconds."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


class IssueService:
    """The operations behind the newsroom panel, the roundup schedule and the send. Collaborators are injected."""

    def __init__(
        self,
        *,
        settings: Any,
        store: Store,
        mailer: Any,
        compliance: Any,
        postal: Any,
        scheduler: Any,
        queue: Any,
        content: Callable[[], Any],
        announcements: Callable[[], Announcements] | Announcements,
        account_id: Callable[[], str] | str,
        publisher: Callable[[str], Mapping[str, Any]],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.settings = settings
        self.store = store
        self.ledger = SendLedger(store)
        self.mailer = mailer
        self.compliance = compliance
        self.postal = postal
        self.scheduler = scheduler
        self.queue = queue
        self._content_factory = content
        self._content: Any = None
        self._announcements = announcements
        self._account_id = account_id
        self.publisher = publisher
        self.clock = clock
        self.transport = PluginEmail(self)

    @property
    def content(self) -> Any:
        if self._content is None:
            self._content = self._content_factory()
        return self._content

    @property
    def announcements(self) -> Announcements:
        if callable(self._announcements):
            self._announcements = self._announcements()
        return self._announcements

    @property
    def deliveries(self) -> Any:
        return self.announcements.deliveries

    @property
    def account_id(self) -> str:
        account = self._account_id() if callable(self._account_id) else self._account_id
        if not account:
            raise RecordError("The site's sending account is not known: set PAPYRUS_TENANT_ID.")
        return account

    def worker(self) -> AccountWorker:
        """The one worker of the site's email account: every attempt of a roundup passes through it, with this plugin's transport."""
        return AccountWorker(self.deliveries, self.transport, records.EMAIL, self.account_id)

    def profile(self, hid: str) -> dict[str, Any] | None:
        return self.store.get_profile(hid)

    def roundup_list(self, list_id: Any) -> Mapping[str, Any] | None:
        entry = self.settings.list_named(list_id) if isinstance(list_id, str) else None
        return entry if entry is not None and entry.get("kind") == "roundup" else None

    def is_roundup_delivery(self, row: Mapping[str, Any]) -> bool:
        audience = row.get("audience") or []
        return row.get("channel") == records.EMAIL and row.get("accountId") == self.account_id and bool(audience) and self.roundup_list(audience[0]) is not None

    def subject_of(self, row: Mapping[str, Any]) -> str:
        text = self.deliveries.sent_text(row) if row.get("state") in (records.SENDING, records.SENT) else self.deliveries.text(row)
        entry = self.settings.list_named((row.get("audience") or [""])[0]) or {}
        return split_words(text or "", entry.get("name", ""))[0]

    # -- reads --------------------------------------------------------------------------------------------------

    def list(self, event: Mapping[str, Any]) -> Response:
        if not allowed(event, EDITORS):
            return FORBIDDEN
        wanted = input_of(event)
        limit = wanted.get("limit") if isinstance(wanted.get("limit"), int) and not isinstance(wanted.get("limit"), bool) else 50
        limit = max(1, min(limit, 200))
        found: list[dict[str, Any]] = []
        for row in self.deliveries.for_account(records.EMAIL, self.account_id):   # newest first, one page at a time: reading stops at the limit
            if not self.is_roundup_delivery(row):
                continue
            if isinstance(wanted.get("listId"), str) and (row.get("audience") or [""])[0] != wanted["listId"]:
                continue
            if isinstance(wanted.get("status"), str) and status_of(row) != wanted["status"]:
                continue
            found.append(self._summary(row))
            if len(found) >= limit:
                break
        return reply(200, ok=True, issues=found)

    def _summary(self, row: Mapping[str, Any]) -> dict[str, Any]:
        entry = self.settings.list_named((row.get("audience") or [""])[0])
        return record_summary(row, entry["name"] if entry is not None else None)

    def get(self, event: Mapping[str, Any]) -> Response:
        if not allowed(event, EDITORS):
            return FORBIDDEN
        row = self.find(input_of(event))
        if row is None:
            return failure(404, "not_found", "No such issue.")
        if row.get("state") == records.SENT:   # the provider reports delivery, bounces and complaints after the send: the counts follow them
            row = self.worker().refresh_counts(row["id"], by=BY, now=iso(self.clock()))
        out = {**self._summary(row), "subject": self.subject_of(row)}
        if row.get("approvedVersion") is not None:
            out["contentHash"] = row.get("contentHash")
            out["editedSinceApproval"] = edited_since_approval(row)
        return reply(200, ok=True, issue=out)

    def find(self, wanted: Mapping[str, Any]) -> dict[str, Any] | None:
        issue_id = wanted.get("issueId")
        if not isinstance(issue_id, str) or not ISSUE_ID.fullmatch(issue_id):
            return None
        row = self.deliveries.get(issue_id)
        return row if row is not None and self.is_roundup_delivery(row) else None

    # -- state changes (admin) ----------------------------------------------------------------------------------

    def approve(self, event: Mapping[str, Any]) -> Response:
        """Approve the newest version of the issue for a send time: the Delivery's approval, its release time, and the one-time schedule that starts the send."""
        from .scheduler import effective_send_time, schedule_name

        if not allowed(event, ADMINS):
            return FORBIDDEN
        wanted = input_of(event)
        row = self.find(wanted)
        if row is None:
            return failure(404, "not_found", "No such issue.")
        status = status_of(row)
        if status not in APPROVABLE or (row.get("state") == records.BLOCKED and row.get("blockedReason") == records.CHECK_FAILED_CODE):
            return failure(409, "invalid_state", f"An issue that is {status} cannot be approved.")
        entry = self.settings.list_named((row.get("audience") or [""])[0])
        if entry is None:
            return failure(409, "invalid_state", "The issue's list is no longer configured.")
        text = self.deliveries.text(row)
        if text is None:
            return failure(409, "item_missing", "The issue has no words yet.")
        try:
            render(self.settings, entry["name"], self.transport.source_of(row, text)[0], self.postal.resolve() or POSTAL_PLACEHOLDER, entry=entry)
        except Exception as error:  # noqa: BLE001 - a body that cannot render is the editor's to fix
            return failure(422, "render_failed", f"The issue cannot be rendered: {type(error).__name__}.")
        now = self.clock()
        send_at, adjusted = effective_send_time(parse_time(wanted.get("sendAt")), now)
        name = schedule_name(self.settings.site_id, ledger_token(row["id"]))
        was_scheduled = status == "scheduled"
        self.scheduler.upsert(name, row["id"], send_at)
        actor = actor_of(event)
        try:
            if row.get("state") == records.BLOCKED:
                row = self.deliveries.resume(row, by=actor)
            if row.get("state") == records.DRAFTED:
                row = self.deliveries.mark_ready(row, by=actor)
            row = self.deliveries.move_release(row, iso(send_at), by=actor)
            row = self.deliveries.approve(row, version=int(row["version"]), by=actor)
        except (Conflict, RecordError):
            if not was_scheduled:
                self.scheduler.delete(name)
            return failure(409, "invalid_state", "The issue changed; reload it.")
        warnings = [] if self.postal.resolve() else ["postal address missing: the send will be blocked until it is configured"]
        log("issue_approved", row["id"], status="scheduled")
        return reply(200, ok=True, issue=self._summary(row), adjusted=adjusted, warnings=warnings)

    def cancel(self, event: Mapping[str, Any]) -> Response:
        if not allowed(event, ADMINS):
            return FORBIDDEN
        row = self.find(input_of(event))
        if row is None:
            return failure(404, "not_found", "No such issue.")
        if status_of(row) != "scheduled":
            return failure(409, "invalid_state", "Only a scheduled issue can be cancelled; stop one that is sending.")
        from .scheduler import schedule_name

        self.scheduler.delete(schedule_name(self.settings.site_id, ledger_token(row["id"])))
        try:
            row = self.deliveries.retract_approval(row, by=actor_of(event))
        except (Conflict, RecordError):
            return failure(409, "invalid_state", "The issue started sending; stop it instead.")
        log("issue_cancelled", row["id"], status="draft")
        return reply(200, ok=True, issue=self._summary(row))

    def stop_attempt(self, issue_id: str, *, code: str, by: str) -> dict[str, Any] | None:
        """End the attempt that is sending with a refusal: the Delivery becomes ``blocked`` when the code is the pause and ``failed`` (an issue ``stopped``) for any other."""
        row = self.deliveries.get(issue_id)
        attempt = records.open_attempt_of(row) if row else None
        if row is None or row.get("state") != records.SENDING or attempt is None:
            return None
        try:
            return Attempts(self.deliveries).close(issue_id, int(attempt["number"]), records.ATTEMPT_REFUSED, by=by, code=code)
        except AttemptClosed:
            return None

    def stop(self, event: Mapping[str, Any]) -> Response:
        if not allowed(event, ADMINS):
            return FORBIDDEN
        row = self.find(input_of(event))
        if row is None:
            return failure(404, "not_found", "No such issue.")
        stopped = self.stop_attempt(row["id"], code=f"stopped by {actor_of(event)}", by=actor_of(event)) if status_of(row) == "sending" else None
        if stopped is None:
            return failure(409, "invalid_state", "Only an issue that is sending can be stopped.")
        log("issue_stopped", row["id"], status="stopped")
        return reply(200, ok=True, issue=self._summary(stopped))

    # -- editors and admins -------------------------------------------------------------------------------------

    def create_draft(self, event: Mapping[str, Any]) -> Response:
        if not allowed(event, EDITORS):
            return FORBIDDEN
        entry = self.roundup_list(input_of(event).get("listId"))
        if entry is None:
            return failure(400, "bad_request", "Name a roundup list.")
        from .roundup import assemble

        result = assemble(self, entry, manual=True, actor=actor_of(event))
        return reply(200, ok=True, **result)

    def preview(self, event: Mapping[str, Any]) -> Response:
        if not allowed(event, EDITORS):
            return FORBIDDEN
        row = self.find(input_of(event))
        if row is None:
            return failure(404, "not_found", "No such issue.")
        entry = self.settings.list_named((row.get("audience") or [""])[0])
        if entry is None:
            return failure(409, "invalid_state", "The issue's list is no longer configured.")
        text = self.deliveries.text(row)
        if text is None:
            return failure(409, "item_missing", "The issue has no words yet.")
        address = self.postal.resolve()
        try:
            rendered = render(self.settings, entry["name"], self.transport.source_of(row, text)[0], address or POSTAL_PLACEHOLDER, manage_url="#preview", unsubscribe_url="#preview", entry=entry)
        except Exception as error:  # noqa: BLE001
            return failure(422, "render_failed", f"The issue cannot be rendered: {type(error).__name__}.")
        return reply(
            200, ok=True, subject=rendered.subject, html=rendered.html, text=rendered.text,
            bytes=len(rendered.html.encode("utf-8")), postalAddress=bool(address), contentHash=row.get("contentHash"),
        )

    def test_send(self, event: Mapping[str, Any]) -> Response:
        """One copy to the signed-in editor's own address. The recipient comes from the identity claims, never from the input."""
        if not allowed(event, EDITORS):
            return FORBIDDEN
        identity = event.get("identity") or {}
        recipient = addresses.normalize(identity["email"]) if isinstance(identity.get("email"), str) else ""
        if not addresses.is_valid(recipient):
            return failure(400, "no_address", "Your account has no email address to send a test to.")
        row = self.find(input_of(event))
        if row is None:
            return failure(404, "not_found", "No such issue.")
        entry = self.settings.list_named((row.get("audience") or [""])[0])
        if entry is None:
            return failure(409, "invalid_state", "The issue's list is no longer configured.")
        address = self.postal.resolve()
        if not address:
            return failure(409, "postal_address_missing", "Configure the postal address before sending.")
        text = self.deliveries.text(row)
        if text is None:
            return failure(409, "item_missing", "The issue has no words yet.")
        try:
            rendered = render(self.settings, entry["name"], self.transport.source_of(row, text)[0], address, manage_url="#test", unsubscribe_url="#test", subject_prefix="[Test] ", entry=entry)
        except Exception as error:  # noqa: BLE001
            return failure(422, "render_failed", f"The issue cannot be rendered: {type(error).__name__}.")
        self.mailer.send_issue(
            to=recipient, subject=rendered.subject, html=rendered.html, text=rendered.text, headers={},
            tags={"site": self.settings.site_id, "kind": "test"},
        )
        log("issue_test_sent", row["id"])
        return reply(200, ok=True)

    # -- scheduler tasks ----------------------------------------------------------------------------------------

    def assemble_roundup(self, event: Mapping[str, Any]) -> Response:
        entry = self.roundup_list(event.get("listId"))
        if entry is None:
            return failure(400, "bad_request", "Unknown roundup list.")
        from .roundup import assemble

        return reply(200, ok=True, **assemble(self, entry, manual=False, actor="roundup-schedule"))

    def start_send(self, event: Mapping[str, Any]) -> Response:
        from .send import start_send

        issue_id = event.get("issueId")
        if not isinstance(issue_id, str) or not ISSUE_ID.fullmatch(issue_id):
            return failure(400, "bad_request", "Missing issue id.")
        return reply(200, ok=True, **start_send(self, issue_id))

    def archive_issue(self, event: Mapping[str, Any]) -> Response:
        issue_id = event.get("issueId")
        if not isinstance(issue_id, str) or not ISSUE_ID.fullmatch(issue_id):
            return failure(400, "bad_request", "Missing issue id.")
        return reply(200, ok=True, archived=self.archive(issue_id))

    def archive(self, issue_id: str) -> bool:
        """Archive a sent issue: its Story is made from the words that went out and published, and the page is the Delivery's result address. True when this call archived it. A Delivery
        that is not sent, or that has its address already, is left. When publishing fails the mail is out and the Delivery stays sent with no address; a later call finishes it."""
        from .roundup import archive_item

        row = self.deliveries.get(issue_id)
        if row is None or row.get("state") != records.SENT or row.get("resultUrl") or not self.is_roundup_delivery(row):
            return False
        entry = self.settings.list_named(row["audience"][0])
        if entry is None or not entry.get("issueType"):
            return False
        try:
            item_id = archive_item(self, row, entry)
            result = self.publisher(item_id)
            url = result.get("url") if isinstance(result, Mapping) else None
            if url:
                self.deliveries.record_result(row, str(url), by=BY)
            announcement = self.announcements.get(row["announcementId"])
            if announcement and announcement.get("state") == records.PLANNED:
                self.announcements.release(announcement, max(iso(self.clock()), records.utc(row["releaseAt"]) or ""), by=BY)
        except Exception as error:  # noqa: BLE001 - the mail is out; publishing the archive page can be done again
            log("archive_failed", issue_id, error=type(error).__name__)
            return False
        return True


POSTAL_PLACEHOLDER = "Postal address is not configured"


def log(event: str, issue_id: str, **fields: Any) -> None:
    """One structured line. Never an address, a subscriber id or the postal address."""
    print(json.dumps({"event": event, "issue": issue_id, **fields}))
