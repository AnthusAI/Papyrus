import re
from importlib import resources

import pytest

from .command_grammar import CommandLineError
from .command_registry import GRAMMAR, JOBS
from .grammar_help import guide_topic, guide_topics, render_help


def everything(verb):
    return True


def test_layer_1_lists_groups_under_job_headings_in_order():
    text = render_help((), everything)
    assert text.splitlines()[0] == "Papyrus: one command per call. Reads run on papyrus, writes on papyrus_write."
    positions = [text.index(job) for job in JOBS]
    assert positions == sorted(positions)
    assert re.search(r"Daily & Discovery\n  today .*\n  references .*\n  reviews", text)
    assert "  help " in text and "  guide " in text
    assert text.splitlines()[-3:] == ["Next: papyrus <group> --help", "New here: papyrus guide getting-started", "Skills: papyrus skills list"]
    assert render_help((), everything, surface="cli").splitlines()[-1] == "Next: papyrus <group> --help"


def test_layer_2_lists_verbs_under_stage_headings_with_read_and_write_tags():
    text = render_help(("stories",), everything)
    assert text.splitlines()[0].startswith("papyrus stories — ")
    stages = [text.index(stage) for stage in ("Discover", "Write & Edit", "Checklist & Links", "Publish & Lifecycle")]
    assert stages == sorted(stages)
    assert "  show <id>  [read]" in text and "  save-revision <id>  [write]" in text
    concepts = render_help(("knowledge", "concepts"), everything)
    assert concepts.splitlines()[0] == "papyrus knowledge concepts — Concepts that tag Stories and References."
    assert "  search [<query...>]  [read]" in concepts
    assert "  concepts search [<query...>]  [read]" in render_help(("knowledge",), everything)


def test_layer_3_prints_usage_arguments_examples_and_the_tool_to_use():
    text = render_help(("references", "reject"), everything)
    assert text.splitlines()[0] == "papyrus references reject <id> --version-id VALUE --revision VALUE --note VALUE [--reason-code duplicate|low_quality|other|out_of_scope|policy_exclusion|provenance|unavailable] [--on-instruction-of VALUE] [--quote VALUE]"
    assert text.splitlines()[1] == "[write] Run with papyrus_write. Lane: editorial."
    assert "  --note  text, required" in text and "  <id>  text, required; also --id" in text
    assert "Examples:\n  papyrus references reject ref-123" in text
    assert "--decision" not in text
    assert "[read] Run with papyrus." in render_help(("stories", "show"), everything)
    assert "  --version  a whole number of at least 1, optional" in render_help(("stories", "show"), everything)
    assert "(or the tool's body field)" in render_help(("stories", "save-revision"), everything)


def test_help_hides_verbs_the_site_does_not_offer_and_empty_groups():
    only_stories_show = lambda verb: verb.words == "stories show"
    text = render_help((), only_stories_show)
    assert "stories" in text and "references" not in text and "Daily & Discovery" not in text and "Knowledge & Distribution" not in text
    assert "save-revision" not in render_help(("stories",), only_stories_show)
    for path in (("references",), ("references", "show"), ("stories", "save-revision")):
        with pytest.raises(CommandLineError) as raised:
            render_help(path, only_stories_show)
        assert raised.value.code == "unavailable"


def test_help_forms_are_equivalent():
    from .command_grammar import parse_command

    assert [parse_command(words).path for words in (["help", "stories", "show"], ["stories", "show", "--help"], ["stories", "show", "-h"])] == [("stories", "show")] * 3


def test_guide_lists_topics_serves_a_topic_and_suggests_for_an_unknown_one():
    names = [topic["name"] for topic in guide_topics()]
    assert names == sorted(names)
    assert {"answer-reviews", "curate-knowledge", "curate-references", "getting-started", "revise-story", "make-a-cover-image", "check-a-figure", "check-a-draft",
            "inspect-the-system"} <= set(names)
    assert all(topic["title"] and topic["summary"] for topic in guide_topics())
    served = guide_topic("getting-started")
    assert served["topic"] == "getting-started" and served["text"].startswith("# ")
    with pytest.raises(CommandLineError) as raised:
        guide_topic("getting-startd")
    assert (raised.value.code, raised.value.usage) == ("unknown_topic", "papyrus guide --list")
    assert "Did you mean 'getting-started'?" in raised.value.message


def test_guides_and_skill_are_package_data():
    root = resources.files("papyrus_content").joinpath("data")
    assert len(list(root.joinpath("guides").iterdir())) >= 9
    skill = root.joinpath("skills", "papyrus", "SKILL.md").read_text(encoding="utf-8")
    assert skill.startswith("---\nname: papyrus\n")
    assert len(skill.splitlines()) <= 60
