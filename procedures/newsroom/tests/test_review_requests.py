"""Human review points (PPY-ab6a50): the three modes, the deadline timer (PPY-9b8e59), answers, steering read-back, waiting, the batch hook, recipients."""
from datetime import datetime, timedelta, timezone

import pytest

from fake_client import FakeAuthoringClient
from papyrus_content import follow_up_timers as fu, review_requests as rr
from papyrus_content.review_deadline_timers import OWNER
from papyrus_content.review_requests import ReviewError, ReviewStillOpen

T0 = datetime(2026, 10, 23, 12, 0, tzinfo=timezone.utc)
STORY = {"type": "story", "id": "story-1"}


class Timers:
    """The site's deadline timers as the requests see them: one entry per request with a due time. ``fire_until`` runs the wake of each entry that came due."""

    def __init__(self):
        self.entries = {}

    def sync(self, row):
        if row.get("dueAt"):
            self.entries[row["id"]] = row["dueAt"]
        else:
            self.entries.pop(row["id"], None)

    def fire_until(self, client, moment):
        for request_id, due in sorted(self.entries.items(), key=lambda entry: entry[1]):
            if fu.parse_utc(due) <= moment:
                del self.entries[request_id]
                rr.on_deadline_wake(client, fu.follow_up_key(OWNER, request_id, due), now=moment)


TIMERS = Timers()


def raise_(client, mode="soft_review", **changes):
    arguments = dict(subject=STORY, mode=mode, reason="Check this", raised_by="procedure:ideas", now=T0, deadline_timers=TIMERS)
    if mode == "soft_review" and "deadline" not in changes and "deadline_days" not in changes:
        arguments["deadline_days"] = 7  # the tests of the deadline ask for one; a soft review has none unless asked
    arguments.update(changes)
    return rr.raise_review(client, **arguments)


class Clock:
    """A clock that `sleep` moves, so a wait that would take days takes no time. Time going by fires the timers that come due, with nobody reading."""

    def __init__(self, client=None, timers=None, start=T0):
        self.now, self.client, self.timers = start, client, timers

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += timedelta(seconds=seconds)
        if self.timers is not None:
            self.timers.fire_until(self.client, self.now)


# --- raising ---------------------------------------------------------------------------------------------------


def test_a_soft_review_asked_for_a_deadline_gets_it_and_a_history_entry():
    request = raise_(FakeAuthoringClient())
    assert request["state"] == "open" and request["deadline"] == "2026-10-30T12:00:00Z"
    assert request["history"][0]["event"] == "raised" and request["outcome"] == "waiting"


def test_a_soft_review_has_no_deadline_by_default_and_is_never_timed_out():
    client = FakeAuthoringClient()
    request = rr.raise_review(client, subject=STORY, mode="soft_review", reason="Check this", raised_by="p", now=T0)
    assert request["state"] == "open" and request["deadline"] is None
    later = T0 + timedelta(days=3650)
    assert "dueAt" not in client.tables["ReviewRequest"][request["id"]] or client.tables["ReviewRequest"][request["id"]]["dueAt"] is None
    assert rr.get_review(client, request["id"])["state"] == "open"
    assert [r["id"] for r in rr.list_reviews(client, state="open")] == [request["id"]]
    assert "open until handled" in rr._line(rr.get_review(client, request["id"]))
    answered = rr.answer_review(client, request["id"], decision="approve", by="ed", roles=["editor"], now=later)
    assert answered["state"] == "answered"


def test_a_soft_review_without_a_deadline_waits_like_a_gate_until_answered():
    client, clock = FakeAuthoringClient(), Clock()
    request = rr.raise_review(client, subject=STORY, mode="soft_review", reason="Check this", raised_by="p", now=T0)
    with pytest.raises(ReviewStillOpen) as stopped:
        rr.wait_for_review(client, request["id"], poll_seconds=86_400, max_wait_seconds=365 * 86_400, sleep=clock.sleep, clock=clock)
    assert stopped.value.request["state"] == "open"


