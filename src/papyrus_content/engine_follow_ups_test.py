from decimal import Decimal
from types import SimpleNamespace

from papyrus_content import follow_up_timers as fu
from papyrus_content.agent_policy import PolicyGate
from papyrus_content.spend_brake import SpendBrake
from papyrus_content.spend_brake_test import MOMENT, HaltableTable, spend
from papyrus_content.engine_follow_ups import engine_follow_up_of


def wake(owner="review-deadline", procedure="review_deadline", **trigger):
    return {"wakeKey": fu.follow_up_key(owner, "rr-1", "2026-11-20T09:00:00Z"), "procedureKey": procedure,
            "trigger": {"kind": fu.KIND, **trigger}}


def test_only_an_engine_owner_with_its_own_procedure_is_an_engine_follow_up():
    assert engine_follow_up_of(wake()) == "review-deadline"
    assert engine_follow_up_of(wake(owner="deliver", procedure="deliver_due")) == "deliver", "the scheduled send"
    assert engine_follow_up_of(wake(owner="deliver")) is None, "the deliver owner with the review deadline's procedure"
    assert engine_follow_up_of(wake(owner="some-agent")) is None, "not on the engine list"
    assert engine_follow_up_of(wake(procedure="rate_items")) is None, "another procedure"
    assert engine_follow_up_of(wake(automationId="rate")) is None, "an agent's wake"
    assert engine_follow_up_of({**wake(), "trigger": {"kind": "event"}}) is None, "not a follow-up"
    assert engine_follow_up_of({**wake(), "wakeKey": "review-deadline|schedule|2026-11-20"}) is None, "not a follow-up's key"


class OpenPolicy:
    def read(self, tenant_id):
        return SimpleNamespace(document={"site": {"budget": {"amountUsd": 5, "period": "month"}}})


def test_an_engine_follow_up_is_free_work_the_budget_never_holds():
    """A Delivery's scheduled send waits for nothing but the site's pause: held at the AI budget it sat Overdue for the rest of the month (PPY-announce-spacing-requeue)."""
    table = HaltableTable()
    spend(table, 10)   # past the $5 budget
    request = {**wake(owner="deliver", procedure="deliver_due"), "tenantId": "alpha"}
    decision = PolicyGate(object(), policy=OpenPolicy(), tenant_id="alpha").decide(request)
    assert decision.start and decision.paid is False
    assert SpendBrake(table, default_budget=Decimal("100"), clock=lambda: MOMENT).stop_for(request, decision) is None
