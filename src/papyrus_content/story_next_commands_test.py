"""The next-step hints of a Story: commands the grammar accepts, quoted and complete, from the facts ``stories procedure show`` and a Story write answer with."""
from __future__ import annotations

from .command_grammar import Run, parse_command, tokenize
from .command_registry import BY_PATH
from .command_runner import _revision
from .hints import Facts, select
from .hints.checks import SAMPLE_FLAGS
from .newsroom_process import LIVE
from .story_next_commands import hint_facts, next_stage_after

CURRENT = {"id": "story-1-v1", "updatedAt": "2026-12-07T10:00:00Z", "starRevision": None}


def step(key, *, manual=False, state="not_done"):
    return {"key": key, "state": state, "manual": manual, "status": LIVE}


def hints_for(steps, lineage="story-1", next_stage="review", words="stories procedure show"):
    return select(Facts(words, result={"procedure": hint_facts(lineage, CURRENT, steps, next_stage=next_stage)}))


def with_needs(hint):
    import shlex

    return " ".join([hint["command"], *(f"{flag} {shlex.quote(SAMPLE_FLAGS.get(flag, 'sample'))}" for flag in hint["needs"])])


def test_every_hint_parses_in_the_grammar():
    for steps in ([step("draft"), step("rated")], [step("publish"), step("review_people", manual=True)], [step("concepts", manual=True)]):
        for hint in hints_for(steps):
            parsed = parse_command(tokenize(with_needs(hint)), body="x" if hint["body"] else None)
            assert isinstance(parsed, Run), hint


def test_the_rating_hint_quotes_the_revision():
    rated = next(hint for hint in hints_for([step("rated")]) if hint["id"] == "stories.next.rated")
    tokens = tokenize(rated["command"])
    assert tokens[tokens.index("--revision") + 1] == _revision(CURRENT) and "--version-id story-1-v1" in rated["command"]


def test_a_lineage_id_with_a_space_or_a_quote_cannot_break_out_of_the_line():
    odd = "story 1; rm -rf /"
    for hint in hints_for([step("draft")], lineage=odd):
        assert odd in tokenize(hint["command"])


def test_a_person_review_needs_an_instruction_and_a_checklist_step_a_note():
    found = {hint["id"]: hint for hint in hints_for([step("review_people", manual=True), step("concepts", manual=True)], next_stage=None)}
    assert set(found["stories.next.review-step"]["needs"]) == {"--note", "--on-instruction-of", "--quote"}
    assert set(found["stories.next.checklist-step"]["needs"]) == {"--note"} and "--step concepts" in found["stories.next.checklist-step"]["command"]


def test_closed_steps_and_steps_no_agent_does_by_hand_get_no_hint():
    assert hints_for([step("draft", state="done"), step("copy_edit"), step("fact_check"), step("review_social", manual=True, state="skipped")], next_stage=None) == []


def test_the_board_stage_after_the_current_one_is_a_set_stage_hint_and_the_last_has_none():
    assert next_stage_after("idea") == "reporting" and next_stage_after("review") is None and next_stage_after("published") is None
    move = next(hint for hint in hints_for([]) if hint["id"] == "stories.next.set-stage")
    assert "stories set-stage story-1" in move["command"] and move["command"].endswith("--stage review")


def test_a_story_write_answers_with_the_same_hints():
    facts = hint_facts("story-1", CURRENT, [step("draft")], next_stage=None)
    found = select(Facts("stories save-revision", result={"nextSteps": {"stage": "reporting", "next": {"key": "draft"}, "skipped": [], **facts}}))
    assert [hint["id"] for hint in found] == ["stories.preview.after-save", "stories.preview.link.after-save", "stories.next.draft"] and "suggest" not in facts


def test_step_templates_print_grammar_commands():
    from .newsroom_process import STEPS as PROCESS_STEPS
    from .story_checklist import TRANSLATION_STEPS

    for template in (*PROCESS_STEPS, *TRANSLATION_STEPS):
        line = template.command.replace("{story}", "story-1")
        if not line.startswith("papyrus "):
            continue
        words = line.split()
        if words[1] == "stories":
            assert tuple(words[1:3]) in BY_PATH or tuple(words[1:4]) in BY_PATH, line
