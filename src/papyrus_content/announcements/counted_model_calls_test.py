"""A draft post made with no run behind it counts each model call against the site's AI budget."""
from dataclasses import dataclass
from datetime import datetime, timezone

import pytest

from papyrus_content.announcements.counted_model_calls import CountedModelCalls
from papyrus_content.announcements.recheck_budget import BudgetStopped


class Budget:
    def __init__(self, stopped_with=None):
        self.stopped_with, self.set_aside_for, self.counted = stopped_with, [], []

    def clock(self):
        return datetime(2026, 12, 26, 14, 0, tzinfo=timezone.utc)

    def set_aside(self, run_id):
        if self.stopped_with:
            raise BudgetStopped(self.stopped_with)
        self.set_aside_for.append(run_id)

    def count(self, run_id, *, model_call_made):
        self.counted.append((run_id, model_call_made))


@dataclass(frozen=True)
class Parts:
    llm: object
    judge: object


@dataclass(frozen=True)
class Everything:
    x: Parts


def test_each_model_call_is_set_aside_before_it_is_made_and_counted_after():
    budget, made = Budget(), []
    counted = CountedModelCalls(budget, "draft").services(Everything(Parts(lambda: made.append("llm") or "a", lambda: made.append("judge") or "b")))
    assert counted.x.llm() == "a" and counted.x.judge() == "b"
    assert made == ["llm", "judge"]
    assert [run_id for run_id, made_call in budget.counted] == budget.set_aside_for and len(set(budget.set_aside_for)) == 2


def test_at_the_budget_no_call_is_made():
    made = []
    counted = CountedModelCalls(Budget(stopped_with="The AI budget is spent."), "draft").services(Everything(Parts(lambda: made.append("llm"), None)))
    with pytest.raises(BudgetStopped, match="AI budget is spent"):
        counted.x.llm()
    assert made == [] and counted.x.judge is None
