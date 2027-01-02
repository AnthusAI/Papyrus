"""Repeated failures are grouped by cause on Today (features_backend/site/today-attention.feature)."""
from __future__ import annotations

from papyrus_content import today_attention


def _failed(run_id, finished_at, error, reason="procedure_error", responsibility="announce"):
    return {"id": run_id, "outcome": "failed", "outcomeReason": reason, "responsibility": responsibility, "procedureKey": "announce", "errorSummary": error, "finishedAt": finished_at}


def test_repeated_failures_group_by_cause_with_a_count_and_the_first_and_last_time():
    cause = "Lua execution error: Named 'main' procedure execution failed: the site origin is not known for {}"
    runs = [_failed("r1", "2026-12-09T10:00:00Z", cause.format("announcement-8791107adf783a655833158d#x#2121333232503341056#g1")),
            _failed("r2", "2026-12-12T10:00:00Z", cause.format("announcement-982cf1251756daa78909a90c#x#2121333232503341056#g1")),
            _failed("r3", "2026-12-11T10:00:00Z", cause.format("announcement-ef22ecb6059babf82fcaa758#x#2121333232503341056#g1")),
            _failed("r4", "2026-12-10T10:00:00Z", "timed out after 839 s", reason="timed_out", responsibility="translate"),
            {**_failed("r5", "2026-12-10T10:00:00Z", "x"), "outcome": "unknown"}]
    groups = today_attention.failure_groups(runs, "America/New_York", "2026-12-14")
    assert [(group["title"], group["count"]) for group in groups] == [("Announce", 3), ("Translate", 1)], groups
    announce = groups[0]
    assert announce["firstAt"] == "2026-12-09T10:00:00Z" and announce["lastAt"] == "2026-12-12T10:00:00Z" and announce["lastRunId"] == "r2"
    assert "<delivery>" in announce["cause"] and "announcement-" not in announce["cause"]
    assert announce["command"] == "papyrus procedures runs show r2" and sorted(announce["runIds"]) == ["r1", "r2", "r3"]


def test_a_group_that_failed_most_recently_comes_first_even_when_an_older_one_is_larger():
    old_cause = "Lua execution error: Named 'main' procedure execution failed: 'EditorialCheckRun'"
    runs = [_failed(f"old-{number}", f"2026-12-14T10:0{number}:00Z", old_cause, responsibility="announce") for number in range(5)]
    runs.append({**_failed("new-1", "2026-12-25T21:11:00Z", "The site's gated write door refused the create (responsibility_mismatch)", responsibility="assembler"), "procedureKey": "assembler"})
    groups = today_attention.failure_groups(runs, "America/New_York", "2026-12-25")
    assert [(group["procedureKey"], group["count"]) for group in groups] == [("assembler", 1), ("announce", 5)], groups


def _attention_run(run_id, due_at, outcome="failed"):
    return {"id": run_id, "outcome": outcome, "outcomeReason": "procedure_error", "responsibility": "announce", "procedureKey": "announce", "errorSummary": "x", "dueAt": due_at,
            "finishedAt": due_at}


def test_failed_runs_are_listed_newest_first_after_the_runs_whose_outcome_is_unknown():
    runs = [_attention_run("old", "2026-12-14T10:00:00Z"), _attention_run("new", "2026-12-25T21:11:00Z"), _attention_run("middle", "2026-12-20T10:00:00Z"),
            _attention_run("unknown-old", "2026-12-01T10:00:00Z", outcome="unknown")]
    lines = today_attention.needs_attention(runs, [], [], "America/New_York", "2026-12-25")
    assert [line["id"] for line in lines] == ["unknown-old", "new", "middle", "old"]
