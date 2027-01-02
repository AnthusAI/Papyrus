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
    monkeypatch.setattr("papyrus_content.images.profile_handlers.identify_with_operator", lambda client, caller: caller)   # the callers below say whether they are admins; the token is read by the real one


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


class FakeDeliveries:
    """The account's Deliveries and the sparse example index, as the stores read them."""

    def __init__(self, rows, active_examples=()):
        self.rows, self.active_examples = rows, list(active_examples)
        self.client = type("Client", (), {"iterate_newest_first": lambda _, index, key: iter(self.active_examples if key.startswith("channel:") else [])})()
        self.files = type("Files", (), {"get": lambda _, identifier, name: "Open with the verb."})()

    def for_account(self, channel, account_id):
        yield from self.rows


def draft(identifier, created_at, *, publication_version, state="sent", human=False, examples=()):
    return {"id": identifier, "createdAt": created_at, "state": state, "attempts": [{"outcome": "sent", "version": 1}] if state == "sent" else [],
            "versions": [{"number": 1, "blocks": [{"owner": "human" if human else "machine"}]}],
            "checks": [{"name": "inputs", "guidelineLayers": [{"scope": "publication", "versionNumber": publication_version}], "examples": list(examples)}]}


def test_the_list_shows_each_example_and_accepted_rule_with_the_health_of_the_drafts_written_under_it():
    store = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock())
    writing = guidelines()
    identifier = handlers.learned_rules_propose(Client(), PROPOSAL, ADMIN, store).result["rules"][0]["id"]
    handlers._decision("accepted")(Client(), {"rule": identifier, "reason": "ok"}, ADMIN, store, guidelines=writing)
    accepted_at = store.read("alpha").rules[identifier]["history"][-1]["at"]
    later = "2026-12-24T09:30:00Z"
    assert later > accepted_at
    example = {"id": "example-1", "exampleState": "active", "exampleScope": "channel", "exampleAt": "2026-12-20T10:00:00Z",
               "history": [{"at": "2026-12-20T10:00:00Z", "by": "ellie", "state": "sent", "note": "example recorded: active for channel"}]}
    rows = [draft("d4", later, publication_version=2, state="ready"), draft("d3", later, publication_version=2, human=True, examples=["example-1"]),
            draft("d2", later, publication_version=2), draft("d1", "2026-12-21T10:00:00Z", publication_version=1, examples=["example-1"]),
            draft("old", "2026-12-01T10:00:00Z", publication_version=1)]
    answer = handlers.learned_list(Client(), {"channel": "x"}, ADMIN, store, deliveries=FakeDeliveries(rows, [example]), account_id="mom").result
    [shown_example] = answer["examples"]
    assert shown_example["by"] == "ellie" and shown_example["reason"] == "Open with the verb."
    assert shown_example["health"] == {"drafts": 2, "sentUnedited": 1, "changedByAPerson": 1, "notSent": 0}
    [shown_rule] = answer["rules"]
    assert shown_rule["id"] == identifier and shown_rule["health"] == {"drafts": 3, "sentUnedited": 1, "changedByAPerson": 1, "notSent": 1}


def test_a_retired_rule_counts_only_the_drafts_written_while_it_was_in_force():
    store = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock())
    writing = guidelines()
    identifier = handlers.learned_rules_propose(Client(), PROPOSAL, ADMIN, store).result["rules"][0]["id"]
    handlers._decision("accepted")(Client(), {"rule": identifier, "reason": "ok"}, ADMIN, store, guidelines=writing)
    handlers._decision("retired")(Client(), {"rule": identifier, "reason": "gone"}, ADMIN, store, guidelines=writing)
    later = "2026-12-24T09:30:00Z"
    rows = [draft("after", later, publication_version=3), draft("during", later, publication_version=2, human=True)]
    [shown_rule] = handlers.learned_list(Client(), {}, ADMIN, store, deliveries=FakeDeliveries(rows), account_id="mom").result["rules"]
    assert shown_rule["state"] == "retired" and shown_rule["health"] == {"drafts": 1, "sentUnedited": 0, "changedByAPerson": 1, "notSent": 0}