def test_a_flag_and_a_hard_gate_take_no_deadline_and_a_soft_review_needs_a_positive_one():
    client = FakeAuthoringClient()
    assert raise_(client, "flag")["deadline"] is None and raise_(client, "hard_gate")["deadline"] is None
    with pytest.raises(ReviewError, match="no deadline"):
        raise_(client, "hard_gate", deadline_days=3)
    with pytest.raises(ReviewError, match="more than zero"):
        raise_(client, "soft_review", deadline_days=0)


@pytest.mark.parametrize("changes,message", [
    ({"mode": "maybe"}, "mode must be"), ({"reason": " "}, "reason is required"),
    ({"subject": {"type": "story"}}, "subject.id"), ({"request_id": "Bad Id"}, "id must be"),
    ({"links": [{"label": "x"}]}, "needs a url"),
])
def test_invalid_requests_are_refused_with_a_reason(changes, message):
    with pytest.raises(ReviewError, match=message):
        raise_(FakeAuthoringClient(), **changes)


def test_raising_with_the_same_id_twice_returns_the_first_request():
    client = FakeAuthoringClient()
    first = raise_(client, request_id="rr-same")
    second = raise_(client, request_id="rr-same", reason="Different")
    assert second["reason"] == first["reason"] and len(client.tables["ReviewRequest"]) == 1


# --- the deadline: a follow-up timer ----------------------------------------------------------------------------------


def test_every_request_carries_its_state_key_and_only_an_open_soft_review_with_a_deadline_carries_a_due_time():
    client = FakeAuthoringClient()
    soft, open_ended, flag, gate = raise_(client), raise_(client, deadline_days=None), raise_(client, "flag"), raise_(client, "hard_gate")
    rows = client.tables["ReviewRequest"]
    assert {rows[request["id"]]["reviewStateKey"] for request in (soft, open_ended, flag, gate)} == {"review#open"}
    assert rows[soft["id"]]["dueAt"] == soft["deadline"] == "2026-10-30T12:00:00Z"
    assert all(rows[request["id"]].get("dueAt") is None for request in (open_ended, flag, gate))


def test_a_deadline_is_kept_to_the_whole_second_and_a_soft_review_with_one_needs_timers():
    client = FakeAuthoringClient()
    assert raise_(client, deadline="2026-10-30T12:00:00.750000+00:00")["deadline"] == "2026-10-30T12:00:00Z"
    with pytest.raises(ReviewError, match="follow-up timer"):
        rr.raise_review(client, subject=STORY, mode="soft_review", reason="Check", raised_by="p", deadline_days=3)


def test_the_deadline_wake_times_out_a_soft_review_that_still_waits_for_that_time():
    client, timers = FakeAuthoringClient(), Timers()
    request = raise_(client, deadline_timers=timers)
    assert timers.entries == {request["id"]: "2026-10-30T12:00:00Z"}
    timers.fire_until(client, T0 + timedelta(days=6))
    assert rr.get_review(client, request["id"])["state"] == "open", "not before its deadline"
    timers.fire_until(client, T0 + timedelta(days=7))
    stored = rr.get_review(client, request["id"])
    assert stored["state"] == "timed_out" and stored["outcome"] == "proceeded_without_review"
    assert stored["history"][-1]["note"] == "proceeded without review" and stored["history"][-1]["by"] == "system"
    row = client.tables["ReviewRequest"][request["id"]]
    assert row["reviewStateKey"] == "review#timed_out" and row["dueAt"] is None and timers.entries == {}
    with pytest.raises(ReviewError, match="proceeded without review"):
        rr.answer_review(client, request["id"], decision="approve", by="ed", now=T0 + timedelta(days=8))


def test_a_deadline_wake_for_a_time_the_request_no_longer_waits_for_does_nothing():
    client = FakeAuthoringClient()
    request = raise_(client)
    key = fu.follow_up_key(OWNER, request["id"], request["deadline"])
    rr.answer_review(client, request["id"], decision="approve", by="ed", now=T0)
    assert rr.on_deadline_wake(client, key, now=T0 + timedelta(days=7))["action"] == "nothing"
    assert rr.get_review(client, request["id"])["state"] == "answered"
    assert rr.on_deadline_wake(client, fu.follow_up_key(OWNER, "rr-gone", "2026-10-30T12:00:00Z"))["reason"].endswith("the record is gone.")


