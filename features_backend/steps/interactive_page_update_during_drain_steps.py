from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when
from moto import mock_aws

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures/newsroom/tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.lease import ProjectionLeaseHeld  # noqa: E402
from procedures.newsroom.tests.test_drain_fair_turn import World, run_drain_with_an_interactive_update  # noqa: E402


@given("a drain with four page builds queued")
def step_queued(context) -> None:
    context.stories = 4


@when("a single-page update arrives during the first build")
def step_update_arrives(context) -> None:
    context.outcome = run_drain_with_an_interactive_update(context.stories)


@then("the update completes before the second build starts")
def step_update_first(context) -> None:
    events = context.outcome["events"]
    assert events[1] == "update" and events[0].startswith("build ") and events[2].startswith("build "), events


@then("the drain still builds all four pages")
def step_all_built(context) -> None:
    assert len(context.outcome["built"]) == 4, context.outcome


@given("an interactive update that gave up waiting")
def step_gave_up(context) -> None:
    moto = mock_aws()
    moto.start()
    context.add_cleanup(moto.stop)
    world = World()
    world.lease("drain").acquire()
    try:
        world.lease("update", interactive=True, wait_seconds=5).acquire()
    except ProjectionLeaseHeld:
        pass
    context.world = world


@then("no waiting marker is left standing")
def step_no_marker(context) -> None:
    assert not context.world.marker()
