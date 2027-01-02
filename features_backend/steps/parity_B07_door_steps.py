"""Steps for features_backend/references/parity-b07-door.feature: the verb through run_command, against the staff door's real frame on in-memory services. No network, login or AWS."""
import json
import os
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content.command_runner import Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.door_ops.door import STAFF_DOOR, run_door
from papyrus_content.door_ops.door_fakes import DoorWorld, door_event, person
from papyrus_content.tenant_context import build_event_tenant_context
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

WORDS = "reviews mark-submission-handled"
SURFACES = {"the command line": "cli", "the hosted tools": None}
SETTINGS_OF_ANOTHER_SITE = ("PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND")


class SiteWithAStaffDoor:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self):
        self.world = DoorWorld()
        self.world.add_submission("form-1")
        self.identity = person("ada", "admin")

    def get_record(self, model, record_id):
        return self.world.get_record(model, record_id)

    def graphql(self, query, variables=None):
        assert "staffOperation(" in query, query
        given_arguments = dict(variables)
        event = door_event(STAFF_DOOR, given_arguments.pop("op"), given_arguments.pop("input"), identity=self.identity, request_id=given_arguments.pop("requestId"), **given_arguments)
        return {"staffOperation": json.dumps(run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=self.world.services, log=self.world.logged.append))}


def _mark(context, principal, surface, *, site_admin=True, **arguments):
    staff = StaffReads(context.b07_door_site)
    staff.site_admin = site_admin
    staff.available_commands = frozenset({WORDS})
    if SURFACES[surface]:
        staff.through = SURFACES[surface]
    try:
        run_command(principal, WORDS, {"messageId": "form-1", **arguments}, staff=staff)
    except ToolForbidden as error:
        context.b07_door_refusal = str(error)


@given("a B07 door site with an open form submission")
def step_door_site(context):
    context.b07_door_site = SiteWithAStaffDoor()
    context.b07_door_refusal = None
    settings = mock.patch.dict(os.environ, {name: value for name, value in os.environ.items() if name not in SETTINGS_OF_ANOTHER_SITE}, clear=True)
    settings.start()
    context.add_cleanup(settings.stop)
    for name in ("client", "resource", "Session"):
        patch = mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS."))
        patch.start()
        context.add_cleanup(patch.stop)


@when("a B07 door admin marks the submission handled from {surface}")
def step_door_admin(context, surface):
    _mark(context, Principal("staff", "ada@example.test"), surface)


@when('a B07 door agent marks the submission handled on the instruction of "{name}"')
def step_door_agent(context, name):
    _mark(context, Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test"), "the hosted tools", onInstructionOf=name, quote="Mark that one done")


@when("a B07 door editor marks the submission handled from {surface}")
def step_door_editor(context, surface):
    context.b07_door_site.identity = person("edie", "editor")
    _mark(context, Principal("staff", "edie@example.test"), surface, site_admin=False)


@when("a B07 door account in no staff group marks the submission handled")
def step_door_no_group(context):
    context.b07_door_site.identity = person("rita")
    _mark(context, Principal("staff", "rita@example.test"), "the hosted tools", site_admin=False)


@then('the B07 door submission is handled by "{label}"')
def step_door_handled(context, label):
    submission = context.b07_door_site.world.messages["form-1"]
    assert context.b07_door_refusal is None, context.b07_door_refusal
    assert submission["status"] == "handled" and json.loads(submission["metadata"])["handledBy"] == label, submission


@then('the B07 door audit record says an agent followed "{name}"')
def step_door_audit(context, name):
    records = context.b07_door_site.world.records.values()
    assert records and all((record["actorKind"], record["onInstructionOf"]) == ("agent", name) for record in records), records


@then("the B07 door call is refused and nothing is written")
def step_door_refused(context):
    assert context.b07_door_refusal and context.b07_door_site.world.updates == [], context.b07_door_refusal
