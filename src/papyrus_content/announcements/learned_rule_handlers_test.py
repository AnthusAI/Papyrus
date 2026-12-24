"""The learned rule operations: the same store locally and on the signed-in lane, where only an admin changes anything (PPY-a7174b)."""
from __future__ import annotations

import json

import pytest

from papyrus_content.agent_policy import AgentPolicyStore
from papyrus_content.agent_policy.function import handle
from papyrus_content.agent_policy.function_test import ENVIRONMENT, Bucket, Catalogue, event
from papyrus_content.images.handlers import Caller, ImageOperationError
from papyrus_content.site_store import SiteStore

from . import learned_rule_handlers as handlers
from papyrus_content.guidelines import GuidelineStore, resolve_guidelines
from papyrus_content.guidelines.fakes import FakeBackend, FakeFiles
from papyrus_content.guidelines.guidelines_test import SITE

from .learned_rules import LearnedRulesStore, RemoteLearnedRulesStore

ADMIN = Caller(kind="person", subject="ryan", is_admin=True)
PROPOSAL = {"channel": "x", "kind": "story_published", "guidance": "Open with what changed.", "reason": "Two people made the same change", "evidence": ["delivery-1", "delivery-2"]}


class Client:
    tenant_id = "alpha"


@pytest.fixture(autouse=True)
def publication(monkeypatch):
    monkeypatch.setattr("papyrus_content.editorial_context.hosted_publication", lambda client: {"key": "alpha"})


def guidelines():
    backend = FakeBackend()
    store = GuidelineStore(backend, FakeFiles(backend))
    store.save("writing", SITE, expected_current_version_id="none", actor="Ada", reason="First", now="2026-11-10T10:00:00Z")
    return store


def drafter_reads(store):
    return resolve_guidelines(store, "writing", None, channel="x")["document"].get("guidelineFiles") or []


def clock():
    ticks = iter(f"2026-12-24T08:{minute:02d}:00Z" for minute in range(60))
    return lambda: next(ticks)


def test_accepting_writes_the_rule_into_the_guidelines_and_retiring_takes_it_out_again():
    store, writing = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock()), guidelines()
    proposed = handlers.learned_rules_propose(Client(), PROPOSAL, ADMIN, store).result
    identifier = proposed["rules"][0]["id"]
    assert proposed["accepted"] == 0 and proposed["rules"][0]["severity"] == "guidance"
    assert drafter_reads(writing) == [] and handlers.learned_rules_show(Client(), {"state": "accepted"}, ADMIN, store).result["rules"] == []
    handlers.learned_rules_show(Client(), {"state": "proposed", "rule": identifier}, ADMIN, store)
    accepted = handlers._decision("accepted")(Client(), {"rule": identifier, "reason": "Matches how we write"}, ADMIN, store, guidelines=writing).result
    assert accepted["accepted"] == 1 and accepted["rules"][0]["history"][-1]["guidelineVersion"] == 2
    [rule] = drafter_reads(writing)
    assert rule["body"] == "Open with what changed." and rule["scope"] == "channel/x" and rule["severity"] == "guidance"
    assert [rule["name"] for rule in resolve_guidelines(writing, "writing", None, channel="linkedin")["document"].get("guidelineFiles") or []] == []
    retired = handlers._decision("retired")(Client(), {"rule": identifier, "reason": "No longer wanted"}, ADMIN, store, guidelines=writing).result
    assert retired["accepted"] == 0 and retired["rules"][0]["history"][-1]["guidelineVersion"] == 3 and drafter_reads(writing) == []


def test_a_rule_accepted_with_no_writing_guidelines_is_refused_and_stays_proposed():
    backend = FakeBackend()
    store = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock())
    identifier = handlers.learned_rules_propose(Client(), PROPOSAL, ADMIN, store).result["rules"][0]["id"]
    with pytest.raises(ImageOperationError, match="no writing guidelines"):
        handlers._decision("accepted")(Client(), {"rule": identifier, "reason": "x"}, ADMIN, store, guidelines=GuidelineStore(backend, FakeFiles(backend)))
    assert store.read("alpha").rules[identifier]["state"] == "proposed"


