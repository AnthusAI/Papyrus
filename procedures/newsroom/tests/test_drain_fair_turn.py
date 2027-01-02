"""A fair turn for an interactive page update while the post-deploy drain runs (PPY-bd5987).

The drain held the projection lease for a whole invocation and asked for a fresh drain the moment it let go, so a single-page update that polled for the
lease never found it free. Now the update stands in line (a waiting marker beside the lease), the drain lets go between builds and takes the lease back
only after the waiting task has had its turn. The lock table is moto's DynamoDB; the builds are recorders; time is a fake clock."""

from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, str(Path(__file__).resolve().parent))

from papyrus_content.projection.lease import ProjectionLease, ProjectionLeaseHeld  # noqa: E402
from procedures.newsroom.tests.test_publish_jobs import handler  # noqa: E402

TABLE, KEY = "papyrus-projection-locks", "site-bucket"


class World:
    """A lock table, a clock whose sleeping lets the other side run, and a lease for each side."""

    def __init__(self) -> None:
        self.now = 1_000_000.0
        self.on_sleep = None
        self.table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
            TableName=TABLE, KeySchema=[{"AttributeName": "publication", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "publication", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST",
        )

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        if self.on_sleep:
            self.on_sleep()

    def lease(self, owner: str, **options) -> ProjectionLease:
        return ProjectionLease(self.table, KEY, table_name=TABLE, owner=owner, clock=lambda: self.now, sleep=self.sleep, jitter=lambda: 1.0, **options)

    def owner(self) -> str | None:
        item = self.table.get_item(Key={"publication": KEY}).get("Item")
        return item["owner"] if item else None

    def marker(self) -> bool:
        return "Item" in self.table.get_item(Key={"publication": KEY + "#interactive-waiting"})


@pytest.fixture
def world(monkeypatch):
    for name, value in (("AWS_DEFAULT_REGION", "us-east-1"), ("AWS_ACCESS_KEY_ID", "test"), ("AWS_SECRET_ACCESS_KEY", "test")):
        monkeypatch.setenv(name, value)
    with mock_aws():
        yield World()


def test_an_interactive_task_that_finds_the_lease_held_leaves_a_marker_and_clears_it_when_it_has_the_lease(world):
    drain = world.lease("drain")
    drain.acquire()
    update = world.lease("update", interactive=True, wait_seconds=25)
    seen = []

    def drain_lets_go():
        seen.append(world.marker())
        drain.release()

    world.on_sleep = drain_lets_go
    update.acquire()
    assert seen == [True] and world.owner() == "update" and not world.marker()


def test_a_waiting_interactive_task_that_gives_up_leaves_no_marker(world):
    world.lease("drain").acquire()
    with pytest.raises(ProjectionLeaseHeld):
        world.lease("update", interactive=True, wait_seconds=5).acquire()
    assert not world.marker()


def test_a_background_lease_defers_for_a_standing_marker_then_goes_on_when_it_expires(world):
    world.lease("update", interactive=True, wait_seconds=3)._mark_waiting(world.now)
    other = world.lease("other", wait_seconds=20)
    other.acquire()
    assert world.owner() == "other" and world.now > 1_000_003   # it waited for the marker's own wait to run out, not for ever


def test_a_background_lease_does_not_defer_to_a_marker_when_a_story_has_waited_too_long(world):
    world.lease("update", interactive=True, wait_seconds=60)._mark_waiting(world.now)
    story_build = world.lease("story", wait_seconds=20)
    story_build.outranks_waiting_marker = lambda: True
    story_build.acquire()
    assert world.owner() == "story" and world.now == 1_000_000.0   # it took the free lease at once, with the marker standing


def test_a_drain_does_not_yield_to_a_waiting_refresh_while_a_story_has_waited_too_long(world):
    drain = world.lease("drain")
    drain.acquire()
    world.lease("update", interactive=True, wait_seconds=25)._mark_waiting(world.now)
    drain.outranks_waiting_marker = lambda: True
    assert drain.yield_to_interactive() is False and world.owner() == "drain"


def test_the_oldest_queued_story_is_what_decides_a_story_has_waited_too_long():
    import time as real_time

    asked = {"story-1": real_time.time() - 400, "story-2": real_time.time() - 10}
    jobs = SimpleNamespace(queued_items=lambda: {"story-1", "story-2", "__item-pages__", "__task__abc"}, requested_at=lambda items: {item: asked[item] for item in items})
    assert handler.oldest_story_wait_seconds(jobs) >= 400
    assert handler.oldest_story_wait_seconds(SimpleNamespace(queued_items=lambda: {"__item-pages__"}, requested_at=lambda items: {})) == 0.0


def test_yield_to_interactive_lets_the_waiting_task_have_its_turn_first(world):
    drain = world.lease("drain")
    drain.acquire()
    update = world.lease("update", interactive=True, wait_seconds=25)
    update._mark_waiting(world.now)
    turns = []

    def update_takes_its_turn():
        if update.depth == 0 and not turns:
            update.acquire()
            update._clear_waiting()   # the acquire loop of a task that really waited has written and clears this marker itself
            turns.append("update")
            update.release()

    world.on_sleep = update_takes_its_turn
    drain.wait_seconds = 10
    assert drain.yield_to_interactive() is True
    assert turns == ["update"] and world.owner() == "drain"


def test_yield_to_interactive_does_nothing_with_nobody_waiting_or_inside_a_nested_hold(world):
    drain = world.lease("drain")
    drain.acquire()
    assert drain.yield_to_interactive() is False
    world.lease("update", interactive=True)._mark_waiting(world.now)
    drain.acquire()   # nested
    assert drain.yield_to_interactive() is False and world.owner() == "drain"


# --------------------------------------------------------------------------------------------- the drain, end to end


def run_drain_with_an_interactive_update(stories: int = 4) -> dict:
    """A drain with ``stories`` queued builds; a person's single-page update arrives during the first build and must finish before the next one starts.
    Returns the order things happened in."""
    events: list[str] = []
    with mock_aws():
        world = World()
        drain_lease = world.lease("lambda projection", wait_seconds=10)
        update_lease = world.lease("update-live", interactive=True, wait_seconds=25)
        queued = {f"item-{number}" for number in range(stories)}
        jobs = SimpleNamespace(queued_items=lambda: set(queued))
        context = SimpleNamespace(lease=drain_lease)
        asked = []

        def update_takes_its_turn():
            if update_lease.depth == 0 and "update" not in events:
                update_lease.acquire()
                update_lease._clear_waiting()   # the acquire loop of a task that really waited has written and clears this marker itself
                events.append("update")   # the single-page update runs here, under the lease
                update_lease.release()

        def build(client, fresh, jobs_, item_id, job_id, **kwargs):
            events.append(f"build {item_id}")
            queued.discard(item_id)
            if len(events) == 1:   # the update arrives while the first story builds: it finds the lease held and stands in line
                update_lease._mark_waiting(world.now)
                world.on_sleep = update_takes_its_turn
            return SimpleNamespace(ok=True)

        drain_lease.acquire()
        with mock.patch.object(handler, "build_item_job", side_effect=build), mock.patch.object(handler, "projection_context", side_effect=lambda client: SimpleNamespace(lease=None)), \
                mock.patch.object(handler, "schedule_projection_task", side_effect=lambda *a, **k: asked.append(a)), contextlib.redirect_stdout(io.StringIO()):
            built = handler.drain_queue(None, context, jobs, handler.time.monotonic() + 3600, done=set())
        drain_lease.release()
    return {"events": events, "built": built, "scheduled": asked}


def test_while_a_drain_runs_an_interactive_single_page_update_completes_between_two_builds():
    outcome = run_drain_with_an_interactive_update()
    events = outcome["events"]
    assert events[:3] == [events[0], "update", events[2]] and events[0].startswith("build ") and events[2].startswith("build "), events
    assert len(outcome["built"]) == 4, outcome   # the drain still built everything that was queued


def test_a_long_build_stops_for_an_interactive_task_but_looks_only_every_few_seconds(world):
    drain = world.lease("drain")
    drain.acquire()
    clock = [100.0]
    with mock.patch.object(handler.time, "monotonic", side_effect=lambda: clock[0]):
        waiting = handler.yielding_check(SimpleNamespace(lease=drain), every=2.0)
        world.lease("update", interactive=True)._mark_waiting(world.now)
        assert waiting() is False   # looked less than two seconds ago: no read
        clock[0] += 2.5
        assert waiting() is True
