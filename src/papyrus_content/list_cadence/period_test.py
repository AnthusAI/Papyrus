"""Periods of a periodic list without a site, and the retired family field (behaviour: features_backend/readers/independent-lists.feature)."""
from datetime import datetime, timezone

import pytest

from papyrus_content.list_cadence.period import next_period_start, period_start
from papyrus_content.list_cadence.settings import ListSettingsError, validate_document, validate_list

from .list_cadence_test import entry


def test_a_stored_family_is_refused_in_words_until_it_is_removed():
    with pytest.raises(ListSettingsError, match="family no longer exists"):
        validate_list("daily", {**entry("daily"), "family": "new-stories"})


def test_two_lists_of_one_cadence_are_separate_audiences_and_may_coexist():
    document = {"schemaVersion": 1, "lists": {"first": entry("daily"), "second": entry("daily"), "weekly": entry("weekly", sendAt={"day": "monday", "time": "04:00"})}}
    assert sorted(validate_document(document)["lists"]) == ["first", "second", "weekly"]


def test_a_daily_period_starts_one_day_before_in_the_lists_own_calendar():
    scheduled = datetime(2026, 11, 5, 11, 0, tzinfo=timezone.utc)   # 06:00 in New York
    assert period_start(entry("daily"), scheduled) == datetime(2026, 11, 4, 11, 0, tzinfo=timezone.utc)


def test_a_clock_change_does_not_move_the_local_start():
    # The clocks go back on 2026-11-01: the day before 06:00 EST on the 1st is 06:00 EDT, an hour earlier in UTC than 24 hours before.
    scheduled = datetime(2026, 11, 1, 11, 0, tzinfo=timezone.utc)
    assert period_start(entry("daily"), scheduled) == datetime(2026, 10, 31, 10, 0, tzinfo=timezone.utc)


def test_a_weekly_period_starts_one_week_before():
    scheduled = datetime(2026, 11, 16, 9, 0, tzinfo=timezone.utc)   # Monday 04:00 in New York
    assert period_start(entry("weekly", sendAt={"day": "monday", "time": "04:00"}), scheduled) == datetime(2026, 11, 9, 9, 0, tzinfo=timezone.utc)


def test_an_every_item_list_has_no_period():
    with pytest.raises(ValueError):
        period_start(entry("each"), datetime(2026, 11, 5, tzinfo=timezone.utc))


def _utc(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


def test_the_next_daily_period_start_is_the_next_scheduled_time_after_now():
    daily = entry("daily", sendAt={"time": "06:00"})
    assert next_period_start(daily, _utc(2026, 11, 4, 17, 0)) == _utc(2026, 11, 5, 11, 0)   # noon in New York: the next 06:00 is tomorrow's
    assert next_period_start(daily, _utc(2026, 11, 4, 9, 0)) == _utc(2026, 11, 4, 11, 0)    # 04:00 local: today's 06:00 is still ahead
    assert next_period_start(daily, _utc(2026, 11, 4, 11, 0)) == _utc(2026, 11, 5, 11, 0), "at the start itself the next one is the following day"


def test_the_next_weekly_period_start_is_the_next_named_weekday():
    weekly = entry("weekly", sendAt={"day": "monday", "time": "04:00"})
    assert next_period_start(weekly, _utc(2026, 11, 4, 17, 0)) == _utc(2026, 11, 9, 9, 0)   # Wednesday: Monday the 9th, 04:00 EST
    assert next_period_start(weekly, _utc(2026, 11, 9, 9, 0)) == _utc(2026, 11, 16, 9, 0)
    assert next_period_start(entry("weekly", sendAt={"day": "sunday", "time": "04:00"}), _utc(2026, 11, 4, 17, 0)) == _utc(2026, 11, 8, 9, 0)


def test_the_next_period_start_keeps_the_local_time_across_a_clock_change():
    daily = entry("daily", sendAt={"time": "06:00"})
    # The clocks go back on 2026-11-01: 06:00 on the 31st is EDT (10:00 UTC), 06:00 on the 1st is EST (11:00 UTC).
    assert next_period_start(daily, _utc(2026, 10, 31, 12, 0)) == _utc(2026, 11, 1, 11, 0)


def test_an_every_item_list_has_no_next_period_start():
    with pytest.raises(ValueError):
        next_period_start(entry("each"), _utc(2026, 11, 5))


def _lists(*entries):
    return [{"id": list_id, **value} for list_id, value in entries]
