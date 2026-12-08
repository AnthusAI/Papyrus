from datetime import datetime, timedelta, timezone

import pytest

from . import ranking
from .fakes import reference_row, story_row
from .entries import reference_entry, story_entry

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


def story(lineage: str, days_old: float, stars=None, **fields):
    published = (NOW - timedelta(days=days_old)).isoformat().replace("+00:00", "Z")
    return story_entry(story_row(lineage, publishedAt=published, starRating=stars, **fields))


def reference(lineage: str, days_old: float, stars=None, prediction=None):
    arrived = (NOW - timedelta(days=days_old)).isoformat().replace("+00:00", "Z")
    return reference_entry(reference_row(lineage, feedArrivalAt=arrived, starRating=stars, predictedAcceptProbability=prediction), text="")


def test_freshness_halves_every_seven_days():
    fresh, week, month = (ranking.freshness(story("s", days), NOW) for days in (0, 7, 28))
    assert fresh == pytest.approx(1.0)
    assert week - ranking.RECENCY_FLOOR == pytest.approx((fresh - ranking.RECENCY_FLOOR) / 2)
    assert month < 0.45 and month > ranking.RECENCY_FLOOR


def test_five_stars_beat_fresh_unrated_for_about_four_weeks():
    assert ranking.score(story("a", 0), NOW) == pytest.approx(0.4)
    assert ranking.score(story("a", 14, 5), NOW) == pytest.approx(0.5125)
    assert ranking.score(story("a", 28, 5), NOW) == pytest.approx(0.390625)
    assert ranking.score(story("a", 20, 5), NOW) > ranking.score(story("b", 0), NOW) > ranking.score(story("a", 30, 5), NOW)


def test_one_and_two_star_items_rank_below_every_unrated_item():
    items = [story("one", 0, 1), story("two", 0, 2), story("old-unrated", 400), story("unrated", 0), story("three", 5, 3)]
    ordered = ranking.order([(item, ranking.score(item, NOW)) for item in items], "quality")
    names = [item["lineageId"] for item, _ in ordered]
    assert names[:3] == ["three", "unrated", "old-unrated"] and set(names[3:]) == {"one", "two"}
    # a fresh 2-star Story never beats a year-old unrated one
    assert names.index("old-unrated") < names.index("two")


def test_unrated_references_rank_by_prediction():
    items = [reference("low", 0, prediction=0.1), reference("high", 0, prediction=0.9), reference("none", 0), reference("half", 0, prediction=0.5)]
    ordered = [item["lineageId"] for item, _ in ranking.order([(item, ranking.score(item, NOW)) for item in items], "quality")]
    assert ordered == ["high", "half", "none", "low"]   # a prediction of 0.5 equals the neutral unrated score; the tie goes to the lineage id
    assert ranking.quality(reference("half", 0, prediction=0.5)) == pytest.approx(ranking.UNRATED_QUALITY)
    assert ranking.quality(reference("x", 0, prediction=1.0)) == pytest.approx(0.65) and ranking.quality(reference("x", 0, prediction=0.0)) == pytest.approx(0.15)


def test_recent_stars_and_prediction_sorts():
    items = [story("old5", 20, 5), story("new", 1), story("mid3", 5, 3), story("new5", 2, 5)]
    pairs = [(item, ranking.score(item, NOW)) for item in items]
    assert [i["lineageId"] for i, _ in ranking.order(pairs, "recent")] == ["new", "new5", "mid3", "old5"]
    assert [i["lineageId"] for i, _ in ranking.order(pairs, "stars")] == ["new5", "old5", "mid3", "new"]   # 5, 5 (newest first), 3, unrated last
    refs = [reference("a", 3, prediction=0.2), reference("b", 9, prediction=0.9), reference("c", 1), reference("d", 2, prediction=0.9)]
    assert [i["lineageId"] for i, _ in ranking.order([(r, 0) for r in refs], "prediction")] == ["d", "b", "a", "c"]
    with pytest.raises(ValueError):
        ranking.order([], "alphabetical")


def test_a_rating_never_makes_an_item_fresher():
    plain, rated = story("s", 10), story("s", 10, 5)
    assert ranking.moment(plain) == ranking.moment(rated)
