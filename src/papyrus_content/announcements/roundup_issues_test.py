"""The roundup issue commands (PPY-e490d0): list and show read the announcement records, and the test send asks the site's own mailer as the signed-in person."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from papyrus_content import command_runner
from papyrus_content.announcements import roundup_issues
from papyrus_content.command_registry import GRAMMAR, REGISTRY
from papyrus_content.mcp_automation_commands import StaffAutomationCommands
from papyrus_content.operator_errors import GraphQLRequestError

PRINCIPAL = SimpleNamespace(is_operator=False, is_agent=False, subject="ellie", kind="staff")
CONSOLE = "https://console.example.test/newsroom"
LISTS = {"weekly": {"name": "The weekly", "cadence": "weekly", "timeZone": "America/New_York", "template": "roundup"},
         "daily": {"name": "The daily", "cadence": "daily", "timeZone": "America/New_York", "template": "roundup"},
         "alerts": {"name": "Alerts", "cadence": "each", "template": "alert"}}
WORDS = "Two stories.\n\n[Tides](https://example.test/a/tides) The sea rises.\n\n[Moons](https://example.test/a/moons) The moon waxes.\n"


def row(row_id: str, audience: list[str], *, channel: str = "email", state: str = "drafted") -> dict:
    return {"id": row_id, "announcementId": "announcement-1", "channel": channel, "audience": audience, "state": state, "releaseAt": "2026-12-21T12:00:00Z", "approval": "required",
            "createdAt": "2026-12-14T12:00:00Z", "updatedAt": "2026-12-14T12:00:00Z", "version": 1}


ROWS = [row("d-daily", ["daily"], state="ready"), row("d-alert", ["alerts"]), row("d-x", ["weekly"], channel="x"), row("d-weekly", ["weekly"])]


class Commands(StaffAutomationCommands):
    def __init__(self, answers=None, words=WORDS):
        self.answers, self.asked, self.words = answers or {}, [], words
        self.client = SimpleNamespace(tenant_id="mom", graphql=self.graphql, iterate_newest_first=lambda index, key, **_: iter(ROWS),
                                      get_record=lambda model, row_id: next((dict(item) for item in ROWS if item["id"] == row_id), None))

    def graphql(self, query, variables):
        field = query.split("{")[1].split("(")[0].strip()
        self.asked.append((field, json.loads(variables["input"])))
        answer = self.answers[field]
        if isinstance(answer, Exception):
            raise answer
        return {field: json.dumps(answer)}


@pytest.fixture(autouse=True)
def site(monkeypatch):
    monkeypatch.setenv("PAPYRUS_CONSOLE_URL", CONSOLE)
    monkeypatch.setattr(roundup_issues, "lists_of", lambda client: LISTS)
    monkeypatch.setattr(roundup_issues.Deliveries, "text", lambda self, found: commands_words[0])
    commands_words[0] = WORDS


commands_words = [WORDS]


def test_the_issues_list_reads_the_roundup_deliveries_only_with_their_console_links():
    found = Commands().newsletter_issues_list(PRINCIPAL)["issues"]
    assert [(item["id"], item["list"], item["status"]) for item in found] == [("d-daily", "daily", "draft"), ("d-weekly", "weekly", "draft")]
    assert found[0]["listName"] == "The daily" and found[0]["console"] == f"{CONSOLE}/announcements/d-daily"


def test_the_list_can_be_narrowed_by_list_and_status_and_sized():
    assert [item["id"] for item in Commands().newsletter_issues_list(PRINCIPAL, listId="weekly")["issues"]] == ["d-weekly"]
    assert Commands().newsletter_issues_list(PRINCIPAL, status="sent")["issues"] == []
    assert len(Commands().newsletter_issues_list(PRINCIPAL, limit=1)["issues"]) == 1


def test_an_unknown_console_address_says_so_and_leaves_the_link_empty(monkeypatch):
    monkeypatch.delenv("PAPYRUS_CONSOLE_URL")
    monkeypatch.setattr("papyrus_content.env.site_published", lambda key: None)
    found = Commands().newsletter_issues_list(PRINCIPAL)
    assert found["issues"][0]["console"] is None and "console address" in found["note"]


def test_show_gives_the_issue_its_lead_and_its_entries():
    shown = Commands().newsletter_issue_show(PRINCIPAL, delivery="d-weekly")["issue"]
    assert shown["id"] == "d-weekly" and shown["entries"] == ["Tides", "Moons"] and shown["intro"] == "Two stories."


@pytest.mark.parametrize("delivery", ["d-alert", "d-x", "nothing"])
def test_show_refuses_what_is_not_a_roundup_issue(delivery):
    with pytest.raises(command_runner.NotFound):
        Commands().newsletter_issue_show(PRINCIPAL, delivery=delivery)


def test_a_test_send_gives_the_site_the_issue_and_no_address_and_says_it_reached_no_reader():
    commands = Commands({"notificationsTestSend": {"ok": True, "subject": "[Test] The weekly"}})
    sent = commands.newsletter_test_send(PRINCIPAL, delivery="d-weekly")
    (field, given), = commands.asked
    assert field == "notificationsTestSend" and set(given) == {"issueId", "listId", "list", "words", "releaseAt"}   # no address: the site reads the caller's own from the token
    assert given["words"] == WORDS and given["list"]["name"] == "The weekly"
    assert sent["sent"] == "test" and sent["readersReached"] == 0 and sent["approved"] is False and sent["scheduled"] is False and sent["subject"] == "[Test] The weekly"


def test_a_dry_run_asks_the_site_to_check_and_render_and_sends_nothing():
    commands = Commands({"notificationsTestSend": {"ok": True, "subject": "[Test] The weekly", "dryRun": True}})
    done = commands.newsletter_test_send(PRINCIPAL, delivery="d-weekly", dryRun=True)
    assert commands.asked[0][1]["dryRun"] is True and done["sent"] is None and done["dryRun"] is True


@pytest.mark.parametrize("words,message", [("", "no words"), ("Only a lead.\n", "no entries")])
def test_an_issue_with_no_words_or_no_entries_is_refused_before_anything_is_asked(words, message):
    commands_words[0] = words
    commands = Commands({})
    with pytest.raises(command_runner.InvalidArgument, match=message):
        commands.newsletter_test_send(PRINCIPAL, delivery="d-weekly")
    assert commands.asked == []


@pytest.mark.parametrize("error,message,expected", [("forbidden", "", command_runner.ToolForbidden),
                                                     ("postal_address_missing", "Configure the site's postal address before sending a test.", command_runner.InvalidArgument),
                                                     ("no_verified_email", "Your account has no verified email address to send a test to.", command_runner.InvalidArgument)])
def test_the_sites_refusals_are_said_in_its_words(error, message, expected):
    commands = Commands({"notificationsTestSend": {"ok": False, "error": error, "message": message}})
    with pytest.raises(expected) as raised:
        commands.newsletter_test_send(PRINCIPAL, delivery="d-weekly")
    assert message in str(raised.value)


def test_a_site_with_only_the_newsletter_plugin_is_asked_the_older_operation():
    undefined = GraphQLRequestError("Validation error: Field 'notificationsTestSend' in type 'Mutation' is undefined", status_code=400)
    commands = Commands({"notificationsTestSend": undefined, "newsletterTestSend": {"ok": True}})
    sent = commands.newsletter_test_send(PRINCIPAL, delivery="d-weekly")
    assert [field for field, _ in commands.asked] == ["notificationsTestSend", "newsletterTestSend"] and commands.asked[1][1] == {"issueId": "d-weekly"}
    assert sent["sent"] == "test"


def test_the_aws_lane_has_no_person_to_send_a_test_to_and_is_refused(monkeypatch):
    monkeypatch.setattr("papyrus_content.mcp_automation_commands._on_iam_lane", lambda principal: True)
    with pytest.raises(command_runner.Unavailable, match="login session"):
        Commands({}).newsletter_test_send(PRINCIPAL, delivery="d-weekly")


def test_the_three_commands_are_verbs_and_registered_and_the_test_send_takes_an_address_only_to_check_it_against_the_tester_list():
    words = {verb.words for verb in GRAMMAR}
    assert {"announcements issues list", "announcements issues show", "announcements deliveries test-send"} <= words
    command = next(item for item in REGISTRY if (item.group, item.command) == ("announcements", "deliveries-test-send"))
    assert set(command.required) == {"delivery"} and set(command.optional) == {"dryRun", "to"} and command.writes == "writes"


def test_a_test_send_to_a_listed_address_asks_for_it_by_name_and_shows_the_address_and_size_the_site_answered_with():
    commands = Commands({"notificationsTestSend": {"ok": True, "subject": "[Test] The weekly", "to": "tess@example.test", "messageId": "m-1", "htmlBytes": 4096}})
    sent = commands.newsletter_test_send(PRINCIPAL, delivery="d-weekly", to="tess@example.test")
    assert commands.asked[0][1]["to"] == "tess@example.test"
    assert sent["to"] == "tess@example.test" and sent["messageId"] == "m-1" and sent["htmlBytes"] == 4096


def test_the_status_of_a_test_copy_is_asked_by_its_message_id_through_the_same_operation():
    answer = {"ok": True, "messageId": "m-1", "state": "delivered", "sentAt": 1, "secondsSinceSent": 30, "events": [{"type": "Delivery", "at": "t"}]}
    commands = Commands({"notificationsTestSend": answer})
    shown = commands.newsletter_test_status(PRINCIPAL, message="m-1")
    assert commands.asked == [("notificationsTestSend", {"op": "status", "messageId": "m-1"})] and shown["state"] == "delivered"


def test_only_the_tester_commands_change_the_list_and_an_admin_only_refusal_is_said_in_the_sites_words():
    commands = Commands({"notificationsTestSend": {"ok": True, "testers": ["tess@example.test"]}})
    assert commands.newsletter_testers_add(PRINCIPAL, address="tess@example.test") == {"testers": ["tess@example.test"]}
    assert commands.asked[0][1] == {"op": "testers", "action": "add", "address": "tess@example.test"}
    refused = Commands({"notificationsTestSend": {"ok": False, "error": "admin_only", "message": "Only an admin changes who may be sent a test copy."}})
    with pytest.raises(command_runner.InvalidArgument, match="Only an admin"):
        refused.newsletter_testers_remove(PRINCIPAL, address="tess@example.test")
