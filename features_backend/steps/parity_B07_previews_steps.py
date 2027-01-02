"""Steps for features_backend/references/parity-b07-previews.feature: the command, the staff door's real frame and its operation on in-memory services. No network, login or AWS."""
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
from papyrus_content.reference_curation_store import CurationError, correct_reference_capture
from papyrus_content.reference_feed_keys import CARD_FIELDS
from papyrus_content.tenant_context import build_event_tenant_context
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

WORDS = "references enrich-images"
EDITOR_PERSON = Principal("staff", "ed@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")


class ContentActionsRights:
    """The site's own function's client: it reads the door world's rows and records what it writes on a Reference."""

    def __init__(self, world):
        self.world, self.reference_updates = world, []
        self.get_record = world.get_record

    def list_reference_attachments_by_lineage(self, lineage_id):
        return [dict(row) for row in self.world.attachments.values() if row["referenceLineageId"] == lineage_id]

    def update_record(self, model, payload):
        assert model == "Reference", model
        self.reference_updates.append(dict(payload))
        self.world.references[payload["id"]].update(payload)


class SiteBehindTheStaffDoor:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, world):
        self.world, self.identity = world, person("ed", "editor")
        self.content_actions, self.card_refresh_fails = ContentActionsRights(world), False

    def list_records(self, model, **_):
        return list((self.world.references if model == "Reference" else self.world.attachments).values())

    def graphql(self, query, variables=None):
        if "correctReferenceCapture(" in query:
            return {"correctReferenceCapture": json.dumps(self.correct(json.loads(variables["input"])))}
        assert "staffOperation(" in query, query
        event = door_event(STAFF_DOOR, variables["op"], variables["input"], identity=self.identity, request_id=variables["requestId"], actorKind=variables["actorKind"])
        return {"staffOperation": json.dumps(run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=self.world.services, log=self.world.logged.append))}

    def correct(self, request):
        if self.card_refresh_fails:
            return {"ok": False, "errors": [{"message": "Unsupported correction fields"}]}
        try:
            return correct_reference_capture(self.content_actions, request, self.identity)
        except CurationError as error:
            return {"ok": False, "errors": [{"message": str(error)}]}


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
    kept = {name: value for name, value in os.environ.items() if name not in ("PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND", "PAPYRUS_GRAPHQL_AUTH")}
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


@given("the B07 card refresh fails on the site")
def step_card_refresh_fails(context):
    context.b07_preview_site.card_refresh_fails = True


@when('a B07 card refresh is sent by a "{group}" together with "{extra}"')
def step_card_refresh_sent(context, group, extra):
    context.b07_preview_site.identity = person("sam", group)
    request = {"referenceId": "ref-1", "refreshCard": True, **({} if extra == "nothing else" else {extra: "Chosen by the caller"})}
    context.b07_card_answer = context.b07_preview_site.correct(request)


@then("the B07 card shows the picture and description of the stored preview")
def step_card_shows(context):
    row = context.b07_preview_world.references["ref-1"]
    assert (row["cardImage"], row["cardSummary"], row["cardSiteName"]) == ("https://pictures.example.org/a.png", "A dek", "Example News"), row


@then("the B07 card refresh wrote no other field of the Reference")
def step_card_only(context):
    [update] = context.b07_preview_site.content_actions.reference_updates
    assert update.keys() <= {"id", *CARD_FIELDS}, update


@then("the B07 card was not written")
def step_card_not_written(context):
    assert context.b07_preview_site.content_actions.reference_updates == []


@then('the B07 card request is refused mentioning "{text}"')
def step_card_refused(context, text):
    assert context.b07_card_answer["ok"] is False and text in context.b07_card_answer["errors"][0]["message"], context.b07_card_answer


@then('the B07 card note says "{text}"')
def step_card_note(context, text):
    assert text in context.b07_preview_answer["errorText"], context.b07_preview_answer


@then("the B07 card note is absent")
def step_card_no_note(context):
    assert not context.b07_preview_answer.get("errorText"), context.b07_preview_answer
