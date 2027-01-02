"""Steps for features_backend/guidance/story-next-step-hints.feature: the next-step hints built from the facts a Story answer carries."""
from __future__ import annotations

from behave import given, then, when

from papyrus_content.hints import Facts, select
from papyrus_content.newsroom_process import LIVE
from papyrus_content.story_next_commands import hint_facts

CURRENT = {"id": "story-1-v1", "updatedAt": "2026-12-07T10:00:00Z", "starRevision": None}
MANUAL = ("coverage", "concepts", "related_content", "review_people", "review_reader_agents", "review_search", "review_social")


@given('a Story whose open steps are "{keys}"')
def open_steps(context, keys):
    steps = [{"key": key, "state": "not_done", "manual": key in MANUAL, "status": LIVE} for key in keys.split(",")]
    context.facts = hint_facts("story-1", CURRENT, steps, next_stage="illustration")


@when('the answer to "{words}" for the Story is built')
def build(context, words):
    holder = "procedure" if words == "stories procedure show" else "nextSteps"
    context.answer = {holder: {"stage": "copywriting", "next": None, "skipped": [], **context.facts}}
    context.found = select(Facts(words, result=context.answer))


@then('a hint "{hint_id}" of kind "{kind}" has a command that starts "{command}"')
def starts(context, hint_id, kind, command):
    found = [hint for hint in context.found if hint["id"] == hint_id]
    assert found and found[0]["kind"] == kind and found[0]["command"].startswith(command), context.found
    context.hint = found[0]


@then('the hint lists "{flag}" among the flags to add')
def lists(context, flag):
    assert flag in context.hint["needs"], context.hint


@then("the answer has no suggest list")
def no_suggest(context):
    assert "suggest" not in context.answer["nextSteps"], context.answer


@then('no hint "{hint_id}" is offered')
def not_offered(context, hint_id):
    assert not [hint for hint in context.found if hint["id"] == hint_id], context.found
