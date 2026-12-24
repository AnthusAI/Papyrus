"""features_backend/guidelines/learned-guidelines.feature: learned rules are proposed, accepted, rejected and retired, and the drafter reads only the accepted ones. The world is the real
store over an in-memory site store."""
from __future__ import annotations

import re
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.agent_policy.function_test import Bucket, Catalogue  # noqa: E402
from papyrus_content.announcements import learned_rules  # noqa: E402
from papyrus_content.announcements.learned_rules import LearnedRuleError, LearnedRulesStore  # noqa: E402
from papyrus_content.site_store import SiteStore  # noqa: E402

TENANT = "alpha"
WORDS = "Open with what changed, not with the company's name."


def propose(context, evidence, severity="guidance"):
    try:
        context.rules = context.learned_store.propose(TENANT, "learner", channel="x", kind="story_published", guidance=WORDS, severity=severity, reason="Two people made the same change",
                                                      evidence=evidence)
        context.refusal = None
    except LearnedRuleError as error:
        context.refusal = error


def the_rule(context):
    return next(iter(context.learned_store.read(TENANT).rules))


@given("a site with no learned rules")
def _(context):
    ticks = iter(f"2026-12-24T09:{minute:02d}:00Z" for minute in range(60))
    context.learned_store = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=lambda: next(ticks))
    context.refusal = None


@given('a rule is proposed for X with the evidence "{first}" and "{second}"')
@when('a rule is proposed for X with the evidence "{first}" and "{second}"')
def _(context, first, second):
    propose(context, [first, second])


@when('a rule is proposed for X with the severity "{severity}"')
def _(context, severity):
    propose(context, ["delivery-1"], severity)


@when("an admin accepts the rule")
@given("an admin accepts the rule")
def _(context):
    context.learned_store.decide(TENANT, "ryan", the_rule(context), learned_rules.ACCEPTED, reason="Matches how we write")


@given("an admin rejects the rule")
def _(context):
    context.learned_store.decide(TENANT, "ryan", the_rule(context), learned_rules.REJECTED, reason="Too narrow")


@when("an admin retires the rule")
def _(context):
    context.learned_store.decide(TENANT, "ryan", the_rule(context), learned_rules.RETIRED, reason="No longer wanted")


@when("the same rule is proposed again with the evidence {evidence}")
def _(context, evidence):
    propose(context, re.findall(r'"([^"]+)"', evidence))


@then("the site has {count:d} proposed learned rule that names those two Deliveries")
def _(context, count):
    proposed = context.learned_store.read(TENANT).in_state(learned_rules.PROPOSED)
    assert len(proposed) == count and proposed[0]["evidence"] == ["delivery-1", "delivery-2"], proposed


@then("the site has {count:d} proposed learned rule that names {deliveries:d} Deliveries")
def _(context, count, deliveries):
    proposed = context.learned_store.read(TENANT).in_state(learned_rules.PROPOSED)
    assert len(proposed) == count and len(proposed[0]["evidence"]) == deliveries, proposed


@then("a draft for X reads no learned rules")
def _(context):
    assert learned_rules.active(context.learned_store.read(TENANT), channel="x", kind="story_published") == []


@then("a draft for X reads that rule")
def _(context):
    assert [rule["guidance"] for rule in learned_rules.active(context.learned_store.read(TENANT), channel="x", kind="story_published")] == [WORDS]


@then("a draft for LinkedIn reads no learned rules")
def _(context):
    assert learned_rules.active(context.learned_store.read(TENANT), channel="linkedin", kind="story_published") == []


@then("the proposal is refused because no new Delivery shows it")
def _(context):
    assert context.refusal is not None and "no new Delivery" in context.refusal.message


@then("the proposal is refused because a learned rule is never a check")
def _(context):
    assert context.refusal is not None and "never as a check" in context.refusal.message
