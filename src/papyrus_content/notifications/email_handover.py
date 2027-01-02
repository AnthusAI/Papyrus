"""The site's side of an email Delivery's send (PPY-de0b7a): what the broadcast function does for the runner, and how the send is closed from Caducus's record.

**The hand-over.** The runner opens the attempt and asks this site's broadcast function to hand its event over (``announcements/remote_email.py``). Before anything reaches Caducus the site
reads its own record of the Delivery and refuses unless that very attempt is open on it, its locked version is the approved one (by a person, where the Delivery's review is ``hard``), its
release time has come, no correction replaced it, and the event goes to exactly the Delivery's lists (``refusal_of``). An event Caducus already has is not handed over again and not judged
again. Caducus accepts an event id once, makes one delivery for each reader of it, and claims each delivery before it mails it.

**The settling.** Everything that changes what Caducus knows about an attempt leaves a mark in the site's table (``Marks``): the hand-over, a page of the audience, a message mailed, an SES
event. The flush function, which runs each minute one at a time, settles each marked attempt (``settle_marked``): it reads Caducus's rows, closes the attempt when every reader's turn has
come, writes the counts, and records the Stories that went. It only reads Caducus: it never hands an event over, so settling cannot send. A mark is lifted only when the settling finished,
and only up to the change it saw, so a failure is tried again at the next minute and a later change is never missed. One settling a minute covers every change of that minute.

``FanOutPages`` counts the pages of an attempt's audience, so a send is not called finished while a page is still to come, and an empty list is told apart from an event nobody began.
"""
from __future__ import annotations

import hashlib
import logging
import time
from datetime import datetime
from typing import Any, Callable, Mapping

from caducus.notify.logs import emit
from caducus.notify.queues import Queues

from papyrus_content.announcements.attempts import AccountWorker, Attempts, HandoffBlocked
from papyrus_content.announcements.counts import total_cost, tally
from papyrus_content.announcements.deliveries import Deliveries
from papyrus_content.announcements.email_channel import KIND, PRODUCT, CaducusEmail
from papyrus_content.announcements.records import (
    ATTEMPT_SENT, EMAIL, HARD, MANUAL, SENDING, SENT, SYSTEM, RecordError, attempt_log, now_iso, open_attempt_of, utc,
)
from papyrus_content.announcements.settle_after_post import EVENT_PREFIX, delivery_of_event

LOGGER = logging.getLogger("papyrus.notifications.email_handover")
SETTLED_BY = "email settle"
MARKS = "DELIVERYSETTLE"
PAGE = "PAGE#"
#: A mark with nothing left to settle is kept a day (a later SES event raises it again) and then expires.
SETTLED_FOR = 24 * 3600
#: The runner wrote the attempt a moment before it asked, and the site's read of the row may lag that write: how often and how far apart the row is read until that write shows.
READS, READ_APART = 8, 0.5


# --- the pages of an attempt's audience -----------------------------------------------------------------------------------------------------------------


class FanOutPages(Queues):
    """Caducus's fan-out queue, with each page of a Delivery's event recorded before it is queued and marked done after it was handled."""

    def __init__(self, inner: Queues, store: Any, expires_at: Callable[[], int]):
        self._inner, self._store, self._expires_at = inner, store, expires_at

    @staticmethod
    def _key(body: Mapping[str, Any]) -> tuple[str, str]:
        page = hashlib.sha256(f"{body['list']}|{body.get('cursor') or ''}".encode("utf-8")).hexdigest()[:24]
        return f"EVENT#{body['fanout']}", PAGE + page

    @staticmethod
    def _counted(body: Mapping[str, Any]) -> bool:
        return str(body.get("fanout") or "").startswith(EVENT_PREFIX)

    def send(self, channel: str, body: Mapping[str, Any]) -> None:
        if self._counted(body):
            pk, sk = self._key(body)
            self._store.put_if_absent({"pk": pk, "sk": sk, "done": False, "expiresAt": self._expires_at()})
        self._inner.send(channel, body)

    def handled(self, body: Mapping[str, Any]) -> None:
        """The page was handled: its readers are queued, and the page after it, if there is one, was recorded."""
        if self._counted(body):
            self._store.update(*self._key(body), lambda row: {"expiresAt": self._expires_at(), **(row or {}), "done": True})

    def finished(self, event_id: str) -> bool | None:
        """Whether every page was handled; None when the event has none recorded (it was never fanned out)."""
        pages = self._store.query(f"EVENT#{event_id}", PAGE)
        return all(page["done"] for page in pages) if pages else None


