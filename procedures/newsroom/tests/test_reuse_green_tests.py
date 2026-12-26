"""Reusing a green tests run on an identical tree: the decision, the trust filter and the workflow wiring.

Nothing here calls GitHub. features/ci-reuse-green-tests.feature tells the same story in prose.
"""
from __future__ import annotations

import importlib.util
import threading
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("reuse", ROOT / "infra" / "pipeline" / "reuse_green_tests.py")
reuse = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reuse)

TREE = "a" * 40
OTHER = "b" * 40


def run(id, tree, conclusion="success"):
    return {"id": id, "tree": tree, "conclusion": conclusion, "url": f"https://x/{id}"}


def test_match_found_reuses_newest_green_run_on_the_same_tree():
    match, _ = reuse.decide(TREE, [run(3, OTHER), run(2, TREE), run(1, TREE)], current_run_id=9)
    assert match["id"] == 2


def test_no_match_runs_everything():
    match, why = reuse.decide(TREE, [run(1, OTHER)], current_run_id=9)
    assert match is None and "no earlier run" in why


def test_failed_run_on_the_same_tree_is_never_reused():
    match, why = reuse.decide(TREE, [run(1, TREE, "failure"), run(2, TREE, "cancelled")], current_run_id=9)
    assert match is None and "did not succeed" in why


def test_a_green_run_after_a_failed_one_on_the_same_tree_is_reused():
    match, _ = reuse.decide(TREE, [run(2, TREE, "failure"), run(1, TREE)], current_run_id=9)
    assert match["id"] == 1


def test_the_current_run_is_never_its_own_match():
    assert reuse.decide(TREE, [run(9, TREE)], current_run_id="9")[0] is None


def test_no_candidates_and_bad_tree_run_everything():
    assert reuse.decide(TREE, [])[0] is None
    assert reuse.decide("", [run(1, TREE)])[0] is None
    assert reuse.decide("not-a-hash", [run(1, "not-a-hash")])[0] is None


def test_lookup_error_runs_everything(monkeypatch, tmp_path):
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_RUN_ID", "9")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    def boom(*args):
        raise RuntimeError("api down")

    monkeypatch.setattr(reuse, "gh_json", boom)
    monkeypatch.chdir(ROOT)
    assert reuse.main() == 0
    assert "reused=false" in out.read_text()


def test_every_earlier_run_is_looked_up_side_by_side_and_the_newest_match_wins(monkeypatch, tmp_path):
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_RUN_ID", "9")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.chdir(ROOT)
    tree_under_test = reuse.local_code_tree()
    tree_each_run_vouched_for = {9: tree_under_test, 5: OTHER, 4: tree_under_test, 3: tree_under_test, 2: tree_under_test}
    job_lookups_in_flight, most_job_lookups_at_once = 0, 0
    lookup_count_lock = threading.Lock()
    every_lookup_has_started = threading.Barrier(3, timeout=10)

    def github(path):
        nonlocal job_lookups_in_flight, most_job_lookups_at_once
        if "/workflows/" in path:
            return {
                "workflow_runs": [
                    {"id": run_id, "conclusion": "success", "event": "push", "head_branch": "develop", "html_url": f"https://x/{run_id}"}
                    for run_id in (9, 5, 4, 3)
                ]
                + [{"id": 2, "conclusion": "success", "event": "push", "head_branch": "feature", "html_url": "https://x/2"}]
            }
        run_id = int(path.split("/runs/")[1].split("/")[0])
        with lookup_count_lock:
            job_lookups_in_flight += 1
            most_job_lookups_at_once = max(most_job_lookups_at_once, job_lookups_in_flight)
        every_lookup_has_started.wait()
        with lookup_count_lock:
            job_lookups_in_flight -= 1
        return {"jobs": [{"name": f"tested-tree {tree_each_run_vouched_for[run_id]}", "conclusion": "success"}]}

    monkeypatch.setattr(reuse, "gh_json", github)
    assert reuse.main() == 0
    assert "reused=true" in out.read_text()
    assert most_job_lookups_at_once == 3


def test_tree_comes_only_from_a_successful_tested_tree_job():
    ok = {"name": f"tested-tree {TREE}", "conclusion": "success"}
    assert reuse.tree_from_jobs([{"name": "ts", "conclusion": "success"}, ok]) == TREE
    assert reuse.tree_from_jobs([{"name": f"tested-tree {TREE}", "conclusion": "skipped"}]) is None
    assert reuse.tree_from_jobs([{"name": f"tested-tree {TREE}", "conclusion": "failure"}]) is None
    assert reuse.tree_from_jobs([{"name": "tested-tree zzz", "conclusion": "success"}]) is None


