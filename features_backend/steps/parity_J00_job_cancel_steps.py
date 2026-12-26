"""Steps for features_backend/agents/parity-j00-job-cancel.feature: the verb through run_command, against the staff door's real frame on in-memory services. No network, login or AWS."""
import os
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content.command_runner import Principal, StaffReads, run_command
from papyrus_content.job_kinds.fakes import ADMIN_PERSON, EXAMPLE_KINDS
from papyrus_content.parity.J00_job_cancel import CANCEL_WORDS
from papyrus_content.parity.fixtures_for_tests._skip_and_catch_up_site import SETTINGS, SkipAndCatchUpSite
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

SURFACES = {"the command line": "cli", "the hosted tools": None}
SETTINGS_OF_ANOTHER_SITE = ("PAPYRUS_GRAPHQL_AUTH", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND")
PERSON = Principal("staff", "edie@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="edie@example.test")


def _cancel(context, principal, through=None, **arguments):
    site = context.j00_site
    staff = StaffReads(site)
    staff.site_admin = "admin" in site.groups
    staff.available_commands = frozenset({CANCEL_WORDS})
    if through:
        staff.through = through
    with site.connected():
        context.j00_answer = run_command(principal, CANCEL_WORDS, {"run": context.j00_run, "reason": "Not needed", **arguments}, staff=staff)


@given("a J00 cancel site signed in as an {role}")
def step_site(context, role):
    settings = {name: value for name, value in os.environ.items() if name not in SETTINGS_OF_ANOTHER_SITE}
    patches = [mock.patch.dict(os.environ, {**settings, **SETTINGS}, clear=True)]
    patches += [mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS.")) for name in ("client", "resource", "Session")]
    for patch in patches:
        patch.start()
        context.add_cleanup(patch.stop)
    context.j00_site = SkipAndCatchUpSite(role)
    context.j00_site.jobs.kinds = dict(EXAMPLE_KINDS)


@given('the J00 cancel site has a queued "{kind}" job')
def step_queued(context, kind):
    context.j00_site.jobs.start(kind, {"word": "one"}, ADMIN_PERSON)
    context.j00_run = f"job-{kind}-000001"


@given("the J00 cancel job is running")
def step_running(context):
    context.j00_site.jobs.world.runs[context.j00_run]["runStatus"] = "running"


@when("the J00 cancel caller cancels the job from {surface}")
def step_cancel(context, surface):
    _cancel(context, PERSON, through=SURFACES[surface])


@when("the J00 cancel agent cancels the job without a quote")
def step_agent_without_quote(context):
    _cancel(context, AGENT)


@when("the J00 cancel agent cancels the job quoting an instruction")
def step_agent_with_quote(context):
    _cancel(context, AGENT, onInstructionOf="edie@example.test", quote="Cancel the rebuild")


@then('the J00 cancel answer exits 0 and starts with "{start}"')
def step_answer_ok(context, start):
    assert context.j00_answer["exitCode"] == 0 and context.j00_answer["text"].startswith(start.replace("\\t", "\t")), context.j00_answer


@then("the J00 cancel answer exits 2")
def step_answer_refused(context):
    assert context.j00_answer["exitCode"] == 2, context.j00_answer


@then('the J00 cancel run ended as canceled by "{who}"')
def step_ended(context, who):
    run = context.j00_site.jobs.world.runs[context.j00_run]
    assert run["outcomeReason"] == "canceled" and who in run["resultSummary"], run


@then("the J00 cancel run records a cancel request")
def step_requested(context):
    assert context.j00_site.jobs.world.runs[context.j00_run]["outcomeReason"] == "cancel_requested"


@then("the J00 cancel run is still queued")
def step_queued_still(context):
    assert context.j00_site.jobs.world.runs[context.j00_run]["runStatus"] == "queued"
