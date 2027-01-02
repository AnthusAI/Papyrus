#!/usr/bin/env python3
"""Reuse a green `tests` run when the code under test is byte-identical (same git tree).

The tests workflow runs on a pull request, on develop after the merge, on the release pull request and again on main inside
stack-deploy. When the tree being tested equals the tree of an earlier successful run, the heavy jobs are skipped and the run says which
earlier run it relied on. Any doubt (no match, a failed run, a lookup error) means the full suite runs.

Each tests run ends with a job named `tested-tree <sha>` that only succeeds when every test job passed or was itself justified by a reuse,
so the tree a run vouched for can be read back from the jobs API without artifacts.

A push to develop and the release pull request for it start within a minute of each other, so the earlier run is usually still going when
the later one asks. A run that finds an OLDER run still in progress on the same tree waits for it (up to WAIT_LIMIT_SECONDS) and reuses it if
it passes; the older run never waits for a newer one, so two runs cannot wait for each other. If it fails, or the wait runs out, the full suite runs.

The same script serves the package smoke test (`--kind smoke`): its jobs are named `smoked-tree <sha>` and the earlier runs it looks at are
the package-smoke pull request runs and the Release workflow's runs.

The tree is the CODE tree: the commit's tree without the top-level `project/` directory (the Kanbus board). tests.yml ignores project/**
on every trigger, so no test reads it, and a board-only commit on develop leaves the code tree, and so the reuse key, unchanged. That is what
lets the release pull request, whose head is develop, reuse its own green run after other sessions push board-only commits to develop
(PPY-173f00). The key is git's own tree hash of the remaining entries (the hash `git mktree` would give), so a commit with no project/
directory keys on its plain tree.

Usage (from the checkout under test):  python3 infra/pipeline/reuse_green_tests.py [--kind tests|smoke]
Environment: GH_TOKEN (actions: read), GITHUB_REPOSITORY, GITHUB_RUN_ID, GITHUB_OUTPUT, GITHUB_STEP_SUMMARY.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from typing import NamedTuple

TRUSTED_PUSH_BRANCHES = {"develop", "main"}
#: Top-level entries that never affect a test result: tests.yml ignores them (paths-ignore) on every trigger.
NOT_CODE = frozenset({"project"})
SIMULTANEOUS_JOB_LOOKUPS = 16
POLL_SECONDS = 20
WAIT_LIMIT_SECONDS = 20 * 60


class Kind(NamedTuple):
    """What one caller vouches for: the job its runs end with, the workflows whose finished runs are looked up, and the workflows whose running runs are waited for."""

    job_prefix: str
    lookup_workflows: tuple[str, ...]
    watch_workflows: tuple[str, ...]
    lookup_runs: int


KINDS = {
    "tests": Kind("tested-tree ", ("tests.yml",), ("tests.yml", "release.yml"), 100),
    "smoke": Kind("smoked-tree ", ("package-smoke.yml", "release.yml"), ("release.yml",), 30),
}
WORKFLOW = KINDS["tests"].lookup_workflows[0]
JOB_PREFIX = KINDS["tests"].job_prefix


def tree_job_pattern(job_prefix: str) -> re.Pattern:
    """`tested-tree <sha>`, or `<caller job> / tested-tree <sha>` when the workflow ran inside another through workflow_call."""
    return re.compile(r"^(?:[\w-]+ / )?" + re.escape(job_prefix) + r"([0-9a-f]{40})$")


TREE_JOB = tree_job_pattern(JOB_PREFIX)


def is_trusted(run: dict, repo: str) -> bool:
    """Only runs whose workflow file came from this repository: pushes to develop/main, or pull requests from branches in the same repo.

    A fork's pull request runs the fork's copy of the workflow, which could claim any tree.
    """
    if run.get("event") == "push":
        return run.get("head_branch") in TRUSTED_PUSH_BRANCHES
    if run.get("event") == "pull_request":
        head = (run.get("head_repository") or {}).get("full_name")
        return head == repo
    return False


def tree_from_jobs(jobs: list[dict], pattern: re.Pattern = TREE_JOB) -> str | None:
    """The tree a run vouched for: the successful `tested-tree <sha>` job, else None."""
    for job in jobs:
        match = pattern.match(job.get("name") or "")
        if match and job.get("conclusion") == "success":
            return match.group(1)
    return None


def decide(tree: str, candidates: list[dict], current_run_id: str | int | None = None) -> tuple[dict | None, str]:
    """candidates: [{id, conclusion, tree, url?}], newest first. Returns (the run to reuse or None, why)."""
    if not re.fullmatch(r"[0-9a-f]{40}", tree or ""):
        return None, "no valid tree hash for the code under test"
    seen_failed = False
    for run in candidates:
        if str(run.get("id")) == str(current_run_id):
            continue
        if run.get("tree") != tree:
            continue
        if run.get("conclusion") != "success":
            seen_failed = True
            continue
        return run, f"run {run.get('id')} passed on the same tree"
    if seen_failed:
        return None, "the only runs on this tree did not succeed"
    return None, "no earlier run tested this tree"


def gh_json(*args: str):
    out = subprocess.run(["gh", "api", *args], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def git_tree_hash(entries: list[tuple[str, str, str]]) -> str:
    """Git's object hash of a tree with these top-level (mode, sha, name) entries, in the order git keeps them."""
    body = b"".join(f"{int(mode, 8):o} {name}".encode() + b"\0" + bytes.fromhex(sha) for mode, sha, name in entries)
    return hashlib.sha1(b"tree %d\0" % len(body) + body).hexdigest()