def test_turning_an_example_off_is_recorded_and_only_an_active_example_can_be_turned_off(monkeypatch):
    stopped = []

    class Examples:
        def __init__(self, deliveries):
            pass

        def stop(self, delivery, state, *, by, why):
            if delivery == "gone":
                from .records import RecordError

                raise RecordError("gone is not an active example")
            stopped.append((delivery, state, by, why))
            return {"id": delivery, "exampleState": state, "exampleScope": "channel"}

    monkeypatch.setattr("papyrus_content.announcements.delivery_examples.Examples", Examples)
    assert handlers.example_stop(Client(), {"delivery": "example-1", "reason": "No longer matches"}, ADMIN, deliveries=object()).result["exampleState"] == "off"
    assert stopped == [("example-1", "off", "ryan", "No longer matches")]
    with pytest.raises(ImageOperationError, match="not an active example"):
        handlers.example_stop(Client(), {"delivery": "gone", "reason": "x"}, ADMIN, deliveries=object())


class EditedDeliveries(FakeDeliveries):
    def __init__(self, rows, texts):
        super().__init__(rows)
        self.files = type("Files", (), {"get": lambda _, identifier, name: texts.get((identifier, name))})()


def edited(identifier, created_at, *, publication_version=2):
    return {**draft(identifier, created_at, publication_version=publication_version, human=True),
            "versions": [{"number": 1, "blocks": [{"owner": "machine"}], "owner": "machine"}, {"number": 2, "blocks": [{"owner": "human"}], "owner": "human"}],
            "attempts": [{"outcome": "sent", "version": 2}]}


def accepted_rule(store, writing):
    identifier = handlers.learned_rules_propose(Client(), PROPOSAL, ADMIN, store).result["rules"][0]["id"]
    handlers._decision("accepted")(Client(), {"rule": identifier, "reason": "ok"}, ADMIN, store, guidelines=writing)
    return identifier


def reviewing(store, rules, deliveries, answer):
    from .rule_learner import review

    asked = []

    def llm(system, user, schema):
        asked.append(user)
        return answer

    return review(store, "alpha", rules=rules, deliveries=deliveries, channel="x", account_id="mom", llm=llm, by="learner"), asked


def test_an_edit_that_undoes_an_accepted_rule_proposes_narrowing_it_once_and_a_later_edit_strengthens_that_proposal():
    store, writing = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock()), guidelines()
    identifier = accepted_rule(store, writing)
    later = "2999-01-01T00:00:00Z"
    from papyrus_content.announcements import delivery_text as dt

    texts = {**{(name, dt.version_file(1)): "Opened with the verb." for name in ("e1", "e2")}, **{(name, dt.version_file(2)): "A look at the thing." for name in ("e1", "e2")}}
    narrowing = {"action": "narrow", "narrowed": "Open with the verb when the Story reports an event.", "contradicting": [1]}
    reviewed, asked = reviewing(store, store.read("alpha").rules, EditedDeliveries([edited("e1", later), draft("fine", later, publication_version=2)], texts), narrowing)
    [proposal_id] = reviewed.proposed
    proposal = store.read("alpha").rules[proposal_id]
    assert proposal["targets"] == identifier and proposal["change"] == "narrow" and proposal["evidence"] == ["e1"] and proposal["state"] == "proposed" and len(asked) == 1
    assert store.read("alpha").rules[identifier]["state"] == "accepted" and len(drafter_reads(writing)) == 1
    again, _ = reviewing(store, store.read("alpha").rules, EditedDeliveries([edited("e2", later), edited("e1", later)], texts), narrowing)
    assert again.proposed == [proposal_id] and [rule for rule in store.read("alpha").rules if rule.startswith("change-")] == [proposal_id]
    assert store.read("alpha").rules[proposal_id]["evidence"] == ["e1", "e2"] and "strengthened" in store.read("alpha").rules[proposal_id]["history"][-1]["note"]


