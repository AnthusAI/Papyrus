"""The commands ``stories next-steps`` suggests are commands the grammar accepts, quoted and complete."""
from __future__ import annotations

import pytest

from .command_grammar import CommandLineError, Run, parse_command, tokenize
from .command_registry import BY_PATH
from .mcp_tools import _revision
from .newsroom_process import LIVE
from .story_next_commands import SAMPLE_VALUES, next_stage_after, suggestions

CURRENT = {"id": "story-1-v1", "updatedAt": "2026-12-07T10:00:00Z", "starRevision": None}


def step(key, *, manual=False, state="not_done"):
    return {"key": key, "state": state, "manual": manual, "status": LIVE}


STEPS = [step("draft"), step("rated"), step("publish"), step("review_people", manual=True), step("review_search", manual=True), step("copy_edit"), step("concepts", manual=True)]


def every():
    return suggestions("story-1", CURRENT, STEPS, next_stage="copywriting")


def with_needs(entry):
    return " ".join([entry["command"], *(f"{flag} {shlex_quote(SAMPLE_VALUES[flag])}" for flag in entry["needs"])])


def shlex_quote(value):
    import shlex

    return shlex.quote(value)


def test_every_suggestion_parses_in_the_grammar():
    found = every()
    assert {entry["step"] for entry in found} >= {"draft", "rated", "publish", "review_people", "review_search", "concepts", None}
    for entry in found:
        parsed = parse_command(tokenize(with_needs(entry)), body="x" if entry["body"] else None)
        assert isinstance(parsed, Run), entry
        assert parsed.verb.words in {"stories save-revision", "stories set-rating", "stories request-publish", "stories publish", "stories complete-step", "stories move-stage"}
        if {"--reason", "--stars"} & set(entry["needs"]):   # without a value the grammar requires, the line fails only on what is missing (the findings of a review are checked by the site)
            with pytest.raises(CommandLineError) as missing:
                parse_command(tokenize(entry["command"]), body="x" if entry["body"] else None)
            assert missing.value.code == "missing_argument", entry


def test_suggestions_quote_the_revision():
    rated = next(entry for entry in every() if entry["step"] == "rated")
    assert shlex_quote(_revision(CURRENT)) in rated["command"] and "--version-id story-1-v1" in rated["command"]
    assert tokenize(rated["command"])[tokenize(rated["command"]).index("--revision") + 1] == _revision(CURRENT)


def test_a_lineage_id_with_a_space_or_a_quote_cannot_break_out_of_the_line():
    odd = "story 1; rm -rf /"
    for entry in suggestions(odd, CURRENT, STEPS, next_stage="copywriting"):
        assert tokenize(entry["command"])[3] == odd


def test_person_review_steps_need_an_instruction():
    people = next(entry for entry in every() if entry["step"] == "review_people")
    search = next(entry for entry in every() if entry["step"] == "review_search")
    assert set(people["needs"]) == {"--note", "--on-instruction-of", "--quote"}
    assert set(search["needs"]) == {"--note"}


def test_closed_steps_and_steps_no_agent_does_by_hand_get_no_suggestion():
    found = suggestions("story-1", CURRENT, [step("draft", state="done"), step("copy_edit"), step("fact_check"), step("review_social", manual=True, state="skipped")], next_stage=None)
    assert found == []


def test_the_board_stage_after_the_current_one_is_a_move_stage_command_and_the_last_has_none():
    assert next_stage_after("idea") == "assignment" and next_stage_after("typesetting") is None and next_stage_after("published") is None
    move = every()[-1]
    assert move["step"] is None and "stories move-stage story-1" in move["command"] and move["command"].endswith("--stage copywriting")


def test_step_templates_print_grammar_commands():
    from .newsroom_process import STEPS as PROCESS_STEPS
    from .story_checklist import TRANSLATION_STEPS

    for template in (*PROCESS_STEPS, *TRANSLATION_STEPS):
        line = template.command.replace("{story}", "story-1")
        if not line.startswith("papyrus "):
            continue
        words = line.split()
        if words[1] == "stories":
            assert tuple(words[1:3]) in BY_PATH or words[2] in __import__("papyrus_content.command_registry", fromlist=["LEGACY_ROUTES"]).LEGACY_ROUTES["stories"], line
