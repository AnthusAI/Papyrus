from __future__ import annotations

from caducus.notify.store import MemoryStore

from papyrus_content.notifications import trial_copies
from papyrus_content.notifications.sending import record_test_event, record_test_send

ADMIN = {"groups": ["admin"], "email": "ann@example.test", "emailVerified": True}
EDITOR = {"groups": ["editor"], "email": "ellie@example.test", "emailVerified": True}


def ask(store, identity, **wanted):
    return trial_copies.handle(store, {"identity": identity}, wanted, 1_000_100)


def test_a_copy_with_no_events_is_not_confirmed_and_one_with_a_delivery_is_delivered():
    store = MemoryStore()
    record_test_send(store, "m-1", 1_000_000)
    assert ask(store, EDITOR, op="status", messageId="m-1")["body"]["state"] == "not confirmed"
    record_test_event(store, {"eventType": "Delivery", "delivery": {"timestamp": "2026-12-24T05:19:03Z"}, "mail": {"messageId": "m-1"}})
    answer = ask(store, EDITOR, op="status", messageId="m-1")["body"]
    assert answer["state"] == "delivered" and answer["events"] == [{"type": "Delivery", "at": "2026-12-24T05:19:03Z"}] and answer["secondsSinceSent"] == 100


def test_a_bounce_outranks_a_delivery_and_an_unknown_message_is_not_found():
    store = MemoryStore()
    record_test_send(store, "m-2", 1_000_000)
    for kind in ("Delivery", "Bounce"):
        record_test_event(store, {"eventType": kind, "mail": {"messageId": "m-2"}, "bounce": {"bounceType": "Permanent"}})
    assert ask(store, EDITOR, op="status", messageId="m-2")["body"]["state"] == "bounced"
    assert ask(store, EDITOR, op="status", messageId="nope")["statusCode"] == 404


def test_only_an_admin_changes_the_tester_list_and_an_editor_may_read_it():
    store = MemoryStore()
    assert ask(store, EDITOR, op="testers", action="add", address="tess@example.test")["statusCode"] == 403
    assert ask(store, ADMIN, op="testers", action="add", address="  Tess@Example.test ")["body"]["testers"] == ["tess@example.test"]
    assert ask(store, EDITOR, op="testers")["body"]["testers"] == ["tess@example.test"]
    assert ask(store, ADMIN, op="testers", action="remove", address="tess@example.test")["body"]["testers"] == []
    assert ask(store, ADMIN, op="testers", action="add", address="not an address")["statusCode"] == 400


def test_a_reader_is_refused_and_an_ordinary_send_is_left_alone():
    store = MemoryStore()
    assert ask(store, {"groups": ["reader"]}, op="status", messageId="m-1")["statusCode"] == 403
    assert ask(store, EDITOR) is None
