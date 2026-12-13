"""The list settings operations on the signed-in lane (PPY-d99539): the handlers over a local store, and a change sent through the site's function."""
from __future__ import annotations

import json

import pytest

from papyrus_content.agent_policy import AgentPolicyStore
from papyrus_content.agent_policy.function import handle
from papyrus_content.agent_policy.function_test import ENVIRONMENT, Bucket, Catalogue, event
from papyrus_content.images.handlers import Caller, ImageOperationError
from papyrus_content.list_cadence.store import ListSettingsStore, RemoteListSettingsStore
from papyrus_content.site_store import SiteStore

from .list_settings_handlers import lists_check, lists_delete, lists_update, lists_show

PERSON = Caller(kind="person", subject="ryan", is_admin=True)
AGENT = Caller(kind="agent", subject="bot")
DAILY = {"name": "Daily summary", "cadence": "daily", "sendAt": {"time": "07:00"}, "timeZone": "America/New_York", "rule": {"sections": [], "types": ["article"], "tags": [], "minStars": 3},
         "requireReviewedSource": True, "workingDocument": "delivery", "template": "roundup", "agent": "assembler", "rung": "prepare"}


class Client:
    tenant_id = "alpha"


@pytest.fixture(autouse=True)
def publication(monkeypatch):
    monkeypatch.setattr("papyrus_content.announcements.list_settings_handlers.hosted_publication", lambda client: {"key": "alpha"})


def local_store():
    return ListSettingsStore(SiteStore(Bucket(), "bucket", Catalogue()))


def test_a_site_that_never_saved_lists_shows_none_at_version_zero():
    assert lists_show(Client(), {}, PERSON, local_store()).result == {"version": 0, "lists": {}}


def test_set_then_show_then_check_then_remove():
    store = local_store()
    saved = lists_update(Client(), {"list": "daily", "entry": DAILY, "reason": "The daily summary"}, PERSON, store).result
    assert saved["version"] == 1 and saved["changed"] is True and saved["lists"]["daily"]["emptyPeriod"] == "nothing"
    assert lists_show(Client(), {"list": "daily"}, AGENT, store).result["lists"]["daily"]["name"] == "Daily summary"
    answer = lists_check(Client(), {"list": "daily", "entry": {**DAILY, "sendAt": {"time": "08:00"}}}, AGENT, store).result
    assert answer["action"] == "change" and answer["changed"] == {"sendAt": {"from": {"time": "07:00"}, "to": {"time": "08:00"}}} and store.read("alpha").version == 1   # nothing was saved
    assert lists_check(Client(), {"list": "daily", "entry": DAILY}, AGENT, store).result["unchanged"] is True
    removed = lists_delete(Client(), {"list": "daily", "reason": "Not wanted"}, PERSON, store).result
    assert removed["version"] == 2 and removed["lists"] == {}


def test_a_check_of_a_new_list_says_add_and_names_every_field():
    answer = lists_check(Client(), {"list": "daily", "entry": DAILY}, AGENT, local_store()).result
    assert answer["action"] == "add" and answer["version"] == 0 and answer["changed"]["cadence"] == {"from": None, "to": "daily"}


@pytest.mark.parametrize("entry, words", [({**DAILY, "rule": {**DAILY["rule"], "minStars": 2}}, "under 3"),
                                          ({**DAILY, "workingDocument": "story", "issueType": "issue"}, "weekly")])
def test_a_check_refuses_what_a_save_refuses_and_says_why(entry, words):
    with pytest.raises(ImageOperationError) as refused:
        lists_check(Client(), {"list": "daily", "entry": entry}, AGENT, local_store())
    assert words in str(refused.value)


def test_an_agent_cannot_change_a_list_and_an_editor_is_not_authorized():
    for caller, code in ((AGENT, "blocked"), (Caller(kind="person", subject="ellie"), "not_authorized")):
        with pytest.raises(ImageOperationError) as refused:
            lists_update(Client(), {"list": "daily", "entry": DAILY, "reason": "x"}, caller, local_store())
        assert refused.value.code == code


def test_removing_a_list_that_is_not_there_is_refused():
    with pytest.raises(ImageOperationError) as refused:
        lists_delete(Client(), {"list": "nope", "reason": "x"}, PERSON, local_store())
    assert "not a list" in str(refused.value)


def test_a_change_goes_through_the_site_function_on_the_signed_in_lane():
    policy = AgentPolicyStore(SiteStore(Bucket(), "bucket", Catalogue()))

    def send(request):
        return handle({"identity": event({})["identity"], "arguments": {"input": json.dumps(request)}}, policy, ENVIRONMENT, "alpha")

    remote = RemoteListSettingsStore(policy.site_store, send)
    state = lists_update(Client(), {"list": "daily", "entry": DAILY, "reason": "The daily summary"}, PERSON, remote).result
    assert state["version"] == 1 and ListSettingsStore(policy.site_store).read("alpha").document["lists"]["daily"]["name"] == "Daily summary"
    assert lists_delete(Client(), {"list": "daily", "reason": "gone"}, PERSON, remote).result["version"] == 2


def test_the_function_refuses_a_credential_that_is_not_a_persons_and_an_agents_declaration():
    policy = AgentPolicyStore(SiteStore(Bucket(), "bucket", Catalogue()))
    request = {"op": "announcements_lists_update", "list": "daily", "entry": DAILY, "reason": "x"}
    assert handle(event(request, client="cli-client"), policy, ENVIRONMENT, "alpha")["error"] == "human_required"
    assert handle(event(request, groups=("editor",)), policy, ENVIRONMENT, "alpha")["error"] == "not_authorized"
    assert handle(event({**request, "actorKind": "agent"}), policy, ENVIRONMENT, "alpha")["error"] == "blocked"
    assert handle(event({**request, "tenantId": "beta"}), policy, ENVIRONMENT, "alpha")["error"] == "not_authorized"
    assert handle(event({**request, "entry": {**DAILY, "rule": {**DAILY["rule"], "minStars": 1}}}), policy, ENVIRONMENT, "alpha")["error"] == "below_quality_floor"
    assert ListSettingsStore(policy.site_store).read("alpha").version == 0
    assert handle(event(request), policy, ENVIRONMENT, "alpha")["ok"] is True
