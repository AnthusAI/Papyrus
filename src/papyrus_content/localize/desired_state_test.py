"""A request left started by a run that never reported back (docs/plans/multilingual-publishing.md)."""
from papyrus_content.localize import desired_state

NOW = 1_800_000_000.0


def started_at(seconds_ago, **fields):
    from datetime import datetime, timezone

    stamp = datetime.fromtimestamp(NOW - seconds_ago, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"state": "started", "updatedAt": stamp, **fields}


def test_a_request_touched_within_the_longest_a_run_may_take_is_still_working():
    assert not desired_state.never_reported(started_at(10 * 60), NOW)


def test_a_request_untouched_past_the_longest_run_and_the_grace_never_reported():
    assert desired_state.never_reported(started_at(17 * 60), NOW)
    assert desired_state.never_reported(started_at(2 * 60 * 60), NOW)


def test_only_a_started_request_can_have_never_reported():
    assert not desired_state.never_reported({**started_at(2 * 60 * 60), "state": "failed"}, NOW)
    assert not desired_state.never_reported(None, NOW)


def test_a_request_with_no_update_time_falls_back_to_when_it_was_requested():
    row = started_at(2 * 60 * 60)
    row["requestedAt"], row["updatedAt"] = row.pop("updatedAt"), None
    assert desired_state.never_reported(row, NOW)


def test_the_time_a_run_may_take_is_the_automations_limit_with_its_grace():
    from papyrus_content.automations import MAX_TIMEOUT_SECONDS

    assert desired_state.SECONDS_A_RUN_MAY_TAKE_WITH_GRACE == MAX_TIMEOUT_SECONDS + 120
