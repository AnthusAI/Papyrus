"""Steps for features_backend/stories/parity-a08.feature: the Story tools moved by work item A08, with a fake site client and AWS made unreachable."""
import types

from behave import given, then, when

from papyrus_content import command_registry, story_commands
from papyrus_content.command_runner import InvalidArgument, Principal, ToolForbidden
from papyrus_content.parity.audit import audit_captured

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")


class SiteClient:
    def __init__(self, name):
        self.name, self.tenant_id = name, None

    def list_published_item_summaries(self):
        return []


def _handler(words):
    verb = next(verb for verb in command_registry.GRAMMAR if verb.words == words)
    return command_registry.PARITY.handlers[verb.command.handler]


def _staff(context):
    return types.SimpleNamespace(client=context.site_client, site_admin=context.is_admin, through="hosted", local_inputs={})


def _sign_in(context, *, admin):
    import boto3

    def refuse(*args, **kwargs):
        raise AssertionError("a moved Story tool reached AWS")

    context.boto3_originals = (boto3.client, boto3.resource)
    boto3.client = boto3.resource = refuse
    context.add_cleanup(lambda: setattr(boto3, "client", context.boto3_originals[0]) or setattr(boto3, "resource", context.boto3_originals[1]))
    context.site_client, context.is_admin, context.refusal, context.answer, context.records = SiteClient("alice"), admin, None, None, []


@given("a signed-in editor on a site that cannot reach AWS")
def step_editor(context):
    _sign_in(context, admin=False)


@given("a signed-in admin on a site that cannot reach AWS")
def step_admin(context):
    _sign_in(context, admin=True)


@when('the editor measures the draft "{text}" in English')
def step_measure(context, text):
    context.answer = _handler("stories measure-text")(_staff(context), EDITOR_PERSON, language="en", body=text, json=True)


@then("the Story tool answer succeeds and reports {words:d} words")
def step_measured(context, words):
    assert context.answer["exitCode"] == 0 and context.answer["json"]["ok"] is True, context.answer
    assert context.answer["json"]["measure"]["size"]["units"] == words


@when('the editor repairs the versions of the Story "{story}"')
def step_editor_repairs(context, story):
    with audit_captured() as records:
        try:
            _handler("stories repair-versions")(_staff(context), EDITOR_PERSON, story=story)
        except ToolForbidden as error:
            context.refusal = str(error)
    context.records = records


@then("the call is refused as for the site's admin group")
def step_admin_refusal(context):
    assert context.refusal and "is for the site's admin group" in context.refusal


@then('the record of who acted names the person "{person}" as refused')
def step_refused_record(context, person):
    assert context.records[-1]["person"] == person and context.records[-1]["outcome"] == "refused"


@when('the admin\'s agent repairs the versions of the Story "{story}" on the instruction of "{who}" quoting "{quote}"')
def step_agent_repairs(context, story, who, quote):
    context.seen = []
    original = story_commands.repair_story_versions
    story_commands.repair_story_versions = lambda client, lineage, apply: context.seen.append(client.name) or []
    context.add_cleanup(lambda: setattr(story_commands, "repair_story_versions", original))
    with audit_captured() as records:
        context.answer = _handler("stories repair-versions")(_staff(context), ADMIN_AGENT, story=story, onInstructionOf=who, quote=quote)
    context.records = records


@then("the repair runs on the admin's own client")
def step_own_client(context):
    assert context.seen == ["alice"] and context.answer["exitCode"] == 0


@then('the record of who acted names the agent "{agent}" for the person "{person}" on the instruction of "{who}"')
def step_agent_record(context, agent, person, who):
    record = context.records[-1]
    assert (record["agentSubject"], record["person"], record["onInstructionOf"], record["outcome"]) == (agent, person, who, "done")


@when('the editor lists link problems with the flag "{flag}" on the hosted tools')
def step_flag(context, flag):
    try:
        _handler("stories list-link-problems")(_staff(context), EDITOR_PERSON, **{flag: "x"})
    except InvalidArgument as error:
        context.refusal = str(error)


@then("the Story tool call is refused as not available on the hosted tools")
def step_not_available(context):
    assert context.refusal and "is not available on the hosted tools" in context.refusal
