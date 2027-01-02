from __future__ import annotations

import pytest

from papyrus_content.door_ops.door import STAFF_DOOR, run_door
from papyrus_content.door_ops.door_fakes import NOW, RUNNER_IDENTITY, DoorWorld, door_event, person, set_shared_stack
from papyrus_content.tenant_context import build_event_tenant_context

EDITOR_PERSON, ADMIN_PERSON = person("edie", "editor"), person("ada", "admin")


@pytest.fixture(autouse=True)
def dedicated_site_without_a_tenant(monkeypatch):
    for name in ("PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    set_shared_stack(monkeypatch, False)


@pytest.fixture()
def world():
    made = DoorWorld()
    made.add_assignment("assignment-1", importRunId="import-1")
    return made


def apply_packet(world, identity=EDITOR_PERSON, *, actor_kind="person", request_id="request-0001", **fields):
    given = {"assignmentId": "assignment-1", "messageId": "packet-1", "summary": "The mill sold in 1962.", **fields}
    event = door_event(STAFF_DOOR, "packet.apply", given, identity=identity, request_id=request_id, actorKind=actor_kind)
    return run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=world.services, log=world.logged.append)


def assert_nothing_was_written(world):
    assert world.created_messages == [] and world.updates == []


@pytest.mark.parametrize("identity, name", [(EDITOR_PERSON, "edie"), (ADMIN_PERSON, "ada")])
def test_a_new_packet_has_fixed_columns_and_names_the_person_from_the_token(world, identity, name):
    assert apply_packet(world, identity) == {"ok": True, "result": {"messageId": "packet-1", "action": "created"}}
    assert world.created_messages == [{
        "id": "packet-1", "messageKind": "reporting_context_packet", "messageDomain": "assignment_work", "status": "active", "summary": "The mill sold in 1962.",
        "source": "assignments apply-reporting-packet", "importRunId": "import-1", "authorSub": f"sub-{name}", "authorLabel": f"{name}@example.test",
        "provenance": {"actorKind": "person", "actorSub": f"sub-{name}"}, "responseTarget": "none", "responseStatus": "COMPLETED", "responseOwner": "papyrus-cli",
        "responseStartedAt": NOW, "responseCompletedAt": NOW, "createdAt": NOW, "updatedAt": NOW, "newsroomFeedKey": "messages",
    }]


@pytest.mark.parametrize("actor_kind", ["agent", None])
def test_a_caller_that_is_not_a_person_is_recorded_as_the_agent_acting_for_the_person(world, actor_kind):
    apply_packet(world, actor_kind=actor_kind)
    [message] = world.created_messages
    assert message["authorLabel"] == "edie@example.test" and message["provenance"] == {"actorKind": "agent", "onBehalfOfSub": "sub-edie"}


@pytest.mark.parametrize("extra", [{"messageKind": "comment"}, {"authorLabel": "somebody else"}, {"status": "handled"}, {"tenantId": "beta"}])
def test_the_caller_cannot_name_another_column(world, extra):
    assert apply_packet(world, **extra)["error"] == "invalid_input"
    assert_nothing_was_written(world)


def test_a_stored_packet_is_replaced_and_no_other_column_is_written(world):
    world.add_reporting_packet("packet-1")
    assert apply_packet(world)["result"]["action"] == "updated"
    [update] = world.updates
    assert set(update) == {"id", "summary", "updatedAt", "authorSub", "authorLabel", "provenance"}
    assert world.created_messages == []


@pytest.mark.parametrize("kind", ["form_submission", "comment", "research_packet", "editor_note"])
def test_a_message_that_is_not_a_reporting_packet_is_read_first_and_never_changed(world, kind):
    world.add_submission("packet-1", messageKind=kind)
    before = world.get_record("Message", "packet-1")
    refusal = apply_packet(world, ADMIN_PERSON)
    assert refusal["error"] == "invalid_input" and "is not a reporting packet of this site, so it was not changed" in refusal["message"]
    assert_nothing_was_written(world)
    assert world.get_record("Message", "packet-1") == before


def test_a_packet_or_an_assignment_of_another_tenant_is_refused(monkeypatch, world):
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "alpha")
    world.add_reporting_packet("packet-1", tenantId="beta")
    assert "of this site" in apply_packet(world)["message"]
    world.add_assignment("assignment-beta", tenantId="beta")
    assert apply_packet(world, assignmentId="assignment-beta", request_id="request-0002")["error"] == "not_found"
    assert_nothing_was_written(world)


def test_an_unknown_assignment_is_refused_in_plain_words(world):
    refusal = apply_packet(world, assignmentId="missing")
    assert (refusal["error"], refusal["message"]) == ("not_found", "There is no Assignment with that id, so the reporting packet was not saved.")
    assert_nothing_was_written(world)


@pytest.mark.parametrize("stored, reason", [(False, "already has this id"), (True, "changed while it was being saved")])
def test_a_change_made_meanwhile_is_not_overwritten(world, stored, reason):
    if stored:
        world.add_reporting_packet("packet-1")
    world.concurrent_change = True
    refusal = apply_packet(world)
    assert refusal["error"] == "changed_meanwhile" and reason in refusal["message"]
    assert_nothing_was_written(world)


@pytest.mark.parametrize("identity, reason", [
    (person("rita"), "Only a site's editors and admins"), (person("rita", "reader"), "Only a site's editors and admins"), (RUNNER_IDENTITY, "an AWS role does not"),
])
def test_an_account_in_no_staff_group_and_an_aws_role_are_refused_with_the_reason(world, identity, reason):
    refusal = apply_packet(world, identity)
    assert refusal["error"] == "not_authorized" and reason in refusal["message"]
    assert_nothing_was_written(world)


def test_it_is_not_available_on_a_shared_stack(monkeypatch, world):
    set_shared_stack(monkeypatch, True)
    refusal = apply_packet(world, person("edie", papyrus_tenant_editor="alpha"))
    assert (refusal["error"], refusal["message"]) == ("not_available", "This operation is not available on a shared stack.")
    assert_nothing_was_written(world)
