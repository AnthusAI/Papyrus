"""Steps for features_backend/knowledge/parity-A06.feature: the Concept curation verbs on a fake site that enforces the group rules, with AWS made unreachable."""
import json

from behave import given, then, when

from papyrus_content.command_registry import BY_PATH
from papyrus_content.command_runner import InvalidArgument, ToolForbidden, run_command
from papyrus_content.parity import A06_test as scenario_support


def _poisoned_aws(context):
    import boto3

    reached = []

    def refuse(*arguments, **options):
        reached.append(True)
        raise AssertionError("A06 reached AWS")

    originals = (boto3.client, boto3.resource)
    boto3.client = boto3.resource = refuse
    context.restore_aws = lambda: setattr(boto3, "client", originals[0]) or setattr(boto3, "resource", originals[1])
    context.aws_reached = reached


@given('a site whose acting group is "{group}" holds two accepted Concepts')
def step_site(context, group):
    context.curation_staff = scenario_support.staff_of(group)
    context.curation_refusal = None
    _poisoned_aws(context)


def _run(context, words, arguments):
    try:
        context.curation_answer = run_command(scenario_support.PERSON, BY_PATH[tuple(words.split())], arguments, staff=context.curation_staff)
    except (ToolForbidden, InvalidArgument) as error:
        context.curation_refusal = str(error)
    finally:
        context.restore_aws()


@when('the person runs the curation verb "{words}" for "{key}" with the new name "{name}"')
def step_rename(context, words, key, name):
    _run(context, words, {"key": key, "name": name, **scenario_support.ACTOR})


@when('the person links "{key}" to "{other}" with the words "{note}"')
def step_link(context, key, other, note):
    _run(context, "knowledge concepts link", {"key": key, "to": other, "note": note})


@when('the person runs the curation verb "{words}" with no arguments')
def step_plain(context, words):
    _run(context, words, {})


@then("the curation answer says one Concept record was updated")
def step_updated(context):
    assert context.curation_answer["text"].count("update\tSemanticNode") == 1, context.curation_answer


@then("the site received a review write and no AWS service was reached")
def step_review_write(context):
    assert any("applyKnowledgeReview" in query for query in context.curation_staff.client.sent) and not context.aws_reached


@then("the curation answer says the link was created")
def step_linked(context):
    assert "created" in context.curation_answer["text"], context.curation_answer


@then("the curation call is refused with a message that names the admin group")
def step_refused(context):
    assert context.curation_refusal and "admin group" in context.curation_refusal


@then("the curation answer exits with code {code:d}")
def step_exit(context, code):
    assert context.curation_answer["exitCode"] == code


@then('the curation answer holds a registry file that lists "{key}"')
def step_registry(context, key):
    assert key in {entry["key"] for entry in json.loads(context.curation_answer["out"])}
