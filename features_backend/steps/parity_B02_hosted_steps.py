"""Steps for features_backend/agents/parity-B02-hosted.feature: `procedures register` as the hosted tools run it, with a fake site and a fake checker. No network, login or AWS."""
import io
import json
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content import model_attachments
from papyrus_content.command_runner import Principal, StaffReads, ToolError, run_command

ADMIN = Principal("staff", "ada@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
REGISTER = "procedures register"
ACCEPTED = {"ok": True, "declaredInputs": {}, "description": "Daily digest", "skillDirectories": []}


class HostedSiteRows:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self):
        self.records = {}

    def get_record(self, model, record_id):
        return self.records.get((model, record_id))

    def create_record(self, model, payload):
        self.records[(model, payload["id"])] = dict(payload)

    def update_record(self, model, payload):
        self.records[(model, payload["id"])].update(payload)

    def list_by_index(self, index, key, **_):
        return [row for (model, _), row in self.records.items() if model == "ProcedureVersion" and row["procedureId"] == key]


def _site_with_checker(context, *, answer=None, error=None):
    context.b02_hosted_site, context.b02_hosted_refusal = HostedSiteRows(), None
    checker = mock.Mock()
    checker.invoke.side_effect = error or (lambda **_: {"Payload": io.BytesIO(json.dumps(answer).encode())})
    for patch in (mock.patch.object(boto3, "client", return_value=checker), mock.patch.object(model_attachments, "upload_attachment_body"),
                  mock.patch.dict("os.environ", {"PAPYRUS_PROCEDURE_CHECKER_FUNCTION": "papyrus-procedure-runner:check"})):
        patch.start()
        context.add_cleanup(patch.stop)


def _register(context, principal):
    staff = StaffReads(context.b02_hosted_site)
    staff.site_admin, staff.available_commands = True, frozenset({REGISTER})
    try:
        run_command(principal, REGISTER, {"key": "digest", "fileText": "Procedure {}"}, staff=staff)
    except ToolError as error:
        context.b02_hosted_refusal = str(error)


@given("a B02 hosted site whose checker accepts the file")
def step_b02_hosted_accepts(context):
    _site_with_checker(context, answer=ACCEPTED)


@given('a B02 hosted site whose checker finds "{problem}" in the file')
def step_b02_hosted_finds(context, problem):
    _site_with_checker(context, answer={"ok": False, "problem": problem})


@given("a B02 hosted site that may not reach its checker")
def step_b02_hosted_denied(context):
    _site_with_checker(context, error=RuntimeError("AccessDeniedException"))


@when("a B02 hosted admin registers the file")
def step_b02_hosted_admin(context):
    _register(context, ADMIN)


@when("a B02 hosted agent registers the file without quoting anyone")
def step_b02_hosted_agent(context):
    _register(context, AGENT)


@then('the B02 hosted file is published as "{key}" by "{person}"')
def step_b02_hosted_published(context, key, person):
    assert context.b02_hosted_refusal is None, context.b02_hosted_refusal
    published = [row for row in context.b02_hosted_site.records.values() if row.get("status") == "published"]
    assert [(row["procedureKey"], row["createdBy"]) for row in published] == [(key, person)], published


@then('the B02 hosted call is refused mentioning "{text}"')
def step_b02_hosted_refused(context, text):
    assert context.b02_hosted_refusal and text in context.b02_hosted_refusal, context.b02_hosted_refusal


@then("the B02 hosted site was not written to")
def step_b02_hosted_untouched(context):
    assert context.b02_hosted_site.records == {}
