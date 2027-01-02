"""Steps for features_backend/site/markus-directive-reference.feature."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

SRC_ROOT = Path(__file__).resolve().parents[2] / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from papyrus_content import markus_directive_reference as reference  # noqa: E402
from papyrus_content.grammar_help import _guide_files  # noqa: E402

CALLOUT_ONLY = "## Directive reference\n\n### `:::callout`\n\nTakes `kind` and `title` and `note` and `warning` and `tip` and `caution`.\n"


@given("a reference that describes only the callout block")
def callout_only(context) -> None:
    context.reference_text = CALLOUT_ONLY


@given('a reference whose callout section never names "{word}"')
def callout_without(context, word: str) -> None:
    context.reference_text = CALLOUT_ONLY.replace(f"`{word}` and ", "")


@given('a reference with a section for "{directive}"')
def section_for(context, directive: str) -> None:
    context.reference_text = f"{CALLOUT_ONLY}\n### `{directive}`\n\nText.\n"


@when("the Markus directive reference is compared with the directives the renderer accepts")
def compare(context) -> None:
    text = getattr(context, "reference_text", None)   # None: the reference in the repository
    context.problems = reference.reference_problems(text)
    context.example_problems = reference.example_problems(text)


@then("the reference has a section for every directive and no section for one that does not exist")
def sections_match(context) -> None:
    wrong = [problem for problem in context.problems if "section" in problem and "does not name" not in problem]
    assert wrong == [], wrong


@then("every section names each of its attributes and allowed values")
def sections_complete(context) -> None:
    wrong = [problem for problem in context.problems if "does not name" in problem]
    assert wrong == [], wrong


@then("the first example under each Markus block is accepted by Papyrus's registry")
def examples_parse(context) -> None:
    assert context.example_problems == [], context.example_problems


@then('the guide "{name}" names every directive')
def guide_names_all(context, name: str) -> None:
    assert reference.guide_problems(_guide_files()[name]) == []


@then('the comparison reports that "{key}" has no section')
def reports_missing(context, key: str) -> None:
    expected = f"{key} is accepted by the renderer and has no `###` section in the Directive reference"
    assert expected in context.problems, context.problems


@then('the comparison reports "{message}"')
def reports(context, message: str) -> None:
    assert message in context.problems, context.problems
