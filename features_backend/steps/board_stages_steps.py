from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
for path in (REPOSITORY_ROOT / "src", REPOSITORY_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from papyrus_content import board_stage_migration as migration
from papyrus_content import story_checklist as checklist
from papyrus_content.content_item_lifecycle import head_stage_fields
from papyrus_content.story_reporting import create_story, latest_story_version, move_story_stage
from procedures.newsroom.tests.fake_client import FakeAuthoringClient

PERSON = {"kind": "person", "label": "Ryan", "sub": "sub-1"}
DEVELOPMENT_STEPS = ("research", "outline", "draft", "copy_edit", "illustration")


def _no_check_store(context):
    patch = mock.patch("papyrus_content.editorial_commands.read_item_check_run", lambda item_id: None)
    patch.start()
    context.add_cleanup(patch.stop)


def _new_story(client, title, stage_written="reporting", developed=False):
    lineage = create_story(client, title=title, section_key=None, stage="reporting", actor="AI")["lineageId"]
    if developed:
        for key in DEVELOPMENT_STEPS:
            checklist.set_step(client, lineage, key, "skipped", actor=PERSON, reason="Done elsewhere", now="2026-12-14T10:00:00Z")
    if stage_written != "reporting":
        row = latest_story_version(client, lineage)
        client.update_record("Item", {"id": row["id"], "stage": stage_written, **head_stage_fields({**row, "stage": stage_written})})
    return lineage


@given("a Story at the reporting stage with its checklist")
def story_at_reporting(context):
    _no_check_store(context)
    context.client = FakeAuthoringClient()
    context.lineage = _new_story(context.client, "A Story")
    context.refusal = None


@given("every development step is closed")
def development_closed(context):
    for key in DEVELOPMENT_STEPS:
        checklist.set_step(context.client, context.lineage, key, "skipped", actor=PERSON, reason="Done elsewhere", now="2026-12-14T10:00:00Z")


@when("the Story is moved to review")
def move_to_review(context):
    move(context, "review")


@when('the Story is moved to "{stage}"')
def move_to(context, stage):
    move(context, stage)


def move(context, stage):
    try:
        move_story_stage(context.client, context.lineage, stage, actor="AI")
        context.refusal = None
    except (ValueError, checklist.ChecklistError) as error:
        context.refusal = error


@then('the stage move is refused saying "{text}"')
def refused_saying(context, text):
    assert context.refusal is not None and text in str(context.refusal), context.refusal


@then('the stage refusal names the open steps "{keys}"')
def names_open_steps(context, keys):
    assert [step["key"] for step in context.refusal.open_steps] == keys.split(", "), context.refusal.open_steps


@then("the stage refusal has no suggestion")
def no_suggestion(context):
    assert "did you mean" not in str(context.refusal).lower() and "instead" not in str(context.refusal).lower(), context.refusal


@then("the Story is still at the reporting stage")
def still_reporting(context):
    assert latest_story_version(context.client, context.lineage)["stage"] == "reporting"


@then("the Story is at the review stage")
def at_review(context):
    assert context.refusal is None, context.refusal
    assert latest_story_version(context.client, context.lineage)["stage"] == "review"


@then('the checklist item "{key}" is still open')
def item_open(context, key):
    rows = {row["stepKey"]: row for row in checklist.read_steps(context.client, context.lineage)}
    assert rows[key]["state"] == "open", rows[key]


@then("the review steps are open and the Story can still enter review")
def review_steps_open(context):
    move(context, "review")
    assert context.refusal is None, context.refusal
    rows = {row["stepKey"]: row for row in checklist.read_steps(context.client, context.lineage)}
    assert rows["fact_check"]["state"] == "open" and rows["review_people"]["state"] == "open"


@given("Stories left on the old stages: one with open development steps, one with every development step closed, and one already on reporting")
def stories_on_old_stages(context):
    _no_check_store(context)
    context.client = FakeAuthoringClient()
    context.open_story = _new_story(context.client, "Open one", "copywriting")
    context.finished_story = _new_story(context.client, "Finished one", "typesetting", developed=True)
    _new_story(context.client, "Current one")


@when("the board stages migration runs as a dry run")
def dry_run(context):
    context.moves = migration.plan_story_moves(context.client)


@then("it plans {count:d} Stories, {to_reporting:d} to reporting and {to_review:d} to review, and writes nothing")
def plans(context, count, to_reporting, to_review):
    assert len(context.moves) == count
    assert sum(1 for move in context.moves if move["to"] == "reporting") == to_reporting
    assert sum(1 for move in context.moves if move["to"] == "review") == to_review
    assert latest_story_version(context.client, context.open_story)["stage"] == "copywriting"


@when("the board stages migration runs with apply")
def apply(context):
    migration.apply_moves(context.client, context.moves)


@then("the Story with open steps is at reporting and the finished one is at review")
def migrated(context):
    assert latest_story_version(context.client, context.open_story)["stage"] == "reporting"
    assert latest_story_version(context.client, context.finished_story)["stage"] == "review"


@then("a second run plans nothing")
def second_run(context):
    assert migration.plan_story_moves(context.client) == []


@given('a Story left on the old stage "{stage}" whose row carries no head stage key')
def story_the_head_index_does_not_hold(context, stage):
    _no_check_store(context)
    context.client = FakeAuthoringClient()
    context.story_outside_the_head_index = _new_story(context.client, "Outside the head index", stage)
    latest_story_version(context.client, context.story_outside_the_head_index)["headStageKey"] = None


@then("it plans that Story for reporting")
def plans_that_story(context):
    assert [(move["lineage"], move["to"]) for move in context.moves] == [(context.story_outside_the_head_index, "reporting")], context.moves


@then('that Story is at reporting and its row carries the head stage key "{key}"')
def that_story_moved(context, key):
    row = latest_story_version(context.client, context.story_outside_the_head_index)
    assert (row["stage"], row["headStageKey"]) == ("reporting", key), row


def _step_rows(client, lineage):
    return [row for row in client.tables["Item"].values() if row.get("type") == "sub-task" and row.get("parentLineageId") == lineage]


@given('a Story left on the old stage "{stage}" that never got a checklist')
def story_with_no_checklist(context, stage):
    _no_check_store(context)
    context.client = FakeAuthoringClient()
    context.story_with_no_checklist = _new_story(context.client, "Never had a checklist", stage)
    items = context.client.tables["Item"]
    for row in _step_rows(context.client, context.story_with_no_checklist):
        del items[row["id"]]


@then("the Story has a checklist with open steps and a step the records already prove done")
def migration_wrote_a_checklist(context):
    context.steps_the_migration_wrote = _step_rows(context.client, context.story_with_no_checklist)
    states = {row["status"] for row in context.steps_the_migration_wrote}
    assert {"open", "done"} <= states, states


@then("the change feed makes no change of any step the migration wrote, open or done")
def no_step_change_of_the_migration(context):
    from papyrus_content import item_change_feed

    made = [change for row in context.steps_the_migration_wrote for change in item_change_feed.changes_of(None, row, "INSERT")]
    assert made == [], made


@when("an agent closes the research step of that Story afterwards")
def agent_closes_research(context):
    checklist.set_step(context.client, context.story_with_no_checklist, "research", "skipped", actor={"kind": "agent", "label": "automation:researcher"},
                       reason="Nothing to research", now="2026-12-31T10:00:00Z")


@then("the change feed makes a step change of it")
def step_change_again(context):
    from papyrus_content import item_change_feed

    written_after = [row for row in _step_rows(context.client, context.story_with_no_checklist) if row not in context.steps_the_migration_wrote and row["status"] == "skipped"]
    made = [change for row in written_after for change in item_change_feed.changes_of(None, row, "INSERT")]
    assert [(change.change, change.attributes["step"], change.attributes["state"], change.attributes["actorKind"]) for change in made] == [("step_changed", "research", "skipped", "agent")], made
