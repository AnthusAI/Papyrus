"""Every verb that wraps a command-line function declares its flags, and the verbs that do not yet are the shrinking list in data/untyped_operator_verbs.json."""
import json
from pathlib import Path

from .command_grammar import usage_line
from .command_registry import GRAMMAR
from .grammar_help import render_help

NOT_TYPED_YET = {group: set(words) for group, words in json.loads((Path(__file__).parent / "data" / "untyped_operator_verbs.json").read_text(encoding="utf-8")).items()}
WRAPPED = {verb.words: verb for verb in GRAMMAR if verb.cli_function}


def test_no_wrapped_verb_that_is_typed_says_to_run_with_help_and_every_untyped_one_is_listed():
    untyped = {words for words, verb in WRAPPED.items() if verb.options is None}
    listed = {words for group in NOT_TYPED_YET.values() for words in group}
    assert untyped == listed, (sorted(untyped - listed), sorted(listed - untyped))
    for words, verb in WRAPPED.items():
        text = render_help(verb.path, lambda candidate: True, surface="cli")
        assert ("Flags: run with --help." in text) == (verb.options is None), words


def test_the_list_names_each_verb_under_its_own_group_and_only_while_untyped():
    for group, words in NOT_TYPED_YET.items():
        for name in words:
            assert name in WRAPPED and WRAPPED[name].noun == group and WRAPPED[name].options is None, (group, name)


def test_a_typed_verb_has_a_usage_line_with_its_flags_and_names_each_positional_and_required_flag():
    for words, verb in WRAPPED.items():
        if verb.options is None:
            continue
        line = usage_line(verb, True)
        assert all(f"<{item.label}>" in line or f"<{item.label}...>" in line for item in verb.positionals), words
        assert all(name in verb.options for name in verb.required), words
        assert all(rule.get("type") in ("string", "integer", "number", "boolean") for rule in verb.options.values()), words
