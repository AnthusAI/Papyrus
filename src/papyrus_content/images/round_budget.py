"""A round of pictures against the site's one AI budget: asked before the first picture is made, counted after the last (docs/spend-ledger.md).

The runner makes a round outside the procedure path, so it brings the round to the same brake and the same ledger here. The round's estimate is a set figure for
each picture (``spend_estimates.PICTURE``) and is set aside in one conditional write; the real cost replaces it when the round ends. A picture is not work that
can wait for the next cycle, because a person is looking at the answer, so a round the budget has no room for is refused and each picture says why.
The site's own day and round ceilings for pictures (``generation_settings.py``) still apply after this.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Mapping

from .. import spend_estimates, spend_ledger, unusual_cost
from ..agent_policy import PolicyUnreadable, RunDecision
from ..monitor_stories_spend import SitePolicy, site_policy_from_bucket
from ..spend_brake import SpendBrake


def run_id_of(round_id: str) -> str:
    return f"image-round:{round_id}"


def cost_of(pictures: list[Mapping[str, Any]]) -> dict[str, Any]:
    """What a finished round cost: each picture whose making began, at its own cost when that is known (nothing, when the provider refused the request) and at the
    set estimate when it is not."""
    begun = [picture for picture in pictures if picture.get("startedAt")]
    known = [picture for picture in begun if picture.get("costKnown") is True]
    unknown = len(begun) - len(known)
    return {"calls": len(begun), "cost_usd": float(sum((Decimal(str(picture.get("costUsd") or 0)) for picture in known), Decimal(0))), "unpriced_calls": unknown,
            "estimated_usd": float(spend_estimates.estimated_usd(spend_estimates.PICTURE) * unknown)}


class RoundBudget:
    """``site`` reads the publication's tenant and agent policy (``monitor_stories_spend.site_policy_from_bucket``), once, when it is first needed."""

    def __init__(self, table: Any, client: Any, *, site: Callable[[], SitePolicy], brake: SpendBrake | None = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.table, self.client, self.clock = table, client, clock
        self.brake = brake or SpendBrake(table, clock=clock)
        self._read_site, self._site = site, None

    @classmethod
    def for_request(cls, request: Mapping[str, Any], table: Any, client: Any, s3: Any) -> "RoundBudget":
        read = site_policy_from_bucket(s3)
        return cls(table, client, site=lambda: read(request, client))

    @property
    def site(self) -> SitePolicy:
        if self._site is None:
            self._site = self._read_site()
        return self._site

    def refusal(self, round_id: str, pictures: int) -> str | None:
        """Set the round's estimate aside, or say in plain words why no picture is made."""
        try:
            site = self.site
        except PolicyUnreadable as error:
            return f"The site's AI budget could not be read, so no picture was made and nothing was spent. {error}"
        request, decision = {"tenantId": site.tenant_id}, RunDecision(True, state=site.state, paid=True)
        if self.brake.holds(request, run_id_of(round_id)):
            return None   # the first delivery of this wake set the round's estimate aside and died: the money is still there for it
        estimate = spend_estimates.estimated_usd(spend_estimates.PICTURE) * pictures
        stop = self.brake.stop_for(request, decision, estimate_usd=estimate) or self.brake.reserve(request, decision, run_id_of(round_id), estimate_usd=estimate)
        if stop is None:
            return None
        if stop.summary:
            return (f"{stop.summary} No picture was made and nothing was spent. Ask again after {stop.due_at}, or an admin raises the budget in the newsroom "
                    "(Administration, Automation, AI budget).")
        return f"{stop.reason} No picture was made and nothing was spent."

    def count(self, round_id: str, pictures: list[Mapping[str, Any]]) -> None:
        """Add the round to the ledger, once however often its wake is delivered. A round that made nothing gives back what was set aside."""
        cost, run_id = cost_of(pictures), run_id_of(round_id)
        spend = unusual_cost.spend_for_run(tenant_id=self.site.tenant_id, responsibility=None, document=self.site.state.document, **cost)
        if spend is None:
            spend_ledger.release_reservation(self.table, tenant_id=self.site.tenant_id, run_id=run_id, moment=self.clock())
            return
        unusual_cost.watch_run(self.table, self.client, {"runId": run_id, "spend": spend}, moment=self.clock())
