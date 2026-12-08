"""Story CLI edges (features_backend/cli/story-cli-edges.feature). The site is the stories operations over the in-memory authoring fake."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.mcp_story_commands_test import REVISION  # noqa: E402,F401
from papyrus_content.story_operations_test import World  # noqa: E402
from stories_bridge import SiteOverFake, quote, run_stories  # noqa: E402

REFERENCE = "reference-edge"


def _site(context, *, actor="Ada Example via cli"):
    return SiteOverFake(context.world.client, lane="cli-session", actor=actor, person=None, services=context.world.services)


def _lineage(context):
    from procedures.newsroom.tests.schedule_support import LINEAGE

    return LINEAGE


def _go(context, line, *, operator=False, patches=(), body=None, actor="Ada Example via cli"):
    context.site = _site(context, actor=actor)
    context.failure = None
    with mock.patch("papyrus_content.story_triggers.deliver_from_environment", return_value={}):
        stack = [p.__enter__() for p in patches]
        try:
            context.ran = run_stories(context.site, line, operator=operator, body=body)
        except Exception as error:   # noqa: BLE001 - a save that blows up is a failed command
            context.failure = error
            context.ran = None
        finally:
            for p in reversed(patches):
                p.__exit__(None, None, None)
    context.before = None


@given("a Story with one saved version and one Reference for the story edge checks")
def _background(context):
    context.world = World()
    context.world.client.tables["Reference"] = {REFERENCE: {"id": REFERENCE, "lineageId": REFERENCE, "versionNumber": 1, "versionState": "current", "title": "A source"}}
    context.items_before = {key: dict(row) for key, row in context.world.client.tables["Item"].items()}


@when('the story edge checks create a Story titled "{title}"')
def _create(context, title):
    _go(context, f"stories create --title {title!r} --json".replace("'", '"'))


@when("the story edge checks create a Story and the save fails")
def _create_fails(context):
    _go(context, "stories create --title x --json", patches=[mock.patch("papyrus_content.story_reporting.create_story", side_effect=RuntimeError("boom"))])


@when("the story edge checks save a new version and the save fails")
def _save_version_fails(context):
    _go(context, f"stories save-revision-from-files {_lineage(context)} --version-id {context.world.current['id']} --reason r", operator=True, body="Body",
        patches=[mock.patch("papyrus_content.story_commands.save_story_version", side_effect=ModuleNotFoundError("No module named 'markusmd'"))])


@when('the story edge checks move the Story to "{stage}"')
def _move(context, stage):
    _go(context, f"stories move-stage {_lineage(context)} {quote(_site(context), _lineage(context))} --stage {stage} --json")


@when('the story edge checks move the Story to "{stage}" and the save fails')
def _move_fails(context, stage):
    _go(context, f"stories move-stage {_lineage(context)} {quote(_site(context), _lineage(context))} --stage {stage} --json",
        patches=[mock.patch("papyrus_content.story_reporting.move_story_stage", side_effect=RuntimeError("Not Authorized"))])


def _link(context, extra="", patches=(), actor="Ada Example via cli"):
    _go(context, f"stories link-reference {_lineage(context)} --reference {REFERENCE} --role consulted {extra}".strip(), patches=patches, actor=actor)


@when("the story edge checks link the Reference and the save fails")
def _link_fails(context):
    _link(context, patches=[mock.patch("papyrus_content.story_reporting.link_reference_to_story", side_effect=RuntimeError("Not Authorized"))])


@when('a signed-in person "{name}" links the Reference')
def _link_person(context, name):
    _link(context, actor=f"{name} via cli")


@when('a signed-in person "{name}" links the Reference naming "{label}" as the author')
def _link_person_label(context, name, label):
    _link(context, f"--author-label {label!r}".replace("'", '"'), actor=f"{name} via cli")


@then("the story edge command prints no result")
def _no_result(context):
    assert context.ran is None or context.ran.out.strip() == "", context.ran.out


@then("the story edge command fails")
def _fails(context):
    assert context.failure is not None or context.ran.status != 0, context.ran.text


@then("the output has the Story's lineage id and the version id of its first version")
def _created(context):
    assert context.failure is None and context.ran.status == 0, context.ran and context.ran.text
    result = json.loads(context.ran.out)["result"]
    assert result["versionId"] == f"{result['lineageId']}-v1", result


@then("the move answers that the stage changed")
def _moved(context):
    assert context.ran.status == 0, context.ran.text
    result = json.loads(context.ran.out)["result"]
    assert result["changed"] is True and result["stage"] == "reporting", result


@then("no record is written for the story edge checks")
def _nothing_written(context):
    assert context.world.client.tables["Item"] == context.items_before and "SemanticRelation" not in context.world.client.tables


@then('the link records "{name}" as who added it')
def _added_by(context, name):
    assert context.failure is None and context.ran.status == 0, context.ran.text
    relation = next(iter(context.world.client.tables["SemanticRelation"].values()))
    assert json.loads(relation["metadata"])["addedBy"] == name, relation


@then("the story edge command answers that the Reference was linked")
def _linked(context):
    result = json.loads(context.ran.out)
    assert result.get("outcome") == "linked", result


@then("the command is refused because the flag is not one it takes")
def _unknown_flag(context):
    assert context.ran.status == 2 and "author-label" in context.ran.err, context.ran.text
