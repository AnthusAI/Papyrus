from __future__ import annotations

import sys
from pathlib import Path

from behave import then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.agent_policy.tiers import TierUnmapped, model_for  # noqa: E402
from features_backend.steps.agent_policy_steps import ADMIN, TENANT, _policy, _try  # noqa: E402


def _document(context):
    return _policy(context).read(TENANT).document


@then('the "{tier}" tier uses "{model}"')
def tier_uses(context, tier, model):
    assert model_for(_document(context), tier) == model, model_for(_document(context), tier)


@then("the \"{tier}\" tier has no model and the error names the tier")
def tier_has_none(context, tier):
    try:
        model_for(_document(context), tier)
    except TierUnmapped as error:
        assert f'"{tier}"' in str(error), str(error)
        return
    raise AssertionError(f"the {tier} tier answered with a model")


@when('an admin maps the "{tier}" tier to "{model}" because "{why}"')
def admin_maps_tier(context, tier, model, why):
    tiers = {**(_document(context).get("site") or {}).get("tiers", {}), tier: model}
    _try(context, lambda: _policy(context).set_value(TENANT, ADMIN, "tiers", tiers, reason=why))


@then('the refusal mentions "{text}"')
def refusal_names(context, text):
    assert context.refusal is not None and text in str(context.refusal), str(context.refusal)
