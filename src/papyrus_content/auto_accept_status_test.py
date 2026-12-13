"""What a person reads about a site's automatic acceptance (PPY-3b3637): the numbers, what would move the bar, and the one formula behind both."""
import pytest

from papyrus_content import auto_accept
from papyrus_content.auto_accept_status import bar_for, describe, next_step, status_row_fields, status_view, votes_to_reach

SCALE = dict(start_bar=0.98, floor_bar=0.85, half_life_votes=75.0)


def result(**changes):
    base = {"publicationId": "anth-us", "votes": 40, "threshold": 0.9398, "startBar": 0.98, "floorBar": 0.85, "halfLifeVotes": 75.0, "latencyQuantile": 0.9,
            "delaySeconds": 172800, "latencySamples": 40, "candidates": 2, "accepted": 1, "olderPending": 7, "unclassifiedVotes": 3, "since": "2026-12-01T00:00:00Z", "reason": None}
    return {**base, **changes}


def test_the_bar_the_pass_applies_and_the_bar_a_person_is_told_are_one_formula():
    for votes in (0, 1, 40, 75, 400):
        assert auto_accept.bar_for(votes) == bar_for(votes, **SCALE)
    assert bar_for(0, **SCALE) == pytest.approx(0.98) and bar_for(75, **SCALE) == pytest.approx(0.915)


def test_votes_to_reach_is_the_first_vote_count_at_or_below_the_target():
    for target in (0.97, 0.93, 0.9, 0.86):
        needed = votes_to_reach(target, **SCALE)
        assert bar_for(needed, **SCALE) <= target < bar_for(needed - 1, **SCALE)
    assert votes_to_reach(0.85, **SCALE) is None and votes_to_reach(0.5, **SCALE) is None, "the floor is approached and never reached"
    assert votes_to_reach(0.99, **SCALE) is None


def test_the_next_step_is_the_next_whole_percent_below_the_bar():
    assert next_step(40, **SCALE) == {"target": 0.93, "atVotes": 53, "moreVotes": 13}
    assert next_step(52, **SCALE) == {"target": 0.93, "atVotes": 53, "moreVotes": 1}
    assert next_step(0, **SCALE) == {"target": 0.97, "atVotes": 9, "moreVotes": 9}


def test_a_bar_settled_at_its_floor_says_so_instead_of_inventing_a_next_step():
    assert next_step(2000, **SCALE) == {"floor": 0.85}
    flat = dict(start_bar=0.9, floor_bar=0.9, half_life_votes=75.0)
    assert next_step(10, **flat) == {"floor": 0.9}


def test_the_status_row_keeps_what_the_pass_saw_and_a_running_accepted_total():
    first = status_row_fields(result(accepted=2), None, checked_at="2026-12-02T10:00:00Z")
    assert (first["votes"], first["bar"], first["accepted"], first["acceptedTotal"], first["trackedSince"]) == (40, 0.9398, 2, 2, "2026-12-02T10:00:00Z")
    second = status_row_fields(result(accepted=3), first, checked_at="2026-12-02T11:00:00Z")
    assert (second["accepted"], second["acceptedTotal"], second["trackedSince"]) == (3, 5, "2026-12-02T10:00:00Z")


def test_the_sentence_names_the_votes_the_bar_what_moves_it_the_wait_and_the_counts():
    row = status_row_fields(result(), None, checked_at="2026-12-02T10:00:00Z")
    text = describe(row)
    for words in ("40 editor votes, bar 94%", "at 53 votes it reaches 93% (13 more)", "waits 2.0 days", "90% quantile", "1 accepted automatically since 2026-12-02T10:00:00Z (1 in the last run)",
                  "7 pending from before 2026-12-01T00:00:00Z left to editors", "3 votes with no recorded decider left out"):
        assert words in text, (words, text)


def test_with_no_votes_the_sentence_says_there_is_no_wait_to_learn():
    text = describe(status_row_fields(result(votes=0, threshold=0.98, delaySeconds=None, latencySamples=0), None, checked_at="2026-12-02T10:00:00Z"))
    assert text.startswith("0 editor votes, bar 98%") and "No editor has voted yet, so there is no wait to learn." in text


def test_a_settled_bar_reads_as_settled():
    text = describe(status_row_fields(result(votes=2000, threshold=0.85), None, checked_at="2026-12-02T10:00:00Z"))
    assert "settled near its floor of 85%" in text and "it reaches" not in text


def test_a_publication_is_off_waiting_ruled_or_active():
    publication = {"publicationId": "anth-us"}
    row = status_row_fields(result(), None, checked_at="2026-12-02T10:00:00Z")
    assert status_view("hn", {**publication, "autoAccept": {"enabled": False}}, row, rule_monitor=False)["state"] == "off"
    assert status_view("hn", publication, row, rule_monitor=True)["state"] == "rule"
    assert status_view("hn", publication, None, rule_monitor=False)["state"] == "waiting"
    other = {**row, "publicationId": "someone-else"}
    assert status_view("hn", publication, other, rule_monitor=False)["state"] == "waiting", "a row for another publication is never shown"
    active = status_view("hn", {**publication, "autoAccept": {"latencyQuantile": 0.8}}, {**row, "publicationId": "anth-us"}, rule_monitor=False)
    assert active["state"] == "active" and active["votes"] == 40 and active["next"]["target"] == 0.93 and active["monitorId"] == "hn" and active["summary"]
