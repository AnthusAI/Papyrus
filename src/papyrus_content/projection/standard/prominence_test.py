from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pytest

from papyrus_content.projection.standard.config import standard_settings_from_mapping
from papyrus_content.projection.standard.prominence import (
    FEATURE, LEAD, MINIMUM, age_days, fill_slots, in_dwell, plan_rows, stream_row_sizes, tier_of,
)
from papyrus_content.projection.standard.prominence_config import ProminenceSettings, prominence_settings_from_mapping

AS_OF = date(2026, 12, 9)
DWELL = {5: 21, 4: 7}


@dataclass(frozen=True)
class Card:
    slug: str
    date: str = "2026-12-08"
    updated: str = ""
    item_id: str = ""


def card(slug: str, days_old: int = 1, **fields) -> Card:
    return Card(slug, date=date.fromordinal(AS_OF.toordinal() - days_old).isoformat(), item_id=fields.pop("item_id", slug), **fields)


def slugs(cards) -> list[str]:
    return [entry.slug for entry in cards]


@pytest.mark.parametrize("stars, tier", [(5, LEAD), (4, FEATURE), (3, MINIMUM), (2, MINIMUM), (1, MINIMUM), (None, MINIMUM), (0, MINIMUM), (6, MINIMUM), ("5", MINIMUM), (True, MINIMUM), (4.5, MINIMUM)])
def test_tier_of(stars, tier):
    assert tier_of(stars) == tier


def test_a_missing_rating_is_never_a_number():
    assert tier_of(None) == MINIMUM
    assert not in_dwell(card("a"), None, AS_OF, DWELL)


def test_age_is_whole_utc_days_and_never_negative():
    assert age_days(card("a", 0), AS_OF) == 0
    assert age_days(Card("a", date="2026-12-08T23:59:59-05:00"), AS_OF) == 0   # 04:59 UTC on the 9th
    assert age_days(Card("a", date="2026-12-31"), AS_OF) == 0
    assert age_days(Card("a", date=""), AS_OF) is None


@pytest.mark.parametrize("stars, days_old, expected", [(5, 21, True), (5, 22, False), (4, 7, True), (4, 8, False), (3, 0, False), (2, 0, False), (1, 0, False), (None, 0, False)])
def test_dwell_windows_are_inclusive(stars, days_old, expected):
    assert in_dwell(card("a", days_old), stars, AS_OF, DWELL) is expected


def test_an_entry_without_a_date_is_never_in_a_window():
    assert not in_dwell(Card("a", date=""), 5, AS_OF, DWELL)


def fill(entries, rating, lead=1, feature=2):
    return fill_slots(entries, lambda entry: rating.get(entry.slug), as_of=AS_OF, lead_slots=lead, feature_slots=feature, dwell=DWELL)


def test_two_five_stars_one_lead_slot_the_newer_leads_and_the_other_takes_a_feature_slot():
    entries = [card("old", 10), card("new", 2), card("plain", 1)]
    result = fill(entries, {"old": 5, "new": 5})
    assert slugs(result.lead) == ["new"]
    assert slugs(result.feature) == ["old"]
    assert slugs(result.minimum) == ["plain"]


def test_a_four_star_never_takes_a_lead_slot():
    result = fill([card("four", 1)], {"four": 4}, lead=1, feature=0)
    assert result.lead == () and result.feature == ()
    assert slugs(result.minimum) == ["four"]


def test_three_four_stars_two_feature_slots_the_oldest_overflows_to_the_stream():
    entries = [card("a", 5), card("b", 3), card("c", 1)]
    result = fill(entries, {"a": 4, "b": 4, "c": 4})
    assert slugs(result.feature) == ["c", "b"]
    assert slugs(result.minimum) == ["a"]


def test_leftover_five_stars_precede_four_stars_in_feature_slots():
    entries = [card("five-a", 3), card("five-b", 2), card("four", 1)]
    result = fill(entries, {"five-a": 5, "five-b": 5, "four": 4}, lead=1, feature=2)
    assert slugs(result.lead) == ["five-b"]
    assert slugs(result.feature) == ["five-a", "four"]


def test_a_five_star_after_its_window_is_a_stream_card_at_its_ranked_place():
    entries = [card("rank-1", 1), card("expired", 30), card("rank-3", 1)]
    result = fill(entries, {"expired": 5})
    assert result.plain
    assert slugs(result.minimum) == ["rank-1", "expired", "rank-3"]


