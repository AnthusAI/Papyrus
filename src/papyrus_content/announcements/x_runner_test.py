from papyrus_content.announcements.x_runner import _oldest_release_first


def test_x_deliveries_go_oldest_release_first_then_due_then_id_with_missing_times_last():
    rows = [
        {"id": "d", "releaseAt": None, "dueAt": "2026-11-17T09:30:00Z"},
        {"id": "c", "releaseAt": "2026-11-17T08:59:00Z", "dueAt": "2026-11-17T09:30:00Z"},
        {"id": "b", "releaseAt": "2026-11-17T08:58:00Z", "dueAt": "2026-11-17T09:30:00Z"},
        {"id": "a", "releaseAt": "2026-11-17T08:58:00Z", "dueAt": "2026-11-17T09:00:00Z"},
        {"id": "e", "releaseAt": "2026-11-17T08:59:00Z", "dueAt": None},
    ]
    assert [row["id"] for row in sorted(rows, key=_oldest_release_first)] == ["a", "b", "c", "e", "d"]
