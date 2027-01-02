from __future__ import annotations

import json

import pytest

from papyrus_content.door_ops.door import STAFF_DOOR, run_door
from papyrus_content.door_ops.door_fakes import DoorWorld, door_event, person, set_shared_stack
from papyrus_content.tenant_context import build_event_tenant_context

ADMIN_PERSON = person("ada", "admin")


@pytest.fixture(autouse=True)
def dedicated_site_without_a_tenant(monkeypatch):
    for name in ("PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    set_shared_stack(monkeypatch, False)


@pytest.fixture()
def world():
    made = DoorWorld()
    made.add_submission("form-1")
    return made


def mark(world, identity=ADMIN_PERSON, message_id="form-1", request_id="request-0001", **fields):
    event = door_event(STAFF_DOOR, "submission.mark_handled", {"messageId": message_id, **fields}, identity=identity, request_id=request_id, actorKind="person")
    return run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=world.services, log=world.logged.append)


def test_it_writes_the_status_and_who_when_and_why_and_no_other_column(world):
    assert mark(world, note="Answered by phone") == {"ok": True, "result": {"messageId": "form-1", "action": "mark-handled"}}
    [update] = world.updates
    assert set(update) == {"id", "status", "updatedAt", "metadata"}
    assert update["status"] == "handled"
    assert json.loads(update["metadata"]) == {"formId": "contact", "handledAt": "2026-12-25T12:00:00Z", "handledBy": "ada@example.test", "handledNote": "Answered by phone"}


def test_the_caller_cannot_name_who_handled_it(world):
    assert mark(world, handledBy="someone else")["error"] == "invalid_input"
    assert world.updates == []


def test_an_editor_marks_it_handled_and_is_named_from_the_token(world):
    assert mark(world, person("edie", "editor"))["ok"] is True
    assert json.loads(world.updates[0]["metadata"])["handledBy"] == "edie@example.test"


def test_an_account_in_no_staff_group_is_refused(world):
    refusal = mark(world, person("rita"))
    assert (refusal["error"], refusal["message"]) == ("not_authorized", "Only a site's editors and admins may use this door.")
    assert world.updates == []


def test_a_handled_submission_is_left_as_it_is(world):
    mark(world)
    assert mark(world, request_id="request-0002")["result"]["action"] == "noop"
    assert len(world.updates) == 1


def test_another_kind_of_message_reads_as_not_there(world):
    world.add_submission("note-1", messageKind="staff_message")
    assert mark(world, message_id="note-1") == {**mark(world, message_id="missing", request_id="request-0002")}
    assert world.updates == []


def test_a_change_made_meanwhile_is_not_overwritten(world):
    world.concurrent_change = True
    assert mark(world)["error"] == "changed_meanwhile"
    assert world.updates == []


def test_two_tenants_of_one_shared_stack_never_reach_each_others_submission(monkeypatch):
    set_shared_stack(monkeypatch, True)
    world = DoorWorld()
    world.add_submission("form-alpha", tenantId="alpha")
    world.add_submission("form-beta", tenantId="beta")
    world.add_submission("form-nobody")
    admin_of_alpha = person("ada", papyrus_tenant_admin="alpha")
    for index, message_id in enumerate(("form-beta", "form-nobody", "missing")):
        assert mark(world, admin_of_alpha, message_id, request_id=f"request-{index:04}")["error"] == "not_found"
    assert world.updates == []
    assert mark(world, admin_of_alpha, "form-alpha", request_id="request-0009")["ok"] is True


def test_a_row_stamped_for_another_tenant_is_refused_on_a_dedicated_site_too(monkeypatch, world):
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "alpha")
    world.add_submission("form-beta", tenantId="beta")
    assert mark(world, message_id="form-beta")["error"] == "not_found"
    assert mark(world, request_id="request-0002")["ok"] is True
