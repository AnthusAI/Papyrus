"""Scheduled publishing (docs/scheduled-publishing.md): time zones, the schedule on a version, the claim at the scheduled time, and the operation table."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import pytest

from papyrus_content.publishing import PublishError, publish_item
from papyrus_content.story_schedule import (
    BLOCKED, BLOCKED_MESSAGE, OPERATIONS, OVERDUE, PUBLISHING, SCHEDULED, Caller, EventBridgeScheduler, ScheduleError, ScheduleService, local_view, resolve_instant,
    run_operation, schedule_name, scheduler_from_environment, utc_text,
)
from procedures.newsroom.tests.fake_client import FakeAuthoringClient
from procedures.newsroom.tests.schedule_support import LINEAGE, PREFIX, ZONE, Clock, FakeScheduler, item, new_story, service_for

SAM = Caller(actor="sam", person="sam-sub", groups=("editor",))


def refusal(call: Any) -> ScheduleError:
    with pytest.raises(ScheduleError) as caught:
        call()
    return caught.value


def instant(text: str) -> str:
    return utc_text(resolve_instant(text, ZONE))


# --- time zones ---------------------------------------------------------------------------------------------------------------------------------------


def test_a_local_time_is_read_in_the_publication_zone_and_stored_in_utc() -> None:
    assert instant("2026-11-13 09:00") == "2026-11-13T14:00:00Z"
    assert instant("2026-07-13T09:00") == "2026-07-13T13:00:00Z"   # daylight time


def test_a_time_with_an_offset_is_exact() -> None:
    assert instant("2026-11-13T09:00:00-05:00") == "2026-11-13T14:00:00Z"
    assert instant("2026-11-13T14:00:00Z") == "2026-11-13T14:00:00Z"


def test_a_time_in_the_spring_gap_does_not_exist() -> None:
    error = refusal(lambda: resolve_instant("2026-03-08 02:30", ZONE))
    assert error.code == "nonexistent-time"
    assert error.message == "That time does not exist on 8 March in New York. Pick another time."


def test_a_time_in_the_fall_overlap_asks_which() -> None:
    error = refusal(lambda: resolve_instant("2026-11-01 01:30", ZONE))
    assert error.code == "ambiguous-time"
    assert [choice["label"] for choice in error.details["choices"]] == ["01:30 EDT", "01:30 EST"]
    assert [choice["at"] for choice in error.details["choices"]] == ["2026-11-01T05:30:00Z", "2026-11-01T06:30:00Z"]
    assert "2026-11-01T01:30:00-04:00" in error.message
    assert instant("2026-11-01T01:30:00-04:00") == "2026-11-01T05:30:00Z"   # typing the offset answers it


def test_nonsense_is_refused_in_plain_words() -> None:
    assert refusal(lambda: resolve_instant("next tuesday", ZONE)).code == "bad-time"
    assert refusal(lambda: resolve_instant("2026-11-13 09:00", "Mars/Olympus")).code == "bad-time-zone"


def test_the_stored_instant_is_shown_in_the_publication_zone() -> None:
    assert local_view("2026-11-13T14:00:00Z", ZONE) == {"local": "2026-11-13T09:00:00-05:00", "label": "Fri 13 Nov 2026, 09:00 EST", "zone": ZONE}
    assert local_view("2026-11-13T14:00:00Z", None) == {}


# --- scheduling -----------------------------------------------------------------------------------------------------------------------------------------


def setup(*, versions: int = 1, first_published: str | None = None, zone: str | None = ZONE) -> tuple[FakeAuthoringClient, FakeScheduler, Clock, ScheduleService, str]:
    client, scheduler, clock = FakeAuthoringClient(), FakeScheduler(), Clock("2026-11-10T15:00:00Z")
    newest = new_story(client, versions=versions, first_published=first_published)
    return client, scheduler, clock, service_for(client, scheduler, clock, zone), newest


def test_scheduling_pins_the_newest_version_on_its_row_and_makes_one_timer() -> None:
    client, scheduler, _clock, service, newest = setup()
    result = service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    row = item(client, newest)
    assert (row["scheduleState"], row["scheduledPublishAt"], row["scheduledBy"], row["scheduledAt"]) == (SCHEDULED, "2026-11-13T14:00:00Z", "sam", "2026-11-10T15:00:00Z")
    assert row["scheduleName"] == schedule_name(PREFIX, newest) and scheduler.schedules == {row["scheduleName"]: {"itemId": newest, "scheduledPublishAt": "2026-11-13T14:00:00Z"}}
    assert result["label"] == "Fri 13 Nov 2026, 09:00 EST" and result["notes"] == ["Unrated: it will publish but will not be listed or announced until it is rated."]


def test_a_rated_story_gets_no_unrated_note() -> None:
    client, _scheduler, _clock, service, newest = setup()
    client.update_record("Item", {"id": newest, "starRating": 4})
    assert "notes" not in service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)


def test_scheduling_again_moves_the_one_timer() -> None:
    client, scheduler, _clock, service, newest = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 11:00"}, SAM)
    assert item(client, newest)["scheduledPublishAt"] == "2026-11-13T16:00:00Z"
    assert list(scheduler.schedules.values()) == [{"itemId": newest, "scheduledPublishAt": "2026-11-13T16:00:00Z"}]


def save_version(client: FakeAuthoringClient, text: str, when: str = "2026-11-11T12:00:00Z") -> str:
    from papyrus_content.story_reporting import save_story_version

    return save_story_version(client, LINEAGE, front_matter_yaml="title: Robots\n", body_markus=text, actor="Alex", change_reason="edit", now=when)["id"]


def test_a_save_moves_the_schedule_to_the_new_version_and_leaves_no_second_row() -> None:
    client, scheduler, _clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    name = item(client, first)["scheduleName"]
    second = save_version(client, "Newer.\n")
    moved = item(client, second)
    assert (moved["scheduleState"], moved["scheduledPublishAt"], moved["scheduledBy"], moved["scheduleName"]) == (SCHEDULED, "2026-11-13T14:00:00Z", "sam", name)
    assert not item(client, first).get("scheduleState") and not item(client, first).get("scheduledPublishAt")
    rows = service.listing({})["schedules"]
    assert [(entry["itemId"], entry["versionNumber"]) for entry in rows] == [(second, 2)]
    assert [(entry["itemId"], entry["versionNumber"]) for entry in service.listing({"storyLineageId": LINEAGE})["schedules"]] == [(second, 2)]
    assert scheduler.schedules == {name: {"itemId": first, "scheduledPublishAt": "2026-11-13T14:00:00Z"}}   # the one timer is untouched by a save


def test_two_saves_leave_one_schedule_on_the_newest_version() -> None:
    client, _scheduler, _clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    save_version(client, "Second.\n", "2026-11-11T12:00:00Z")
    third = save_version(client, "Third.\n", "2026-11-12T12:00:00Z")
    holders = [row["id"] for row in client.tables["Item"].values() if row.get("scheduleState")]
    assert holders == [third] and item(client, third)["scheduledPublishAt"] == "2026-11-13T14:00:00Z"
    assert [(entry["itemId"], entry["versionNumber"]) for entry in service.listing({})["schedules"]] == [(third, 3)]


def test_scheduling_again_after_a_save_moves_the_same_timer() -> None:
    client, scheduler, _clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    second = save_version(client, "Newer.\n")
    result = service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-14 09:00"}, SAM)
    assert result["replaced"] == [] and item(client, second)["scheduledPublishAt"] == "2026-11-14T14:00:00Z"
    assert list(scheduler.schedules.values()) == [{"itemId": second, "scheduledPublishAt": "2026-11-14T14:00:00Z"}] and scheduler.deleted == []


def test_a_schedule_that_sits_on_an_older_version_is_replaced_when_the_story_is_scheduled_again() -> None:
    """A schedule made before it followed saves: the row sits on version 1 while version 2 is the newest."""
    client, scheduler, _clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    row = dict(item(client, first))
    second = save_version(client, "Newer.\n")
    client.update_record("Item", {"id": second, "scheduleState": None, "scheduledPublishAt": None, "scheduledBy": None, "scheduledAt": None, "scheduleName": None})
    client.update_record("Item", {"id": first, **{name: row[name] for name in ("scheduleState", "scheduledPublishAt", "scheduledBy", "scheduledAt", "scheduleName")}})
    result = service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-14 09:00"}, SAM)
    assert result["replaced"] == [first] and not item(client, first).get("scheduleState") and item(client, second)["scheduleState"] == SCHEDULED
    assert list(scheduler.schedules.values()) == [{"itemId": second, "scheduledPublishAt": "2026-11-14T14:00:00Z"}]


def test_the_version_id_only_checks_that_the_caller_read_the_newest_version() -> None:
    client, _scheduler, _clock, service, first = setup()
    second = save_version(client, "Newer.\n")
    error = refusal(lambda: service.schedule({"itemId": first, "at": "2026-11-13 09:00"}, SAM))
    assert error.code == "not-newest" and "Read version 2" in error.message
    service.schedule({"itemId": second, "at": "2026-11-13 09:00"}, SAM)
    save_version(client, "Third.\n", "2026-11-12T12:00:00Z")   # a save after scheduling pins nothing: the schedule stays
    assert [row["id"] for row in client.tables["Item"].values() if row.get("scheduleState")] == ["item-articles-robots-v3"]


def test_a_time_that_has_passed_is_refused() -> None:
    _client, scheduler, _clock, service, _newest = setup()
    assert refusal(lambda: service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-09 09:00"}, SAM)).message == "That time has passed."
    assert scheduler.schedules == {}


def test_a_refused_time_writes_nothing() -> None:
    client, scheduler, _clock, service, _newest = setup()
    refusal(lambda: service.schedule({"storyLineageId": LINEAGE, "at": "2026-03-08 02:30"}, SAM))
    assert not [call for call in client.write_calls() if call[0] != "create" and call[1] == "Item" and call[2] != LINEAGE] and scheduler.schedules == {}


def test_only_people_who_may_publish_may_schedule() -> None:
    _client, scheduler, _clock, service, _newest = setup()
    lee = Caller(actor="lee", person="lee-sub", groups=("reader",))
    assert refusal(lambda: service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, lee)).message == "You can't publish on this site, so you can't schedule."
    assert scheduler.schedules == {}


def test_a_site_without_a_publication_zone_says_scheduling_is_off() -> None:
    _client, _scheduler, _clock, service, _newest = setup(zone=None)
    assert refusal(lambda: service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)).code == "scheduling-off"


def test_a_story_without_a_type_or_a_non_story_cannot_be_scheduled() -> None:
    client, _scheduler, _clock, service, newest = setup()
    client.update_record("Item", {"id": newest, "type": "untyped"})
    assert refusal(lambda: service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)).code == "type-required"
    client.update_record("Item", {"id": newest, "type": "wiki_page"})
    assert refusal(lambda: service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)).code == "not-a-story"


def test_a_dry_run_checks_and_writes_nothing() -> None:
    client, scheduler, _clock, service, newest = setup()
    result = service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00", "dryRun": True}, SAM)
    assert result["scheduled"] is False and not item(client, newest).get("scheduleState") and scheduler.schedules == {}


def test_a_site_that_needs_approval_to_publish_asks_before_scheduling() -> None:
    from papyrus_content.publish_gate import REQUIRED, set_publish_approval

    client, scheduler, _clock, service, _newest = setup()
    set_publish_approval(client, REQUIRED, by="admin")
    cli = Caller(actor="agent", person=None, groups=None)
    assert refusal(lambda: service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, cli)).code == "approval-required"
    assert scheduler.schedules == {}
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)   # a signed-in person's schedule is their approval
    assert len(scheduler.schedules) == 1


def test_clearing_removes_the_timer_and_the_fields() -> None:
    client, scheduler, _clock, service, newest = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    result = service.schedule({"storyLineageId": LINEAGE, "clear": True}, SAM)
    assert result["itemIds"] == [newest] and scheduler.schedules == {} and not any(item(client, newest).get(name) for name in ("scheduleState", "scheduledPublishAt", "scheduleName"))
    assert refusal(lambda: service.schedule({"storyLineageId": LINEAGE, "clear": True}, SAM)).code == "not-scheduled"


def test_exactly_one_of_at_and_clear() -> None:
    _client, _scheduler, _clock, service, _newest = setup()
    assert refusal(lambda: service.schedule({"storyLineageId": LINEAGE}, SAM)).code == "one-of"
    assert refusal(lambda: service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00", "clear": True}, SAM)).code == "one-of"


# --- the run at the scheduled time ------------------------------------------------------------------------------------------------------------------------


def run_at(client: FakeAuthoringClient, service: ScheduleService, newest: str, at: str, published: list[str]) -> dict[str, Any]:
    def publish(row: dict[str, Any]) -> dict[str, Any]:
        published.append(row["id"])
        publish_item(client, row["id"], actor=f"scheduled by {row['scheduledBy']}", approved_by=row["scheduledBy"], now=service.now().strftime("%Y-%m-%dT%H:%M:%SZ"))
        return {"ok": True}

    return service.run_scheduled_publish(newest, at, publish)


def test_the_scheduled_run_publishes_the_version_once_and_ends_the_schedule() -> None:
    client, scheduler, clock, service, newest = setup(first_published="2026-11-04T15:02:00Z", versions=2)
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-14 08:00"}, SAM)
    clock.set("2026-11-14T13:00:01Z")
    published: list[str] = []
    result = run_at(client, service, newest, "2026-11-14T13:00:00Z", published)
    assert result["published"] is True and published == [newest]
    row = item(client, newest)
    assert row["status"] == "published" and row["versionPublishedAt"] == "2026-11-14T13:00:01Z" and row["versionPublishedBy"] == "scheduled by sam"
    assert row["publishedAt"] == "2026-11-04T15:02:00Z"   # the first publication stays
    assert not row.get("scheduleState") and scheduler.schedules == {}


def test_a_second_run_of_the_same_schedule_changes_nothing() -> None:
    client, _scheduler, clock, service, newest = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    clock.set("2026-11-13T14:00:01Z")
    published: list[str] = []
    assert run_at(client, service, newest, "2026-11-13T14:00:00Z", published)["published"] is True
    writes = len(client.write_calls())
    second = run_at(client, service, newest, "2026-11-13T14:00:00Z", published)
    assert second["published"] is False and published == [newest] and len(client.write_calls()) == writes


def test_two_runs_at_the_same_moment_publish_once() -> None:
    """The second run reads the row while it is still scheduled, then loses the conditional claim."""
    client, _scheduler, clock, service, newest = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    clock.set("2026-11-13T14:00:01Z")
    published: list[str] = []
    real_list, rival = client.list_by_index, {"done": False}

    def racing_list(index_name: str, key_value: str, **kwargs: Any):
        rows = real_list(index_name, key_value, **kwargs)
        if index_name == "itemScheduleByLineage" and not rival["done"]:
            rival["done"] = True   # the rival run claims the row right after this run read it as scheduled
            assert client.update_record_if("Item", {"id": newest, "scheduleState": PUBLISHING}, {"scheduleState": {"eq": SCHEDULED}})
        return rows

    client.list_by_index = racing_list   # type: ignore[method-assign]
    result = run_at(client, service, newest, "2026-11-13T14:00:00Z", published)
    assert result["published"] is False and published == [] and item(client, newest)["scheduleState"] == PUBLISHING


def test_a_run_for_an_old_time_does_not_publish_after_the_time_was_changed() -> None:
    client, _scheduler, clock, service, newest = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 11:00"}, SAM)
    clock.set("2026-11-13T14:05:00Z")
    published: list[str] = []
    result = run_at(client, service, newest, "2026-11-13T14:00:00Z", published)
    assert result["published"] is False and published == []
    row = item(client, newest)
    assert row["scheduleState"] == SCHEDULED and row["scheduledPublishAt"] == "2026-11-13T16:00:00Z"


def refused_by_the_gate(message: str):
    """The checklist gate as ``publish_item`` meets it: the steps a rewrite left open."""
    from papyrus_content.story_checklist import ChecklistError

    def refuse(_client: Any, _item: dict[str, Any]) -> list[dict[str, str]]:
        raise ChecklistError(message, open_steps=[{"key": "copy_edit", "label": "Copy edit"}, {"key": "review_people", "label": "Review by a person"}])

    return refuse


def test_a_tweak_saved_after_scheduling_is_what_publishes_at_the_time() -> None:
    client, scheduler, clock, service, first = setup(first_published="2026-11-04T15:02:00Z")
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    tweak = save_version(client, "Robots arrived. Fixed a typo.\n", "2026-11-12T12:00:00Z")
    clock.set("2026-11-13T14:00:01Z")
    published: list[str] = []
    result = run_at(client, service, first, "2026-11-13T14:00:00Z", published)   # the event still names the version the schedule was made on
    assert result["published"] is True and published == [tweak] and result["itemId"] == tweak
    row = item(client, tweak)
    assert row["status"] == "published" and row["versionPublishedBy"] == "scheduled by sam" and row["bodyMarkus"] == "Robots arrived. Fixed a typo.\n"
    assert not [other for other in client.tables["Item"].values() if other.get("scheduleState")] and service.listing({})["schedules"] == []


def test_a_run_given_an_old_versions_id_resolves_to_the_current_version() -> None:
    """The case of a schedule made before this rule: the row and the pending event both name version 1 and version 2 was saved since."""
    client, _scheduler, clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    row = {name: item(client, first)[name] for name in ("scheduleState", "scheduledPublishAt", "scheduledBy", "scheduledAt", "scheduleName")}
    second = save_version(client, "Newer.\n")
    client.update_record("Item", {"id": second, "scheduleState": None, "scheduledPublishAt": None, "scheduledBy": None, "scheduledAt": None, "scheduleName": None})
    client.update_record("Item", {"id": first, **row})
    clock.set("2026-11-13T14:00:01Z")
    published: list[str] = []
    result = run_at(client, service, first, "2026-11-13T14:00:00Z", published)
    assert result["published"] is True and published == [second]
    assert item(client, second)["status"] == "published" and not item(client, first).get("scheduleState")


def test_a_rewrite_that_leaves_steps_open_blocks_the_schedule_and_names_the_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _scheduler, clock, service, first = setup(first_published="2026-11-04T15:02:00Z")
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    rewrite = save_version(client, "Everything changed.\n", "2026-11-12T12:00:00Z")
    monkeypatch.setattr("papyrus_content.story_checklist.require_checklist_closed", refused_by_the_gate("Copy edit (copy_edit); Review by a person (review_people)."))
    clock.set("2026-11-13T14:00:01Z")
    result = run_at(client, service, first, "2026-11-13T14:00:00Z", [])
    assert result["blocked"] is True and result["published"] is False and result["code"] == "checklist-open"
    assert item(client, rewrite)["scheduleState"] == BLOCKED and item(client, rewrite).get("status") != "published"
    requests = list(client.tables["ReviewRequest"].values())
    assert len(requests) == 1 and requests[0]["id"].startswith("rr-schedule-blocked-")
    assert "copy_edit" in requests[0]["ask"] and "review_people" in requests[0]["ask"] and "version 2" in requests[0]["ask"]
    entry = service.listing({})["schedules"][0]
    assert entry["state"] == BLOCKED and entry["message"] == BLOCKED_MESSAGE and entry["versionNumber"] == 2
    run_at(client, service, first, "2026-11-13T14:00:00Z", [])   # a duplicate event neither publishes nor raises a second request
    assert len(client.tables["ReviewRequest"]) == 1


def test_a_blocked_schedule_follows_the_next_save_and_stays_blocked() -> None:
    client, _scheduler, _clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    client.update_record("Item", {"id": first, "scheduleState": BLOCKED})
    second = save_version(client, "Fixed.\n")
    assert item(client, second)["scheduleState"] == BLOCKED and not item(client, first).get("scheduleState")


def test_a_story_published_by_hand_before_the_time_is_not_published_again() -> None:
    client, scheduler, clock, service, first = setup(first_published="2026-11-04T15:02:00Z")
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    tweak = save_version(client, "Tweaked.\n")
    publish_item(client, tweak, actor="Pat", approved_by="pat", now="2026-11-12T09:00:00Z")
    service.clear_through(LINEAGE, 2)   # what content-actions does at the end of a publish
    clock.set("2026-11-13T14:00:01Z")
    published: list[str] = []
    result = run_at(client, service, first, "2026-11-13T14:00:00Z", published)
    assert result["published"] is False and published == [] and "no schedule" in result["reason"]
    assert item(client, tweak)["versionPublishedAt"] == "2026-11-12T09:00:00Z"


def test_a_save_while_a_run_holds_the_claim_does_not_move_the_schedule() -> None:
    client, _scheduler, _clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    assert client.update_record_if("Item", {"id": first, "scheduleState": PUBLISHING}, {"scheduleState": {"eq": SCHEDULED}})
    second = save_version(client, "Saved during the run.\n")
    assert item(client, first)["scheduleState"] == PUBLISHING and not item(client, second).get("scheduleState")


def test_a_run_that_claims_between_a_saves_read_and_its_move_leaves_one_schedule() -> None:
    """The save read the row as scheduled, the run claimed it, then the save tried to move it: the copy comes off the new version again."""
    from papyrus_content.story_schedule import carry_forward

    client, _scheduler, _clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    second = save_version(client, "Newer.\n")   # the schedule moved to version 2
    real_update_if = client.update_record_if

    def claimed_first(model_name: str, payload: dict[str, Any], condition: dict[str, Any]) -> bool:
        client.update_record_if = real_update_if   # type: ignore[method-assign]
        assert real_update_if("Item", {"id": second, "scheduleState": PUBLISHING}, {"scheduleState": {"eq": SCHEDULED}})   # the run claims it now
        return real_update_if(model_name, payload, condition)

    client.update_record_if = claimed_first   # type: ignore[method-assign]
    third = save_version(client, "Third.\n", "2026-11-12T12:00:00Z")
    assert item(client, second)["scheduleState"] == PUBLISHING and not item(client, third).get("scheduleState")


def test_a_failed_move_never_fails_the_save_and_the_run_still_finds_the_schedule() -> None:
    client, _scheduler, clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    real = client.update_record

    def failing(model_name: str, payload: dict[str, Any]) -> None:
        if payload.get("scheduleState") == SCHEDULED:
            raise RuntimeError("the table is busy")
        real(model_name, payload)

    client.update_record = failing   # type: ignore[method-assign]
    second = save_version(client, "Newer.\n")
    client.update_record = real   # type: ignore[method-assign]
    assert item(client, first)["scheduleState"] == SCHEDULED and not item(client, second).get("scheduleState")
    clock.set("2026-11-13T14:00:01Z")
    published: list[str] = []
    assert run_at(client, service, first, "2026-11-13T14:00:00Z", published)["published"] is True and published == [second]


def test_the_run_reads_the_schedule_fields_the_plain_item_read_leaves_out() -> None:
    """The case of 2026-12-15: ``get_record("Item")`` returns no ``scheduleState``, so a run that read the row that way found nothing scheduled and published nothing."""
    client, _scheduler, clock, service, newest = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    assert "scheduleState" not in client.get_record("Item", newest)
    clock.set("2026-11-13T14:00:02Z")
    published: list[str] = []
    result = run_at(client, service, newest, "2026-11-13T14:00:00Z", published)
    assert result["published"] is True and published == [newest]


def test_a_run_that_skips_an_overdue_schedule_logs_why_and_tells_the_editors(caplog: pytest.LogCaptureFixture) -> None:
    client, _scheduler, clock, service, newest = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    clock.set("2026-11-13T14:00:02Z")
    with caplog.at_level("WARNING"):
        result = run_at(client, service, newest, "2026-11-13T14:00:00.000Z", [])
    assert result["published"] is False and "scheduled for 2026-11-13T14:00:00Z, not for 2026-11-13T14:00:00.000Z" in result["reason"]
    logged = [json.loads(record.getMessage()) for record in caplog.records if "papyrus_scheduled_publish_skipped" in record.getMessage()]
    assert len(logged) == 1 and logged[0]["overdue"] is True and logged[0]["itemId"] == newest and logged[0]["reason"] in result["reason"]
    requests = list(client.tables["ReviewRequest"].values())
    assert len(requests) == 1 and requests[0]["id"].startswith("rr-schedule-overdue-") and "has not gone live" in requests[0]["ask"]
    run_at(client, service, newest, "2026-11-13T14:00:00.000Z", [])   # a retry raises the same request, not another
    assert len(client.tables["ReviewRequest"]) == 1


def test_a_run_for_a_row_that_is_not_overdue_logs_but_does_not_bother_the_editors(caplog: pytest.LogCaptureFixture) -> None:
    client, _scheduler, clock, service, newest = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    clock.set("2026-11-13T13:00:00Z")
    with caplog.at_level("WARNING"):
        result = run_at(client, service, newest, "2026-11-12T14:00:00Z", [])
    assert result["published"] is False and "papyrus_scheduled_publish_skipped" in caplog.text and not client.tables.get("ReviewRequest")


def test_a_publish_that_fails_hands_the_schedule_back_and_shows_it_overdue() -> None:
    client, _scheduler, clock, service, newest = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    clock.set("2026-11-13T14:00:01Z")

    def refuse(row: dict[str, Any]) -> None:
        raise RuntimeError("the render function timed out")   # not a refusal of the publish gate: nothing was published and a retry may

    with pytest.raises(RuntimeError):
        service.run_scheduled_publish(newest, "2026-11-13T14:00:00Z", refuse)
    assert item(client, newest)["scheduleState"] == SCHEDULED   # the retry can claim it again
    assert service.listing({})["schedules"][0]["state"] == OVERDUE


def test_clearing_through_a_published_version_removes_older_schedules_only() -> None:
    client, scheduler, _clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    assert service.clear_through(LINEAGE, 1) == [first] and scheduler.schedules == {}
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    assert service.clear_through(LINEAGE, 0) == [] and len(scheduler.schedules) == 1
    assert service.clear_through(LINEAGE) == [first]


# --- listing -------------------------------------------------------------------------------------------------------------------------------------------


def test_the_listing_reads_the_index_by_state_and_range_and_marks_overdue() -> None:
    client, _scheduler, clock, service, newest = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    listing = service.listing({"from": "2026-11-13 00:00", "to": "2026-11-13 23:59"})
    assert [entry["state"] for entry in listing["schedules"]] == [SCHEDULED] and listing["schedules"][0]["label"] == "Fri 13 Nov 2026, 09:00 EST" and listing["timeZone"] == ZONE
    window = ("2026-11-13T05:00:00Z", "2026-11-14T04:59:00Z")
    assert [call for call in client.calls if call[0] == "list_schedule"] == [("list_schedule", state, window) for state in (SCHEDULED, PUBLISHING, BLOCKED)]   # one index query per state, never a table read
    assert not [call for call in client.calls if call[0] == "list" and call[1] == "Item"]
    assert service.listing({"from": "2026-11-14 00:00"})["schedules"] == []
    clock.set("2026-11-13T15:00:00Z")
    assert [entry["state"] for entry in service.listing({})["schedules"]] == [OVERDUE]
    assert service.listing({"states": [SCHEDULED]})["schedules"] == [] and len(service.listing({"states": [OVERDUE]})["schedules"]) == 1
    assert [entry["itemId"] for entry in service.listing({"storyLineageId": LINEAGE})["schedules"]] == [newest]
    assert refusal(lambda: service.listing({"from": "2026-11-14 00:00", "to": "2026-11-13 00:00"})).code == "bad-range"


# --- the operation table -------------------------------------------------------------------------------------------------------------------------------------


def test_the_operation_table_has_one_command_per_operation() -> None:
    assert {name: operation.cli for name, operation in OPERATIONS.items()} == {"schedule": "schedule", "schedule_settings": "", "schedule_suggest": "schedule-suggest", "schedule_list": "schedule-list"}


def test_the_table_refuses_unknown_inputs_and_unknown_operations() -> None:
    _client, _scheduler, _clock, service, _newest = setup()
    unknown = run_operation("schedule", {"storyLineageId": LINEAGE, "at": "2026-11-13 09:00", "when": "now"}, service, SAM)
    assert unknown["ok"] is False and unknown["errors"][0]["code"] == "bad-input"
    assert run_operation("explode", {}, service, SAM)["errors"][0]["code"] == "unknown-operation"
    assert run_operation("schedule", {"storyLineageId": LINEAGE, "clear": "yes"}, service, SAM)["errors"][0]["code"] == "bad-input"


def test_a_refusal_is_a_plain_response_carrying_the_choices() -> None:
    _client, _scheduler, _clock, service, _newest = setup()
    response = run_operation("schedule", {"storyLineageId": LINEAGE, "at": "2026-11-01 01:30"}, service, SAM)
    assert response["ok"] is False and response["errors"][0]["code"] == "ambiguous-time" and len(response["errors"][0]["choices"]) == 2


# --- the Scheduler call -----------------------------------------------------------------------------------------------------------------------------------


class FakeSchedulerApi:
    class exceptions:  # noqa: N801
        ConflictException = type("ConflictException", (Exception,), {})
        ResourceNotFoundException = type("ResourceNotFoundException", (Exception,), {})

    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []
        self.updated: list[dict[str, Any]] = []
        self.deleted: list[str] = []
        self.conflict = False
        self.missing = False

    def create_schedule(self, **parameters: Any) -> None:
        if self.conflict:
            raise self.exceptions.ConflictException()
        self.created.append(parameters)

    def update_schedule(self, **parameters: Any) -> None:
        self.updated.append(parameters)

    def delete_schedule(self, Name: str) -> None:  # noqa: N803
        if self.missing:
            raise self.exceptions.ResourceNotFoundException()
        self.deleted.append(Name)


def test_the_schedule_is_a_one_off_utc_timer_with_a_dead_letter_queue() -> None:
    api = FakeSchedulerApi()
    scheduler = EventBridgeScheduler(function_arn="arn:aws:lambda:us-east-1:1:function:f", role_arn="arn:aws:iam::1:role/r", dead_letter_arn="arn:aws:sqs:us-east-1:1:dlq", name_prefix=PREFIX, client=api)
    name = scheduler.name_for("item-articles-robots-v2")
    scheduler.upsert(name, "item-articles-robots-v2", "2026-11-13T14:00:00Z")
    parameters = api.created[0]
    assert name.startswith(PREFIX) and len(name) <= 64 and parameters["Name"] == name
    assert parameters["ScheduleExpression"] == "at(2026-11-13T14:00:00)" and parameters["ScheduleExpressionTimezone"] == "UTC"
    assert parameters["FlexibleTimeWindow"] == {"Mode": "OFF"} and parameters["ActionAfterCompletion"] == "DELETE"
    assert parameters["Target"]["DeadLetterConfig"] == {"Arn": "arn:aws:sqs:us-east-1:1:dlq"} and parameters["Target"]["RoleArn"] == "arn:aws:iam::1:role/r"
    assert json.loads(parameters["Target"]["Input"]) == {"projectionTask": {"task": "publish-scheduled", "itemId": "item-articles-robots-v2", "scheduledPublishAt": "2026-11-13T14:00:00Z"}}
    api.conflict = True
    scheduler.upsert(name, "item-articles-robots-v2", "2026-11-13T16:00:00Z")
    assert api.updated[0]["ScheduleExpression"] == "at(2026-11-13T16:00:00)"
    scheduler.delete(name)
    api.missing = True
    scheduler.delete(name)   # a schedule the service already deleted after it ran is not an error


def test_names_differ_for_versions_that_share_a_long_prefix() -> None:
    assert schedule_name(PREFIX, "item-articles-robots-v2") != schedule_name(PREFIX, "item-articles-robots-v3")


def test_the_environment_wires_the_scheduler_or_says_what_is_missing() -> None:
    assert scheduler_from_environment({}) is None
    with pytest.raises(ScheduleError) as caught:
        scheduler_from_environment({"PAPYRUS_PUBLICATION_TIME_ZONE": ZONE})
    assert caught.value.code == "scheduling-misconfigured" and "PAPYRUS_SCHEDULER_ROLE_ARN" in caught.value.message
    wired = scheduler_from_environment({"PAPYRUS_PUBLICATION_TIME_ZONE": ZONE, "PAPYRUS_SCHEDULER_ROLE_ARN": "r", "PAPYRUS_SCHEDULER_DEAD_LETTER_ARN": "d", "PAPYRUS_SCHEDULE_NAME_PREFIX": PREFIX},
                                       invoked_function_arn="arn:aws:lambda:us-east-1:1:function:f")
    assert wired is not None and wired.function_arn.endswith(":function:f")


# --- the data API client ---------------------------------------------------------------------------------------------------------------------------------


def api_client(answers: list[Any]):
    from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient

    client = PapyrusGraphQLAuthoringClient(endpoint="https://example.appsync-api.us-east-1.amazonaws.com/graphql", tenant_id=None, site_tenant=False)
    client.sent = []   # type: ignore[attr-defined]

    def graphql(query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        client.sent.append((query, variables))   # type: ignore[attr-defined]
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client.graphql = graphql   # type: ignore[method-assign]
    return client


def test_the_conditional_update_is_one_conditional_write_and_a_lost_condition_is_an_answer() -> None:
    client = api_client([{"updateItem": {"id": "a"}}, RuntimeError("DynamoDB:ConditionalCheckFailedException: The conditional request failed"), RuntimeError("timed out")])
    condition = {"scheduleState": {"eq": "scheduled"}}
    assert client.update_record_if("Item", {"id": "a", "scheduleState": "publishing"}, condition) is True
    query, variables = client.sent[0]
    assert "$condition: ModelItemConditionInput" in query and "updateItem(input: $input, condition: $condition)" in query and variables["condition"] == condition
    assert client.update_record_if("Item", {"id": "a", "scheduleState": "publishing"}, condition) is False
    with pytest.raises(RuntimeError, match="timed out"):
        client.update_record_if("Item", {"id": "a", "scheduleState": "publishing"}, condition)


def test_the_listing_query_is_a_range_on_the_schedule_index_and_follows_pages() -> None:
    page = lambda ids, token: {"listItemsByScheduleStateAndScheduledPublishAt": {"items": [{"id": i, "tenantId": None} for i in ids], "nextToken": token}}  # noqa: E731
    client = api_client([page(["a"], "t1"), page(["b"], None)])
    assert [row["id"] for row in client.list_schedule("scheduled", "2026-11-13T05:00:00Z", "2026-11-14T04:59:00Z")] == ["a", "b"]
    query, variables = client.sent[0]
    assert "listItemsByScheduleStateAndScheduledPublishAt(scheduleState: $state, scheduledPublishAt: {between: $range}" in query and "scheduleName" in query
    assert variables["range"] == ["2026-11-13T05:00:00Z", "2026-11-14T04:59:00Z"] and client.sent[1][1]["nextToken"] == "t1"
    open_ended = api_client([page([], None)])
    open_ended.list_schedule("blocked", None, None)
    assert "scheduledPublishAt:" not in open_ended.sent[0][0]


def test_the_saved_record_itself_carries_no_schedule_fields_the_move_writes_them() -> None:
    from papyrus_content.story_schedule import SCHEDULE_FIELDS

    client, _scheduler, _clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    from papyrus_content.story_reporting import save_story_version

    second = save_story_version(client, LINEAGE, front_matter_yaml="title: Robots\n", body_markus="Newer.\n", actor="Alex", change_reason="edit", now="2026-11-11T12:00:00Z")
    assert not [name for name in SCHEDULE_FIELDS if second.get(name)]   # the returned record is the version as created
    assert item(client, second["id"])["scheduleState"] == SCHEDULED and not item(client, first).get("scheduleState")


def test_a_site_that_requires_a_rating_says_so_instead_of_promising_a_publish() -> None:
    from unittest import mock

    _client, _scheduler, _clock, service, _newest = setup()
    with mock.patch("papyrus_content.story_rating.read_required", return_value=True):
        notes = service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)["notes"]
    assert len(notes) == 1 and "requires a rating" in notes[0] and "overdue" in notes[0]


def test_every_schedule_write_stamps_updated_at_so_the_board_refreshes() -> None:
    client, _scheduler, clock, service, newest = setup()
    client.update_record("Item", {"id": newest, "updatedAt": "2026-11-01T00:00:00Z"})
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    assert item(client, newest)["updatedAt"] == "2026-11-10T15:00:00Z"
    clock.set("2026-11-10T16:00:00Z")
    service.schedule({"storyLineageId": LINEAGE, "clear": True}, SAM)
    assert item(client, newest)["updatedAt"] == "2026-11-10T16:00:00Z"
    clock.set("2026-11-10T17:00:00Z")
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    clock.set("2026-11-13T14:00:01Z")
    run_at(client, service, newest, "2026-11-13T14:00:00Z", [])
    assert item(client, newest)["updatedAt"] >= "2026-11-13T14:00:01Z"


def test_one_story_read_shows_the_newest_version_even_for_a_schedule_made_before_saves_moved_it() -> None:
    client, _scheduler, _clock, service, first = setup()
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    row = {name: item(client, first)[name] for name in ("scheduleState", "scheduledPublishAt", "scheduledBy", "scheduledAt", "scheduleName")}
    second = save_version(client, "Newer.\n")
    client.update_record("Item", {"id": second, "scheduleState": None, "scheduledPublishAt": None, "scheduledBy": None, "scheduledAt": None, "scheduleName": None})
    client.update_record("Item", {"id": first, **row})
    entry = service.listing({"storyLineageId": LINEAGE})["schedules"][0]
    assert (entry["itemId"], entry["versionNumber"], entry["state"]) == (second, 2, "scheduled") and "newerVersionExists" not in entry


def test_the_save_answer_says_so_when_the_scheduled_version_would_not_publish(monkeypatch: pytest.MonkeyPatch) -> None:
    from papyrus_content.story_schedule import save_note

    client, _scheduler, _clock, service, first = setup()
    assert save_note(client, item(client, first)) is None   # not scheduled
    service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)
    second = save_version(client, "Rewritten.\n")
    assert save_note(client, item(client, second), {"PAPYRUS_PUBLICATION_TIME_ZONE": ZONE}) is None   # it would publish
    monkeypatch.setattr("papyrus_content.story_checklist.require_checklist_closed", refused_by_the_gate("Copy edit (copy_edit)."))
    note = save_note(client, item(client, second), {"PAPYRUS_PUBLICATION_TIME_ZONE": ZONE})
    assert note is not None and "Fri 13 Nov 2026, 09:00 EST" in note and "Copy edit (copy_edit)." in note and "blocked" in note


def test_scheduling_a_story_the_gate_would_refuse_says_so_at_once_in_the_gates_words(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _scheduler, _clock, service, newest = setup()
    client.update_record("Item", {"id": newest, "starRating": 4})
    monkeypatch.setattr("papyrus_content.story_checklist.require_checklist_closed", refused_by_the_gate("Fact check (fact_check): the text has changed since."))
    notes = service.schedule({"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, SAM)["notes"]
    assert len(notes) == 1 and notes[0].startswith("This version would not publish now: ") and "Fact check (fact_check)" in notes[0]


def test_the_publication_zone_comes_with_every_answer_and_from_the_settings_read() -> None:
    _client, _scheduler, _clock, service, _newest = setup()
    assert run_operation("schedule_settings", {}, service, SAM) == {"ok": True, "enabled": True, "timeZone": ZONE, "now": "2026-11-10T15:00:00Z"}
    assert run_operation("schedule", {"storyLineageId": LINEAGE, "at": "2026-11-13 09:00"}, service, SAM)["timeZone"] == ZONE
    assert run_operation("schedule_list", {}, service, SAM)["timeZone"] == ZONE
    assert run_operation("schedule", {"storyLineageId": LINEAGE, "clear": True}, service, SAM)["timeZone"] == ZONE
    _c, _s, _k, off, _n = setup(zone=None)
    assert run_operation("schedule_settings", {}, off, SAM)["enabled"] is False
