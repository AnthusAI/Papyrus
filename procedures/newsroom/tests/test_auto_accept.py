"""The arithmetic behind automatic acceptance: the Wilson bound, the learned threshold and delay (features_backend/references/reference-automatic-acceptance.feature)."""
import math

from papyrus_content.auto_accept import learn_threshold, quantile, wilson_interval, wilson_lower_bound


def test_the_wilson_interval_holds_its_lower_bound_and_is_open_without_trials():
    lower, upper = wilson_interval(40, 40)
    assert lower == wilson_lower_bound(40, 40) and math.isclose(upper, 1.0)
    assert wilson_interval(0, 0) == (0.0, 1.0) and wilson_lower_bound(0, 0) == 0.0
    low, high = wilson_interval(1, 6)
    assert 0 < low < 1 / 6 < high < 1


def test_the_wilson_lower_bound_matches_the_textbook_values():
    assert math.isclose(wilson_lower_bound(40, 40), 40 / (40 + 1.96**2), rel_tol=1e-9)
    assert wilson_lower_bound(0, 0) == 0.0
    assert wilson_lower_bound(0, 10) == 0.0
    assert 0.49 < wilson_lower_bound(8, 10) < 0.5


def test_the_threshold_is_the_smallest_confidence_that_meets_the_precision():
    votes = [(0.6, False)] * 10 + [(0.8, True)] * 5 + [(0.8, False)] * 5 + [(0.95, True)] * 60
    learned = learn_threshold(votes, 0.9)
    assert learned["threshold"] == 0.95 and learned["votes"] == 60 and learned["accepted"] == 60
    assert learned["lowerBound"] >= 0.9


def test_a_lower_confidence_wins_when_it_already_meets_the_precision():
    votes = [(0.7, True)] * 50 + [(0.9, True)] * 50
    assert learn_threshold(votes, 0.9)["threshold"] == 0.7


def test_nothing_qualifies_with_few_or_disagreeing_votes():
    assert learn_threshold([], 0.9)["threshold"] is None
    assert learn_threshold([(0.9, True)] * 5, 0.9)["threshold"] is None
    mixed = learn_threshold([(0.9, True)] * 20 + [(0.9, False)] * 20, 0.9)
    assert mixed["threshold"] is None and "target precision" in mixed["reason"] and mixed["votes"] == 40


def test_the_quantile_is_the_nearest_rank():
    assert quantile([], 0.9) is None
    assert quantile([5], 0.9) == 5
    assert quantile(list(range(1, 11)), 0.9) == 9
    assert quantile(list(range(1, 11)), 1.0) == 10
    assert quantile([3, 1, 2], 0.5) == 2


# --- the sliding scale ----------------------------------------------------------------------------------------------------------

import pytest

from papyrus_content.auto_accept import DEFAULT_FLOOR_BAR, DEFAULT_START_BAR, bar_for, validate_auto_accept


def test_with_no_votes_the_bar_is_the_start_bar():
    assert bar_for(0) == DEFAULT_START_BAR == 0.98


def test_the_bar_slides_down_smoothly_toward_the_floor_and_never_up():
    bars = [bar_for(votes) for votes in range(0, 1000)]
    assert all(later <= earlier for earlier, later in zip(bars, bars[1:]))
    assert all(bar > DEFAULT_FLOOR_BAR for bar in bars) and math.isclose(bar_for(10**6), DEFAULT_FLOOR_BAR)


def test_the_gap_to_the_floor_halves_every_half_life():
    gap = lambda votes: bar_for(votes, start_bar=0.98, floor_bar=0.8, half_life_votes=40) - 0.8
    assert math.isclose(gap(40), gap(0) / 2) and math.isclose(gap(120), gap(0) / 8)


def test_the_documented_defaults():
    assert [round(bar_for(votes), 3) for votes in (0, 25, 75, 179, 500)] == [0.98, 0.953, 0.915, 0.875, 0.851]


def test_the_policy_takes_the_curve_settings_and_refuses_the_rest():
    assert validate_auto_accept("p", None) == {"enabled": True, "latencyQuantile": 0.9, "startBar": 0.98, "floorBar": 0.85, "halfLifeVotes": 75.0, "minimumAgreement": 0.9, "agreementOverride": None}
    assert validate_auto_accept("p", {"startBar": 0.99, "floorBar": 0.9, "halfLifeVotes": 10})["halfLifeVotes"] == 10.0
    for bad in ({"precision": 0.9}, {"priorWeight": 5}, {"startBar": 1}, {"floorBar": 0}, {"startBar": 0.8, "floorBar": 0.9}, {"halfLifeVotes": 0},
                {"halfLifeVotes": True}, {"floorBar": "0.8"}, {"maximum": 10}):
        with pytest.raises(ValueError):
            validate_auto_accept("p", bad)
