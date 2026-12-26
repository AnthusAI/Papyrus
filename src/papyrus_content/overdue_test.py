import re
from datetime import datetime, timezone
from pathlib import Path

from papyrus_content import overdue

WAKE_QUEUE = Path(__file__).resolve().parents[2] / "amplify" / "agents" / "wake-queue.ts"
RUNNER = Path(__file__).resolve().parent / "procedure_runner.py"


def test_the_flag_id_is_one_per_record_and_due_time():
    first = overdue.flag_id("Delivery", "d1", "2026-11-19T09:00:00Z")
    assert first == overdue.flag_id("Delivery", "d1", "2026-11-19T09:00:00Z")
    assert first != overdue.flag_id("Delivery", "d1", "2026-11-19T10:00:00Z")
    assert first != overdue.flag_id("Delivery", "d2", "2026-11-19T09:00:00Z")
    assert re.match(r"^[a-z0-9][a-z0-9._-]{0,127}$", first)


def test_the_limits_are_the_wake_queues():
    text = WAKE_QUEUE.read_text(encoding="utf-8")
    number = lambda name: int(re.search(rf"export const {name} = (\d+);", text).group(1))  # noqa: E731
    assert number("RUNNER_TIMEOUT_SECONDS") == overdue.RUNNER_TIMEOUT_SECONDS
    assert number("RUNNER_RECORDING_MARGIN_SECONDS") == overdue.RECORDING_MARGIN_SECONDS
    assert number("WAKE_MAXIMUM_RECEIVES") == overdue.MAXIMUM_RECEIVES
    assert f"SECONDS_KEPT_FOR_RECORDING = {overdue.RECORDING_MARGIN_SECONDS}" in RUNNER.read_text(encoding="utf-8")


def test_settled_before_is_the_queue_limits_earlier():
    now = datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)
    assert overdue.settled_before(now) == "2026-11-19T11:28:00Z"


class OneRecord:
    def __init__(self, rows):
        self.rows = rows

    def get_record(self, model, record_id):
        return self.rows.get((model, record_id))


NOW = datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)


def timer_request(row):
    return {"wakeKey": f"deliver|{row['id']}|{row['dueAt']}|due", "trigger": {"kind": "follow-up", "summary": f"{row['id']} was waiting until {row['dueAt']}"}}


def test_wake_now_sends_the_timers_own_key_once_and_says_who_and_why():
    import pytest

    rows = {("Delivery", "d1"): {"id": "d1", "dueAt": "2026-11-19T09:00:00Z", "dueKey": "due", "releaseAt": "2026-11-19T09:00:00Z"}}
    sent = []
    result = overdue.wake_now(OneRecord(rows), kind="Delivery", record_id="d1", reason="The email did not go out", by="ada@example.test",
                              wake_requests={"Delivery": timer_request}, send=sent.append, now=NOW)
    (request,) = sent
    assert request["wakeKey"] == result["wakeKey"] == "deliver|d1|2026-11-19T09:00:00Z|due"
    assert request["trigger"]["poke"] == {"kind": "wake_overdue", "by": "ada@example.test", "reason": "The email did not go out", "at": "2026-11-19T12:00:00Z",
                                          "repeats": "deliver|d1|2026-11-19T09:00:00Z|due"}
    assert request["trigger"]["summary"].startswith("ada@example.test woke it now (The email did not go out); this repeats: d1 was waiting until")
    for kind, record_id, reason, code in (("Delivery", "d1", " ", "invalid_input"), ("Item", "d1", "r", "invalid_input"), ("Delivery", "missing", "r", "not_found")):
        with pytest.raises(overdue.OverdueWakeError) as refused:
            overdue.wake_now(OneRecord(rows), kind=kind, record_id=record_id, reason=reason, by="x", wake_requests={"Delivery": timer_request},
                             send=sent.append, now=NOW)
        assert refused.value.code == code
    assert len(sent) == 1


def test_only_an_overdue_record_is_woken():
    assert overdue.is_overdue("Delivery", {"dueAt": "2026-11-19T11:28:00Z"}, NOW)
    assert not overdue.is_overdue("Delivery", {"dueAt": "2026-11-19T11:29:00Z"}, NOW)
    assert not overdue.is_overdue("Delivery", {"id": "d"}, NOW)
    assert overdue.is_overdue("ReviewRequest", {"state": "open", "dueAt": "2026-11-19T09:00:00Z"}, NOW)
    assert not overdue.is_overdue("ReviewRequest", {"state": "answered", "dueAt": "2026-11-19T09:00:00Z"}, NOW)


