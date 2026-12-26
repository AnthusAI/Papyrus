"""Steps for features_backend/cli/parity-a15.feature: the A15 verbs through run_command with a fake signed-in client. No network, login or AWS."""
import boto3
from behave import given, then, when

from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
VERB_WORDS = frozenset({"links", "whoami", "system config check-access", "system config check-schema", "system content list-published",
                        "system pages verify-addresses", "procedures check-wake-guard", "procedures check-reference-action-contract"})


class SignedInClient:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, fields):
        self.fields = fields

    def inspect_reachability(self):
        return {}

    def graphql_type_field_names(self, type_name):
        return list(self.fields)


def _staff(client, *, admin, through=None):
    staff = StaffReads(client)
    staff.site_admin = admin
    staff.available_commands = VERB_WORDS
    if through:
        staff.through = through
    return staff


def _refuse_aws(*args, **kwargs):
    raise AssertionError("A moved verb reached AWS.")


@given('an A15 site whose Item type has the fields "{first}" and "{second}"')
def step_site(context, first, second):
    context.a15_client = SignedInClient([first, second])
    context.a15_original_aws = {name: getattr(boto3, name) for name in ("client", "resource", "Session")}
    for name in context.a15_original_aws:
        setattr(boto3, name, _refuse_aws)
    context.add_cleanup(lambda: [setattr(boto3, name, original) for name, original in context.a15_original_aws.items()])


def _run(context, principal, words, *, admin, through=None, **arguments):
    context.a15_refusal = None
    try:
        return run_command(principal, words, arguments, staff=_staff(context.a15_client, admin=admin, through=through))
    except (ToolForbidden, InvalidArgument) as error:
        context.a15_refusal = str(error)


@when('an A15 editor runs "{words}" for the type "{type_name}" from the command line and from the hosted tools')
def step_both(context, words, type_name):
    context.a15_answers = [_run(context, EDITOR_PERSON, words, admin=False, through=through, type=type_name, fields="id") for through in ("cli", None)]


@when('an A15 editor runs "{words}" from the hosted tools')
def step_editor_hosted(context, words):
    context.a15_answer = _run(context, EDITOR_PERSON, words, admin=False, **({"siteUrl": "https://example.com"} if words == "system pages verify-addresses" else {}))


@when('an A15 admin checks the address "{address}" from the hosted tools')
def step_admin_address(context, address):
    context.a15_answer = _run(context, ADMIN_PERSON, "system pages verify-addresses", admin=True, siteUrl=address)


@then('both A15 answers are the same and end with the line "{line}"')
def step_same(context, line):
    first, second = context.a15_answers
    assert first == second and first["text"].splitlines()[-1] == line, context.a15_answers


@then("the A15 answer says no AWS credentials are used")
def step_no_aws(context):
    assert "no AWS credentials are used" in context.a15_answer["text"] and "AWS caller" not in context.a15_answer["text"]


@then('the A15 answer names the subject "{subject}" with the role "{role}"')
def step_identity(context, subject, role):
    assert context.a15_answer["json"]["subject"] == subject and context.a15_answer["json"]["role"] == role


@then("the A15 call is refused as a verb for the admin group")
def step_admin_refused(context):
    assert context.a15_refusal and "admin" in context.a15_refusal


@then("the A15 call is refused as not an https address on the public internet")
def step_address_refused(context):
    assert context.a15_refusal and "public internet" in context.a15_refusal
