import json

import boto3
import pytest

from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import InvalidArgument, NotFound, Principal, StaffReads, ToolError, ToolForbidden, run_command
from ..door_ops import discovered_operations
from ..door_ops.door import STAFF_DOOR, run_door
from ..door_ops.door_fakes import DoorWorld, door_event, person
from ..operator_errors import GraphQLRequestError
from ..tenant_context import build_event_tenant_context
from . import B07_door
from .audit import audit_captured
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

WORDS = B07_door.MARK_HANDLED_WORDS
ADMIN_PERSON = Principal("staff", "ada@example.test")
EDITOR_PERSON = Principal("staff", "edie@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
OPERATOR = Principal("staff", "operator", is_operator=True)
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "Mark that one done"}


class SiteWithTheRealStaffDoor:
    """A site whose token may read a Message and never update one, with the door's real frame and operation behind ``staffOperation``."""

    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, identity=None):
        self.world = DoorWorld()
        self.world.add_submission("form-1")
        self.identity = identity or person("ada", "admin")
        self.door_calls = []
        self.direct_updates = []

    def get_record(self, model, record_id):
        return self.world.get_record(model, record_id)

    def update_record(self, model, payload):
        self.direct_updates.append(payload)

    def graphql(self, query, variables=None):
        assert "staffOperation(" in query, query
        self.door_calls.append(variables)
        given = dict(variables)
        event = door_event(STAFF_DOOR, given.pop("op"), given.pop("input"), identity=self.identity, request_id=given.pop("requestId"), **given)
        return {"staffOperation": json.dumps(run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=self.world.services, log=self.world.logged.append))}


