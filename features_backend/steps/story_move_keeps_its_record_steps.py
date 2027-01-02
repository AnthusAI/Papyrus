"""Steps for features_backend/stories/story-move-keeps-its-record.feature: the real stories operations over the test world of story_operations_test.py, whose DynamoDB stand-in gives JSON
fields back as AppSync does."""
import json

from behave import given, then, when

from papyrus_content.story_checklist import sync_quietly
from papyrus_content.story_operations_test import AGENT, LINEAGE, World


def _row(context):
    return context.move_world.client.tables["Item"][context.move_world.current["id"]]


@given("a Story whose version carries front matter, a citation check and an outline")
def carried(context):
    context.move_world = World()
    row = _row(context)
    context.move_kept = {**json.loads(row["metadata"]), "citationCheck": {"by": "agent"}, "outline": {"versionNumber": 1}}
    assert context.move_kept["frontMatterYaml"]
    row["metadata"] = json.dumps(context.move_kept)


@when("an agent moves the Story to another stage and then spikes it")
def moved(context):
    world = context.move_world
    for operation, more in (("move_stage", {"stage": "held"}), ("spike", {})):
        answer = world.run(operation, caller=AGENT, **world.quote(), reason="Waiting on the source", **more)
        assert answer["ok"] is True, answer


@then("the version still carries all three and both moves")
def kept(context):
    after = json.loads(_row(context)["metadata"])
    assert {key: after.get(key) for key in context.move_kept} == context.move_kept, after
    assert [move["to"] for move in after["stageMoves"]][-2:] == ["held", "spiked"]


@given("a Story whose stored record cannot be read")
def unreadable(context):
    context.move_world = World()
    row = _row(context)
    row["metadata"] = context.move_stored = json.dumps(row["metadata"])


@when("its checklist is brought up to date")
def synced(context):
    sync_quietly(context.move_world.client, LINEAGE)


@then("the stored record is unchanged")
def unchanged(context):
    assert _row(context)["metadata"] == context.move_stored