def test_fork_pull_requests_and_other_branches_are_not_trusted():
    repo = "o/r"
    assert reuse.is_trusted({"event": "push", "head_branch": "develop"}, repo)
    assert reuse.is_trusted({"event": "push", "head_branch": "main"}, repo)
    assert not reuse.is_trusted({"event": "push", "head_branch": "feature"}, repo)
    assert reuse.is_trusted({"event": "pull_request", "head_repository": {"full_name": repo}}, repo)
    assert not reuse.is_trusted({"event": "pull_request", "head_repository": {"full_name": "fork/r"}}, repo)
    assert not reuse.is_trusted({"event": "workflow_dispatch"}, repo)


def test_workflow_wiring():
    tests = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text())
    jobs = tests["jobs"]
    shards = ("ts-check", "ts-build", "ts-misc", "ts-test", "python-checks", "python-unit", "python-behave")
    for name in shards:
        assert jobs[name]["needs"] == "reuse"
        assert jobs[name]["if"] == "needs.reuse.outputs.reused != 'true'"
    # `ts` and `python` stay as aggregates: they wait for every shard, so each keeps its name and fails if any shard fails.
    assert set(jobs["ts"]["needs"]) == {"reuse", "ts-check", "ts-build", "ts-misc", "ts-test"}
    assert set(jobs["python"]["needs"]) == {"reuse", "python-checks", "python-unit", "python-behave"}
    for name in ("ts", "python"):
        # Never skipped: a skipped check passes a required one (PPY-173f00). A reuse passes the job; a failed reuse fails it.
        assert jobs[name]["if"] == "${{ !cancelled() }}"
        step = jobs[name]["steps"][0]
        assert step["env"]["REUSE"] == "${{ needs.reuse.result }}" and step["env"]["REUSED"] == "${{ needs.reuse.outputs.reused }}"
        assert 'if [ "$REUSE" = success ] && [ "$REUSED" = true ]; then' in step["run"]
    assert set(jobs["record"]["needs"]) == {"reuse", "ts", "python"}
    assert jobs["record"]["name"].startswith("tested-tree ")
    assert jobs["reuse"]["permissions"] == {"contents": "read", "actions": "read"}
    assert tests["concurrency"]["group"] == "tests-${{ github.workflow }}-${{ github.ref }}"
    assert tests["concurrency"]["cancel-in-progress"] == "${{ github.base_ref != 'main' }}"   # a release pull request run is never cancelled
    assert [jobs[name]["name"] for name in ("ts", "python")] == ["ts (hosted)", "python (hosted)"]
    deploy = yaml.safe_load((ROOT / ".github/workflows/stack-deploy.yml").read_text())["jobs"]
    assert deploy["tests"]["permissions"]["statuses"] == "read"
    assert "tests" in deploy["deploy"]["needs"]


# ---- waiting for an older run that is testing the same tree now ----

TESTS = reuse.KINDS["tests"]
SMOKE = reuse.KINDS["smoke"]


def in_progress_runs(*runs):
    return lambda path: {"workflow_runs": list(runs)} if "status=in_progress" in path else (_ for _ in ()).throw(AssertionError(path))


def push_run(id, sha="s" * 40, branch="develop"):
    return {"id": id, "event": "push", "head_branch": branch, "head_sha": sha, "html_url": f"https://x/{id}"}


def test_only_older_push_runs_on_the_same_tree_are_waited_for():
    runs = [
        push_run(5, "a1" * 20),  # older, same tree
        push_run(6, "b2" * 20),  # older, other tree
        push_run(20),  # newer than this run: it would wait for us, never the other way round
        push_run(7, "a1" * 20, branch="feature"),  # not a trusted branch
        {**push_run(8, "a1" * 20), "event": "pull_request"},  # a merge nobody can name yet
    ]
    trees = {"a1" * 20: TREE, "b2" * 20: OTHER, "s" * 40: TREE}
    found = reuse.older_runs_in_progress("o/r", 9, TREE, TESTS, github=in_progress_runs(*runs), tree_of=trees.__getitem__)
    assert [run["id"] for run in found] == [5, 5]  # one per watched workflow (tests and release) that lists it
    assert len(reuse.older_runs_in_progress("o/r", 9, TREE, SMOKE, github=in_progress_runs(*runs), tree_of=trees.__getitem__)) == 1


def waiting_github(states):
    """states: the answers for run 5 in order, as (status, job names with their conclusion)."""
    calls = iter(states)
    current = {}

    def github(path):
        if path.endswith("/jobs?per_page=100"):
            return {"jobs": [{"name": name, "conclusion": conclusion} for name, conclusion in current["jobs"]]}
        status, jobs = next(calls)
        current["jobs"] = jobs
        return {"status": status, "html_url": "https://x/5"}

    return github


