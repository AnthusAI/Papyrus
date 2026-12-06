"""Starting a send (``start-send``) and the paced worker that mails it.

``start_send`` is the account worker's call for one approved roundup Delivery: it re-validates, opens the attempt and hands it to ``PluginEmail`` (``plugin_email.py``), which renders the issue once and
queues the subscribers in messages of up to 50. ``Sender.process`` handles one queue message: for each address it claims a ledger row *before* calling SES, so a retried message never mails anyone
twice. When every address is accounted for the attempt is settled (the Delivery is ``sent``, its counts written) and the issue is archived.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Mapping

from papyrus_content.announcements import records

from .compose import personalise
from .issue_records import ISSUE_ID, ledger_token
from .issues import IssueService, log
from .plugin_email import BATCH_SIZE  # noqa: F401 - the readers in one queue message
from .store import iso

BY = "start-send"
QUEUE_BATCH_LIMIT = 10  # SQS SendMessageBatch
HID = re.compile(r"[0-9a-f]{32}")
MINIMUM_RATE = 1.0
RATE_CACHE_SECONDS = 5 * 60
THROTTLE_CODES = frozenset({"Throttling", "ThrottlingException", "TooManyRequestsException", "Throttled", "RequestLimitExceeded"})
THROTTLE_PAUSES = (1.0, 2.0, 4.0)
#: Stop starting new addresses when this little time is left; the rest of the message goes back to the queue.
SAFETY_MARGIN_MS = 75_000


class SendQueue:
    def __init__(self, queue_url: str, client: Any = None) -> None:
        self.queue_url = queue_url
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            import boto3

            self._client = boto3.client("sqs")
        return self._client

    def send(self, token: str, hids: list[str], **fields: Any) -> None:
        self.client.send_message(QueueUrl=self.queue_url, MessageBody=json.dumps({"issueId": token, "hids": hids, **fields}))

    def send_batches(self, token: str, batches: list[list[str]], **fields: Any) -> None:
        """``fields`` say which Delivery and attempt the readers belong to (``deliveryId``, ``eventId``) and where the rendered mail is (``render``)."""
        for offset in range(0, len(batches), QUEUE_BATCH_LIMIT):
            entries = [
                {"Id": str(offset + index), "MessageBody": json.dumps({"issueId": token, "hids": hids, **fields})}
                for index, hids in enumerate(batches[offset : offset + QUEUE_BATCH_LIMIT])
            ]
            response = self.client.send_message_batch(QueueUrl=self.queue_url, Entries=entries)
            if response.get("Failed"):
                raise RuntimeError(f"{len(response['Failed'])} queue messages were refused")


def start_send(service: IssueService, issue_id: str) -> dict[str, Any]:
    """The ``start-send`` task: the one-time schedule of an approved issue fired, or the worker's finishing call found a send that was not handed over.

    Guards, in order, all before an attempt opens (so a refusal leaves nothing open): the Delivery is releasable (approved version, its time), the postal address resolves, the site is
    not paused, the issue renders and is not too large. Then the account's one worker (``attempts.AccountWorker``) opens the attempt and hands it to ``PluginEmail``. A send that was
    handed over only in part (a crash between the counters and the queue) is settled instead, which hands the same event over again."""
    from papyrus_content.announcements.attempts import NotReleasable
    from papyrus_content.announcements.records import OPEN_OUTCOMES, open_attempt_of, PAUSED_CODE

    from .issue_records import note_of, status_of
    from .plugin_email import NotSendable

    deliveries = service.deliveries
    row = deliveries.get(issue_id) if isinstance(issue_id, str) else None
    if row is None or not service.is_roundup_delivery(row):
        return {"status": "missing"}
    attempt = open_attempt_of(row)
    if attempt is not None and attempt.get("outcome") in OPEN_OUTCOMES:
        row = service.worker().settle(issue_id, by=BY, now=_now(service))
        finish_if_complete(service, issue_id)
        return {"status": status_of(row)}
    now = _now(service)
    ok, why = deliveries.releasable(row, now)
    if not ok:
        log("send_not_releasable", issue_id, reason=why)
        return {"status": "ignored", "was": status_of(row), "note": note_of(row) or why}
    text = deliveries.sent_text(deliveries.get(issue_id) or row)
    try:
        service.transport.render(row, text or "")
        if service.compliance.is_paused():
            raise NotSendable(PAUSED_CODE)
    except NotSendable as refused:
        reason = str(refused)
        if row.get("state") in (records.DRAFTED, records.READY):
            deliveries.block(row, reason, by=BY, now=now)
        log("send_blocked", issue_id, note=reason)
        return {"status": "blocked", "note": reason}
    try:
        sent = service.worker().send(issue_id, by=BY, now=now)
    except NotReleasable as waiting:
        return {"status": "ignored", "note": waiting.reason}
    log("send_started", issue_id, recipients=int((sent.get("counts") or {}).get("queued", 0)))
    finish_if_complete(service, issue_id)
    return {"status": status_of(service.deliveries.get(issue_id) or sent)}


def _now(service: IssueService) -> str:
    return iso(service.clock())


def finish_if_complete(service: IssueService, issue_id: str) -> bool:
    """When every queued address is accounted for, settle the attempt (the Delivery is ``sent``), write its counts, and archive the issue. True only for the call that sees it sent
    with no archive address yet. Cheap while readers remain: one read of the counters."""
    from papyrus_content.announcements.records import SENT

    row = service.deliveries.get(issue_id)
    if row is None or row.get("state") != SENT and service.ledger.unfinished(ledger_token(issue_id)):
        return False
    row = service.worker().settle(issue_id, by=BY, now=_now(service)) if row.get("state") != SENT else row
    if row.get("state") != SENT:
        return False
    log("send_completed", issue_id)
    return service.archive(issue_id)


class Pacer:
    """Keeps sends under SES's MaxSendRate (from ``sesv2 get_account``, cached for five minutes)."""

    def __init__(self, ses_client: Any, *, monotonic: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> None:
        self.ses_client = ses_client
        self.monotonic = monotonic
        self.sleep = sleep
        self._rate: tuple[float, float] | None = None
        self._last: float | None = None

    def rate(self) -> float:
        now = self.monotonic()
        if self._rate is None or now - self._rate[0] > RATE_CACHE_SECONDS:
            try:
                value = float(self.ses_client.get_account()["SendQuota"]["MaxSendRate"])
            except Exception:  # noqa: BLE001 - unknown: assume the sandbox rate
                value = MINIMUM_RATE
            self._rate = (now, max(value, MINIMUM_RATE))
        return self._rate[1]

    def wait(self) -> None:
        interval = 1.0 / self.rate()
        if self._last is not None:
            pause = self._last + interval - self.monotonic()
            if pause > 0:
                self.sleep(pause)
        self._last = self.monotonic()


class Sender:
    """The worker's logic for one queue message."""

    def __init__(self, service: IssueService, *, pacer: Pacer, sleep: Callable[[float], None] = time.sleep) -> None:
        self.service = service
        self.pacer = pacer
        self.sleep = sleep

    def _attempt(self, delivery_id: str, event_id: str) -> tuple[dict[str, Any] | None, str]:
        """The Delivery and why a message for it is dropped (``""`` when the attempt it belongs to is the one sending)."""
        row = self.service.deliveries.get(delivery_id)
        if row is None:
            return None, "missing"
        attempt = records.open_attempt_of(row)
        if row.get("state") != records.SENDING or attempt is None or attempt.get("eventId") != event_id:
            return row, str(row.get("state"))
        return row, ""

    def process(self, body: Mapping[str, Any], remaining_ms: Callable[[], int] = lambda: 10**9) -> dict[str, Any]:
        service = self.service
        token, delivery_id, event_id = body.get("issueId"), body.get("deliveryId"), body.get("eventId")
        hids = [hid for hid in body.get("hids", []) if isinstance(hid, str) and HID.fullmatch(hid)] if isinstance(body.get("hids"), list) else []
        names = body.get("render") if isinstance(body.get("render"), dict) else {}
        if not (isinstance(token, str) and isinstance(delivery_id, str) and ISSUE_ID.fullmatch(delivery_id) and isinstance(event_id, str) and token == ledger_token(delivery_id)
                and isinstance(names.get("html"), str) and isinstance(names.get("text"), str)):
            return {"dropped": "malformed"}
        row, dropped = self._attempt(delivery_id, event_id)
        if dropped:
            return {"dropped": dropped}
        if service.compliance.is_paused():
            service.stop_attempt(delivery_id, code=records.PAUSED_CODE, by=BY)
            log("send_blocked", delivery_id, note="site paused")
            return {"dropped": "paused"}
        html, text = service.deliveries.files.get(delivery_id, names["html"]), service.deliveries.files.get(delivery_id, names["text"])
        if html is None or text is None:
            raise RuntimeError(f"issue {delivery_id} has no rendered mail")  # retried, then the dead letter queue
        subject = (service.subject_of(row) if row else "") or ""
        list_id = (row.get("audience") or [""])[0] if row else ""
        outcome = {"sent": 0, "failed": 0, "suppressed": 0, "skipped": 0, "handled": 0}
        for position, hid in enumerate(hids):
            if remaining_ms() < SAFETY_MARGIN_MS:
                service.queue.send(token, hids[position:], deliveryId=delivery_id, eventId=event_id, render=names)
                outcome["requeued"] = len(hids) - position
                break
            if position % 10 == 0 and position:
                _, dropped = self._attempt(delivery_id, event_id)
                if dropped:
                    outcome["dropped"] = dropped
                    break
            outcome[self._one(token, hid, list_id, {"subject": subject, "html": html, "text": text})] += 1
        finish_if_complete(service, delivery_id)
        return outcome

    def _one(self, token: str, hid: str, list_id: str, rendered: Mapping[str, Any]) -> str:
        service, ledger = self.service, self.service.ledger
        now = service.clock()
        if service.compliance.is_suppressed(hid):
            return "suppressed" if ledger.settle_unsent(token, hid, "suppressed", now) else "handled"
        profile = service.profile(hid)
        if profile is None or profile.get("status") != "confirmed" or ledger.membership_status(hid, list_id) != "subscribed":
            return "skipped" if ledger.settle_unsent(token, hid, "skipped", now) else "handled"
        if not ledger.claim(token, hid, now):
            # Handled before. A row still ``claimed`` means a worker died between the claim and the answer from SES:
            # never mail it again, and count it as failed so the issue can finish.
            ledger.record_outcome(token, hid, "failed", now, error="interrupted")
            return "handled"
        urls = service.compliance.manage_urls(hid, list_id)
        html, text = personalise(rendered["html"], rendered["text"], manage_url=urls["manage_url"], unsubscribe_url=urls["unsubscribe_url"])
        return self._deliver(token, hid, list_id, profile["email"], rendered["subject"], html, text, urls["one_click_url"])

    def _deliver(self, token: str, hid: str, list_id: str, address: str, subject: str, html: str, text: str, one_click_url: str) -> str:
        service, ledger = self.service, self.service.ledger
        headers = {"List-Unsubscribe": f"<{one_click_url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
        tags = {"site": service.settings.site_id, "list": list_id, "issue": token, "sub": hid}
        error = "unknown"
        for attempt in range(len(THROTTLE_PAUSES) + 1):
            self.pacer.wait()
            try:
                message_id = service.mailer.send_issue(to=address, subject=subject, html=html, text=text, headers=headers, tags=tags)
            except Exception as problem:  # noqa: BLE001 - the ledger records the code, never the address
                error = _error_code(problem)
                if error in THROTTLE_CODES and attempt < len(THROTTLE_PAUSES):
                    self.sleep(THROTTLE_PAUSES[attempt])
                    continue
                ledger.record_outcome(token, hid, "failed", service.clock(), error=error)
                return "failed"
            ledger.record_outcome(token, hid, "sent", service.clock(), message_id=message_id)
            return "sent"
        return "failed"  # pragma: no cover - the loop always returns


def _error_code(problem: Exception) -> str:
    response = getattr(problem, "response", None)
    code = (response or {}).get("Error", {}).get("Code") if isinstance(response, dict) else None
    return str(code or type(problem).__name__)[:100]
