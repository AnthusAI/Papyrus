"""The per-reader send ledger of one issue's Delivery, and its counters (docs/newsletter.md, "Sending").

The ledger is the one thing about an issue that stays in the newsletter table, because it holds the readers: the Caducus move (``PPY-824c14``) is what takes it, not the move of the
roundup onto the Announcement and Delivery records. It is named by the Delivery's ledger token (``issue_records.ledger_token``, one for every attempt of the Delivery), so a send that
resumes after a pause skips every reader an earlier attempt already handled.

Rows (single table):
  ISSUE#<token> / META        ``counts`` (queued, sent, failed, suppressed, skipped, delivered, bounced, complained), ``eventId`` of the attempt that is sending and ``enqueuedAt``
                              once every message is on the queue. No subject, no status, no approval and no words: those are the Delivery's.
  ISSUE#<token> / SEND#<hid>  ``claimed`` before SES is called (at most once), then ``sent``, ``failed``, ``suppressed`` or ``skipped``; later ``delivered``, ``bounced`` or
                              ``complained``. Each carries ``gsiHid`` = <hid>, which puts it in the sparse ``byHid`` index so erasure finds a subscriber's rows with one query.
"""
from __future__ import annotations

from typing import Any

from .store import Store, _de, _ser, iso

COUNT_KEYS = ("queued", "sent", "failed", "suppressed", "skipped", "delivered", "bounced", "complained")
TERMINAL_COUNTS = ("sent", "failed", "suppressed", "skipped")


def meta_key(token: str) -> dict[str, str]:
    return {"pk": f"ISSUE#{token}", "sk": "META"}


def send_key(token: str, hid: str) -> dict[str, str]:
    return {"pk": f"ISSUE#{token}", "sk": f"SEND#{hid}"}


def send_row(token: str, hid: str, status: str, now: float) -> dict[str, Any]:
    """A new ledger row. ``gsiHid`` puts it in the sparse ``byHid`` index, so erasing a subscriber finds their rows in one query."""
    return {**send_key(token, hid), "gsiHid": hid, "status": status, "at": iso(now)}


