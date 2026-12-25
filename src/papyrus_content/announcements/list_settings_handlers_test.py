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
         "workingDocument": "delivery", "template": "roundup", "agent": "assembler", "rung": "prepare"}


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


def test_an_agent_and_an_editor_change_a_list_as_an_admin_does():
    for caller in (AGENT, Caller(kind="person", subject="ellie"), Caller(kind="agent", subject="bot", delegated_by="ryan")):
        store = local_store()
        saved = lists_update(Client(), {"list": "daily", "entry": DAILY, "reason": "x"}, caller, store).result
        assert saved["version"] == 1 and saved["changed"] is True
        assert lists_delete(Client(), {"list": "daily", "reason": "y"}, caller, store).result["version"] == 2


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


def test_the_function_asks_for_an_editor_or_an_admin_and_nothing_about_who_holds_the_role():
    policy = AgentPolicyStore(SiteStore(Bucket(), "bucket", Catalogue()))
    request = {"op": "announcements_lists_update", "list": "daily", "entry": DAILY, "reason": "x"}
    assert handle(event(request, groups=("reader",)), policy, ENVIRONMENT, "alpha")["error"] == "not_authorized"
    assert handle(event({**request, "tenantId": "beta"}), policy, ENVIRONMENT, "alpha")["error"] == "not_authorized"
    assert handle(event({**request, "entry": {**DAILY, "rule": {**DAILY["rule"], "minStars": 1}}}), policy, ENVIRONMENT, "alpha")["error"] == "below_quality_floor"
    assert ListSettingsStore(policy.site_store).read("alpha").version == 0
    assert handle(event(request, client="cli-client"), policy, ENVIRONMENT, "alpha")["ok"] is True   # a credential that is not a person's console client
    assert handle(event({**request, "reason": "again", "entry": {**DAILY, "name": "Daily again"}}, groups=("editor",)), policy, ENVIRONMENT, "alpha")["ok"] is True
    assert handle(event({**request, "reason": "agent", "actorKind": "agent", "entry": {**DAILY, "name": "Daily by an agent"}}), policy, ENVIRONMENT, "alpha")["ok"] is True
    assert ListSettingsStore(policy.site_store).read("alpha").document["lists"]["daily"]["name"] == "Daily by an agent"


def test_a_stored_list_that_still_has_the_removed_field_is_refused_until_a_save_rewrites_it():
    site_store = SiteStore(Bucket(), "bucket", Catalogue())
    site_store.save("alpha", "lists", {"schemaVersion": 1, "lists": {"daily": {**DAILY, "requireReviewedSource": True}, "weekly": {**DAILY, "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"},
                                                                                                                                "requireReviewedSource": True}}}, "ryan", note="before")
    store = ListSettingsStore(site_store)
    with pytest.raises(Exception) as refused:
        store.read("alpha")
    assert "requireReviewedSource on daily, weekly" in str(refused.value) and "lists update" in str(refused.value)
    shown = lists_show(Client(), {}, PERSON, store).result   # what a save would store, and what it leaves out
    assert shown["retired"] == {"requireReviewedSource": ["daily", "weekly"]} and all("requireReviewedSource" not in entry for entry in shown["lists"].values())
    assert lists_check(Client(), {"list": "daily", "entry": DAILY}, PERSON, store).result["retired"] == {"requireReviewedSource": ["daily", "weekly"]}
    saved = lists_update(Client(), {"list": "daily", "entry": DAILY, "reason": "Drop the removed field"}, PERSON, store).result
    assert saved["version"] == 2 and saved["changed"] is True
    assert all("requireReviewedSource" not in entry for entry in store.read("alpha").document["lists"].values())
    with pytest.raises(ImageOperationError) as again:
        lists_update(Client(), {"list": "daily", "entry": {**DAILY, "requireReviewedSource": True}, "reason": "x"}, PERSON, store)
    assert "no longer exists" in str(again.value)


