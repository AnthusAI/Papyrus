"""Steps for features_backend/references/parity-b07.feature: references repair-titles through run_command with a fake site that holds References and answers correctReferenceCapture. No network, login or AWS."""
import json
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, run_command
from papyrus_content.parity.audit import AUDIT_SINKS
from papyrus_content.reference_images import preview_attachment_id

EDITOR_PERSON = Principal("staff", "ed@example.test")
WORDS = "references repair-titles"


class SiteWithOneAddressTitledReference:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self):
        self.reference = {"id": "ref-1", "curationStatus": "pending", "title": "https://example.test/1", "sourceUri": "https://example.test/1"}
        self.mutations = []

    def iterate_newest_first(self, index_name, key_value, **_):
        return iter([self.reference] if key_value.endswith("#unrated") else [])

    def get_record(self, model, record_id):
        if model == "ReferenceAttachment" and record_id == preview_attachment_id(self.reference):
            return {"metadata": json.dumps({"title": "A stored title"})}
        return None

    def graphql(self, query, variables=None):
        assert "correctReferenceCapture(" in query, query
        self.mutations.append(json.loads(variables["input"]))
        return {"correctReferenceCapture": json.dumps({"ok": True, "changed": True})}


def _run(context, through, **arguments):
    staff = StaffReads(context.b07_site)
    staff.site_admin = False
    staff.available_commands = frozenset({WORDS})
    if through:
        staff.through = through
    try:
        return run_command(EDITOR_PERSON, WORDS, {"corpusKey": "papers", **arguments}, staff=staff)
    except InvalidArgument as error:
        context.b07_refusal = str(error)


@given("a B07 site with one Reference titled by its address and a stored title for it")
def step_site(context):
    context.b07_site = SiteWithOneAddressTitledReference()
    context.b07_refusal = None
    context.b07_records = []
    record = context.b07_records.append
    AUDIT_SINKS.append(record)
    context.add_cleanup(lambda: AUDIT_SINKS.remove(record))
    for name in ("client", "resource", "Session"):
        patch = mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS."))
        patch.start()
        context.add_cleanup(patch.stop)
    lane = mock.patch.dict("os.environ", {"PAPYRUS_GRAPHQL_AUTH": "user"})
    lane.start()
    context.add_cleanup(lane.stop)


@when("a B07 editor previews the title repair from the command line and from the hosted tools")
def step_preview(context):
    context.b07_answers = [_run(context, through) for through in ("cli", None)]


@when("a B07 editor writes the title repair from the hosted tools")
def step_write(context):
    context.b07_answer = _run(context, None, write=True)


@when("a B07 editor writes the title repair from the hosted tools reading pages for {count:d} References")
def step_write_with_pages(context, count):
    context.b07_answer = _run(context, None, write=True, fetch=True, limit=count)


@then('both B07 answers are the same and mention "{text}"')
def step_same(context, text):
    first, second = context.b07_answers
    assert first == second and text in first["text"], context.b07_answers


@then("the B07 site recorded no title")
def step_none(context):
    assert context.b07_site.mutations == []


@then('the B07 site recorded the title "{title}" for "{reference}"')
def step_recorded(context, title, reference):
    assert context.b07_site.mutations == [{"referenceId": reference, "pageTitle": title}], context.b07_site.mutations


@then('the B07 audit record names "{person}"')
def step_audit(context, person):
    assert context.b07_records and context.b07_records[0]["person"] == person, context.b07_records


@then('the B07 call is refused mentioning "{text}"')
def step_refused(context, text):
    assert context.b07_refusal and text in context.b07_refusal, context.b07_refusal