def test_an_answer_or_a_withdrawal_with_the_timers_at_hand_deletes_the_entry():
    client, timers = FakeAuthoringClient(), Timers()
    answered, withdrawn = raise_(client, deadline_timers=timers), raise_(client, deadline_timers=timers)
    rr.answer_review(client, answered["id"], decision="approve", by="ed", now=T0, deadline_timers=timers)
    rr.withdraw_review(client, withdrawn["id"], by="p", now=T0, deadline_timers=timers)
    assert timers.entries == {}
    rows = client.tables["ReviewRequest"]
    assert (rows[answered["id"]]["reviewStateKey"], rows[withdrawn["id"]]["reviewStateKey"]) == ("review#answered", "review#withdrawn")


def test_a_flag_and_a_hard_gate_never_time_out():
    client, timers = FakeAuthoringClient(), Timers()
    raise_(client, "flag", deadline_timers=timers), raise_(client, "hard_gate", deadline_timers=timers)
    assert timers.entries == {}
    assert {request["state"] for request in rr.list_reviews(client)} == {"open"}


def test_reads_are_by_state_partition_and_never_list_the_table():
    client = FakeAuthoringClient()
    open_id, answered_id = raise_(client)["id"], raise_(client)["id"]
    rr.answer_review(client, answered_id, decision="approve", by="ed", now=T0)
    client.calls.clear()
    assert [request["id"] for request in rr.list_reviews(client, state="open")] == [open_id]
    assert sorted(request["id"] for request in rr.list_reviews(client)) == sorted([open_id, answered_id])
    assert not [call for call in client.calls if call[0] == "list"], client.calls
    assert {call[2] for call in client.calls if call[0] == "list_by_index"} == {rr.review_state_key(state) for state in rr.STATES}


def test_the_backfill_gives_older_requests_their_state_key_and_due_time_once():
    client = FakeAuthoringClient({"ReviewRequest": [
        {"id": "rr-old-open", "mode": "soft_review", "state": "open", "deadline": "2026-10-30T12:00:00.5Z", "raisedAt": "2026-10-23T12:00:00Z"},
        {"id": "rr-old-answered", "mode": "hard_gate", "state": "answered", "raisedAt": "2026-10-23T12:00:00Z"}]})
    assert rr.backfill_state_index(client, apply=False) == {"applied": False, "requests": ["rr-old-open", "rr-old-answered"]}
    assert rr.backfill_state_index(client, apply=True)["applied"] is True
    rows = client.tables["ReviewRequest"]
    assert rows["rr-old-open"]["reviewStateKey"] == "review#open" and rows["rr-old-open"]["dueAt"] == "2026-10-30T12:00:00Z"
    assert rows["rr-old-answered"]["reviewStateKey"] == "review#answered" and rows["rr-old-answered"]["dueAt"] is None
    assert rr.backfill_state_index(client, apply=True)["requests"] == [], "a second run writes nothing"


# --- answers -----------------------------------------------------------------------------------------------------------


def test_approve_reject_and_feedback_are_recorded_with_who_and_when():
    client = FakeAuthoringClient()
    ids = {name: raise_(client)["id"] for name in ("a", "r", "f")}
    approved = rr.answer_review(client, ids["a"], decision="approve", by="ed", now=T0)
    rejected = rr.answer_review(client, ids["r"], decision="reject", by="ed", feedback="Off topic", now=T0)
    feedback = rr.answer_review(client, ids["f"], decision="feedback", by="ed", feedback="More on pricing", steer="adjust", now=T0)
    assert approved["outcome"] == "approved" and rejected["outcome"] == "rejected" and feedback["outcome"] == "feedback"
    assert feedback["answer"] == {"decision": "feedback", "feedback": "More on pricing", "steer": "adjust", "by": "ed", "at": "2026-10-23T12:00:00Z"}
    assert [entry["event"] for entry in feedback["history"]] == ["raised", "answered"]


