"""The model calls of a draft post made outside a procedure run, counted against the site's AI budget.

A draft the announce agent makes runs inside a runner run, which the spend ledger already counts. The draft post a person or an agent asks for through the site's announcements read door
(``announcements preview``) is made by the site's own function with no run behind it, so each model call it makes is set aside in the budget before the call and counted once it has been made.
At the budget the call is not made and the answer says why.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Callable

from .recheck_budget import BudgetStopped


class CountedModelCalls:
    def __init__(self, budget: Any, run_prefix: str):
        self.budget, self.run_prefix, self.calls = budget, run_prefix, 0

    def counted(self, call: Callable[..., Any]) -> Callable[..., Any]:
        def counted_call(*arguments: Any, **keywords: Any) -> Any:
            self.calls += 1
            run_id = f"{self.run_prefix}:call-{self.calls}:{self.budget.clock().isoformat()}"
            self.budget.set_aside(run_id)
            try:
                return call(*arguments, **keywords)
            finally:
                self.budget.count(run_id, model_call_made=True)

        return counted_call

    def services(self, services: Any) -> Any:
        x = services.x
        return replace(services, x=replace(x, llm=self.counted(x.llm) if x.llm else x.llm, judge=self.counted(x.judge) if x.judge else x.judge))


__all__ = ["BudgetStopped", "CountedModelCalls"]
