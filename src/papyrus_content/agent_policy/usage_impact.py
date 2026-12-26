"""What the budget check would mean for a site's agents, judged from their recent runs. Reads only: a person looks at it before the check goes live.

For each Automation it says whether its work counts as paid, whether that is a change from what its definition says, and what a normal week of it looks like at the
set estimate (``spend_estimates.PROCEDURE_RUN``) and at the cost its runs recorded. The estimate is what is set aside while a run is under way; the recorded cost
is what stays counted after it. So the week at the estimate is the most that agents would hold, and the week as recorded is what a normal week would use up.

A person's sign-in cannot read the spend ledger, so spend here is the cost on the site's ProcedureRun records. Work that has no such record (rounds of pictures, the
monitor's own Stories) is in the ledger and not here, and the report says so.
"""
from __future__ import annotations

import json
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable, Mapping

from .. import spend_brake, spend_estimates, spend_ledger
from ..spend_stop import WAITING
from ..tenancy import rows_for_tenant
from ..today import RUN_STATUSES
from . import free_work
from .run_gate import DISABLED, NOT_ADOPTED, PAUSED, RUNG_OFF, registered_paid

RECENT_DAYS = 14
DAYS_IN_PERIOD = {"day": Decimal(1), "week": Decimal(7), "month": Decimal("365.25") / 12}
AGENTS_TO_WATCH = {"announce": "announcer", "assembler": "newsletter assembler", "translate": "translations", "hygiene": "cleanup"}
NEVER_STARTED = frozenset({DISABLED, NOT_ADOPTED, PAUSED, RUNG_OFF, spend_brake.HALTED, spend_brake.BUDGET_REACHED, spend_brake.SPEND_UNREADABLE})
FITS, ESTIMATES_DO_NOT_FIT, DOES_NOT_FIT, NOT_JUDGED = "fits", "estimates do not fit", "does not fit", "not judged"
VERDICTS = {
    FITS: "Today's work fits in the budget, even with every paid run counted at its estimate.",
    ESTIMATES_DO_NOT_FIT: "The cost the runs recorded fits in the budget. It would be passed only if every paid run really cost its estimate.",
    DOES_NOT_FIT: "The cost the runs already recorded is over the budget, so paid work would stop before the period ends.",
    NOT_JUDGED: "The site's budget could not be read, so nothing is judged.",
}
NOTES = ("Spend is the cost on the site's ProcedureRun records. Rounds of pictures and the monitor's own Stories count against the same budget and are not in it.",
         "A row that counts as paid only because nothing confirms it is free stops counting as paid when the deploy or an admin approves it (free_work approve).",
         "Recorded costs from before the budget check leave out calls that had no known cost.")


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _dollars(amount: Decimal) -> float:
    return float(round(amount, 4))


def _recorded(runs: list[Mapping[str, Any]]) -> Decimal:
    return sum((Decimal(str(run.get("costUsd") or 0)) for run in runs), Decimal(0))


def runs_since(client: Any, start: datetime, now: datetime) -> list[dict[str, Any]]:
    """Every run requested since ``start``: one read of the status index for each status a run can have."""
    first, last = _stamp(start), _stamp(now)
    found = []
    for status in (*RUN_STATUSES, WAITING):
        rows = client.list_by_index("procedureRunsByStatus", status, sort_condition={"between": [first, last]})
        found.extend(rows_for_tenant("ProcedureRun", getattr(client, "tenant_id", None), rows))
    site = getattr(client, "tenant_id", None)
    return [run for run in found if not site or run.get("tenantId") in (None, "", site)]


def why_it_counts(row: Mapping[str, Any], confirmed: str | None) -> str:
    paid = registered_paid(dict(row))
    if paid is True:
        return "its definition says its work is paid"
    if paid is None:
        return "no registered definition says that its work is free"
    if confirmed:
        return "free: " + ("the engine ships it so" if confirmed == free_work.ENGINE else "an admin approved it")
    return "its definition says free, but it is not one the engine ships so and no admin approval matches it as it stands"


def _row_of(client: Any, row: Mapping[str, Any], runs: list[dict[str, Any]], weeks: Decimal) -> dict[str, Any]:
    started = [run for run in runs if run.get("outcomeReason") not in NEVER_STARTED]
    says_free = free_work.says_free(row)
    confirmed = free_work.confirmed_by(client, row) if says_free else None
    paid = confirmed is None
    estimate = spend_estimates.estimated_usd(spend_estimates.PROCEDURE_RUN) if paid else Decimal(0)
    return {"automationId": row["id"], "procedureKey": row.get("procedureKey"), "agent": row.get("responsibility"), "definitionId": row.get("definitionId"),
            "enabled": row.get("enabled"), "countsAsPaid": paid, "changes": says_free and paid, "why": why_it_counts(row, confirmed),
            "estimatePerRunUsd": _dollars(estimate), "runs": len(started), "wakesThatStartedNothing": len(runs) - len(started),
            "runsPerWeek": float(round(Decimal(len(started)) / weeks, 2)), "weekAtEstimateUsd": _dollars(estimate * len(started) / weeks),
            "weekAsRecordedUsd": _dollars(_recorded(started) / weeks)}


