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
from papyrus_content.announcements import learned_rule_guidelines, learned_rules, rule_learner  # noqa: E402
from papyrus_content.announcements.learned_examples import Example  # noqa: E402
from papyrus_content.announcements.learned_rules import LearnedRuleError, LearnedRulesStore  # noqa: E402
from papyrus_content.guidelines import GuidelineStore, resolve_guidelines  # noqa: E402
from papyrus_content.guidelines.fakes import FakeBackend, FakeFiles  # noqa: E402
from papyrus_content.guidelines.guidelines_test import SITE  # noqa: E402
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
    backend = FakeBackend()
    context.writing_guidelines = GuidelineStore(backend, FakeFiles(backend))
    context.writing_guidelines.save("writing", SITE, expected_current_version_id="none", actor="Ada", reason="First", now="2026-11-10T10:00:00Z")


def drafter_reads(context, channel):
    return [rule["body"] for rule in resolve_guidelines(context.writing_guidelines, "writing", None, channel=channel)["document"].get("guidelineFiles") or []]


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
    identifier = the_rule(context)
    rule = context.learned_store.read(TENANT).rules[identifier]
    saved = learned_rule_guidelines.put(context.writing_guidelines, rule, actor="ryan", reason="Accepted a learned rule")
    context.learned_store.decide(TENANT, "ryan", identifier, learned_rules.ACCEPTED, reason="Matches how we write", guideline_version=saved["reference"]["versionNumber"])


@given("an admin rejects the rule")
def _(context):
    context.learned_store.decide(TENANT, "ryan", the_rule(context), learned_rules.REJECTED, reason="Too narrow")


@when("an admin retires the rule")
def _(context):
    identifier = the_rule(context)
    rule = context.learned_store.read(TENANT).rules[identifier]
    saved = learned_rule_guidelines.remove(context.writing_guidelines, rule, actor="ryan", reason="Retired a learned rule")
    context.learned_store.decide(TENANT, "ryan", identifier, learned_rules.RETIRED, reason="No longer wanted", guideline_version=saved["reference"]["versionNumber"])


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
    assert drafter_reads(context, "x") == []


@then("a draft for X reads that rule")
def _(context):
    assert drafter_reads(context, "x") == [WORDS]


@then("a draft for LinkedIn reads no learned rules")
def _(context):
    assert drafter_reads(context, "linkedin") == []


@then("the proposal is refused because no new Delivery shows it")
def _(context):
    assert context.refusal is not None and "no new Delivery" in context.refusal.message


@then("the proposal is refused because a learned rule is never a check")
def _(context):
    assert context.refusal is not None and "never as a check" in context.refusal.message


def edit_example(number, reason):
    return Example(delivery=f"delivery-{number}", scope="channel", before=f"A look at thing {number}.", after=f"Thing {number} changed.", reason=reason)


@given("a person changed one X post and gave no reason")
def _(context):
    context.edits, context.approved = [edit_example(1, None)], []


@given("a person changed two X posts the same way")
def _(context):
    context.edits, context.approved = [edit_example(1, None), edit_example(2, None)], []


@given("{count:d} approved posts were sent unchanged")
def _(context, count):
    context.approved = [rule_learner.ApprovedPost(f"sent-{number}", f"Post {number}") for number in range(1, count + 1)]


@given('the model proposes "{guidance}" from both edits and says it would have changed {count:d} approved post')
@given('the model proposes "{guidance}" from both edits and says it would have changed {count:d} approved posts')
def _(context, guidance, count):
    context.model_asked = []

    def model(system, user, schema):
        context.model_asked.append(user)
        if schema["name"] == "learned_rule_test":
            return {"would_change": list(range(1, count + 1))}
        return {"rules": [{"guidance": guidance, "edits": [1, 2]}]}

    context.model = model


@when("the learner runs")
def _(context):
    if not hasattr(context, "model"):
        context.model_asked = []
        context.model = lambda system, user, schema: context.model_asked.append(user) or {"rules": []}
    context.learned = rule_learner.learn(context.learned_store, TENANT, channel="x", kind="story_published", edits=context.edits, approved=context.approved, llm=context.model, by="learner")


@then("the learner proposed {count:d} rules and asked the model nothing")
def _(context, count):
    assert len(context.learned.proposed) == count and context.model_asked == []


@then("the learner proposed {count:d} rules")
def _(context, count):
    assert len(context.learned.proposed) == count, context.learned


@then("the proposed rule names {evidence:d} edits for it and {against:d} approved post against it")
def _(context, evidence, against):
    rule = the_rule_state(context, learned_rules.PROPOSED)
    assert len(rule["evidence"]) == evidence and len(rule["against"]) == against, rule


@then("the learner proposed 0 rules and left it out because {count:d} approved posts argue against it")
def _(context, count):
    assert context.learned.proposed == [] and f"{count} approved posts argue against it" in context.learned.skipped[0]["why"], context.learned


def the_rule_state(context, state):
    return context.learned_store.read(TENANT).in_state(state)[0]


@then("the writing guidelines have {count:d} versions")
def _(context, count):
    assert [entry["versionNumber"] for entry in context.writing_guidelines.history("writing")][0] == count
