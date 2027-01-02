"""One test copy of a roundup issue on a notifications site (PPY-e490d0): who it goes to, what it refuses, and that it renders as a real issue does."""
from __future__ import annotations

import json
from typing import Any

import pytest

from papyrus_content.notifications import ops_proxy
from papyrus_content.notifications.settings import Settings
from papyrus_content.notifications.trial_send import INACTIVE_LINK_ANCHOR, recipient_of, trial_send

THEME = {"accent": "#aa3300", "text": "#111111", "background": "#ffffff"}
POSTAL = "1 Example Way, Example City, EX 00000"
WORDS = "Two stories.\n\n[Tides](https://mom.example.test/a/tides) The sea rises.\n\n[Moons](https://mom.example.test/a/moons) The moon waxes.\n"
LIST = {"name": "The weekly", "cadence": "weekly", "timeZone": "America/New_York"}
STAFF = {"groups": ["editor"], "email": "ellie@example.test", "emailVerified": True}


class Mailer:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send(self, **mail: Any) -> str:
        self.sent.append(mail)
        return "message-1"


def settings() -> Settings:
    return Settings(site_id="mom", site_origin="https://mom.example.test", base_path="", from_name="Machines on Machines", from_address="news@mom.example.test", configuration_set="papyrus-mom",
                    theme=THEME, lists=({"id": "weekly", "name": "The weekly", "kind": "roundup", "cadence": "weekly", "timeZone": "America/New_York"},
                                        {"id": "stories", "name": "New stories", "kind": "story.published"}))


def run(mailer: Mailer, postal: str | None = POSTAL, identity: dict | None = STAFF, **given: Any) -> dict[str, Any]:
    wanted = {"issueId": "d-1", "listId": "weekly", "list": LIST, "words": WORDS, "releaseAt": "2026-12-21T12:00:00Z", **given}
    return trial_send(settings(), mailer, lambda: postal, {"action": "test_send", "input": json.dumps(wanted), "identity": identity})


def test_one_copy_goes_to_the_signed_in_accounts_own_verified_address_with_a_test_subject_and_the_sites_look():
    mailer = Mailer()
    answer = run(mailer)
    assert answer["statusCode"] == 200 and answer["body"]["sent"] is True
    (mail,) = mailer.sent
    assert mail["to_address"] == "ellie@example.test" and mail["subject"] == "[Test] The weekly from Machines on Machines, December 21"
    assert POSTAL in mail["html"] and POSTAL in mail["text"] and "Machines on Machines" in mail["html"] and "#aa3300" in mail["html"].lower()
    assert INACTIVE_LINK_ANCHOR in mail["html"] and "#unsubscribe" not in mail["html"]   # links say in their own address that they do nothing: no reader's link is made
    assert "delivery" not in mail["tags"] and mail["headers"] is None   # no delivery tag: the delivery log and SES events never see it, and no unsubscribe headers


def test_a_dry_run_checks_and_renders_and_sends_nothing():
    mailer = Mailer()
    answer = run(mailer, dryRun=True)
    assert answer["body"]["ok"] is True and answer["body"]["sent"] is False and answer["body"]["subject"].startswith("[Test] ") and mailer.sent == []


def test_showing_the_email_returns_its_exact_html_and_text_and_sends_nothing():
    mailer = Mailer()
    shown = run(mailer, showEmail=True)["body"]
    sent = run(Mailer())
    assert mailer.sent == [] and shown["sent"] is False and shown["htmlBytes"] == len(shown["html"].encode("utf-8"))
    assert POSTAL in shown["html"] and POSTAL in shown["text"] and shown["subject"].startswith("[Test] ")
    assert "html" not in run(Mailer(), dryRun=True)["body"] and sent["body"]["sent"] is True


def test_the_answer_and_the_dry_run_name_the_address_the_copy_goes_to():
    mailer = Mailer()
    sent = run(mailer)
    dry = run(mailer, dryRun=True)
    assert sent["body"]["to"] == "ellie@example.test" and dry["body"]["to"] == "ellie@example.test"
    assert sent["body"]["messageId"] == "message-1" and "messageId" not in dry["body"]


@pytest.mark.parametrize("identity,address", [
    ({"emailVerified": True, "email": "  ellie@example.test  "}, "ellie@example.test"),
    ({"emailVerified": "true", "email": "ellie@example.test"}, "ellie@example.test"),
    ({"emailVerified": False, "email": "ellie@example.test"}, None),
    ({"email": "ellie@example.test"}, None),
    ({"emailVerified": True}, None),
    ({"emailVerified": True, "email": "not an address"}, None),
    (None, None),
])
def test_the_recipient_is_the_verified_email_claim_and_nothing_else(identity, address):
    assert recipient_of(identity) == address


def test_an_address_in_the_input_is_never_used_unless_an_admin_listed_it():
    mailer = Mailer()
    run(mailer, recipient="someone@else.test", email="someone@else.test", toAddress="someone@else.test")
    refused = run(mailer, to="someone@else.test")
    assert [mail["to_address"] for mail in mailer.sent] == ["ellie@example.test"] and refused["body"]["error"] == "not_a_tester"


@pytest.mark.parametrize("identity,error", [
    ({"groups": ["reader"], "email": "ellie@example.test", "emailVerified": True}, "forbidden"),
    ({"groups": [], "email": "ellie@example.test", "emailVerified": True}, "forbidden"),
    ({"groups": ["editor"], "email": "ellie@example.test", "emailVerified": False}, "no_verified_email"),
    ({"groups": ["admin"]}, "no_verified_email"),
])
def test_it_refuses_without_staff_rights_or_a_verified_email_and_sends_nothing(identity, error):
    mailer = Mailer()
    answer = run(mailer, identity=identity)
    assert answer["body"]["ok"] is False and answer["body"]["error"] == error and mailer.sent == []


