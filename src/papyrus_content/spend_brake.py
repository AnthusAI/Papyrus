"""The spend brake: what the procedure runner asks before it starts a run, so spending is stopped before it happens and not only counted after it.

A run is refused, and recorded as ``nothing`` with a reason code, when

* ``halted``: a halt row is set for every site or for this site (``spend_ledger.set_halt``), the kill switch;
* ``budget_reached``: what the site's cycle already holds in the ledger is at or over the site's budget (``site.budget`` in the agent policy; a site that has none
  gets ``DEFAULT_BUDGET_USD`` for the month, so no site is unlimited). Only a paid run reads the budget: a run whose registered definition says ``paid: false``
  is free work and starts at the budget. A paid wake at the budget is not lost: the stop names the next cycle start, and the runner records the wake
  as waiting until then (spend_stop.py, PPY-9376f8);
* ``spend_unreadable``: the ledger could not be read, because a brake that opens when it cannot see is no brake.

The question is asked with the job's estimate (``spend_estimates.py``), so a job that would take the site over its budget does not start either, and money set
aside for jobs under way counts as spent. The answer is then made to hold: ``reserve`` sets the estimate aside in one conditional write (``spend_ledger.reserve``),
so two jobs that arrive together cannot both take the last of a budget. A run may still cost more than its estimate; the difference is what a budget can be
passed by, and the next job is judged against the real cost.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Callable

from . import spend_ledger

HALTED, BUDGET_REACHED, SPEND_UNREADABLE = "halted", "budget_reached", "spend_unreadable"
DEFAULT_BUDGET_USD = Decimal("10")   # Ryan 2026-11-22: a site with no budget gets $10 a month
DEFAULT_PERIOD = "month"
DEFAULT_BUDGET_VARIABLE = "PROCEDURE_RUNNER_DEFAULT_BUDGET_USD"


@dataclass(frozen=True)
class Stop:
    reason_code: str
    reason: str
    period: str | None = None           # budget_reached only: the budget period, the start of the cycle that is spent, and when the next one starts
    cycle_start: date | None = None
    due_at: str | None = None
    summary: str = ""                   # budget_reached only: the figures alone, for work that is refused and does not wait


def default_budget_usd(environ: dict[str, str] | None = None) -> Decimal:
    raw = (environ if environ is not None else os.environ).get(DEFAULT_BUDGET_VARIABLE, "").strip()
    try:
        value = Decimal(raw) if raw else DEFAULT_BUDGET_USD
    except ArithmeticError:
        return DEFAULT_BUDGET_USD
    return value if value >= 0 else DEFAULT_BUDGET_USD


class SpendBrake:
    def __init__(self, table: Any, *, default_budget: Decimal | None = None, clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.table, self.clock = table, clock
        self.default_budget = default_budget_usd() if default_budget is None else default_budget

    def stop_for(self, request: dict, decision: Any, *, estimate_usd: Decimal = Decimal(0)) -> Stop | None:
        """Why this run may not start, or None. Reads only: ``reserve`` is what holds the room for it."""
        tenant_id = request.get("tenantId") or None
        if self.table is None:
            return Stop(SPEND_UNREADABLE, "The spend ledger is not configured for this runner, so no run starts: a run is not started without a way to count and limit its cost.")
        try:
            halt = spend_ledger.halt_reason(self.table, tenant_id)
            if halt:
                return Stop(HALTED, f"Runs are halted: {halt}")
            if not tenant_id:
                return None
            if getattr(decision, "paid", None) is False:
                return None   # free work: the budget limits only what is paid
            budget = self._budget_of(decision)
            period, moment = budget["period"], self.clock()
            start = spend_ledger.cycle_start(period, moment)
            held = spend_ledger.spent_in(self.table, tenant_id=tenant_id, scope="ai", start=start)
        except Exception as error:
            return Stop(SPEND_UNREADABLE, f"The spend ledger could not be read ({type(error).__name__}), so no run starts.")
        if held.committed_usd >= budget["amountUsd"] or held.committed_usd + estimate_usd > budget["amountUsd"]:
            return self._no_room(held, budget, moment, estimate_usd)
        return None

    def reserve(self, request: dict, decision: Any, run_id: str, *, estimate_usd: Decimal) -> Stop | None:
        """Set the run's estimate aside, or say why it may not start after all (another job took the room since ``stop_for`` looked). A run that is free, or names
        no site, sets nothing aside."""
        tenant_id = request.get("tenantId") or None
        if not tenant_id or getattr(decision, "paid", None) is False:
            return None
        try:
            budget, moment = self._budget_of(decision), self.clock()
            held = spend_ledger.reserve(self.table, tenant_id=tenant_id, run_id=run_id, period=budget["period"], estimate_usd=estimate_usd,
                                        budget_usd=budget["amountUsd"], moment=moment)
        except Exception as error:
            return Stop(SPEND_UNREADABLE, f"No money could be set aside in the spend ledger ({type(error).__name__}), so no run starts.")
        return None if held is None else self._no_room(held, budget, moment, estimate_usd)

    def charge_unfinished(self, request: dict, run_id: str) -> None:
        """Count what an earlier attempt of this run set aside as spent: it died, so what it cost is not known. A ledger that cannot be written keeps the money
        set aside, and this attempt runs under it."""
        if self.table is None or not request.get("tenantId"):
            return
        try:
            spend_ledger.charge_reservation(self.table, tenant_id=request["tenantId"], run_id=run_id, moment=self.clock())
        except Exception as error:
            print(json.dumps({"reservationNotSettled": run_id, "tenantId": request["tenantId"], "error": type(error).__name__}))

    @staticmethod
    def _no_room(held: spend_ledger.Spent, budget: dict[str, Any], moment: datetime, estimate_usd: Decimal) -> Stop:
        period = budget["period"]
        due_at = f"{spend_ledger.next_cycle_start(period, moment).isoformat()}T00:00:00Z"
        reached = held.committed_usd >= budget["amountUsd"]
        under_way = f" and ${held.reserved_usd:.2f} set aside for work under way" if held.reservedMicroUsd else ""
        partial = " (some of it at a set estimate, for calls with no price)" if held.partial else ""
        summary = (f"The site's budget for this {period} {'is reached' if reached else 'would be exceeded'}: ${held.usd:.2f} spent{under_way} of ${budget['amountUsd']:.2f}{partial}"
                   + ("." if reached else f", and this work is expected to cost ${estimate_usd:.2f}."))
        return Stop(BUDGET_REACHED, f"{summary} Paid work waits until the next {period} starts ({due_at}); raising the budget in the newsroom "
                                    "(Administration, Automation, AI budget) runs it now.",
                    period=period, cycle_start=spend_ledger.cycle_start(period, moment), due_at=due_at, summary=summary)

    def _budget_of(self, decision: Any) -> dict[str, Any]:
        state = getattr(decision, "state", None)
        site = (state.document.get("site") or {}) if state is not None else {}
        budget = site.get("budget") or {}
        return {"amountUsd": Decimal(str(budget["amountUsd"])) if "amountUsd" in budget else self.default_budget, "period": budget.get("period", DEFAULT_PERIOD)}