def test_the_deploys_migration_takes_the_removed_field_out_once_and_changes_nothing_else():
    from papyrus_content.agent_policy.function import handle_deploy_migration
    from papyrus_content.list_cadence.store import DEPLOY_MIGRATION, remove_retired_fields

    site_store = SiteStore(Bucket(), "bucket", Catalogue())
    policy = AgentPolicyStore(site_store)
    assert remove_retired_fields(site_store, "alpha") == {"listRetired": "no lists"}
    site_store.save("alpha", "lists", {"schemaVersion": 1, "lists": {"daily": {**DAILY, "requireReviewedSource": True}}}, "ryan", note="before")
    request = {"deployMigration": DEPLOY_MIGRATION, "tenantId": "alpha"}
    first = handle_deploy_migration(request, policy, "alpha")
    assert first["ok"] and first["listRetired"] == "removed" and first["removed"] == {"requireReviewedSource": ["daily"]} and first["version"] == 2
    stored = ListSettingsStore(site_store).read("alpha")   # no longer refused
    assert {key: value for key, value in stored.document["lists"]["daily"].items() if key in DAILY} == DAILY and not stored.retired
    second = handle_deploy_migration(request, policy, "alpha")
    assert second["listRetired"] == "none" and site_store.current_version("alpha", "lists") == 2, "a clean document is not written again"
    assert handle_deploy_migration({**request, "tenantId": "beta"}, policy, "alpha")["error"] == "not_authorized"
    assert handle_deploy_migration({"deployMigration": "other"}, policy, "alpha")["error"] == "invalid_input"


def test_the_deploy_step_names_the_site_when_the_function_refuses_or_fails():
    from papyrus_content.list_cadence.store import RetiredListFieldsFailed, ensure_retired_list_fields_removed

    assert ensure_retired_list_fields_removed(lambda event: {"ok": True, "listRetired": "none"}, tenant_id="t", site="mom") == {"listRetired": "none"}
    with pytest.raises(RetiredListFieldsFailed) as refused:
        ensure_retired_list_fields_removed(lambda event: {"ok": False, "message": "not this site's"}, tenant_id="t", site="mom")
    assert "mom" in str(refused.value) and "next deploy tries again" in str(refused.value)

    def broken(event):
        raise RuntimeError("throttled")

    with pytest.raises(RetiredListFieldsFailed):
        ensure_retired_list_fields_removed(broken, tenant_id="t", site="mom")


class SectionedClient(Client):
    def __init__(self, sections):
        self.sections = sections

    def list_by_index(self, index, key, **_):
        return [{"id": name} for name in self.sections] if key == "enabled" else []


def test_a_landing_page_section_that_the_site_does_not_have_is_refused_when_the_settings_are_saved():
    store = local_store()
    entry = {**DAILY, "issueType": "issue", "archiveSection": "issues"}
    with pytest.raises(ImageOperationError, match="not a section of this site"):
        lists_update(SectionedClient(["news"]), {"list": "daily", "entry": entry, "reason": "pages"}, PERSON, store)
    with pytest.raises(ImageOperationError, match="not a section of this site"):
        lists_check(SectionedClient(["news"]), {"list": "daily", "entry": entry}, AGENT, store)
    assert store.read("alpha").version == 0
    saved = lists_update(SectionedClient(["news", "issues"]), {"list": "daily", "entry": entry, "reason": "pages"}, PERSON, store).result
    assert saved["lists"]["daily"]["archiveSection"] == "issues" and saved["lists"]["daily"]["issueType"] == "issue"
    assert lists_update(Client(), {"list": "daily", "entry": {**DAILY}, "reason": "no pages"}, PERSON, store).result["changed"] is True   # a list with no landing page never asks the site for sections


def test_a_landing_page_section_is_named_by_its_slug_though_the_site_stores_its_id_with_the_site_in_front():
    class RealIds(Client):
        def list_by_index(self, index, key, **_):
            return [{"id": "alpha#news", "slug": "news"}] if key == "enabled" else [{"id": "alpha#issues", "slug": "issues"}]

    store = local_store()
    entry = {**DAILY, "issueType": "issue", "archiveSection": "issues"}
    assert lists_check(RealIds(), {"list": "daily", "entry": entry}, AGENT, store)
    with pytest.raises(ImageOperationError, match="not a section of this site"):
        lists_check(RealIds(), {"list": "daily", "entry": {**entry, "archiveSection": "alpha#issues"}}, AGENT, store)
