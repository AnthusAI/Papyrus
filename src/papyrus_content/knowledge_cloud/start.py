"""``papyrus knowledge runs start``: run the site's knowledge run once, now, on an admin's own sign-in.

The staff door records a job and the site's runner starts the pipeline (``job_kinds/knowledge_run.py``). Nothing here names a pipeline, a publication or a stage. ``--dry-run`` says
what the start would set aside and whether the site's budget has room for it, as far as a sign-in can see: the runner asks the spend ledger itself when it takes the job.
"""
from __future__ import annotations

import json
from datetime import datetime, time, timezone
from decimal import Decimal
from typing import Any, Mapping

from .. import job_kinds, spend_ledger
from ..operator_errors import GraphQLRequestError
from ..options import parse_options

KIND = "knowledge-run"
NEEDS_A_SIGN_IN = ("A knowledge run is started through the site's staff door, which takes an admin's own sign-in and no AWS credentials. Sign in with papyrus login and run the command "
                   "without --auth iam.")


def budget_of_the_site(client: Any, *, now: datetime) -> dict[str, Any]:
    """The site's budget, what its run records say was spent in this cycle, and whether the start fits in what is left."""
    from ..agent_poke_in_handlers import AGENT_POLICY_CHANGE, _answer
    from ..agent_policy.usage_impact import _recorded, runs_since

    request = {"op": "agents_budget", "tenantId": getattr(client, "tenant_id", None)}
    shown = _answer(client.graphql(AGENT_POLICY_CHANGE, {"input": json.dumps(request)})["agentPolicyChange"], "agent-policy function")
    budget = shown.get("budget") or shown["default"]
    first_day = spend_ledger.cycle_start(budget["period"], now)
    recorded = _recorded(runs_since(client, datetime.combine(first_day, time.min, timezone.utc), now))
    amount = Decimal(str(budget["amountUsd"]))
    return {"amountUsd": float(amount), "period": budget["period"], "periodStart": first_day.isoformat(), "recordedUsd": float(round(recorded, 4)),
            "hasRoom": recorded + job_kinds.discovered_kinds()[KIND].estimate_usd <= amount}


def planned_start(client: Any, *, now: datetime) -> dict[str, Any]:
    from ..images.handlers import ImageOperationError

    kind = job_kinds.discovered_kinds()[KIND]
    plan = {"kind": KIND, "estimateUsd": float(kind.estimate_usd), "costLimitUsd": float(kind.cost_cap_usd), "started": False}
    try:
        return {**plan, "budget": budget_of_the_site(client, now=now)}
    except (GraphQLRequestError, ImageOperationError) as error:
        return {**plan, "budget": None, "budgetProblem": str(error)}


def plan_in_words(plan: Mapping[str, Any]) -> list[str]:
    budget = plan["budget"]
    lines = [f"Would start one knowledge run. It would set ${plan['estimateUsd']:.2f} aside for its model calls and stop between stages at ${plan['costLimitUsd']:.2f}."]
    if budget is None:
        lines.append(f"Whether the budget has room is not known: {plan['budgetProblem']}")
    else:
        lines.append(f"The budget {'has room' if budget['hasRoom'] else 'has no room'}: ${budget['recordedUsd']:.2f} of ${budget['amountUsd']:.2f} a {budget['period']} is recorded since "
                     f"{budget['periodStart']}. Money set aside for work under way is not in that figure; the runner checks it at the start.")
    return [*lines, "Nothing was started."]


def start_knowledge_run(flags: list[str], *, actor: Any, agent: str | None) -> None:
    from ..graphql_authoring import create_authoring_client
    from ..parity._staff_door_client import run_staff_operation

    if actor is None:
        raise ValueError(NEEDS_A_SIGN_IN)
    options = parse_options(flags)
    dry_run = bool(options.get("dry-run"))
    client, _claims = create_authoring_client()
    if dry_run:
        result = planned_start(client, now=datetime.now(timezone.utc))
        lines = plan_in_words(result)
    else:
        result = {**run_staff_operation(client, "job.start", {"kind": KIND, "input": "{}", "agent": agent}, actor), "started": True}
        lines = [f"Asked the site's runner for a knowledge run: {result['runId']}. ${result['estimateUsd']:.2f} is set aside for its model calls when it starts.",
                 f"See how it goes with: papyrus procedures runs show {result['runId']}"]
    print(json.dumps({"ok": True, "command": "knowledge runs start", "dryRun": dry_run, **result}, indent=2) if options.get("json") else "\n".join(lines))
