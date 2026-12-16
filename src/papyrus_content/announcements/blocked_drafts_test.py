"""What moves a blocked Delivery, and the site origin among a Delivery's recorded inputs (the Gherkin is announcement-link-recheck.feature and announcement-operations.feature)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from papyrus_content.announcements import blocked_drafts, check_revision
from papyrus_content.announcements.deliveries import Deliveries, Plan
from papyrus_content.announcements.link_guard import LINK_BLOCKED_CODE
from papyrus_content.announcements.records import BUDGET_REACHED_CODE, CHECK_FAILED_CODE, PAUSED_CODE, RecordError
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles, RecordsBackend
from papyrus_content.announcements.x_announce import XServices, inputs_of, recheck_link

NOW = "2026-12-08T09:00:00Z"
GOOD = "https://news.example"


def make(checks=None):
    backend = RecordsBackend()
    deliveries = Deliveries(backend, MemoryDeliveryFiles(backend))
    plan = Plan(channel="x", account_id="mom", approval="none", approval_policy="test", text="Words", checks=checks if checks is not None else [{"name": "inputs", "passed": True, "siteOrigin": GOOD}])
    row = deliveries.create("announcement-1", plan, release_at=NOW, by="test", now=NOW)
    return deliveries, row


def blocked_by_link(deliveries, row):
    return deliveries.block(deliveries.get(row["id"]), f"{LINK_BLOCKED_CODE}: the publication's configured public origin is not a plain HTTPS site address", by="deliver", now=NOW)


def services(origin):
    return XServices(settings=lambda: {}, connection=lambda: {}, story=lambda lineage: None, site_origin=lambda: origin, guidelines_for=lambda story: "",)


@pytest.fixture
def settings(monkeypatch):
    state = {"mode": "on", "paused": False}
    monkeypatch.setattr("papyrus_content.announcements.x_announce.settings_view", lambda _services: state)
    return state


def test_each_reason_names_the_action_that_moves_it():
    row = {"id": "delivery-9", "version": 3}
    assert "save-revision delivery-9 --replaces 3" in blocked_drafts.next_step({**row, "blockedReason": CHECK_FAILED_CODE})
    assert "set-delivery-review delivery-9 --approval none" in blocked_drafts.next_step({**row, "blockedReason": CHECK_FAILED_CODE})
    assert "papyrus announcements resume" in blocked_drafts.next_step({**row, "blockedReason": PAUSED_CODE})
    assert "set-budget" in blocked_drafts.next_step({**row, "blockedReason": BUDGET_REACHED_CODE})
    link = blocked_drafts.next_step({**row, "blockedReason": f"{LINK_BLOCKED_CODE}: the Story URL answered with HTTP 404"})
    assert "wakes for the Story" in link and "resume" not in link
    assert "explain --delivery delivery-9" in blocked_drafts.next_step({**row, "blockedReason": "something else"})


def test_retry_of_a_blocked_delivery_refuses_and_names_what_moves_it():
    deliveries, row = make()
    blocked = blocked_by_link(deliveries, row)
    with pytest.raises(RecordError, match=r"only a failed Delivery is tried again\. Fix what the reason names"):
        deliveries.retry(blocked, by="ryan")


def test_retry_of_a_ready_delivery_keeps_its_plain_refusal():
    deliveries, row = make()
    with pytest.raises(RecordError) as refused:
        deliveries.retry(row, by="ryan")
    assert str(refused.value).endswith("only a failed Delivery is tried again.")


def test_the_origin_is_one_of_the_recorded_inputs():
    story = SimpleNamespace(version_number=2)
    assert inputs_of(story, "guidelines", "model", origin=GOOD)["siteOrigin"] == GOOD
    assert "siteOrigin" not in inputs_of(story, "guidelines", "model")


def test_recording_the_origin_writes_once_and_keeps_the_other_inputs():
    deliveries, row = make([{"name": "inputs", "passed": True, "storyVersion": 2, "siteOrigin": ""}])
    written = blocked_drafts.record_origin(deliveries, row, GOOD, by="deliver", now=NOW)
    assert blocked_drafts.recorded_origin(written) == GOOD and written["revision"] == row["revision"] + 1
    assert next(c for c in blocked_drafts.json_list(written["checks"]) if c["name"] == "inputs")["storyVersion"] == 2
    assert blocked_drafts.record_origin(deliveries, written, GOOD, by="deliver", now=NOW) == written   # the same origin writes nothing


def test_a_delivery_with_no_inputs_line_gets_one_when_the_origin_is_recorded():
    deliveries, row = make([])
    written = blocked_drafts.record_origin(deliveries, row, "", by="deliver", now=NOW)
    assert blocked_drafts.recorded_origin(written) == ""


def test_a_fixed_origin_puts_a_link_blocked_delivery_back_to_ready_and_due(settings):
    deliveries, row = make([{"name": "inputs", "passed": True, "siteOrigin": ""}])
    blocked = blocked_by_link(deliveries, row)
    back, did = recheck_link(services(GOOD), deliveries, blocked, by="announce", now=NOW)
    assert did == "checked again" and back["state"] == "ready" and back["blockedReason"] is None and back["dueAt"]
    assert blocked_drafts.recorded_origin(back) == GOOD


def test_the_same_origin_does_nothing(settings):
    deliveries, row = make([{"name": "inputs", "passed": True, "siteOrigin": GOOD, "checks": check_revision.current()}])
    blocked = blocked_by_link(deliveries, row)
    again, did = recheck_link(services(GOOD), deliveries, blocked, by="announce", now=NOW)
    assert did == "unchanged" and again["state"] == "blocked"


def test_a_delivery_from_before_the_origin_was_recorded_counts_as_changed(settings):
    deliveries, row = make([{"name": "inputs", "passed": True}])
    _, did = recheck_link(services(GOOD), deliveries, blocked_by_link(deliveries, row), by="announce", now=NOW)
    assert did == "checked again"


@pytest.mark.parametrize("state", [{"mode": "off", "paused": False}, {"mode": "dry_run", "paused": False}, {"mode": "on", "paused": True}])
def test_nothing_is_checked_again_while_announcements_are_not_on_or_are_paused(settings, state):
    settings.update(state)
    deliveries, row = make([{"name": "inputs", "passed": True, "siteOrigin": ""}])
    _, did = recheck_link(services(GOOD), deliveries, blocked_by_link(deliveries, row), by="announce", now=NOW)
    assert did == "unchanged"


def test_a_link_block_from_other_checks_is_checked_again_though_nothing_else_changed(settings):
    """A fix in our own code to the link or image check changes neither the Story nor the origin: a Delivery recorded under no checks, or other ones, is released to be checked again."""
    for recorded in ({"name": "inputs", "passed": True, "siteOrigin": GOOD}, {"name": "inputs", "passed": True, "siteOrigin": GOOD, "checks": "an-earlier-version"}):
        deliveries, row = make([recorded])
        blocked = blocked_by_link(deliveries, row)
        again, did = recheck_link(services(GOOD), deliveries, blocked, by="announce", now=NOW)
        assert did == "checked again" and again["state"] == "ready"
        assert blocked_drafts.judged_by_current_checks(again) and blocked_drafts.recorded_origin(again) == GOOD
        # ...and once, not in a loop: blocked again under the current checks, the next wake leaves it.
        reblocked = blocked_by_link(deliveries, again)
        assert recheck_link(services(GOOD), deliveries, reblocked, by="announce", now=NOW)[1] == "unchanged"


def test_the_recorded_inputs_of_a_draft_name_the_checks_that_judged_it():
    from papyrus_content.announcements.eligibility import StoryFacts

    story = StoryFacts(lineage_id="s", item_id="s-v1", version_number=1, story_type="post", section=None, published=True, retired=False, stars=4, title="T", dek="", summary="", body="",
                       path="/posts/t/", slug="t", no_path="", public_id="", rated_by="", rated_at="", first_published_at="", cover="", cover_dark="", cover_alt="", doubts=())
    assert inputs_of(story, "guidelines", "model")["checks"] == check_revision.current()
