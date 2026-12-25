"""What the hosted Cyclotron's machine API answers that every Papyrus sender treats the same way."""
from __future__ import annotations

from typing import Any, Mapping

UNKNOWN_OPERATION_STATUS = 400
UNKNOWN_OPERATION_DETAIL = "publication contract with a machine request id required"
CONFLICT_STATUS = 409
CRITERIA_PENDING_DETAIL = "publication criteria are pending"
CRITERIA_PENDING = "criteria_pending"


class OperationNotAvailable(Exception):
    pass


class CriteriaPending(Exception):
    """The lab holds the publication's criteria as pending, so it refuses every operation until they are applied; the item is not at fault."""


def answer_says_criteria_are_pending(status: int, payload: Mapping[str, Any]) -> bool:
    return status == CONFLICT_STATUS and payload.get("detail") == CRITERIA_PENDING_DETAIL


def answer_says_operation_is_unknown(status: int, payload: Mapping[str, Any]) -> bool:
    return status == UNKNOWN_OPERATION_STATUS and payload.get("detail") == UNKNOWN_OPERATION_DETAIL