def test_a_site_that_names_no_timers_is_refused_when_a_wake_is_built():
    import pytest

    requests = overdue.site_timer_wake_requests({}, appsync_endpoint="https://example.test/graphql")
    with pytest.raises(overdue.OverdueWakeError) as refused:
        requests["Delivery"]({"id": "d1", "dueAt": "2026-11-19T09:00:00Z"})
    assert refused.value.code == "service_unavailable" and "PAPYRUS_AGENT_PUBLICATION_ID" in refused.value.message


HARD_READY = {"id": "d1", "dueAt": "2026-11-19T09:00:00Z", "approval": "hard", "state": "ready", "version": 1, "approvedVersion": None}


def test_a_hard_review_delivery_past_its_lock_says_it_waits_for_a_person_and_names_the_release():
    entry = overdue.shown("Delivery", HARD_READY)
    assert entry["awaitingPerson"] is True and entry["waitingFor"] == "waiting for a person's approval"
    assert "nothing ran" not in entry["shown"]
    assert "papyrus announcements release d1" in entry["shown"] and entry["approveCommand"] == "papyrus announcements release d1"


def test_a_delivery_that_is_not_waiting_on_an_approval_still_says_nothing_ran():
    for row in ({**HARD_READY, "approval": "soft"}, {**HARD_READY, "approvedVersion": 1}, {**HARD_READY, "lockedAt": "2026-11-19T08:55:00Z"}, {**HARD_READY, "state": "blocked"}):
        entry = overdue.shown("Delivery", row)
        assert entry["awaitingPerson"] is False and entry["shown"].endswith("and nothing ran"), row


NOW_FOR_AGE = datetime(2026, 12, 24, 6, 0, tzinfo=timezone.utc)


def test_a_post_older_than_48_hours_that_no_person_released_is_left_for_a_person_whatever_its_moved_release_time():
    post = {"id": "d", "channel": "x", "createdAt": "2026-12-09T05:55:17Z", "dueAt": "2026-12-24T01:19:00Z", "approvedBy": "system"}
    assert overdue.left_for_a_person("Delivery", post, NOW_FOR_AGE)
    assert not overdue.left_for_a_person("Delivery", {**post, "approvedBy": "editor@example.org"}, NOW_FOR_AGE)
    assert not overdue.left_for_a_person("Delivery", {**post, "createdAt": "2026-12-23T12:00:00Z"}, NOW_FOR_AGE)


def test_an_email_is_as_old_as_the_time_it_was_due_and_a_soft_review_is_never_left():
    issue = {"id": "e", "channel": "email", "createdAt": "2026-12-23T00:00:00Z", "dueAt": "2026-12-16T12:00:00Z", "approvedBy": None}
    assert overdue.left_for_a_person("Delivery", issue, NOW_FOR_AGE)
    assert not overdue.left_for_a_person("Delivery", {**issue, "dueAt": "2026-12-24T01:00:00Z"}, NOW_FOR_AGE)
    assert not overdue.left_for_a_person("ReviewRequest", issue, NOW_FOR_AGE)


def test_recover_raises_the_flag_for_a_delivery_left_for_a_person_and_sends_no_wake(monkeypatch):
    old = {"id": "announcement-1#x#a#g1", "channel": "x", "createdAt": "2026-12-09T05:55:17Z", "dueAt": "2026-12-24T01:19:00Z", "approvedBy": "system", "state": "ready", "approval": "soft"}
    fresh = {**old, "id": "announcement-2#x#a#g1", "createdAt": "2026-12-24T00:00:00Z"}
    monkeypatch.setattr(overdue, "overdue_deliveries", lambda client, now: [old, fresh])
    monkeypatch.setattr(overdue, "overdue_review_deadlines", lambda client, now: [])
    flags, sent = [], []
    monkeypatch.setattr("papyrus_content.review_requests.raise_review", lambda client, **kwargs: flags.append(kwargs["subject"]["id"]))
    client = type("Client", (), {"get_record": lambda self, model, record_id: None})()
    found = overdue.recover(client, deliveries=None, wake_request=lambda row: {"wakeKey": f"timer|{row['id']}"}, send=sent.append, review_deadline_wake_request=None, now=NOW_FOR_AGE)
    assert sent == [{"wakeKey": "timer|announcement-2#x#a#g1"}] and flags == [old["id"], fresh["id"]]
    assert [entry.get("leftForAPerson") for entry in found] == [True, None]
