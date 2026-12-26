"""Steps for features_backend/knowledge/parity-knowledge-run-start.feature: the real verb, door and runner path over a site in memory. No network, login or AWS."""
import json
import os
from decimal import Decimal
from unittest import mock

from behave import given, then, when

from papyrus_content.command_runner import InvalidArgument, Principal, ToolForbidden
from papyrus_content.door_ops.door_fakes import SITE
from papyrus_content.job_kinds.fakes import ADMIN_PERSON, KNOWLEDGE_RUN_ARN
from papyrus_content.parity.fixtures_for_tests._knowledge_run_site import KnowledgeRunSite
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

PERSON = Principal("staff", "ada@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
RUN_ID = "job-knowledge-run-000001"
SETTINGS_OF_ANOTHER_SITE = ("PAPYRUS_GRAPHQL_AUTH", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND")


def _site(context, **options):
    kept = {name: value for name, value in os.environ.items() if name not in SETTINGS_OF_ANOTHER_SITE}
    patch = mock.patch.dict(os.environ, kept, clear=True)
    patch.start()
    context.add_cleanup(patch.stop)
    context.knowledge_start_site, context.knowledge_start_answer, context.knowledge_start_refusal = KnowledgeRunSite("admin", **options), None, None


def _ask(context, principal, **arguments):
    try:
        context.knowledge_start_answer = context.knowledge_start_site.run(principal, **arguments)
    except (ToolForbidden, InvalidArgument) as refusal:
        context.knowledge_start_refusal = refusal


def _run(context):
    return context.knowledge_start_site.jobs.world.runs[RUN_ID]


@given("a knowledge run start site")
def step_site(context):
    _site(context)


@given("a knowledge run start site with a budget of ${budget}")
def step_site_with_budget(context, budget):
    _site(context, budget_usd=budget)


@given("a knowledge run start site that has no pipeline")
def step_site_without_pipeline(context):
    _site(context)
    context.knowledge_start_site.jobs.step_functions.state_machines.clear()


@when("a knowledge run start admin starts the run")
def step_admin_starts(context):
    _ask(context, PERSON)


@when("a knowledge run start admin asks for a dry run")
def step_admin_dry_run(context):
    _ask(context, PERSON, dryRun=True)


@when("a knowledge run start editor starts the run")
def step_editor_starts(context):
    context.knowledge_start_site = KnowledgeRunSite("editor")
    _ask(context, PERSON)


@when("a knowledge run start agent starts the run without a quote")
def step_agent_starts(context):
    _ask(context, AGENT)


@when("the knowledge run start runner takes the wake")
def step_runner(context):
    context.knowledge_start_site.jobs.deliver()


@when('the knowledge run start runner takes the wake with "{name}" added to its input')
def step_runner_forged(context, name):
    context.knowledge_start_site.jobs.deliver(change=lambda body: body["request"]["job"]["input"].update({name: "another-site"}))


@when('the knowledge run start pipeline ends as "{status}" having cost ${cost}')
def step_pipeline_ends(context, status, cost):
    _run(context).update(usage=json.dumps({"calls": 4, "unpricedCalls": 0}), costUsd=float(cost))
    context.knowledge_start_site.jobs.step_functions.end_all(status)


@when('the knowledge run start pipeline ends as "{status}" with no cost recorded')
def step_pipeline_ends_silently(context, status):
    context.knowledge_start_site.jobs.step_functions.end_all(status)


@when("the knowledge run start timer comes")
def step_timer(context):
    context.knowledge_start_site.jobs.fire_timer()


@then("the knowledge run start pipeline of the site was started once with only its publication")
def step_started_once(context):
    assert context.knowledge_start_site.jobs.step_functions.start_calls == [{"stateMachineArn": KNOWLEDGE_RUN_ARN, "name": RUN_ID, "input": json.dumps({"publication": SITE})}]


@when("a knowledge run start admin cancels the run")
def step_admin_cancels(context):
    assert context.knowledge_start_site.jobs.cancel(RUN_ID, ADMIN_PERSON)["result"]["cancelRequested"] is True


@when("the knowledge run start run passes its time limit")
def step_time_passes(context):
    _run(context)["startedAt"] = "2026-01-01T00:00:00Z"


@then('the knowledge run start pipeline of the run was stopped once as "{cause}"')
def step_stopped_once(context, cause):
    execution = f"{KNOWLEDGE_RUN_ARN.replace(':stateMachine:', ':execution:')}:{RUN_ID}"
    assert context.knowledge_start_site.jobs.step_functions.stop_calls == [{"executionArn": execution, "cause": cause}]


@then("the knowledge run start pipeline was never started")
def step_never_started(context):
    assert context.knowledge_start_site.jobs.step_functions.start_calls == []


@then('the knowledge run start run is "{status}" and ${counted} counts against the budget')
def step_run_is(context, status, counted):
    assert _run(context)["runStatus"] == status, _run(context)
    assert context.knowledge_start_site.jobs.committed_usd() == Decimal(counted)


@then('the knowledge run start run ended because "{reason}"')
def step_run_reason(context, reason):
    assert _run(context)["outcomeReason"] == reason


@then('the knowledge run start answer says "{words}"')
def step_answer_says(context, words):
    assert words in context.knowledge_start_answer["text"], context.knowledge_start_answer


@then("the knowledge run start is refused")
def step_refused(context):
    assert context.knowledge_start_refusal is not None and context.knowledge_start_answer is None


@then("no knowledge run start run was made")
def step_no_run(context):
    jobs = context.knowledge_start_site.jobs
    assert jobs.world.runs == {} and jobs.messages == []
