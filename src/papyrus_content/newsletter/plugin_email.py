"""The newsletter plugin's own email transport for a roundup Delivery: the site's readers are still in the newsletter table, so this is where an email attempt goes.

An email Delivery's attempt is one event, ``delivery:<deliveryId>:a<N>`` (``announcements.channel.attempt_event_id``), and the standard account worker (``attempts.AccountWorker``) opens
it, hands it over and settles it. Caducus is the transport the records are designed for (``announcements.email_channel.CaducusEmail``); until the readers move to it (PPY-824c14), the site's
email account has this one worker instead, with the same two contracts: ``Transport`` (``submit``, ``delivery``) and ``RecordSource`` (``records``). Nothing else sends a roundup, and the
Delivery's attempts, state, counts and result address are the same records either way.

``submit`` renders the issue once from the sendable version's words, keeps the rendered mail as files of the Delivery (S3; never a catalog row), opens the ledger's counters for the event
and puts the readers on the queue in messages of up to 50. Handing the same event over twice does nothing: a crash between the counters and the queue is finished by the same call, and the
ledger's claim before each mail keeps a reader from being mailed twice. ``delivery`` answers from the counters, and ``records`` from the ledger's rows (one reader each), so the
Delivery's counts are the ledger's.
"""
from __future__ import annotations

import hashlib
from typing import Any, Mapping, Sequence

from papyrus_content.announcements.attempts import ANSWER_FAILED, ANSWER_SENT, QUEUED, Answer
from papyrus_content.announcements.records import EMAIL, RecordError, utc

from .compose import MAXIMUM_RENDER_BYTES, IssueSource, render
from .issue_records import ledger_token, split_words
from .ledger import SendLedger
from .store import iso

BATCH_SIZE = 50
RENDER_HTML, RENDER_TEXT = "render-html", "render-text"
#: The ledger's statuses in the words of Caducus's delivery log, which ``counts.tally`` counts.
LEDGER_STATUS = {"claimed": "queued", "skipped": "skipped_preference"}


class NotSendable(RecordError):
    """The issue cannot be rendered for sending (no postal address, a body that does not render, too large). Said before an attempt opens, so no attempt is left open."""


def render_name(kind: str, rendered_html: str) -> str:
    """The file name of one rendered form: it names the mail's hash, so a changed postal address or body is a new file and a file is never overwritten."""
    return f"{kind}-{hashlib.sha256(rendered_html.encode('utf-8')).hexdigest()[:12]}"


class PluginEmail:
    def __init__(self, service: Any) -> None:
        self.service = service

    @property
    def ledger(self) -> SendLedger:
        return self.service.ledger

    def source_of(self, row: Mapping[str, Any], text: str) -> tuple[IssueSource, Mapping[str, Any]]:
        entry = self.service.settings.list_named((row.get("audience") or [""])[0])
        if entry is None:
            raise NotSendable("the issue's list is no longer configured")
        subject, body = split_words(text, entry["name"])
        return IssueSource(subject=subject, markus=body, preheader=""), entry

    def render(self, row: Mapping[str, Any], text: str) -> Any:
        """The issue as mail, or ``NotSendable`` saying why not. Reads nothing and writes nothing."""
        from papyrus_content.email_render import PostalAddressMissing

        source, entry = self.source_of(row, text)
        address = self.service.postal.resolve()
        if not address:
            raise NotSendable("postal address missing")
        try:
            rendered = render(self.service.settings, entry["name"], source, address, entry=entry)
        except PostalAddressMissing as error:
            raise NotSendable("postal address missing") from error
        except Exception as error:  # noqa: BLE001 - a body that cannot render is the editor's to fix
            raise NotSendable(f"render failed: {type(error).__name__}") from error
        if len((rendered.html + rendered.text).encode("utf-8")) > MAXIMUM_RENDER_BYTES:
            raise NotSendable("issue is too large to send")
        return rendered

    def submit(self, row: Mapping[str, Any], text: str, event_id: str) -> None:
        service = self.service
        if row["channel"] != EMAIL:
            raise RecordError(f"{row['id']} is a {row['channel']} Delivery; this is the email channel.")
        if not row.get("audience"):
            raise RecordError(f"{row['id']} names no lists, so there is nobody to send it to.")
        rendered = self.render(row, text)
        now = service.clock()
        names = {"html": render_name(RENDER_HTML, rendered.html), "text": render_name(RENDER_TEXT, rendered.html)}
        files = service.deliveries.files
        for name, body in ((names["html"], rendered.html), (names["text"], rendered.text)):
            if files.get(row["id"], name) is None:
                files.put(row["id"], body, now=utc(iso(now)), name=name)
        token = ledger_token(row["id"])
        list_id = row["audience"][0]
        hids = self.ledger.list_members(list_id)
        meta = self.ledger.begin(token, event_id, len(hids), now)
        if meta.get("enqueuedAt"):
            return   # this event was handed over before
        batches = [hids[offset : offset + BATCH_SIZE] for offset in range(0, len(hids), BATCH_SIZE)]
        service.queue.send_batches(token, batches, deliveryId=row["id"], eventId=event_id, render=names)
        self.ledger.mark_enqueued(token, service.clock())

    def delivery(self, event_id: str) -> Answer | None:
        """What the ledger's counters say about the event: nothing yet, readers still queued, or that every reader's turn has come. It is answered ``failed`` only when readers
        were tried and every one failed (as ``CaducusEmail.delivery``)."""
        delivery_id = self._delivery_of(event_id)
        meta = self.ledger.get_meta(ledger_token(delivery_id)) if delivery_id else None
        if meta is None or meta.get("eventId") != event_id:
            return None
        if not meta.get("enqueuedAt"):
            return Answer(QUEUED)
        counts = meta.get("counts") or {}
        queued = int(counts.get("queued", 0))
        done = {name: int(counts.get(name, 0)) for name in ("sent", "failed", "suppressed", "skipped")}
        if sum(done.values()) < queued:
            return Answer(QUEUED)
        if done["failed"] and not done["sent"]:
            return Answer(ANSWER_FAILED, code="every reader's mail failed")
        return Answer(ANSWER_SENT)

    @staticmethod
    def _delivery_of(event_id: str) -> str | None:
        """``delivery:<deliveryId>:a<N>`` as the Delivery's id."""
        head, _, rest = event_id.partition(":")
        delivery, _, attempt = rest.rpartition(":")
        return delivery if head == "delivery" and attempt.startswith("a") and delivery else None

    def records(self, event_id: str) -> Sequence[Mapping[str, Any]]:
        """One row for each reader of the Delivery's ledger, in Caducus's words, and one ``queued`` row for each reader the counters have not seen an answer for yet."""
        delivery_id = self._delivery_of(event_id)
        if delivery_id is None:
            return []
        token = ledger_token(delivery_id)
        meta = self.ledger.get_meta(token)
        if meta is None:
            return []
        rows = [{"recipientKey": row["sk"].removeprefix("SEND#"), "status": LEDGER_STATUS.get(row["status"], row["status"])} for row in self.ledger.rows(token)]
        waiting = int((meta.get("counts") or {}).get("queued", 0)) - len(rows)
        return [*rows, *({"recipientKey": f"waiting-{number}", "status": "queued"} for number in range(max(0, waiting)))]