def test_only_editors_and_admins_answer_and_an_answer_is_final():
    client = FakeAuthoringClient()
    request_id = raise_(client)["id"]
    with pytest.raises(ReviewError, match="only editors and admins"):
        rr.answer_review(client, request_id, decision="approve", by="reader", roles=["reader"], now=T0)
    rr.answer_review(client, request_id, decision="approve", by="ed", roles=["editor"], now=T0)
    with pytest.raises(ReviewError, match="answered"):
        rr.answer_review(client, request_id, decision="reject", by="ed", now=T0)


@pytest.mark.parametrize("arguments,message", [
    ({"decision": "later"}, "decision must be"), ({"decision": "feedback"}, "needs some text"),
    ({"decision": "feedback", "feedback": "x", "steer": "sideways"}, "steer must be"),
])
def test_bad_answers_are_refused(arguments, message):
    client = FakeAuthoringClient()
    with pytest.raises(ReviewError, match=message):
        rr.answer_review(client, raise_(client)["id"], by="ed", now=T0, **arguments)


def test_a_withdrawn_request_cannot_be_answered():
    client = FakeAuthoringClient()
    request_id = raise_(client)["id"]
    assert rr.withdraw_review(client, request_id, by="procedure", now=T0)["outcome"] == "withdrawn"
    with pytest.raises(ReviewError, match="withdrawn"):
        rr.answer_review(client, request_id, decision="approve", by="ed", now=T0)


# --- waiting: what a process does ----------------------------------------------------------------------------------------


def test_a_flag_never_blocks():
    client = FakeAuthoringClient()
    request = rr.review_gate(client, subject=STORY, mode="flag", reason="FYI", raised_by="p", sleep=lambda s: pytest.fail("slept"))
    assert request["state"] == "open" and request["outcome"] == "waiting"


def test_a_soft_review_waits_then_proceeds_without_review_at_the_deadline():
    client, timers = FakeAuthoringClient(), Timers()
    clock = Clock(client, timers)
    request = raise_(client, deadline_timers=timers)
    result = rr.wait_for_review(client, request["id"], poll_seconds=3600, sleep=clock.sleep, clock=clock)
    assert result["outcome"] == "proceeded_without_review" and result["state"] == "timed_out"
    assert clock.now >= T0 + timedelta(days=7), "it waited until the deadline"


def test_a_soft_review_answered_before_its_deadline_returns_the_answer():
    client, clock = FakeAuthoringClient(), Clock()
    request = raise_(client)
    calls = []

    def sleep(seconds):
        calls.append(seconds)
        rr.answer_review(client, request["id"], decision="feedback", feedback="Shorter", by="ed", now=clock.now)
        clock.sleep(seconds)

    result = rr.wait_for_review(client, request["id"], poll_seconds=60, sleep=sleep, clock=clock)
    assert result["outcome"] == "feedback" and result["answer"]["feedback"] == "Shorter" and len(calls) == 1


def test_a_hard_gate_blocks_indefinitely_and_never_proceeds_without_review():
    client, clock = FakeAuthoringClient(), Clock()
    request = raise_(client, "hard_gate")
    with pytest.raises(ReviewStillOpen) as stopped:
        rr.wait_for_review(client, request["id"], poll_seconds=86_400, max_wait_seconds=365 * 86_400, sleep=clock.sleep, clock=clock)
    assert stopped.value.request["state"] == "open"
    assert rr.get_review(client, request["id"])["state"] == "open", "a year later it is still waiting"


def test_a_hard_gate_continues_only_on_an_explicit_answer():
    client, clock = FakeAuthoringClient(), Clock()
    request = raise_(client, "hard_gate")

    def sleep(seconds):
        rr.answer_review(client, request["id"], decision="approve", by="ed", now=clock.now)

    assert rr.wait_for_review(client, request["id"], sleep=sleep, clock=clock)["outcome"] == "approved"


# --- steering read back ------------------------------------------------------------------------------------------------------