@pytest.mark.parametrize("given,error", [({"words": "Only a lead, no entries.\n"}, "no_entries"), ({"listId": "stories"}, "bad_request"),
                                         ({"listId": "unknown"}, "bad_request"), ({"list": {**LIST, "timeZone": "Nowhere/Land"}}, "bad_request"), ({"releaseAt": 5}, "bad_request")])
def test_it_refuses_an_issue_it_cannot_render_as_a_real_one(given, error):
    mailer = Mailer()
    answer = run(mailer, **given)
    assert answer["body"]["ok"] is False and answer["body"]["error"] == error and mailer.sent == []


@pytest.mark.parametrize("postal", [None, "", "  "])
def test_it_refuses_when_the_postal_address_is_missing(postal):
    mailer = Mailer()
    answer = run(mailer, postal=postal)
    assert answer["body"]["error"] == "postal_address_missing" and mailer.sent == []


def test_the_proxy_forwards_the_verified_claims_and_the_input_unchanged_and_unwraps_the_answer():
    class Lambda:
        def __init__(self):
            self.calls = []

        def invoke(self, **call):
            self.calls.append(call)
            body = json.dumps({"statusCode": 200, "body": {"ok": True}}).encode()
            return {"Payload": type("P", (), {"read": lambda self: body})()}

    client = Lambda()
    appsync = {"fieldName": "notificationsTestSend", "arguments": {"input": "{\"issueId\": \"d-1\"}"},
               "identity": {"username": "ellie", "sub": "s-1", "claims": {"email": "ellie@example.test", "email_verified": True, "cognito:groups": ["editor"]}}}
    assert ops_proxy.handle(appsync, client=client, environment={"NOTIFICATIONS_EMAIL_FUNCTION_NAME": "papyrus-notifications-email-mom"}) == {"ok": True}
    (call,) = client.calls
    sent = json.loads(call["Payload"])
    assert call["FunctionName"] == "papyrus-notifications-email-mom" and sent["action"] == "test_send" and sent["input"] == "{\"issueId\": \"d-1\"}"
    assert sent["identity"] == {"username": "ellie", "sub": "s-1", "groups": ["editor"], "email": "ellie@example.test", "emailVerified": True}
    assert ops_proxy.handle({"fieldName": "other"}, client=client) == {"ok": False, "error": "unknown_operation"}


def test_a_crash_of_the_sending_function_is_reported_as_a_broken_sender_and_not_as_a_missing_plugin():
    class Crashing:
        def invoke(self, **call):
            body = json.dumps({"errorType": "ImportError", "errorMessage": "cannot import name LinkedInChannel"}).encode()
            return {"FunctionError": "Unhandled", "Payload": type("P", (), {"read": lambda self: body})()}

    answer = ops_proxy.handle({"fieldName": "notificationsTestSend", "arguments": {"input": "{}"}}, client=Crashing(), environment={"NOTIFICATIONS_EMAIL_FUNCTION_NAME": "fn"})
    assert answer["error"] == "sender_failed" and "ImportError" in answer["message"] and "LinkedInChannel" not in answer["message"]
    from papyrus_content.newsletter.signed_in import refusal_words

    kind, words = refusal_words(answer, "Test send")
    assert kind == "unavailable" and "broken" in words and "neither the notifications nor the newsletter plugin" not in words
    assert "neither the notifications nor the newsletter plugin" in refusal_words({"ok": False, "error": "unavailable"}, "Test send")[1]


def test_an_unverified_email_claim_is_forwarded_as_unverified():
    assert ops_proxy.forwarded_identity({"claims": {"email": "a@b.test", "email_verified": "false"}})["emailVerified"] is False


def test_a_sent_copy_is_remembered_by_its_message_id_and_a_dry_run_is_not():
    remembered: list[str] = []
    mailer = Mailer()
    wanted = {"issueId": "d-1", "listId": "weekly", "list": LIST, "words": WORDS, "releaseAt": "2026-12-21T12:00:00Z"}
    for dry in (False, True):
        trial_send(settings(), mailer, lambda: POSTAL, {"action": "test_send", "input": json.dumps({**wanted, "dryRun": dry}), "identity": STAFF}, remember=remembered.append)
    assert remembered == ["message-1"]


def test_a_dry_run_and_a_sent_copy_say_how_big_the_message_is():
    answer = run(Mailer(), dryRun=True)
    assert answer["body"]["htmlBytes"] > 1000


def test_a_copy_may_go_to_a_listed_tester_but_never_to_any_other_address():
    mailer = Mailer()
    wanted = {"issueId": "d-1", "listId": "weekly", "list": LIST, "words": WORDS, "releaseAt": "2026-12-21T12:00:00Z"}

    def send(to: str, listed: list[str]):
        return trial_send(settings(), mailer, lambda: POSTAL, {"action": "test_send", "input": json.dumps({**wanted, "to": to}), "identity": STAFF}, testers=lambda: listed)

    assert send("Tess@Example.test", ["tess@example.test"])["body"]["to"] == "tess@example.test"
    assert send("ellie@example.test", [])["body"]["to"] == "ellie@example.test"
    refused = send("stranger@example.test", ["tess@example.test"])
    assert refused["statusCode"] == 403 and refused["body"]["error"] == "not_a_tester"
    assert [mail["to_address"] for mail in mailer.sent] == ["tess@example.test", "ellie@example.test"]
