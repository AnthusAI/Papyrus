import json

import boto3
import pytest

from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolError, ToolForbidden, run_command
from ..door_ops import discovered_operations
from ..door_ops.door import STAFF_DOOR, run_door
from ..door_ops.door_fakes import DoorWorld, door_event, person
from ..tenant_context import build_event_tenant_context
from . import A02_packet
from .roles import EDITOR
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

WORDS = A02_packet.APPLY_PACKET_WORDS
EDITOR_PERSON = Principal("staff", "edie@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="edie@example.test")
OPERATOR = Principal("staff", "operator", is_operator=True)
PACKET = {"summary": "The mill sold in 1962.", "editorRecommendation": "hold", "section_key": "news", "knowledge_blocked_reason": "no knowledge on the fake site"}
SETTINGS_OF_ANOTHER_SITE = ("PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND")


class SiteWithPacketsBehindTheStaffDoor:
    """A site whose token may create a link and store a packet's text, and may never write a Message or change a link, with the door's real frame and operation."""

    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, identity=None, *, aws_role=False):
        self.world = DoorWorld()
        self.world.add_assignment("assignment-7")
        self.world.add_submission("form-1")
        self.identity = identity or person("edie", "editor")
        self.aws_role = aws_role
        self.door_calls, self.direct_messages, self.stored_texts, self.count_changes = [], [], [], []
        self.links = {}

    def get_record(self, model, record_id):
        if model in ("SemanticRelation", "ModelAttachment"):
            return self.links.get(record_id)
        return self.world.get_record(model, record_id)

    def list_by_index(self, index, key, **options):
        return []

    def create_record(self, model, payload):
        if model == "SemanticRelation":
            self.links[payload["id"]] = payload
            return
        assert model == "Message" and self.aws_role, f"The site refuses a token that creates a {model}."
        self.direct_messages.append(payload)

    def update_record(self, model, payload):
        raise AssertionError(f"The site refuses a token that updates a {model}.")

    def create_model_attachment_upload(self, attachment):
        self.stored_texts.append(attachment)
        return {"uploadId": "upload-1", "uploadUrl": "https://uploads.example.test/1"}

    def complete_model_attachment_upload(self, upload_id, attachment):
        return {"status": "ready"}

    def update_newsroom_summary(self, delta, **names):
        self.count_changes.append(delta["countDeltas"])
        return {}

    def graphql(self, query, variables=None):
        assert "staffOperation(" in query, query
        assert not self.stored_texts and not self.links, "The door is asked before anything else is written."
        self.door_calls.append(variables)
        given = dict(variables)
        event = door_event(STAFF_DOOR, given.pop("op"), given.pop("input"), identity=self.identity, request_id=given.pop("requestId"), **given)
        return {"staffOperation": json.dumps(run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=self.world.services, log=self.world.logged.append))}

    def wrote_nothing(self):
        return not (self.world.created_messages or self.world.updates or self.direct_messages or self.stored_texts or self.links or self.count_changes)


class AcceptedUpload:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *failure):
        return False


@pytest.fixture(autouse=True)
def signed_in_with_no_aws(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    for name in SETTINGS_OF_ANOTHER_SITE:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: AcceptedUpload())


def run_packet(principal, site, *, through=None, site_admin=False, packet=PACKET, **arguments):
    staff = StaffReads(site)
    staff.site_admin = site_admin
    staff.available_commands = frozenset({WORDS})
    if through:
        staff.through = through
    return run_command(principal, WORDS, {"assignment": "assignment-7", "body": json.dumps(packet), **arguments}, staff=staff)


def test_the_verb_keeps_its_flags_and_asks_for_the_role_the_door_operation_asks_for():
    command = BY_ROUTE[BY_PATH[tuple(WORDS.split())].route]
    assert set(command.required) == {"assignment"} and {"id", "actorLabel", "dryRun", "json", "body", "reportingJsonText"} <= set(command.optional)
    assert PARITY.declarations[WORDS].least_role == discovered_operations()[A02_packet.APPLY_PACKET_OPERATION].least_role == EDITOR
    assert WORDS in PARITY.withheld_words(shared_stack=True, tenant=None, single_publication=False)
    assert WORDS in PARITY.withheld_words(shared_stack=False, tenant="acme", single_publication=False)


@pytest.mark.parametrize("through", ["cli", None])
@pytest.mark.parametrize("principal, group, site_admin", [(EDITOR_PERSON, "editor", False), (ADMIN_PERSON, "admin", True)])
def test_an_editor_and_an_admin_apply_a_packet_through_the_door_on_both_surfaces(through, principal, group, site_admin):
    site = SiteWithPacketsBehindTheStaffDoor(person(principal.subject.split("@")[0], group))
    answer = run_packet(principal, site, through=through, site_admin=site_admin, id="packet-1")
    assert answer["exitCode"] == 0
    assert answer["text"].startswith("assignments\tapply-reporting-packet\taction\tapply\nassignments\tapply-reporting-packet\tassignment\tassignment-7\n")
    [message] = site.world.created_messages
    assert (message["id"], message["messageKind"], message["authorLabel"]) == ("packet-1", "reporting_context_packet", principal.subject)
    assert {(text["ownerId"], text["role"]) for text in site.stored_texts} >= {("packet-1", "metadata")}
    assert [link["objectId"] for link in site.links.values()] == ["packet-1"] and site.count_changes[0]["messages"] == 1


