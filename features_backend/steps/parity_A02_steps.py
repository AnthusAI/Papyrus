"""Steps for features_backend/agents/parity-A02.feature: the moved assignment verbs on a fake site. No network, login or AWS."""
from behave import given, then, when

from papyrus_content.command_registry import PARITY
from papyrus_content.parity.A02 import MOVED
from papyrus_content.parity.A02_test import EDITOR_AGENT, EDITOR_PERSON, FakeSite, run_hosted
from papyrus_content.parity.audit import audit_captured


@given("a site that holds one open Assignment and answers the data API's status mutations")
def step_site(context):
    context.assignment_site = FakeSite()


@when('an editor runs "{words}" on the assignment-status fixture through the hosted tools')
def step_run(context, words):
    context.assignment_answer = run_hosted(words, principal=EDITOR_PERSON, site=context.assignment_site, assignment="assignment-7")


@then('the assignment-status answer reads "{text}"')
def step_reads(context, text):
    assert context.assignment_answer["text"] == text.replace("\\t", "\t") + "\n", context.assignment_answer


@then('the assignment-status answer ends with "{text}"')
def step_ends(context, text):
    assert context.assignment_answer["text"].endswith(text.replace("\\t", "\t") + "\n"), context.assignment_answer


@then("the site was asked once for that Assignment on the caller's own client")
def step_asked(context):
    assert [request["assignmentId"] for request in context.assignment_site.requests] == ["assignment-7"]


@when("an agent of an editor claims the Assignment through the hosted tools")
def step_agent(context):
    with audit_captured() as records:
        run_hosted("assignments claim", principal=EDITOR_AGENT, site=context.assignment_site, assignment="assignment-7")
    context.assignment_records = records


@then('the assignment audit record names the person "{person}" and the agent "{agent}"')
def step_record(context, person, agent):
    record = context.assignment_records[0]
    assert (record["person"], record["agentSubject"], record["actorKind"]) == (person, agent, "agent"), record


@then("every moved assignment verb is withheld on a shared stack and on a tenant backend")
def step_withheld(context):
    assert set(MOVED) <= PARITY.withheld_words(shared_stack=True, tenant=None, single_publication=False)
    assert set(MOVED) <= PARITY.withheld_words(shared_stack=False, tenant="acme", single_publication=False)
