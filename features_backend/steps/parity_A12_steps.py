"""Steps for features_backend/readers/parity-A12.feature: the reader proposal verbs on a fake site that enforces the group rules, with AWS made unreachable."""
import json

from behave import given, then, when

from papyrus_content.command_registry import BY_PATH
from papyrus_content.command_runner import InvalidArgument, ToolForbidden, run_command
from papyrus_content.parity import A12_test as scenario_support


def _poisoned_aws(context):
    import boto3

    reached = []

    def refuse(*arguments, **options):
        reached.append(True)
        raise AssertionError("A12 reached AWS")

    originals = (boto3.client, boto3.resource)
    boto3.client = boto3.resource = refuse
    context.restore_aws = lambda: setattr(boto3, "client", originals[0]) or setattr(boto3, "resource", originals[1])
    context.aws_reached = reached


@given('an A12 site whose acting group is "{group}" holds one proposal and two reader comments')
def step_site(context, group):
    context.a12_staff = scenario_support.staff_of(group)
    context.a12_refusal = None
    context.a12_answer = None
    _poisoned_aws(context)


def _run(context, words, arguments):
    try:
        context.a12_answer = run_command(scenario_support.PERSON, BY_PATH[tuple(words.split())], arguments, staff=context.a12_staff)
    except (ToolForbidden, InvalidArgument) as error:
        context.a12_refusal = str(error)
    finally:
        context.restore_aws()


@when('the A12 person runs "{words}" on the proposal "{proposal}"')
def step_edit(context, words, proposal):
    _run(context, words, {"proposal": proposal})


@when('the A12 person excludes votes with "{words}" on the proposal "{proposal}" under the rule "{rule}"')
def step_exclude(context, words, proposal, rule):
    _run(context, words, {"proposal": proposal, "rule": rule})


@when('the A12 person exports the feedback since "{since}"')
def step_export(context, since):
    _run(context, "readers export-feedback", {"since": since})


@then('the A12 answer exits with code {code:d} and names the proposal "{text}"')
def step_answer(context, code, text):
    assert context.a12_answer and context.a12_answer["exitCode"] == code and text in context.a12_answer["text"], context.a12_answer


@then('the A12 site received a proposal edit with the action "{action}" and no AWS service was reached')
def step_edit_received(context, action):
    assert any(variables and variables.get("action") == action for _, variables in context.a12_staff.client.sent) and not context.aws_reached


@then("the A12 call is refused with a message that names the admin group")
def step_refused(context):
    assert context.a12_refusal and "admin group" in context.a12_refusal


@then("the A12 site received nothing")
def step_nothing(context):
    assert context.a12_staff.client.sent == []


@then('the A12 answer holds a feedback file with exactly the comment "{comment}"')
def step_feedback(context, comment):
    assert [json.loads(line)["commentId"] for line in context.a12_answer["out"].splitlines()] == [comment]
