"""The names Cyclotron's decision contract answers in, old and neutral, accepted side by side until Papyrus is live on the neutral ones everywhere."""
from __future__ import annotations

from typing import Any, Mapping

NEUTRAL_CONTRACT_VERSION = "cyclotron-decision/v1"
LEGACY_CONTRACT_VERSION = "cyclotron-publication/v1"
ACCEPTED_CONTRACT_VERSIONS = (NEUTRAL_CONTRACT_VERSION, LEGACY_CONTRACT_VERSION)
BINDING_CHANGED_DETAILS = ("binding changed", "publication binding changed")


def answer_is_in_an_accepted_contract(answer: Mapping[str, Any]) -> bool:
    return answer.get("contractVersion") in ACCEPTED_CONTRACT_VERSIONS


def binding_named_by(answer: Mapping[str, Any]) -> str | None:
    names = {answer[key] for key in ("bindingId", "publicationId") if key in answer}
    return names.pop() if len(names) == 1 else None


def answer_matches_scope(answer: Mapping[str, Any], *, account_id: str, binding_id: str, binding_revision: str) -> bool:
    return (answer_is_in_an_accepted_contract(answer) and binding_named_by(answer) == binding_id
            and answer.get("accountId") == account_id and answer.get("bindingRevision") == binding_revision)


def answer_says_binding_changed(status: int, payload: Mapping[str, Any]) -> bool:
    return status == 409 and payload.get("detail") in BINDING_CHANGED_DETAILS
