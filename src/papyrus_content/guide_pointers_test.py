"""The Recipe line at the end of a command's help names a guide that exists and teaches that command (guide_pointers.py)."""
from __future__ import annotations

from .command_registry import BY_PATH, GRAMMAR, GROUPS, GROUPS_BY_NAME
from .grammar_help import _guide_files, _guide_verbs, render_help
from .guide_pointers import GUIDE_COMMANDS, GUIDE_GROUPS


def test_every_guide_a_command_points_to_exists_and_teaches_the_command():
    files = _guide_files()
    for guide, commands in GUIDE_COMMANDS.items():
        assert guide in files, f"{guide} is not a workflow guide"
        taught = {verb.words for verb in _guide_verbs(files[guide])}
        for words in commands:
            assert tuple(words.split()) in BY_PATH, f"{words} is not a command"
            assert words in taught, f"papyrus guide {guide} has no fenced example of {words}, so a site that offers the command might not list the guide"


def test_every_group_guide_exists():
    files = _guide_files()
    for group, guide in GUIDE_GROUPS.items():
        assert group in GROUPS_BY_NAME and guide in files, (group, guide)


def test_a_command_with_a_guide_ends_its_help_with_the_recipe_line_and_a_command_without_one_has_none():
    ratings = render_help(("references", "set-rating"), lambda verb: True, surface="cli")
    assert ratings.rstrip().endswith("Recipe: papyrus guide ratings")
    assert "Recipe:" not in render_help(("stories", "list"), lambda verb: True, surface="cli")
    assert render_help(("figures",), lambda verb: True, surface="cli").rstrip().endswith("Recipe: papyrus guide check-a-figure\nSkill: papyrus skills show figures")   # the skill line follows


def test_every_workflow_guide_that_teaches_commands_has_a_main_command_that_points_to_it():
    pointed = {verb.guide for verb in GRAMMAR if verb.guide} | {group.guide for group in GROUPS if group.guide}
    missing = [name for name, text in _guide_files().items() if _guide_verbs(text) and name not in pointed]
    assert missing == [], f"no command points to the guides {missing}"
