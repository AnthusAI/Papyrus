"""The flags that take key=value words (``--add-rule types=post min-stars=4``), a number first (``--change-rule 2 min-stars=4``), a number list and a file."""
from __future__ import annotations

import json

import pytest

from papyrus_content.images import cli
from papyrus_content.images.cli import _BadFlags, parse

SPEC = next(entry for entry in cli.commands_of("announcements") if entry["op"] == "announcements_settings_set")


def parsed(*words):
    return parse(SPEC, list(words))


def test_add_rule_takes_the_words_after_it_up_to_the_next_flag():
    arguments, dry_run = parsed("--add-rule", "types=post", "min-stars=4", "--mode", "off", "--dry-run")
    assert arguments == {"addRules": [{"storyTypes": ["post"], "minStars": 4}], "mode": "off"} and dry_run


def test_lists_are_comma_lists_and_an_empty_value_is_an_empty_list():
    assert parsed("--add-rule", "types=article,post", "sections=security,ai", "min-stars=3")[0]["addRules"] == [{"storyTypes": ["article", "post"], "sections": ["security", "ai"], "minStars": 3}]
    assert parsed("--add-rule", "types=post", "sections=", "min-stars=4")[0]["addRules"][0]["sections"] == []


def test_the_flag_can_be_repeated_and_the_equals_form_starts_the_words():
    assert parsed("--add-rule", "types=post", "min-stars=4", "--add-rule=types=article", "min-stars=5")[0]["addRules"] == [{"storyTypes": ["post"], "minStars": 4}, {"storyTypes": ["article"], "minStars": 5}]


def test_change_rule_starts_with_the_rules_number_and_must_change_something():
    assert parsed("--change-rule", "2", "min-stars=4")[0]["changeRules"] == [{"rule": 2, "minStars": 4}]
    for words in (("--change-rule", "min-stars=4"), ("--change-rule", "two", "min-stars=4"), ("--change-rule", "2"), ("--change-rule",)):
        with pytest.raises(_BadFlags):
            parsed(*words)


def test_remove_rule_is_a_whole_number_each_time():
    assert parsed("--remove-rule", "1", "--remove-rule", "3")[0]["removeRules"] == [1, 3]
    with pytest.raises(_BadFlags):
        parsed("--remove-rule", "first")


@pytest.mark.parametrize("words", [("--add-rule",), ("--add-rule", "post"), ("--add-rule", "kind=post"), ("--add-rule", "min-stars=four", "types=post"), ("--add-rule", "min-stars=4", "--bogus")])
def test_a_rule_made_of_anything_else_is_refused_in_words(words):
    with pytest.raises(_BadFlags) as error:
        parsed(*words)
    assert "--add-rule" in str(error.value) or "--bogus" in str(error.value)


def test_rules_file_fills_the_whole_list_from_a_json_or_yaml_document(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps([{"storyTypes": ["post"], "minStars": 4}]))
    assert parsed("--rules-file", str(path))[0] == {"rules": [{"storyTypes": ["post"], "minStars": 4}]}
    with pytest.raises(_BadFlags):
        parsed("--rules-file", str(tmp_path / "missing.json"))


def test_the_usage_line_spells_the_flags():
    usage = SPEC["usage"]
    assert "[--add-rule [types=VALUE] [sections=VALUE] [min-stars=VALUE]]" in usage and "[--change-rule N " in usage and "[--remove-rule N ...]" in usage and "[--rules-file PATH]" in usage
