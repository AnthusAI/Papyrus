"""Every `papyrus <group>` prints its own subcommands for `--help` and when given no command."""
import io
from contextlib import redirect_stdout

import pytest

from papyrus import cli
from papyrus_content.command_registry import GRAMMAR

# Every group is served by the grammar: its help lists every verb and sub-noun; the old `editorial` words answer with where they went.
GROUPS = ("references", "knowledge", "guidelines", "stories")


def run(args):
    out = io.StringIO()
    with redirect_stdout(out):
        assert cli.main(args) == 0
    return out.getvalue()


def subcommands(group):
    return sorted({verb.sub_noun or verb.verb for verb in GRAMMAR if verb.noun == group})


@pytest.mark.parametrize("group", GROUPS)
@pytest.mark.parametrize("form", ["--help", None])
def test_group_help_lists_its_subcommands(group, form):
    text = run([group, form] if form else [group])
    assert f"papyrus {group}" in text
    names = subcommands(group)
    assert names, group
    for name in names:
        assert name in text, (group, name)


def test_the_editorial_group_is_gone_and_says_where_its_commands_went(capsys):
    assert cli.main(["editorial"]) == 2
    assert "Its commands moved to papyrus guidelines" in capsys.readouterr().err


def test_group_help_is_not_the_top_level_help():
    for group in GROUPS:
        assert "Operator groups:" not in run([group, "--help"])


def test_stories_group_describes_create_and_its_help_has_the_flags():
    group = run(["stories", "--help"])
    assert "create" in group and "Create a Story" in group   # one line per command; the flags are in the command's own help
    text = run(["stories", "create", "--help"])
    assert "--stage" in text and "--title" in text and "--reference" in text
