"""The scheduled list of the Announcements (PPY-802c06): the Deliveries waiting for a time, soonest first, with their Stories and words."""
from . import lines
from .deliveries import Deliveries
from .records import due_key
from .records_fakes import RecordsBackend

NOW = "2026-12-08T12:00:00Z"


def backend_with(*deliveries):
    backend = RecordsBackend()
    for number, (due, state) in enumerate(deliveries, 1):
        backend.create_record("Delivery", {"id": f"delivery-{number}", "announcementId": f"announcement-{number}", "channel": "x", "accountId": "handle-1", "generation": 1, "state": state,
                                           "dueKey": due_key(), "dueAt": due, "releaseAt": due})
    return backend


def read(backend, monkeypatch, **options):
    monkeypatch.setattr(lines, "_titles", lambda client, announcement_ids: {announcement_id: [{"lineageId": f"story-{announcement_id[-1]}", "title": f"Story {announcement_id[-1]}", "versionLookedAt": 1}]
                                                                        for announcement_id in announcement_ids})
    monkeypatch.setattr(Deliveries, "text", lambda self, row: f"Words of {row['id']}")
    return lines.scheduled(backend, NOW, limit=options.pop("limit", 25), **options)


def test_list_scheduled_returns_future_deliveries_soonest_first_with_story_and_words(monkeypatch):
    backend = backend_with(("2026-12-10T09:00:00Z", "ready"), ("2026-12-09T09:00:00Z", "drafted"), ("2026-12-07T09:00:00Z", "ready"), ("2026-12-11T09:00:00Z", "sent"))
    page = read(backend, monkeypatch)
    assert [line["id"] for line in page["scheduled"]] == ["delivery-2", "delivery-1"], "overdue and finished Deliveries are not scheduled"
    first = page["scheduled"][0]
    assert first["stories"] == [{"lineageId": "story-2", "title": "Story 2", "versionLookedAt": 1}] and first["text"] == "Words of delivery-2" and first["state"] == "drafted" and first["channel"] == "x"
    assert page["next"] is None


def test_list_scheduled_pages_with_after_and_stops_before_a_limit(monkeypatch):
    backend = backend_with(("2026-12-09T09:00:00Z", "ready"), ("2026-12-10T09:00:00Z", "ready"), ("2026-12-11T09:00:00Z", "ready"), ("2026-12-12T09:00:00Z", "ready"))
    first = read(backend, monkeypatch, limit=2)
    assert [line["id"] for line in first["scheduled"]] == ["delivery-1", "delivery-2"] and first["next"] == "2026-12-10T09:00:00Z"
    second = read(backend, monkeypatch, limit=2, after=first["next"])
    assert [line["id"] for line in second["scheduled"]] == ["delivery-3", "delivery-4"] and second["next"] is None
    bounded = read(backend, monkeypatch, before="2026-12-11T09:00:00Z")
    assert [line["id"] for line in bounded["scheduled"]] == ["delivery-1", "delivery-2"]
    assert read(backend, monkeypatch, before="2026-12-01T00:00:00Z")["scheduled"] == []


def test_the_operation_is_served_by_the_list_handlers_and_is_a_read():
    from papyrus_content.images.operations import BY_NAME

    from .list_handlers import LIST_HANDLERS

    assert "announcements_scheduled" in LIST_HANDLERS and BY_NAME["announcements_scheduled"].effect == "read" and BY_NAME["announcements_scheduled"].group == "announcements"
