"""The learner proposes rules from people's edits, tested against the posts people approved unchanged (features_backend/guidelines/learned-guidelines.feature)."""
from __future__ import annotations

from papyrus_content.agent_policy.function_test import Bucket, Catalogue
from papyrus_content.site_store import SiteStore

from . import rule_learner
from .learned_examples import Example
from .learned_rules import PROPOSED, REJECTED, LearnedRulesStore
from .rule_learner import ApprovedPost, learn

TENANT = "alpha"
OPEN_WITH_THE_VERB = "Open with the verb."


def store() -> LearnedRulesStore:
    ticks = iter(f"2026-12-24T10:{minute:02d}:00Z" for minute in range(60))
    return LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=lambda: next(ticks))


def edit(number: int, reason: str | None = None) -> Example:
    return Example(delivery=f"delivery-{number}", scope="channel", before=f"A look at thing {number}.", after=f"Thing {number} changed.", reason=reason)


class Model:
    """A stand-in model that returns what it is told to and records what it was asked."""

    def __init__(self, rules, would_change=()):
        self.rules, self.would_change, self.asked = rules, list(would_change), []

    def __call__(self, system, user, options):
        self.asked.append(user)
        if options["name"] == "learned_rule_test":
            return {"would_change": self.would_change}
        return {"rules": self.rules}


def run(model, edits, approved=(), rules=None):
    rules = rules or store()
    return rules, learn(rules, TENANT, channel="x", kind="story_published", edits=edits, approved=list(approved), llm=model, by="learner")


def test_one_edit_with_no_stated_reason_proposes_no_rule_and_asks_the_model_nothing():
    model = Model([{"guidance": OPEN_WITH_THE_VERB, "edits": [1]}])
    rules, learned = run(model, [edit(1)])
    assert learned.proposed == [] and model.asked == [] and rules.read(TENANT).rules == {}
    assert "no stated reason" in learned.skipped[0]["why"]


def test_one_edit_with_a_stated_reason_proposes_a_rule_that_carries_it_as_evidence():
    rules, learned = run(Model([{"guidance": OPEN_WITH_THE_VERB, "edits": [1]}]), [edit(1, "Open with the verb")])
    [only] = rules.read(TENANT).in_state(PROPOSED)
    assert learned.proposed == [only["id"]] and only["evidence"] == ["delivery-1"] and only["against"] == [] and only["severity"] == "guidance"


def test_two_edits_that_agree_propose_a_rule_and_the_approved_posts_it_would_change_are_shown_against_it():
    approved = [ApprovedPost(f"sent-{number}", f"Post {number}") for number in range(1, 4)]
    rules, learned = run(Model([{"guidance": OPEN_WITH_THE_VERB, "edits": [1, 2]}], would_change=[2]), [edit(1), edit(2)], approved)
    [only] = rules.read(TENANT).in_state(PROPOSED)
    assert only["evidence"] == ["delivery-1", "delivery-2"] and only["against"] == ["sent-2"] and "1 approved post" in only["reason"]
    assert learned.skipped == []


def test_a_rule_that_more_approved_posts_argue_against_than_edits_support_is_not_proposed():
    approved = [ApprovedPost(f"sent-{number}", f"Post {number}") for number in range(1, 4)]
    rules, learned = run(Model([{"guidance": OPEN_WITH_THE_VERB, "edits": [1, 2]}], would_change=[1, 2, 3]), [edit(1), edit(2)], approved)
    assert learned.proposed == [] and rules.read(TENANT).rules == {} and "3 approved posts argue against it and 2 edits support it" in learned.skipped[0]["why"]


def test_a_rule_naming_no_real_edit_or_resting_on_one_unexplained_edit_is_not_proposed():
    rules, learned = run(Model([{"guidance": "Be brief.", "edits": [9]}, {"guidance": OPEN_WITH_THE_VERB, "edits": [1]}]), [edit(1), edit(2)])
    assert learned.proposed == [] and [item["why"] for item in learned.skipped] == ["the rule names no edit it comes from", "it comes from one edit with no stated reason"]


def test_a_rejected_rule_is_not_proposed_again_by_the_learner_without_a_new_edit():
    rules, first = run(Model([{"guidance": OPEN_WITH_THE_VERB, "edits": [1, 2]}]), [edit(1), edit(2)])
    rules.decide(TENANT, "ryan", first.proposed[0], REJECTED, reason="Too narrow")
    _, again = run(Model([{"guidance": OPEN_WITH_THE_VERB, "edits": [1, 2]}]), [edit(1), edit(2)], rules=rules)
    assert again.proposed == [] and "no new Delivery" in again.skipped[0]["why"]
    _, newer = run(Model([{"guidance": OPEN_WITH_THE_VERB, "edits": [1, 2, 3]}]), [edit(1), edit(2), edit(3)], rules=rules)
    assert newer.proposed == first.proposed


def test_the_learner_reads_at_most_the_most_recent_edits_and_proposes_at_most_a_few_rules():
    many = [{"guidance": f"Rule {number}.", "edits": [1, 2]} for number in range(10)]
    rules, learned = run(Model(many), [edit(number) for number in range(1, rule_learner.MAXIMUM_EDITS_READ + 6)])
    assert len(learned.proposed) == rule_learner.MAXIMUM_RULES_PER_RUN


class FakeDeliveries:
    def __init__(self, rows, texts):
        self.rows, self.texts, self.read = rows, texts, 0

    def for_account(self, channel, account_id):
        for row in self.rows:
            self.read += 1
            yield row

    def sent_text(self, row):
        return self.texts.get(row["id"])


def sent(identifier, owner):
    return {"id": identifier, "state": "sent", "attempts": [{"outcome": "sent", "version": 1}], "versions": [{"number": 1, "blocks": [{"owner": owner}]}]}


def test_the_approved_posts_are_the_sent_ones_no_person_changed_newest_first_and_reading_stops_at_the_limit():
    rows = [sent("a", "machine"), sent("b", "human"), {"id": "c", "state": "blocked"}, sent("d", "machine"), sent("e", "machine")]
    deliveries = FakeDeliveries(rows, {"a": "Post a", "b": "Post b", "d": "Post d", "e": "Post e"})
    found = rule_learner.approved_unchanged(deliveries, channel="x", account_id="mom", limit=2)
    assert [(post.delivery, post.text) for post in found] == [("a", "Post a"), ("d", "Post d")] and deliveries.read == 4