class SendLedger:
    """DynamoDB access for the ledger and its counters. Every count change is one transaction with the row it counts."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self.client = store.client
        self.table = store.table_name

    # -- the counters -------------------------------------------------------------------------------------------

    def get_meta(self, token: str) -> dict[str, Any] | None:
        response = self.client.get_item(TableName=self.table, Key=_ser(meta_key(token)), ConsistentRead=True)
        return _de(response["Item"]) if "Item" in response else None

    def begin(self, token: str, event_id: str, queued: int, now: float) -> dict[str, Any]:
        """Open the counters for the attempt whose event is ``event_id``. The first attempt makes the row; a later attempt of the same Delivery (a resume) keeps every count, moves
        the row to the new event and sets ``queued`` to the readers on the list now. Handing over the same event twice changes nothing."""
        meta = self.get_meta(token)
        if meta is None:
            row = {**meta_key(token), "eventId": event_id, "counts": {name: 0 for name in COUNT_KEYS} | {"queued": queued}, "createdAt": iso(now)}
            try:
                self.client.put_item(TableName=self.table, Item=_ser(row), ConditionExpression="attribute_not_exists(pk)")
                return row
            except self.client.exceptions.ConditionalCheckFailedException:
                meta = self.get_meta(token) or {}
        if meta.get("eventId") != event_id:
            self.client.update_item(
                TableName=self.table, Key=_ser(meta_key(token)), UpdateExpression="SET eventId = :e, #counts.queued = :q REMOVE enqueuedAt",
                ExpressionAttributeNames={"#counts": "counts"}, ExpressionAttributeValues=_ser({":e": event_id, ":q": queued}),
            )
            meta = self.get_meta(token) or {}
        return meta

    def mark_enqueued(self, token: str, now: float) -> None:
        self.client.update_item(
            TableName=self.table, Key=_ser(meta_key(token)), UpdateExpression="SET enqueuedAt = :at", ExpressionAttributeValues=_ser({":at": iso(now)}),
        )

    def unfinished(self, token: str) -> bool:
        """Whether some queued reader has no answer yet: the terminal counts are under ``queued``."""
        meta = self.get_meta(token)
        counts = (meta or {}).get("counts") or {}
        return sum(int(counts.get(name, 0)) for name in TERMINAL_COUNTS) < int(counts.get("queued", 0))

    # -- the ledger ---------------------------------------------------------------------------------------------

    def claim(self, token: str, hid: str, now: float) -> bool:
        """Create the ledger row before calling SES. False when the row exists: someone already handled this address."""
        try:
            self.client.put_item(
                TableName=self.table, Item=_ser(send_row(token, hid, "claimed", now)), ConditionExpression="attribute_not_exists(pk)",
            )
        except self.client.exceptions.ConditionalCheckFailedException:
            return False
        return True

    def get_send(self, token: str, hid: str) -> dict[str, Any] | None:
        response = self.client.get_item(TableName=self.table, Key=_ser(send_key(token, hid)), ConsistentRead=True)
        return _de(response["Item"]) if "Item" in response else None

    def rows(self, token: str) -> list[dict[str, Any]]:
        """Every reader's ledger row of the Delivery: one query on its partition."""
        found: list[dict[str, Any]] = []
        start: dict[str, Any] | None = None
        while True:
            page = self.client.query(
                TableName=self.table, KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)", ConsistentRead=True,
                ExpressionAttributeValues=_ser({":pk": f"ISSUE#{token}", ":prefix": "SEND#"}), **({"ExclusiveStartKey": start} if start else {}),
            )
            found += [_de(item) for item in page.get("Items", [])]
            start = page.get("LastEvaluatedKey")
            if not start:
                return found

    def _transact(self, items: list[dict[str, Any]]) -> bool:
        try:
            self.client.transact_write_items(TransactItems=items)
        except self.client.exceptions.TransactionCanceledException as error:
            reasons = error.response.get("CancellationReasons") or []
            if any(reason.get("Code") == "ConditionalCheckFailed" for reason in reasons):
                return False
            raise
        return True

    def _count(self, token: str, name: str) -> dict[str, Any]:
        return {
            "Update": {
                "TableName": self.table,
                "Key": _ser(meta_key(token)),
                "UpdateExpression": "SET #counts.#n = if_not_exists(#counts.#n, :zero) + :one",
                "ConditionExpression": "attribute_exists(pk)",
                "ExpressionAttributeNames": {"#counts": "counts", "#n": name},
                "ExpressionAttributeValues": _ser({":zero": 0, ":one": 1}),
            }
        }

    def record_outcome(self, token: str, hid: str, status: str, now: float, *, message_id: str | None = None, error: str | None = None) -> bool:
        """Turn a claimed row into ``sent`` or ``failed`` and count it, atomically. False when it was no longer ``claimed``."""
        expression = "SET #st = :st, #at = :at"
        values: dict[str, Any] = {":st": status, ":at": iso(now), ":claimed": "claimed"}
        names = {"#st": "status", "#at": "at"}
        if message_id:
            expression += ", messageId = :mid"
            values[":mid"] = message_id
        if error:
            expression += ", #err = :err"
            names["#err"] = "error"
            values[":err"] = error[:200]
        return self._transact(
            [
                {
                    "Update": {
                        "TableName": self.table, "Key": _ser(send_key(token, hid)), "UpdateExpression": expression, "ConditionExpression": "#st = :claimed",
                        "ExpressionAttributeNames": names, "ExpressionAttributeValues": _ser(values),
                    }
                },
                self._count(token, status),
            ]
        )

    def settle_unsent(self, token: str, hid: str, status: str, now: float) -> bool:
        """Record an address that is not mailed (``suppressed`` or ``skipped``) and count it. False when already recorded."""
        return self._transact(
            [
                {"Put": {"TableName": self.table, "Item": _ser(send_row(token, hid, status, now)), "ConditionExpression": "attribute_not_exists(pk)"}},
                self._count(token, status),
            ]
        )

    # -- recipients ---------------------------------------------------------------------------------------------

    def list_members(self, list_id: str) -> list[str]:
        """Every subscriber id on the list's ``byList`` index (subscribed on a confirmed profile)."""
        hids: list[str] = []
        start: dict[str, Any] | None = None
        while True:
            page = self.client.query(
                TableName=self.table, IndexName="byList", KeyConditionExpression="gsiList = :l", ExpressionAttributeValues=_ser({":l": list_id}),
                **({"ExclusiveStartKey": start} if start else {}),
            )
            hids += [item["pk"]["S"].removeprefix("SUB#") for item in page.get("Items", [])]
            start = page.get("LastEvaluatedKey")
            if not start:
                break
        return hids

    def membership_status(self, hid: str, list_id: str) -> str | None:
        response = self.client.get_item(TableName=self.table, Key=_ser({"pk": f"SUB#{hid}", "sk": f"LIST#{list_id}"}), ConsistentRead=True)
        return _de(response["Item"]).get("status") if "Item" in response else None
