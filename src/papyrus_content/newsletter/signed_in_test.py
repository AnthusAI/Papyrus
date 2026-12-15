"""The newsletter issue commands (PPY-e490d0): list, show and test-send, asked of the site's newsletter service as the signed-in person."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from papyrus_content import command_runner
from papyrus_content.command_registry import GRAMMAR, REGISTRY
from papyrus_content.mcp_automation_commands import StaffAutomationCommands

PRINCIPAL = SimpleNamespace(is_operator=False, is_agent=False, subject="ellie", kind="staff")
CONSOLE = "https://console.example.test/newsroom"
ISSUE = {"issueId": "delivery#9", "listId": "weekly", "listName": "The weekly", "status": "draft", "sendAt": "2026-12-21T09:00:00Z", "counts": {"queued": 0}}


class Commands(StaffAutomationCommands):
    def __init__(self, answers):
        self.client = SimpleNamespace(graphql=self.graphql)
        self.answers, self.asked = answers, []

    def graphql(self, query, variables):
        field = query.split("{")[1].split("(")[0].strip()
        self.asked.append((query.split("(")[0].split()[0], field, json.loads(variables["input"])))
        return {field: json.dumps(self.answers[field])}


@pytest.fixture(autouse=True)
def console(monkeypatch):
    monkeypatch.setenv("PAPYRUS_CONSOLE_URL", CONSOLE)


def test_the_issues_list_gives_each_issues_id_list_status_and_console_link():
    commands = Commands({"newsletterIssues": {"ok": True, "issues": [ISSUE]}})
    found = commands.newsletter_issues_list(PRINCIPAL, listId="weekly", status="draft", limit=5)
    assert found["issues"] == [{"id": "delivery#9", "list": "weekly", "status": "draft", "listName": "The weekly", "sendAt": "2026-12-21T09:00:00Z", "counts": {"queued": 0},
                                "console": f"{CONSOLE}/announcements/delivery%239"}]
    assert commands.asked == [("query", "newsletterIssues", {"listId": "weekly", "status": "draft", "limit": 5})]


def test_an_unknown_console_address_says_so_and_leaves_the_link_empty(monkeypatch):
    monkeypatch.delenv("PAPYRUS_CONSOLE_URL")
    monkeypatch.setattr("papyrus_content.env.site_published", lambda key: None)
    found = Commands({"newsletterIssues": {"ok": True, "issues": [ISSUE]}}).newsletter_issues_list(PRINCIPAL)
    assert found["issues"][0]["console"] is None and "console address" in found["note"]


def test_show_reads_one_issue_by_its_id():
    commands = Commands({"newsletterIssue": {"ok": True, "issue": {**ISSUE, "subject": "Weekly: tides"}}})
    shown = commands.newsletter_issue_show(PRINCIPAL, delivery="delivery#9")["issue"]
    assert shown["subject"] == "Weekly: tides" and shown["console"].endswith("/announcements/delivery%239")
    assert commands.asked == [("query", "newsletterIssue", {"issueId": "delivery#9"})]


def test_a_test_send_names_the_issue_only_and_says_it_reached_no_reader():
    commands = Commands({"newsletterTestSend": {"ok": True}})
    sent = commands.newsletter_test_send(PRINCIPAL, delivery="delivery#9")
    assert commands.asked == [("mutation", "newsletterTestSend", {"issueId": "delivery#9"})]   # no address is sent: the service reads the caller's own from the token
    assert sent["sent"] == "test" and sent["readersReached"] == 0 and sent["approved"] is False and sent["scheduled"] is False


@pytest.mark.parametrize("error,message,expected", [("forbidden", "", command_runner.ToolForbidden), ("not_found", "No such issue.", command_runner.NotFound),
                                                     ("postal_address_missing", "Configure the postal address before sending.", command_runner.InvalidArgument),
                                                     ("no_address", "Your account has no email address to send a test to.", command_runner.InvalidArgument)])
def test_the_services_refusals_are_said_in_its_words(error, message, expected):
    commands = Commands({"newsletterTestSend": {"ok": False, "error": error, "message": message}})
    with pytest.raises(expected) as raised:
        commands.newsletter_test_send(PRINCIPAL, delivery="delivery#9")
    assert message in str(raised.value)


def test_the_aws_lane_has_no_person_to_send_a_test_to_and_is_refused(monkeypatch):
    monkeypatch.setattr("papyrus_content.mcp_automation_commands._on_iam_lane", lambda principal: True)
    with pytest.raises(command_runner.Unavailable, match="login session"):
        Commands({}).newsletter_test_send(PRINCIPAL, delivery="delivery#9")


def test_the_three_commands_are_verbs_and_registered_and_the_test_send_takes_no_address():
    words = {verb.words for verb in GRAMMAR}
    assert {"announcements issues list", "announcements issues show", "announcements deliveries test-send"} <= words
    command = next(item for item in REGISTRY if (item.group, item.command) == ("announcements", "deliveries-test-send"))
    assert set(command.required) == {"delivery"} and not command.optional and command.writes == "writes"