def test_the_json_answer_is_the_one_the_command_always_gave():
    text = run_packet(EDITOR_PERSON, SiteWithPacketsBehindTheStaffDoor(), json=True, id="packet-1")["text"]
    answer = json.loads(text[text.index("{"):])
    assert (answer["ok"], answer["messageId"], answer["canonicalPolicy"], answer["editorRecommendation"]) == (True, "packet-1", "latest_successful_packet", "hold")


def test_a_dry_run_writes_nothing_and_never_opens_the_door():
    site = SiteWithPacketsBehindTheStaffDoor()
    answer = run_packet(EDITOR_PERSON, site, dryRun=True)
    assert answer["exitCode"] == 0 and "action\tdry-run" in answer["text"]
    assert site.wrote_nothing() and site.door_calls == []


def test_a_call_without_a_packet_says_which_flag_is_missing():
    with pytest.raises(InvalidArgument, match="reporting-json"):
        run_command(EDITOR_PERSON, WORDS, {"assignment": "assignment-7"}, staff=StaffReads(SiteWithPacketsBehindTheStaffDoor()))


def test_an_account_in_no_staff_group_is_refused_in_plain_words_and_nothing_is_written():
    site = SiteWithPacketsBehindTheStaffDoor(person("rita"))
    with pytest.raises(ToolForbidden, match="Only a site's editors and admins may use this door"):
        run_packet(Principal("staff", "rita@example.test"), site)
    assert site.wrote_nothing()


def test_the_id_of_another_message_is_refused_and_neither_it_nor_its_text_is_changed():
    site = SiteWithPacketsBehindTheStaffDoor()
    before = site.world.get_record("Message", "form-1")
    with pytest.raises(ToolError, match="is not a reporting packet of this site, so it was not changed"):
        run_packet(EDITOR_PERSON, site, id="form-1")
    assert site.wrote_nothing() and site.world.get_record("Message", "form-1") == before


def test_applying_a_packet_again_replaces_it_and_keeps_the_link_the_site_will_not_change():
    site = SiteWithPacketsBehindTheStaffDoor()
    run_packet(EDITOR_PERSON, site, id="packet-1")
    links = dict(site.links)
    again = SiteWithPacketsBehindTheStaffDoor(person("ada", "admin"))
    again.world = site.world
    again.get_record = lambda model, record_id: links.get(record_id) if model == "SemanticRelation" else SiteWithPacketsBehindTheStaffDoor.get_record(again, model, record_id)
    answer = run_packet(ADMIN_PERSON, again, site_admin=True, id="packet-1", packet={**PACKET, "summary": "The mill sold in 1963.", "editorRecommendation": "kill"})
    [update] = again.world.updates
    assert (update["summary"], update["authorLabel"]) == ("The mill sold in 1963.", "ada@example.test")
    assert "was kept as it is" in answer["errorText"] and again.links == {} and len(again.stored_texts) >= 1
    assert all(change["messages"] == 0 for change in again.count_changes)


def test_an_agent_is_recorded_as_acting_for_the_person():
    site = SiteWithPacketsBehindTheStaffDoor()
    run_packet(EDITOR_AGENT, site, onInstructionOf="Edie", quote="File the packet")
    started = next(record for key, record in site.world.records.items() if key.endswith("/started.json"))
    assert (started["actorKind"], started["onInstructionOf"], started["quote"], started["callerLabel"]) == ("agent", "Edie", "File the packet", "edie@example.test")
    [message] = site.world.created_messages
    assert message["authorLabel"] == "edie@example.test" and message["provenance"] == {"actorKind": "agent", "onBehalfOfSub": "sub-edie"}


def test_a_label_the_caller_gives_is_not_used_on_a_sign_in_and_the_answer_says_so():
    site = SiteWithPacketsBehindTheStaffDoor()
    answer = run_packet(EDITOR_PERSON, site, actorLabel="Somebody Else")
    assert site.world.created_messages[0]["authorLabel"] == "edie@example.test" and "--actor-label is not used" in answer["errorText"]


def test_aws_credentials_on_the_command_line_write_directly_with_the_label_as_before(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    site = SiteWithPacketsBehindTheStaffDoor(aws_role=True)
    assert run_packet(OPERATOR, site, through="cli", actorLabel="Desk")["exitCode"] == 0
    assert site.direct_messages[0]["authorLabel"] == "Desk" and site.door_calls == []
