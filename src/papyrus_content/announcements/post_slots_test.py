"""The account's last post as its own record (``LastPosts``, kept by ``spend.SpendLedger``): taken when an attempt opens, given back when the attempt is refused, and
read by post spacing in place of the newest Delivery. The Gherkin is announcement-post-spacing.feature."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from papyrus_content.announcements.attempts import AccountWorker, Attempts, NotReleasable
from papyrus_content.announcements.attempts_fakes import FakeChannel
from papyrus_content.announcements.deliveries import Conflict, Deliveries, Plan
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles, RecordsBackend
from papyrus_content.announcements.spend import SpendLedger
from papyrus_content.spend_ledger_test import FakeLedgerTable

T0 = "2026-11-17T09:00:00Z"
ACCOUNT = "handle-1"


def make():
    backend = RecordsBackend()
    deliveries = Deliveries(backend, MemoryDeliveryFiles(backend))
    ledger = SpendLedger(FakeLedgerTable(), "site", lambda: datetime(2026, 11, 17, 9, 0, tzinfo=timezone.utc))
    return backend, deliveries, ledger


def delivery(deliveries, announcement, created=T0):
    plan = Plan(channel="x", account_id=ACCOUNT, approval="none", approval_policy="test", text=f"Words of {announcement}")
    return deliveries.create(announcement, plan, release_at=T0, by="announce", now=created)["id"]


def posted_at(deliveries, row_id, when):
    """A Delivery as it was before the last post was recorded: its own attempt log says when it posted."""
    row = deliveries.get(row_id)
    entry = {"number": 1, "at": when, "eventId": f"delivery:{row_id}:a1", "outcome": "sent", "closedAt": when, "by": "worker", "version": 1}
    deliveries._change(row, {"attempts": [entry], "state": "sent"}, by="history", note="posted", now=when)


def test_the_latest_post_is_the_greatest_time_not_the_newest_delivery_s():
    _, deliveries, _ = make()
    first, newest = delivery(deliveries, "a-1", "2026-11-17T08:00:00Z"), delivery(deliveries, "a-2", "2026-11-17T08:30:00Z")
    posted_at(deliveries, first, "2026-11-17T08:59:59Z")   # made first, posted last
    posted_at(deliveries, newest, "2026-11-16T21:00:00Z")   # made last, posted twelve hours earlier
    assert deliveries.latest_post_at("x", ACCOUNT) == "2026-11-17T08:59:59Z"
    assert deliveries.latest_post_at("x", ACCOUNT, besides=first) == "2026-11-16T21:00:00Z"


def test_an_attempt_that_opens_records_the_account_s_post_and_the_next_waits_for_it():
    _, deliveries, ledger = make()
    first, second = delivery(deliveries, "a-1"), delivery(deliveries, "a-2")
    attempts = Attempts(deliveries, ledger)
    assert ledger.last_post(ACCOUNT) is None
    attempts.open(first, by="worker", now=T0, spacing_minutes=30)
    assert ledger.last_post(ACCOUNT) == T0
    with pytest.raises(NotReleasable, match="waiting for post spacing until 2026-11-17T09:30:00Z"):
        attempts.open(second, by="worker", now=T0, spacing_minutes=30)
    held = deliveries.get(second)
    assert (held["waitingFor"], held["nextAttemptAt"], held.get("attempts")) == ("post spacing", "2026-11-17T09:30:00Z", None)
    attempts.open(second, by="worker", now="2026-11-17T09:30:00Z", spacing_minutes=30)
    assert ledger.last_post(ACCOUNT) == "2026-11-17T09:30:00Z"


def test_an_account_with_no_record_takes_its_last_post_from_its_deliveries_once():
    backend, deliveries, ledger = make()
    older, newest, wanted = delivery(deliveries, "a-1", "2026-11-17T07:00:00Z"), delivery(deliveries, "a-2", "2026-11-17T08:00:00Z"), delivery(deliveries, "a-3", "2026-11-17T08:30:00Z")
    posted_at(deliveries, older, "2026-11-17T08:59:59Z")   # made first, posted last
    posted_at(deliveries, newest, "2026-11-16T21:00:00Z")
    with pytest.raises(NotReleasable, match="until 2026-11-17T09:29:59Z"):
        Attempts(deliveries, ledger).open(wanted, by="worker", now=T0, spacing_minutes=30)
    assert ledger.last_post(ACCOUNT) is None   # a hold writes nothing to the record
    Attempts(deliveries, ledger).open(wanted, by="worker", now="2026-11-17T09:29:59Z", spacing_minutes=30)
    assert ledger.last_post(ACCOUNT) == "2026-11-17T09:29:59Z"
    reads = len(backend.reads)
    other = delivery(deliveries, "a-4", "2026-11-17T09:00:00Z")
    backend_reads = len(backend.reads)
    with pytest.raises(NotReleasable):
        Attempts(deliveries, ledger).open(other, by="worker", now="2026-11-17T09:30:00Z", spacing_minutes=30)
    assert "deliveriesByAccount" not in [index for index, _ in backend.reads[backend_reads:]], f"the record answers; reads before: {reads}"


def test_an_account_that_never_posted_is_recorded_when_its_first_attempt_opens():
    _, deliveries, ledger = make()
    row_id = delivery(deliveries, "a-1")
    Attempts(deliveries, ledger).open(row_id, by="worker", now=T0)
    assert ledger.last_post(ACCOUNT) == T0


def test_a_refused_attempt_made_no_post_so_it_gives_the_slot_back():
    _, deliveries, ledger = make()
    first, second = delivery(deliveries, "a-1"), delivery(deliveries, "a-2")
    attempts = Attempts(deliveries, ledger)
    attempts.open(first, by="worker", now=T0, spacing_minutes=30)
    attempts.close(first, 1, "refused", by="worker", now=T0, code="duplicate content")
    assert ledger.last_post(ACCOUNT) == ""
    attempts.open(second, by="worker", now=T0, spacing_minutes=30)
    assert ledger.last_post(ACCOUNT) == T0


def test_a_refused_attempt_does_not_undo_a_later_post():
    _, deliveries, ledger = make()
    first, second = delivery(deliveries, "a-1"), delivery(deliveries, "a-2")
    attempts = Attempts(deliveries, ledger)
    attempts.open(first, by="worker", now=T0)
    attempts.open(second, by="worker", now="2026-11-17T09:05:00Z")
    attempts.close(first, 1, "refused", by="worker", now="2026-11-17T09:06:00Z", code="duplicate content")
    assert ledger.last_post(ACCOUNT) == "2026-11-17T09:05:00Z"


def test_a_sent_or_unknown_attempt_keeps_holding_the_account():
    _, deliveries, ledger = make()
    first = delivery(deliveries, "a-1")
    attempts = Attempts(deliveries, ledger)
    attempts.open(first, by="worker", now=T0)
    attempts.close(first, 1, "unknown", by="worker", now=T0, code="no answer")
    assert ledger.last_post(ACCOUNT) == T0
    attempts.close(first, 1, "sent", by="worker", now=T0)
    assert ledger.last_post(ACCOUNT) == T0


def test_a_conflict_on_the_delivery_gives_the_slot_back():
    class Changed(Deliveries):
        def _change(self, row, changes, **kwargs):
            if "attempts" in changes:
                raise Conflict("changed by someone else")
            return super()._change(row, changes, **kwargs)

    backend = RecordsBackend()
    deliveries = Changed(backend, MemoryDeliveryFiles(backend))
    ledger = SpendLedger(FakeLedgerTable(), "site")
    row_id = delivery(deliveries, "a-1")
    with pytest.raises(Conflict):
        Attempts(deliveries, ledger).open(row_id, by="worker", now=T0)
    assert ledger.last_post(ACCOUNT) == ""


def test_a_runner_that_lost_the_slot_reads_the_record_again_and_is_held_by_the_other_s_post():
    class OtherRunnerFirst:
        """The ledger, with another runner taking the slot between this runner's read and its write."""

        def __init__(self, inner):
            self.inner, self.raced = inner, False

        def __getattr__(self, name):
            return getattr(self.inner, name)

        def claim_post(self, account_id, **claim):
            if not self.raced:
                self.raced = True
                assert self.inner.claim_post(account_id, **{**claim, "event_id": "delivery:other:a1"})
            return self.inner.claim_post(account_id, **claim)

    _, deliveries, ledger = make()
    row_id = delivery(deliveries, "a-1")
    with pytest.raises(NotReleasable, match="waiting for post spacing until 2026-11-17T09:30:00Z"):
        Attempts(deliveries, OtherRunnerFirst(ledger)).open(row_id, by="worker", now=T0, spacing_minutes=30)
    assert ledger.last_post(ACCOUNT) == T0 and deliveries.get(row_id).get("attempts") is None


