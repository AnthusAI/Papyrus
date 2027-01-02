from __future__ import annotations

from datetime import datetime, timezone

from .quiet_hours import latest_quiet_end, quiet_until

NIGHT = {"from": "22:00", "until": "07:00", "timeZone": "America/New_York"}


def at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def test_a_night_crossing_midnight_ends_in_the_morning():
    assert quiet_until(NIGHT, at("2026-11-17T04:00:00Z")) == at("2026-11-17T12:00:00Z")   # 23:00 the evening before
    assert quiet_until(NIGHT, at("2026-11-17T09:00:00Z")) == at("2026-11-17T12:00:00Z")   # 04:00 the same morning


def test_the_start_is_inside_and_the_end_is_not():
    assert quiet_until(NIGHT, at("2026-11-17T03:00:00Z")) == at("2026-11-17T12:00:00Z")   # 22:00 exactly
    assert quiet_until(NIGHT, at("2026-11-17T12:00:00Z")) is None                         # 07:00 exactly


def test_the_day_is_outside_and_no_setting_is_no_hours():
    assert quiet_until(NIGHT, at("2026-11-17T15:00:00Z")) is None
    assert quiet_until(None, at("2026-11-17T04:00:00Z")) is None


def test_a_window_within_one_day_does_not_cross_midnight():
    nap = {"from": "13:00", "until": "15:00", "timeZone": "UTC"}
    assert quiet_until(nap, at("2026-11-17T14:00:00Z")) == at("2026-11-17T15:00:00Z")
    assert quiet_until(nap, at("2026-11-17T15:00:00Z")) is None


def test_the_clock_change_keeps_the_local_hours():
    assert quiet_until(NIGHT, at("2026-11-01T03:00:00Z")) == at("2026-11-01T12:00:00Z")   # clocks go back that night: 07:00 is then 12:00 UTC, not 11:00
    assert quiet_until(NIGHT, at("2026-03-08T03:00:00Z")) == at("2026-03-08T11:00:00Z")   # clocks go forward: 07:00 EDT is 11:00 UTC


def test_the_longest_of_the_lists_hours_wins_and_unknown_lists_have_none():
    lists = {"a": {"quietHours": NIGHT}, "b": {"quietHours": {"from": "23:00", "until": "08:00", "timeZone": "America/New_York"}}, "c": {}}
    assert latest_quiet_end(lists, ["a", "b", "c", "plugin-only"], at("2026-11-17T04:30:00Z")) == at("2026-11-17T13:00:00Z")
    assert latest_quiet_end(lists, ["c", "plugin-only"], at("2026-11-17T04:30:00Z")) is None
