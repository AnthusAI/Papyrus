"""What the budget check would mean for a site's agents, from their recent runs (usage_impact.py): read only."""
from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone

import pytest

from papyrus_content import site_selection
from papyrus_content.agent_definitions import cli as operator_commands
from papyrus_content.agent_definitions.definition import core_definition
from papyrus_content.agent_policy import free_work, usage_impact
from papyrus_content.agent_policy.free_work_test import automation
from papyrus_content.agent_policy.resolve import PolicyState

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)


class ReadOnlySite:
    """A site's automations and runs. It has no way to write, so a report that tried to would fail."""

    def __init__(self, rows, runs=(), tenant_id="alpha"):
        self.rows, self.runs, self.tenant_id = {row["id"]: row for row in rows}, list(runs), tenant_id

    def list_tenant_rows(self, model, fields):
        assert model == "Automation"
        return list(self.rows.values())

    def get_record_with_fields(self, model, record_id, fields):
        return self.rows[record_id]

    def list_by_index(self, index, status, *, sort_condition):
        first, last = sort_condition["between"]
        assert index == "procedureRunsByStatus"
        return [run for run in self.runs if run["runStatus"] == status and first <= run["requestedAt"] <= last]


def runs(automation_id, count, *, cost=None, days_ago=1, status="completed", reason=None, tenant="alpha"):
    at = (NOW - timedelta(days=days_ago)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return [{"id": f"{automation_id}-{number}", "tenantId": tenant, "automationId": automation_id, "runStatus": status, "outcomeReason": reason, "requestedAt": at,
             "costUsd": cost} for number in range(count)]


def report(site, budget=None):
    return usage_impact.usage_impact(site, lambda client: PolicyState(1, {"site": {"budget": budget} if budget else {}}), now=NOW)


def shipped(name, **changes):
    definition = core_definition(name)
    return automation(name, procedure=definition["procedure"], definition=definition, **changes)


def test_the_report_names_each_row_that_would_change_with_its_week():
    announcer = {**shipped("announce"), "procedureKey": "site.announce"}
    site = ReadOnlySite([announcer, shipped("hygiene"), shipped("assembler"), automation("undescribed", definition={"id": "undescribed"})],
                        [*runs("announce", 10, cost=0.02), *runs("announce", 3, reason="paused"), *runs("announce", 1, status="waiting"), *runs("announce", 50, days_ago=20),
                         *runs("announce", 9, tenant="beta"), *runs("hygiene", 14), *runs("assembler", 4)])
    found = report(site, {"amountUsd": 5, "period": "week"})
    [row] = found["changed"]
    assert (row["automationId"], row["procedureKey"], row["agent"], row["estimatePerRunUsd"]) == ("announce", "site.announce", "announce", 0.1)
    assert "no admin approval" in row["why"]
    assert (row["runs"], row["wakesThatStartedNothing"], row["runsPerWeek"], row["weekAtEstimateUsd"], row["weekAsRecordedUsd"]) == (11, 3, 5.5, 0.55, 0.1)
    unchanged = {row["automationId"]: (row["countsAsPaid"], row["weekAtEstimateUsd"]) for row in found["unchanged"]}
    assert unchanged == {"hygiene": (False, 0.0), "assembler": (True, 0.2), "undescribed": (True, 0.0)}
    assert found["week"] == {"asRecordedUsd": 0.1, "atMostUsd": 0.75} and found["verdict"] == usage_impact.FITS
    assert found["agentsWithNoAutomation"] == ["translations"]


@pytest.mark.parametrize("amount,verdict", [(5, usage_impact.FITS), (2, usage_impact.ESTIMATES_DO_NOT_FIT), (0.5, usage_impact.DOES_NOT_FIT)])
def test_the_report_says_whether_a_normal_week_fits_in_the_budget(amount, verdict):
    site = ReadOnlySite([automation()], runs("digest", 60, cost=0.03))
    assert report(site, {"amountUsd": amount, "period": "week"})["verdict"] == verdict


def test_a_site_with_no_budget_is_judged_by_the_default_and_its_month_so_far():
    budget = report(ReadOnlySite([automation()], [*runs("digest", 2, cost=0.5, days_ago=20), *runs("digest", 1, cost=9, days_ago=30)]))["budget"]
    assert (budget["amountUsd"], budget["period"], budget["isDefault"], budget["perWeekUsd"]) == (10.0, "month", True, 2.2998)
    assert (budget["spentThisPeriodUsd"], budget["periodStart"]) == (1.0, "2026-12-01")


def test_a_budget_that_cannot_be_read_is_said_and_never_guessed():
    def unreadable(client):
        raise RuntimeError("the store is down")

    for site, read in ((ReadOnlySite([automation()]), unreadable), (ReadOnlySite([automation()], tenant_id=None), None)):
        found = usage_impact.usage_impact(site, read, now=NOW)
        assert found["verdict"] == usage_impact.NOT_JUDGED and found["budget"]["problem"] and len(found["changed"]) == 1


def test_the_command_reads_through_the_operator_client_for_the_site_it_is_given(monkeypatch):
    chosen = []
    for name in (site_selection.SITE_VARIABLE, "PAPYRUS_GRAPHQL_AUTH"):
        monkeypatch.setenv(name, "")
    monkeypatch.setattr(site_selection, "install", lambda: chosen.append(site_selection.os.environ[site_selection.SITE_VARIABLE]))
    monkeypatch.setattr(operator_commands, "_client", lambda: ReadOnlySite([automation()], runs("digest", 1)))
    policy = lambda client: PolicyState(1, {"site": {}})
    as_json, as_text = io.StringIO(), io.StringIO()
    assert free_work.main(["--site", "newsroom.example.com", "report", "--json"], out=as_json, read_policy=policy) == 0
    assert free_work.main(["--site", "newsroom.example.com", "report"], out=as_text, read_policy=policy) == 0
    assert chosen == ["newsroom.example.com"] * 2 and [row["automationId"] for row in json.loads(as_json.getvalue())["changed"]] == ["digest"]
    assert "Would change from free to paid (1):" in as_text.getvalue() and "Budget: $10.00 a month (the default)" in as_text.getvalue()
