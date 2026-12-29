"""Starting an agent for what it missed, as a job: it stops at the budget before it sends anything, and it sends what the change feed would have sent."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from papyrus_content import spend_ledger, story_checklist
from papyrus_content.door_ops.door_fakes import SITE
from papyrus_content.job_kinds.catch_up import expected_cost_of_one_run
from papyrus_content.parity.fixtures_for_tests._skip_and_catch_up_site import DEFINITION, STORY_SLUG, SkipAndCatchUpSite

STAGE_WAKE = "finish|story-1|story-1-v1|stage_entered.review"
STEPS = [{"itemId": f"step-{key}-v1", "storyLineageId": "story-1", "stepKey": key, "state": "done", "actorKind": "agent", "actorLabel": "Example checker", "changedAt": "2026-12-21T20:45:00Z"}
         for key in ("fact_check", "outline")]


@pytest.fixture
def site():
    return SkipAndCatchUpSite("admin")


@pytest.fixture
def site_with_three_missed_changes(site, monkeypatch):
    listened = [*DEFINITION["wakes"]["changes"], *({"kind": "Item", "change": "step_changed", "filter": {"step": step["stepKey"], "state": "done"}} for step in STEPS)]
    site.automation["definition"] = json.dumps({**DEFINITION, "wakes": {"changes": listened}})
    monkeypatch.setattr(story_checklist, "read_steps", lambda client, lineage: STEPS)
    return site


def start(site, story="story-1", agent="finish"):
    with site.connected():
        return site.jobs.start("catch-up", {"agent": agent, "storyId": story}, site.identity)


def run_the_job(site, **options):
    run = site.jobs.run_of(start(site))
    site.deliver_the_job(**options)
    return run


def set_the_budget(site, usd):
    site.jobs.document["site"]["budget"]["amountUsd"] = usd


def spend(site, usd):
    spend_ledger.record_run(site.jobs.ledger, tenant_id="alpha", responsibility=None, run_id="an-earlier-run", period="month", cost_usd=usd, calls=1, unpriced_calls=0, moment=datetime.now(timezone.utc))


def test_it_sends_the_feeds_own_wakes_with_where_the_site_is(site_with_three_missed_changes):
    site = site_with_three_missed_changes
    run = run_the_job(site)
    assert (run["runStatus"], run["outcome"]) == ("completed", "acted") and "3 missed changes" in run["resultSummary"]
    assert [wake["wakeKey"] for wake in site.sent] == [STAGE_WAKE, "finish|story-1|step-fact_check-v1|step_changed", "finish|story-1|step-outline-v1|step_changed"]
    wake = site.sent[0]
    record = site.jobs.record
    assert (wake["publicationId"], wake["siteOrigin"], wake["siteUrls"]) == (SITE, "https://news.example.test", {"items": "/stories"})
    assert {name: wake[name] for name in ("appsyncEndpoint", "tenantId", "siteBucket")} == {name: record[name] for name in ("appsyncEndpoint", "tenantId", "siteBucket")}
    assert all("openaiKeyParameter" not in sent_wake for sent_wake in site.sent)
    assert site.world.bodies[run["id"]]["output"]["started"] == [wake["wakeKey"] for wake in site.sent]


@pytest.mark.parametrize("budget, spent, sent", [(0.30, None, 3), (0.29, None, 0), (5.0, "4.75", 0), (5.0, "5.00", 0), (5.0, "4.70", 3)])
def test_with_room_for_two_of_three_none_is_sent(site_with_three_missed_changes, budget, spent, sent):
    site = site_with_three_missed_changes
    set_the_budget(site, budget)
    if spent:
        spend(site, spent)
    run = run_the_job(site)
    assert len(site.sent) == sent
    if not sent:
        assert (run["runStatus"], run["outcome"], run["outcomeReason"]) == ("completed", "nothing", "budget_reached")
        assert run["resultSummary"].startswith("No agent was started.") and f"of ${budget:.2f}" in run["resultSummary"]


def test_the_owners_figure_for_one_run_counts_for_every_missed_change(site_with_three_missed_changes):
    site = site_with_three_missed_changes
    site.jobs.document["agents"]["finish"]["budgetUsdPerRun"] = 2
    run = run_the_job(site)
    assert site.sent == [] and run["outcomeReason"] == "budget_reached" and "$6.00" in run["resultSummary"]


def test_free_agents_and_agents_the_policy_stops_cost_nothing(site_with_three_missed_changes):
    site = site_with_three_missed_changes
    set_the_budget(site, 0.0)
    site.jobs.document["agents"]["finish"]["rung"] = "off"
    run_the_job(site)
    assert len(site.sent) == 3


def test_a_run_of_an_agent_costs_at_least_what_the_runner_sets_aside(site):
    decision = SimpleNamespace(responsibility="finish", state=SimpleNamespace(document={"agents": {"finish": {"rung": "auto"}}}))
    table = site.jobs.ledger
    assert expected_cost_of_one_run(table, "alpha", decision) == expected_cost_of_one_run(table, "alpha", SimpleNamespace(responsibility=None)) == Decimal("0.10")
    spend_ledger.record_run(table, tenant_id="alpha", responsibility="finish", run_id="run-1", period="month", cost_usd="2", calls=1, unpriced_calls=0, moment=datetime.now(timezone.utc), add_to_history=True)
    assert expected_cost_of_one_run(table, "alpha", decision).quantize(Decimal("0.01")) == Decimal("2.00")
    decision.state.document["agents"]["finish"]["budgetUsdPerRun"] = 0.01
    assert expected_cost_of_one_run(table, "alpha", decision) == Decimal("0.10")


def test_a_budget_that_cannot_be_read_starts_nothing(site, monkeypatch):
    run = site.jobs.run_of(start(site))
    monkeypatch.setattr(spend_ledger, "cost_history", lambda *given, **named: (_ for _ in ()).throw(RuntimeError("no")))
    site.deliver_the_job()
    assert (run["runStatus"], run["outcomeReason"]) == ("failed", "spend_unreadable") and site.sent == []


def test_what_already_ran_or_waits_for_its_quiet_window_is_not_sent(site):
    site.runs_of_the_agent = [{"id": "run-1", "tenantId": "alpha", "requestedAt": "2026-12-22T00:00:00Z", "wake": json.dumps({"wakeKey": STAGE_WAKE, "trigger": {"automationId": "finish"}})}]
    run = run_the_job(site)
    assert (run["outcome"], run["outcomeReason"]) == ("nothing", "nothing_missed") and site.sent == []
    site.runs_of_the_agent, site.pending = [], "2026-12-25T15:36:00Z"
    run = run_the_job(site)
    assert site.jobs.wake()["request"]["job"]["facts"] == {"pendingQuietWindows": {"story-1": "2026-12-25T15:36:00Z", "finish": "2026-12-25T15:36:00Z"}}
    assert run["outcomeReason"] == "nothing_missed" and site.sent == []


@pytest.mark.parametrize("story, agent, reason", [(STORY_SLUG, "finish", "not_found"), ("no-such-story", "finish", "not_found"), ("story-1", "finish", "constraint_conflict")])
def test_a_story_it_cannot_name_and_an_agent_that_is_switched_off_end_as_failed(site, story, agent, reason):
    site.automation["enabled"] = reason != "constraint_conflict"
    run = site.jobs.run_of(start(site, story, agent))
    site.deliver_the_job()
    assert (run["runStatus"], run["outcomeReason"]) == ("failed", reason) and site.sent == []


def test_a_cancel_part_way_stops_the_rest_and_the_record_says_what_was_sent(site_with_three_missed_changes):
    site = site_with_three_missed_changes
    run = site.jobs.run_of(start(site))
    sent = site.jobs.agent_wakes_sent

    class CancelAfterTheFirst(list):
        def append(self, wake):
            super().append(wake)
            with site.connected():
                assert site.jobs.cancel(run["id"], site.identity)["ok"] is True

    site.jobs.agent_wakes_sent = CancelAfterTheFirst(sent)
    site.deliver_the_job()
    assert (run["outcome"], run["outcomeReason"]) == ("nothing", "canceled") and len(site.sent) == 1
    assert site.world.bodies[run["id"]]["output"] == {"started": [STAGE_WAKE]}


def test_a_site_with_no_tenant_has_nothing_to_catch_up_on(site):
    site.jobs.tenant = None
    with site.connected():
        assert site.jobs.start("catch-up", {"agent": "finish", "storyId": "story-1"}, site.identity)["error"] == "not_available"
    assert site.world.runs == {}
