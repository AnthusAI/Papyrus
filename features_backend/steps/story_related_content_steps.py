"""Steps for features_backend/stories/story-related-content.feature: the measured step ``related_content``. ``suggest_links`` is the one thing stubbed; the links are real records."""
from __future__ import annotations

import json
from unittest.mock import patch

from behave import given, then

from papyrus_content import story_checklist as checklist
from papyrus_content.story_reporting import story_references

from story_checklist_steps import client_of, lineage_of

NOTHING = {"story": {"lineageId": "story-1", "title": "x"}, "concepts": [], "linkedStories": 0, "linkedReferences": 0, "requests": 0, "candidates": {"articles": [], "posts": [], "references": []}}


def stub(context, answer) -> None:
    patcher = patch("papyrus_content.link_suggestions.suggest_links", lambda *args, **kwargs: answer)
    patcher.start()
    context.add_cleanup(patcher.stop)


@given("the suggestions name nothing")
def suggestions_nothing(context):
    stub(context, NOTHING)
    context.world.build()


@given('the suggestions name the Story "{story}" and the Reference "{reference}" with a match of {score:f}')
def suggestions_named(context, story, reference, score):
    answer = {**NOTHING, "concepts": [{"name": "c"}], "candidates": {
        "articles": [{"id": story, "title": "Other", "type": "article", "score": 2.0, "shared": ["c"], "command": f"papyrus stories related link story-1 --to {story}"}], "posts": [],
        "references": [{"id": reference, "title": "A source", "score": score, "host": "example.org", "shared": ["c"], "command": ""}]}}
    stub(context, answer)
    client = context.world.build()
    client.tables.setdefault("Reference", {})[reference] = {"id": reference, "lineageId": reference, "versionNumber": 1, "versionState": "current", "curationStatus": "accepted", "title": "A source"}


@then('the Story has the Reference "{reference}" linked with the role "{role}"')
def reference_linked(context, reference, role):
    links = story_references(client_of(context), lineage_of(context))
    assert [(link["referenceLineageId"], link["role"]) for link in links] == [(reference, role)], links


@then("the Story has no Story linked")
def no_story_linked(context):
    rows = [row for row in client_of(context).tables.get("SemanticRelation", {}).values() if row.get("objectKind") == "item"]
    assert not rows, rows


@then('the procedure output has a hint for "{key}" saying "{text}"')
def hint_says(context, key, text):
    assert any(line.startswith(f"hint\t{key}\t") and text in line for line in context.output.splitlines()), context.output
