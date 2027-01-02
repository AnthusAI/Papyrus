"""Corrections of a Delivery (``Deliveries.supersede``) and the first words of a draft (``write_words``); the Gherkin is delivery-corrections-hardening.feature."""
from __future__ import annotations

import pytest

from papyrus_content.announcements.deliveries import AlreadySuperseded, CorrectedDifferently, Conflict, Deliveries, NotSent, OpenAttempt, Plan
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles, RecordsBackend

NOW = "2026-11-17T09:00:00Z"
RELEASE = "2026-11-17T09:00:00Z"


def make():
    backend = RecordsBackend()
    files = MemoryDeliveryFiles(backend)
    return backend, files, Deliveries(backend, files)


def plan(text, **kwargs):
    return Plan(channel="x", account_id="handle-1", approval="none", approval_policy="test policy", text=text, **kwargs)


def sent_delivery(deliveries, text="First words"):
    row = deliveries.create("announcement-1", plan(text), release_at=RELEASE, by="test", now=NOW)
    return deliveries.finish(row, "sent", by="worker", note="sent", now=NOW)


def test_an_unsent_delivery_is_not_corrected():
    backend, _, deliveries = make()
    row = deliveries.create("announcement-1", plan("First words"), release_at=RELEASE, by="test", now=NOW)
    with pytest.raises(NotSent, match="edited, not corrected"):
        deliveries.supersede(row, plan("Other words"), by="ellie", now=NOW)
    assert len(backend.rows("Delivery")) == 1


def test_an_open_attempt_is_settled_before_a_correction():
    backend, _, deliveries = make()
    row = sent_delivery(deliveries)
    open_row = {**deliveries.get(row["id"]), "attempts": [{"number": 1, "outcome": "started"}]}
    backend.records["Delivery"][row["id"]]["attempts"] = open_row["attempts"]
    with pytest.raises(OpenAttempt):
        deliveries.supersede(row, plan("Other words"), by="ellie", now=NOW)


def test_a_retry_with_a_fresh_read_that_already_points_forward_writes_the_relation():
    backend, _, deliveries = make()
    old = sent_delivery(deliveries)
    backend.fail_next("create", "SemanticRelation")
    with pytest.raises(RuntimeError):
        deliveries.supersede(old, plan("Corrected"), by="ellie", now=NOW)
    fresh = deliveries.get(old["id"])
    assert fresh["supersededBy"]
    successor = deliveries.supersede(fresh, plan("Corrected"), by="ellie", now=NOW)
    assert successor["supersedes"] == old["id"]
    assert [row["predicate"] for row in backend.rows("SemanticRelation")] == ["supersedes"]


def test_a_retry_from_a_stale_copy_finishes_the_same_way():
    backend, _, deliveries = make()
    old = sent_delivery(deliveries)
    backend.fail_next("update", "Delivery")
    with pytest.raises(RuntimeError):
        deliveries.supersede(old, plan("Corrected"), by="ellie", now=NOW)
    deliveries.supersede(old, plan("Corrected"), by="ellie", now=NOW)
    assert deliveries.get(old["id"])["state"] == "superseded"
    assert len(backend.rows("SemanticRelation")) == 1


def test_a_different_correction_is_a_conflict_and_writes_nothing_of_its_own():
    backend, files, deliveries = make()
    old = sent_delivery(deliveries)
    backend.fail_next("update", "Delivery")
    first = plan("First correction")
    with pytest.raises(RuntimeError):
        deliveries.supersede(old, first, by="ellie", now=NOW)
    successor_id = old["id"].replace("#g1", "#g2")
    files.texts.pop(files.file_key(successor_id), None)   # the first caller's words file was lost with its crash
    with pytest.raises(CorrectedDifferently, match="already corrected") as raised:
        deliveries.supersede(old, plan("Second correction"), by="sierra", now=NOW)
    assert isinstance(raised.value, Conflict) and raised.value.successor == successor_id
    assert files.file_key(successor_id) not in files.texts
    deliveries.supersede(old, first, by="ellie", now=NOW)
    assert files.texts[files.file_key(successor_id)] == "First correction"


def test_a_delivery_that_points_at_another_successor_is_refused():
    backend, _, deliveries = make()
    old = sent_delivery(deliveries)
    backend.records["Delivery"][old["id"]]["supersededBy"] = "announcement-1#x#handle-1#g9"
    with pytest.raises(AlreadySuperseded):
        deliveries.supersede(old, plan("Second"), by="ellie", now=NOW)


def test_write_words_edits_a_draft_in_place():
    backend, files, deliveries = make()
    draft = deliveries.create("announcement-1", plan("", state="drafted"), release_at=RELEASE, by="test", now=NOW)
    written = deliveries.write_words(draft, plan("Hello", drafted_by="ellie"), by="ellie", now=NOW)
    assert written["state"] == "ready" and written["generation"] == 1 and written["textKey"]
    assert files.texts[files.file_key(draft["id"], "v1")] == "Hello" and len(backend.rows("Delivery")) == 1
    with pytest.raises(Exception, match="already has its words"):
        deliveries.write_words(written, plan("Again"), by="ellie", now=NOW)