def test_accepting_a_narrowing_replaces_the_rule_in_one_guideline_version_and_retires_the_old_one():
    store, writing = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock()), guidelines()
    identifier = accepted_rule(store, writing)
    store.propose_change("alpha", "learner", target=identifier, change="narrow", guidance="Open with the verb for events.", reason="Edits undid it", evidence=["e1"])
    [proposal_id] = [name for name in store.read("alpha").rules if name.startswith("change-")]
    handlers._decision("accepted")(Client(), {"rule": proposal_id, "reason": "Narrower is right"}, ADMIN, store, guidelines=writing)
    rules = store.read("alpha").rules
    assert rules[identifier]["state"] == "retired" and rules[proposal_id]["state"] == "accepted" and rules[identifier]["history"][-1]["guidelineVersion"] == rules[proposal_id]["history"][-1]["guidelineVersion"] == 3
    assert [rule["body"] for rule in drafter_reads(writing)] == ["Open with the verb for events."]


def test_accepting_a_retirement_takes_the_rule_out_and_a_proposal_to_change_a_rule_that_is_not_accepted_is_refused():
    store, writing = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock()), guidelines()
    identifier = accepted_rule(store, writing)
    store.propose_change("alpha", "learner", target=identifier, change="retire", guidance="", reason="Edits undid it", evidence=["e1"])
    [proposal_id] = [name for name in store.read("alpha").rules if name.startswith("change-")]
    handlers._decision("accepted")(Client(), {"rule": proposal_id, "reason": "Retire it"}, ADMIN, store, guidelines=writing)
    assert store.read("alpha").rules[identifier]["state"] == "retired" and drafter_reads(writing) == []
    from .learned_rules import LearnedRuleError

    with pytest.raises(LearnedRuleError, match="only an accepted rule"):
        store.propose_change("alpha", "learner", target=identifier, change="retire", guidance="", reason="again", evidence=["e9"])
    listed = handlers.learned_list(Client(), {}, ADMIN, store, deliveries=FakeDeliveries([]), account_id="mom").result["rules"]
    assert [rule["id"] for rule in listed] == [identifier]


def test_a_rejected_change_comes_back_only_with_an_edit_not_seen_before():
    store, writing = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock()), guidelines()
    identifier = accepted_rule(store, writing)
    store.propose_change("alpha", "learner", target=identifier, change="retire", guidance="", reason="Edits undid it", evidence=["e1"])
    [proposal_id] = [name for name in store.read("alpha").rules if name.startswith("change-")]
    handlers._decision("rejected")(Client(), {"rule": proposal_id, "reason": "Keep it"}, ADMIN, store, guidelines=writing)
    from .learned_rules import LearnedRuleError

    with pytest.raises(LearnedRuleError, match="no new Delivery"):
        store.propose_change("alpha", "learner", target=identifier, change="retire", guidance="", reason="again", evidence=["e1"])
    store.propose_change("alpha", "learner", target=identifier, change="retire", guidance="", reason="again", evidence=["e2"])
    assert store.read("alpha").rules[proposal_id]["state"] == "proposed" and store.read("alpha").rules[proposal_id]["evidence"] == ["e1", "e2"]


def test_a_caller_who_is_not_an_admin_changes_nothing_in_the_guidelines_or_the_rules():
    store, writing = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock()), guidelines()
    identifier = handlers.learned_rules_propose(Client(), PROPOSAL, ADMIN, store).result["rules"][0]["id"]
    editor = Caller(kind="person", subject="ellie")
    agent = Caller(kind="agent", subject="bot")
    for caller in (editor, agent):
        for state in ("accepted", "rejected"):
            with pytest.raises(ImageOperationError) as refused:
                handlers._decision(state)(Client(), {"rule": identifier, "reason": "x"}, caller, store, guidelines=writing)
            assert refused.value.code == "not_authorized"
    assert drafter_reads(writing) == [] and store.read("alpha").rules[identifier]["state"] == "proposed" and writing.read("writing")["reference"]["versionNumber"] == 1
    handlers._decision("accepted")(Client(), {"rule": identifier, "reason": "ok"}, ADMIN, store, guidelines=writing)
    with pytest.raises(ImageOperationError) as refused:
        handlers._decision("retired")(Client(), {"rule": identifier, "reason": "x"}, editor, store, guidelines=writing)
    assert refused.value.code == "not_authorized" and len(drafter_reads(writing)) == 1