def _budget(client: Any, read_policy: Callable[[Any], Any]) -> dict[str, Any]:
    if not getattr(client, "tenant_id", None):
        return {"problem": "The site has no tenant, so no agent policy holds a budget for it."}
    try:
        document = read_policy(client).document
    except Exception as error:
        return {"problem": f"The agent policy could not be read ({type(error).__name__}: {str(error)[:200]})."}
    chosen = (document.get("site") or {}).get("budget")
    budget = chosen or {"amountUsd": spend_brake.DEFAULT_BUDGET_USD, "period": spend_brake.DEFAULT_PERIOD}
    amount, period = Decimal(str(budget["amountUsd"])), budget["period"]
    return {"amountUsd": _dollars(amount), "period": period, "isDefault": chosen is None, "perWeekUsd": _dollars(amount * 7 / DAYS_IN_PERIOD[period])}


def usage_impact(client: Any, read_policy: Callable[[Any], Any], *, now: datetime, days: int = RECENT_DAYS) -> dict[str, Any]:
    from ..graphql_authoring import AUTOMATION_FIELDS

    budget, weeks = _budget(client, read_policy), Decimal(days) / 7
    recent_start = now - timedelta(days=days)
    cycle_start = datetime.combine(spend_ledger.cycle_start(budget.get("period", spend_brake.DEFAULT_PERIOD), now), time.min, timezone.utc)
    runs = runs_since(client, min(recent_start, cycle_start), now)
    recent = [run for run in runs if str(run.get("requestedAt") or "") >= _stamp(recent_start)]
    by_automation: dict[str, list[dict[str, Any]]] = {}
    for run in recent:
        by_automation.setdefault(str(run.get("automationId") or ""), []).append(run)
    automations = sorted(client.list_tenant_rows(free_work.MODEL, AUTOMATION_FIELDS), key=lambda row: str(row["id"]))
    rows = [_row_of(client, row, by_automation.get(str(row["id"]), []), weeks) for row in automations]
    recorded_week = _recorded(recent) / weeks
    at_most = recorded_week + sum((Decimal(str(max(row["weekAtEstimateUsd"] - row["weekAsRecordedUsd"], 0))) for row in rows if row["countsAsPaid"]), Decimal(0))
    if "problem" in budget:
        verdict = NOT_JUDGED
    else:
        limit = Decimal(str(budget["perWeekUsd"]))
        verdict = DOES_NOT_FIT if recorded_week > limit else ESTIMATES_DO_NOT_FIT if at_most > limit else FITS
        budget["spentThisPeriodUsd"] = _dollars(_recorded([run for run in runs if str(run.get("requestedAt") or "") >= _stamp(cycle_start)]))
        budget["periodStart"] = cycle_start.date().isoformat()
    present = {row["definitionId"] for row in rows}
    return {"tenantId": getattr(client, "tenant_id", None), "generatedAt": _stamp(now), "days": days, "budget": budget,
            "week": {"asRecordedUsd": _dollars(recorded_week), "atMostUsd": _dollars(at_most)}, "verdict": verdict, "verdictInWords": VERDICTS[verdict],
            "changed": [row for row in rows if row["changes"]], "unchanged": [row for row in rows if not row["changes"]],
            "agentsWithNoAutomation": [name for definition_id, name in AGENTS_TO_WATCH.items() if definition_id not in present], "notes": list(NOTES)}


def _lines_of(row: Mapping[str, Any]) -> list[str]:
    return [f"  {row['automationId']}  (agent {row['agent'] or 'none'}, procedure {row['procedureKey']}{'' if row['enabled'] else ', disabled'})",
            f"    {'counts as paid' if row['countsAsPaid'] else 'free'}: {row['why']}",
            f"    {row['runs']} runs, {row['runsPerWeek']:g} a week; estimate ${row['estimatePerRunUsd']:.2f} a run; "
            f"a week ${row['weekAtEstimateUsd']:.2f} at the estimate, ${row['weekAsRecordedUsd']:.2f} as recorded"]


def in_words(report: Mapping[str, Any]) -> str:
    budget, week = report["budget"], report["week"]
    lines = [f"Site {report['tenantId'] or '(no tenant)'}, the {report['days']} days to {report['generatedAt']}"]
    if "problem" in budget:
        lines.append(f"Budget: {budget['problem']}")
    else:
        lines.append(f"Budget: ${budget['amountUsd']:.2f} a {budget['period']}{' (the default)' if budget['isDefault'] else ''}, ${budget['perWeekUsd']:.2f} a week; "
                     f"${budget['spentThisPeriodUsd']:.2f} recorded since {budget['periodStart']}")
    lines += [f"A normal week: ${week['asRecordedUsd']:.2f} as recorded, at most ${week['atMostUsd']:.2f} with paid runs at their estimate",
              f"Result: {report['verdictInWords']}", "", f"Would change from free to paid ({len(report['changed'])}):"]
    lines += [line for row in report["changed"] for line in _lines_of(row)] or ["  none"]
    lines += ["", f"No change ({len(report['unchanged'])}):"]
    lines += [line for row in report["unchanged"] for line in _lines_of(row)] or ["  none"]
    if report["agentsWithNoAutomation"]:
        lines += ["", f"No automation on this site: {', '.join(report['agentsWithNoAutomation'])}"]
    return "\n".join([*lines, "", *report["notes"]])


def write_report(client: Any, read_policy: Callable[[Any], Any], out: Any, *, as_json: bool, now: datetime | None = None) -> None:
    report = usage_impact(client, read_policy, now=now or datetime.now(timezone.utc))
    print(json.dumps(report, indent=2) if as_json else in_words(report), file=out)