LATER = "2026-11-17T12:00:00Z"
WORDS_BLOCKED_BY_COPY_EDIT = "copy edit found problems: The copy edit could not run"


ANNOUNCEMENTS_MADE = []


def ready_after(deliveries, backend, outcomes, *, approval="hard", state="ready"):
    ANNOUNCEMENTS_MADE.append(len(ANNOUNCEMENTS_MADE))
    row = deliveries.create(f"announcement-{len(ANNOUNCEMENTS_MADE) + 1}", Plan(channel="x", account_id="handle-1", approval=approval, approval_policy="test policy", text="Words"), release_at=RELEASE, by="test", now=NOW)
    changes = {"attempts": [{"number": number, "outcome": outcome} for number, outcome in enumerate(outcomes, 1)], "state": state}
    if state == "blocked":
        changes["blockedReason"] = WORDS_BLOCKED_BY_COPY_EDIT
    return deliveries._change(row, changes, by="test", note="the attempts so far", now=NOW)


def test_a_person_releasing_a_delivery_whose_send_was_refused_makes_it_due_at_once():
    backend, files, deliveries = make()
    row = ready_after(deliveries, backend, ["refused"])
    assert row.get("dueAt") is None
    released = deliveries.change_approval(row, "none", by="ellie", now=LATER)
    assert released["approvedVersion"] == released["version"] and released["nextAttemptAt"] == LATER and released["dueAt"] == LATER


def test_a_person_releasing_a_delivery_the_copy_edit_held_after_a_refused_send_makes_it_due_at_once():
    backend, files, deliveries = make()
    row = ready_after(deliveries, backend, ["refused"], state="blocked")
    released = deliveries.change_approval(row, "none", by="ellie", now=LATER)
    assert released["state"] == "ready" and released["nextAttemptAt"] == LATER and released["dueAt"] == LATER


def test_a_delivery_already_approved_with_nothing_pending_becomes_due_when_a_person_releases_it_again_and_only_once():
    backend, files, deliveries = make()
    row = deliveries.change_approval(ready_after(deliveries, backend, ["refused"], approval="none"), "none", by="ellie", now=NOW)
    assert row.get("dueAt") is None or row.get("nextAttemptAt")
    stuck = deliveries.get(row["id"])
    due = deliveries.due_after_a_persons_answer(stuck, at=LATER, by="ellie", now=LATER)
    assert due["nextAttemptAt"] == LATER and due["dueAt"] == LATER
    again = deliveries.due_after_a_persons_answer(due, at="2026-11-17T13:00:00Z", by="ellie", now="2026-11-17T13:00:00Z")
    assert again["nextAttemptAt"] == LATER and again["revision"] == due["revision"]


@pytest.mark.parametrize("state,outcomes", [("sent", ["refused"]), ("withdrawn", ["refused"]), ("ready", ["refused", "unknown"]), ("ready", ["refused", "started"]), ("ready", ["sent"]), ("ready", [])])
def test_a_delivery_that_went_was_withdrawn_or_has_an_attempt_whose_outcome_is_not_a_refusal_is_never_made_due(state, outcomes):
    backend, files, deliveries = make()
    row = ready_after(deliveries, backend, outcomes, approval="none", state=state)
    unchanged = deliveries.due_after_a_persons_answer(row, at=LATER, by="ellie", now=LATER)
    assert unchanged.get("nextAttemptAt") is None and unchanged["revision"] == row["revision"]


def test_a_new_time_a_person_sets_after_a_refused_send_is_the_time_of_the_next_attempt_and_before_any_attempt_it_is_not():
    backend, files, deliveries = make()
    refused = ready_after(deliveries, backend, ["refused"], approval="none")
    moved = deliveries.move_release(refused, "2026-11-18T09:00:00Z", by="ellie", now=LATER)
    assert moved["releaseAt"] == "2026-11-18T09:00:00Z" and moved["nextAttemptAt"] == "2026-11-18T09:00:00Z" and moved["dueAt"] == "2026-11-18T09:00:00Z"
    fresh = ready_after(deliveries, backend, [], approval="none")
    assert deliveries.move_release(fresh, "2026-11-18T09:00:00Z", by="ellie", now=LATER).get("nextAttemptAt") is None


def test_a_person_retrying_a_failed_delivery_makes_it_due_at_once_and_only_when_every_attempt_was_refused():
    backend, files, deliveries = make()
    failed = ready_after(deliveries, backend, ["refused"], approval="none", state="failed")
    assert failed.get("dueAt") is None
    retried = deliveries.retry(failed, by="ellie", now=LATER)
    assert retried["state"] == "ready" and retried["nextAttemptAt"] == LATER and retried["dueAt"] == LATER
    with_a_sent_attempt = ready_after(deliveries, backend, ["refused", "sent"], approval="none", state="failed")
    assert deliveries.retry(with_a_sent_attempt, by="ellie", now=LATER).get("nextAttemptAt") is None
