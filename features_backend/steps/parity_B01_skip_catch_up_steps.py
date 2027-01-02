"""Steps for features_backend/agents/parity-b01-skip-catch-up.feature: the verbs through run_command, against the staff door's real frame on in-memory services. No network, login or AWS."""
import json
import os
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content.command_runner import Principal, ToolError, ToolForbidden
from papyrus_content.door_ops import b01
from papyrus_content.door_ops.door_fakes import AccountWithAMonitoringTable
from papyrus_content.parity.B01_door import CATCH_UP_WORDS, SKIP_TRIGGER_WORDS
from papyrus_content.parity.fixtures_for_tests._skip_and_catch_up_site import SETTINGS, SkipAndCatchUpSite
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

SURFACES = {"the command line": "cli", "the hosted tools": None}
GROUPS = {"editor": ("editor",), "admin": ("admin",), "account with no group": ()}
SETTINGS_OF_ANOTHER_SITE = ("PAPYRUS_GRAPHQL_AUTH", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND", b01.MONITORING_TABLE_ENVIRONMENT_VARIABLE)
PERSON = Principal("staff", "edie@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="edie@example.test")


def _skip(context, principal, surface):
    try:
        context.b01_skip_site.run(SKIP_TRIGGER_WORDS, principal, through=SURFACES[surface])
    except (ToolError, ToolForbidden) as error:
        context.b01_skip_refusal = str(error)


@given("a B01 skip site signed in as an {role}")
def step_skip_site(context, role):
    settings = {name: value for name, value in os.environ.items() if name not in SETTINGS_OF_ANOTHER_SITE}
    patches = [mock.patch.dict(os.environ, {**settings, **SETTINGS}, clear=True)]
    patches += [mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS.")) for name in ("client", "resource", "Session")]
    for patch in patches:
        patch.start()
        context.add_cleanup(patch.stop)
    context.b01_skip_site = SkipAndCatchUpSite(*GROUPS[role])
    context.b01_skip_item = context.b01_skip_site.table.add("1-A", "deferred")
    context.b01_skip_refusal = None


@given("the B01 skip site has spent its budget")
def step_skip_budget_spent(context):
    context.b01_skip_site.jobs.document["site"]["budget"]["amountUsd"] = 0


@given("the B01 skip site has no agents")
def step_skip_no_agents(context):
    context.b01_skip_site.jobs.has_a_queue = False


@given("the B01 skip account names its monitoring table in the monitoring stack's parameter")
def step_skip_account_names_table(context):
    site = context.b01_skip_site
    site.account = AccountWithAMonitoringTable({"/papyrus/monitoring/table-name": "papyrus-monitoring-MonitoringTable-EXAMPLE"}, rows=site.table)


@given("the B01 skip account has no monitoring table")
def step_skip_account_without_table(context):
    context.b01_skip_site.account = AccountWithAMonitoringTable({}, rows=context.b01_skip_site.table)


@when("the B01 skip caller skips the waiting item from {surface}")
def step_skip_item(context, surface):
    _skip(context, PERSON, surface)


@when("a B01 skip agent skips the waiting item")
def step_skip_item_as_agent(context):
    _skip(context, AGENT, "the hosted tools")


@when("the B01 skip caller asks what the agent missed")
def step_skip_ask_missed(context):
    context.b01_skip_answer = context.b01_skip_site.run(CATCH_UP_WORDS, PERSON)


@when("the B01 skip caller sends the agent what it missed")
def step_skip_send_missed(context):
    context.b01_skip_answer = context.b01_skip_site.run(CATCH_UP_WORDS, PERSON, send=True)


@then('the B01 skip item is skipped by "{label}"')
def step_skip_item_skipped(context, label):
    assert context.b01_skip_refusal is None, context.b01_skip_refusal
    assert (context.b01_skip_item["status"], context.b01_skip_item["skippedBy"]) == ("skipped", label), context.b01_skip_item


@then('the B01 skip door read only the parameter "{name}"')
def step_skip_parameter_read(context, name):
    account = context.b01_skip_site.account
    assert account.parameters_read == [name] and account.tables_opened == ["papyrus-monitoring-MonitoringTable-EXAMPLE"], account.parameters_read


@then('the B01 skip call is refused saying "{words}"')
def step_skip_refused(context, words):
    assert context.b01_skip_refusal and words in context.b01_skip_refusal, context.b01_skip_refusal


@then("the B01 skip item still waits")
def step_skip_item_waits(context):
    assert context.b01_skip_item["status"] == "deferred" and context.b01_skip_site.table.updates == []


@then("the B01 skip answer lists one missed wake and nothing was started")
def step_skip_answer_lists(context):
    wakes = json.loads(context.b01_skip_answer["text"])["result"]["wakes"]
    assert len(wakes) == 1 and wakes[0]["sent"] is False and context.b01_skip_site.sent == [], wakes


@then('the B01 skip answer refuses, saying "{words}", and nothing was started')
def step_skip_answer_refuses(context, words):
    answer = context.b01_skip_answer
    assert answer["exitCode"] == 2 and words in json.loads(answer["text"])["error"]["message"], answer
    assert context.b01_skip_site.sent == []


@then('the B01 skip answer exits with 1, saying "{words}", and nothing was started')
def step_skip_answer_exits_with_1(context, words):
    answer = context.b01_skip_answer
    assert answer["exitCode"] == 1 and words in json.loads(answer["text"])["error"]["message"], answer
    assert context.b01_skip_site.sent == []


@then('the B01 skip answer names the job run "{run_id}"')
def step_skip_answer_names_run(context, run_id):
    answer = context.b01_skip_answer
    assert answer["exitCode"] == 0 and json.loads(answer["text"])["result"]["job"]["runId"] == run_id, answer
    assert context.b01_skip_site.sent == []


@when("the B01 skip site's runner takes the job")
def step_skip_runner_takes_job(context):
    context.b01_skip_site.deliver_the_job()


@then("the agent of the B01 skip site is started once")
def step_skip_agent_started_once(context):
    assert len(context.b01_skip_site.sent) == 1, context.b01_skip_site.sent


@then('the B01 skip job "{run_id}" ended as "{reason}" and nothing was started')
def step_skip_job_ended(context, run_id, reason):
    assert context.b01_skip_site.world.runs[run_id]["outcomeReason"] == reason, context.b01_skip_site.world.runs
    assert context.b01_skip_site.sent == []
