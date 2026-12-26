from __future__ import annotations

import pytest

from papyrus_content.door_ops.describe import describe_doors
from papyrus_content.door_ops.door import ADMIN_DOOR, DoorCall, DoorCaller, run_door
from papyrus_content.door_ops.door_fakes import DoorWorld, door_event, person, set_shared_stack
from papyrus_content.tenant_context import TenantContext, build_event_tenant_context


@pytest.fixture(autouse=True)
def dedicated_site_without_a_tenant(monkeypatch):
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)
    set_shared_stack(monkeypatch, False)


def describe(identity):
    world = DoorWorld()
    event = door_event(ADMIN_DOOR, "door.describe", None, identity=identity)
    return run_door(ADMIN_DOOR, event, build_event_tenant_context(event), services=world.services, log=world.logged.append)


def test_an_admin_reads_the_operations_their_roles_and_whether_each_is_available():
    result = describe(person("ada", "admin"))["result"]
    assert result["tenancyMode"] == "dedicated"
    assert [(entry["door"], entry["name"], entry["leastRole"], entry["available"]) for entry in result["operations"]] == [
        ("admin", "corpora.catalog", "admin", True), ("admin", "corpora.compare", "admin", True), ("admin", "corpora.download", "admin", True), ("admin", "corpora.list", "admin", True),
        ("admin", "corpora.put_inline", "admin", True), ("admin", "corpora.upload_links", "admin", True), ("admin", "door.describe", "admin", True), ("staff", "catch_up.listeners", "editor", True), ("staff", "catch_up.quiet_window", "editor", True),
        ("staff", "job.cancel", "editor", True), ("staff", "job.get", "editor", True), ("staff", "job.list", "editor", True), ("staff", "job.start", "editor", True),
        ("staff", "knowledge.runs", "editor", True), ("staff", "packet.apply", "editor", True),
        ("staff", "reference.capture_thumbnail", "editor", True), ("staff", "reference.preview", "editor", True), ("staff", "submission.mark_handled", "editor", True),
        ("staff", "trigger.skip", "editor", True)]


def test_an_editor_does_not_read_it():
    assert describe(person("edie", "editor"))["error"] == "not_authorized"


def test_on_a_shared_stack_an_operation_that_is_not_tenant_safe_says_why_it_is_not_available():
    caller = DoorCaller("sub", "ada", "admin", "person", None, None)
    call = DoorCall({}, caller, TenantContext("alpha", ("admin",), "shared", False), lambda: None, "2026-12-25T12:00:00Z")
    entries = {entry["name"]: entry for entry in describe_doors(call)["operations"]}
    assert entries["submission.mark_handled"]["available"] is True
    assert entries["packet.apply"]["available"] is False
    assert (entries["door.describe"]["available"], entries["door.describe"]["unavailableReason"]) == (False, "This operation is not available on a shared stack.")