def test_a_rule_that_is_not_there_or_is_in_the_wrong_state_is_refused_in_words():
    store = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock())
    with pytest.raises(ImageOperationError) as missing:
        handlers._decision("accepted")(Client(), {"rule": "rule-none", "reason": "x"}, ADMIN, store, guidelines=guidelines())
    assert missing.value.code == "not_found"
    identifier = handlers.learned_rules_propose(Client(), PROPOSAL, ADMIN, store).result["rules"][0]["id"]
    with pytest.raises(ImageOperationError) as wrong:
        handlers._decision("retired")(Client(), {"rule": identifier, "reason": "x"}, ADMIN, store, guidelines=guidelines())
    assert wrong.value.code == "constraint_conflict"


def test_on_the_signed_in_lane_only_an_admin_changes_the_rules():
    policy = AgentPolicyStore(SiteStore(Bucket(), "bucket", Catalogue()))

    def send(request):
        return handle({"identity": event({})["identity"], "arguments": {"input": json.dumps(request)}}, policy, ENVIRONMENT, "alpha")

    remote = RemoteLearnedRulesStore(policy.site_store, send, now=clock())
    writing = guidelines()
    identifier = handlers.learned_rules_propose(Client(), PROPOSAL, ADMIN, remote).result["rules"][0]["id"]
    request = {"op": "announcements_learned_rules_accept", "rule": identifier, "reason": "x"}
    assert handle(event(request, groups=("editor",)), policy, ENVIRONMENT, "alpha")["error"] == "not_authorized"
    assert handle(event({**request, "tenantId": "beta"}), policy, ENVIRONMENT, "alpha")["error"] == "not_authorized"
    assert drafter_reads(writing) == []
    handlers._decision("accepted")(Client(), {"rule": identifier, "reason": "Matches how we write"}, ADMIN, remote, guidelines=writing)
    assert len(drafter_reads(writing)) == 1 and LearnedRulesStore(policy.site_store, now=clock()).read("alpha").rules[identifier]["state"] == "accepted"


def test_the_learner_operation_proposes_from_recorded_edits_and_says_what_it_left_out(monkeypatch):
    from .learned_examples import Example
    from .rule_learner import ApprovedPost

    edits = [Example(delivery="delivery-1", scope="channel", before="A look at one.", after="One changed.", reason="Open with the verb"),
             Example(delivery="delivery-2", scope="channel", before="A look at two.", after="Two changed.", reason=None)]
    monkeypatch.setattr("papyrus_content.announcements.learned_examples.load", lambda deliveries, **kwargs: type("Read", (), {"examples": edits})())
    monkeypatch.setattr("papyrus_content.announcements.rule_learner.approved_unchanged", lambda deliveries, **kwargs: [ApprovedPost("sent-1", "Post one")])

    def llm(system, user, schema):
        return {"would_change": []} if schema["name"] == "learned_rule_test" else {"rules": [{"guidance": "Open with the verb.", "edits": [1, 2]}, {"guidance": "Be brief.", "edits": [7]}]}

    store = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock())
    answer = handlers.learned_rules_learn(Client(), {"channel": "x"}, ADMIN, store, llm=llm, deliveries=object(), account_id="mom").result
    assert len(answer["proposed"]) == 1 and answer["editsRead"] == 2 and answer["approvedPostsTested"] == 1 and answer["skipped"][0]["why"] == "the rule names no edit it comes from"
    assert [rule["state"] for rule in store.read("alpha").rules.values()] == ["proposed"] and store.read("alpha").in_state("accepted") == []
    with pytest.raises(ImageOperationError, match="only x"):
        handlers.learned_rules_learn(Client(), {"channel": "email"}, ADMIN, store, llm=llm, deliveries=object(), account_id="mom")
