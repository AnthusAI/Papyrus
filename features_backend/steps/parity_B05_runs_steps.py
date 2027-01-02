"""Steps for features_backend/knowledge/parity-b05-runs.feature: the real verbs and the real staff door on an in-memory site and ledger. No network, login or AWS."""
import os
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content.command_runner import ToolForbidden
from papyrus_content.door_ops import b05 as door_operation
from papyrus_content.door_ops.b05_test import LEDGER_PARAMETER, QueryOnlyLedger, ledger_name
from papyrus_content.door_ops.door_fakes import person
from papyrus_content.knowledge_cloud import runs as direct_listing
from papyrus_content.parity import B05
from papyrus_content.parity.B05_test import (
    ADMIN_PERSON, EDITOR_PERSON, OPERATOR, RUN_ID, SiteWithTheRealStaffDoor, printed_by_the_direct_command, run, site_with_a_run, stages, two_runs,
)
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

SURFACES = {"the command line": "cli", "the hosted tools": None}
CALLERS = {"editor": (EDITOR_PERSON, ("editor",)), "admin": (ADMIN_PERSON, ("admin",)), "account with no group": (EDITOR_PERSON, ())}
SETTINGS_OF_ANOTHER_SITE = ("PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND")


def _until_the_scenario_ends(context, patch):
    patch.start()
    context.add_cleanup(patch.stop)


def _call(context, *arguments, **options):
    context.b05_runs_answer = context.b05_runs_refusal = None
    try:
        context.b05_runs_answer = run(*arguments, **options)
    except ToolForbidden as error:
        context.b05_runs_refusal = str(error)


def _list(context, role, surface, publication="example"):
    principal, groups = CALLERS[role]
    context.b05_runs_site = SiteWithTheRealStaffDoor(person("edie", *groups))
    _call(context, principal, context.b05_runs_site, through=SURFACES[surface], site_admin=role == "admin", site=publication)


@given("a B05 runs site whose ledger holds two runs of its own and one of another publication")
def step_ledger(context):
    context.b05_runs_ledger = QueryOnlyLedger(two_runs())
    kept = {name: value for name, value in os.environ.items() if name not in SETTINGS_OF_ANOTHER_SITE}
    _until_the_scenario_ends(context, mock.patch.dict(os.environ, {**kept, door_operation.LEDGER_PARAMETER_ENVIRONMENT_VARIABLE: LEDGER_PARAMETER,
                                                                   door_operation.LEDGER_PUBLICATION_ENVIRONMENT_VARIABLE: "example"}, clear=True))
    _until_the_scenario_ends(context, mock.patch.object(door_operation, "published_ledger_table_name", lambda name: ledger_name("example")))
    _until_the_scenario_ends(context, mock.patch.object(door_operation, "run_ledger_table", lambda name: context.b05_runs_ledger))
    for name in ("client", "resource", "Session"):
        _until_the_scenario_ends(context, mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS.")))


@when("a B05 runs {role} lists the runs from {surface}")
def step_list(context, role, surface):
    _list(context, role, surface)


@when("a B05 runs editor lists the runs of another publication")
def step_list_another(context):
    _list(context, "editor", "the hosted tools", publication="another")


@when("a B05 runs operator lists the runs with AWS credentials")
def step_list_directly(context):
    context.b05_runs_site = SiteWithTheRealStaffDoor(person("ada", "admin"))
    _until_the_scenario_ends(context, mock.patch.dict(os.environ, {"PAPYRUS_GRAPHQL_AUTH": "iam"}))
    _until_the_scenario_ends(context, mock.patch.object(direct_listing, "ledger_table", lambda site, region, table: context.b05_runs_ledger))
    _call(context, OPERATOR, context.b05_runs_site, through="cli", site="example")


@then("the B05 runs listing is what the direct command prints and names no other publication")
def step_same_listing(context):
    assert context.b05_runs_answer, context.b05_runs_refusal
    text = context.b05_runs_answer["text"]
    assert text == printed_by_the_direct_command(context.b05_runs_ledger) and "$" in text and "theirs" not in text, text


@then('the B05 runs call is refused with "{words}" and the ledger is not read')
def step_refused_unread(context, words):
    assert words in (context.b05_runs_refusal or ""), context.b05_runs_refusal
    assert context.b05_runs_ledger.queries == 0


@then("the B05 runs door was never asked")
def step_no_door(context):
    assert context.b05_runs_site.door_calls == []


@given("a B05 runs site with a run that made two Items")
def step_run_with_items(context):
    context.b05_runs_site = site_with_a_run()
    context.b05_runs_stages_before = stages(context.b05_runs_site)


@when("a B05 runs {role} undoes the run")
def step_undo(context, role):
    _call(context, CALLERS[role][0], context.b05_runs_site, B05.UNDO_WORDS, site_admin=role == "admin", runId=RUN_ID, apply=True)


@then('the B05 runs call is refused with "{words}" and no Item changed')
def step_refused_unchanged(context, words):
    assert words in (context.b05_runs_refusal or "") and stages(context.b05_runs_site) == context.b05_runs_stages_before, context.b05_runs_refusal


@then("the B05 runs Items are retired and the page a person made stays live")
def step_retired(context):
    assert stages(context.b05_runs_site) == {"one": "retired", "two": "retired", "person": "published"}, context.b05_runs_refusal
