"""Steps for features_backend/knowledge/parity-A13.feature: the topic-set verbs on a fake site that enforces the group rules, with AWS made unreachable."""
from behave import given, then, when

from papyrus_content.command_registry import BY_PATH
from papyrus_content.command_runner import InvalidArgument, ToolForbidden, run_command
from papyrus_content.parity import A13_test as scenario_support


def _poisoned_aws(context):
    import boto3

    reached = []

    def refuse(*arguments, **options):
        reached.append(True)
        raise AssertionError("A13 reached AWS")

    originals = (boto3.client, boto3.resource)
    boto3.client = boto3.resource = refuse
    context.a13_restore_aws = lambda: setattr(boto3, "client", originals[0]) or setattr(boto3, "resource", originals[1])
    context.a13_aws_reached = reached


@given('an A13 site whose acting group is "{group}" holds one current topic set with two topics')
def step_site(context, group):
    context.a13_staff = scenario_support.staff_of(group)
    context.a13_refusal = None
    _poisoned_aws(context)


def _run(context, words, arguments, group=None):
    staff = context.a13_staff
    if group:
        staff.site_admin = group == "admin"
    context.a13_refusal = None
    try:
        context.a13_answer = run_command(scenario_support.PERSON, BY_PATH[tuple(words.split())], arguments, staff=staff)
    except (ToolForbidden, InvalidArgument) as error:
        context.a13_refusal = str(error)
    finally:
        context.a13_restore_aws()


@when('the A13 person runs "{words}" from the set "{set_id}" titled "{title}"')
def step_create(context, words, set_id, title):
    _run(context, words, {"fromCategorySet": set_id, "title": title})


@when('the A13 person promotes the draft "{draft}" as an "{group}"')
def step_promote(context, draft, group):
    _run(context, "knowledge topics promote-draft", {"categorySet": draft}, group=group)


@when('the A13 person exports the set "{set_id}" as a category set')
def step_export(context, set_id):
    _run(context, "knowledge topics export-category-set", {"categorySet": set_id})


@then('the A13 answer says the draft "{draft}" holds {count:d} topics')
def step_created(context, draft, count):
    assert f"draft-create\t{draft}\t{count} topics" in context.a13_answer["text"], context.a13_answer


@then("the A13 site wrote the draft and no AWS service was reached")
def step_wrote(context):
    assert context.a13_staff.client.writes and not context.a13_aws_reached


@then("the A13 call is refused with a message that names the admin group")
def step_refused(context):
    assert context.a13_refusal and "admin group" in context.a13_refusal


@then('the A13 answer says the draft "{draft}" is current')
def step_current(context, draft):
    assert f"draft-promote\t{draft}\tcurrent" in context.a13_answer["text"], context.a13_answer


@then('the A13 answer holds a file that lists "{key}"')
def step_file(context, key):
    assert key in context.a13_answer["output"]