def test_steering_is_read_back_by_whoever_raised_the_request_and_marked_applied_once():
    client = FakeAuthoringClient()
    mine, other = raise_(client, raised_by="idea-pipeline")["id"], raise_(client, raised_by="other")["id"]
    plain = raise_(client, raised_by="idea-pipeline")["id"]
    rr.answer_review(client, mine, decision="feedback", feedback="Fewer listicles", steer="not_this_kind", by="ed", now=T0)
    rr.answer_review(client, other, decision="feedback", feedback="Not for you", by="ed", now=T0)
    rr.answer_review(client, plain, decision="approve", by="ed", now=T0)
    found = rr.steering_for(client, raised_by="idea-pipeline")
    assert [(entry["requestId"], entry["feedback"], entry["steer"]) for entry in found] == [(mine, "Fewer listicles", "not_this_kind")]
    applied = rr.mark_applied(client, mine, run_id="run-42", by="idea-pipeline", now=T0)
    assert applied["appliedIn"]["runId"] == "run-42" and applied["history"][-1]["event"] == "applied"
    assert rr.steering_for(client, raised_by="idea-pipeline") == []
    assert len(rr.steering_for(client, raised_by="idea-pipeline", include_applied=True)) == 1


def test_a_rejection_counts_as_steering_and_an_open_request_cannot_be_applied():
    client = FakeAuthoringClient()
    request_id = raise_(client, raised_by="p")["id"]
    with pytest.raises(ReviewError, match="not answered"):
        rr.mark_applied(client, request_id, run_id="r", by="p")
    rr.answer_review(client, request_id, decision="reject", by="ed", now=T0)
    assert rr.steering_for(client, raised_by="p")[0]["decision"] == "reject"


# --- the idea pipeline hook -------------------------------------------------------------------------------------------------------


def test_one_soft_review_per_synthesis_run_with_the_count_in_the_reason_and_no_deadline():
    client = FakeAuthoringClient()
    request = rr.raise_batch_review(client, raised_by="idea-pipeline", batch_id="2026-W43", idea_ids=["p1", "p2", "p3"], now=T0)
    assert request["reason"] == "3 new story ideas to review" and request["mode"] == "soft_review"
    assert request["deadline"] is None and request["subject"] == {"type": "batch", "id": "2026-W43"}
    assert [link["id"] for link in request["links"]] == ["p1", "p2", "p3"]
    again = rr.raise_batch_review(client, raised_by="idea-pipeline", batch_id="2026-W43", idea_ids=["p1", "p2", "p3"], now=T0)
    assert again["id"] == request["id"] and len(client.tables["ReviewRequest"]) == 1
    assert rr.raise_batch_review(client, raised_by="i", batch_id="b2", idea_ids=["p9"], now=T0)["reason"] == "1 new story idea to review"
    with pytest.raises(ReviewError, match="at least one"):
        rr.raise_batch_review(client, raised_by="i", batch_id="b3", idea_ids=[])


# --- recipients ------------------------------------------------------------------------------------------------------------------------


def users(*pairs):
    return [{"id": f"u{index}", "role": role, "status": status, "email": email} for index, (role, status, email) in enumerate(pairs)]


def test_recipients_default_to_the_site_owner_then_the_admins(monkeypatch):
    monkeypatch.delenv("PAPYRUS_SITE_OWNER_EMAIL", raising=False)
    client = FakeAuthoringClient({"UserRoleAssignment": users(("admin", "active", "admin@example.test"), ("editor", "active", "ed@example.test"),
                                                              ("admin", "revoked", "gone@example.test"))})
    assert rr.resolve_recipients(client, mode="hard_gate")["emails"] == ["admin@example.test"]
    assert rr.resolve_recipients(client, mode="hard_gate", site_owner="owner@example.test") == {
        "emails": ["owner@example.test"], "source": "site_owner", "roles": []}


