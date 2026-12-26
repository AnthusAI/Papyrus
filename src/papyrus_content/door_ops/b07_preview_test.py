from __future__ import annotations

import json

import pytest

from papyrus_content.door_ops import b07
from papyrus_content.door_ops.door import STAFF_DOOR, run_door
from papyrus_content.door_ops.door_fakes import NOW, DoorWorld, door_event, person
from papyrus_content.images.safe_fetch import FetchRefused, SafeFetcher
from papyrus_content.link_exploration import Exploration, PageMetadata
from papyrus_content.reference_images import preview_attachment_id
from papyrus_content.tenant_context import build_event_tenant_context
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

EDITOR_PERSON = person("edie", "editor")
PICTURE = "https://pictures.example.org/a.jpg"


@pytest.fixture(autouse=True)
def dedicated_site_without_a_tenant(monkeypatch):
    for name in ("PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture()
def pages(monkeypatch):
    asked = {"pages": [], "pictures": [], "metadata": PageMetadata(PICTURE, "A dek", "Example News", "The real title"), "type": "image/png"}

    def read_page(address):
        asked["pages"].append(address)
        return Exploration(True, address, via="direct", metadata=asked["metadata"]) if asked["metadata"] else Exploration(False, None, failure="blocked")

    def picture_type_at(address):
        asked["pictures"].append(address)
        if asked["type"] is None:
            raise FetchRefused("not a picture")
        return asked["type"]

    monkeypatch.setattr(b07, "read_page", read_page)
    monkeypatch.setattr(b07, "picture_type_at", picture_type_at)
    return asked


@pytest.fixture()
def world():
    made = DoorWorld()
    made.add_reference("ref-1")
    return made


def preview(world, identity=EDITOR_PERSON, reference_id="ref-1", request_id="request-0001", **fields):
    event = door_event(STAFF_DOOR, "reference.preview", {"referenceId": reference_id, **fields}, identity=identity, request_id=request_id, actorKind="person")
    return run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=world.services, log=world.logged.append)


@pytest.mark.parametrize("group,admitted", [("editor", True), ("admin", True), ("reader", False)])
def test_editors_and_admins_may_store_a_preview_and_readers_may_not(world, pages, group, admitted):
    answer = preview(world, person("pat", group))
    assert answer["ok"] is admitted
    assert len(world.attachment_writes) == int(admitted)


def test_it_writes_the_one_preview_row_from_the_stored_address(world, pages):
    answer = preview(world)["result"]
    assert (answer["action"], answer["withImage"], answer["pageTitle"], answer["cardCopiesDiffer"]) == ("written", True, "The real title", True)
    assert pages["pages"] == ["https://ref-1.example.org/page"] and pages["pictures"] == [PICTURE]
    [(kind, row)] = world.attachment_writes
    assert (kind, row["id"], row["role"], row["sortKey"], row["referenceId"]) == ("create", preview_attachment_id({"id": "ref-1"}), "preview", "002-preview", "ref-1")
    assert (row["sourceUri"], row["mediaType"], row["importedAt"]) == (PICTURE, "image/png", NOW)


@pytest.mark.parametrize("extra", [{"role": "source"}, {"sortKey": "001-source"}, {"sourceUri": "https://other.example.org"}, {"refresh": "maybe"}])
def test_the_caller_cannot_name_the_row_or_an_address(world, pages, extra):
    assert preview(world, **extra)["error"] == "invalid_input"
    assert world.attachment_writes == [] and pages["pages"] == []


def test_a_dry_run_reads_the_page_and_writes_nothing(world, pages):
    answer = preview(world, dryRun="true")["result"]
    assert (answer["action"], answer["withImage"]) == ("would-write", True)
    assert world.attachment_writes == []


def test_a_stored_preview_is_kept_unless_a_refresh_is_asked_for(world, pages):
    preview(world)
    assert preview(world, request_id="request-0002")["result"]["action"] == "exists"
    assert preview(world, request_id="request-0003", refresh="true")["result"]["action"] == "written"
    assert [kind for kind, _ in world.attachment_writes] == ["create", "update"] and len(pages["pages"]) == 2


def test_a_picture_an_editor_chose_is_never_replaced(world, pages):
    row_id = preview_attachment_id({"id": "ref-1"})
    world.attachments[row_id] = {"id": row_id, "sourceUri": PICTURE, "metadata": json.dumps({"via": "editor"})}
    assert preview(world, refresh="true")["result"]["action"] == "exists"
    assert world.attachment_writes == []


def test_a_preview_another_writer_stored_meanwhile_is_left(world, pages):
    world.concurrent_change = True
    assert preview(world)["result"]["action"] == "exists"


def test_a_picture_the_safe_fetch_refuses_is_not_stored_and_does_not_lose_an_earlier_one(world, pages):
    pages["type"] = None
    assert preview(world)["result"]["withImage"] is False
    [(_, row)] = world.attachment_writes
    assert row["sourceUri"] is None and "imageUrl" not in json.loads(row["metadata"]) and json.loads(row["metadata"])["description"] == "A dek"
    pages["type"] = "image/png"
    preview(world, request_id="request-0002", refresh="true")
    pages["type"] = None
    assert preview(world, request_id="request-0003", refresh="true")["result"]["action"] == "picture-refused"
    assert world.attachments[row["id"]]["sourceUri"] == PICTURE


def test_a_plain_picture_address_is_fetched_and_stored_as_https(world, pages):
    pages["metadata"] = PageMetadata("http://pictures.example.org/a.jpg")
    preview(world)
    assert pages["pictures"] == [PICTURE] and world.attachment_writes[0][1]["sourceUri"] == PICTURE


def test_an_unreadable_page_writes_nothing(world, pages):
    pages["metadata"] = None
    assert preview(world)["result"]["action"] == "page-unreadable"
    assert world.attachment_writes == []


def test_a_missing_an_older_and_another_tenants_reference_read_the_same(world, pages, monkeypatch):
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "alpha")
    world.add_reference("ref-old", versionState="superseded")
    world.add_reference("ref-beta", tenantId="beta")
    answers = [preview(world, reference_id=name, request_id=f"request-{name}") for name in ("ref-old", "ref-beta", "ref-gone")]
    assert {answer["error"] for answer in answers} == {"not_found"} and len({answer["message"] for answer in answers}) == 1
    assert pages["pages"] == []


def test_a_shared_stack_has_it_switched_off(world, pages, monkeypatch):
    monkeypatch.setenv(TENANCY_MODE_ENVIRONMENT_VARIABLE, "shared")
    assert preview(world, person("edie", papyrus_tenant_editor="alpha"))["error"] == "not_available"


@pytest.mark.parametrize("address", ["https://169.254.169.254/latest/meta-data", "https://10.0.0.1/a.png", "https://[::1]/a.png"])
def test_the_picture_fetch_is_the_safe_one_and_refuses_an_address_that_is_not_public(address):
    assert b07.checked_picture(address) is None


def test_the_picture_fetch_judges_the_bytes_and_stops_at_the_size_limit(monkeypatch):
    with pytest.raises(FetchRefused):
        SafeFetcher._judged(b"<html>not a picture</html>", PICTURE, PICTURE)
    from papyrus_content.picture_limits import MAX_PICTURE_BYTES
    assert SafeFetcher().max_bytes == MAX_PICTURE_BYTES


def test_the_page_is_not_read_from_an_address_that_is_not_public():
    assert b07.read_page("http://127.0.0.1/admin").failure == "not_public"
