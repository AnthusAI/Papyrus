from __future__ import annotations

import json

import yaml
from behave import given, then, when

from papyrus_content.story_operations_test import World


def _front(context):
    return yaml.safe_load(json.loads(context.world.current["metadata"])["frontMatterYaml"])


@given("a story whose front matter has a title and an older deck")
def step_story(context):
    context.world = World()
    row = context.world.current
    metadata = json.loads(row["metadata"])
    metadata["frontMatterYaml"] = "title: T\ndeck: Old deck\n"
    row["metadata"] = json.dumps(metadata)


@when('an editor updates its dek to "{text}"')
def step_update_dek(context, text):
    context.answer = context.world.run("update", **context.world.quote(), dek=text)


@when('an editor updates its subtitle to "{text}"')
def step_update_subtitle(context, text):
    context.answer = context.world.run("update", **context.world.quote(), subtitle=text)


@then('its front matter has the dek "{text}" and no deck or subtitle key')
def step_check(context, text):
    assert context.answer["ok"] is True, context.answer
    assert _front(context) == {"title": "T", "dek": text}


@then("the update is refused and the front matter is unchanged")
def step_refused(context):
    assert context.answer["ok"] is False, context.answer
    assert _front(context) == {"title": "T", "deck": "Old deck"}