def test_a_waiting_run_reuses_the_run_that_passes():
    github = waiting_github([("in_progress", []), ("in_progress", [("ts", "success")]), ("in_progress", [(f"tested-tree {TREE}", "success")])])
    sleeps = []
    found = reuse.wait_for_tree("o/r", [push_run(5)], TREE, TESTS, github=github, sleep=sleeps.append, clock=lambda: 0)
    assert found == {"id": "5", "url": "https://x/5"}
    assert sleeps == [reuse.POLL_SECONDS, reuse.POLL_SECONDS]


def test_a_run_inside_the_release_workflow_counts_through_its_caller_job_name():
    github = waiting_github([("in_progress", [(f"tests / tested-tree {TREE}", "success")])])
    assert reuse.wait_for_tree("o/r", [push_run(5)], TREE, TESTS, github=github, sleep=lambda s: None, clock=lambda: 0)["id"] == "5"
    github = waiting_github([("in_progress", [(f"smoke / smoked-tree {TREE}", "success")])])
    assert reuse.wait_for_tree("o/r", [push_run(5)], TREE, SMOKE, github=github, sleep=lambda s: None, clock=lambda: 0)["id"] == "5"
    # A tested tree is not a smoked tree.
    github = waiting_github([("completed", [(f"tests / tested-tree {TREE}", "success")])])
    assert reuse.wait_for_tree("o/r", [push_run(5)], TREE, SMOKE, github=github, sleep=lambda s: None, clock=lambda: 0) is None


def test_a_run_that_ends_without_passing_is_not_reused():
    github = waiting_github([("in_progress", []), ("completed", [("ts", "failure")])])
    assert reuse.wait_for_tree("o/r", [push_run(5)], TREE, TESTS, github=github, sleep=lambda s: None, clock=lambda: 0) is None


def test_the_wait_is_limited():
    ticks = iter(range(0, 10_000_000, 400))
    github = waiting_github([("in_progress", [])] * 100)
    slept = []
    assert reuse.wait_for_tree("o/r", [push_run(5)], TREE, TESTS, github=github, sleep=slept.append, clock=lambda: next(ticks)) is None
    assert len(slept) <= reuse.WAIT_LIMIT_SECONDS // 400 + 1


def test_main_waits_for_an_older_run_and_reuses_it(monkeypatch, tmp_path):
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_RUN_ID", "9")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.chdir(ROOT)
    tree_under_test = reuse.local_code_tree()

    def github(path):
        if "status=success" in path:
            return {"workflow_runs": []}
        if "status=in_progress" in path:
            return {"workflow_runs": [push_run(5, "c3" * 20)] if "/tests.yml/" in path else []}
        if path.startswith("repos/o/r/git/commits/"):
            return {"tree": {"sha": "t" * 40}}
        if path.startswith("repos/o/r/git/trees/"):
            return {"tree": head_entries()}
        if path.endswith("/jobs?per_page=100"):
            return {"jobs": [{"name": f"tested-tree {tree_under_test}", "conclusion": "success"}]}
        return {"status": "in_progress", "html_url": "https://x/5"}

    monkeypatch.setattr(reuse, "gh_json", github)
    assert reuse.main([]) == 0
    assert "reused=true" in out.read_text()


def test_main_runs_everything_when_the_older_run_does_not_pass(monkeypatch, tmp_path):
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_RUN_ID", "9")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.chdir(ROOT)
    tree_under_test = reuse.local_code_tree()

    def github(path):
        if "status=success" in path:
            return {"workflow_runs": []}
        if "status=in_progress" in path:
            return {"workflow_runs": [push_run(5, "c3" * 20)] if "/tests.yml/" in path else []}
        if path.startswith("repos/o/r/git/commits/"):
            return {"tree": {"sha": "t" * 40}}
        if path.startswith("repos/o/r/git/trees/"):
            return {"tree": head_entries()}
        if path.endswith("/jobs?per_page=100"):
            return {"jobs": [{"name": "ts", "conclusion": "failure"}]}
        return {"status": "completed", "html_url": "https://x/5"}

    monkeypatch.setattr(reuse, "gh_json", github)
    assert reuse.main([]) == 0
    assert "reused=false" in out.read_text()


