"""The roundup issue commands (features_backend/announcements/newsletter-issue-commands.feature, PPY-e490d0): the real handlers over the site's records and a stand-in mailer."""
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
from papyrus_content.announcements import roundup_issues  # noqa: E402
from papyrus_content.command_registry import GRAMMAR, REGISTRY  # noqa: E402
from papyrus_content.mcp_automation_commands import StaffAutomationCommands  # noqa: E402
from papyrus_content.operator_errors import GraphQLRequestError  # noqa: E402

PRINCIPAL = SimpleNamespace(is_operator=False, is_agent=False, subject="ellie", kind="staff")
LISTS = {"weekly": {"name": "The weekly", "cadence": "weekly", "timeZone": "America/New_York", "template": "roundup"},
         "daily": {"name": "The daily", "cadence": "daily", "timeZone": "America/New_York", "template": "roundup"},
         "alerts": {"name": "Alerts", "cadence": "each", "template": "alert"}}
WORDS = "Two stories.\n\n[Tides](https://example.test/a/tides) The sea rises.\n\n[Moons](https://example.test/a/moons) The moon waxes.\n"


def _row(row_id, audience, *, channel="email", state="drafted", approved=False):
    row = {"id": row_id, "announcementId": "announcement-1", "channel": channel, "audience": audience, "state": state, "releaseAt": "2026-12-21T12:00:00Z", "approval": "required",
           "createdAt": "2026-12-14T12:00:00Z", "updatedAt": "2026-12-14T12:00:00Z", "version": 1}
    if approved:
        row.update(approvedVersion=1, approvedBy="ellie", approvedAt="2026-12-14T13:00:00Z", versions=[{"number": 1, "file": "v1"}], state="ready")
    return row


class Site(StaffAutomationCommands):
    """The commands over a site's records (an alert and an X Delivery among the issues) and a site that answers the test-send operations as its mailer does."""

    def __init__(self, rows):
        self.rows, self.words, self.asked = rows, WORDS, []
        self.postal, self.verified, self.newsletter_only, self.ignores_show_email = True, True, False, False
        self.client = SimpleNamespace(tenant_id="mom", graphql=self.graphql, iterate_newest_first=lambda index, key, **_: iter(self.rows),
                                      get_record=lambda model, row_id: next((dict(item) for item in self.rows if item["id"] == row_id), None))

    def graphql(self, query, variables):
        field = query.split("{")[1].split("(")[0].strip()
        wanted = json.loads(variables["input"])
        self.asked.append((field, wanted))
        if field == "notificationsTestSend" and self.newsletter_only:
            raise GraphQLRequestError("Validation error: Field 'notificationsTestSend' in type 'Mutation' is undefined", status_code=400)
        if not self.postal:
            answer = {"ok": False, "error": "postal_address_missing", "message": "Configure the site's postal address before sending a test: every issue carries it in its footer."}
        elif not self.verified:
            answer = {"ok": False, "error": "no_verified_email", "message": "Your account has no verified email address to send a test to."}
        else:
            answer = {"ok": True, "subject": "[Test] The weekly from Machines on Machines, December 21", "dryRun": bool(wanted.get("dryRun"))}
            if not wanted.get("dryRun") and not self.ignores_show_email and wanted.get("showEmail"):
                raise AssertionError("showing an email must never ask the site to send")
            if wanted.get("showEmail") and not self.ignores_show_email:
                answer = {**answer, "html": "<html><body>The weekly</body></html>", "text": "The weekly", "htmlBytes": 36, "entries": 2}
        return {field: json.dumps(answer)}


@given('a site that sends through the notifications plugin has the weekly issue "{issue}" as a draft and the daily issue "{daily}" as approved')
def site_given(context, issue, daily):
    rows = [_row(daily, ["daily"], approved=True), _row("delivery-7", ["alerts"]), _row("delivery-6", ["weekly"], channel="x"), _row(issue, ["weekly"])]
    context.ni_service, context.ni_answer, context.ni_error = Site(rows), None, None
    original = (roundup_issues.lists_of, roundup_issues.Deliveries.text)
    roundup_issues.lists_of = lambda client: LISTS
    roundup_issues.Deliveries.text = lambda self, row: context.ni_service.words
    context.add_cleanup(lambda: (setattr(roundup_issues, "lists_of", original[0]), setattr(roundup_issues.Deliveries, "text", original[1])))


@given('the console of the site is at "{url}"')
def console_given(context, url):
    os.environ["PAPYRUS_CONSOLE_URL"] = url
    context.add_cleanup(os.environ.pop, "PAPYRUS_CONSOLE_URL", None)


@given("the site has no postal address set")
def no_postal(context):
    context.ni_service.postal = False


