from __future__ import annotations

from papyrus_content.announcements import channel_preview, previous_said
from papyrus_content.announcements.previous_said import Said

EARLIER = Said("delivery-1", "Can a system keep a secret from itself? It is an old question. https://machines.example/a #AI")


def test_a_repeated_hook_is_named_as_the_hook_even_with_other_case_and_punctuation():
    found = previous_said.repeats("can a system KEEP a secret from itself", EARLIER)
    assert found == [{"kind": "hook", "sentence": "can a system KEEP a secret from itself"}]


def test_a_repeated_later_sentence_is_a_sentence_not_the_hook():
    found = previous_said.repeats("Something new. It is an old question!", EARLIER)
    assert found == [{"kind": "sentence", "sentence": "It is an old question!"}]


def test_the_link_and_hashtags_are_not_the_writing():
    assert previous_said.writing_of("Words here. https://machines.example/a #AI $X @someone") == "Words here."


def test_a_new_draft_repeats_nothing_and_no_previous_means_no_problems():
    assert previous_said.repeats("A different hook. And a different second line.", EARLIER) == []
    assert previous_said.problems("Can a system keep a secret from itself?", None) == []


def test_the_rules_of_a_channel_decide_what_a_program_can_and_name_the_rest():
    document = {"guidelineFiles": [
        {"name": "plain", "severity": "error", "avoid": ["we believe"]},
        {"name": "short", "severity": "warn", "maxLength": 10},
        {"name": "voice", "severity": "warn"},
        {"name": "spanish", "severity": "error", "avoid": ["x"], "language": "es"},
        {"name": "note", "severity": "guidance", "avoid": ["x"]},
    ]}
    rules = channel_preview.rules_applied(document, "We believe this is long.")
    assert [finding["guideline"] for finding in rules["findings"]] == ["plain", "short"]
    assert {item["guideline"] for item in rules["notChecked"]} == {"voice", "spanish"}
    assert [item["name"] for item in rules["applied"]] == ["plain", "short", "voice", "spanish", "note"]


def test_x_weighs_the_post_and_shows_the_card_of_its_last_link():
    shown = channel_preview.render("x", "Slow water. https://machines.example/a")
    assert (shown["kind"], shown["limit"], shown["over"], shown["card"]) == ("x", 280, 0, "https://machines.example/a")
