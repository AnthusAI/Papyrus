from __future__ import annotations

import json
import tempfile
from pathlib import Path

from behave import given, then, when

from papyrus_content.mcp_tools import _revision
from papyrus_content.story_operations import Caller, run_story_operation
from papyrus_content.story_operations_test import FakeDynamo, NOW, Recorder, Services, Site
from procedures.newsroom.tests.fake_client import FakeAuthoringClient  # noqa: F401

EDITOR = Caller("Sam via cli", None, "cli-session")


def _run(context, operation, **arguments):
    return run_story_operation(operation, arguments, context.client, EDITOR, context.services)


def _current(context):
    return next(row for row in context.client.tables["Item"].values() if row.get("lineageId") == context.lineage and row.get("versionState") in ("current", "draft"))


@given('a site that offers the types "{first}" and "{second}"')
def step_site(context, first, second):
    context.client = Site()
    context.services = Services(clock=lambda: NOW, dynamodb=FakeDynamo(context.client), item_table="Item", rerender=lambda *_: None)
    context.folder = Path(tempfile.mkdtemp())
    (context.folder / "projection.json").write_text(json.dumps({"storyTypes": {"default": first, "types": [first, second]}}))
    context.lineage = None
    context.error = None


@given('a story "{title}" with no type')
def step_untyped_story(context, title):
    context.lineage = _run(context, "create", title=title)["lineageId"]
    context.client.tables["Item"][f"{context.lineage}-v1"]["versionState"] = "current"   # a story a person has saved once; update quotes the current version


@when('an editor creates a story "{title}" with type "{story_type}"')
def step_create_typed(context, title, story_type):
    context.answer = _run(context, "create", title=title, type=story_type)
    context.lineage = context.answer["lineageId"]


@when('an editor creates a story "{title}" with no type')
def step_create_untyped(context, title):
    context.answer = _run(context, "create", title=title)
    context.lineage = context.answer["lineageId"]


@when('an editor asks for the type "{story_type}"')
def step_ask_type(context, story_type):
    context.answer = _run(context, "create", title="Refused", type=story_type)
    context.error = None if context.answer["ok"] else context.answer["errors"][0]["message"]


def set_type(context, story_type):
    row = _current(context)
    context.answer = _run(context, "update", lineageId=context.lineage, expectedCurrentVersionId=row["id"], expectedRevision=_revision(row), type=story_type)
    context.error = None if context.answer["ok"] else context.answer["errors"][0]["message"]


@when('an editor sets its type to "{story_type}"')
def step_set_type(context, story_type):
    set_type(context, story_type)


@when('the story is published and an editor sets its type to "{story_type}"')
def step_set_type_published(context, story_type):
    row = _current(context)
    context.client.tables["Item"][row["id"]]["status"] = "published"
    context.client.tables["PublishedItem"] = {f"published-{context.lineage}": {"id": f"published-{context.lineage}", "sourceItemId": context.lineage}}
    set_type(context, story_type)


@then('the story is stored as a "{story_type}" with the type status "{status}"')
def step_stored(context, story_type, status):
    stored = _current(context)
    assert stored["type"] == story_type and stored["typeStatus"] == status, stored


@then('the story is stored as an "{story_type}"')
def step_stored_untyped(context, story_type):
    assert _current(context)["type"] == story_type


@then("the command refuses it saying the value is not a type to choose")
def step_refused_untyped(context):
    assert context.error and "not a type to choose" in context.error, context.error


@then("the command refuses it saying the type is a lowercase name")
def step_refused_name(context):
    assert context.error and "lowercase name" in context.error, context.error


@then("the new draft has the type \"{story_type}\" and the answer says the address moves only when it is published")
def step_published_note(context, story_type):
    assert context.answer["ok"] and context.answer["changed"] and "address moves only when" in context.answer["note"], context.answer
    assert _current(context)["type"] == story_type