def site_email(rt: Any) -> CaducusEmail:
    """The site's own Caducus records as an email channel that only reads: the answer about an attempt and the rows of its readers."""
    def no_facts(row: Mapping[str, Any], text: str) -> Mapping[str, Any]:
        raise RecordError("The site hands over the event it is given; it writes none.")

    return CaducusEmail(rt.router, rt.log, rt.settings.site_id, no_facts, fanned_out=rt.pages.finished)


# --- the hand-over --------------------------------------------------------------------------------------------------------------------------------------


def refusal_of(deliveries: Deliveries, row: Mapping[str, Any] | None, event: Mapping[str, Any], site_id: str, known_lists: set[str], now: str) -> str | None:
    """Why this event may not go to the readers, from the site's own record of its Delivery, or None."""
    if row is None:
        return "this site has no such Delivery"
    if row.get("channel") != EMAIL or row.get("mode") == MANUAL:
        return "it is not an email this site sends"
    if (event.get("kind"), event.get("product"), event.get("site")) != (KIND, PRODUCT, site_id):
        return "the event is not this site's"
    opened = open_attempt_of(row)
    if row.get("state") != SENDING or opened is None or opened.get("eventId") != event.get("eventId"):
        return "that attempt is not open on the Delivery"
    if not deliveries.is_approved(row):
        return "the version that would go is not approved"
    if (row.get("approval") == HARD or deliveries.released_by_person(row)) and row.get("approvedBy") in (None, "", SYSTEM):
        return "no person approved it"
    if not row.get("releaseAt") or utc(now) < row["releaseAt"]:
        return "its release time has not come"
    if not row.get("audience") or list(event.get("lists") or []) != list(row["audience"]):
        return "the event does not go to the Delivery's own lists"
    unknown = set(row["audience"]) - known_lists
    if unknown:
        return f"this site has no list {', '.join(sorted(unknown))}"
    replaced = Attempts(deliveries).structural_refusal(row)
    return f"{replaced}" if replaced else None


def _row_at(deliveries: Deliveries, delivery: str, revision: int, sleep: Callable[[float], None]) -> dict[str, Any] | None:
    row = None
    for attempt in range(READS):
        if attempt:
            sleep(READ_APART)
        row = deliveries.get(delivery)
        if row is not None and int(row.get("revision") or 1) >= revision:
            return row
    raise HandoffBlocked(f"{delivery} was not handed over: the site could not read the attempt that was just opened. Nothing was sent.")


def submit(rt: Any, deliveries: Deliveries, delivery: str, revision: int, event: Mapping[str, Any], *, now: str | None = None, sleep: Callable[[float], None] = time.sleep) -> None:
    """Hand one attempt's event to Caducus, once. ``HandoffBlocked`` when the site's own record says it may not go; nothing reached Caducus then."""
    event_id = str(event.get("eventId") or "")
    if delivery_of_event(event_id) != delivery:
        raise HandoffBlocked(f"{delivery} was not handed over: the event names another Delivery.")
    if rt.store.get(f"EVENT#{event_id}", "META") is None:   # Caducus has the event already when a hand-over is repeated: it finishes what it began and accepts nothing new
        row = _row_at(deliveries, delivery, revision, sleep)
        refused = refusal_of(deliveries, row, event, rt.settings.site_id, {str(entry["id"]) for entry in rt.settings.lists}, now or now_iso())
        if refused:
            raise HandoffBlocked(f"{delivery} was not handed over: {refused}. Nothing was sent.")
    rt.marks.change(event_id)   # before the hand-over, so an event Caducus took is settled even if this call never answers
    result = rt.router.handle_detail(dict(event))
    if result.outcome == "refused":
        LOGGER.warning("Caducus refused %s: %s", event_id, result.reason)   # its record of the event says so, and the settling closes the attempt as refused


def operate(rt: Any, deliveries: Callable[[], Deliveries], event: Mapping[str, Any]) -> dict[str, Any]:
    """The broadcast function's email operations (``remote_email.OPERATIONS``)."""
    from papyrus_content.announcements import remote_email

    operation = event["operation"]
    if operation == remote_email.READY:
        settings = rt.settings
        base = f"/{settings.base_path}" if settings.base_path else ""
        return {"ok": True, "siteId": settings.site_id, "fromName": settings.from_name, "siteUrl": settings.site_origin.rstrip("/") + base + "/", "lists": [str(entry["id"]) for entry in settings.lists]}
    if operation == remote_email.SUBMIT:
        submit(rt, deliveries(), str(event["deliveryId"]), int(event["revision"]), event["event"])
        return {"ok": True}
    channel = site_email(rt)
    if operation == remote_email.DELIVERY:
        answer = channel.delivery(str(event["eventId"]))
        return {"ok": True, "answer": {"status": answer.status, "code": answer.code, "cost": answer.cost} if answer else None}
    rows = [list(channel.records(str(event_id))) for event_id in event["eventIds"]]
    return {"ok": True, "counts": tally(rows), "cost": total_cost(rows)}


