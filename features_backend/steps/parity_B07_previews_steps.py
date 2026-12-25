"""Steps for features_backend/references/parity-B07-previews.feature: the command, the staff door's real frame and its operation on in-memory services. No network, login or AWS."""
import json
import os
from unittest import mock

from behave import given, then, when

from papyrus_content.command_runner import Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.door_ops import b07
from papyrus_content.door_ops.door import STAFF_DOOR, run_door
from papyrus_content.door_ops.door_fakes import DoorWorld, door_event, person
from papyrus_content.images.safe_fetch import FetchRefused
from papyrus_content.link_exploration import Exploration, PageMetadata
from papyrus_content.parity.audit import audit_captured
from papyrus_content.tenant_context import build_event_tenant_context

WORDS = "references enrich-images"
EDITOR_PERSON = Principal("staff", "ed@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")


class SiteBehindTheStaffDoor:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, world):
        self.world, self.identity = world, person("ed", "editor")

    def list_records(self, model, **_):
        return list((self.world.references if model == "Reference" else self.world.attachments).values())

    def graphql(self, query, variables=None):
        assert "staffOperation(" in query, query
        event = door_event(STAFF_DOOR, variables["op"], variables["input"], identity=self.identity, request_id=variables["requestId"], actorKind=variables["actorKind"])
        return {"staffOperation": json.dumps(run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=self.world.services, log=self.world.logged.append))}


def _ask(context, principal, through=None, **arguments):
    staff = StaffReads(context.b07_preview_site)
    staff.site_admin = False
    staff.available_commands = frozenset({WORDS})
    if through:
        staff.through = through
    context.b07_preview_answer = context.b07_preview_refusal = None
    with audit_captured() as context.b07_preview_records:
        try:
            context.b07_preview_answer = run_command(principal, WORDS, arguments, staff=staff)
        except ToolForbidden as error:
            context.b07_preview_refusal = str(error)


@given("a B07 preview site with one Reference whose page declares a picture")
def step_preview_site(context):
    context.b07_preview_world = DoorWorld()
    context.b07_preview_world.add_reference("ref-1")
    context.b07_preview_site = SiteBehindTheStaffDoor(context.b07_preview_world)
    kept = {name: value for name, value in os.environ.items() if name not in ("PAPYRUS_TENANT_ID", "PAPYRUS_TENANCY_MODE", "PAPYRUS_SINGLE_PUBLICATION_BACKEND", "PAPYRUS_GRAPHQL_AUTH")}
    page = Exploration(True, "https://ref-1.example.org/page", metadata=PageMetadata("https://pictures.example.org/a.png", "A dek", "Example News"))
    for patch in (mock.patch.dict(os.environ, kept, clear=True), mock.patch.object(b07, "read_page", return_value=page), mock.patch.object(b07, "picture_type_at", return_value="image/png")):
        patch.start()
        context.add_cleanup(patch.stop)


@given("the B07 preview picture is refused by the safe fetch")
def step_preview_refused_picture(context):
    patch = mock.patch.object(b07, "picture_type_at", side_effect=FetchRefused("not a picture"))
    patch.start()
    context.add_cleanup(patch.stop)


@when("a B07 preview is asked for by an editor from {surface}")
def step_preview_editor(context, surface):
    _ask(context, EDITOR_PERSON, through="cli" if surface == "the command line" else None)


@when("a B07 preview dry run is asked for by an editor")
def step_preview_dry_run(context):
    _ask(context, EDITOR_PERSON, dryRun=True)


@when("a B07 preview is asked for with a reader's token")
def step_preview_reader(context):
    context.b07_preview_site.identity = person("rita", "reader")
    _ask(context, EDITOR_PERSON)


@when("a B07 preview is asked for by an agent of an editor")
def step_preview_agent(context):
    _ask(context, EDITOR_AGENT)


@then('the B07 preview answer mentions "{text}"')
def step_preview_mentions(context, text):
    assert context.b07_preview_answer and text in context.b07_preview_answer["text"], (context.b07_preview_answer, context.b07_preview_refusal)


@then('the B07 preview site stored one attachment with role "{role}" and sort key "{sort_key}"')
def step_preview_stored(context, role, sort_key):
    [(kind, row)] = context.b07_preview_world.attachment_writes
    assert (kind, row["role"], row["sortKey"]) == ("create", role, sort_key)


@then("the B07 preview site stored no attachment")
def step_preview_nothing(context):
    assert context.b07_preview_world.attachment_writes == []


@then('the B07 preview call is refused mentioning "{text}"')
def step_preview_call_refused(context, text):
    assert context.b07_preview_refusal and text in context.b07_preview_refusal, context.b07_preview_refusal


@then('the B07 preview records name "{name}" and say an agent asked')
def step_preview_records(context, name):
    assert context.b07_preview_records[0]["person"] == name and context.b07_preview_records[0]["actorKind"] == "agent"
    assert {record["actorKind"] for record in context.b07_preview_world.records.values()} == {"agent"}
