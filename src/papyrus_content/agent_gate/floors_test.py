import pytest

from papyrus_content.agent_gate import floors
from papyrus_content.agent_gate.gate import ALLOWED, HUMAN_REQUIRED, decide
from papyrus_content.agent_policy.resolve import PolicyState
from papyrus_content.agent_rungs import RUNGS


def policy(responsibility, rung):
    return PolicyState(1, {"schemaVersion": 1, "site": {}, "agents": {responsibility: {"rung": rung}}})


@pytest.mark.parametrize("kind", floors.DOUBT_KINDS)
def test_doubt_stops_a_publishing_operation_at_the_top_rung(kind):
    answer = decide(policy("announce", "publish_auto"), "agent", "announcements_release", "announce", doubts=[floors.Doubt(kind, "recorded")])
    assert answer.answer == HUMAN_REQUIRED and "Doubt stops automatic publishing" in answer.reason


def test_doubt_does_not_stop_an_operation_that_does_not_publish():
    answer = decide(policy("announce", "publish_auto"), "agent", "announcements_draft", "announce", doubts=[floors.Doubt(floors.ERROR_FINDING, "recorded")])
    assert answer.answer == ALLOWED


def test_no_doubt_leaves_the_rungs_answer_alone():
    assert decide(policy("announce", "publish_auto"), "agent", "announcements_release", "announce").answer == ALLOWED


def test_a_person_is_never_stopped_by_doubt():
    assert decide(None, "person", "announcements_release", doubts=[floors.Doubt(floors.LEGAL_HIT, "recorded")]).answer == ALLOWED


def test_only_an_error_level_violation_is_doubt():
    assert [d.kind for d in floors.story_doubts([{"severity": "error", "status": "violation"}])] == [floors.ERROR_FINDING]
    assert floors.story_doubts([{"severity": "error", "status": "review"}, {"severity": "warning", "status": "violation"}]) == []


def test_a_five_in_any_agent_call_is_refused_but_a_candidate_is_listed():
    assert floors.five_star_refusal("stories_save_version", {"stars": 5})
    assert floors.five_star_refusal("ratings_suggest", {"stars": 5}) is None
    assert floors.five_star_refusal("stories_save_version", {"stars": 4}) is None


def test_every_rung_below_the_operation_is_refused_before_a_floor_is_asked():
    for rung in RUNGS[:3]:
        assert decide(policy("rate", rung), "agent", "stories_save_version", "rate", arguments={"stars": 5}).answer != ALLOWED