def test_a_rejection_takes_out_a_file_a_failed_accept_left_behind_and_an_accepted_narrowing_can_be_finished():
    from papyrus_content.announcements import learned_rule_guidelines

    store, writing = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock()), guidelines()
    identifier = handlers.learned_rules_propose(Client(), PROPOSAL, ADMIN, store).result["rules"][0]["id"]
    learned_rule_guidelines.put(writing, store.read("alpha").rules[identifier], actor="ryan", reason="A save whose state change then failed")
    assert len(drafter_reads(writing)) == 1
    handlers._decision("rejected")(Client(), {"rule": identifier, "reason": "No"}, ADMIN, store, guidelines=writing)
    assert drafter_reads(writing) == [] and store.read("alpha").rules[identifier]["state"] == "rejected"
    other = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock())
    old = accepted_rule(other, writing)
    other.propose_change("alpha", "learner", target=old, change="narrow", guidance="Narrower.", reason="Edits undid it", evidence=["e1"])
    [proposal_id] = [name for name in other.read("alpha").rules if name.startswith("change-")]
    real_decide = other.decide
    calls = []

    def failing_once(tenant, by, rule_id, state, **keywords):
        calls.append((rule_id, state))
        if rule_id == old and state == "retired" and calls.count((old, "retired")) == 1:
            from .learned_rules import LearnedRuleError

            raise LearnedRuleError("stale_version", "The learned rules changed while this change was being made; read them again.")
        return real_decide(tenant, by, rule_id, state, **keywords)

    other.decide = failing_once
    with pytest.raises(ImageOperationError, match="give the same command again"):
        handlers._decision("accepted")(Client(), {"rule": proposal_id, "reason": "ok"}, ADMIN, other, guidelines=writing)
    assert other.read("alpha").rules[proposal_id]["state"] == "accepted" and other.read("alpha").rules[old]["state"] == "accepted"
    handlers._decision("accepted")(Client(), {"rule": proposal_id, "reason": "ok"}, ADMIN, other, guidelines=writing)
    assert other.read("alpha").rules[old]["state"] == "retired" and [rule["body"] for rule in drafter_reads(writing)] == ["Narrower."]


def test_a_change_proposal_that_was_accepted_is_not_pulled_back_to_proposed_by_a_new_edit():
    store, writing = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock()), guidelines()
    old = accepted_rule(store, writing)
    store.propose_change("alpha", "learner", target=old, change="narrow", guidance="Narrower.", reason="Edits undid it", evidence=["e1"])
    [proposal_id] = [name for name in store.read("alpha").rules if name.startswith("change-")]
    handlers._decision("accepted")(Client(), {"rule": proposal_id, "reason": "ok"}, ADMIN, store, guidelines=writing)
    from .learned_rules import LearnedRuleError

    with pytest.raises(LearnedRuleError, match="only an accepted rule|already"):
        store.propose_change("alpha", "learner", target=old, change="narrow", guidance="Narrower still.", reason="again", evidence=["e9"])
    assert store.read("alpha").rules[proposal_id]["state"] == "accepted"


def test_the_list_and_the_learner_read_the_connected_account_from_the_connections_status_not_the_settings(monkeypatch):
    from papyrus_content.announcements import handlers as announcement_functions

    monkeypatch.setattr(announcement_functions.Functions, "status", lambda self: {"connection": "connected", "handle": "@mom_test", "accountId": "mom"})
    monkeypatch.setattr(announcement_functions.Functions, "read", lambda self: {"mode": "on"})
    assert handlers.connected_account_id(Client()) == "mom"
    store = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock())
    answer = handlers.learned_list(Client(), {"channel": "x"}, ADMIN, store, deliveries=FakeDeliveries([])).result
    assert answer["rules"] == []


def test_a_site_with_no_connected_account_is_told_so(monkeypatch):
    from papyrus_content.announcements import handlers as announcement_functions

    monkeypatch.setattr(announcement_functions.Functions, "status", lambda self: {"connection": "not_connected"})
    store = LearnedRulesStore(SiteStore(Bucket(), "bucket", Catalogue()), now=clock())
    with pytest.raises(ImageOperationError, match="no X account connected"):
        handlers.learned_list(Client(), {"channel": "x"}, ADMIN, store, deliveries=FakeDeliveries([]))
