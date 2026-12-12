"""ci-local report to ts and python statuses: the edges. features_backend/platform/local-run-posts-required-checks.feature tells the story."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("ci_status", ROOT / "infra" / "pipeline" / "ci_status.py")
ci_status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci_status)

TREE = "e" * 40


def report(**results):
    names = [n for g in ci_status.AGGREGATES.values() for n in g]
    return {"schema": 1, "code_tree": TREE, "base": "", "lock_check": {"ok": True, "mismatches": 0}, "groups": [{"name": n, "result": results.get(n.replace("-", "_"), "pass"), "seconds": 1} for n in names]}


def test_no_group_posts_both_success():
    posted, left = ci_status.statuses(report())
    assert {s.context: s.state for s in posted} == {"ts": "success", "python": "success"} and not left


def test_failure_wins_over_missing_group():
    r = report(ts_test="fail")
    r["groups"] = [g for g in r["groups"] if g["name"] != "ts-misc"]
    posted, _ = ci_status.statuses(r)
    assert {s.context: s.state for s in posted}["ts"] == "failure"


def test_an_unrecognised_result_is_not_a_pass():
    posted, _ = ci_status.statuses(report(python_unit="skipped"))
    assert {s.context: s.state for s in posted}["python"] == "failure"


def test_group_names_in_the_report_cannot_reach_a_description():
    r = report()
    r["groups"].append({"name": "/" + "Users/someone/secret", "result": "fail", "seconds": 1})
    posted, _ = ci_status.statuses(r)
    assert all("someone" not in s.description for s in posted)


def test_description_fits_githubs_limit():
    posted, _ = ci_status.statuses(report(python_behave="fail"))
    assert all(len(s.description) <= 140 for s in posted)


def test_a_report_without_a_tree_is_refused():
    with pytest.raises(ValueError):
        ci_status.load_report(json.dumps({"schema": 1, "code_tree": "nope", "groups": []}))
    with pytest.raises(ValueError):
        ci_status.load_report(json.dumps({"schema": 2, "code_tree": TREE, "groups": []}))


def test_a_short_sha_is_refused_before_anything_is_posted():
    sent = []
    with pytest.raises(ValueError):
        ci_status.post_all("o/r", "abc123", report(), post=lambda *a: sent.append(a))
    assert not sent


def test_ci_local_refuses_report_on_a_dirty_worktree(tmp_path):
    repo = tmp_path / "r"
    (repo / "scripts").mkdir(parents=True)
    (repo / "infra" / "pipeline").mkdir(parents=True)
    for relative in ("scripts/ci-local", "infra/pipeline/ci_status.py", "infra/pipeline/ci_lock_check.py", "infra/pipeline/reuse_green_tests.py", "infra/pipeline/ts-test-seconds.json"):
        (repo / relative).write_text((ROOT / relative).read_text(encoding="utf-8"), encoding="utf-8")
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    git("init", "-q")
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-qm", "x")
    (repo / "uncommitted.txt").write_text("x")
    done = subprocess.run([sys.executable, str(repo / "scripts" / "ci-local"), "--report", str(tmp_path / "out.json"), "--only", "python-checks"], capture_output=True, text=True)
    assert done.returncode != 0 and "refuses to run" in (done.stderr + done.stdout)
    assert not (tmp_path / "out.json").exists()


@pytest.mark.parametrize("lock_check", [None, {"ok": False, "mismatches": 3}, {"mismatches": 0}, "ok"])
def test_a_report_whose_lock_check_did_not_pass_posts_nothing(lock_check):
    r = report()
    r.pop("lock_check")
    if lock_check is not None:
        r["lock_check"] = lock_check
    posted, left = ci_status.statuses(r)
    assert posted == [] and len(left) == 2 and all("lock check" in reason for reason in left)
