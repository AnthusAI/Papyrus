#!/usr/bin/env python3
"""The worker that runs the suite for the queue, one pull request at a time on this machine, beside the workers of other machines (PPY-61aec4, PPY-2232d5, PPY-75386a).

Ryan, 2026-12-12: "Whichever machine we are using for coding at the time is the one that we use for CI." So there is no dedicated machine, no
service account and no token beyond the `gh` login of the user running this. Nothing about the queue is kept on a machine: the queue is the open pull
requests without a result (ci_queue.py), each run holds a lease on its pull request on GitHub (ci_lease.py), and the result is the `ts` and `python`
commit statuses. Start it on as many machines as should test (Ryan has two); a second one on the same machine refuses to start (ci_run_guard.MachineLock).

One poll:  make every pending status say where its pull request stands; take the lease of the first waiting pull request that nobody else is testing and
that has no earlier success for the same code tree (those get that result posted at once, with no run); run `scripts/ci-local --report` on GitHub's test
merge commit in a clean worktree, at background priority; post the statuses; release the lease. While it runs it renews the lease every minute, and ends
the run when
- the lease was taken over, the pull request was merged or closed, or its commit got its results some other way;
- the pull request got a newer push (except a pull request into main, which finishes: board-only pushes to develop land every few minutes and each used
  to cancel the release run, PPY-173f00; the next poll then finds the same code tree already tested);
- it made no progress for some minutes, or passed the maximum time (ci_run_guard.Watchdog, PPY-d7531a). That is posted as failure with the reason.
The run's processes and temp folders go with it; its logs are kept in ~/.papyrus/ci-logs.

Gate mode (the default since the cutover, PPY-213725) posts the required `ts` and `python`. `--mode shadow` posts `ts (local, shadow)` and `python (local, shadow)`
(ci_queue.SHADOW_NAMES), which no ruleset requires; that was the first stage (PPY-b02495) and `scripts/ci-shadow-compare` compared it with the hosted results.

Never fetches or runs a fork's code. A run that cannot even start is posted as failure with the reason, never skipped.

Usage:  scripts/ci-worker [--once] [--interval 60] [--repo OWNER/NAME] [--mode gate|shadow] [--stall-minutes 10] [--max-minutes 90]
"""
from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Mapping

import ci_failure_comment
import ci_queue
import ci_run_guard
import ci_status
import reuse_green_tests
from ci_lease import HEARTBEAT_SECONDS, Lease
from ci_queue import Conflict, NotFound, PullRequest

REPO_ROOT = Path(__file__).resolve().parents[2]
RECENT_COMMITS = 30
ABORT = "aborted"
LOOK_SECONDS = 30  # how often a run looks at its pull request on GitHub and at its own progress
GIT_TIMEOUT_SECONDS = 240  # below the lease's time to live: preparing a run renews nothing
TAKEN_OVER = "the lease was taken over"
NO_REPORT = "ci-local wrote no report"
DECIDED = "the commit already has its results"
CLOSED = "the pull request was merged or closed"
NEWER_PUSH = "a newer push superseded this run"
MODEL_KEYS = frozenset({"OPENAI_API_KEY", "ANTHROPIC_API_KEY"})


def suite_command(cores: int, which: Callable[[str], str | None] = shutil.which, *, priority: str = "background") -> tuple[list[str], dict[str, str]]:
    """The command prefix that keeps interactive work responsive, and the environment that sizes the suite to this machine's cores.
    `taskpolicy -b` (macOS background class: lowest CPU, disk and network priority) is the default; dedicated keeps nice without the macOS background class."""
    prefix = ["nice", "-n", "19"]
    if priority == "background" and which("taskpolicy"):
        prefix += ["taskpolicy", "-b"]
    return prefix, {"CI_LOCAL_SCALE_TO_CORES": str(cores)}