@pytest.fixture(autouse=True)
def signed_in_with_no_aws(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    for name in ("PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)


def run(principal, site, *, through=None, site_admin=True, **arguments):
    staff = StaffReads(site)
    staff.site_admin = site_admin
    staff.available_commands = frozenset({WORDS})
    if through:
        staff.through = through
    return run_command(principal, WORDS, {"messageId": "form-1", **arguments}, staff=staff)


def handled_metadata(site):
    return json.loads(site.world.messages["form-1"]["metadata"])


def test_the_verb_keeps_its_flags_and_asks_for_the_role_the_door_operation_asks_for():
    command = BY_ROUTE[BY_PATH[tuple(WORDS.split())].route]
    assert set(command.required) == {"messageId"} and {"note", "authorLabel", "dryRun", "json"} <= set(command.optional)
    assert PARITY.declarations[WORDS].least_role == discovered_operations()[B07_door.MARK_HANDLED_OPERATION].least_role


@pytest.mark.parametrize("through", ["cli", None])
def test_an_admin_marks_a_submission_handled_through_the_door_on_both_surfaces(through):
    site = SiteWithTheRealStaffDoor()
    answer = run(ADMIN_PERSON, site, through=through, note="Answered by phone")
    assert answer == {"text": "messages\thandle\tform-1\tmark-handled\tapplied\n", "exitCode": 0}
    assert site.world.messages["form-1"]["status"] == "handled" and site.direct_updates == []
    assert (handled_metadata(site)["handledBy"], handled_metadata(site)["handledNote"]) == ("ada@example.test", "Answered by phone")
    assert site.door_calls[0]["actorKind"] == "person"


def test_the_json_answer_is_the_one_the_command_always_gave():
    answer = run(ADMIN_PERSON, SiteWithTheRealStaffDoor(), json=True)
    assert answer["json"] == {"ok": True, "command": "messages handle", "apply": True, "messageId": "form-1", "action": "mark-handled"}


def test_a_dry_run_and_a_handled_submission_never_open_the_door():
    site = SiteWithTheRealStaffDoor()
    assert run(ADMIN_PERSON, site, dryRun=True)["text"] == "messages\thandle\tform-1\tmark-handled\tdry-run\n"
    site.world.messages["form-1"]["status"] = "handled"
    assert run(ADMIN_PERSON, site)["text"] == "messages\thandle\tform-1\tnoop\tapplied\n"
    assert site.door_calls == []


def test_an_agent_is_recorded_as_acting_for_the_person_with_the_instruction_it_quotes():
    site = SiteWithTheRealStaffDoor()
    with audit_captured() as records:
        run(ADMIN_AGENT, site, **INSTRUCTION)
    started = next(record for key, record in site.world.records.items() if key.endswith("/started.json"))
    assert (started["actorKind"], started["onInstructionOf"], started["quote"], started["callerLabel"]) == ("agent", "Ada", "Mark that one done", "ada@example.test")
    assert (records[0]["person"], records[0]["agentSubject"], records[0]["outcome"]) == ("ada@example.test", "agent-1", "done")


@pytest.mark.parametrize("through", ["cli", None])
def test_an_editor_marks_a_submission_handled_under_their_own_name(through):
    site = SiteWithTheRealStaffDoor(person("edie", "editor"))
    assert run(EDITOR_PERSON, site, through=through, site_admin=False)["exitCode"] == 0
    assert handled_metadata(site)["handledBy"] == "edie@example.test" and site.direct_updates == []


def test_an_account_in_no_staff_group_is_refused_in_plain_words():
    site = SiteWithTheRealStaffDoor(person("rita"))
    with pytest.raises(ToolForbidden, match="Only a site's editors and admins may use this door"):
        run(Principal("staff", "rita@example.test"), site, site_admin=False)
    assert site.world.updates == []


def test_a_label_the_caller_gives_is_not_used_on_a_sign_in_and_the_answer_says_so():
    site = SiteWithTheRealStaffDoor()
    answer = run(ADMIN_PERSON, site, authorLabel="Somebody Else")
    assert handled_metadata(site)["handledBy"] == "ada@example.test" and "--author-label is not used" in answer["errorText"]


def test_aws_credentials_on_the_command_line_write_directly_with_the_label_as_before(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    site = SiteWithTheRealStaffDoor()
    assert run(OPERATOR, site, through="cli", site_admin=False, authorLabel="Desk")["text"] == "messages\thandle\tform-1\tmark-handled\tapplied\n"
    assert json.loads(site.direct_updates[0]["metadata"])["handledBy"] == "Desk" and site.door_calls == []


def test_a_hosted_call_uses_the_door_whatever_lane_the_function_itself_runs_on(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    site = SiteWithTheRealStaffDoor()
    run(ADMIN_PERSON, site)
    assert len(site.door_calls) == 1 and site.direct_updates == []


def test_a_refusal_of_the_door_is_a_failure_with_its_own_message():
    held = SiteWithTheRealStaffDoor()
    held.world.hold = {"held": True, "since": None}
    with pytest.raises(ToolForbidden, match="hold"):
        run(ADMIN_PERSON, held)
    changed = SiteWithTheRealStaffDoor()
    changed.world.concurrent_change = True
    with pytest.raises(ToolError, match="changed while"):
        run(ADMIN_PERSON, changed)
    with pytest.raises(NotFound):
        site = SiteWithTheRealStaffDoor()
        site.get_record = lambda model, record_id: {"id": record_id, "messageKind": "form_submission", "status": "active"}
        run(ADMIN_PERSON, site, messageId="form-gone")


@pytest.mark.parametrize("through, refusal", [("cli", ValueError), (None, InvalidArgument)])
def test_an_unknown_submission_is_refused_in_the_commands_own_words(through, refusal):
    with pytest.raises(refusal, match="Form submission not found: missing"):
        run(ADMIN_PERSON, SiteWithTheRealStaffDoor(), through=through, messageId="missing")


def test_a_backend_without_the_door_is_named_plainly():
    class SiteWithoutTheDoor(SiteWithTheRealStaffDoor):
        def graphql(self, query, variables=None):
            raise GraphQLRequestError("Validation error of type FieldUndefined: Field 'staffOperation' in type 'Mutation' is undefined")

    with pytest.raises(ToolError, match="does not have the staff door yet"):
        run(ADMIN_PERSON, SiteWithoutTheDoor())
