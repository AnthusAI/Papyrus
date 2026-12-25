"""Sending each site's written editorial policy to its hosted Cyclotron classifier.

The policy text is read from the site's own doctrine and handed to the lab, which keeps it in the classifier's
configuration so that retraining can turn it into decision elements. One implementation serves every site; a site
contributes only its own endpoint, corpus and classifier output. Nothing is sent unless the shared switch is on.
"""
from __future__ import annotations

import hashlib
import os
from typing import Any, Callable, Mapping

SWITCH_ENVIRONMENT_VARIABLE = "PAPYRUS_SEND_POLICY_TO_CYCLOTRON"
SWITCH_ON_VALUES = ("1", "true", "on", "yes")
SET_POLICY_OPERATION = "setPolicy"
MAXIMUM_POLICY_CHARACTERS = 200_000
UNKNOWN_OPERATION_STATUS = 400
UNKNOWN_OPERATION_DETAIL = "publication contract with a machine request id required"
POLICY_ROW_PREFIX = "POLICY#"
CONFLICT_STATUS = 409
CRITERIA_PENDING_DETAIL = "publication criteria are pending"

SENT = "sent"
UNCHANGED = "unchanged"
NO_POLICY = "no_policy"
NOT_AVAILABLE = "not_available"
CRITERIA_PENDING = "criteria_pending"
FAILED = "failed"


class PolicyOperationNotAvailable(Exception):
    pass


class CriteriaPending(Exception):
    """The lab holds the publication's criteria as pending, so it refuses every operation until they are applied; the item is not at fault."""


def answer_says_criteria_are_pending(status: int, payload: Mapping[str, Any]) -> bool:
    return status == CONFLICT_STATUS and payload.get("detail") == CRITERIA_PENDING_DETAIL


def answer_says_operation_is_unknown(status: int, payload: Mapping[str, Any]) -> bool:
    return status == UNKNOWN_OPERATION_STATUS and payload.get("detail") == UNKNOWN_OPERATION_DETAIL


def policy_row_sort_key(publication_id: str) -> str:
    return f"{POLICY_ROW_PREFIX}{publication_id}"


def sending_is_switched_on(environment: Mapping[str, str] | None = None) -> bool:
    value = (environment if environment is not None else os.environ).get(SWITCH_ENVIRONMENT_VARIABLE, "")
    return value.strip().lower() in SWITCH_ON_VALUES


def policy_text_from_context(context_pack: Mapping[str, Any]) -> str:
    for entry in context_pack.get("entries") or []:
        if entry.get("scope") == "publication" and entry.get("kind") == "policy":
            return str(entry.get("text") or "").strip()
    return ""


def policy_fingerprint(policy_text: str) -> str:
    return hashlib.sha256(policy_text.encode("utf-8")).hexdigest()


def set_policy_request_body(contract_version: str, output: str, policy_text: str) -> dict[str, Any]:
    fingerprint = policy_fingerprint(policy_text)
    request_identity = "\n".join((SET_POLICY_OPERATION, output, fingerprint))
    return {"contractVersion": contract_version, "operation": SET_POLICY_OPERATION,
            "requestId": hashlib.sha256(request_identity.encode("utf-8")).hexdigest(),
            "payload": {"output": output, "policy": policy_text}}


def send_policy_for_publication(*, publication: Mapping[str, Any], policy_text: str, stored_row: Mapping[str, Any] | None,
                                send: Callable[[dict[str, Any]], Mapping[str, Any]], contract_version: str,
                                sent_at: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The outcome for one publication and the row to store (None to store nothing)."""
    output = publication["output"]
    if not policy_text:
        return {"state": NO_POLICY}, None
    fingerprint = policy_fingerprint(policy_text)
    if stored_row and stored_row.get("fingerprint") == fingerprint and stored_row.get("output") == output:
        return {"state": UNCHANGED}, None
    if len(policy_text) > MAXIMUM_POLICY_CHARACTERS:
        failure = f"policy is {len(policy_text)} characters; Cyclotron accepts at most {MAXIMUM_POLICY_CHARACTERS}, so it was not sent"
        return {"state": FAILED, "reason": failure}, {**(stored_row or {}), "output": output, "lastFailure": failure, "lastFailureAt": sent_at}
    try:
        answer = send(set_policy_request_body(contract_version, output, policy_text))
    except PolicyOperationNotAvailable:
        return {"state": NOT_AVAILABLE}, None
    except CriteriaPending:
        return {"state": CRITERIA_PENDING}, None   # nothing is recorded as sent; the next run tries again
    except Exception as error:
        failure = f"{type(error).__name__}: {error}"[:300]
        return {"state": FAILED, "reason": failure}, {**(stored_row or {}), "output": output, "lastFailure": failure, "lastFailureAt": sent_at}
    row = {"output": output, "fingerprint": fingerprint, "sentAt": sent_at, "revision": answer.get("revision"), "labStatus": answer.get("status")}
    return {"state": SENT, "revision": answer.get("revision"), "labStatus": answer.get("status")}, row