def test_two_deliveries_due_in_one_pass_never_both_post_inside_the_spacing():
    _, deliveries, ledger = make()
    older, newer, newest = delivery(deliveries, "a-1", "2026-11-17T08:00:00Z"), delivery(deliveries, "a-2", "2026-11-17T08:10:00Z"), delivery(deliveries, "a-3", "2026-11-17T08:20:00Z")
    posted_at(deliveries, newest, "2026-11-16T21:00:00Z")   # the newest-made Delivery posted twelve hours ago
    channel = FakeChannel(deliveries)
    worker = AccountWorker(deliveries, channel, "x", ACCOUNT, spacing_minutes=30, posts=ledger)
    worker.send(older, by="worker", now=T0)
    with pytest.raises(NotReleasable, match="post spacing"):
        worker.send(newer, by="worker", now=T0)
    assert len(channel.posts) == 1


def test_the_ledger_record_is_taken_by_one_writer_and_given_back_only_by_the_attempt_that_took_it():
    ledger = SpendLedger(FakeLedgerTable(), "site")
    assert ledger.claim_post(ACCOUNT, seen=None, previous="", at=T0, event_id="e1")
    assert not ledger.claim_post(ACCOUNT, seen=None, previous="", at="2026-11-17T09:01:00Z", event_id="e2"), "no record was the read, but there is one now"
    assert ledger.last_post(ACCOUNT) == T0
    assert ledger.claim_post(ACCOUNT, seen=T0, previous=T0, at="2026-11-17T09:30:00Z", event_id="e3")
    assert not ledger.release_post(ACCOUNT, "e1")
    assert ledger.last_post(ACCOUNT) == "2026-11-17T09:30:00Z"
    assert ledger.release_post(ACCOUNT, "e3")
    assert ledger.last_post(ACCOUNT) == T0
    assert not ledger.release_post(ACCOUNT, "e3"), "a slot is given back once"


