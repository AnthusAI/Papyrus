import json
from types import SimpleNamespace

import pytest

from papyrus_content.agent_definitions import cli
from papyrus_content.agent_policy import AgentPolicyStore
from papyrus_content.agent_policy.remote import RemoteAgentPolicyStore
from papyrus_content.list_cadence.store import ListSettingsStore, RemoteListSettingsStore


class ClientThatRecordsWhatItSends:
    person_session = True

    def __init__(self):
        self.sent = []

    def graphql(self, query, variables):
        self.sent.append(variables["input"])
        return {"agentPolicyChange": '{"ok": true, "version": 1, "document": {"lists": {}}}'}


@pytest.fixture(autouse=True)
def site_store_that_cannot_write(monkeypatch):
    monkeypatch.setattr(cli, "_site_store_for", lambda client: SimpleNamespace(write_is_denied=True))


def on_the_function_lane_of_the_hosted_tools(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")


def test_the_hosted_tools_send_list_changes_to_the_policy_function_instead_of_writing_them(monkeypatch):
    on_the_function_lane_of_the_hosted_tools(monkeypatch)
    client = ClientThatRecordsWhatItSends()
    store = cli.list_settings_store_for_site(client)
    assert isinstance(store, RemoteListSettingsStore)


def test_the_hosted_tools_send_agent_policy_changes_to_the_policy_function_instead_of_writing_them(monkeypatch):
    on_the_function_lane_of_the_hosted_tools(monkeypatch)
    assert isinstance(cli._policy_store_for_site(ClientThatRecordsWhatItSends()), RemoteAgentPolicyStore)


def test_the_hosted_tools_send_learned_rule_changes_to_the_policy_function_instead_of_writing_them(monkeypatch):
    from papyrus_content.announcements.learned_rules import LearnedRulesStore, RemoteLearnedRulesStore

    on_the_function_lane_of_the_hosted_tools(monkeypatch)
    assert isinstance(cli.learned_rules_store_for_site(ClientThatRecordsWhatItSends()), RemoteLearnedRulesStore)
    assert type(cli.learned_rules_store_for_site(SimpleNamespace())) is LearnedRulesStore


def test_updating_and_deleting_a_list_from_the_hosted_tools_each_send_one_request_and_write_nothing(monkeypatch):
    on_the_function_lane_of_the_hosted_tools(monkeypatch)
    client = ClientThatRecordsWhatItSends()
    store = cli.list_settings_store_for_site(client)
    entry = {"name": "The daily", "cadence": "daily", "rule": {"sections": [], "types": ["article", "post"], "tags": [], "minStars": 3}, "sendAt": {"time": "07:00"}, "timeZone": "America/New_York",
             "emptyPeriod": "nothing", "workingDocument": "delivery", "issueType": "newsletter_issue", "archiveSection": "issues", "template": "roundup", "agent": "assembler", "rung": "publish_soft"}
    store.set_list("tenant", None, "daily", entry, reason="why")
    store.remove_list("tenant", None, "daily", reason="why")
    assert [json.loads(each)["op"] for each in client.sent] == ["announcements_lists_update", "announcements_lists_delete"]


def test_a_process_that_holds_no_person_and_runs_as_its_own_role_still_writes_directly(monkeypatch):
    on_the_function_lane_of_the_hosted_tools(monkeypatch)
    client = SimpleNamespace()
    assert type(cli.list_settings_store_for_site(client)) is ListSettingsStore
    assert type(cli._policy_store_for_site(client)) is AgentPolicyStore


def test_the_signed_in_command_line_still_sends_changes_to_the_policy_function(monkeypatch):
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    client = SimpleNamespace()
    assert isinstance(cli.list_settings_store_for_site(client), RemoteListSettingsStore)
    assert isinstance(cli._policy_store_for_site(client), RemoteAgentPolicyStore)
