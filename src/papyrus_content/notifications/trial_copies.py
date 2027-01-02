"""What a site knows about its test copies of newsletter issues: where each went and what the mail provider said, and who besides the signed-in person may be sent one.

Both ride on the one operation the console, the command line and the hosted tools already call (``notificationsTestSend``), told apart by ``op`` in its input, so no new AppSync
operation exists. Nothing here reads or writes a reader's record.
"""
from __future__ import annotations

from typing import Any, Mapping

from papyrus_content.newsletter import addresses
from papyrus_content.staff_groups import has_editor_rights

from .sending import TEST_PARTITION, TEST_SORT

TESTERS_PARTITION = "TESTERS"
TESTERS_SORT = "LIST"
MAXIMUM_TESTERS = 10
ADMIN_GROUP = "admin"


def reply(status_code: int, **body: Any) -> dict[str, Any]:
    return {"statusCode": status_code, "body": body}


def refusal(status_code: int, error: str, message: str) -> dict[str, Any]:
    return reply(status_code, ok=False, error=error, message=message)


def tester_addresses(store: Any) -> list[str]:
    row = store.get(TESTERS_PARTITION, TESTERS_SORT) or {}
    return [address for address in row.get("addresses") or [] if isinstance(address, str)]


def state_of(events: list[Mapping[str, Any]], sent_at: int, now: int) -> str:
    kinds = [str(event.get("type")) for event in events]
    if "Bounce" in kinds:
        return "bounced"
    if "Complaint" in kinds:
        return "complained"
    if "Reject" in kinds:
        return "rejected"
    if "Delivery" in kinds:
        return "delivered"
    if "DeliveryDelay" in kinds:
        return "delayed"
    return "not confirmed"


def status(store: Any, wanted: Mapping[str, Any], now: int) -> dict[str, Any]:
    message_id = wanted.get("messageId")
    if not isinstance(message_id, str) or not message_id.strip():
        return refusal(400, "bad_request", "Name the message id a test send answered with.")
    row = store.get(TEST_PARTITION + message_id.strip(), TEST_SORT)
    if row is None:
        return refusal(404, "not_found", "No test copy with that message id was recorded for this site (copies sent before this was kept are not).")
    events = [dict(event) for event in row.get("events") or []]
    sent_at = int(row.get("sentAt") or 0)
    return reply(200, ok=True, messageId=message_id.strip(), sentAt=sent_at, state=state_of(events, sent_at, now), events=events, secondsSinceSent=max(0, now - sent_at))


def testers(store: Any, identity: Mapping[str, Any], wanted: Mapping[str, Any]) -> dict[str, Any]:
    action = wanted.get("action", "list")
    current = tester_addresses(store)
    if action == "list":
        return reply(200, ok=True, testers=current)
    if ADMIN_GROUP not in (identity.get("groups") or []):
        return refusal(403, "admin_only", "Only an admin changes who may be sent a test copy.")
    address = addresses.normalize(str(wanted.get("address") or ""))
    if not addresses.is_valid(address):
        return refusal(400, "bad_request", "Give one valid email address.")
    if action == "add":
        if address not in current and len(current) >= MAXIMUM_TESTERS:
            return refusal(409, "too_many", f"The tester list holds at most {MAXIMUM_TESTERS} addresses; remove one first.")
        updated = current if address in current else [*current, address]
    elif action == "remove":
        updated = [entry for entry in current if entry != address]
    else:
        return refusal(400, "bad_request", "The tester action is list, add or remove.")
    store.put({"pk": TESTERS_PARTITION, "sk": TESTERS_SORT, "addresses": updated})
    return reply(200, ok=True, testers=updated)


def handle(store: Any, event: Mapping[str, Any], wanted: Mapping[str, Any], now: int) -> dict[str, Any] | None:
    """The answer for a status or tester request, or None when ``wanted`` is an ordinary test send."""
    operation = wanted.get("op")
    if operation is None:
        return None
    identity = event.get("identity") or {}
    if not has_editor_rights(identity.get("groups")):
        return refusal(403, "forbidden", "Test copies are for editors and admins.")
    if operation == "status":
        return status(store, wanted, now)
    if operation == "testers":
        return testers(store, identity, wanted)
    return refusal(400, "bad_request", "Unknown test operation.")