def test_a_four_star_features_for_a_shorter_time_than_a_five_star():
    entries = [card("five", 10), card("four", 10)]
    result = fill(entries, {"five": 5, "four": 4})
    assert slugs(result.lead) == ["five"] and result.feature == ()
    assert slugs(result.minimum) == ["four"]


def test_unrated_one_and_two_stars_are_never_above_minimum():
    entries = [card("none"), card("one"), card("two"), card("three")]
    result = fill(entries, {"one": 1, "two": 2, "three": 3})
    assert result.plain and slugs(result.minimum) == ["none", "one", "two", "three"]


def test_equal_dates_break_by_updated_then_slug_then_item_id():
    entries = [
        Card("b", "2026-12-08", "2026-12-08T10:00:00Z", "2"),
        Card("a", "2026-12-08", "2026-12-08T10:00:00Z", "9"),
        Card("c", "2026-12-08", "2026-12-08T11:00:00Z", "1"),
        Card("a", "2026-12-08", "2026-12-08T10:00:00Z", "3"),
    ]
    result = fill_slots(entries, lambda _: 5, as_of=AS_OF, lead_slots=4, feature_slots=0, dwell=DWELL)
    assert [(entry.slug, entry.item_id) for entry in result.lead] == [("c", "1"), ("a", "3"), ("a", "9"), ("b", "2")]


def test_the_stream_keeps_the_given_ranking_order_with_featured_removed():
    entries = [card("m1"), card("star"), card("m2"), card("f"), card("m3")]
    result = fill(entries, {"star": 5, "f": 4})
    assert slugs(result.minimum) == ["m1", "m2", "m3"]


def test_no_ratings_leaves_the_list_unchanged():
    entries = [card("a"), card("b")]
    result = fill(entries, {})
    assert result.plain and result.minimum == tuple(entries)


# --- configuration ---------------------------------------------------------------------------------------------------------------------------------------


def test_defaults_when_absent():
    settings = standard_settings_from_mapping({"site": {"name": "S"}}).listings.prominence
    assert settings == ProminenceSettings()
    assert settings.mode == "signals" and settings.dwell_days == {5: 21, 4: 7} and settings.max_columns == 3
    assert (settings.slots_for("group").lead, settings.slots_for("group").feature, settings.slots_for("group").stream_rows) == (1, 1, 1)
    assert settings.slots_for("home").stream_rows is None
    assert settings.slots_for("sectionFront").stream_rows == 3 and settings.slots_for("listing").stream_rows == 4
    assert {kind: settings.slots_for(kind).briefs for kind in ("group", "home", "sectionFront", "listing")} == {"group": 15, "home": 12, "sectionFront": 8, "listing": 8}


def test_partial_config_keeps_the_other_defaults():
    settings = prominence_settings_from_mapping({"dwellDays": {"4": 3}, "slots": {"home": {"feature": 0}}, "mode": "position"})
    assert settings.mode == "position" and settings.dwell_days == {5: 21, 4: 3}
    assert settings.slots_for("home").lead == 1 and settings.slots_for("home").feature == 0
    assert settings.slots_for("listing").feature == 2


def test_projection_json_parses_through_listings():
    settings = standard_settings_from_mapping({"site": {"name": "S"}, "listings": {"prominence": {"dwellDays": {"5": 30, "4": 10}}}}).listings.prominence
    assert settings.dwell_days == {5: 30, 4: 10}


@pytest.mark.parametrize("raw, key", [
    ({"dwellDays": {"5": 3, "4": 7}}, "listings.prominence.dwellDays.5"),
    ({"dwellDays": {"5": -1}}, "listings.prominence.dwellDays.5"),
    ({"dwellDays": {"4": 1.5}}, "listings.prominence.dwellDays.4"),
    ({"dwellDays": {"4": True}}, "listings.prominence.dwellDays.4"),
    ({"dwellDays": {"3": 1}}, "listings.prominence.dwellDays"),
    ({"mode": "stars"}, "listings.prominence.mode"),
    ({"slots": {"home": {"lead": -1}}}, "listings.prominence.slots.home.lead"),
    ({"slots": {"listing": {"streamRows": "3"}}}, "listings.prominence.slots.listing.streamRows"),
    ({"slots": {"footer": {"lead": 1}}}, "listings.prominence.slots"),
    ({"slots": {"home": {"wide": 1}}}, "listings.prominence.slots.home"),
    ({"maxColumns": 4}, "listings.prominence.maxColumns"),
    ({"maxColumns": 3.0}, "listings.prominence.maxColumns"),
    ({"surprise": 1}, "listings.prominence"),
])
def test_bad_settings_are_refused_naming_the_key(raw, key):
    with pytest.raises(ValueError) as error:
        prominence_settings_from_mapping(raw)
    assert key in str(error.value)


