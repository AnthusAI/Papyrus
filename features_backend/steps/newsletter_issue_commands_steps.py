"""The newsletter issue commands (features_backend/announcements/newsletter-issue-commands.feature, PPY-e490d0): the real handlers over a stand-in newsletter service."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
for entry in (ROOT / "src", ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import command_runner  # noqa: E402
from papyrus_content.command_registry import GRAMMAR, REGISTRY  # noqa: E402
from papyrus_content.mcp_automation_commands import StaffAutomationCommands  # noqa: E402

PRINCIPAL = SimpleNamespace(is_operator=False, is_agent=False, subject="ellie", kind="staff")
ISSUE = {"issueId": "delivery#9", "listId": "weekly", "listName": "The weekly", "status": "draft", "subject": "The weekly: tides", "sendAt": "2026-12-21T09:00:00Z"}


class Service(StaffAutomationCommands):
    """The commands over a client that answers the three newsletter operations as the site's service does."""

    def __init__(self):
        self.client = SimpleNamespace(graphql=self.graphql)
        self.postal = True
        self.asked = []

    def graphql(self, query, variables):
        field = query.split("{")[1].split("(")[0].strip()
        wanted = json.loads(variables["input"])
        self.asked.append((field, wanted))
        if field == "newsletterIssues":
            answer = {"ok": True, "issues": [ISSUE]}
        elif wanted.get("issueId") != ISSUE["issueId"]:
            answer = {"ok": False, "error": "not_found", "message": "No such issue."}
        elif field == "newsletterIssue":
            answer = {"ok": True, "issue": ISSUE}
        elif not self.postal:
            answer = {"ok": False, "error": "postal_address_missing", "message": "Configure the postal address before sending."}
        else:
            answer = {"ok": True}
        return {field: json.dumps(answer)}


@given('the site\'s newsletter service has the weekly issue "{issue}" as a draft')
def service_given(context, issue):
    context.ni_service, context.ni_answer, context.ni_error = Service(), None, None


@given('the console of the site is at "{url}"')
def console_given(context, url):
    os.environ["PAPYRUS_CONSOLE_URL"] = url
    context.add_cleanup(os.environ.pop, "PAPYRUS_CONSOLE_URL", None)


@given("the site has no postal address set")
def no_postal(context):
    context.ni_service.postal = False


def _run(context, call):
    try:
        context.ni_answer = call(context.ni_service)
    except (command_runner.ToolError, command_runner.ToolForbidden, PermissionError) as refused:
        context.ni_error = refused


@when("the signed-in account lists the newsletter issues")
def lists(context):
    _run(context, lambda service: service.newsletter_issues_list(PRINCIPAL))


@when('the signed-in account shows the newsletter issue "{issue}"')
def shows(context, issue):
    _run(context, lambda service: service.newsletter_issue_show(PRINCIPAL, delivery=issue))


@when('the signed-in account mails a test copy of the issue "{issue}"')
def mails(context, issue):
    _run(context, lambda service: service.newsletter_test_send(PRINCIPAL, delivery=issue))


@then('the list has the issue "{issue}" of the list "{list_id}" with the status "{status}"')
def has_issue(context, issue, list_id, status):
    row = context.ni_answer["issues"][0]
    assert (row["id"], row["list"], row["status"]) == (issue, list_id, status), row


@then('its console link is "{url}"')
def console_link(context, url):
    assert context.ni_answer["issues"][0]["console"] == url, context.ni_answer


@then('the issue shown is "{issue}" with the subject "{subject}" and the same console link')
def shown(context, issue, subject):
    row = context.ni_answer["issue"]
    assert (row["id"], row["subject"]) == (issue, subject) and row["console"].endswith("/announcements/delivery%239"), row


@then('the newsletter service was asked to mail a test of the issue "{issue}" and was given no address')
def asked_test(context, issue):
    assert context.ni_service.asked == [("newsletterTestSend", {"issueId": issue})], context.ni_service.asked


@then("the answer says the test reached no reader and approved and scheduled nothing")
def reached_no_reader(context):
    answer = context.ni_answer
    assert answer["sent"] == "test" and answer["readersReached"] == 0 and answer["approved"] is False and answer["scheduled"] is False, answer


@then('the newsletter command is refused saying "{words}"')
def refused(context, words):
    assert context.ni_error is not None and words in str(context.ni_error), (context.ni_error, context.ni_answer)


@then('the commands "{first}", "{second}" and "{third}" are registered, and the test send takes only the delivery')
def registered(context, first, second, third):
    assert {first, second, third} <= {verb.words for verb in GRAMMAR}
    command = next(item for item in REGISTRY if (item.group, item.command) == ("announcements", "deliveries-test-send"))
    assert set(command.required) == {"delivery"} and not command.optional
