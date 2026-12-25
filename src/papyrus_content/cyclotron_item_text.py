"""Sending fuller captured text for an item the Cyclotron already holds, with the lab's text-only `setItemText` operation.

A Reference is decided on the text it had when the router first posted it, and votes then attach to that item. When the Reference later gets
fuller text, the lab stores it as a new revision of the same item and keeps the votes; no model decision is made. One implementation serves every
site; a site contributes only its endpoint, its delivered References and its own switch. Nothing is sent unless a switch is on.
"""
from __future__ import annotations

import hashlib
import os
from typing import Any, Callable, Mapping

from .cyclotron_policy import CRITERIA_PENDING, CriteriaPending, PolicyOperationNotAvailable

SWITCH_ENVIRONMENT_VARIABLE = "PAPYRUS_SEND_TEXT_TO_CYCLOTRON"
SWITCH_ON_VALUES = ("1", "true", "on", "yes")
SET_ITEM_TEXT_OPERATION = "setItemText"
ITEM_TEXT_ROW_PREFIX = "ITEMTEXT#"
ITEM_NOT_RECEIVED_STATUS = 409
ITEM_NOT_RECEIVED_DETAIL = "source was never submitted to this run"
TEXT_FIELDS_DIFFER_DETAIL = "this run's outputs read different text fields"
DEFAULT_SENDS_PER_RUN = 200

SENT = "sent"
UNCHANGED = "unchanged"
NO_TEXT = "no_text"
NOT_AVAILABLE = "not_available"
ITEM_NOT_RECEIVED = "item_not_received"
TEXT_FIELDS_DIFFER = "text_fields_differ"
REFUSED = "refused"
FAILED = "failed"
WOULD_SEND = "would_send"


class ItemNotReceived(Exception):
    pass


class TextFieldsDiffer(Exception):
    """The run's outputs read different text fields, so the lab cannot say which field the new text belongs in; nothing about the item is wrong."""


class LabRefused(Exception):
    """A 409 the lab gave for another reason (a storage limit, for one); the lab's own words are kept."""


def item_text_row_sort_key(item_id: str) -> str:
    return f"{ITEM_TEXT_ROW_PREFIX}{item_id}"


def sending_is_switched_on(environment: Mapping[str, str] | None = None) -> bool:
    value = (environment if environment is not None else os.environ).get(SWITCH_ENVIRONMENT_VARIABLE, "")
    return value.strip().lower() in SWITCH_ON_VALUES


def text_fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def set_item_text_request_body(contract_version: str, item_id: str, text: str) -> dict[str, Any]:
    request_identity = "\n".join((SET_ITEM_TEXT_OPERATION, item_id, text_fingerprint(text)))
    return {"contractVersion": contract_version, "operation": SET_ITEM_TEXT_OPERATION,
            "requestId": hashlib.sha256(request_identity.encode("utf-8")).hexdigest(),
            "payload": {"itemId": item_id, "text": text}}


def send_item_text(*, item_id: str, text: str, stored_row: Mapping[str, Any] | None, send: Callable[[dict[str, Any]], Mapping[str, Any]],
                   contract_version: str, sent_at: str, dry_run: bool = False) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The outcome for one item and the row to store (None to store nothing). A dry run reports ``would_send`` and sends and stores nothing."""
    if not text:
        return {"state": NO_TEXT}, None
    fingerprint = text_fingerprint(text)
    if stored_row and stored_row.get("fingerprint") == fingerprint:
        return {"state": UNCHANGED}, None
    if dry_run:
        return {"state": WOULD_SEND, "characters": len(text)}, None
    try:
        answer = send(set_item_text_request_body(contract_version, item_id, text))
    except PolicyOperationNotAvailable:
        return {"state": NOT_AVAILABLE}, None
    except ItemNotReceived:
        return {"state": ITEM_NOT_RECEIVED}, None
    except CriteriaPending:
        return {"state": CRITERIA_PENDING}, None   # not recorded as sent: the next run tries again
    except TextFieldsDiffer:
        return {"state": TEXT_FIELDS_DIFFER}, None
    except LabRefused as error:
        reason = str(error)[:300]
        return {"state": REFUSED, "reason": reason}, {**(stored_row or {}), "lastFailure": reason, "lastFailureAt": sent_at}
    except Exception as error:
        failure = f"{type(error).__name__}: {error}"[:300]
        return {"state": FAILED, "reason": failure}, {**(stored_row or {}), "lastFailure": failure, "lastFailureAt": sent_at}
    row = {"fingerprint": fingerprint, "sentAt": sent_at, "itemRevision": answer.get("itemRevision"), "labStatus": answer.get("status"),
           "characters": len(text)}
    return {"state": SENT if answer.get("status") != "unchanged" else UNCHANGED, "itemRevision": answer.get("itemRevision"),
            "labStatus": answer.get("status")}, row
