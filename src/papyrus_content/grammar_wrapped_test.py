"""A wrapped command-line verb (``cli_function``) says whether it can change the site, and says it in one place."""
import inspect
from pathlib import Path

import pytest

from papyrus.operator.command_usage import usage_for_path

from .command_registry import CLI_ANY, GRAMMAR, OPERATOR_WRITE
from .grammar import _wrapped
from .grammar_help import render_help

WRAPPED = [verb for verb in GRAMMAR if verb.cli_function]
ONLY_READS = {"reads", "local"}
CAN_WRITE = {"dry-run", "writes", "apply", "write-flag"}


def test_every_wrapped_verb_declares_whether_it_writes_and_its_help_tag_follows_it():
    assert WRAPPED
    for verb in WRAPPED:
        assert isinstance(verb.writes, bool), verb.words
        assert verb.access == ("write" if verb.writes else "read"), verb.words


@pytest.mark.parametrize("verb", WRAPPED, ids=lambda verb: verb.words)
def test_the_tag_of_a_wrapped_verb_matches_the_writes_line_of_its_usage_entry(verb):
    entry = usage_for_path(list(verb.path))
    if entry is None or entry.writes == "unknown":
        pytest.skip("no usage entry states what it writes")
    assert entry.writes in ONLY_READS | CAN_WRITE, entry.writes
    assert (entry.writes in CAN_WRITE) == verb.writes, f"{verb.words}: usage says {entry.writes}"


def test_the_group_help_tags_a_reading_wrapped_verb_read_and_a_writing_one_write():
    out = render_help(("stories",), lambda verb: True, surface="cli")
    assert "  list-link-problems  [read]" in out and "  backfill-checklists  [write]" in out
    assert "[read] Reads only." in render_help(("stories", "list-link-problems"), lambda verb: True, surface="cli")


def test_the_shared_helper_has_no_default_lane_and_no_default_writes():
    parameters = inspect.signature(_wrapped.wrapped).parameters
    for name in ("lane", "writes"):
        assert parameters[name].default is inspect.Parameter.empty and parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
    assert {verb.lane for verb in WRAPPED} <= {CLI_ANY, OPERATOR_WRITE}


def test_only_the_shared_helper_builds_a_wrapped_verb():
    folder = Path(__file__).parent / "grammar"
    builders = sorted(path.name for path in folder.glob("*.py") if "cli_function=" in path.read_text(encoding="utf-8"))
    assert builders == ["_wrapped.py"]


SITE_FREE = [verb for verb in WRAPPED if verb.before_site_checks and verb.noun not in ("login", "logout", "whoami", "doctor", "links")]


def test_the_verbs_that_use_no_site_are_the_ones_that_run_before_the_site_checks():
    assert {verb.words for verb in SITE_FREE} >= {"system site set-google-secrets", "system site check-google-secrets", "system account plan", "system account apply",
                                                  "system account write-stacks-file", "system analysis list-profiles", "system analysis validate-profiles",
                                                  "pods create", "pods generate-ids", "pods check", "pods build", "procedures validate-definitions"}


@pytest.mark.parametrize("verb", SITE_FREE, ids=lambda verb: verb.words)
def test_a_site_set_in_the_environment_that_is_not_signed_in_does_not_refuse_a_verb_that_uses_no_site(monkeypatch, verb):
    import io

    from . import grammar_cli, navigation_commands

    ran = []
    monkeypatch.setenv("PAPYRUS_SITE", "nowhere.example.com")
    if verb.lane == OPERATOR_WRITE:
        monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")   # papyrus --auth iam: an operator command needs AWS credentials
    monkeypatch.setattr(navigation_commands, "cli_site_entries", lambda: [])
    monkeypatch.setattr(grammar_cli, "_call_function", lambda target, argv: ran.append((target.words, argv)) or 0)
    err = io.StringIO()
    arguments = ["./notes"] if verb.noun == "pods" and verb.words != "pods create" else []
    if verb.words == "pods create":
        arguments = ["./notes", "--id-base", "https://example.org/id/"]
    if verb.words == "pods generate-ids":
        arguments = ["./notes", "3"]
    if verb.words == "system newsroom hold":
        arguments = ["status", "--outputs", "stack:example"]
    status = grammar_cli.run([*verb.path, *arguments], out=io.StringIO(), err=err)
    assert status == 0 and ran == [(verb.words, arguments)], err.getvalue()


def test_a_verb_that_does_use_a_site_is_still_refused_for_a_site_that_is_not_signed_in(monkeypatch):
    import io

    from . import grammar_cli, navigation_commands

    monkeypatch.setenv("PAPYRUS_SITE", "nowhere.example.com")
    monkeypatch.setattr(navigation_commands, "cli_site_entries", lambda: [])
    monkeypatch.setattr(grammar_cli, "_call_function", lambda target, argv: 0)
    err = io.StringIO()
    assert grammar_cli.run(["system", "content", "recount-newsroom-summary", "--dry-run"], out=io.StringIO(), err=err) != 0
    assert "not signed in to nowhere.example.com" in err.getvalue()