def suite_environment(environ: Mapping[str, str]) -> dict[str, str]:
    """The worker's environment without the model keys: the suite calls no model, and a key in the terminal that started the worker changes what the tests see."""
    return {name: value for name, value in environ.items() if name not in MODEL_KEYS}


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

    def __init__(self, repo: str, root: Path = REPO_ROOT, poll_seconds: float = 5.0, *, priority: str = "background", look_seconds: float = LOOK_SECONDS,
                 stall_seconds: float = ci_run_guard.STALL_MINUTES * 60, maximum_seconds: float = ci_run_guard.MAXIMUM_MINUTES * 60,
                 base: Path | None = None, logs: Path = ci_run_guard.STATE_DIRECTORY / "ci-logs") -> None:
        self.repo, self.root, self.poll_seconds, self.look_seconds = repo, root, poll_seconds, look_seconds
        self.priority, self.stall_seconds, self.maximum_seconds = priority, stall_seconds, maximum_seconds
        # The suite's temp directory is inside the run's folder, so that deleting the folder deletes all it left. /tmp is short: a socket path has 104 bytes.
        self.base = base or Path("/tmp").resolve()
        self.logs = logs
        self.last_logs: Path | None = None  # the folder the last run's logs were kept in (the worker reads it to comment on a failure)

    def _prepare(self, pr: PullRequest, worktree: Path) -> str | None:
        """Check the test merge commit out. Returns why it could not."""
        fetch = ["fetch", "--quiet", "origin", f"refs/pull/{pr.number}/merge"]  # a merge ref of a pull request from this repository only (the queue has no forks)
        try:
            for args in (fetch, ["worktree", "add", "--detach", "--quiet", str(worktree), "FETCH_HEAD"]):
                subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            return "could not prepare the run (git did not finish)"
        except subprocess.CalledProcessError as error:
            return f"could not prepare the run ({((error.stderr or '').strip().splitlines() or ['git failed'])[-1]})"[:100]
        return None

    def run(self, pr: PullRequest, tick: Callable[[], str | None]) -> tuple[dict | None, str]:
        scratch = Path(tempfile.mkdtemp(prefix=ci_run_guard.SCRATCH_PREFIX, dir=self.base))
        (scratch / ci_run_guard.OWNER_MARK).write_text(f"{os.getpid()}\n", encoding="utf-8")
        report_path = scratch / "report.json"
        process = tree = None
        try:
            problem = self._prepare(pr, scratch / "tree")
            if problem:
                return None, problem
            (scratch / "t").mkdir()
            prefix, env = suite_command(os.cpu_count() or 1, priority=self.priority)
            with open(scratch / "ci-local.log", "w", encoding="utf-8") as log:
                process = subprocess.Popen(
                    [*prefix, sys.executable, "scripts/ci-local", "--scale-to-cores", "--report", str(report_path), "--base", pr.base_sha],
                    cwd=scratch / "tree", env={**suite_environment(os.environ), **env, "TMPDIR": str(scratch / "t")}, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                )
            tree = ci_run_guard.ProcessTree(process.pid)
            watchdog = ci_run_guard.Watchdog(time.monotonic(), self.stall_seconds, self.maximum_seconds)
            next_look = time.monotonic()
            while process.poll() is None:
                time.sleep(self.poll_seconds)
                used = tree.update()
                stop = tick()
                if stop:
                    return None, f"{ABORT}: {stop}"
                if time.monotonic() >= next_look:
                    next_look = time.monotonic() + self.look_seconds
                    why = watchdog.observe(time.monotonic(), used, ci_run_guard.log_bytes(scratch))
                    if why and process.poll() is None:
                        groups = ci_run_guard.unfinished_groups(scratch)
                        return None, why + (f" (in {', '.join(groups)})" if groups else "")
            if report_path.exists():
                return ci_status.load_report(report_path.read_text(encoding="utf-8")), ""
            tail = (scratch / "ci-local.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1:]
            return None, NO_REPORT + (f" ({tail[0][:60]})" if tail else "")
        finally:
            if tree:
                tree.stop(reap=process.poll)
            kept = ci_run_guard.keep_logs(scratch, f"pr-{pr.number}-{pr.head_sha[:9]}", self.logs)
            ci_run_guard.remove_run_folder(scratch, self.root)
            self.last_logs = kept
            if kept:
                print(f"logs of #{pr.number}: {kept}", flush=True)


class Worker:
    def __init__(self, github, repo: str, runner, lease: Lease, tree_of: Callable[[str], str] | None = None, now: Callable[[], float] = time.time,
                 names: dict[str, str] = ci_queue.GATE_NAMES) -> None:
        self.github, self.repo, self.runner, self.lease, self.now, self.names = github, repo, runner, lease, now, names
        self.tree_of = tree_of or (lambda sha: reuse_green_tests.commit_tree(repo, sha))
        self.cannot_run: set[tuple[int, str]] = set()  # commits this machine could not run the suite for: another machine's worker takes them

    def _post(self, sha: str, state: str, description: str) -> None:
        for check in ci_queue.CHECKS:
            self.github.send("POST", f"statuses/{sha}", state=state, context=self.names[check], description=description[:ci_status.DESCRIPTION_LIMIT])

    def _post_pending(self, sha: str, text: str) -> None:
        ci_queue.post_pending(self.github, sha, text, {}, self.names)

    def _comment(self, pr: PullRequest, report: dict | None, why: str, failed: bool) -> None:
        """Keep the pull request's one failure-summary comment up to date. Never part of the verdict: any trouble is printed and the statuses stand."""
        try:
            logs = getattr(self.runner, "last_logs", None)
            if failed:
                ci_failure_comment.post(self.github, pr.number, ci_failure_comment.summarise(logs, report, pr.head_sha, why))
            else:
                ci_failure_comment.post(self.github, pr.number, ci_failure_comment.passed_text(pr.head_sha), create=False)
        except Exception as error:  # noqa: BLE001  (a comment that cannot be written must never change a result)
            print(f"could not update the failure comment on #{pr.number}: {str(error)[:200]}", flush=True)

    def _mark(self) -> ci_queue.Board:
        board = ci_queue.read_board(self.github, self.repo, self.names, self.lease.book)
        ci_queue.mark_pending(self.github, self.repo, names=self.names, board=board)
        return board

    def poll_once(self) -> str:
        board = self._mark()
        self.lease.book.tidy(board.leases, board.open_numbers)
        for pr in board.waiting:
            if (pr.number, pr.head_sha) in self.cannot_run:
                continue
            outcome = self._take(pr)
            if outcome:
                self._mark()  # the ones still waiting move up
                return outcome
        elsewhere = f"; being tested elsewhere: {', '.join(f'#{pr.number}' for pr, _ in board.running)}" if board.running else ""
        if not board.waiting:
            return "idle: nothing is waiting" + elsewhere
        return "waiting: no pull request in the queue is free to run (taken by another machine, or no merge commit yet)" + elsewhere

    def _take(self, pr: PullRequest) -> str | None:
        """Test this pull request if nobody else is and it still needs it. None: go on to the next one."""
        pr = ci_queue.with_merge_commit(self.github, pr)
        if not pr.merge_sha:
            self._post_pending(pr.head_sha, ci_queue.NO_MERGE_COMMIT)
            return None
        if not self.lease.acquire(pr.number, pr.head_sha):
            return None
        try:
            if self._why_stop(pr, begun=False):  # another worker may have finished it between our reading of the queue and our taking the lease
                return None
            tree = self.tree_of(pr.merge_sha)
            found = earlier_success(self.github, self.repo, tree, pr, self.names)
            if found:
                self._post(pr.head_sha, "success", f"same code as an earlier success; tree {tree}")
                return f"reused: #{pr.number} has the same code tree as {found['sha'][:7]}"
            return self._run(pr)
        finally:
            self.lease.release()

    def _why_stop(self, pr: PullRequest, *, begun: bool = True) -> str | None:
        """Why a run of this pull request's commit is not wanted any more. A run into main that has begun finishes even when a newer commit lands."""
        if ci_queue.is_finished(ci_queue.current_statuses(self.github, pr.head_sha), self.names):
            return DECIDED
        detail = self.github.get(f"pulls/{pr.number}")
        if detail.get("state", "open") != "open":
            return CLOSED
        if (pr.base_ref != "main" or not begun) and detail["head"]["sha"] != pr.head_sha:
            return NEWER_PUSH
        return None

    def _run(self, pr: PullRequest) -> str:
        self._post_pending(pr.head_sha, ci_queue.running_description(self.lease.started))
        next_beat, next_look = self.now() + HEARTBEAT_SECONDS, self.now()

        def tick() -> str | None:
            """Renew the lease and look at the pull request when due. No answer from GitHub ends nothing: a lease that expired and was taken shows at the next renewal."""
            nonlocal next_beat, next_look
            try:
                if self.now() >= next_beat:
                    if not self.lease.refresh(pr.head_sha):
                        return TAKEN_OVER
                    next_beat = self.now() + HEARTBEAT_SECONDS
                if self.now() >= next_look:
                    next_look = self.now() + LOOK_SECONDS
                    return self._why_stop(pr)
            except subprocess.CalledProcessError as error:
                print(f"GitHub did not answer: {(error.stderr or '').strip()[:200]}", flush=True)
            return None

        try:
            report, why = self.runner.run(pr, tick)
        except (KeyboardInterrupt, SystemExit):
            self._post_pending(pr.head_sha, "queued again: the worker was stopped")
            raise
        if report is None and why.startswith(ABORT):
            if why.endswith(CLOSED):
                self._post_pending(pr.head_sha, "not tested: the pull request was merged or closed during the run")
            elif why.endswith(NEWER_PUSH):
                self._post_pending(pr.head_sha, "not tested: a newer push replaced this commit")
            return f"stopped #{pr.number}: {why}"  # taken over or decided: what the statuses say is another's to say
        if report is None and why.startswith(NO_REPORT):
            # This machine could not start the suite (a broken checkout of its own, say). That says nothing about the code: leave the commit queued for another machine's worker.
            self.cannot_run.add((pr.number, pr.head_sha))
            self._post_pending(pr.head_sha, f"queued again: one machine could not run the suite ({why})")
            return f"could not run #{pr.number} here, left queued for another machine: {why}"
        if report is None:
            ended = why.startswith((ci_run_guard.STALLED, ci_run_guard.TOO_LONG))
            self._post(pr.head_sha, "failure", f"the run was ended, {why}" if ended else f"the suite could not run: {why}")
            self._comment(pr, None, why, True)
            return f"failed #{pr.number}: {why}"
        posted, left_out = ci_status.post_all(self.repo, pr.head_sha, report, post=lambda repo, sha, status: self.github.send(
            "POST", f"statuses/{sha}", state=status.state, context=self.names[status.context], description=status.description))
        for reason in left_out:  # a check with a missing group is never green: say so
            self._post(pr.head_sha, "failure", f"the run left out groups: {reason}")
        self._comment(pr, report, "", any(g.get("result") != "pass" for g in report.get("groups", [])) or bool(left_out))
        return f"ran #{pr.number}: " + ", ".join(f"{self.names[s.context]} {s.state}" for s in posted)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the suite for the queue on this machine, one pull request at a time, beside the workers of other machines.")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--repo")
    parser.add_argument("--mode", choices=sorted(ci_queue.MODES), default="gate",
                        help="gate (default): post the required `ts` and `python`; shadow: post `ts (local, shadow)` and `python (local, shadow)` instead")
    parser.add_argument("--priority", choices=("background", "dedicated"), default="background",
                        help="background (default): nice 19 plus macOS taskpolicy -b; dedicated: nice 19 only")
    parser.add_argument("--stall-minutes", type=float, default=ci_run_guard.STALL_MINUTES, help="end a run that used no CPU and wrote no output for this long (default %(default)s)")
    parser.add_argument("--max-minutes", type=float, default=ci_run_guard.MAXIMUM_MINUTES, help="end any run after this long (default %(default)s)")
    options = parser.parse_args()
    lock = ci_run_guard.MachineLock()
    if not lock.acquire():
        sys.exit(f"ci-worker cannot start: another worker (process {lock.holder()}) runs on this machine, and one machine runs one suite at a time")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so that a stopped worker ends its run, cleans up and releases its lease
    repo = options.repo or ci_queue.current_repository()
    problems = subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "ci-local"), "--doctor"], capture_output=True, text=True)
    if problems.returncode != 0:
        sys.exit("ci-worker cannot start:\n" + problems.stdout + problems.stderr)
    github = ci_queue.GitHub(repo)
    runner = SuiteRunner(repo, priority=options.priority, stall_seconds=options.stall_minutes * 60, maximum_seconds=options.max_minutes * 60)
    for leftover in ci_run_guard.clear_leftovers(runner.base, REPO_ROOT):
        print(f"ci-worker: cleaned up after a worker that died: {leftover}", flush=True)
    worker = Worker(github, repo, runner, Lease(github), names=ci_queue.MODES[options.mode])
    cores = os.cpu_count() or 1
    print(f"ci-worker: {repo}, {cores} cores, holder {worker.lease.holder}, polling every {options.interval}s, mode {options.mode}, priority {options.priority}, "
          f"a run ends after {options.stall_minutes:g} min without progress or {options.max_minutes:g} min in all", flush=True)
    while True:
        try:
            outcome = worker.poll_once()
        except (subprocess.CalledProcessError, NotFound, Conflict) as error:  # no network, or a pull request that vanished: the next poll starts over
            outcome = f"this poll failed: {(getattr(error, 'stderr', None) or str(error)).strip()[:300]}"
        print(time.strftime("%H:%M:%S"), outcome, flush=True)
        if options.once:
            return 0
        time.sleep(options.interval)


if __name__ == "__main__":
    sys.exit(main())
