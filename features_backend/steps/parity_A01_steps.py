"""Steps for features_backend/agents/parity-A01.feature: the review verbs run through run_command on a fake site that enforces the group rules, with no AWS."""
import sys

from behave import given, then, when

from papyrus_content import command_registry
from papyrus_content.command_runner import Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.parity.A01_test import FakeSite

PERSON = Principal("staff", "ed@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")


class PoisonedAws:
    def __getattr__(self, name):
        raise AssertionError("boto3 was used")


def _run(context, words, principal=PERSON, **arguments):
    verb = next(verb for verb in command_registry.GRAMMAR if verb.words == words)
    staff = StaffReads(client=context.site)
    staff.site_admin = context.site.admin
    return run_command(principal, verb, arguments, staff=staff)


@given('a review parity site with the signed-in role "{role}"')
def step_site(context, role):
    context.saved_boto3 = sys.modules.get("boto3")
    sys.modules["boto3"] = PoisonedAws()
    context.add_cleanup(lambda: sys.modules.__setitem__("boto3", context.saved_boto3) if context.saved_boto3 else sys.modules.pop("boto3", None))
    context.site = FakeSite(admin=role == "admin")
    context.refusal = None


def _raise(context, principal, mode, story, **extra):
    answer = _run(context, "reviews raise", principal, subjectType="story", subjectId=story, mode=mode, reason="Check it", json=True, **extra)
    context.request_id = answer["json"]["result"]["id"]
    return answer


@when('the person raises a flag review about the story "{story}"')
def step_raise(context, story):
    _raise(context, PERSON, "flag", story)


@when('the agent of the person raises a flag review about the story "{story}"')
def step_agent_raise(context, story):
    _raise(context, AGENT, "flag", story)


@when("the person withdraws that review request")
def step_withdraw(context):
    _run(context, "reviews withdraw", id=context.request_id)


@when('the person raises a soft review about the story "{story}" and waits on the hosted tools')
def step_wait(context, story):
    _raise(context, PERSON, "soft_review", story)
    context.waited = _run(context, "reviews wait", id=context.request_id, maxWaitSeconds=0, json=True)


@when("the person sets the recipients to the admin role")
def step_set(context):
    try:
        _run(context, "reviews set-recipients", scope="default", roles="admin")
    except ToolForbidden as refusal:
        context.refusal = str(refusal)


@when("the person shows the recipients")
def step_show(context):
    context.shown = _run(context, "reviews show-recipients", json=True)["json"]["result"]


@then("the review request on the site is withdrawn")
def step_is_withdrawn(context):
    assert context.site.tables["ReviewRequest"][context.request_id]["state"] == "withdrawn"


@then('the review request was raised by "{name}"')
def step_raised_by(context, name):
    assert context.site.tables["ReviewRequest"][context.request_id]["raisedBy"] == name, context.site.tables["ReviewRequest"][context.request_id]["raisedBy"]


@then("the wait answers pending")
def step_pending(context):
    assert context.waited["json"]["result"]["outcome"] == "pending", context.waited


@then("the call is refused as for the admin group")
def step_refused(context):
    assert context.refusal and "admin group" in context.refusal, context.refusal


@then('the recipient roles are "{roles}"')
def step_roles(context, roles):
    assert context.shown["roles"] == roles.split(","), context.shown