# --- the row packer --------------------------------------------------------------------------------------------------------------------------------------


def stream(count: int, prefix: str = "s") -> list[Card]:
    return [Card(f"{prefix}{number}") for number in range(1, count + 1)]


def shape(plan) -> list[tuple[str, list[str]]]:
    return [(row.kind, slugs(row.entries)) for row in plan.rows]


def test_no_featured_cards_is_an_even_grid_of_threes():
    plan = plan_rows([], [], stream(12))
    assert [row.columns for row in plan.rows] == [3, 3, 3, 3] and all(row.kind == "stream" for row in plan.rows)
    assert plan.unplaced == ()


def test_a_lead_row_stacks_two_stream_cards_beside_it():
    plan = plan_rows([Card("L")], [], stream(8))
    assert shape(plan)[0] == ("lead", ["L", "s1", "s2"])
    assert plan.rows[0].tier == LEAD
    assert slugs(plan.rows[1].entries) == ["s3", "s4", "s5"] and slugs(plan.entries) == ["L", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8"][:len(plan.entries)]


def test_a_lead_with_one_stream_card_left_goes_solo_and_the_card_stays_in_the_stream():
    plan = plan_rows([Card("L")], [], stream(1))
    assert shape(plan) == [("solo", ["L"]), ("stream", ["s1"])]
    assert plan.rows[0].tier == LEAD


def test_feature_rows_mirror_alternately_with_one_stream_card_beside():
    plan = plan_rows([], [Card("F1"), Card("F2"), Card("F3")], stream(9))
    assert shape(plan)[:3] == [("feature", ["F1", "s1"]), ("feature", ["F2", "s2"]), ("feature", ["F3", "s3"])]
    assert [row.mirrored for row in plan.rows[:3]] == [False, True, False]


def test_a_feature_with_no_stream_card_left_is_a_solo_anchor():
    plan = plan_rows([], [Card("F1"), Card("F2")], stream(1))
    assert shape(plan) == [("feature", ["F1", "s1"]), ("solo", ["F2"])]
    assert plan.rows[1].tier == FEATURE


def test_lead_then_feature_then_stream_and_reading_order_is_planned_order():
    plan = plan_rows([Card("L")], [Card("F")], stream(10))
    assert slugs(plan.entries) == ["L", "s1", "s2", "F", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10"][:len(plan.entries)]
    assert [row.kind for row in plan.rows][:2] == ["lead", "feature"]


@pytest.mark.parametrize("count, sizes", [(0, []), (1, [1]), (2, [2]), (3, [3]), (4, [2, 2]), (5, [3, 2]), (6, [3, 3]), (7, [3, 3]), (11, [3, 3]), (12, [3, 3, 3, 3]), (14, [3, 3, 3, 3])])
def test_stream_rows_are_whole_rows_trimmed_to_sixes_else_two_and_two(count, sizes):
    assert stream_row_sizes(count, 3) == sizes


def test_trimmed_stream_cards_are_reported_unplaced():
    plan = plan_rows([], [], stream(8))
    assert len(plan.entries) == 6 and slugs(plan.unplaced) == ["s7", "s8"]


def test_stream_rows_caps_the_stream():
    plan = plan_rows([], [], stream(20), stream_rows=2)
    assert [row.columns for row in plan.rows] == [3, 3] and len(plan.unplaced) == 14


def test_never_more_than_three_across():
    plan = plan_rows([Card("L")], [Card("F")], stream(30), max_columns=9)
    assert plan.max_columns == 3 and all(row.columns <= 3 and len(row.entries) <= 3 for row in plan.rows)


def test_two_columns_have_no_cards_beside_the_lead_and_one_beside_nothing():
    plan = plan_rows([Card("L")], [Card("F")], stream(4), max_columns=2)
    assert shape(plan) == [("solo", ["L"]), ("solo", ["F"]), ("stream", ["s1", "s2"]), ("stream", ["s3", "s4"])]


def test_the_planner_is_deterministic():
    first = plan_rows([Card("L")], [Card("F")], stream(10), stream_rows=2)
    assert first == plan_rows([Card("L")], [Card("F")], stream(10), stream_rows=2)