def code_tree(entries: list[tuple[str, str, str]]) -> str:
    """The reuse key: the tree without NOT_CODE (see the module docstring)."""
    return git_tree_hash([entry for entry in entries if entry[2] not in NOT_CODE])


def local_code_tree() -> str:
    """The code tree of the checkout under test (HEAD)."""
    out = subprocess.run(["git", "ls-tree", "-z", "HEAD"], check=True, capture_output=True).stdout.decode()
    entries = []
    for line in filter(None, out.split("\0")):
        meta, name = line.split("\t", 1)
        mode, _type, sha = meta.split(" ")
        entries.append((mode, sha, name))
    return code_tree(entries)


def commit_tree(repo: str, sha: str) -> str:
    """The code tree of a commit, read through the API (the commit's top-level tree entries)."""
    tree = gh_json(f"repos/{repo}/git/commits/{sha}")["tree"]["sha"]
    listing = gh_json(f"repos/{repo}/git/trees/{tree}")
    if listing.get("truncated"):
        raise RuntimeError("tree listing truncated")
    return code_tree([(entry["mode"], entry["sha"], entry["path"]) for entry in listing["tree"]])


def older_runs_in_progress(repo: str, run_id: str | int, tree: str, kind: Kind, github=None, tree_of=None) -> list[dict]:
    """Runs of the watched workflows that are running now, started before this one, on a trusted branch push whose commit has the tree under test.

    Only older runs: a run never waits for one that started after it, so two runs that each see the other do not wait for each other.
    A pull request run is not looked at (its tested tree is a merge no one can name before it is built); the push runs are what the release pull request duplicates.
    """
    github = github or gh_json
    tree_of = tree_of or (lambda sha: commit_tree(repo, sha))
    found: list[dict] = []
    for workflow in kind.watch_workflows:
        runs = github(f"repos/{repo}/actions/workflows/{workflow}/runs?status=in_progress&per_page=30")["workflow_runs"]
        for run in runs:
            if int(run["id"]) >= int(run_id) or run.get("event") != "push" or run.get("head_branch") not in TRUSTED_PUSH_BRANCHES:
                continue
            if tree_of(run["head_sha"]) == tree:
                found.append(run)
    return found


