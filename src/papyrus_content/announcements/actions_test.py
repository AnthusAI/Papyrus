import json
from pathlib import Path

import pytest

from papyrus_content.announcements import actions
from papyrus_content.appsync_event import (
    NO_OPERATION_MESSAGE,
    amplify_function_event,
    user_pool_identity,
)

OPERATIONS = sorted(actions.READS | actions.CHANGES)
# What the page's nine calls become on the way to the Lambda; scripts/test-announcements.ts checks the page sends exactly these.
PAGE_REQUESTS = json.loads((Path(__file__).resolve().parents[3] / "features_backend" / "fixtures" / "announcements-page-requests.json").read_text())


COMMAND_LINE_ONLY = {"announcementsXSpend"}


@pytest.fixture
def ran(monkeypatch):
    calls = []
    monkeypatch.setattr(actions, "handle", lambda operation, payload, groups, actor, accounts, settings, ledger=None, **_: calls.append((operation, payload, groups, actor)) or {"ok": True})
    return calls


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("encoded", [True, False], ids=["input as JSON text", "input as a JSON object"])
def test_every_operation_reaches_handle_from_the_event_amplify_sends(ran, operation, encoded):
    payload = {"paused": True}
    type_name = "Query" if operation in actions.READS else "Mutation"
    event = amplify_function_event(type_name, operation, {"input": json.dumps(payload) if encoded else payload}, user_pool_identity("ryan", ["admin"], "ryan@example.test"))
    assert actions.handle_event(event, accounts=None, settings=None) == {"ok": True}
    assert ran == [(operation, payload, ["admin"], "ryan@example.test")]


def test_a_request_with_no_field_says_it_carried_no_operation(ran):
    event = amplify_function_event("Query", "announcementsSettings", {"input": "{}"}, user_pool_identity("ryan", ["admin"]))
    del event["fieldName"]
    assert actions.handle_event(event, accounts=None, settings=None) == {"ok": False, "error": "no_operation", "message": NO_OPERATION_MESSAGE}
    assert ran == []


@pytest.mark.parametrize("raw", ["[1]", "not json", 7])
def test_an_input_that_is_not_a_json_object_is_refused(ran, raw):
    event = amplify_function_event("Mutation", "announcementsPause", {"input": raw}, user_pool_identity("ryan", ["admin"]))
    assert actions.handle_event(event, accounts=None, settings=None)["error"] == "invalid_input"
    assert ran == []


def test_the_requests_the_page_sends_each_run_the_operation_they_name(ran):
    answers = [actions.handle_event(event, accounts=None, settings=None) for event in PAGE_REQUESTS]
    assert answers == [{"ok": True}] * len(PAGE_REQUESTS)
    assert [operation for operation, *_ in ran] == [event["fieldName"] for event in PAGE_REQUESTS]
    assert sorted(operation for operation, *_ in ran) == [name for name in OPERATIONS if name not in COMMAND_LINE_ONLY]   # the page never asks the ledger: the command line does
    assert [payload for _, payload, *_ in ran] == [json.loads(event["arguments"]["input"]) for event in PAGE_REQUESTS]


class SettingsInMode:
    def __init__(self, mode):
        self.mode, self.saved = mode, []

    def read(self):
        return {"mode": self.mode}

    def save(self, proposed, connection_status, **_):
        self.saved.append(proposed)
        return proposed


class ConnectedAccounts:
    def __init__(self, scopes=()):
        self.scopes = list(scopes)

    def status(self):
        return {"connection": "connected", "scopes": self.scopes}


def save_event(mode, claims):
    event = amplify_function_event("Mutation", "announcementsSaveSettings", {"input": json.dumps({"settings": {"mode": mode}})}, user_pool_identity("ryan", ["admin"], "ryan@example.test"))
    event["identity"]["claims"].update(claims)
    return event


def test_a_credential_issued_to_the_command_line_client_turns_announcements_on_as_the_console_does(monkeypatch):
    monkeypatch.setenv(actions.PERSON_CLIENT_IDS_VARIABLE, "console-client")
    settings = SettingsInMode("dry_run")
    answer = actions.handle_event(save_event("on", {"aud": "cli-client"}), ConnectedAccounts(), settings)
    assert answer["ok"] is True and len(settings.saved) == 1


def test_a_credential_issued_to_the_console_client_can_turn_announcements_on(monkeypatch):
    monkeypatch.setenv(actions.PERSON_CLIENT_IDS_VARIABLE, "console-client")
    settings = SettingsInMode("dry_run")
    for claims in ({"aud": "console-client"}, {"client_id": "console-client"}):
        assert actions.handle_event(save_event("on", claims), ConnectedAccounts(), settings)["ok"] is True
    assert len(settings.saved) == 2


def test_with_no_client_configured_an_admin_still_turns_announcements_on(monkeypatch):
    monkeypatch.delenv(actions.PERSON_CLIENT_IDS_VARIABLE, raising=False)
    answer = actions.handle_event(save_event("on", {"aud": "console-client"}), ConnectedAccounts(), SettingsInMode("off"))
    assert answer["ok"] is True