@given("the signed-in account has no verified email address")
def no_verified(context):
    context.ni_service.verified = False


@given('the issue "{issue}" has no entries')
def no_entries(context, issue):
    context.ni_service.words = "Only a lead.\n"


@given("the site has only the newsletter plugin")
def newsletter_only(context):
    context.ni_service.newsletter_only = True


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


@when('the signed-in account mails a dry-run test copy of the issue "{issue}"')
def mails_dry(context, issue):
    _run(context, lambda service: service.newsletter_test_send(PRINCIPAL, delivery=issue, dryRun=True))


@when('the signed-in account shows the email of the issue "{issue}"')
def shows_email(context, issue):
    _run(context, lambda service: service.newsletter_email_show(PRINCIPAL, delivery=issue))


@given("the site is an older version that ignores the request to show the email")
def older_site(context):
    context.ni_service.ignores_show_email = True


@then('the site was asked for the email of the issue "{issue}" and nothing was mailed')
def asked_email(context, issue):
    (field, given), = context.ni_service.asked
    assert field == "notificationsTestSend" and given["issueId"] == issue and given["showEmail"] is True and given["dryRun"] is True and "to" not in given, given


@then("the answer carries the email's subject, HTML and text and says nobody was reached")
def email_shown(context):
    answer = context.ni_answer
    assert answer["html"].startswith("<html>") and answer["text"] == "The weekly" and answer["subject"].startswith("[Test] ") and answer["readersReached"] == 0 and answer["sent"] is None, answer


@then('the list has the issue "{issue}" of the list "{list_id}" with the status "{status}"')
def has_issue(context, issue, list_id, status):
    row = next(item for item in context.ni_answer["issues"] if item["id"] == issue)
    assert (row["list"], row["status"]) == (list_id, status), row


@then('its console link is "{url}"')
def console_link(context, url):
    row = next(item for item in context.ni_answer["issues"] if item["id"] == "delivery-9")
    assert row["console"] == url, context.ni_answer


@then("the site was asked for no newsletter operation")
def no_operation(context):
    assert context.ni_service.asked == [], context.ni_service.asked


@then("the list holds only roundup issues")
def only_roundups(context):
    assert [item["id"] for item in context.ni_answer["issues"]] == ["delivery-8", "delivery-9"], context.ni_answer


@then('the issue shown is "{issue}" with the entries "{first}" and "{second}" and the same console link')
def shown(context, issue, first, second):
    row = context.ni_answer["issue"]
    assert row["id"] == issue and row["entries"] == [first, second] and row["console"].endswith("/announcements/delivery-9"), row


@then('the site was asked to mail a test of the issue "{issue}" and was given no address')
def asked_test(context, issue):
    (field, given), = context.ni_service.asked
    assert field == "notificationsTestSend" and given["issueId"] == issue and given["words"] == WORDS and "dryRun" not in given, given
    assert not {"to", "address", "email", "recipient"} & set(given), given


@then('the site was asked to check the test of the issue "{issue}" only')
def asked_dry(context, issue):
    (field, given), = context.ni_service.asked
    assert field == "notificationsTestSend" and given["issueId"] == issue and given["dryRun"] is True, given


@then("the answer says the test copy was only checked")
def nothing_sent(context):
    assert context.ni_answer["sent"] is None and context.ni_answer["dryRun"] is True and context.ni_answer["readersReached"] == 0, context.ni_answer


@then("the answer says the test reached no reader and approved and scheduled nothing")
def reached_no_reader(context):
    answer = context.ni_answer
    assert answer["sent"] == "test" and answer["readersReached"] == 0 and answer["approved"] is False and answer["scheduled"] is False, answer


@then('the newsletter command is refused saying "{words}"')
def refused(context, words):
    assert context.ni_error is not None and words in str(context.ni_error), (context.ni_error, context.ni_answer)


@then("the site was asked nothing")
def asked_nothing(context):
    assert context.ni_service.asked == [], context.ni_service.asked


@then('the site was asked for the newsletter plugin\'s test send of the issue "{issue}"')
def asked_newsletter(context, issue):
    assert [field for field, _ in context.ni_service.asked] == ["notificationsTestSend", "newsletterTestSend"], context.ni_service.asked
    assert context.ni_service.asked[1][1] == {"issueId": issue}


@then('the commands "{first}", "{second}" and "{third}" are registered, and the test send takes the delivery, an optional address and a dry run')
def registered(context, first, second, third):
    assert {first, second, third} <= {verb.words for verb in GRAMMAR}
    command = next(item for item in REGISTRY if (item.group, item.command) == ("announcements", "deliveries-test-send"))
    assert set(command.required) == {"delivery"} and set(command.optional) == {"dryRun", "to"}
