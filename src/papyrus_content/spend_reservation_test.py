"""Money set aside before a job starts, and every way it is settled (spend_ledger.reserve, spend_brake.SpendBrake.reserve, procedure_runner.settle_reservation)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from papyrus_content import automation_gate, procedure_runner, spend_ledger
from papyrus_content.agent_policy import PolicyUnreadable
from papyrus_content.agent_policy.resolve import PolicyState
from papyrus_content.images.round_budget import RoundBudget, cost_of, run_id_of
from papyrus_content.monitor_stories_spend import SitePolicy
from papyrus_content.spend_brake import BUDGET_REACHED, SPEND_UNREADABLE, SpendBrake
from papyrus_content.spend_brake_test import MOMENT, HaltableTable, UnreadableTable, decision_with, spend
from papyrus_content.spend_ledger_test import FakeLedgerTable

FIVE_A_MONTH = {"amountUsd": 5, "period": "month"}
REQUEST = {"tenantId": "alpha"}
TEN_CENTS = Decimal("0.10")


def brake_over(table):
    return SpendBrake(table, default_budget=Decimal("100"), clock=lambda: MOMENT)


UNTENANTED_LEDGER_SITE = "publication:alpha"


def held(table, moment=MOMENT, site="alpha"):
    return spend_ledger.spent(table, tenant_id=site, scope="ai", period="month", moment=moment)


def reserve(table, run_id, estimate=TEN_CENTS):
    return brake_over(table).reserve(REQUEST, decision_with(FIVE_A_MONTH), run_id, estimate_usd=estimate)


@pytest.fixture(autouse=True)
def no_pauses(monkeypatch):
    monkeypatch.setattr(spend_ledger, "_pause", lambda attempt: None)


def test_a_job_that_would_take_the_site_over_its_budget_is_refused_in_plain_words():
    table = HaltableTable()
    spend(table, "4.95")
    stop = brake_over(table).stop_for(REQUEST, decision_with(FIVE_A_MONTH), estimate_usd=TEN_CENTS)
    assert stop.reason_code == BUDGET_REACHED and "would be exceeded: $4.95 spent of $5.00" in stop.reason and "expected to cost $0.10" in stop.reason
    assert reserve(table, "run-2").reason_code == BUDGET_REACHED and held(table).reservedMicroUsd == 0
    assert reserve(table, "run-3", Decimal("0.05")) is None, "a job that fits exactly starts"


def test_a_spent_budget_refuses_a_reservation():
    table = HaltableTable()
    spend(table, 5)
    assert "is reached" in reserve(table, "run-2").reason


def test_money_set_aside_counts_as_spent_for_the_next_job():
    table = HaltableTable()
    assert reserve(table, "run-1", Decimal("4.95")) is None
    stop = brake_over(table).stop_for(REQUEST, decision_with(FIVE_A_MONTH), estimate_usd=TEN_CENTS)
    assert stop.reason_code == BUDGET_REACHED and "$4.95 set aside for work under way" in stop.reason


def test_two_reservations_at_once_cannot_both_take_the_last_of_a_budget():
    table = HaltableTable()
    spend(table, "4.85")
    other = []

    def another_runner_reserves_first():
        table.before_write = lambda: None
        other.append(reserve(table, "run-b"))

    table.before_write = another_runner_reserves_first
    first = reserve(table, "run-a")
    assert other == [None] and first.reason_code == BUDGET_REACHED
    assert held(table).reservedMicroUsd == 100_000 and spend_ledger.held_reservation(table, tenant_id="alpha", run_id="run-a") is None


def test_two_reservations_at_once_both_start_when_there_is_room_for_both():
    table = HaltableTable()

    def another_runner_reserves_first():
        table.before_write = lambda: None
        assert reserve(table, "run-b") is None

    table.before_write = another_runner_reserves_first
    assert reserve(table, "run-a") is None and held(table).reservedMicroUsd == 200_000


def test_a_total_that_never_stops_changing_starts_nothing():
    table = HaltableTable()
    table.before_write = lambda: table.rows.setdefault((spend_ledger.partition_key("alpha", "ai", MOMENT.date().replace(day=1)), "TOTAL"), {"microUsd": 0}).update(
        microUsd=held(table).microUsd + 1)
    assert reserve(table, "run-a").reason_code == SPEND_UNREADABLE and held(table).reservedMicroUsd == 0


def test_an_unreadable_ledger_sets_nothing_aside_and_starts_nothing():
    assert reserve(UnreadableTable(), "run-1").reason_code == SPEND_UNREADABLE


def test_the_same_run_sets_money_aside_once():
    table = HaltableTable()
    assert reserve(table, "run-1") is None and reserve(table, "run-1") is None
    assert held(table).reservedMicroUsd == 100_000


def test_free_work_sets_nothing_aside():
    table, decision = HaltableTable(), decision_with(FIVE_A_MONTH)
    decision.paid = False
    assert brake_over(table).reserve(REQUEST, decision, "run-1", estimate_usd=TEN_CENTS) is None and table.rows == {}


def test_the_real_cost_replaces_what_was_set_aside_even_when_the_cycle_turned():
    table, next_month = HaltableTable(), datetime(2026, 12, 1, 0, 5, tzinfo=timezone.utc)
    for run_id, moment in (("run-1", MOMENT), ("run-2", next_month)):
        assert reserve(table, run_id) is None
        assert spend_ledger.record_run(table, tenant_id="alpha", responsibility="rate", run_id=run_id, period="month", cost_usd="0.03", calls=1, unpriced_calls=0, moment=moment)
        assert held(table).reservedMicroUsd == 0
    assert held(table).microUsd == 30_000 and held(table, next_month).microUsd == 30_000
    assert not spend_ledger.record_run(table, tenant_id="alpha", responsibility="rate", run_id="run-1", period="month", cost_usd="0.03", calls=1, unpriced_calls=0, moment=MOMENT)


@pytest.mark.parametrize("result,receive_count,spent_micro,reserved_micro", [
    ({"runStatus": "notRunnable"}, 1, 0, 0),                 # it never ran: the money goes back
    ({"runStatus": "completed", "versionId": "v", "usageReported": True}, 1, 0, 0),   # it ran and called no model
    ({"runStatus": "completed", "versionId": "v", "usageReported": False}, 1, 100_000, 0),   # it succeeded and never said what it used
    ({"runStatus": "failed", "outcome": "failed", "spend": None}, 1, 0, 0),   # it failed, or ran out of time, before it used anything
    ({"runStatus": "completed", "outcome": "nothing", "skipped": True}, 2, 0, 0),   # a pause or a disabled agent refused it
    ({"settled": True, "outcome": "unknown"}, 2, 100_000, 0),  # it died: what it spent is not known
    ({"duplicate": True}, 2, 100_000, 0),                      # it ended, and its cost could not be counted
    ({"duplicate": True}, 1, 0, 100_000),                      # another delivery has the run
])
def test_nothing_stays_set_aside_for_a_wake_that_is_dealt_with(result, receive_count, spent_micro, reserved_micro):
    table = HaltableTable()
    assert reserve(table, "run-1") is None
    procedure_runner.settle_reservation(table, REQUEST, {**result, "runId": "run-1"}, receive_count=receive_count, moment=MOMENT)
    total = held(table)
    assert (total.microUsd, total.reservedMicroUsd) == (spent_micro, reserved_micro) and total.partial is bool(spent_micro)


class RunRecords:
    def __init__(self, **run):
        self.run = run

    def get_record_with_fields(self, model, record_id, fields):
        assert (model, record_id) == ("ProcedureRun", "run-1")
        return self.run


@pytest.mark.parametrize("result", [{"duplicate": True}, {"settled": True, "outcome": "acted"}])
def test_a_later_delivery_counts_the_real_cost_an_earlier_one_recorded(result):
    table = HaltableTable()
    assert reserve(table, "run-1") is None
    records = RunRecords(costUsd=0.02, responsibility="rate", usage='{"calls": 3, "unpricedCalls": 1, "estimatedUsd": 0.01}')
    for _ in range(2):
        procedure_runner.settle_reservation(table, REQUEST, {**result, "runId": "run-1"}, receive_count=2, moment=MOMENT, client=records)
        assert (held(table).microUsd, held(table).reservedMicroUsd, held(table).calls, held(table).unpricedCalls) == (30_000, 0, 3, 1)


@pytest.mark.parametrize("seconds,cost_usd", [(1, "0.04"), (840, "0.04")])
def test_a_run_that_fails_or_is_stopped_at_its_time_limit_keeps_only_the_cost_it_reported(seconds, cost_usd):
    table = HaltableTable()
    assert reserve(table, "run-1") is None
    result = {"runId": "run-1", "runStatus": "failed", "outcome": "failed", "seconds": seconds, "usageReported": True,
              "spend": {"tenantId": "alpha", "responsibility": "rate", "period": "month", "costUsd": float(cost_usd), "estimatedUsd": 0, "calls": 2, "unpricedCalls": 0}}
    procedure_runner.record_spend(table, None, result, moment=MOMENT)
    procedure_runner.settle_reservation(table, REQUEST, result, receive_count=1, moment=MOMENT)
    assert (held(table).microUsd, held(table).reservedMicroUsd) == (40_000, 0)


LONGEST_RUN = timedelta(seconds=automation_gate.expiry_seconds({}))


def test_a_reservation_nobody_closed_is_given_back_at_the_next_check():
    table = HaltableTable()
    for run_id in ("run-1", "run-2"):
        assert reserve(table, run_id, Decimal("2.45")) is None
    for age, committed in ((LONGEST_RUN, 4_900_000), (LONGEST_RUN + timedelta(seconds=1), 0)):
        brake = SpendBrake(table, clock=lambda: MOMENT + age)
        stop = brake.stop_for(REQUEST, decision_with(FIVE_A_MONTH), estimate_usd=Decimal("0.20"))
        assert (stop is None) is (committed == 0) and held(table).reservedMicroUsd == committed
    assert held(table).microUsd == 0


def test_a_run_that_reports_its_cost_after_its_reservation_was_given_back_is_still_counted():
    table, later = HaltableTable(), MOMENT + LONGEST_RUN + timedelta(minutes=1)
    assert reserve(table, "run-1") is None
    assert spend_ledger.release_stale_reservations(table, tenant_id="alpha", set_aside_before=later, moment=later) == ["run-1"]
    assert spend_ledger.record_run(table, tenant_id="alpha", responsibility="rate", run_id="run-1", period="month", cost_usd="0.03", calls=1, unpriced_calls=0, moment=later)
    assert (held(table).microUsd, held(table).reservedMicroUsd) == (30_000, 0)


def test_only_the_stale_reservation_is_given_back_when_the_run_begins_again_meanwhile():
    table, later = HaltableTable(), MOMENT + LONGEST_RUN + timedelta(minutes=1)
    assert reserve(table, "run-1") is None

    def the_run_begins_again():
        table.before_write = lambda: None
        spend_ledger.charge_reservation(table, tenant_id="alpha", run_id="run-1", moment=later)
        assert SpendBrake(table, clock=lambda: later).reserve(REQUEST, decision_with(FIVE_A_MONTH), "run-1", estimate_usd=TEN_CENTS) is None

    table.before_write = the_run_begins_again
    assert spend_ledger.release_stale_reservations(table, tenant_id="alpha", set_aside_before=later, moment=later) == []
    assert (held(table).microUsd, held(table).reservedMicroUsd) == (100_000, 100_000)


def test_stale_money_that_cannot_be_given_back_stays_set_aside_and_stops_no_other_check():
    table = HaltableTable()
    assert reserve(table, "run-1") is None

    def refused(**_):
        raise RuntimeError("AccessDenied")

    table.query = refused
    assert SpendBrake(table, clock=lambda: MOMENT + 2 * LONGEST_RUN).stop_for(REQUEST, decision_with(FIVE_A_MONTH)) is None
    assert held(table).reservedMicroUsd == 100_000


def test_a_repeated_attempt_counts_the_one_that_died_and_sets_its_own_aside():
    table = HaltableTable()
    assert reserve(table, "run-1") is None
    brake_over(table).charge_unfinished(REQUEST, "run-1")
    assert reserve(table, "run-1") is None
    assert (held(table).microUsd, held(table).reservedMicroUsd) == (100_000, 100_000)


# --- a round of pictures ---------------------------------------------------------------------------------------------------------------

def round_budget(table, *, site=None):
    policy = SitePolicy("alpha", PolicyState(1, {"site": {"budget": FIVE_A_MONTH}, "agents": {}}))
    return RoundBudget(table, None, site=site or (lambda: policy), clock=lambda: MOMENT)


@pytest.mark.parametrize("spent_usd,words", [("5", "is reached"), ("4.60", "would be exceeded")])
def test_a_round_the_budget_has_no_room_for_is_refused_in_plain_words(spent_usd, words):
    table = HaltableTable()
    spend(table, spent_usd)
    refusal = round_budget(table).refusal("r1", 2)
    assert words in refusal and "No picture was made and nothing was spent." in refusal and "Paid work waits" not in refusal


def test_a_round_is_refused_when_the_sites_budget_cannot_be_read():
    def unreadable():
        raise PolicyUnreadable("the store is down")

    assert "could not be read" in round_budget(HaltableTable(), site=unreadable).refusal("r1", 1)


def test_a_picture_with_no_known_cost_counts_at_its_estimate_and_a_refused_request_counts_as_nothing():
    known, no_tokens = {"startedAt": "t", "status": "ready", "costKnown": True, "costUsd": 0.03}, {"startedAt": "t", "status": "ready", "costKnown": False, "costUsd": 0.0}
    died, turned_away, not_begun = {"startedAt": "t", "status": "failed"}, {"startedAt": "t", "status": "failed", "costKnown": True, "costUsd": 0.0}, {"status": "failed"}
    assert cost_of([known, no_tokens, died, turned_away, not_begun]) == {"calls": 4, "cost_usd": 0.03, "unpriced_calls": 2, "estimated_usd": 0.5}
    table = HaltableTable()
    budget = round_budget(table)
    assert budget.refusal("r1", 5) is None and held(table).reservedMicroUsd == 1_250_000
    budget.count("r1", [known, no_tokens, died, turned_away, not_begun])
    assert (held(table).microUsd, held(table).reservedMicroUsd) == (530_000, 0)


def test_the_second_delivery_of_a_round_uses_the_money_the_first_set_aside():
    table = HaltableTable()
    spend(table, "3.00")
    budget = round_budget(table)
    assert budget.refusal("r1", 5) is None and budget.refusal("r1", 5) is None and held(table).reservedMicroUsd == 1_250_000
    budget.count("r1", [{"startedAt": "t", "status": "failed"}])
    assert (held(table).microUsd, held(table).reservedMicroUsd) == (3_250_000, 0)


def test_a_round_that_made_nothing_gives_back_what_was_set_aside():
    table = FakeLedgerTable()
    budget = round_budget(table)
    assert budget.refusal("r1", 1) is None and spend_ledger.held_reservation(table, tenant_id="alpha", run_id=run_id_of("r1"))
    budget.count("r1", [{"status": "failed"}])
    assert (held(table).microUsd, held(table).reservedMicroUsd) == (0, 0)


AGENTS_THAT_OFTEN_FIND_NOTHING_TO_DO = ["announce", "rate", "section", "hygiene", "newsletter", "translate"]


@pytest.mark.parametrize("responsibility", AGENTS_THAT_OFTEN_FIND_NOTHING_TO_DO)
def test_a_nothing_to_do_run_of_each_agent_is_charged_nothing(responsibility):
    table = HaltableTable()
    assert reserve(table, "run-1") is None
    nothing_to_do = {"runId": "run-1", "runStatus": "completed", "outcome": "nothing", "usageReported": True, "responsibility": responsibility, "spend": None}
    procedure_runner.record_spend(table, None, nothing_to_do, moment=MOMENT)
    procedure_runner.settle_reservation(table, REQUEST, nothing_to_do, receive_count=1, moment=MOMENT)
    total = held(table)
    assert (total.microUsd, total.reservedMicroUsd, total.calls) == (0, 0, 0)


def test_many_cheap_runs_in_one_week_are_all_allowed_and_cost_what_they_really_cost():
    table = HaltableTable()
    week_budget = {"amountUsd": "2.30", "period": "week"}
    runs = [("cheap", "0.01")] * 30 + [("no model call", None)] * 8 + [("no usage report", None)] * 4
    for number, (kind, cost) in enumerate(runs):
        run_id = f"run-{number}"
        assert brake_over(table).reserve(REQUEST, decision_with(week_budget), run_id, estimate_usd=TEN_CENTS) is None, f"run {number} ({kind}) was refused"
        if cost:
            assert spend_ledger.record_run(table, tenant_id="alpha", responsibility="translate", run_id=run_id, period="week", cost_usd=cost, calls=1, unpriced_calls=0, moment=MOMENT)
        else:
            reported = kind == "no model call"
            procedure_runner.settle_reservation(table, REQUEST, {"runId": run_id, "runStatus": "completed", "usageReported": reported}, receive_count=1, moment=MOMENT)
    total = spend_ledger.spent(table, tenant_id="alpha", scope="ai", period="week", moment=MOMENT)
    assert (total.microUsd, total.reservedMicroUsd) == (30 * 10_000 + 4 * 100_000, 0)


def test_only_the_runner_and_the_unusual_cost_watch_ever_count_spend_against_the_agents_budget():
    from pathlib import Path

    package = Path(procedure_runner.__file__).parent
    counting_calls = ("spend_ledger.record_run(", "spend_ledger.reserve(", "spend_ledger.charge_reservation(")
    modules_that_count = {path.name for path in package.rglob("*.py") if not path.name.endswith("_test.py") and any(call in path.read_text(encoding="utf-8") for call in counting_calls)}
    assert modules_that_count <= {"procedure_runner.py", "unusual_cost.py", "spend_brake.py", "spend_ledger.py"}, modules_that_count
    router_text = (package / "monitoring_router.py").read_text(encoding="utf-8")
    assert not any(call in router_text for call in counting_calls)


def test_a_burst_of_runs_starting_together_is_not_refused_for_reservations_alone():
    table = HaltableTable()
    fifty_a_month = {"amountUsd": 50, "period": "month"}
    spend(table, 15)
    for number in range(100):
        assert brake_over(table).reserve(REQUEST, decision_with(fifty_a_month), f"burst-{number}", estimate_usd=TEN_CENTS) is None, f"run {number} was refused"
    assert held(table).reservedMicroUsd == 100 * 100_000
    stop = brake_over(table).reserve(REQUEST, decision_with(fifty_a_month), "burst-too-many", estimate_usd=Decimal("26"))
    assert stop is not None and stop.reason_code == BUDGET_REACHED


UNTENANTED = {"policyOwner": "alpha"}


def test_two_paid_runs_on_a_site_with_no_tenant_cannot_both_take_the_last_of_a_budget():
    table = HaltableTable()
    spend(table, "4.85", tenant=UNTENANTED_LEDGER_SITE)
    brake, other = brake_over(table), []

    def another_runner_reserves_first():
        table.before_write = lambda: None
        other.append(brake.reserve(UNTENANTED, decision_with(FIVE_A_MONTH), "run-b", estimate_usd=TEN_CENTS))

    assert brake.stop_for(UNTENANTED, decision_with(FIVE_A_MONTH), estimate_usd=TEN_CENTS) is None
    table.before_write = another_runner_reserves_first
    first = brake.reserve(UNTENANTED, decision_with(FIVE_A_MONTH), "run-a", estimate_usd=TEN_CENTS)
    assert other == [None] and first.reason_code == BUDGET_REACHED and held(table, site=UNTENANTED_LEDGER_SITE).reservedMicroUsd == 100_000


@pytest.mark.parametrize("result, spent_micro", [({"runStatus": "completed", "usageReported": True}, 0), ({"settled": True, "outcome": "unknown"}, 100_000)])
def test_what_a_site_with_no_tenant_set_aside_is_settled_like_any_other(result, spent_micro):
    table = HaltableTable()
    brake = brake_over(table)
    assert brake.reserve(UNTENANTED, decision_with(FIVE_A_MONTH), "run-1", estimate_usd=TEN_CENTS) is None and brake.holds(UNTENANTED, "run-1")
    procedure_runner.settle_reservation(table, UNTENANTED, {**result, "runId": "run-1"}, receive_count=2, moment=MOMENT)
    assert (held(table, site=UNTENANTED_LEDGER_SITE).microUsd, held(table, site=UNTENANTED_LEDGER_SITE).reservedMicroUsd) == (spent_micro, 0) and not brake.holds(UNTENANTED, "run-1")


def test_a_run_that_died_on_a_site_with_no_tenant_is_charged_before_it_is_repeated():
    table = HaltableTable()
    brake = brake_over(table)
    brake.reserve(UNTENANTED, decision_with(FIVE_A_MONTH), "run-1", estimate_usd=TEN_CENTS)
    brake.charge_unfinished(UNTENANTED, "run-1")
    assert (held(table, site=UNTENANTED_LEDGER_SITE).microUsd, held(table, site=UNTENANTED_LEDGER_SITE).reservedMicroUsd) == (100_000, 0)


def test_the_money_of_a_job_that_outlasts_a_run_is_held_until_its_own_time():
    table = HaltableTable()
    brake_over(table).reserve(REQUEST, decision_with(FIVE_A_MONTH), "long-job", estimate_usd=TEN_CENTS, held_until=MOMENT + timedelta(hours=60))
    assert reserve(table, "run-1") is None
    after_a_run, after_the_job = MOMENT + LONGEST_RUN + timedelta(seconds=1), MOMENT + timedelta(hours=60, seconds=1)

    def released_at(moment):
        return spend_ledger.release_stale_reservations(table, tenant_id="alpha", moment=moment, set_aside_before=moment - LONGEST_RUN)

    assert released_at(after_a_run) == ["run-1"] and released_at(after_the_job) == ["long-job"]
    assert held(table).reservedMicroUsd == 0
