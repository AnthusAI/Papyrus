from __future__ import annotations

from decimal import Decimal

from papyrus_content.announcements.channel import prices_from_settings
from papyrus_content.announcements.hashtags import (MAX_CANDIDATES, MIN_RECENT_POSTS, Activity, candidates_from, choose_by_activity, hashtag_check)
from papyrus_content.announcements.settings import DEFAULT_PRICES, validate


def test_candidates_are_normalised_deduplicated_and_capped():
    values = ["#Newsrooms", "newsrooms", "two words", "2026", " #AI ", *[f"T{number}" for number in range(20)]]
    found = candidates_from(values)
    assert found[:2] == ["#Newsrooms", "#AI"] and len(found) == MAX_CANDIDATES
    assert candidates_from(None) == [] and candidates_from("#NotAList") == []


def test_the_threshold_is_inclusive_and_the_busiest_tag_comes_first():
    counts = {"#Big": 5000, "#Edge": MIN_RECENT_POSTS, "#Quiet": MIN_RECENT_POSTS - 1, "#Mid": 400}
    assert choose_by_activity(counts) == ["#Big", "#Mid"]
    assert choose_by_activity({"#Edge": MIN_RECENT_POSTS, "#Quiet": MIN_RECENT_POSTS - 1}) == ["#Edge"]
    assert choose_by_activity({"#Quiet": 3}) == []


def test_ties_go_to_the_shorter_then_alphabetical():
    assert choose_by_activity({"#Bb": 100, "#Aa": 100, "#C": 100}) == ["#C", "#Aa"]


def test_each_hashtag_is_counted_once_and_the_first_failure_stops_the_rest():
    asked = []

    def count(query):
        asked.append(query)
        if query == "#Boom":
            raise RuntimeError("budget reached")
        return 7

    activity = Activity(count)
    assert activity.counts(["#A", "#a"]) == {"#A": 7, "#a": 7}
    assert activity.counts(["#A", "#Boom", "#Late"]) == {"#A": 7}
    assert activity.counts(["#Late"]) == {} and asked == ["#A", "#Boom"] and activity.error == "budget reached"


def test_the_record_lists_uncounted_candidates_as_none():
    record = hashtag_check(["#A", "#B"], {"#A": 9}, [], "paused")
    assert record["candidates"] == [{"tag": "#A", "posts": 9}, {"tag": "#B", "posts": None}] and record["lookupError"] == "paused" and record["passed"] is True


def test_the_count_price_comes_from_the_settings_or_xs_list_as_copied():
    default = prices_from_settings({"prices": DEFAULT_PRICES})["count_recent"]
    assert default[0] == Decimal("0.005") and "2026-12-04" in default[1]
    assert prices_from_settings({"prices": {**DEFAULT_PRICES, "countRecent": 0.01}})["count_recent"][0] == Decimal("0.01")


def test_a_count_price_is_optional_and_checked_when_given():
    base = {"mode": "off", "rules": [], "prices": dict(DEFAULT_PRICES)}
    assert "countRecent" not in validate(base, "not_connected")["prices"]
    assert validate({**base, "prices": {**DEFAULT_PRICES, "countRecent": 0.01}}, "not_connected")["prices"]["countRecent"] == 0.01
    try:
        validate({**base, "prices": {**DEFAULT_PRICES, "countRecent": -1}}, "not_connected")
    except Exception as error:
        assert "price" in str(error).lower()
    else:
        raise AssertionError("a negative price should be refused")