def test_the_most_specific_rule_wins_and_can_change_without_code():
    client = FakeAuthoringClient({"UserRoleAssignment": users(("admin", "active", "admin@example.test"), ("editor", "active", "ed@example.test"))})
    rr.set_recipient_rule(client, scope="default", key=None, roles=["admin"], emails=[], by="a")
    rr.set_recipient_rule(client, scope="mode", key="hard_gate", roles=["editor"], emails=["extra@example.test"], by="a")
    rr.set_recipient_rule(client, scope="automation", key="ttab", roles=[], emails=["ruling@example.test"], by="a")
    assert rr.resolve_recipients(client, mode="soft_review")["emails"] == ["admin@example.test"]
    assert rr.resolve_recipients(client, mode="hard_gate") == {"emails": ["ed@example.test", "extra@example.test"], "source": "mode hard_gate", "roles": ["editor"]}
    assert rr.resolve_recipients(client, mode="hard_gate", automation="ttab")["emails"] == ["ruling@example.test"]
    rr.set_recipient_rule(client, scope="mode", key="hard_gate", roles=["admin"], emails=[], by="a")
    assert rr.resolve_recipients(client, mode="hard_gate")["emails"] == ["admin@example.test"]


@pytest.mark.parametrize("arguments,message", [
    ({"scope": "everyone"}, "scope must be"), ({"scope": "mode", "key": "loud"}, "mode rule needs"),
    ({"scope": "default", "key": "x"}, "no key"), ({"scope": "automation"}, "automation id"),
    ({"scope": "default", "roles": ["reader"]}, "roles must be"), ({"scope": "default", "emails": ["nope"]}, "not an email"),
])
def test_bad_recipient_rules_are_refused(arguments, message):
    with pytest.raises(ReviewError, match=message):
        rr.set_recipient_rule(FakeAuthoringClient(), **{"key": None, "roles": [], "emails": [], "by": "a", **arguments})


def plan_gate(client, plan_id="wiki-sync-shipped-2026-W53-abc"):
    """The hard gate the knowledge run raises for a wiki plan."""
    return rr.raise_review(client, subject={"type": "batch", "id": plan_id}, mode="hard_gate", reason="First knowledge run", raised_by="knowledge-run", now=T0)


def test_an_answer_records_the_person_an_agent_acted_for_and_their_words_and_only_together():
    client = FakeAuthoringClient()
    request = plan_gate(client)
    with pytest.raises(ReviewError, match="go together"):
        rr.answer_review(client, request["id"], decision="approve", by="agent:editor", now=T0, on_instruction_of="Ryan")
    answered = rr.answer_review(client, request["id"], decision="approve", by="agent:editor", now=T0, on_instruction_of="Ryan", quote="Accepted.")
    assert answered["answer"]["onInstructionOf"] == "Ryan" and answered["answer"]["quote"] == "Accepted."
    plain = plan_gate(client, "wiki-sync-shipped-2026-W53-def")
    assert "quote" not in rr.answer_review(client, plain["id"], decision="approve", by="ed", now=T0)["answer"]


def test_a_person_reopens_an_answered_hard_gate_and_it_can_be_answered_again_with_the_old_answer_in_its_history():
    client = FakeAuthoringClient()
    request = plan_gate(client)
    rr.answer_review(client, request["id"], decision="reject", by="agent:editor", now=T0)
    reopened = rr.reopen_review(client, request["id"], by="ryan", now=T0)
    assert reopened["state"] == "open" and reopened["answer"] is None and reopened["outcome"] == "waiting"
    assert reopened["history"][-1]["event"] == "reopened" and "reject by agent:editor" in reopened["history"][-1]["note"]
    again = rr.answer_review(client, request["id"], decision="approve", by="ryan", now=T0)
    assert again["outcome"] == "approved"


def test_only_a_knowledge_run_plan_that_is_answered_withdrawn_or_timed_out_can_be_reopened():
    client = FakeAuthoringClient()
    gate = plan_gate(client)
    with pytest.raises(ReviewError, match="already open"):
        rr.reopen_review(client, gate["id"], by="ryan", now=T0)
    soft = raise_(client, subject={"type": "story", "id": "story-9"})
    rr.answer_review(client, soft["id"], decision="approve", by="ed", now=T0)
    with pytest.raises(ReviewError, match="does not hold a knowledge run"):
        rr.reopen_review(client, soft["id"], by="ryan", now=T0)


