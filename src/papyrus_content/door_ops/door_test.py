from __future__ import annotations

import io
import json
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from papyrus_content.door_ops import discovered_operations
from papyrus_content.door_ops.door import (
    ADMIN, ADMIN_DOOR, EDITOR, READ, STAFF_DOOR, DeclaredGrant, DoorDeclarationError, DoorOperation, DoorRefusal, RequestAlreadyRecorded, TextField, create_only_recorder, run_door,
    site_services, DoorNotConfigured,
)
from papyrus_content.door_ops.door_fakes import RUNNER_IDENTITY, DoorWorld, door_event, person, set_shared_stack
from papyrus_content.tenant_context import TenantContextRefusal, build_event_tenant_context

SOURCE = Path(__file__).resolve().parents[2]
SECRET_TEXT = "a-very-private-value"


@pytest.fixture(autouse=True)
def dedicated_site_without_a_tenant(monkeypatch):
    for name in ("PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    set_shared_stack(monkeypatch, False)


def example_operations(calls, **options):
    def record_the_call(call):
        calls.append(call)
        return {"seen": True}

    settings = {"door": STAFF_DOOR, "least_role": EDITOR, "effect": READ, "handler": record_the_call, "input_rule": {"word": TextField(max_length=40)}, **options}
    return {"example.act": DoorOperation(name="example.act", summary="An example.", **settings)}


def call_door(world, identity, operations, *, door=STAFF_DOOR, operation="example.act", input_fields=None, **arguments):
    event = door_event(door, operation, input_fields, identity=identity, **arguments)
    return run_door(door, event, build_event_tenant_context(event), operations=operations, services=world.services, log=world.logged.append)


EDITOR_PERSON, ADMIN_PERSON, READER = person("edie", "editor"), person("ada", "admin"), person("rita", "reader")


@pytest.mark.parametrize("door,identity,least_role,admitted", [
    (STAFF_DOOR, READER, EDITOR, False), (STAFF_DOOR, EDITOR_PERSON, EDITOR, True), (STAFF_DOOR, ADMIN_PERSON, EDITOR, True),
    (STAFF_DOOR, READER, ADMIN, False), (STAFF_DOOR, EDITOR_PERSON, ADMIN, False), (STAFF_DOOR, ADMIN_PERSON, ADMIN, True),
    (ADMIN_DOOR, READER, ADMIN, False), (ADMIN_DOOR, EDITOR_PERSON, ADMIN, False), (ADMIN_DOOR, ADMIN_PERSON, ADMIN, True),
])
def test_each_role_against_both_doors(door, identity, least_role, admitted):
    world, calls = DoorWorld(), []
    answer = call_door(world, identity, example_operations(calls, door=door, least_role=least_role), door=door)
    assert answer["ok"] is admitted
    assert len(calls) == (1 if admitted else 0)
    if not admitted:
        assert answer["error"] == "not_authorized"
        assert world.records == {}


def test_a_guest_with_no_identity_is_refused_before_anything_is_read():
    with pytest.raises(TenantContextRefusal):
        call_door(DoorWorld(), None, example_operations([]))


@pytest.mark.parametrize("identity", [
    RUNNER_IDENTITY,
    {**RUNNER_IDENTITY, "claims": None, "groups": ["admin"]},
    {"claims": {"cognito:groups": ["admin"]}, "groups": ["admin"]},
])
def test_a_caller_that_is_not_a_persons_token_is_refused(identity):
    world, calls = DoorWorld(), []
    answer = call_door(world, identity, example_operations(calls))
    assert (answer["ok"], answer["error"]) == (False, "not_authorized")
    assert calls == [] and world.records == {}


def test_the_role_is_read_from_the_tokens_claims_and_not_from_a_group_list_beside_them():
    identity = {**person("edie", "editor"), "groups": ["admin"]}
    assert call_door(DoorWorld(), identity, example_operations([], least_role=ADMIN))["error"] == "not_authorized"


def test_an_operation_is_reached_through_its_own_door_only():
    answer = call_door(DoorWorld(), ADMIN_PERSON, example_operations([], door=ADMIN_DOOR, least_role=ADMIN), door=STAFF_DOOR)
    assert answer["error"] == "unknown_operation"


@pytest.mark.parametrize("bad_input", ["not json", "[1]", {"other": "x"}, {"word": 7}, {"word": "x" * 41}, {"word": "  "}, {"tenantId": "beta"}])
def test_an_input_the_operation_does_not_declare_is_refused(bad_input):
    world, calls = DoorWorld(), []
    assert call_door(world, EDITOR_PERSON, example_operations(calls), input_fields=bad_input)["error"] == "invalid_input"
    assert calls == [] and world.records == {}


@pytest.mark.parametrize("request_id", ["short", "has/slash-in-it", "../../escape", "x" * 101, "ends-with-newline\n"])
def test_a_request_id_that_could_not_name_an_audit_record_is_refused(request_id):
    assert call_door(DoorWorld(), EDITOR_PERSON, example_operations([]), request_id=request_id)["error"] == "invalid_input"


@pytest.mark.parametrize("hold,error", [
    ({"held": True, "since": "2026-12-10T15:30:00+00:00"}, "newsroom_on_hold"), ({"held": True, "since": None}, "newsroom_on_hold"),
    (RuntimeError("denied"), "hold_unknown"), ({}, "hold_unknown"),
])
def test_a_hold_or_an_unreadable_hold_refuses_and_writes_nothing(hold, error):
    world, calls = DoorWorld(), []
    world.hold = hold
    assert call_door(world, EDITOR_PERSON, example_operations(calls))["error"] == error
    assert calls == [] and world.records == {}
    assert [(entry["outcome"], entry["code"]) for entry in world.logged] == [("refused", error)]


def test_the_same_request_id_runs_once():
    world, calls = DoorWorld(), []
    operations = example_operations(calls)
    assert call_door(world, EDITOR_PERSON, operations)["ok"] is True
    assert call_door(world, EDITOR_PERSON, operations)["error"] == "already_received"
    assert len(calls) == 1
    assert call_door(world, EDITOR_PERSON, operations, request_id="request-0002")["ok"] is True


def test_with_no_audit_record_the_operation_does_not_run():
    world, calls = DoorWorld(), []
    world.record_failure = RuntimeError("no")
    assert call_door(world, EDITOR_PERSON, example_operations(calls))["error"] == "audit_unavailable"
    assert calls == []


def test_the_audit_record_says_who_and_what_and_holds_no_input_value():
    world = DoorWorld()
    call_door(world, ADMIN_PERSON, example_operations([], effect="write", least_role=ADMIN), input_fields={"word": SECRET_TEXT}, actorKind="agent", onInstructionOf="Ada", quote="please do")
    started = world.records["audit/operations/example-site/staff/request-0001/started.json"]
    outcome = world.records["audit/operations/example-site/staff/request-0001/outcome.json"]
    assert (started["outcome"], outcome["outcome"]) == ("started", "done")
    assert (started["callerSub"], started["callerLabel"], started["role"], started["actorKind"], started["onInstructionOf"], started["operation"]) == \
        ("sub-ada", "ada@example.test", "admin", "agent", "Ada", "example.act")
    assert len(started["inputDigest"]) == 64
    assert SECRET_TEXT not in json.dumps([world.records, world.logged])


def test_a_secret_operation_keeps_no_digest():
    world = DoorWorld()
    call_door(world, EDITOR_PERSON, example_operations([], secret=True), input_fields={"word": SECRET_TEXT})
    assert all("inputDigest" not in record for record in world.records.values())


def test_a_failure_and_a_refusal_are_recorded_and_the_errors_own_text_is_kept_nowhere():
    def fail(call):
        raise RuntimeError(call.input["word"])

    def refuse(call):
        raise DoorRefusal("not_found", "Nothing there.")

    for handler, outcome, code in ((fail, "failed", "RuntimeError"), (refuse, "refused", "not_found")):
        world = DoorWorld()
        answer = call_door(world, EDITOR_PERSON, example_operations([], handler=handler), input_fields={"word": SECRET_TEXT})
        assert answer["ok"] is False
        record = world.records["audit/operations/example-site/staff/request-0001/outcome.json"]
        assert (record["outcome"], record["code"]) == (outcome, code)
        assert SECRET_TEXT not in json.dumps([answer, world.records, world.logged])


def test_the_functions_own_log_prints_no_input():
    world, printed = DoorWorld(), io.StringIO()
    event = door_event(STAFF_DOOR, "example.act", {"word": SECRET_TEXT}, identity=EDITOR_PERSON, quote=SECRET_TEXT)
    with redirect_stdout(printed):
        run_door(STAFF_DOOR, event, build_event_tenant_context(event), operations=example_operations([]), services=world.services)
        run_door(STAFF_DOOR, {**event, "arguments": {**event["arguments"], "op": SECRET_TEXT}}, build_event_tenant_context(event), operations={}, services=world.services)
    lines = [json.loads(line) for line in printed.getvalue().splitlines()]
    assert [line["outcome"] for line in lines] == ["done", "refused"]
    assert SECRET_TEXT not in printed.getvalue()


@pytest.mark.parametrize("actor", [{}, {"actorKind": "agent"}, {"actorKind": "agent", "onInstructionOf": "Ada"}])
def test_an_admin_write_not_declared_a_persons_quotes_its_instruction(actor):
    assert call_door(DoorWorld(), ADMIN_PERSON, example_operations([], effect="write", least_role=ADMIN), **actor)["error"] == "invalid_input"


def test_a_person_only_operation_refuses_an_agent():
    operations = example_operations([], person_only=True)
    assert call_door(DoorWorld(), EDITOR_PERSON, operations, actorKind="agent")["error"] == "person_required"
    assert call_door(DoorWorld(), EDITOR_PERSON, operations, actorKind="person")["ok"] is True


def test_on_a_shared_stack_the_role_is_the_tenant_claims_and_an_unsafe_operation_is_refused(monkeypatch):
    set_shared_stack(monkeypatch, True)
    editor_here_admin_group = person("edie", "admin", papyrus_tenant_editor="alpha")
    assert call_door(DoorWorld(), editor_here_admin_group, example_operations([], least_role=ADMIN, tenant_safe=True))["error"] == "not_authorized"
    assert call_door(DoorWorld(), editor_here_admin_group, example_operations([]))["error"] == "not_available"
    world = DoorWorld()
    assert call_door(world, editor_here_admin_group, example_operations([], tenant_safe=True))["ok"] is True
    assert all(key.startswith("audit/operations/alpha/staff/") for key in world.records)


def test_the_shared_tenant_vectors_admit_only_a_token_with_one_tenant(monkeypatch):
    vectors = json.loads((SOURCE.parent / "features_backend/fixtures/tenant-context/vectors.json").read_text())["cases"]
    checked = 0
    for case in vectors:
        if case["mode"] != "shared" or case["explicitTenant"] is not None:
            continue
        set_shared_stack(monkeypatch, True)
        world, calls = DoorWorld(), []
        operations = example_operations(calls, tenant_safe=True)
        roles = case["expect"].get("roles") or []
        if "refusal" in case["expect"]:
            with pytest.raises(TenantContextRefusal):
                call_door(world, case["identity"], operations)
            assert calls == []
        else:
            assert call_door(world, case["identity"], operations)["ok"] is bool({"admin", "editor"} & set(roles))
        checked += 1
    assert checked >= 3


def test_a_function_the_backend_gave_nothing_answers_not_available(monkeypatch):
    for name in ("PAPYRUS_DOOR_AUDIT_BUCKET", "PAPYRUS_ITEM_TABLE_ARN", "PAPYRUS_DOOR_SITE_ID"):
        monkeypatch.delenv(name, raising=False)
    event = door_event(STAFF_DOOR, "example.act", None, identity=EDITOR_PERSON)
    context = build_event_tenant_context(event)
    with pytest.raises(DoorNotConfigured):
        site_services(context)
    assert run_door(STAFF_DOOR, event, context, operations=example_operations([]), log=lambda entry: None)["error"] == "not_available"


def test_the_audit_object_is_created_only_and_never_replaced():
    class Bucket:
        def __init__(self, code=None):
            self.code, self.sent = code, []

        def put_object(self, **arguments):
            if self.code:
                raise ClientError({"Error": {"Code": self.code}}, "PutObject")
            self.sent.append(arguments)

    bucket = Bucket()
    create_only_recorder(bucket, "site-bucket")("audit/key", {"a": 1})
    assert bucket.sent[0]["IfNoneMatch"] == "*" and bucket.sent[0]["Bucket"] == "site-bucket"
    with pytest.raises(RequestAlreadyRecorded):
        create_only_recorder(Bucket("PreconditionFailed"), "site-bucket")("audit/key", {})
    with pytest.raises(ClientError):
        create_only_recorder(Bucket("AccessDenied"), "site-bucket")("audit/key", {})


@pytest.mark.parametrize("bad", [
    {"door": "side"}, {"least_role": "reader"}, {"door": ADMIN_DOOR, "least_role": EDITOR}, {"effect": "maybe"}, {"grants": (DeclaredGrant("s3:*", "audit-records"),)},
])
def test_a_bad_declaration_is_refused_when_it_is_read(bad):
    with pytest.raises(DoorDeclarationError):
        example_operations([], **bad)


def test_only_the_operations_approved_for_editors_are_open_to_them():
    roles = {name: operation.least_role for name, operation in discovered_operations().items()}
    assert roles == {"corpora.catalog": ADMIN, "corpora.compare": ADMIN, "corpora.download": ADMIN, "corpora.list": ADMIN, "corpora.put_inline": ADMIN, "corpora.upload_links": ADMIN,
                     "catch_up.listeners": EDITOR, "catch_up.quiet_window": EDITOR, "door.describe": ADMIN, "job.start": EDITOR, "job.get": EDITOR, "job.list": EDITOR, "job.cancel": EDITOR, "knowledge.runs": EDITOR, "packet.apply": EDITOR,
                     "reference.capture_thumbnail": EDITOR, "reference.preview": EDITOR, "submission.mark_handled": EDITOR, "trigger.skip": EDITOR}


GRANTS = SOURCE.parent / "amplify/staff-operations/grants"


def test_every_granted_right_is_declared_by_an_operation_and_every_declared_right_is_granted():
    operations = discovered_operations()
    granted: set[tuple[str, str, str]] = set()
    for file in sorted(GRANTS.glob("*.json")):
        for grant in json.loads(file.read_text())["grants"]:
            assert "*" not in json.dumps(grant)
            if grant["operations"] == "every":
                assert file.name == "_base.json"
                continue
            modules = {Path(sys.modules[operations[name].handler.__module__].__file__).stem.lower() for name in grant["operations"]}
            assert file.stem.lower() in modules, "a line is in the file of an item that uses it, whoever else does"
            for name in grant["operations"]:
                assert operations[name].door == grant["door"]
                granted |= {(name, grant["action"], resource) for resource in grant["resources"]}
    declared = {(name, grant.action, grant.resource) for name, operation in operations.items() for grant in operation.grants}
    assert granted == declared


def test_the_approved_lines_are_the_only_grants():
    lines = sorted({grant["line"] for file in GRANTS.glob("*.json") for grant in json.loads(file.read_text())["grants"]})
    assert lines == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 27, 28, 34, 35, 36]


