"""A source that already has a Story is not given a second one (features_backend/stories/story-from-source-dedupe.feature). In-memory backend."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from fake_client import FakeAuthoringClient  # noqa: E402
from papyrus_content import story_from_reference  # noqa: E402
from papyrus_content.story_source_dedupe import StoryAlreadyBasedOnSource  # noqa: E402
from papyrus_newsroom import tactus_tools  # noqa: E402

NOW = "2026-12-12T09:00:00Z"


def story_row(lineage, title="Board refuses"):
    return {"id": f"{lineage}-v1", "lineageId": lineage, "versionNumber": 1, "versionState": "current", "type": "article", "slug": lineage, "section": None,
            "status": "draft", "stage": "reporting", "headline": title, "title": title, "aliases": [], "metadata": json.dumps({}), "bodyMarkus": "Body.",
            "createdAt": NOW, "updatedAt": NOW, "versionCreatedAt": NOW}


def reference_row(identifier):
    return {"id": identifier, "lineageId": identifier, "versionNumber": 1, "versionState": "current", "title": identifier, "sourceUri": f"https://example.test/{identifier}.pdf"}


class Backend(FakeAuthoringClient):
    def __init__(self):
        super().__init__({"Item": [story_row("story-1")], "Reference": [reference_row("ref-opinion")]})
        self.relations, self.variations = [], []

    def list_semantic_relations_by_object_state(self, key):
        return [relation for relation in self.relations if relation["objectState"] == key]

    def list_by_index(self, index_name, key_value, **kwargs):
        if index_name == "storyVariationsByStoryAndNumber":
            return [row for row in self.variations if row["storyLineageId"] == key_value]
        return super().list_by_index(index_name, key_value, **kwargs)


def lineages(context):
    return {row["lineageId"] for row in context.backend._table("Item").values() if row.get("type") != "sub-task" and not str(row["lineageId"]).startswith("step-")}


@given('a Reference "{reference}" and a Story "{story}" based on it')
def based_on(context, reference, story):
    context.backend = Backend()
    context.backend.relations.append({"predicate": "uses_evidence", "subjectKind": "item", "subjectLineageId": story, "objectState": f"reference#{reference}#current",
                                      "id": "rel-1", "metadata": json.dumps({"role": "based_on"})})
    context.before = lineages(context)
    context.refusal = None
    context.created = None
    patcher = patch("papyrus_content.graphql_authoring.create_authoring_client", lambda: (context.backend, None))
    patcher.start()
    context.add_cleanup(patcher.stop)


@given('a second Reference "{reference}" that no Story is based on')
def second(context, reference):
    context.backend._table("Reference")[reference] = reference_row(reference)


@given('"{story}" has an offered variation "{variation}"')
def offered(context, story, variation):
    context.backend.variations.append({"id": variation, "storyLineageId": story, "variationNumber": 1, "status": "offered", "point": "p", "headline": "h", "connections": "[]", "origin": "person"})


@given('"{story}" has a rejected variation "{variation}"')
def rejected(context, story, variation):
    context.backend.variations.append({"id": variation, "storyLineageId": story, "variationNumber": 1, "status": "rejected", "point": "p", "headline": "h", "connections": "[]", "origin": "person"})


def attempt(context, action):
    try:
        context.created = action()
    except StoryAlreadyBasedOnSource as error:
        context.refusal = error


@when('a Story is made from the Reference "{reference}"')
def made(context, reference):
    attempt(context, lambda: story_from_reference.create_story_from_references(
        context.backend, references=[{"id": reference}], section="rulings", slug="again", title="Again", actor="Editor"))


@when('the agent\'s tool creates a Story based on "{reference}"')
def tool(context, reference):
    attempt(context, lambda: tactus_tools.papyrus_create_story("A new take", "", "Ruling analyst", based_on_references=reference))


@when('the agent\'s tool asks for a Story based on "{reference}" through the variation "{variation}"')
def tool_variation(context, reference, variation):
    attempt(context, lambda: tactus_tools.papyrus_create_story("A new take", "", "Ruling analyst", based_on_references=reference, variation=variation))


@when('the editor asks for the Story from "{reference}" again')
def again(context, reference):
    attempt(context, lambda: story_from_reference.create_story_from_reference(context.backend, reference, actor="Editor", again=True))


@then('it is refused saying the source already has a Story and naming "{story}"')
def refused(context, story):
    assert context.refusal is not None and "already has a Story" in str(context.refusal) and story in str(context.refusal), context.refusal
    assert [row["lineageId"] for row in context.refusal.existing] == [story]


@then('it is refused saying the variation is not a variation of "{story}"')
def refused_variation(context, story):
    assert context.refusal is not None and "is not an offered or accepted variation" in str(context.refusal) and story in str(context.refusal), context.refusal


@then("no new Story exists")
def none_created(context):
    assert lineages(context) == context.before, lineages(context)


@then('a new Story exists based on "{reference}"')
def created(context, reference):
    assert context.refusal is None, context.refusal
    assert len(lineages(context)) == len(context.before) + 1, lineages(context)