def test_an_agents_approval_of_a_hard_gate_without_a_named_person_and_words_is_refused_and_the_request_stays_open():
    client = FakeAuthoringClient()
    request = plan_gate(client)
    with pytest.raises(ReviewError, match="needs a person's accept.*--quote"):
        rr.answer_review(client, request["id"], decision="approve", by="agent:editor", now=T0)
    assert rr.get_review(client, request["id"])["state"] == "open"
    rr.answer_review(client, request["id"], decision="reject", by="agent:editor", now=T0)
    assert rr.get_review(client, request["id"])["outcome"] == "rejected"
    soft = raise_(client, subject={"type": "story", "id": "story-3"})
    assert rr.answer_review(client, soft["id"], decision="approve", by="agent:editor", now=T0)["outcome"] == "approved"


def closed_by(client, answer_by, decision="approve", **instruction):
    request = plan_gate(client)
    row = client.tables["ReviewRequest"][request["id"]]
    row.update({"state": "answered", "reviewStateKey": rr.review_state_key("answered"),
                "answer": json_dumps({"decision": decision, "by": answer_by, "feedback": None, "steer": None, "at": "2026-12-31T20:24:30Z", **instruction})})
    return request["id"]


def json_dumps(value):
    import json
    return json.dumps(value)


def test_an_agent_reopens_a_hard_gate_only_when_an_agents_uncounted_approval_closed_it_and_it_names_the_person_and_words():
    client = FakeAuthoringClient()
    uncounted = closed_by(client, "agent:editor")
    with pytest.raises(ReviewError, match="gives --on-instruction-of"):
        rr.reopen_review(client, uncounted, by="agent:editor", now=T0, agent=True)
    reopened = rr.reopen_review(client, uncounted, by="agent:editor", now=T0, agent=True, on_instruction_of="Ryan", quote="Accepted.")
    assert reopened["state"] == "open" and "for Ryan: Accepted." in reopened["history"][-1]["note"]


def test_an_agent_never_reopens_what_a_person_answered_an_explicit_reject_or_an_approval_that_already_counts():
    client = FakeAuthoringClient()
    for closed in (closed_by(client, "ryan"), closed_by(client, "agent:editor", decision="reject"),
                   closed_by(client, "agent:editor", onInstructionOf="Ryan", quote="Accepted.")):
        with pytest.raises(ReviewError, match="an agent reopens only"):
            rr.reopen_review(client, closed, by="agent:editor", now=T0, agent=True, on_instruction_of="Ryan", quote="Accepted.")
        assert rr.get_review(client, closed)["state"] == "answered"


def test_every_other_hard_gate_keeps_its_behaviour_an_agent_may_approve_it_and_an_agent_reopen_is_refused():
    client = FakeAuthoringClient()
    other = raise_(client, mode="hard_gate")
    assert rr.answer_review(client, other["id"], decision="approve", by="agent:editor", now=T0)["outcome"] == "approved"
    with pytest.raises(ReviewError, match="does not hold a knowledge run's plan"):
        rr.reopen_review(client, other["id"], by="agent:editor", now=T0, agent=True, on_instruction_of="Ryan", quote="Accepted.")


def test_the_reopen_command_reaches_the_library_for_an_operator_and_for_a_signed_in_agent():
    from papyrus_content.command_runner import Principal, StaffReads, run_command
    client = FakeAuthoringClient()
    staff = StaffReads(client=client)
    uncounted = closed_by(client, "agent:editor")
    agent = Principal("staff", "editor", is_agent=True)
    with pytest.raises(Exception, match="gives --on-instruction-of"):
        run_command(agent, "reviews reopen", {"id": uncounted}, staff=staff)
    reopened = run_command(agent, "reviews reopen", {"id": uncounted, "onInstructionOf": "Ryan", "quote": "Accepted."}, staff=staff)
    assert reopened["review"]["state"] == "open"
    answered = closed_by(client, "ryan", decision="reject")
    operator = Principal("staff", "cli", is_operator=True)
    assert run_command(operator, "reviews reopen", {"id": answered}, staff=staff)["review"]["state"] == "open"
