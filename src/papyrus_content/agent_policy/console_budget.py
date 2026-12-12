"""The newsroom's AI budget control: what paid agent work may spend in a cycle, read and set from the console with a person's ordinary admin sign-in.

Setting the budget is a person's decision. Until now only ``papyrus procedures set-budget --apply`` did it, and that command's login is deliberately not a person-only
client, so the site's agent-policy function refused it (``human_required``) and nobody could raise the budget. The console sends the same request to the function,
behind the same two checks as the rung board, pause and resume: an admin whose token the console's own app client issued.

``change_budget`` is the one change both doors run: the command line (``agents set-budget``) and this function. A dry run (``apply`` false) names the budget before and
after, the policy version it would be and the wakes that wait now, and writes nothing. Applying saves the budget as the next version of the agent policy (who, when and
why) and then ``spend_stop.release`` puts every waiting wake back on the site's queue, oldest first, with the function's own role (the site's run status index and the
wake queue), as a resume does. A wake re-checks the new budget when it arrives, so a budget still too small leaves it waiting.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Mapping

from papyrus_content import spend_brake, spend_stop
from papyrus_content.images.handlers import Caller

from .document import BUDGET_PERIODS, PolicyError
from .store import AgentPolicyStore

CONSOLE_BUDGET_OPERATIONS = ("agents_budget", "agents_set_budget")


def change_budget(policy: AgentPolicyStore, tenant_id: str, caller: Caller, budget: Mapping[str, Any], reason: str, *, waiting: Callable[[], list[Any]],
                  apply: bool) -> dict[str, Any]:
    """The budget before and after, and (when ``apply``) saved as the next policy version. Raises ``PolicyError``. Releasing the waiting wakes is the caller's next step."""

    def edit(document: dict) -> None:
        document["site"]["budget"] = dict(budget)

    state, document = policy.prepare(tenant_id, caller, reason, edit)
    before = state.document.get("site", {}).get("budget")
    changed = document != state.document
    result: dict[str, Any] = {"action": "apply" if apply else "dry-run", "budget": {"before": before, "after": dict(budget)}, "changed": changed, "applied": False,
                              "policyVersion": {"before": state.version, "after": state.version + 1 if changed else state.version}, "waiting": waiting()}
    if apply:
        saved = policy.set_value(tenant_id, caller, "budget", dict(budget), reason=reason) if changed else state
        result.update(applied=changed, policyVersion={"before": state.version, "after": saved.version})
    return result


def read_budget(store: AgentPolicyStore, tenant_id: str, waiting: list[Any]) -> dict[str, Any]:
    """What the control shows: the site's budget (or the default every site without one gets), the policy version, and the wakes waiting for the cycle."""
    state = store.read(tenant_id)
    budget = state.document.get("site", {}).get("budget")
    return {"policyVersion": state.version, "budget": budget, "isDefault": budget is None,
            "default": {"amountUsd": float(spend_brake.DEFAULT_BUDGET_USD), "period": spend_brake.DEFAULT_PERIOD}, "waiting": waiting}


def _budget_of(request: Mapping[str, Any]) -> dict[str, Any]:
    amount, period = request.get("amount"), request.get("period")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount < 0:
        raise PolicyError("invalid_input", "amount is a number of US dollars from 0, such as 25.")
    if period not in BUDGET_PERIODS:
        raise PolicyError("invalid_input", f"period is one of: {', '.join(BUDGET_PERIODS)}.")
    return {"amountUsd": int(amount) if float(amount).is_integer() else amount, "period": period}


def handle_request(store: AgentPolicyStore, site_tenant_id: str, caller: Caller, request: Mapping[str, Any], services: Any) -> dict[str, Any]:
    """Read the budget, preview a change or save one for the caller's own site. ``caller`` is a person who is an admin: the function's two checks have passed.
    Raises ``PolicyError``, which the function turns into a refusal."""
    from papyrus_content.tenancy import validate_tenant_id

    if request.get("actorKind") == "agent":   # a declaration can only make a call stricter
        raise PolicyError("blocked", "An agent never sets the budget. A person signed in to the console does. Nothing was saved.")
    tenant_id = validate_tenant_id(site_tenant_id)
    given = request.get("tenantId")
    if given not in (None, "") and given != tenant_id:
        raise PolicyError("not_authorized", "That tenant is not this site's.")
    client, send = getattr(services, "site_client", None), getattr(services, "send", None)
    if client is None or send is None:
        raise PolicyError("service_unavailable", "This site's agent-policy function cannot read the waiting runs or reach the wake queue, so the budget is not read or "
                                                 "changed here. Nothing was saved.")

    def waiting() -> list[Any]:
        return [row.get("wakeKey") for row in spend_stop.waiting_runs(client, tenant_id)]

    if request["op"] == "agents_budget":
        return {"ok": True, "result": read_budget(store, tenant_id, waiting())}
    reason = request.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise PolicyError("invalid_input", "A budget change needs a reason.")
    apply = request.get("apply") is True
    result = change_budget(store, tenant_id, caller, _budget_of(request), reason.strip(), waiting=waiting, apply=apply)
    if apply:
        try:
            result["release"] = spend_stop.release(client, send, tenant_id)
        except Exception as error:   # the budget is saved; the waiting wakes still run when the cycle turns, and applying again releases them
            raise PolicyError("release_failed", f"The budget was saved (policy version {result['policyVersion']['after']}), but the waiting wakes could not be put back on "
                                                f"the queue ({type(error).__name__}). They run when the cycle turns; apply the same budget again to release them now.") from error
    return {"ok": True, "result": result}