FUNCTION_PROBE = r'''
import json, sys
ALLOWED = set(sys.stdlib_module_names) | {"boto3", "botocore", "s3transfer", "jmespath", "dateutil", "urllib3", "six", "papyrus_content"}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] not in ALLOWED and not name.startswith("_"):
            raise ModuleNotFoundError(f"No module named '{name}'", name=name)
sys.meta_path.insert(0, Block())
from papyrus_content.door_ops.door import run_door
from papyrus_content.door_ops.door_fakes import DoorWorld, door_event, person
from papyrus_content.tenant_context import build_event_tenant_context
import papyrus_content.graphql_authoring
from papyrus_content.images.safe_fetch import SafeFetcher
from papyrus_content.link_exploration import Exploration, PageMetadata
from papyrus_content.door_ops import b07
SafeFetcher()
b07.read_page = lambda address: Exploration(True, address, metadata=PageMetadata("https://pictures.example.org/a.png", "A dek"))
b07.picture_type_at = lambda address: "image/png"
import os
from papyrus_content.door_ops import b05
os.environ.update({"PAPYRUS_KNOWLEDGE_RUN_LEDGER_PARAMETER": "/ledger-name", "PAPYRUS_KNOWLEDGE_RUN_PUBLICATION": "example-site"})
b05.published_ledger_table_name = lambda name: "papyrus-scheduled-job-knowledge-run-example-site-JobLedgerTable0A1B2C3D-1ABCDEF2GHIJ"
b05.run_ledger_table = lambda name: type("Ledger", (), {"query": lambda self, **condition: {"Items": []}})()
world = DoorWorld()
world.add_submission("form-1")
world.add_reference("ref-1")
world.add_assignment("assignment-1")
answers = []
for door, name, fields in (("staff", "submission.mark_handled", {"messageId": "form-1"}), ("staff", "reference.preview", {"referenceId": "ref-1"}),
                           ("staff", "packet.apply", {"assignmentId": "assignment-1", "messageId": "packet-1", "summary": "Done"}),
                           ("staff", "knowledge.runs", {"site": "example-site", "last": "5"}), ("admin", "door.describe", {})):
    event = door_event(door, name, fields, identity=person("ada", "admin"), request_id=f"request-{len(answers):04}", actorKind="person")
    answers.append(run_door(door, event, build_event_tenant_context(event), services=world.services, log=lambda entry: None)["ok"])
print("answers", answers)
'''


def test_both_functions_run_with_only_what_their_bundle_carries():
    completed = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(SOURCE)!r}); exec({FUNCTION_PROBE!r})"], capture_output=True, text=True, timeout=60)
    assert "answers [True, True, True, True, True]" in completed.stdout, completed.stdout + completed.stderr
