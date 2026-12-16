#!/usr/bin/env python3
"""The worker that runs the suite for the queue, one pull request at a time, on whichever machine is in use for coding (PPY-61aec4, PPY-2232d5).

Ryan, 2026-12-12: "Whichever machine we are using for coding at the time is the one that we use for CI." So there is no dedicated machine, no
service account and no token beyond the `gh` login of the user running this. Nothing about the queue or the run is kept on the machine: the queue
is the open pull requests without a result (ci_queue.py), the one-run-at-a-time rule is a lease on GitHub (ci_lease.py), and the result is the
`ts` and `python` commit statuses. Stop it here, start it on another machine, and the queue goes on after the lease expires.

One poll:  mark every waiting pull request pending with its position; take the lease or stop; take the first pull request in order that has no
earlier success for the same code tree (those get that result posted at once, with no run); run `scripts/ci-local --report` on GitHub's test merge
commit in a clean worktree, at background priority; post the statuses; release the lease. While it runs it shows it is alive every minute, and stops
the run if the lease was taken over or the pull request got a newer push (except a pull request into main, which finishes: board-only pushes to
develop land every few minutes and each used to cancel the release run, PPY-173f00; the next poll then finds the same code tree already tested).

Gate mode (the default since the cutover, PPY-213725) posts the required `ts` and `python`. `--mode shadow` posts `ts (local, shadow)` and `python (local, shadow)`
(ci_queue.SHADOW_NAMES), which no ruleset requires; that was the first stage (PPY-b02495) and `scripts/ci-shadow-compare` compared it with the hosted results.

Never fetches or runs a fork's code. A run that cannot even start is posted as failure with the reason, never skipped.

Usage:  scripts/ci-worker [--once] [--interval 60] [--repo OWNER/NAME] [--mode gate|shadow]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

import ci_queue
import ci_status
import reuse_green_tests
from ci_lease import HEARTBEAT_SECONDS, Lease
from ci_queue import PullRequest

REPO_ROOT = Path(__file__).resolve().parents[2]
RECENT_COMMITS = 30
ABORT = "aborted"


def suite_command(cores: int, which: Callable[[str], str | None] = shutil.which, *, priority: str = "background") -> tuple[list[str], dict[str, str]]:
    """The command prefix that keeps interactive work responsive, and the environment that sizes the suite to this machine's cores.
    `taskpolicy -b` (macOS background class: lowest CPU, disk and network priority) is the default; dedicated keeps nice without the macOS background class."""
    prefix = ["nice", "-n", "19"]
    if priority == "background" and which("taskpolicy"):
        prefix += ["taskpolicy", "-b"]
    return prefix, {"CI_LOCAL_SCALE_TO_CORES": str(cores)}


def earlier_success(github, repo: str, tree: str, pr: PullRequest, names: dict[str, str] = ci_queue.GATE_NAMES) -> dict | None:
    """A commit whose `ts` and `python` are both success for this code tree: the places the same tree turns up (the pull request's own commits, other
    open pull requests' heads, the heads of the newest closed pull requests (a board-only pull request has the code of the one merged just before
    it), the newest commits of develop and main). Their status descriptions carry the tree (ci_status.statuses)."""
    candidates: list[str] = [c["sha"] for c in github.get_all(f"pulls/{pr.number}/commits")]
    candidates += [other.head_sha for other in ci_queue.same_repository(ci_queue.pull_requests(github), repo) if other.number != pr.number]
    candidates += recent_heads(github, repo)
    return ci_queue.tested_success(github, tree, candidates, names, skip=pr.head_sha)


def recent_heads(github, repo: str) -> list[str]:
    """The heads of the newest closed pull requests of this repository, then the newest commits of develop and main."""
    heads = [pr["head"]["sha"] for pr in github.get(f"pulls?state=closed&sort=updated&direction=desc&per_page={RECENT_COMMITS}") if (pr["head"].get("repo") or {}).get("full_name") == repo]
    for branch in ("develop", "main"):
        heads += [c["sha"] for c in github.get(f"commits?sha={branch}&per_page={RECENT_COMMITS}")]
    return heads


class SuiteRunner:
    """Runs scripts/ci-local on one pull request's test merge commit, in a clean worktree. Returns (report, why-not)."""

    def __init__(self, repo: str, root: Path = REPO_ROOT, poll_seconds: float = 5.0, *, priority: str = "background") -> None:
        self.repo, self.root, self.poll_seconds = repo, root, poll_seconds
        self.priority = priority

    def run(self, pr: PullRequest, tick: Callable[[], str | None]) -> tuple[dict | None, str]:
        scratch = Path(tempfile.mkdtemp(prefix="ci-worker-"))
        worktree = scratch / "tree"
        report_path = scratch / "report.json"
        try:
            git = lambda *args: subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True)
            git("fetch", "--quiet", "origin", f"refs/pull/{pr.number}/merge")  # a merge ref of a pull request from this repository only (the queue has no forks)
            git("worktree", "add", "--detach", "--quiet", str(worktree), "FETCH_HEAD")
            prefix, env = suite_command(os.cpu_count() or 1, priority=self.priority)
            process = subprocess.Popen(
                [*prefix, sys.executable, "scripts/ci-local", "--scale-to-cores", "--report", str(report_path), "--base", pr.base_sha],
                cwd=worktree, env={**os.environ, **env}, stdout=open(scratch / "ci-local.log", "w"), stderr=subprocess.STDOUT, start_new_session=True,
            )
            while process.poll() is None:
                time.sleep(self.poll_seconds)
                stop = tick()
                if stop:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait()
                    return None, f"{ABORT}: {stop}"
            if report_path.exists():
                return ci_status.load_report(report_path.read_text(encoding="utf-8")), ""
            tail = (scratch / "ci-local.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1:]
            return None, "ci-local wrote no report" + (f" ({tail[0][:60]})" if tail else "")
        except subprocess.CalledProcessError as error:
            return None, f"could not prepare the run ({(error.stderr or '').strip().splitlines()[-1:] or ['git failed']})"[:100]
        finally:
            subprocess.run(["git", "-C", str(self.root), "worktree", "remove", "--force", str(worktree)], capture_output=True)
            shutil.rmtree(scratch, ignore_errors=True)


class Worker:
    def __init__(self, github, repo: str, runner, lease: Lease, tree_of: Callable[[str], str] | None = None, now: Callable[[], float] = time.time,
                 names: dict[str, str] = ci_queue.GATE_NAMES) -> None:
        self.github, self.repo, self.runner, self.lease, self.now, self.names = github, repo, runner, lease, now, names
        self.tree_of = tree_of or (lambda sha: reuse_green_tests.commit_tree(repo, sha))

    def _post(self, sha: str, state: str, description: str) -> None:
        for check in ci_queue.CHECKS:
            self.github.send("POST", f"statuses/{sha}", state=state, context=self.names[check], description=description[:ci_status.DESCRIPTION_LIMIT])

    def poll_once(self) -> str:
        waiting = ci_queue.queue(self.github, self.repo, self.names)
        ci_queue.mark_pending(self.github, self.repo, names=self.names)
        if not waiting:
            return "idle: nothing is waiting"
        if not self.lease.acquire(waiting[0].head_sha):
            return "waiting: another machine holds the lease"
        try:
            outcome = self._run_first(waiting)
        finally:
            self.lease.release()
        ci_queue.mark_pending(self.github, self.repo, names=self.names)  # the ones still waiting move up
        return outcome

    def _run_first(self, waiting: list[PullRequest]) -> str:
        for pr in waiting:
            pr = ci_queue.with_merge_commit(self.github, pr)
            if not pr.merge_sha:
                self._post(pr.head_sha, "pending", "waiting for GitHub's test merge commit (a conflict with the base, or not computed yet)")
                continue
            tree = self.tree_of(pr.merge_sha)
            found = earlier_success(self.github, self.repo, tree, pr, self.names)
            if found:
                self._post(pr.head_sha, "success", f"same code as an earlier success; tree {tree}")
                return f"reused: #{pr.number} has the same code tree as {found['sha'][:7]}"
            return self._run(pr)
        return "waiting: no pull request has a merge commit yet"

    def _run(self, pr: PullRequest) -> str:
        self._post(pr.head_sha, "pending", "running now on the machine in use for coding")
        last_beat = self.now()

        def tick() -> str | None:
            nonlocal last_beat
            if self.now() - last_beat >= HEARTBEAT_SECONDS:
                last_beat = self.now()
                if not self.lease.refresh(pr.head_sha):
                    return "the lease was taken over"
            if pr.base_ref != "main":
                head = self.github.get(f"pulls/{pr.number}")["head"]["sha"]
                if head != pr.head_sha:
                    return "a newer push superseded this run"
            return None

        report, why = self.runner.run(pr, tick)
        if report is None and why.startswith(ABORT):
            self._post(pr.head_sha, "pending", "queued again: the run was stopped")
            return f"stopped #{pr.number}: {why}"
        if report is None:
            self._post(pr.head_sha, "failure", f"the suite could not run: {why}")
            return f"failed #{pr.number}: {why}"
        posted, left_out = ci_status.post_all(self.repo, pr.head_sha, report, post=lambda repo, sha, status: self.github.send(
            "POST", f"statuses/{sha}", state=status.state, context=self.names[status.context], description=status.description))
        for reason in left_out:  # a check with a missing group is never green: say so
            self._post(pr.head_sha, "failure", f"the run left out groups: {reason}")
        return f"ran #{pr.number}: " + ", ".join(f"{self.names[s.context]} {s.state}" for s in posted)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the suite for the queue on this machine, one pull request at a time.")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--repo")
    parser.add_argument("--mode", choices=sorted(ci_queue.MODES), default="gate",
                        help="gate (default): post the required `ts` and `python`; shadow: post `ts (local, shadow)` and `python (local, shadow)` instead")
    parser.add_argument("--priority", choices=("background", "dedicated"), default="background",
                        help="background (default): nice 19 plus macOS taskpolicy -b; dedicated: nice 19 only")
    options = parser.parse_args()
    repo = options.repo or ci_queue.current_repository()
    problems = subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "ci-local"), "--doctor"], capture_output=True, text=True)
    if problems.returncode != 0:
        sys.exit("ci-worker cannot start:\n" + problems.stdout + problems.stderr)
    github = ci_queue.GitHub(repo)
    worker = Worker(github, repo, SuiteRunner(repo, priority=options.priority), Lease(github), names=ci_queue.MODES[options.mode])
    cores = os.cpu_count() or 1
    print(f"ci-worker: {repo}, {cores} cores, holder {worker.lease.holder}, polling every {options.interval}s, mode {options.mode}, priority {options.priority}", flush=True)
    while True:
        print(time.strftime("%H:%M:%S"), worker.poll_once(), flush=True)
        if options.once:
            return 0
        time.sleep(options.interval)


if __name__ == "__main__":
    sys.exit(main())
