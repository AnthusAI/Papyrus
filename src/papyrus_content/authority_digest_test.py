"""The delegated-authority digest (PPY-964ed6): every source is a fake, so nothing reaches GitHub, git or a site."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from . import authority_digest as digest

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
SINCE = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


def fake_run(pulls, statuses, check_runs=None, git_log="", git_files=""):
    """`pulls` is {number: pull}; `statuses` and `check_runs` are keyed by head sha."""
    def run(argv):
        text = " ".join(argv)
        if "search/issues" in text:
            base = text.split("+base:")[1].split("+")[0]
            return json.dumps([{"items": [{"number": n} for n, p in pulls.items() if p["base"]["ref"] == base]}])
        if "/statuses" in text:
            return json.dumps([statuses.get(text.split("/commits/")[1].split("/")[0], [])])
        if "/check-runs" in text:
            return json.dumps([{"check_runs": (check_runs or {}).get(text.split("/commits/")[1].split("/")[0], [])}])
        if "/pulls/" in text:
            return json.dumps(pulls[int(text.rsplit("/", 1)[1])])
        if argv[:2] == ["git", "log"] or "log" in argv:
            return git_log
        if "show" in argv:
            return git_files
        raise AssertionError(text)
    return run


def pull(number, base, merged_at, sha, by="admin"):
    return {"number": number, "title": f"PR {number}", "base": {"ref": base}, "merged_at": merged_at, "head": {"sha": sha}, "merged_by": {"login": by}, "html_url": f"https://x/{number}"}


def status(context, state, at):
    return {"context": context, "state": state, "created_at": at}


def test_a_merge_with_both_required_checks_green_is_not_listed():
    run = fake_run({1: pull(1, "develop", "2026-12-12T10:00:00Z", "a")}, {"a": [status("ts", "success", "2026-12-12T09:00:00Z"), status("python", "success", "2026-12-12T09:30:00Z")]})
    assert digest.merged_without_green_checks(run, "o/r", SINCE, NOW) == []


def test_a_merge_with_a_failed_pending_or_missing_check_is_listed_with_which():
    pulls = {1: pull(1, "develop", "2026-12-12T10:00:00Z", "a"), 2: pull(2, "main", "2026-12-12T11:00:00Z", "b"), 3: pull(3, "develop", "2026-12-12T11:30:00Z", "c")}
    statuses = {"a": [status("ts", "success", "2026-12-12T09:00:00Z"), status("python", "pending", "2026-12-12T09:30:00Z")],
                "b": [status("ts", "failure", "2026-12-12T09:00:00Z"), status("python", "success", "2026-12-12T09:30:00Z")],
                "c": []}
    rows = digest.merged_without_green_checks(fake_run(pulls, statuses), "o/r", SINCE, NOW)
    assert [(r["number"], r["base"], r["checks"]) for r in rows] == [
        (1, "develop", {"python": "pending"}), (2, "main", {"ts": "failure"}), (3, "develop", {"ts": "never reported", "python": "never reported"})]
    assert rows[0]["mergedBy"] == "admin"


def test_a_check_that_turned_green_after_the_merge_does_not_count():
    run = fake_run({1: pull(1, "develop", "2026-12-12T10:00:00Z", "a")}, {"a": [status("ts", "success", "2026-12-12T09:00:00Z"), status("python", "success", "2026-12-12T10:30:00Z")]})
    assert digest.merged_without_green_checks(run, "o/r", SINCE, NOW)[0]["checks"] == {"python": "never reported"}


def test_check_runs_count_as_well_as_statuses():
    run = fake_run({1: pull(1, "develop", "2026-12-12T10:00:00Z", "a")}, {"a": []},
                   {"a": [{"name": "ts", "conclusion": "success", "completed_at": "2026-12-12T09:00:00Z"}, {"name": "python", "conclusion": "success", "completed_at": "2026-12-12T09:00:00Z"}]})
    assert digest.merged_without_green_checks(run, "o/r", SINCE, NOW) == []


def test_a_merge_before_since_is_left_out():
    run = fake_run({1: pull(1, "develop", "2026-12-10T10:00:00Z", "a")}, {})
    assert digest.merged_without_green_checks(run, "o/r", SINCE, NOW) == []


def test_local_runs_since_a_time_and_an_unreadable_line_is_named(tmp_path):
    log = tmp_path / "runs.jsonl"
    log.write_text("\n".join([json.dumps({"at": "2026-12-10T00:00:00Z", "stack": "old"}), json.dumps({"at": "2026-12-12T01:00:00Z", "stack": "new", "changeSet": "cs", "operator": "me", "changes": []}), "not json"]) + "\n")
    rows = digest.local_runs(log, SINCE)
    assert [r["stack"] for r in rows] == ["new", f"unreadable line 3 of {log}"]
    assert digest.local_runs(tmp_path / "none.jsonl", SINCE) == []


def test_allowed_changes_edits_say_whether_the_approvals_file_changed_too():
    line = "abcdef123456\x1fAn Author\x1f2026-12-12T09:00:00+00:00\x1fchore: allow a remove"
    without = digest.allowed_changes_edits(fake_run({}, {}, git_log=line, git_files="infra/pipeline/allowed-changes.json\n"), SINCE)
    with_ = digest.allowed_changes_edits(fake_run({}, {}, git_log=line, git_files="infra/pipeline/allowed-changes.json\ninfra/pipeline/allowed-changes-approvals.json\n"), SINCE)
    assert without[0]["approvalsEdited"] is False and with_[0]["approvalsEdited"] is True and without[0]["sha"] == "abcdef123"


def test_policy_changes_walk_back_to_since():
    class Store:
        records = {1: {"version": 1, "at": "2026-12-01T00:00:00Z", "by": "a", "reason": "old"}, 2: {"version": 2, "at": "2026-12-12T01:00:00Z", "by": "b", "reason": "raise rung"},
                   3: {"version": 3, "at": "2026-12-12T02:00:00Z", "by": "c", "reason": "pause"}}

        def read(self, tenant):
            return type("S", (), {"version": 3})()

        def version_record(self, tenant, version):
            return self.records[version]

    assert [r["version"] for r in digest.policy_changes(Store(), "t", SINCE)] == [2, 3]


def test_the_digest_names_a_source_it_could_not_read_and_renders_markdown(tmp_path):
    def run(argv):
        raise RuntimeError("gh is not signed in")

    def policy(since):
        raise RuntimeError("no site")

    found = digest.build_digest(SINCE, now=NOW, repo="o/r", run=run, log=tmp_path, policy_reader=policy)
    assert "gh is not signed in" in found["adminMerges"]["unavailable"] and "no site" in found["policyChanges"]["unavailable"]
    text = digest.render_markdown(found)
    assert text.startswith("# Delegated authority digest") and "Not available:" in text and "None: every merge" not in text


def test_no_local_says_the_local_sources_were_not_read():
    found = digest.build_digest(SINCE, now=NOW, repo="o/r", run=fake_run({}, {}), local=False)
    assert "unavailable" in found["localChangeSets"] and "unavailable" in found["policyChanges"] and found["adminMerges"]["rows"] == []


def test_since_forms():
    assert digest.parse_since("24h", NOW) == datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
    assert digest.parse_since("2026-12-12", NOW) == datetime(2026, 12, 12, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="--since"):
        digest.parse_since("lately", NOW)
