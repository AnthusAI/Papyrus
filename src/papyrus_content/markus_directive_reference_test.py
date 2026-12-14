"""The Markus directive reference covers every directive the renderer accepts (PPY-ca18fb)."""
from __future__ import annotations

from .grammar_help import _guide_files
from .markus_directive_reference import (
    example_problems, guide_problems, reference_problems, reference_sections, registered_directives,
)

MISSING_SECTION = """## Directive reference

### `:::callout`

Text about `kind` and `title` and `note` and `warning` and `tip` and `caution`.
"""


def test_the_reference_has_a_section_for_every_directive_the_renderer_accepts():
    assert reference_problems() == []


def test_the_first_example_of_each_markus_directive_is_accepted_by_the_registry():
    assert example_problems() == []


def test_the_agent_guide_names_every_directive():
    assert guide_problems(_guide_files()["markus-directives"]) == []


def test_the_directives_read_from_the_code_include_each_layer():
    found = registered_directives()
    for pair in [(":::", "callout"), ("::", "metric"), ("::", "include"), ("::", "image"), ("::", "video"), ("::", "citations"), ("::", "band"), ("::", "column"), (":::", "column"), ("::", "raw"), ("::", "endraw")]:
        assert pair in found, pair


def test_a_directive_with_no_section_is_reported():
    problems = reference_problems(MISSING_SECTION)
    assert "::image is accepted by the renderer and has no `###` section in the Directive reference" in problems
    assert any("::metric" in problem for problem in problems)


def test_a_section_that_leaves_out_an_attribute_is_reported():
    problems = reference_problems(MISSING_SECTION)
    assert "the section for :::callout does not name `kind`" not in problems
    assert not any(problem.startswith("the section for :::callout") for problem in problems)
    assert reference_problems(MISSING_SECTION.replace("`kind` and ", "")) and "the section for :::callout does not name `kind`" in reference_problems(MISSING_SECTION.replace("`kind` and ", ""))


def test_a_section_for_a_directive_the_renderer_does_not_accept_is_reported():
    problems = reference_problems(MISSING_SECTION + "\n### `::tweetx`\n\nText.\n")
    assert "the Directive reference has a section for ::tweetx, which the renderer does not accept" in problems


def test_each_heading_is_one_level_and_names_a_directive():
    sections = reference_sections()
    assert {"::image", "::video", "::citations", ":::callout", "::include", "::band"} <= set(sections)