def test_any_credential_may_still_save_other_modes_and_leave_on_alone(monkeypatch):
    monkeypatch.setenv(actions.PERSON_CLIENT_IDS_VARIABLE, "console-client")
    agent_claims = {"aud": "cli-client"}
    assert actions.handle_event(save_event("dry_run", agent_claims), ConnectedAccounts(), SettingsInMode("off"))["ok"] is True
    assert actions.handle_event(save_event("off", agent_claims), ConnectedAccounts(), SettingsInMode("on"))["ok"] is True
    assert actions.handle_event(save_event("on", agent_claims), ConnectedAccounts(), SettingsInMode("on"))["ok"] is True


def test_the_spend_query_reads_the_ledger_and_says_when_there_is_none():
    from datetime import date

    class Ledger:
        def spent(self, account_id, start):
            assert (account_id, start) == ("mom", date(2026, 11, 1))
            return "0.4"

    from types import SimpleNamespace

    accounts = SimpleNamespace(status=lambda: {})
    ask = {"accountId": "mom", "cycleStart": "2026-11-01"}
    assert actions.handle("announcementsXSpend", ask, ["editor"], "ed", accounts, None, lambda: Ledger()) == {"ok": True, "spent": "0.4"}
    refused = actions.handle("announcementsXSpend", ask, ["editor"], "ed", accounts, None, None)
    assert refused["ok"] is False and refused["error"] == "not_configured"
    assert actions.handle("announcementsXSpend", ask, [], "nobody", accounts, None, lambda: Ledger())["error"] == "forbidden"


RUNNER_IDENTITY = {"userArn": "arn:aws:sts::712236451410:assumed-role/papyrus-procedure-runner/runner", "accountId": "712236451410"}


def runner_event(field):
    return amplify_function_event("Mutation" if field in actions.CHANGES else "Query", field, {"input": json.dumps({"paused": True} if field == "announcementsPause" else {})}, dict(RUNNER_IDENTITY))


def test_a_role_of_the_functions_own_account_reads_the_settings():
    answer = actions.handle_event(runner_event("announcementsSettings"), ConnectedAccounts(), SettingsInMode("on"), account_id="712236451410")
    assert answer["ok"] is True


def test_a_role_of_the_functions_own_account_changes_nothing():
    answer = actions.handle_event(runner_event("announcementsPause"), ConnectedAccounts(), SettingsInMode("on"), account_id="712236451410")
    assert answer == {"ok": False, "error": "forbidden", "message": "Your role cannot do this."}


def test_a_role_of_another_account_reads_nothing():
    answer = actions.handle_event(runner_event("announcementsSettings"), ConnectedAccounts(), SettingsInMode("on"), account_id="111111111111")
    assert answer["error"] == "forbidden"


def test_native_cover_cannot_be_enabled_without_media_permission_and_existing_scope_grant_is_unchanged(monkeypatch):
    monkeypatch.setattr(actions, "native_image_upload_supported", lambda: True)
    settings = SettingsInMode("off")
    accounts = ConnectedAccounts(["tweet.write", "tweet.read"])
    event = amplify_function_event("Mutation", "announcementsSaveSettings",
        {"input": json.dumps({"settings": {"mode": "off", "requireNativeImage": True, "prices": {"mediaUpload": 0.01}}})},
        user_pool_identity("ryan", ["admin"], "ryan@example.test"))
    answer = actions.handle_event(event, accounts, settings)
    assert answer["error"] == "media_scope_needed"
    assert settings.saved == []
    assert accounts.scopes == ["tweet.write", "tweet.read"]


def test_native_cover_can_be_saved_only_after_the_media_permission_is_in_the_existing_connection(monkeypatch):
    monkeypatch.setattr(actions, "native_image_upload_supported", lambda: True)
    settings = SettingsInMode("off")
    accounts = ConnectedAccounts(["tweet.write", "tweet.read", "media.write"])
    event = amplify_function_event("Mutation", "announcementsSaveSettings",
        {"input": json.dumps({"settings": {"mode": "off", "requireNativeImage": True, "prices": {"mediaUpload": 0.01}}})},
        user_pool_identity("ryan", ["admin"], "ryan@example.test"))
    answer = actions.handle_event(event, accounts, settings)
    assert answer["ok"] is True and len(settings.saved) == 1


def test_native_cover_accepts_the_media_scope_as_well_as_the_legacy_one(monkeypatch):
    monkeypatch.setattr(actions, "native_image_upload_supported", lambda: True)
    for scope in ("media", "media.write"):
        settings = SettingsInMode("off")
        event = amplify_function_event("Mutation", "announcementsSaveSettings",
            {"input": json.dumps({"settings": {"mode": "off", "requireNativeImage": True, "prices": {"mediaUpload": 0.01}}})},
            user_pool_identity("ryan", ["admin"], "ryan@example.test"))
        assert actions.handle_event(event, ConnectedAccounts(["tweet.write", scope]), settings)["ok"] is True


def test_native_cover_cannot_be_enabled_before_caducus_support_is_installed(monkeypatch):
    monkeypatch.setattr(actions, "native_image_upload_supported", lambda: False)
    settings = SettingsInMode("off")
    accounts = ConnectedAccounts(["tweet.write", "tweet.read", "media.write"])
    event = amplify_function_event("Mutation", "announcementsSaveSettings",
        {"input": json.dumps({"settings": {"mode": "off", "requireNativeImage": True, "prices": {"mediaUpload": 0.01}}})},
        user_pool_identity("ryan", ["admin"], "ryan@example.test"))
    answer = actions.handle_event(event, accounts, settings)
    assert answer["error"] == "native_image_unsupported"
    assert settings.saved == []
