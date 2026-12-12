from datetime import date

import pytest

from .topic_sample import default_seed, draw, period_bounds, rank_of, replay, placement_text, resolve_period, sample_document, share_per_day


def rows(counts, year_month="2026-04"):
    found = []
    for day, count in counts.items():
        for number in range(count):
            found.append({"id": f"r-{day}-{number}-v1", "lineageId": f"r-{day}-{number}", "versionNumber": 1, "sourcePublishedAt": f"{year_month}-{day:02d}", "topicDate": f"{year_month}-{day:02d}"})
    return found


def test_presets_end_today_and_count_it():
    today = date(2026, 12, 12)
    assert period_bounds("week", today) == ("2026-12-06", "2026-12-12")
    assert period_bounds("month", today) == ("2026-11-13", "2026-12-12")
    assert period_bounds("quarter", today) == ("2026-09-13", "2026-12-12")
    assert period_bounds("year", today) == ("2025-12-13", "2026-12-12")
    assert period_bounds("month", date(2026, 3, 31)) == ("2026-03-01", "2026-03-31")   # a month back from the 31st clamps to the end of February
    with pytest.raises(ValueError):
        period_bounds("decade", today)


def test_a_period_is_a_preset_or_a_custom_range_never_both_or_neither():
    today = date(2026, 12, 12)
    assert resolve_period("week", None, None, today)[2] == "week"
    assert resolve_period(None, "2026-03-01", "2026-05-31", today) == ("2026-03-01", "2026-05-31", "custom")
    for bad in (("week", "2026-03-01", None), (None, "2026-03-01", None), (None, None, None)):
        with pytest.raises(ValueError):
            resolve_period(*bad, today)


def test_a_scope_no_larger_than_the_sample_is_taken_whole():
    drawn = draw(rows({1: 300, 2: 500}), 2000, "s")
    assert len(drawn["rows"]) == 800 and drawn["fraction"] == 1.0 and drawn["total"] == 800


def test_every_day_keeps_the_same_fraction_and_the_days_add_up_to_the_sample():
    counts = {1: 60, 2: 600, 3: 3000, 4: 2340}
    drawn = draw(rows(counts), 2000, "seed")
    assert len(drawn["rows"]) == 2000 and abs(drawn["fraction"] - 2000 / 6000) < 1e-9
    for entry in drawn["perDay"]:
        assert abs(entry["sampled"] - entry["total"] / 3) <= 1, entry   # the day's share of the sample is its share of the scope, within one Reference
    quiet, busy = drawn["perDay"][0], drawn["perDay"][1]
    assert (quiet["sampled"], busy["sampled"]) == (20, 200)


def test_the_newest_references_are_no_more_likely_than_the_oldest():
    days = {day: 40 for day in range(1, 29)}
    taken = {day: 0 for day in days}
    for seed in range(60):
        for row in draw(rows(days), 280, f"seed-{seed}")["rows"]:
            taken[int(row["topicDate"][-2:])] += 1
    newest, oldest = sum(taken[day] for day in range(22, 29)), sum(taken[day] for day in range(1, 8))
    assert newest == oldest == 60 * 70   # exact: the day's share is fixed, not random, so no day (new or old) is over-represented


def test_within_a_day_the_references_kept_depend_only_on_the_seed_and_the_ids():
    first = draw(rows({1: 500}), 100, "a")["rows"]
    assert [row["id"] for row in first] == [row["id"] for row in draw(list(reversed(rows({1: 500}))), 100, "a")["rows"]]
    assert [row["id"] for row in first] != [row["id"] for row in draw(rows({1: 500}), 100, "b")["rows"]]
    ranks = sorted(rank_of("a", row["lineageId"]) for row in rows({1: 500}))
    assert {rank_of("a", row["lineageId"]) for row in first} == set(ranks[:100])   # the lowest hashes


def test_share_per_day_never_exceeds_a_day_and_sums_to_the_sample():
    kept = share_per_day({"a": 1, "b": 1, "c": 1000}, 10, "x")
    assert sum(kept.values()) == 10 and kept["a"] <= 1 and kept["b"] <= 1


def test_a_saved_sample_replays_the_original_versions_whatever_changed_after():
    scope = rows({1: 50, 2: 50})
    drawn = draw(scope, 40, "seed")
    saved = sample_document(drawn, site="s", scope="the whole publication", first="2026-04-01", last="2026-04-30", period="month", requested=40, seed="seed")
    ids = replay(saved)
    scope[0] = {**scope[0], "id": "revised-v2", "versionNumber": 2}
    scope.append({"id": "imported-v1", "lineageId": "imported", "sourcePublishedAt": "2026-04-03", "topicDate": "2026-04-03"})
    assert replay(saved) == ids and "imported-v1" not in ids and len(ids) == 40


def test_rows_with_no_iso_day_are_not_in_a_period_and_a_bad_sample_is_refused():
    assert draw([{"id": "x", "lineageId": "x", "topicDate": "March 3"}], 10, "s")["total"] == 0
    for bad in (0, -1, True, "5"):
        with pytest.raises(ValueError):
            draw([], bad, "s")
    assert default_seed("a", "b") == default_seed("a", "b") != default_seed("a", "c")


def test_a_reference_with_no_source_date_is_sampled_on_its_arrival_day_and_the_document_says_how_many_were_placed_by_each():
    scope = [{"id": "a-v1", "lineageId": "a", "sourcePublishedAt": "2026-04-03", "topicDate": "2026-04-03"},
             {"id": "b-v1", "lineageId": "b", "sourcePublishedAt": None, "topicDate": "2026-04-03T09:15:00.000Z"},
             {"id": "c-v1", "lineageId": "c", "sourcePublishedAt": "March 3, 2026", "topicDate": "2026-04-04T01:00:00.000Z"}]
    drawn = draw(scope, 10, "s")
    assert drawn["total"] == 3 and [day["day"] for day in drawn["perDay"]] == ["2026-04-03", "2026-04-04"] and drawn["perDay"][0]["total"] == 2
    saved = sample_document(drawn, site="s", scope="the whole publication", first="2026-04-01", last="2026-04-30", period="month", requested=10, seed="s")
    assert saved["placedBy"] == {"source": 1, "arrival": 2}
    assert {version["id"]: version["datedBy"] for version in saved["versions"]} == {"a-v1": "source", "b-v1": "arrival", "c-v1": "arrival"}
    assert "1 of the 3 sampled" in placement_text(saved["placedBy"], 3) and "2 of the 3 sampled" in placement_text(saved["placedBy"], 3)
