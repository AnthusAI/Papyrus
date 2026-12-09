"""`papyrus stories schedule-publish`, `schedule-list`, the schedule line of `stories show`, the MCP tools, and `stories retire` removing a schedule first."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from papyrus_content import story_commands, story_retire, story_schedule_commands  # noqa: F401
from papyrus_content.story_schedule import Caller
from procedures.newsroom.tests.fake_client import FakeAuthoringClient
from procedures.newsroom.tests.incremental_site import Site, add_item
from procedures.newsroom.tests.schedule_support import LINEAGE, ZONE, Clock, FakeScheduler, SiteClient, new_story, service_for


@pytest.fixture
def cli(monkeypatch: pytest.MonkeyPatch):
    client, scheduler, clock = FakeAuthoringClient(), FakeScheduler(), Clock("2026-11-10T15:00:00Z")
    newest = new_story(client)
    session = SiteClient(client, service_for(client, scheduler, clock))
    for module in (story_schedule_commands, story_commands, story_retire):
        monkeypatch.setattr(module, "create_authoring_client", lambda *a, **k: (session, {"sub": "sam-sub"}), raising=False)
    monkeypatch.setattr("papyrus_content.graphql_authoring.create_authoring_client", lambda *a, **k: (session, {"sub": "sam-sub"}))
    return session, scheduler, clock, newest


def staff_for(session):
    from papyrus_content.command_runner import StaffReads

    return StaffReads(session)


def principal():
    from papyrus_content.command_runner import Principal

    return Principal("staff", "sam-sub")


def test_schedule_publish_pins_the_quoted_version(cli) -> None:
    session, scheduler, _clock, newest = cli
    answer = staff_for(session).story_schedule_publish(principal(), lineageId=LINEAGE, expectedCurrentVersionId=newest, at="2026-11-13 09:00")
    assert answer["scheduledPublishAt"] == "2026-11-13T14:00:00Z" and answer["itemId"] == newest
    assert session.mutations == [{"operation": "schedule", "arguments": {"storyLineageId": LINEAGE, "itemId": newest, "at": "2026-11-13 09:00"}}] and len(scheduler.schedules) == 1


def test_cancel_schedule_removes_it_and_a_refused_time_says_why(cli) -> None:
    from papyrus_content.command_runner import InvalidArgument

    session, scheduler, _clock, newest = cli
    staff = staff_for(session)
    staff.story_schedule_publish(principal(), lineageId=LINEAGE, expectedCurrentVersionId=newest, at="2026-11-13 09:00")
    staff.story_cancel_schedule(principal(), lineageId=LINEAGE)
    assert scheduler.schedules == {} and session.mutations[-1]["arguments"] == {"storyLineageId": LINEAGE, "clear": True}
    with pytest.raises(InvalidArgument, match=r"\[nonexistent-time\] That time does not exist on 8 March in New York. Pick another time."):
        staff.story_schedule_publish(principal(), lineageId=LINEAGE, expectedCurrentVersionId=newest, at="2026-03-08 02:30")


def test_schedule_list_prints_one_line_each_and_json(cli, capsys) -> None:
    session, _scheduler, _clock, newest = cli
    staff_for(session).story_schedule_publish(principal(), lineageId=LINEAGE, expectedCurrentVersionId=newest, at="2026-11-13 09:00")
    from papyrus_content.grammar.stories import _list_scheduled_lines

    staff = staff_for(session)
    listed = staff.story_list_scheduled(principal(), **{"from": "2026-11-13 00:00"})
    lines = [line.split("\t") for line in _list_scheduled_lines(listed, {})]
    assert lines[0][:3] == ["stories", "list-scheduled", LINEAGE] and lines[0][5] == "scheduled" and lines[-1][2] == "1 schedules" and lines[-1][-1] == f"publication time zone {ZONE}"
    assert staff.story_list_scheduled(principal(), storyLineageId=LINEAGE)["schedules"][0]["scheduledPublishAt"] == "2026-11-13T14:00:00Z"


def test_stories_show_carries_the_schedule(cli) -> None:
    session, _scheduler, _clock, newest = cli
    staff = staff_for(session)
    staff.story_schedule_publish(principal(), lineageId=LINEAGE, expectedCurrentVersionId=newest, at="2099-11-13 09:00")   # far in the future: show judges overdue by the real clock
    shown = staff._story_schedule(LINEAGE)
    assert shown["timeZone"] == ZONE and [(row["state"], row["scheduledPublishAt"]) for row in shown["schedule"]] == [("scheduled", "2099-11-13T14:00:00Z")]


def test_the_mcp_tools_are_the_table_and_call_the_same_operations(cli) -> None:
    from papyrus_content.story_signals_mcp import call_story_signal_tool

    session, scheduler, *_ = cli
    done = call_story_signal_tool("stories_schedule", {"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, session)
    assert done["scheduledPublishAt"] == "2026-11-13T14:00:00Z" and len(scheduler.schedules) == 1
    listed = call_story_signal_tool("stories_schedule_list", {"storyLineageId": LINEAGE}, session)
    assert listed["schedules"][0]["state"] == "scheduled"
    with pytest.raises(ValueError, match="nonexistent-time"):
        call_story_signal_tool("stories_schedule", {"storyLineageId": LINEAGE, "at": "2026-03-08 02:30"}, session)


# --- retire -------------------------------------------------------------------------------------------------------------------------------------------


def test_retiring_removes_the_schedule_before_anything_else(tmp_path: Path) -> None:
    from papyrus_content.story_operations import Caller as StoryCaller, Services, run_story_operation

    site = Site("feed", tmp_path)
    for item_id, slug in (("item-old", "old-article"), ("item-new", "merged")):
        add_item(site, item_id, slug)
        site.project_item(item_id)
    scheduler, clock = FakeScheduler(), Clock("2026-11-10T15:00:00Z")
    from papyrus_content.command_runner import _revision
    from papyrus_content.story_reporting import save_story_version

    newer = save_story_version(site.client, "item-old", front_matter_yaml="title: Old\n", body_markus="Newer.\n", actor="Alex", change_reason="edit", now="2026-11-09T12:00:00Z")
    service = service_for(site.client, scheduler, clock)
    service.schedule({"storyLineageId": "item-old", "at": "2026-11-13 09:00"}, Caller(actor="sam", person="sam-sub", groups=("editor",)))
    row = site.client.get_record("Item", newer["id"])
    answer = run_story_operation("retire", {"lineageId": "item-old", "expectedCurrentVersionId": row["id"], "expectedRevision": _revision(row), "redirectTo": "item-new"},
                                 site.client, StoryCaller("Sam via cli", None, "cli-session"), Services(schedule=lambda c: service, projector=lambda c: site.projector))
    assert answer["ok"] is True and answer["unscheduled"] and scheduler.schedules == {}