def wait_for_tree(repo: str, runs: list[dict], tree: str, kind: Kind, github=None, sleep=time.sleep, clock=time.monotonic) -> dict | None:
    """Wait for one of the runs to vouch for the tree. Returns {id, url} of the first that does, or None when each ended without, or the wait ran out."""
    github = github or gh_json
    pattern = tree_job_pattern(kind.job_prefix)
    deadline = clock() + WAIT_LIMIT_SECONDS
    pending = {str(run["id"]): run for run in runs}
    while pending:
        for run_id, run in list(pending.items()):
            current = github(f"repos/{repo}/actions/runs/{run_id}")
            jobs = github(f"repos/{repo}/actions/runs/{run_id}/jobs?per_page=100")["jobs"]
            if tree_from_jobs(jobs, pattern) == tree:
                return {"id": run_id, "url": current.get("html_url") or run.get("html_url", "")}
            if current.get("status") == "completed":
                del pending[run_id]
        if not pending or clock() >= deadline:
            return None
        sleep(POLL_SECONDS)
    return None


def candidates_newest_first(runs: list[dict], repo: str, pattern: re.Pattern = TREE_JOB) -> list[dict]:
    """The tree each run vouched for, in the order the runs were given.

    One request per run, sent side by side: a pull request usually has no earlier run on its tree, so every run is looked at, and
    looking at them one after another held every test job back for about two minutes.
    """

    def candidate_for(run: dict) -> dict:
        jobs = gh_json(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]
        return {"id": run["id"], "conclusion": run["conclusion"], "tree": tree_from_jobs(jobs, pattern), "url": run["html_url"]}

    with concurrent.futures.ThreadPoolExecutor(max_workers=SIMULTANEOUS_JOB_LOOKUPS) as lookups:
        return list(lookups.map(candidate_for, runs))


def write(path_var: str, text: str) -> None:
    path = os.environ.get(path_var)
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    kind_name = argv[argv.index("--kind") + 1] if "--kind" in argv else "tests"
    kind = KINDS[kind_name]
    pattern = tree_job_pattern(kind.job_prefix)
    tree = local_code_tree()
    reused, why, url = False, "", ""
    try:
        repo, run_id = os.environ["GITHUB_REPOSITORY"], os.environ.get("GITHUB_RUN_ID")
        runs: list[dict] = []
        for workflow in kind.lookup_workflows:
            runs += gh_json(f"repos/{repo}/actions/workflows/{workflow}/runs?status=success&per_page={kind.lookup_runs}")["workflow_runs"]
        runs.sort(key=lambda run: int(run["id"]), reverse=True)
        earlier_trusted_runs = [run for run in runs if str(run["id"]) != str(run_id) and is_trusted(run, repo)]
        match, why = decide(tree, candidates_newest_first(earlier_trusted_runs, repo, pattern), run_id)
        if match:
            reused, url = True, match["url"]
        elif run_id:
            running = older_runs_in_progress(repo, run_id, tree, kind)
            if running:
                print(f"Waiting for run {running[0]['id']}, which is testing this tree now")
                waited = wait_for_tree(repo, running, tree, kind)
                if waited:
                    reused, url, why = True, waited["url"], f"run {waited['id']} passed on the same tree while this run waited"
                else:
                    why = f"the run testing this tree did not pass in time ({why})"
        if not reused:
            why = why or "no earlier run tested this tree"
    except Exception as error:  # any lookup problem means: run everything
        why = f"lookup failed, running the full suite ({type(error).__name__}: {error})"
    what = "tests run" if kind_name == "tests" else "package smoke run"
    write("GITHUB_OUTPUT", f"tree={tree}\nreused={'true' if reused else 'false'}\n")
    if reused:
        write("GITHUB_STEP_SUMMARY", f"Reused a green {what}: tree `{tree}` already passed in {url}. It was not run again.\n")
        print(f"Reusing {url} (tree {tree})")
    else:
        write("GITHUB_STEP_SUMMARY", f"Full run: tree `{tree}`. {why}.\n")
        print(f"Running in full: {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
