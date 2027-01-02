"""Steps for features_backend/agents/parity-b02.feature: the B02 verbs through run_command with a fake site that keeps procedure rows in memory. No network, login or AWS."""
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content import model_attachments, steering
from papyrus_content.command_runner import Principal, StaffReads, ToolError, ToolForbidden, run_command

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "register the core procedures"}
SEED_REQUIRED = "procedures seed-required"
REGISTER = "procedures register"


class SiteWithProcedureRows:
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


def _run(context, principal, words, *, admin=True, through=None, **arguments):
    staff = StaffReads(context.b02_site)
    staff.site_admin = admin
    staff.available_commands = frozenset({SEED_REQUIRED, REGISTER})
    if through:
        staff.through = through
    try:
        return run_command(principal, words, arguments, staff=staff)
    except (ToolError, ToolForbidden) as error:
        context.b02_refusal = str(error)


@given("a B02 site with no procedures registered")
def step_b02_site(context):
    context.b02_site = SiteWithProcedureRows()
    context.b02_refusal = None
    patches = [mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS.")) for name in ("client", "resource", "Session")]
    patches += [mock.patch.dict("os.environ", {"PAPYRUS_GRAPHQL_AUTH": "user"}),
                mock.patch.object(steering, "steering_config_chosen_by_site", return_value=True),
                mock.patch.object(steering, "default_corpus_key", return_value="example"),
                mock.patch.object(model_attachments, "upload_attachment_body")]
    for patch in patches:
        patch.start()
        context.add_cleanup(patch.stop)


@when("a B02 admin previews the core procedures from the command line and from the hosted tools")
def step_b02_preview(context):
    context.b02_answers = [_run(context, ADMIN_PERSON, SEED_REQUIRED, through=through, dryRun=True, json=True) for through in ("cli", None)]


@when("a B02 agent of an admin registers the core procedures from the hosted tools")
def step_b02_agent_registers(context):
    assert _run(context, ADMIN_AGENT, SEED_REQUIRED, **INSTRUCTION)["exitCode"] == 0


@when("a B02 editor registers the core procedures from the hosted tools")
def step_b02_editor_registers(context):
    _run(context, EDITOR_PERSON, SEED_REQUIRED, admin=False)


@when("a B02 agent of an admin registers a procedure file without quoting anyone")
def step_b02_agent_registers_code(context):
    _run(context, ADMIN_AGENT, REGISTER, through="cli", key="digest", fileText="Procedure {}")


@then("both B02 answers are the same and name {count:d} new procedures")
def step_b02_same(context, count):
    first, second = context.b02_answers
    assert first == second and [row["status"] for row in first["json"]["procedures"]] == ["new"] * count, context.b02_answers


@then('every B02 row names "{person}" and "{agent}"')
def step_b02_rows(context, person, agent):
    writers = {row["createdBy"] for row in context.b02_site.records.values()}
    assert len(writers) == 1 and all(name in next(iter(writers)) for name in (person, agent)), writers


@then('the B02 call is refused mentioning "{text}"')
def step_b02_refused(context, text):
    assert context.b02_refusal and text in context.b02_refusal, context.b02_refusal


@then("the B02 site was not written to")
def step_b02_untouched(context):
    assert context.b02_site.records == {}
