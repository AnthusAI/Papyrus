import pytest

from papyrus_content import run_outcomes as ro


@pytest.mark.parametrize("output, expected", [
    ({"title": "x"}, ("acted", None)),
    (None, ("acted", None)),
    ({"run_outcome": "nothing", "run_outcome_reason": "no_new_filing"}, ("nothing", "no_new_filing")),
    ({"run_outcome": "asked", "run_outcome_reason": "needs_editor"}, ("asked", "needs_editor")),
])
def test_declared_outcomes(output, expected):
    assert ro.declared_outcome(output) == expected


@pytest.mark.parametrize("output", [
    {"run_outcome": "nothing"}, {"run_outcome": "unknown", "run_outcome_reason": "lost"},
    {"run_outcome": "failed", "run_outcome_reason": "x_y"}, {"run_outcome": "nothing", "run_outcome_reason": "No Reason"},
])
def test_invalid_declarations_are_refused(output):
    with pytest.raises(ro.InvalidOutcome):
        ro.declared_outcome(output)


def test_a_run_that_cannot_finish_is_failed():
    assert ro.finished_outcome(False, None, "timed out after 5 s")["outcomeReason"] == "timed_out"
    assert ro.finished_outcome(False, None, "boom")["outcomeReason"] == "procedure_error"


def test_every_outcome_has_a_word_and_a_mark():
    for outcome in ro.OUTCOMES:
        mark, words = ro.OUTCOME_SHOWN[outcome]
        assert mark and words
    assert ro.outcome_shown({"runStatus": "completed"}) == ro.BEFORE_OUTCOMES


def test_a_run_the_gated_write_door_refused_fails_with_the_doors_own_code_as_its_reason():
    from papyrus_content import run_outcomes

    error = ("Lua execution error: Named 'main' procedure execution failed: The site's gated write door refused the create of a AnnouncementDecision "
             "(responsibility_mismatch): Run procedure-run-wake-e9a4 was recorded for the responsibility None, not 'announce'.")
    ended = run_outcomes.finished_outcome(False, None, error)
    assert (ended["runStatus"], ended["outcome"], ended["outcomeReason"]) == ("failed", "failed", "door_responsibility_mismatch")
    assert run_outcomes.finished_outcome(False, None, "boom")["outcomeReason"] == run_outcomes.PROCEDURE_ERROR


def test_the_doors_refusal_text_is_the_text_the_run_outcome_reads(monkeypatch):
    from papyrus_content import run_outcomes
    from papyrus_content.agent_gate.door_client import GatedClient, writing_for

    class Refusing:
        tenant_id = None

        def graphql(self, query, variables):
            return {"agentGatedWrite": {"ok": False, "error": "unknown_run", "message": "no such run"}}

    client = GatedClient(Refusing(), "run-1", "announce", 7)
    try:
        with writing_for("announcements_compose"):
            client.create_record("Item", {"id": "x"})
    except Exception as error:
        assert run_outcomes.door_refusal_reason(str(error)) == "door_unknown_run"
    else:
        raise AssertionError("the door's refusal was not raised")


def test_a_translation_run_names_the_translation_story_it_is_for_so_its_language_is_on_the_run():
    trigger = {"kind": "manual", "localization": {"lineage": "content-item-a--es-419", "version": 13}}

    assert ro.run_subject(trigger) == {"subjectKind": "Story", "subjectId": "content-item-a--es-419", "subjectVersion": "13"}
