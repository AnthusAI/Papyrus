"""The 48-hour window a machine may still send a Story's post in (features_backend/agents/announce-recovery.feature)."""
from __future__ import annotations

from datetime import datetime, timezone

from papyrus_content.announcements import blocked_drafts
from papyrus_content.announcements.recovery_window import LEFT_ALONE_WORDS, within_recovery_window
from papyrus_content.announcements.x_announce import XAnnouncer, XServices

NOW = datetime(2026, 12, 24, 6, 0, tzinfo=timezone.utc)


def test_a_time_inside_forty_eight_hours_is_in_the_window_and_older_or_unknown_is_not():
    assert within_recovery_window("2026-12-22T06:00:00Z", NOW)
    assert not within_recovery_window("2026-12-22T05:59:59Z", NOW)
    assert not within_recovery_window(None, NOW) and not within_recovery_window("", NOW)


def test_a_link_blocked_post_older_than_the_window_is_not_checked_again_by_a_wake(monkeypatch):
    rechecks = []
    monkeypatch.setattr("papyrus_content.announcements.x_announce.recheck_link", lambda *args, **kwargs: rechecks.append(1) or ({}, "checked again"))
    monkeypatch.setattr("papyrus_content.announcements.x_announce.finish", lambda deliveries, row, settings, **kwargs: row)
    monkeypatch.setattr("papyrus_content.announcements.x_announce.settings_view", lambda services: {})
    monkeypatch.setattr(blocked_drafts, "blocked_for_check", lambda row: False)
    monkeypatch.setattr(blocked_drafts, "blocked_for_link", lambda row: True)
    services = XServices(settings=lambda: {}, connection=lambda: {}, story=lambda lineage: None, site_origin=lambda: "https://news.example", guidelines_for=lambda story: "")
    announcer = XAnnouncer(services, type("Announcements", (), {"deliveries": None})(), None)

    def finished(created_at):
        considered = type("Considered", (), {"prepared": None, "existing": {"id": "d", "state": "blocked", "createdAt": created_at}, "lineage": "story"})()
        return announcer.finished(considered, None, now="2026-12-24T06:00:00Z")[0]

    assert finished("2026-12-15T05:00:00Z") == [f"x: blocked link check, {LEFT_ALONE_WORDS}"] and rechecks == []
    assert finished("2026-12-24T01:00:00Z") == ["x: blocked link check, checked again"] and rechecks == [1]


def test_a_draft_blocked_by_a_check_is_still_revisited_whatever_its_age(monkeypatch):
    revisits = []
    monkeypatch.setattr("papyrus_content.announcements.x_announce.revisit", lambda *args, **kwargs: revisits.append(1) or ({"id": "d", "state": "blocked"}, "redrafted"))
    monkeypatch.setattr("papyrus_content.announcements.x_announce.finish", lambda deliveries, row, settings, **kwargs: row)
    monkeypatch.setattr("papyrus_content.announcements.x_announce.settings_view", lambda services: {})
    monkeypatch.setattr(blocked_drafts, "blocked_for_check", lambda row: True)
    services = XServices(settings=lambda: {}, connection=lambda: {}, story=lambda lineage: None, site_origin=lambda: "https://news.example", guidelines_for=lambda story: "")
    announcer = XAnnouncer(services, type("Announcements", (), {"deliveries": None})(), None)
    considered = type("Considered", (), {"prepared": None, "existing": {"id": "d", "state": "blocked", "createdAt": "2026-12-01T05:00:00Z"}, "lineage": "story"})()
    assert announcer.finished(considered, None, now="2026-12-24T06:00:00Z")[0] == ["x: blocked draft, redrafted"] and revisits == [1]
