"""What a job's command is given besides its input, and the one check it makes between units of work: whether a person asked for a cancel, and whether the cost cap is reached."""
from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable, Mapping

from .. import model_usage
from ..model_cost import estimate_cost
from . import records

COST_CAP = "cost_cap"
TRIGGER_TABLE_ENVIRONMENT_VARIABLE = "TRIGGER_TABLE_NAME"


class JobStopped(Exception):
    """The job ends here, with the outcome the run records."""

    def __init__(self, status: str, outcome: str, reason: str, message: str):
        super().__init__(message)
        self.status, self.outcome, self.reason, self.message = status, outcome, reason, message
        self.output: Any = None

    @classmethod
    def nothing_to_do(cls, reason: str, message: str) -> "JobStopped":
        return cls(records.COMPLETED, "nothing", reason, message)

    @classmethod
    def failed(cls, reason: str, message: str) -> "JobStopped":
        return cls(records.FAILED, "failed", reason, message)


def cost_of_calls(calls: list[dict[str, Any]]) -> Decimal:
    """What the calls cost, with a call of unknown price counted at its set estimate."""
    if not calls:
        return Decimal("0")
    estimate = estimate_cost(calls)
    return Decimal(str(estimate["costUsd"] or 0)) + Decimal(str(estimate["estimatedUsd"] or 0))


def calls_logged_by_this_run() -> list[dict[str, Any]]:
    return model_usage.read_log(os.environ.get(model_usage.LOG_KEY, ""))


def spend_ledger_table() -> Any:
    name = os.environ.get(TRIGGER_TABLE_ENVIRONMENT_VARIABLE)
    if not name:
        return None
    import boto3

    return boto3.resource("dynamodb").Table(name)


@dataclass
class JobMeter:
    client: Any
    run_id: str
    cap_usd: Decimal
    site: Mapping[str, Any]
    facts: Mapping[str, Any]
    calls: Callable[[], list[dict[str, Any]]] = calls_logged_by_this_run
    ledger_table: Callable[[], Any] = spend_ledger_table

    def spent_usd(self) -> Decimal:
        return cost_of_calls(self.calls())

    def check(self) -> None:
        spent = self.spent_usd()
        if spent > 0 and spent >= self.cap_usd:
            raise JobStopped.failed(COST_CAP, f"The job stopped part-way because it reached its cost limit: ${spent:.2f} of ${self.cap_usd:.2f}. What it finished before that is kept.")
        row = records.read_run(self.client, self.run_id)
        if records.cancel_was_requested(row):
            raise JobStopped.nothing_to_do(records.CANCELED, row.get("resultSummary") or "Canceled while it was working.")
