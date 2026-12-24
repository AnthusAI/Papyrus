"""Learned rules: proposed with their evidence, no effect until an admin accepts, retired at any time (features_backend/announcements/learned-rules.feature)."""
from __future__ import annotations

import pytest

from papyrus_content.agent_policy.function_test import Bucket, Catalogue
from papyrus_content.site_store import SiteStore

from . import learned_rules
from .learned_rules import ACCEPTED, PROPOSED, REJECTED, RETIRED, LearnedRuleError, LearnedRulesStore

TENANT = "tenant-1"
CLOCK = iter(f"2026-12-24T07:{minute:02d}:00Z" for minute in range(60))


def store() -> LearnedRulesStore:
    return LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=lambda: next(CLOCK))


def propose(rules: LearnedRulesStore, **more):
    given = {"channel": "x", "kind": "story_published", "guidance": "Open with what changed, not with the company's name.", "severity": "guidance",
             "reason": "Two people made the same change", "evidence": ["delivery-1", "delivery-2"]}
    return rules.propose(TENANT, "learner", **{**given, **more})


def identifier(rules: learned_rules.Rules) -> str:
    return next(iter(rules.rules))


def test_a_proposed_rule_carries_its_evidence_and_has_no_effect_on_a_draft():
    rules = store()
    state = propose(rules)
    assert [rule["state"] for rule in state.rules.values()] == [PROPOSED]
    assert learned_rules.active(state, channel="x", kind="story_published") == []
    assert learned_rules.prompt(learned_rules.active(state, channel="x", kind="story_published")) == ""


def test_an_accepted_rule_reaches_only_the_drafts_it_names_and_a_retired_one_stops_at_once():
    rules = store()
    state = propose(rules)
    state = rules.decide(TENANT, "admin", identifier(state), ACCEPTED, reason="Matches how we write")
    assert [rule["guidance"] for rule in learned_rules.active(state, channel="x", kind="story_published")] == ["Open with what changed, not with the company's name."]
    assert learned_rules.active(state, channel="linkedin", kind="story_published") == []
    assert "Open with what changed" in learned_rules.prompt(learned_rules.active(state, channel="x", kind="story_published"))
    state = rules.decide(TENANT, "admin", identifier(state), RETIRED, reason="No longer wanted")
    assert learned_rules.active(state, channel="x", kind="story_published") == []


def test_a_rejected_rule_is_not_proposed_again_unless_a_new_delivery_shows_it():
    rules = store()
    state = propose(rules)
    rules.decide(TENANT, "admin", identifier(state), REJECTED, reason="Too narrow")
    with pytest.raises(LearnedRuleError, match="no new Delivery"):
        propose(rules, evidence=["delivery-2"])
    again = propose(rules, evidence=["delivery-2", "delivery-3"])
    only = next(iter(again.rules.values()))
    assert only["state"] == PROPOSED and only["evidence"] == ["delivery-1", "delivery-2", "delivery-3"]


def test_a_rule_is_only_guidance_or_a_warning_and_needs_evidence_and_a_reason():
    rules = store()
    with pytest.raises(LearnedRuleError, match="never as a check"):
        propose(rules, severity="error")
    with pytest.raises(LearnedRuleError, match="names the Deliveries"):
        propose(rules, evidence=[])
    with pytest.raises(LearnedRuleError, match="needs a reason"):
        propose(rules, reason=" ")


def test_only_a_proposed_rule_is_accepted_and_only_an_accepted_one_is_retired():
    rules = store()
    name = identifier(propose(rules))
    with pytest.raises(LearnedRuleError, match="only a accepted rule is retired|only a proposed rule is accepted|is proposed; only"):
        rules.decide(TENANT, "admin", name, RETIRED, reason="x")
    rules.decide(TENANT, "admin", name, ACCEPTED, reason="ok")
    with pytest.raises(LearnedRuleError, match="is accepted; only a proposed rule is accepted"):
        rules.decide(TENANT, "admin", name, ACCEPTED, reason="again")
    with pytest.raises(LearnedRuleError, match="no learned rule"):
        rules.decide(TENANT, "admin", "rule-missing", ACCEPTED, reason="x")


def test_the_same_words_are_the_same_rule_and_are_not_added_twice():
    rules = store()
    propose(rules)
    state = propose(rules, guidance="  open with what changed,   not with the company's name. ")
    assert len(state.rules) == 1
