"""Steps for features_backend/platform/parity-doors.feature: the two doors' real frame and operations on in-memory services. No network, login or AWS."""
from __future__ import annotations

import json
import os
from unittest import mock

import pytest
from behave import given, then, when

from papyrus_content.door_ops import discovered_operations
from papyrus_content.door_ops.door import ADMIN_DOOR, EDITOR, READ, STAFF_DOOR, DoorOperation, run_door
from papyrus_content.door_ops.door_fakes import RUNNER_IDENTITY, DoorWorld, door_event, person, set_shared_stack
from papyrus_content.tenant_context import build_event_tenant_context

NOTE = "Answered by phone on Tuesday"
IDENTITIES = {
    "a reader": person("rita", "reader"),
    "an editor": person("edie", "editor"),
    "an admin": person("ada", "admin"),
    "an admin of one tenant": person("ada", papyrus_tenant_admin="alpha"),
    "the procedure runner's role": RUNNER_IDENTITY,
}


def _send(context, door, operation, input_fields, identity, **arguments):
    kept = {name: value for name, value in os.environ.items() if name not in ("PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND")}
    event = door_event(door, operation, input_fields, identity=identity, **arguments)
    context.last_request = (door, operation, input_fields, identity, arguments)
    operations = {**discovered_operations(), **getattr(context, "test_operations", {})}
    with mock.patch.dict(os.environ, kept, clear=True), pytest.MonkeyPatch.context() as patched_tenancy:
        set_shared_stack(patched_tenancy, getattr(context, "shared_stack", False))
        context.door_answer = run_door(door, event, build_event_tenant_context(event), operations=operations, services=context.door_world.services,
                                       log=context.door_world.logged.append)


@given("a newsroom with an open form submission")
def step_newsroom(context):
    context.door_world = DoorWorld()
    context.door_world.add_submission("form-1")


@given("a test operation on the staff door that editors may run")
def step_test_operation(context):
    context.test_calls = []
    context.test_operations = {"test.look": DoorOperation(name="test.look", door=STAFF_DOOR, summary="A test.", least_role=EDITOR, effect=READ,
                                                          handler=lambda call: context.test_calls.append(call.caller.role) or {})}


@when("an editor runs the test operation")
def step_run_test_operation(context):
    _send(context, STAFF_DOOR, "test.look", None, IDENTITIES["an editor"])


@then("the test operation ran once")
def step_test_operation_ran(context):
    assert context.door_answer["ok"] is True, context.door_answer
    assert context.test_calls == ["editor"]


@given("the newsroom is on hold")
def step_held(context):
    context.door_world.hold = {"held": True, "since": "2026-12-10T15:30:00+00:00"}


@given("whether the newsroom is on hold is not known")
def step_hold_unknown(context):
    context.door_world.hold = RuntimeError("the policy could not be read")


@given("a shared stack where the submission belongs to another tenant")
def step_shared(context):
    context.shared_stack = True
    context.door_world.add_submission("form-1", tenantId="beta")


@when("{caller} marks the submission handled through the staff door")
def step_mark(context, caller):
    _send(context, STAFF_DOOR, "submission.mark_handled", {"messageId": "form-1", "note": NOTE}, IDENTITIES[caller], actorKind="person")


@when("{caller} asks the admin door what it can do")
def step_describe(context, caller):
    _send(context, ADMIN_DOOR, "door.describe", None, IDENTITIES[caller])


@when("the same request is sent again")
def step_again(context):
    door, operation, input_fields, identity, arguments = context.last_request
    _send(context, door, operation, input_fields, identity, **arguments)


@when("an admin marks the submission handled and names a tenant in the input")
def step_named_tenant(context):
    _send(context, STAFF_DOOR, "submission.mark_handled", {"messageId": "form-1", "tenantId": "beta"}, IDENTITIES["an admin"], actorKind="person")


@given("a test operation on the staff door that only admins may run")
def step_admin_test_operation(context):
    context.test_operations = {"test.change": DoorOperation(name="test.change", door=STAFF_DOOR, summary="A test.", handler=lambda call: {})}


@when("an agent of an admin runs the admin test operation without an instruction")
def step_agent(context):
    _send(context, STAFF_DOOR, "test.change", None, IDENTITIES["an admin"], actorKind="agent")


@then("the submission is handled and names the {role} from the token")
def step_handled(context, role):
    assert context.door_answer["ok"] is True, context.door_answer
    stored = context.door_world.messages["form-1"]
    assert stored["status"] == "handled"
    assert json.loads(stored["metadata"])["handledBy"] == {"admin": "ada@example.test", "editor": "edie@example.test"}[role]


@then("the audit records say it started and was done, and hold none of the note")
def step_audited(context):
    assert [record["outcome"] for record in context.door_world.records.values()] == ["started", "done"]
    assert NOTE not in json.dumps([context.door_world.records, context.door_world.logged])


@then('the door refuses with "{code}" and nothing is written')
def step_refused(context, code):
    assert (context.door_answer["ok"], context.door_answer.get("error")) == (False, code), context.door_answer
    assert context.door_world.updates == [] and context.door_world.records == {}


@then("every operation is listed, with the staff door open to editors and the admin door to admins only")
def step_listed(context):
    operations = context.door_answer["result"]["operations"]
    assert {entry["name"]: entry["leastRole"] for entry in operations} == {
        "catch_up.listeners": "editor", "catch_up.quiet_window": "editor", "corpora.catalog": "admin", "corpora.compare": "admin", "corpora.download": "admin",
        "corpora.list": "admin", "corpora.put_inline": "admin", "corpora.upload_links": "admin", "door.describe": "admin", "job.start": "editor", "job.get": "editor",
        "job.list": "editor", "job.cancel": "editor", "knowledge.runs": "editor",
        "packet.apply": "editor", "reference.capture_thumbnail": "editor", "reference.preview": "editor", "submission.mark_handled": "editor", "trigger.skip": "editor"}
    assert {entry["name"] for entry in operations} == set(discovered_operations())


@then("the door says the request was already received")
def step_already(context):
    assert context.door_answer["error"] == "already_received"


@then("the submission was written once")
def step_written_once(context):
    assert len(context.door_world.updates) == 1


@then("the door says there is no such submission")
def step_no_submission(context):
    assert context.door_answer["error"] == "not_found"
    assert context.door_world.updates == []
