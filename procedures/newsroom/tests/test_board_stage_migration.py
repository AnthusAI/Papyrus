"""The one-time move off the removed board stages (epic PPY-7165d2): assignment, copywriting, illustration and typesetting go to reporting, or to review once every
development step is closed. A dry run unless --apply is given."""
from __future__ import annotations

import json

import pytest

from papyrus_content import board_stage_migration as migration
from papyrus_content import story_checklist as checklist
from papyrus_content.content_item_lifecycle import head_stage_fields
from papyrus_content.story_reporting import create_story, latest_story_version
from procedures.newsroom.tests.fake_client import FakeAuthoringClient

PERSON = {"kind": "person", "label": "Ryan", "sub": "sub-1"}


@pytest.fixture(autouse=True)
def no_check_store(monkeypatch):
    monkeypatch.setattr("papyrus_content.editorial_commands.read_item_check_run", lambda item_id: None)


def story_at(client, stage: str, *, developed: bool = False, title: str | None = None) -> str:
    """A Story whose stored stage is ``stage`` (written directly, as an older release left it), with its development steps closed or not."""
    item = create_story(client, title=title or f"Story {stage} {developed}", section_key=None, stage="reporting", actor="AI")
    lineage = item["lineageId"]
    if developed:
        for key in ("research", "outline", "draft", "copy_edit", "illustration"):
            checklist.set_step(client, lineage, key, "skipped", actor=PERSON, reason="Done elsewhere", now="2026-12-14T10:00:00Z")
    row = latest_story_version(client, lineage)
    client.update_record("Item", {"id": row["id"], "stage": stage, **head_stage_fields({**row, "stage": stage})})
    return lineage


def test_a_dry_run_counts_where_each_story_goes_and_writes_nothing():
    client = FakeAuthoringClient()
    open_one = story_at(client, "copywriting")
    ready = story_at(client, "typesetting", developed=True)
    assigned = story_at(client, "assignment")
    illustrated = story_at(client, "illustration", developed=True)
    on_board = story_at(client, "reporting")
    before = json.dumps(client.tables["Item"], sort_keys=True, default=str)
    moves = {move["lineage"]: move for move in migration.plan_story_moves(client)}
    assert set(moves) == {open_one, ready, assigned, illustrated}, "a Story already on a current stage is left alone"
    assert (moves[open_one]["from"], moves[open_one]["to"]) == ("copywriting", "reporting")
    assert (moves[assigned]["from"], moves[assigned]["to"]) == ("assignment", "reporting")
    assert (moves[ready]["from"], moves[ready]["to"]) == ("typesetting", "review"), "every development step is closed"
    assert (moves[illustrated]["from"], moves[illustrated]["to"]) == ("illustration", "review")
    report = migration.report_of(list(moves.values()), {"automations": [], "procedureSteps": []})
    assert (report["stories"], report["toReporting"], report["toReview"]) == (4, 2, 2)
    assert report["byStage"]["copywriting"] == {"reporting": 1} and on_board
    assert json.dumps(client.tables["Item"], sort_keys=True, default=str) == before


def test_apply_moves_each_story_and_records_the_move_on_its_version():
    client = FakeAuthoringClient()
    open_one = story_at(client, "copywriting")
    ready = story_at(client, "typesetting", developed=True)
    outcome = migration.apply_moves(client, migration.plan_story_moves(client))
    assert outcome == {"moved": 2, "heldAtReporting": 0, "failed": 0}
    assert latest_story_version(client, open_one)["stage"] == "reporting" and latest_story_version(client, ready)["stage"] == "review"
    moves = json.loads(latest_story_version(client, ready)["metadata"])["stageMoves"]
    assert (moves[-1]["from"], moves[-1]["to"], moves[-1]["by"]) == ("typesetting", "review", migration.ACTOR)
    assert moves[-1]["bulkMigration"] is True, "the Item change feed makes no stage entry of a bulk migration, so it wakes no agent"
    assert migration.plan_story_moves(client) == [], "run again: nothing is left to move"


def test_the_command_is_a_dry_run_unless_apply_is_given(monkeypatch, capsys):
    client = FakeAuthoringClient()
    story = story_at(client, "copywriting")
    monkeypatch.setattr("papyrus_content.graphql_authoring.create_authoring_client", lambda *args, **kwargs: (client, None))
    monkeypatch.setattr("papyrus_content.operator_errors.require_operator_lane", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration, "stale_stage_records", lambda client: {"automations": ["bot-1 (on copywriting, next typesetting)"], "procedureSteps": []})
    migration.migrate_board_stages([])
    out = capsys.readouterr().out
    assert "dry run" in out and "1 to reporting" in out and "needs-a-person\tautomation\tbot-1" in out and "rerun with --apply" in out
    assert latest_story_version(client, story)["stage"] == "copywriting"
    migration.migrate_board_stages(["--apply"])
    assert latest_story_version(client, story)["stage"] == "reporting" and "1 moved" in capsys.readouterr().out
