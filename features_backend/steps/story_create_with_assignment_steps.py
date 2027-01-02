from __future__ import annotations

from unittest.mock import patch

from behave import then, when

from papyrus_content.story_operations import Caller, run_story_operation
from papyrus_content.story_operations_test import NOW, Services

REFERENCE = "reference-lineage-1"
EDITOR = Caller("Sam via cli", None, "cli-session")


def _create(context, title, *, link_error=None):
    context.linked = []

    def fake_link(client, lineage_id, reference_id, **kwargs):
        if link_error:
            raise ValueError(link_error)
        context.linked.append((lineage_id, reference_id, kwargs.get("role")))
        return {"referenceLineageId": reference_id, "outcome": "linked"}

    with patch("papyrus_content.story_reporting.link_reference_to_story", fake_link), patch("papyrus_content.story_triggers.deliver_from_environment", lambda *_: []):
        context.answer = run_story_operation("create", {"title": title, "type": "post", "reference": REFERENCE}, context.client, EDITOR, Services(clock=lambda: NOW))


@when('an editor creates a post "{title}" with a reference')
def step_ok(context, title):
    _create(context, title)


@when('an editor creates a post "{title}" with a reference that cannot be linked because "{reason}"')
def step_fail(context, title, reason):
    _create(context, title, link_error=reason)


@then("the command succeeds and the reference is attached as based_on")
def step_success(context):
    assert context.answer["ok"] and context.linked == [(context.answer["lineageId"], REFERENCE, "based_on")], (context.answer, context.linked)


@then("the story was created")
def step_created(context):
    assert context.answer["ok"] and context.answer["lineageId"], context.answer
    assert context.client.get_record("Item", context.answer["versionId"])["type"] == "post"


@then('the answer says the reference was not linked because "{reason}"')
def step_not_linked(context, reason):
    assert reason in context.answer["reference"]["error"] and not context.linked, context.answer
