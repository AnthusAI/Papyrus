"""Every operation the announcements write door can run is in the operation table, and `resume` and `set-budget` reach the Delivery write through the real entry points (PPY-fd1430).

6.46.0 shipped `announcements_resume_deliveries` with a handler and a place on the door's list but no row in the operation table, so the image service refused it as
an unknown operation before any handler ran; the tests that called the handler directly could not see it."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from papyrus_content import image_service
from papyrus_content.announcements import handlers as announcement_handlers
from papyrus_content.announcements import review_handlers
from papyrus_content.announcements.deliver_due_test import RELEASE, Site
from papyrus_content.announcements.edit_handlers import DOOR_EDIT_OPERATIONS
from papyrus_content.announcements.operations import Services
from papyrus_content.announcements.records import BLOCKED, BUDGET_REACHED_CODE, PAUSED_CODE, READY
from papyrus_content.announcements.review_handlers import DOOR_WRITE_OPERATIONS, PERSON_SESSION, door_write_handlers
from papyrus_content.images.handlers import HANDLERS, Caller, execute
from papyrus_content.images.operations import BY_NAME

EVERY_NAME_A_DOOR_HANDLER_ANSWERS_TO = tuple(sorted(door_write_handlers(object())))
EVERY_NAME_ANY_HANDLER_TABLE_ANSWERS_TO = {
    "the image handlers": tuple(sorted(HANDLERS)),
    "the signed-in announcement handlers": tuple(sorted(announcement_handlers.signed_in_handlers(lambda: object()))),
    "the announcements write door": EVERY_NAME_A_DOOR_HANDLER_ANSWERS_TO,
}


@pytest.mark.parametrize("table_name", sorted(EVERY_NAME_ANY_HANDLER_TABLE_ANSWERS_TO))
def test_no_handler_answers_to_a_name_the_operation_table_does_not_have(table_name):
    unregistered = [name for name in EVERY_NAME_ANY_HANDLER_TABLE_ANSWERS_TO[table_name] if name not in BY_NAME]
    assert not unregistered, f"{table_name} has handlers for {unregistered}, which the operation table (images/operations.py) does not list: the image service refuses them as unknown_operation."


def test_every_operation_the_write_door_lists_has_a_door_handler_and_every_door_handler_is_listed():
    assert set(DOOR_WRITE_OPERATIONS) == set(EVERY_NAME_A_DOOR_HANDLER_ANSWERS_TO)
    assert set(DOOR_EDIT_OPERATIONS) <= set(DOOR_WRITE_OPERATIONS)


def test_every_operation_the_write_door_lists_is_a_write_of_the_announcements_group_the_table_knows():
    for name in DOOR_WRITE_OPERATIONS:
        item = BY_NAME[name]
        assert (item.group, item.effect) == ("announcements", "write"), name


NOW = datetime(2026, 11, 22, 9, 0, tzinfo=timezone.utc)
CALLER_NAME = "ada@example.test"


class DoorAsTheSiteFunction:
    """The person's client: its GraphQL call is answered by the image service function's own entry point, over the site's records."""

    def __init__(self, site: Site, *, person_session: bool):
        self.site = site
        self.person_session = person_session
        self.calls: list[str] = []

    def graphql(self, mutation: str, variables: dict) -> dict:
        self.calls.append(variables["op"])
        event = {"fieldName": "announcementsWrite", "identity": {"claims": {"email": CALLER_NAME}, "groups": ["admin"], "username": "ada"},
                 "arguments": {"op": variables["op"], "input": variables["input"], "requestId": variables["requestId"], "actorKind": variables.get("actorKind")}}
        answer = image_service.handle(event, env={}, client_factory=lambda: self.site.backend, files_factory=lambda client: self.site.deliveries.files,
                                      delivery_files_factory=lambda client: self.site.deliveries.files, delivery_timers_factory=lambda: None)
        return {review_handlers.WRITE_DOOR: json.dumps(answer)}


def blocked_delivery(site: Site, reason: str) -> str:
    row = site.draft(approval="none")
    site.deliveries.block(row, reason, by="worker", now=RELEASE)
    return row["id"]


def commands_of_a_person(site: Site, monkeypatch, door) -> tuple[dict, DoorAsTheSiteFunction]:
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    client = DoorAsTheSiteFunction(site, person_session=door == PERSON_SESSION)
    services = Services(client=client, x=None, control=site.control, deliveries=site.deliveries)
    monkeypatch.setattr(announcement_handlers, "build_services", lambda *arguments, **keywords: services)
    monkeypatch.setattr(announcement_handlers, "_publication", lambda client: "publication")
    monkeypatch.setattr(review_handlers, "_publication", lambda client: "publication")
    return announcement_handlers.signed_in_handlers(lambda: client, door=door), client


ENTRY_POINTS = [pytest.param(True, id="the person's own sign-in on the command line"), pytest.param(PERSON_SESSION, id="the connector's hosted tools")]


@pytest.mark.parametrize("door", ENTRY_POINTS)
def test_resume_puts_a_delivery_that_waited_on_a_pause_back_to_ready_through_the_door(door, monkeypatch):
    site = Site()
    waiting = blocked_delivery(site, PAUSED_CODE)
    site.functions.manual_pause(True, "ada", "for a look")
    handlers, client = commands_of_a_person(site, monkeypatch, door)

    envelope = execute("announcements_resume", {"reason": "looked"}, Caller(kind="person", subject=CALLER_NAME), handlers)

    assert envelope["ok"], envelope
    assert client.calls == ["announcements_resume_deliveries"]
    assert [row["id"] for row in envelope["result"]["released"]] == [waiting]
    assert site.deliveries.get(waiting)["state"] == READY and not site.deliveries.get(waiting).get("blockedReason")


@pytest.mark.parametrize("door", ENTRY_POINTS)
def test_a_bigger_budget_puts_a_delivery_that_hit_the_budget_back_to_ready_through_the_door(door, monkeypatch):
    site = Site()
    waiting = blocked_delivery(site, BUDGET_REACHED_CODE)
    handlers, client = commands_of_a_person(site, monkeypatch, door)

    envelope = execute("announcements_settings_set", {"budget": "50.00"}, Caller(kind="person", subject=CALLER_NAME), handlers)

    assert envelope["ok"], envelope
    assert client.calls == ["announcements_resume_deliveries"]
    assert [row["id"] for row in envelope["result"]["released"]] == [waiting]
    assert site.deliveries.get(waiting)["state"] == READY


def test_a_delivery_that_is_no_longer_blocked_on_a_guard_is_left_as_it_is_by_the_door(monkeypatch):
    site = Site()
    failed = site.draft(approval="none")
    site.deliveries.block(failed, "check failed", by="worker", now=RELEASE)
    handlers, client = commands_of_a_person(site, monkeypatch, True)
    envelope = DoorAsTheSiteFunction(site, person_session=False).graphql(
        "", {"op": "announcements_resume_deliveries", "input": json.dumps({"deliveries": [failed["id"]], "now": RELEASE}), "requestId": "r1"})
    answer = json.loads(envelope[review_handlers.WRITE_DOOR])
    assert answer["ok"] and answer["result"]["resumed"] == []
    assert site.deliveries.get(failed["id"])["state"] == BLOCKED
