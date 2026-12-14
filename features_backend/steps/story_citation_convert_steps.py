"""Citing in one syntax (features_backend/stories/story-citation-convert.feature): the converter command, the refusal of a component at save and publish, and the rendering of
``[@key]`` markers with ``::citations``. The same in-memory backend as the fact-check; no network."""

from __future__ import annotations

import json
import re

import yaml
from behave import given, then, when

from papyrus_content.markus_renderer.derive import derive_body
from papyrus_content.projection.projector import MarkusSiteProjector, read_static_files, settings_from_mapping

from story_fact_check_steps import LINEAGE, current_metadata, current_version, run_hosted
from story_procedure_steps import world


def convert_state(context) -> dict:
    if not hasattr(context, "convert"):
        context.convert = {"front": {}}
    return context.convert


@when("the editor converts the Story's citations")
def convert_dry_run(context):
    run_hosted(context, f"stories citations convert {LINEAGE}")
    convert_state(context)["answer"] = _answer(context)


@when("the editor converts the Story's citations with --apply")
def convert_apply(context):
    run_hosted(context, f"stories citations convert {LINEAGE} --apply")
    convert_state(context)["answer"] = _answer(context)


def _answer(context):
    return yaml.safe_load(context.output) if context.succeeded and context.output else None


@then("the conversion answers a dry run with {citations:d} citation and {lists:d} list")
def answers_dry_run(context, citations, lists):
    assert context.succeeded, context.error
    answer = convert_state(context)["answer"]
    assert answer["applied"] is False and answer["citations"] == citations and answer["lists"] == lists, answer


@then('the body diff shows "{first}" and "{second}"')
def body_diff_shows(context, first, second):
    diff = convert_state(context)["answer"]["bodyDiff"]
    assert first.replace('\\"', '"') in diff and second.replace('\\"', '"') in diff, diff


@then('the front matter diff shows "{text}"')
def front_diff_shows(context, text):
    assert text in convert_state(context)["answer"]["frontMatterDiff"], convert_state(context)["answer"]


@then("the Story is still at version {number:d}")
def still_at_version(context, number):
    assert current_version(context)["versionNumber"] == number, current_version(context)["versionNumber"]


@then("the Story is at version {number:d}")
def at_version(context, number):
    assert context.succeeded, context.error
    assert current_version(context)["versionNumber"] == number, current_version(context)["versionNumber"]


@then("the current body has no Citation or CitationsList component")
def no_component(context):
    body = current_version(context)["bodyMarkus"]
    assert "<Citation" not in body, body


@then('the current body holds the marker "{marker}" and the line "{line}"')
def body_holds_marker_and_line(context, marker, line):
    body = current_version(context)["bodyMarkus"]
    assert marker in body and line.replace('\\"', '"') in body, body


@then('the current body holds the marker "{marker}"')
def body_holds_marker(context, marker):
    body = current_version(context)["bodyMarkus"]
    assert marker in body, body


@then('the current front matter cites "{key}" at "{address}"')
def front_cites(context, key, address):
    front = yaml.safe_load(current_metadata(context).get("frontMatterYaml") or "")
    assert front["citations"][key]["URL"] == address, front


@then("converting the Story's citations again finds nothing to convert")
def converting_again(context):
    run_hosted(context, f"stories citations convert {LINEAGE}")
    assert context.succeeded, context.error
    assert "nothing to convert" in context.output, context.output


@then('the conversion is refused with "{text}"')
def conversion_refused(context, text):
    assert not context.succeeded and text in (context.error or ""), (context.output, context.error)


# --- save and publish ---------------------------------------------------------------------------------------------------------------

@when("the body is checked for saving")
def checked_for_saving(context):
    context.derivation = derive_body(None, world(context).body)


@then('the check refuses it with a message naming the "{name}"')
def refuses_naming(context, name):
    assert not context.derivation.ok, "the body was accepted"
    assert any(name in error.message for error in context.derivation.errors), [error.message for error in context.derivation.errors]


@then('the refusal also names the "{name}"')
def refusal_also_names(context, name):
    assert any(name in error.message for error in context.derivation.errors), [error.message for error in context.derivation.errors]


@then('the refusal says to write a "{marker}" marker and "{directive}"')
def refusal_says(context, marker, directive):
    text = " ".join(error.message for error in context.derivation.errors)
    assert marker in text and directive.replace('\\"', '"') in text and "papyrus stories citations convert" in text, text


@then("the check accepts the body")
def check_accepts(context):
    assert context.derivation.ok, [error.message for error in context.derivation.errors]


# --- rendering ---------------------------------------------------------------------------------------------------------------------

@given('the front matter cites "{key}" as "{author}" in {year:d} at "{address}"')
def front_cites_one_author(context, key, author, year, address):
    convert_state(context)["front"][key] = {"type": "webpage", "title": f"About {key}", "author": [_name(author)], "URL": address, "issued": {"date-parts": [[year]]}}


@given('the front matter cites "{key}" as the authors "{first}" and "{second}" in {year:d} at "{address}"')
def front_cites_two_authors(context, key, first, second, year, address):
    convert_state(context)["front"][key] = {"type": "webpage", "title": f"About {key}", "author": [_name(first), _name(second)], "URL": address, "issued": {"date-parts": [[year]]}}


def _name(full: str) -> dict:
    given, _, family = full.rpartition(" ")
    return {"family": family, "given": given}


def _render(context, raw: dict) -> None:
    front = yaml.safe_dump({"title": "T", "citations": convert_state(context)["front"]}, sort_keys=False)
    site = MarkusSiteProjector(settings_from_mapping(raw), read_static_files(None, None))
    context.page = site._fragment(f"---\n{front}---\n{world(context).body}\n", 1)


@when('the body is rendered on a site whose citations inline style is "{style}"')
def rendered_inline(context, style):
    _render(context, {"citations": {"inline": style}})


@when("the body is rendered on a site whose citations setting is not declared")
def rendered_default(context):
    _render(context, {})


@then('the page reads "{label}" linked to "{address}"')
def page_reads(context, label, address):
    assert re.search(rf'<a href="{re.escape(address)}">{re.escape(label.replace("&", "&amp;"))}</a>', context.page), context.page


@then('the References list has {count:d} entries in APA style, the first starting with "{start}"')
def references_list(context, count, start):
    entries = re.findall(r'<li id="citation-\d+">(.*?)</li>', context.page, re.S)
    assert len(entries) == count and entries[0].startswith(start), entries


@then('the page holds the bracketed number {number:d} linking to "{target}"')
def page_numbered(context, number, target):
    assert f'<span class="citation"><a href="{target}">{number}</a></span>' in context.page, context.page
