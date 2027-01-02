"""The learned rules page's door: an admin lists, accepts, rejects and retires, and the rules document is changed only by the site's agent-policy function (PPY-e705a8)."""
from __future__ import annotations

import io
import json

import pytest

from papyrus_content.agent_policy import AgentPolicyStore
from papyrus_content.agent_policy.function import handle
from papyrus_content.agent_policy.function_test import ENVIRONMENT, Bucket, Catalogue
from papyrus_content.guidelines import GuidelineStore, resolve_guidelines
from papyrus_content.guidelines.fakes import FakeBackend, FakeFiles
from papyrus_content.guidelines.guidelines_test import SITE
from papyrus_content.images.handlers import Caller, ImageOperationError
from papyrus_content.site_store import SiteStore

from . import learned_door, learned_rule_handlers
from .learned_rules import LearnedRulesStore

ADMIN = Caller(kind="person", subject="ryan", is_admin=True)
EDITOR = Caller(kind="person", subject="ada", is_admin=False)
IDENTITY = {"groups": ["admin"], "claims": {"email": "ryan@example.test", "aud": "console-client"}, "username": "ryan"}
PROPOSAL = {"channel": "x", "kind": "story_published", "guidance": "Open with what changed.", "reason": "Two people made the same change", "evidence": ["delivery-1", "delivery-2"]}


class Client:
    tenant_id = "alpha"


@pytest.fixture(autouse=True)
def the_page_for_one_site(monkeypatch):
    monkeypatch.setattr("papyrus_content.editorial_context.hosted_publication", lambda client: {"key": "alpha"})
    monkeypatch.setattr("papyrus_content.images.profile_handlers.identify_with_operator", lambda client, caller: caller)


def clock():
    ticks = iter(f"2026-12-24T08:{minute:02d}:00Z" for minute in range(60))
    return lambda: next(ticks)


def writing_guidelines():
    backend = FakeBackend()
    store = GuidelineStore(backend, FakeFiles(backend))
    store.save("writing", SITE, expected_current_version_id="none", actor="Ada", reason="First", now="2026-11-10T10:00:00Z")
    return store


def drafter_reads(store):
    return resolve_guidelines(store, "writing", None, channel="x")["document"].get("guidelineFiles") or []


class TheSite:
    """The site's agent-policy function and its bucket, reached the way the door reaches them: a request with the identity the door was called with."""

    def __init__(self):
        self.policy = AgentPolicyStore(SiteStore(Bucket(), "bucket", Catalogue()))
        self.requests, self.fail_next_change = [], False

    def send(self, request):
        self.requests.append(request)
        if self.fail_next_change and request["op"].startswith("announcements_learned_rules_") and request["op"] != "announcements_learned_rules_propose":
            self.fail_next_change = False
            return {"ok": False, "error": "service_unavailable", "message": "The site's agent-policy function failed. Nothing was changed."}
        return handle({"identity": IDENTITY, "arguments": {"input": json.dumps(request)}}, self.policy, ENVIRONMENT, "alpha")

    def door(self, writing=None):
        return learned_door.handlers(Client(), files=None, environment={}, identity=IDENTITY, site_store=self.policy.site_store, send=self.send, guidelines=writing or writing_guidelines(), deliveries=object(), account_id="mom")

    def proposed_rule(self):
        store = learned_door.RemoteLearnedRulesStore(self.policy.site_store, self.send, now=clock())
        return learned_rule_handlers.learned_rules_propose(Client(), PROPOSAL, ADMIN, store).result["rules"][0]["id"]


def test_only_an_admin_sees_or_changes_what_the_drafter_learned():
    door = TheSite().door()
    for name in (*learned_door.READ_OPERATIONS, *learned_door.WRITE_OPERATIONS):
        with pytest.raises(ImageOperationError) as refused:
            door[name]({"rule": "rule-1", "reason": "x", "delivery": "d"}, EDITOR)
        assert refused.value.code == "not_authorized"


def test_an_admin_sees_every_rule_and_retiring_one_changes_the_next_draft_and_records_who():
    site, writing = TheSite(), writing_guidelines()
    door = site.door(writing)
    identifier = site.proposed_rule()
    assert [rule["state"] for rule in door["announcements_learned_rules_show"]({}, ADMIN).result["rules"]] == ["proposed"]
    door["announcements_learned_rules_accept"]({"rule": identifier, "reason": "Matches how we write"}, ADMIN)
    assert len(drafter_reads(writing)) == 1
    retired = door["announcements_learned_rules_retire"]({"rule": identifier, "reason": "No longer wanted"}, ADMIN).result
    assert drafter_reads(writing) == [] and retired["rules"][0]["state"] == "retired"
    last = retired["rules"][0]["history"][-1]
    assert last["by"] == "ryan@example.test" and last["note"] == "No longer wanted" and last["guidelineVersion"] == 3


def test_a_retry_after_the_rule_could_not_be_changed_finishes_the_retire_without_saving_the_guidelines_twice():
    site, writing = TheSite(), writing_guidelines()
    door = site.door(writing)
    identifier = site.proposed_rule()
    door["announcements_learned_rules_accept"]({"rule": identifier, "reason": "Matches"}, ADMIN)
    site.fail_next_change = True
    with pytest.raises(ImageOperationError, match="give the same command again to finish"):
        door["announcements_learned_rules_retire"]({"rule": identifier, "reason": "No longer wanted"}, ADMIN)
    assert drafter_reads(writing) == []
    versions_after_the_failure = len(writing.versions("writing"))
    finished = door["announcements_learned_rules_retire"]({"rule": identifier, "reason": "No longer wanted"}, ADMIN).result
    assert finished["rules"][0]["state"] == "retired" and len(writing.versions("writing")) == versions_after_the_failure


def test_the_door_sends_the_site_function_the_identity_it_was_called_with(monkeypatch):
    sent = {}

    class Lambda:
        def invoke(self, FunctionName, InvocationType, Payload):
            sent.update(function=FunctionName, event=json.loads(Payload))
            return {"Payload": io.BytesIO(json.dumps({"ok": True, "version": 4, "rules": {}}).encode())}

    monkeypatch.setattr("boto3.client", lambda name: Lambda())
    answer = learned_door.invoke_policy_function({learned_door.POLICY_FUNCTION_ENVIRONMENT: "agent-policy"}, IDENTITY)({"op": "announcements_learned_rules_retire", "rule": "rule-1"})
    assert answer["version"] == 4 and sent["function"] == "agent-policy" and sent["event"]["identity"] == IDENTITY
    assert json.loads(sent["event"]["arguments"]["input"]) == {"op": "announcements_learned_rules_retire", "rule": "rule-1"}


def test_a_function_that_is_not_named_answers_in_words_and_changes_nothing():
    answer = learned_door.invoke_policy_function({}, IDENTITY)({"op": "announcements_learned_rules_retire"})
    assert answer["ok"] is False and answer["error"] == "service_unavailable" and learned_door.POLICY_FUNCTION_ENVIRONMENT in answer["message"]


def test_an_editor_signed_in_to_the_site_function_directly_cannot_change_the_rules():
    site = TheSite()
    request = {"tenantId": "alpha", "op": "announcements_learned_rules_retire", "rule": "rule-1", "reason": "x"}
    event = {"identity": {**IDENTITY, "groups": ["editor"]}, "arguments": {"input": json.dumps(request)}}
    assert handle(event, site.policy, ENVIRONMENT, "alpha")["error"] == "not_authorized"
    assert LearnedRulesStore(site.policy.site_store, now=clock()).read("alpha").rules == {}
