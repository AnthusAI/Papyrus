"""Steps for features_backend/knowledge/parity-b09.feature: the real verb on an in-memory site. No network, login or AWS."""
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content.command_runner import InvalidArgument, ToolForbidden
from papyrus_content.parity import B09
from papyrus_content.parity.audit import audit_captured
from papyrus_content.parity.B09_test import (
    ADMIN_AGENT, ADMIN_PERSON, EDITOR_PERSON, ENTITIES, INSTRUCTION, NO_GROUP_PERSON, nodes, run, site,
)

SURFACES = {"the command line": "cli", "the hosted tools": None}
CALLERS = {"admin": (ADMIN_PERSON, True), "editor": (EDITOR_PERSON, False), "account with no group": (NO_GROUP_PERSON, False)}


def _until_the_scenario_ends(context, patch):
    patch.start()
    context.add_cleanup(patch.stop)


def _call(context, principal, *, site_admin=True, through=None, **arguments):
    context.b09_answer = context.b09_refusal = None
    if through == "cli":
        entities = context.b09_folder / "entities.json"
        entities.write_text(ENTITIES)
        arguments["local_inputs"] = {"entities": str(entities)}
    else:
        arguments.setdefault("entitiesText", ENTITIES)
    try:
        context.b09_answer = run(principal, context.b09_site, through=through, site_admin=site_admin, skipFrontMatter=True, **arguments)
    except (ToolForbidden, InvalidArgument) as error:
        context.b09_refusal = str(error)


@given("a B09 site with one published Story and a run that names one Concept")
def step_site(context):
    import tempfile
    from pathlib import Path

    context.b09_site = site()
    folder = tempfile.TemporaryDirectory()
    context.add_cleanup(folder.cleanup)
    context.b09_folder = Path(folder.name)
    for name in ("client", "resource", "Session"):
        _until_the_scenario_ends(context, mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS.")))


@when("a B09 admin previews the run from {surface}")
def step_preview(context, surface):
    _call(context, ADMIN_PERSON, through=SURFACES[surface])


@when("a B09 admin imports the run from {surface}")
def step_import(context, surface):
    _call(context, ADMIN_PERSON, through=SURFACES[surface], apply=True)


@when("a B09 non-admin {role} imports the run from the hosted tools")
def step_import_as(context, role):
    principal, site_admin = CALLERS[role]
    _call(context, principal, site_admin=site_admin, apply=True)


@when("a B09 admin's agent imports the run without quoting anyone")
def step_agent_without_a_quote(context):
    _call(context, ADMIN_AGENT, apply=True)


@when("a B09 admin's agent imports the run quoting the admin")
def step_agent_with_a_quote(context):
    with audit_captured() as records:
        _call(context, ADMIN_AGENT, apply=True, **INSTRUCTION)
    context.b09_records = records


@when("a B09 admin asks the hosted tools to import the run into another tenant")
def step_another_tenant(context):
    _call(context, ADMIN_PERSON, apply=True, tenant="another")


@when("a B09 admin asks the hosted tools to import the run with a ledger file")
def step_ledger_file(context):
    _call(context, ADMIN_PERSON, apply=True, monitorLedger="/tmp/ledger.json")


@then("the B09 preview says it is a dry run and nothing was written")
def step_dry_run(context):
    assert context.b09_answer and "dry-run" in context.b09_answer["text"] and context.b09_site.writes == [], context.b09_refusal


@then("the B09 site holds the Concept the run named")
def step_concept(context):
    assert nodes(context.b09_site) == ["Tern 3"], context.b09_refusal


@then('the B09 call is refused with "{words}" and nothing was written')
def step_refused(context, words):
    assert words in (context.b09_refusal or "") and context.b09_site.writes == [], context.b09_refusal


@then("the B09 audit record names the admin, the agent and the quote")
def step_audit(context):
    [record] = context.b09_records
    assert (record["person"], record["agentSubject"], record["onInstructionOf"], record["quote"], record["outcome"]) == ("ada@example.test", "agent-1", "Ada", "Import the run", "done")
