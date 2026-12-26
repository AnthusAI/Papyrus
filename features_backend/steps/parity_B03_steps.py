"""Steps for features_backend/site/parity-b03.feature: the B03 verbs through run_command with a fake site that answers only refreshSitePages. No network, login or AWS."""
import json
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content.command_runner import Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.parity.audit import AUDIT_SINKS

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
VERB_WORDS = frozenset({"system pages rerender", "system pages update-live", "system pages inspect"})


class SiteWithOnlyTheRefreshMutation:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, answer):
        self.answer = answer
        self.requests = []

    def graphql(self, query, variables=None):
        assert "refreshSitePages(" in query, query
        self.requests.append(json.loads(variables["input"]))
        return {"refreshSitePages": json.dumps({"ok": True, "operation": self.requests[-1]["operation"], **self.answer})}


def _site(context, answer):
    context.b03_site = SiteWithOnlyTheRefreshMutation(answer)
    context.b03_records = []
    context.b03_refusal = None
    record = context.b03_records.append
    AUDIT_SINKS.append(record)
    context.add_cleanup(lambda: AUDIT_SINKS.remove(record))
    for name in ("client", "resource", "Session"):
        patch = mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS."))
        patch.start()
        context.add_cleanup(patch.stop)
    lane = mock.patch.dict("os.environ", {"PAPYRUS_GRAPHQL_AUTH": "user"})
    lane.start()
    context.add_cleanup(lane.stop)


def _run(context, principal, words, *, admin=False, through=None, **arguments):
    staff = StaffReads(context.b03_site)
    staff.site_admin = admin
    staff.available_commands = VERB_WORDS
    if through:
        staff.through = through
    try:
        return run_command(principal, words, arguments, staff=staff)
    except ToolForbidden as error:
        context.b03_refusal = str(error)


@given("a B03 site whose page is current")
def step_current(context):
    _site(context, {"verdict": "EVERYTHING CURRENT: version 3 is stored and the edge serves it."})


@given("a B03 site that schedules a rebuild as a job")
def step_schedules(context):
    _site(context, {"scheduled": True, "jobKey": "rerender#story#story-1#purge#", "job": {"jobId": "job-1", "state": "queued"}})


@when('a B03 editor inspects the Story "{lineage}" from the command line and from the hosted tools')
def step_inspect_both(context, lineage):
    context.b03_answers = [_run(context, EDITOR_PERSON, "system pages inspect", through=through, story=lineage) for through in ("cli", None)]


@when('a B03 editor updates the Story "{lineage}" live from the hosted tools')
def step_update(context, lineage):
    context.b03_answer = _run(context, EDITOR_PERSON, "system pages update-live", story=lineage)


@when('a B03 agent updates the Story "{lineage}" live forcing {count:d} paths')
def step_force(context, lineage, count):
    context.b03_answer = _run(context, EDITOR_AGENT, "system pages update-live", story=lineage, run=True, forcePaths=count)


@when('a B03 editor rebuilds the pages of the Story "{lineage}" from the hosted tools')
def step_editor_rebuild(context, lineage):
    context.b03_answer = _run(context, EDITOR_PERSON, "system pages rerender", story=lineage)


@when('a B03 admin rebuilds the pages of the Story "{lineage}" from the hosted tools')
def step_admin_rebuild(context, lineage):
    context.b03_answer = _run(context, ADMIN_PERSON, "system pages rerender", admin=True, story=lineage)


@then('both B03 answers are the same and start with "{text}"')
def step_same(context, text):
    first, second = context.b03_answers
    assert first == second and first["text"].startswith(text), context.b03_answers


@then("no B03 request asked for a repair")
def step_no_repair(context):
    assert len(context.b03_site.requests) == 2 and all("fix" not in request for request in context.b03_site.requests), context.b03_site.requests


@then('the B03 site was asked once for "{operation}"')
def step_asked_once(context, operation):
    assert [request["operation"] for request in context.b03_site.requests] == [operation], context.b03_site.requests


@then('the B03 audit record names "{person}"')
def step_audit(context, person):
    assert context.b03_records[-1]["person"] == person and context.b03_records[-1]["outcome"] == "done", context.b03_records


@then('the B03 call is refused mentioning "{text}"')
def step_refused(context, text):
    assert context.b03_refusal and text in context.b03_refusal, context.b03_refusal


@then("the B03 site was not asked anything")
def step_not_asked(context):
    assert context.b03_site.requests == []


@then('the B03 answer names the command "{command}"')
def step_names_command(context, command):
    assert command in context.b03_answer["text"], context.b03_answer