def test_nothing_in_progress_means_no_wait(monkeypatch, tmp_path):
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_RUN_ID", "9")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(reuse, "gh_json", lambda path: {"workflow_runs": []})
    monkeypatch.setattr(reuse, "wait_for_tree", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not wait")))
    assert reuse.main([]) == 0
    assert "reused=false" in out.read_text()


def test_the_smoke_kind_looks_at_pull_request_smoke_runs_and_release_runs():
    assert SMOKE.lookup_workflows == ("package-smoke.yml", "release.yml")
    assert SMOKE.job_prefix == "smoked-tree "
    pattern = reuse.tree_job_pattern(SMOKE.job_prefix)
    assert reuse.tree_from_jobs([{"name": f"smoke / smoked-tree {TREE}", "conclusion": "success"}], pattern) == TREE
    assert reuse.tree_from_jobs([{"name": f"smoked-tree {TREE}", "conclusion": "success"}], pattern) == TREE
    assert reuse.tree_from_jobs([{"name": f"tested-tree {TREE}", "conclusion": "success"}], pattern) is None


def test_smoke_workflow_wiring():
    smoke = yaml.safe_load((ROOT / ".github/workflows/package-smoke.yml").read_text())["jobs"]
    for name in ("smoke", "consumer-site-build"):
        assert smoke[name]["needs"] == "reuse"
        assert smoke[name]["if"] == "needs.reuse.outputs.reused != 'true'"
    # The two cheap jobs read the registry and the pins, so they run every time.
    for name in ("cli-clean-install", "github-tarball-pins"):
        assert "needs" not in smoke[name] and "if" not in smoke[name]
    assert set(smoke["record"]["needs"]) == {"reuse", "smoke", "consumer-site-build", "cli-clean-install", "github-tarball-pins"}
    assert smoke["record"]["name"].startswith("smoked-tree ")
    assert smoke["reuse"]["permissions"] == {"contents": "read", "actions": "read"}
    assert "--kind smoke" in smoke["reuse"]["steps"][1]["run"]
    release = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]
    assert release["smoke"]["permissions"]["actions"] == "read"
    # A release does not wait for GitHub-hosted tests or the smoke run (Ryan, 2026-12-12); it waits for the local gate's result for its tree (Ryan, 2026-12-26).
    assert release["release"]["needs"] == "gate"
    assert "tests" not in release


def test_the_publishing_job_caches_npm_downloads_but_never_node_modules():
    release = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]["release"]
    setup_node = next(step for step in release["steps"] if step.get("uses", "").startswith("actions/setup-node"))
    assert setup_node["with"]["cache"] == "npm"
    assert not any(step.get("uses", "").startswith("actions/cache") or "node-deps" in step.get("uses", "") for step in release["steps"])
    assert any(step.get("run") == "npm ci" for step in release["steps"])


def head_entries():
    """HEAD's top-level entries as the git trees API lists them."""
    out = reuse.subprocess.run(["git", "ls-tree", "-z", "HEAD"], cwd=ROOT, check=True, capture_output=True).stdout.decode()
    entries = []
    for line in filter(None, out.split("\0")):
        meta, name = line.split("\t", 1)
        mode, kind, sha = meta.split(" ")
        entries.append({"path": name, "mode": mode, "type": kind, "sha": sha})
    return entries


def test_the_reuse_key_is_the_tree_without_the_board(monkeypatch):
    monkeypatch.chdir(ROOT)
    plain = reuse.subprocess.run(["git", "rev-parse", "HEAD^{tree}"], check=True, capture_output=True, text=True).stdout.strip()
    without = reuse.subprocess.run(["git", "mktree"], input="".join(
        f"{e['mode']} {e['type']} {e['sha']}\t{e['path']}\n" for e in head_entries() if e["path"] != "project"),
        check=True, capture_output=True, text=True).stdout.strip()
    assert reuse.local_code_tree() == without   # git's own hash of the tree without project/
    assert reuse.git_tree_hash([(e["mode"], e["sha"], e["path"]) for e in head_entries()]) == plain


def test_a_board_only_commit_keeps_the_key_and_a_code_change_does_not():
    code = [("100644", "a" * 40, "README.md"), ("040000", "b" * 40, "src")]
    board_a, board_b = ("040000", "c" * 40, "project"), ("040000", "d" * 40, "project")
    assert reuse.code_tree([*code, board_a]) == reuse.code_tree([*code, board_b])
    assert reuse.code_tree([("100644", "e" * 40, "README.md"), code[1], board_a]) != reuse.code_tree([*code, board_a])


def test_a_commit_tree_read_through_the_api_gets_the_same_key(monkeypatch):
    monkeypatch.chdir(ROOT)
    answers = {"repos/o/r/git/commits/x": {"tree": {"sha": "t" * 40}}, f"repos/o/r/git/trees/{'t' * 40}": {"tree": head_entries()}}
    monkeypatch.setattr(reuse, "gh_json", answers.__getitem__)
    assert reuse.commit_tree("o/r", "x") == reuse.local_code_tree()