def test_refused_group_claim_restores_the_previous_group_and_account_slots():
    _, deliveries, ledger = make()
    first, second = delivery(deliveries, "a-1"), delivery(deliveries, "a-2")
    attempts = Attempts(deliveries, ledger)
    attempts.open(first, by="worker", now=T0, spacing_minutes=60, pacing_groups={"feature-slot": 720})
    assert ledger.last_post_slot(ACCOUNT)["pacing"]["groups"] == {"feature-slot": T0}
    attempts.close(first, 1, "refused", by="worker", now=T0, code="duplicate content")
    assert ledger.last_post_slot(ACCOUNT)["pacing"]["groups"] == {}, "the refused attempt gave its group clock back"
    attempts.open(second, by="worker", now=T0, spacing_minutes=60, pacing_groups={"feature-slot": 720})
    assert ledger.last_post_slot(ACCOUNT)["pacing"]["groups"] == {"feature-slot": T0}


def test_legacy_slot_remains_a_conservative_group_boundary_after_an_ungrouped_send():
    _, deliveries, ledger = make()
    rows = [delivery(deliveries, f"a-{i}") for i in range(3)]
    attempts = Attempts(deliveries, ledger)
    attempts.open(rows[0], by="worker", now=T0, spacing_minutes=720)
    attempts.open(rows[1], by="worker", now="2026-11-17T10:00:00Z", spacing_minutes=60, pacing_groups={})
    with pytest.raises(NotReleasable, match="until 2026-11-17T21:00:00Z"):
        attempts.open(rows[2], by="worker", now="2026-11-17T11:00:00Z", spacing_minutes=60, pacing_groups={"feature-slot": 720})


def test_a_competing_group_claim_retries_against_the_winning_group_clock():
    class OtherRunnerFirst:
        def __init__(self, inner):
            self.inner, self.raced = inner, False

        def __getattr__(self, name):
            return getattr(self.inner, name)

        def claim_post(self, account_id, **claim):
            if not self.raced:
                self.raced = True
                assert self.inner.claim_post(account_id, **{**claim, "event_id": "delivery:other:a1"})
            return self.inner.claim_post(account_id, **claim)

    _, deliveries, ledger = make()
    row_id = delivery(deliveries, "a-1")
    with pytest.raises(NotReleasable, match="until 2026-11-17T21:00:00Z"):
        Attempts(deliveries, OtherRunnerFirst(ledger)).open(row_id, by="worker", now=T0, spacing_minutes=60, pacing_groups={"feature-slot": 720})
    assert deliveries.get(row_id).get("attempts") is None
