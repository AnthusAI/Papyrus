"""features_backend/guidelines/learned-contradiction.feature: later edits against an accepted rule propose narrowing it. The world is the one of ``learned_guidelines_steps``."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements import delivery_text as dt  # noqa: E402
from papyrus_content.announcements import learned_rule_guidelines, learned_rules, rule_learner  # noqa: E402
from papyrus_content.guidelines import resolve_guidelines  # noqa: E402

TENANT = "alpha"
AFTER_ACCEPT = "2999-01-01T00:00:00Z"
ORIGINAL = "Open with what changed, not with the company's name."


class EditedDeliveries:
    def __init__(self):
        self.rows, self.texts = [], {}
        self.client = type("Client", (), {"iterate_newest_first": lambda _, index, key: iter([])})()
        self.files = type("Files", (), {"get": lambda _, identifier, name: self.texts.get((identifier, name))})()

    def for_account(self, channel, account_id):
        yield from sorted(self.rows, key=lambda row: row["createdAt"], reverse=True)


def drafter_reads(context, channel):
    return [rule["body"] for rule in resolve_guidelines(context.writing_guidelines, "writing", None, channel=channel)["document"].get("guidelineFiles") or []]


def edited_draft(context, count):
    context.account = getattr(context, "account", None) or EditedDeliveries()
    version = int(context.writing_guidelines.read("writing")["reference"]["versionNumber"])
    for _ in range(count):
        identifier = f"edited-{len(context.account.rows) + 1}"
        context.account.rows.append({"id": identifier, "createdAt": AFTER_ACCEPT, "state": "sent", "attempts": [{"outcome": "sent", "version": 2}],
                                     "versions": [{"number": 1, "owner": "machine", "blocks": [{"owner": "machine"}]}, {"number": 2, "owner": "human", "blocks": [{"owner": "human"}]}],
                                     "checks": [{"name": "inputs", "guidelineLayers": [{"scope": "publication", "versionNumber": version}], "examples": []}]})
        context.account.texts[(identifier, dt.version_file(1))] = "Opened with the verb."
        context.account.texts[(identifier, dt.version_file(2))] = "A look at the thing."


@given("people changed {count:d} draft written under the rule in a way that undoes it")
@given("people changed {count:d} more draft written under the rule in a way that undoes it")
@given("people changed {count:d} draft written under the rule in a way that has nothing to do with it")
def _(context, count):
    edited_draft(context, count)


def review(context, answer):
    context.reviewed = rule_learner.review(context.learned_store, TENANT, rules=context.learned_store.read(TENANT).rules, deliveries=context.account, channel="x", account_id="mom",
                                           llm=lambda system, user, schema: answer, by="learner")


@given('the learner reviews the accepted rules and says to narrow it to "{words}"')
@when('the learner reviews the accepted rules and says to narrow it to "{words}"')
def _(context, words):
    review(context, {"action": "narrow", "narrowed": words, "contradicting": list(range(1, len(context.account.rows) + 1))})


@when("the learner reviews the accepted rules and finds no contradiction")
def _(context):
    review(context, {"action": "none", "narrowed": "", "contradicting": []})


def proposals(context):
    return [rule for rule in context.learned_store.read(TENANT).rules.values() if rule.get("targets")]


@when("an admin accepts the proposal to narrow the rule")
def _(context):
    [proposal] = proposals(context)
    rules = context.learned_store.read(TENANT).rules
    saved = learned_rule_guidelines.replace(context.writing_guidelines, rules[proposal["targets"]], proposal, actor="ryan", reason="Narrowed a learned rule")
    version = saved["reference"]["versionNumber"]
    context.learned_store.decide(TENANT, "ryan", proposal["id"], learned_rules.ACCEPTED, reason="Narrower is right", guideline_version=version)
    context.learned_store.decide(TENANT, "ryan", proposal["targets"], learned_rules.RETIRED, reason="Narrowed", guideline_version=version)


@then("there is {count:d} proposal to narrow the rule, resting on {edits:d} edit")
@then("there is {count:d} proposal to narrow the rule, resting on {edits:d} edits")
def _(context, count, edits):
    found = proposals(context)
    assert len(found) == count and len(found[0]["evidence"]) == edits and found[0]["change"] == "narrow" and found[0]["state"] == "proposed", found


@then("there are {count:d} proposals to change the rule")
def _(context, count):
    assert len(proposals(context)) == count


@then("a draft for X still reads the original rule")
def _(context):
    assert drafter_reads(context, "x") == [ORIGINAL]


@then('a draft for X reads "{words}" and not the original rule')
def _(context, words):
    assert drafter_reads(context, "x") == [words]
