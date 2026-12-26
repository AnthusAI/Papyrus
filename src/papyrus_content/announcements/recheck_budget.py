"""A facts check against the site's one AI budget: asked before the model is called, counted after (docs/spend-ledger.md).

The check makes one model call, the same one a draft's check makes. The call is set aside at the set estimate of a model call before it is made, and counted once it has been made, so a
site at its budget makes no call. A check the budget has no room for is refused in words and nothing is spent; the words that were saved stay saved, and a Delivery that was blocked stays
blocked with the reason of the version it was last checked on.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Mapping

from .. import spend_estimates, spend_ledger, unusual_cost
from ..agent_policy import PolicyUnreadable, RunDecision
from ..monitor_stories_spend import SitePolicy
from ..policy_location import ledger_site_for
from ..spend_brake import SpendBrake

TENANT_ENVIRONMENT = "PAPYRUS_TENANT_ID"
POLICY_OWNER_ENVIRONMENT = "PAPYRUS_POLICY_OWNER"
SITE_BUCKET_ENVIRONMENT = "PAPYRUS_SITE_BUCKET"
TABLE_NAME_ENVIRONMENT = "TRIGGER_TABLE_NAME"
TABLE_PARAMETER_ENVIRONMENT = "PAPYRUS_MONITORING_TABLE_PARAMETER"


class BudgetStopped(Exception):
    """The site's AI budget has no room for the check, or could not be read, so no model call was made."""


def run_id_of(delivery_id: str, version: int, moment: datetime) -> str:
    return f"announcement-recheck:{delivery_id}:v{version}:{moment.isoformat()}"


class CheckBudget:
    def __init__(self, table: Any, client: Any, *, site: Callable[[], SitePolicy], brake: SpendBrake | None = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.table, self.client, self.clock = table, client, clock
        self.brake = brake or SpendBrake(table, clock=clock)
        self._read_site, self._site = site, None

    @property
    def site(self) -> SitePolicy:
        if self._site is None:
            self._site = self._read_site()
        return self._site

    def set_aside(self, run_id: str) -> None:
        try:
            site = self.site
        except PolicyUnreadable as error:
            raise BudgetStopped(f"The site's AI budget could not be read, so the check was not run and nothing was spent. {error}") from error
        request, decision = {"tenantId": site.tenant_id}, RunDecision(True, state=site.state, paid=True)
        estimate = spend_estimates.estimated_usd(spend_estimates.MODEL_CALL)
        stop = self.brake.stop_for(request, decision, estimate_usd=estimate) or self.brake.reserve(request, decision, run_id, estimate_usd=estimate)
        if stop is None:
            return
        detail = stop.summary or stop.reason
        raise BudgetStopped(f"{detail} The check was not run and nothing was spent. It can be run again after {stop.due_at}, or when an admin raises the budget "
                            "(Administration, Automation, AI budget)." if stop.summary else f"{detail} The check was not run and nothing was spent.")

    def count(self, run_id: str, *, model_call_made: bool) -> None:
        tenant_id = self.site.tenant_id
        if not model_call_made:
            spend_ledger.release_reservation(self.table, tenant_id=tenant_id, run_id=run_id, moment=self.clock())
            return
        spend = unusual_cost.spend_for_run(tenant_id=tenant_id, responsibility=None, document=self.site.state.document, cost_usd=float(Decimal(0)), calls=1, unpriced_calls=1)
        unusual_cost.watch_run(self.table, self.client, {"runId": run_id, "spend": spend}, moment=self.clock())


def budget_from_environment(client: Any, environment: Mapping[str, str], *, table: Any = None, s3: Any = None, ssm: Any = None) -> CheckBudget:
    """The budget of the site this function serves: its tenant and agent policy from the site bucket, its ledger from the monitoring table. A function with no table counts nothing, and the
    spend brake then refuses every check, because a call that cannot be counted is not made."""
    from ..agent_policy.run_gate import SiteCatalogue
    from ..agent_policy.store import AgentPolicyStore
    from ..site_store import SiteStore

    def resolved_table() -> Any:
        if table is not None:
            return table
        import boto3

        name = (environment.get(TABLE_NAME_ENVIRONMENT) or "").strip()
        if not name:
            parameter = (environment.get(TABLE_PARAMETER_ENVIRONMENT) or "").strip()
            if not parameter:
                return None
            name = (ssm or boto3.client("ssm")).get_parameter(Name=parameter)["Parameter"]["Value"]
        return boto3.resource("dynamodb").Table(name)

    def site() -> SitePolicy:
        tenant = (environment.get(TENANT_ENVIRONMENT) or "").strip()
        policy_owner = (environment.get(POLICY_OWNER_ENVIRONMENT) or "").strip()
        tenant_id = tenant or policy_owner
        bucket = (environment.get(SITE_BUCKET_ENVIRONMENT) or "").strip()
        if not tenant_id or not bucket:
            raise PolicyUnreadable("This site's announcements function has not been given what it needs to count a model call against the site's AI budget (its tenant or policy owner, "
                                   "and its site bucket), so the call is not made. A person who deploys the site can add them.")
        import boto3

        try:
            state = AgentPolicyStore(SiteStore(s3 or boto3.client("s3"), bucket, SiteCatalogue(client))).read(tenant_id)
        except Exception as error:
            raise PolicyUnreadable(f"The agent policy could not be read: {type(error).__name__}: {error}") from error
        return SitePolicy(ledger_site_for(tenant or None, policy_owner or None), state)

    return CheckBudget(resolved_table(), client, site=site)


class CountedJudge:
    """The judge of one check, made on first use: the call is set aside in the budget just before the judge is made and counted once the check is over, so a check that makes no
    model call (words with no claim to judge, another channel's text) costs nothing."""

    def __init__(self, budget: Any, run_id: str, make: Callable[[], Any]):
        self.budget, self.run_id, self.make, self.made = budget, run_id, make, False

    def __call__(self) -> Any:
        self.budget.set_aside(self.run_id)
        self.made = True
        return self.make()

    def settle(self) -> None:
        if self.made:
            self.budget.count(self.run_id, model_call_made=True)
