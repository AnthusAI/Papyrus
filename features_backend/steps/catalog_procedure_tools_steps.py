"""Tactus tools a site's cataloging procedure uses (features_backend/agents/catalog-procedure-tools.feature). The tools are the real Tactus tools over an in-memory store."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.agent_gate import run_context  # noqa: E402
from papyrus_content.agent_gate.story_write_gate import CONDUCT_LOG_KEY, StoryWriteRefused  # noqa: E402
from papyrus_newsroom import tactus_tools  # noqa: E402
from test_story_reporting import LINEAGE, client_with_one_story  # noqa: E402

TENANT = "alpha"
REFERENCE_ID = "reference-acme-voice-v1"


def _authoring(client):
    return mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(client, None))


def _site(context, types: str, default: str | None = None):
    directory = Path(tempfile.mkdtemp(prefix="site-types-"))
    story_types = {"types": [name.strip() for name in types.split(",")]}
    if default:
        story_types["default"] = default
    (directory / "projection.json").write_text(json.dumps({"storyTypes": story_types}), encoding="utf-8")
    context.site_static = str(directory)
    context.story_client = client_with_one_story()
    context.story_client.tables["NewsroomSection"] = {"open-weights": {"id": "open-weights"}}


@given('a site that offers the Story types "{types}"')
def site_types(context, types):
    _site(context, types)


@given('a site whose default Story type is "{default}" among "{types}"')
def site_types_with_default(context, default, types):
    _site(context, types, default)


def _create(context, section, story_type):
    context.error = None
    context.created = None
    with mock.patch.dict("os.environ", {"PAPYRUS_SITE_STATIC_DIR": context.site_static}, clear=False), _authoring(context.story_client), \
            mock.patch("papyrus_content.records.apply_record_changes", side_effect=lambda store, changes: [store.create_record("Item", change["expected"]) for change in changes]), \
            mock.patch("papyrus_content.records.build_record_changes", side_effect=lambda store, specs: specs), \
            mock.patch("papyrus_content.story_checklist.ensure_for_new_story", return_value=None):
        try:
            context.created = tactus_tools.papyrus_create_story("Acme Voice 2.0", section, "Release cataloguer", story_type=story_type)
        except ValueError as error:
            context.error = error


@when('a procedure creates a Story in "{section}" with the type "{story_type}"')
def create_typed(context, section, story_type):
    _create(context, section, story_type)


@when('a procedure creates a Story in "{section}" with no type')
def create_untyped(context, section):
    _create(context, section, "")


@then('the new Story\'s type is "{story_type}"')
def new_type(context, story_type):
    assert context.error is None, context.error
    assert context.created["type"] == story_type, context.created
    assert context.story_client.tables["Item"][context.created["versionId"]]["type"] == story_type


@then('the tool refuses because "{story_type}" is not one of the site\'s Story types')
def refused_type(context, story_type):
    assert context.error is not None and story_type in str(context.error) and "Story types" in str(context.error), context.error


@then("no Story was created")
def nothing_created(context):
    assert list(context.story_client.tables["Item"]) == [LINEAGE]


@given('an accepted Reference "{title}" whose captured text is {length:d} characters long')
def accepted_reference(context, title, length):
    context.story_client = client_with_one_story()
    context.story_client.tables["Reference"][REFERENCE_ID] = {
        "id": REFERENCE_ID, "lineageId": "reference-acme-voice", "versionNumber": 1, "versionState": "current", "title": title,
        "sourceUri": "https://acme.example/blog/voice-2", "curationStatus": "accepted", "corpusId": "knowledge-corpus-shipped"}
    context.reference_text = "x" * length


@when("a procedure reads the Reference with at most {limit:d} characters of text")
def read_reference(context, limit):
    content = {"title": "", "url": "", "summary": "Acme released Voice 2.0.", "body": context.reference_text}
    with _authoring(context.story_client), mock.patch("papyrus_content.priming_export.reference_content", return_value=content):
        context.read = tactus_tools.papyrus_reference(REFERENCE_ID, max_characters=limit)
    context.limit = limit


@then('it gets the Reference\'s title, address and curation status "{status}"')
def reference_fields(context, status):
    assert context.read["title"] == "Acme releases Voice 2.0"
    assert context.read["sourceUri"] == "https://acme.example/blog/voice-2"
    assert context.read["curationStatus"] == status


@then("it gets the curation summary and the first {limit:d} characters of the text, marked as cut short")
def reference_text(context, limit):
    assert context.read["summary"] == "Acme released Voice 2.0."
    assert len(context.read["text"]) == limit and context.read["textTruncated"] is True


@given('a draft Story at reporting with the slug "{slug}"')
def story_with_slug(context, slug):
    context.story_client = client_with_one_story()
    row = context.story_client.tables["Item"][LINEAGE]
    row.update(slug=slug, type="release", metadata=json.dumps({"frontMatterYaml": "maker: Acme\nversion: '2.0'"}))


@when('a procedure looks for the Story "{story}"')
def find_story(context, story):
    with _authoring(context.story_client):
        context.found = tactus_tools.papyrus_find_story(story)


@then("it finds the Story with its type, stage, body and front matter, also as a JSON object")
def found_story(context):
    assert context.found["found"] is True, context.found
    assert context.found["lineageId"] == LINEAGE and context.found["type"] == "release" and context.found["stage"] == "reporting"
    assert "maker: Acme" in context.found["frontMatterYaml"]
    assert json.loads(context.found["frontMatterJson"]) == {"maker": "Acme", "version": "2.0"}
    assert context.found["bodyMarkus"] == "First draft."


@then("it is told no Story was found")
def not_found(context):
    assert context.found == {"found": False, "story": "acme-voice-3-0"}, context.found


@given("a draft Story whose only version is saved and that a person rated {stars:d} stars")
def rated_story(context, stars):
    context.story_client = client_with_one_story()
    context.story_client.tables["Item"][LINEAGE]["starRating"] = stars
    context.refusal_log = Path(tempfile.mkdtemp(prefix="story-gate-")) / "refusals.jsonl"
    context.refused = None


@when("the research agent's procedure suggests {stars:d} stars for the Story")
def suggest(context, stars):
    state = context.policy.read(TENANT)
    environment = {**run_context.to_environment("run-1", "research", state, None), CONDUCT_LOG_KEY: str(context.refusal_log)}
    client = context.story_client
    context.error = None
    with mock.patch.dict("os.environ", environment, clear=False), _authoring(client), \
            mock.patch("papyrus_content.rating_suggestions.read_suggestion_row", side_effect=lambda _client, item_id: dict(client.tables["Item"][item_id])):
        try:
            context.suggested = context.tool_result = tactus_tools.papyrus_suggest_story_rating(LINEAGE, stars, "release-catalog")
        except StoryWriteRefused as refusal:
            context.refused = refusal
        except ValueError as error:
            context.error = error


@then("the Story has a suggestion of {stars:d} stars by the agent and no rating")
def has_suggestion(context, stars):
    row = context.story_client.tables["Item"][LINEAGE]
    assert row.get("starSuggestion") == stars and row.get("starSuggestedBy") == "agent:release-catalog" and row.get("starSuggestionRun") == "run-1", row
    assert row.get("starRating") is None


@then("the Story has no suggestion")
def no_suggestion(context):
    assert context.story_client.tables["Item"][LINEAGE].get("starSuggestion") is None


@then("the tool refuses because a person's rating always wins")
def person_wins(context):
    assert context.error is not None and "rating" in str(context.error), context.error


@then('the run\'s conduct lists "{operation}" as what it would have done to the Story with {stars:d} stars')
def conduct_would_with_stars(context, operation, stars):
    from papyrus_content.agent_gate.story_write_gate import conduct_of

    conduct = conduct_of(context.refusal_log)
    assert [(entry["operation"], entry["id"], entry.get("stars")) for entry in conduct["wouldDo"]] == [(operation, LINEAGE, stars)] and conduct["writes"] == [], conduct
