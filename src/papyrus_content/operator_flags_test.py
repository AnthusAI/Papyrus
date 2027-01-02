"""Every verb that wraps a command-line function declares its flags, so no help says to run with --help and no line reaches the function with a flag it does not take."""
from .command_grammar import usage_line
from .command_registry import GRAMMAR
from .grammar_help import render_help

WRAPPED = {verb.words: verb for verb in GRAMMAR if verb.cli_function}


def test_every_wrapped_verb_declares_its_flags_and_none_says_to_run_with_help():
    assert WRAPPED
    for words, verb in WRAPPED.items():
        assert verb.options is not None, words
        text = render_help(verb.path, lambda candidate: True, surface="cli")
        assert "Flags: run with --help" not in text, words
        assert "[FLAGS...]" not in usage_line(verb, True), words


def test_a_wrapped_verb_has_a_usage_line_with_its_flags_and_names_each_positional_and_required_flag():
    for words, verb in WRAPPED.items():
        line = usage_line(verb, True)
        assert all(f"<{item.label}>" in line or f"<{item.label}...>" in line for item in verb.positionals), words
        assert all(name in verb.options for name in verb.required), words
        assert all(rule.get("type") in ("string", "integer", "number", "boolean") for rule in verb.options.values()), words