# --- the settling ---------------------------------------------------------------------------------------------------------------------------------------


class Marks:
    """The attempts whose Caducus record changed since they were last settled: one row for each, counting its changes and the last one that was settled."""

    def __init__(self, store: Any, clock: Callable[[], datetime], expires_at: Callable[[], int]):
        self._store, self._clock, self._expires_at = store, clock, expires_at

    def change(self, event_id: str) -> None:
        """Something about the event changed. An event that is not a Delivery's attempt (a confirmation) leaves no mark."""
        if delivery_of_event(event_id) is None:
            return
        self._store.update(MARKS, event_id, lambda row: {"settled": 0, **(row or {}), "changes": int((row or {}).get("changes") or 0) + 1, "expiresAt": self._expires_at()})

    def waiting(self) -> list[dict[str, Any]]:
        return [row for row in self._store.query(MARKS) if int(row["changes"]) > int(row["settled"])]

    def lift(self, mark: Mapping[str, Any]) -> None:
        """The event was settled as it stood at ``mark``. A change since then keeps it waiting."""
        def settled(row: Mapping[str, Any] | None) -> dict[str, Any]:
            current = dict(row or mark)
            current["settled"] = max(int(current["settled"]), int(mark["changes"]))
            if current["settled"] >= int(current["changes"]):
                current["expiresAt"] = int(self._clock().timestamp()) + SETTLED_FOR
            return current

        self._store.update(MARKS, mark["sk"], settled)

    def finished(self, event_id: str) -> None:
        """What follows a send was done for this event, so a later delivery, bounce or complaint only changes the counts."""
        self._store.update(MARKS, event_id, lambda row: {**(row or {}), "sentRecorded": True})


def settle(deliveries: Deliveries, email: CaducusEmail, event_id: str, *, recorded: bool = False, now: str | None = None) -> bool:
    """Bring one email Delivery up to Caducus's record of the attempt ``event_id`` names. Returns whether what follows a send (the Stories it carried, its Announcement on Today) is recorded.

    It only reads Caducus and never hands anything over: an attempt Caducus has no answer for stays open, shown as "Outcome unknown". Safe to repeat."""
    from papyrus_content.announcements.email_delivery import release_announcement

    now, delivery = now or now_iso(), delivery_of_event(event_id)
    row = deliveries.get(delivery) if delivery else None
    if row is None or row.get("channel") != EMAIL:
        return True
    worker = AccountWorker(deliveries, email, EMAIL, row["accountId"])
    entry = next((entry for entry in attempt_log(row) if entry.get("eventId") == event_id), None)
    if entry is None:
        return True
    opened = open_attempt_of(row)
    if opened is not None and opened.get("eventId") == event_id:
        row = worker.attempts.read(row["id"], opened, email, by=SETTLED_BY, now=now) or row
    elif row.get("state") == SENT and entry["outcome"] == ATTEMPT_SENT and not recorded:
        worker.attempts.finish_sent(row, by=SETTLED_BY, now=now)
    if row.get("state") == SENT and not recorded:
        release_announcement(deliveries, row, now)
        recorded = True
    worker.refresh_counts(row["id"], by=SETTLED_BY, now=now)
    return recorded


def settle_marked(rt: Any, deliveries: Callable[[], Deliveries], *, now: str | None = None) -> int:
    """Settle every attempt with a change since it was last settled. One that fails stays marked for the next minute and does not hold back the others; the first failure is raised at the end."""
    marks, failed, settled = rt.marks.waiting(), None, 0
    email = site_email(rt) if marks else None
    for mark in marks:
        event_id, recorded = mark["sk"], bool(mark.get("sentRecorded"))
        try:
            if settle(deliveries(), email, event_id, recorded=recorded, now=now) and not recorded:
                rt.marks.finished(event_id)
            rt.marks.lift(mark)
            settled += 1
        except Exception as error:   # noqa: BLE001 - the mark stays, so the next minute tries again; the failure is raised below, where the function's error alarm sees it
            emit(LOGGER, "email_settle_failed", eventId=event_id, reason=type(error).__name__)   # the words are in the traceback; a log line never holds an address
            failed = failed or error
    if failed is not None:
        raise failed
    return settled
