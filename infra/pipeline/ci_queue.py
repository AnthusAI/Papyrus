#!/usr/bin/env python3
"""The queue of pull requests waiting for a run on our own hardware, and the pending `ts` and `python` statuses that show it (PPY-403a15).

The queue lives on GitHub, not on any machine: it is the open pull requests of this repository whose head commit has no final `ts` and `python`
status yet. A pull request with no finished run is pending with its queue position, or as running now while a worker holds its lease (ci_lease.py),
never green and never skipped (a skipped check counts as passing a required one, PPY-173f00), so it cannot merge until a run on that exact commit
says so. Nothing here runs the suite; the workers (ci_worker.py) do, one run on each machine, each on another pull request. Positions count the
pull requests that wait; the ones being tested are not among them.

Order: pull requests into main first (the release), then the one updated longest ago. A draft pull request is not queued either (it cannot merge, and it must not hold a machine; marking it ready for review queues it). A pull request from a fork is never queued: its code
never runs on our hardware (the fork task, PPY-f778d3, adds the explaining comment).

Usage:  scripts/ci-queue status                 print what is running and the queue
        scripts/ci-queue mark                   post pending statuses with positions (what the worker does on every poll)
        scripts/ci-queue enqueue <pr number>    the same for one pull request; an agent's way to join the queue, it never starts a suite
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from ci_github import Conflict, GitHub, NotFound  # noqa: F401  (other modules reach them through this one)
from ci_lease import LeaseBook, LeaseState

CHECKS = ("ts", "python")
#: The status name each check is posted under. `gate` is the real name the rulesets require; `shadow` is what the worker posts while hosted CI
#: still gates (PPY-b02495): the same results under names no ruleset requires, so they can be compared with the hosted checks first.
GATE_NAMES = {"ts": "ts", "python": "python"}
SHADOW_NAMES = {"ts": "ts (local, shadow)", "python": "python (local, shadow)"}
MODES = {"shadow": SHADOW_NAMES, "gate": GATE_NAMES}
FINAL = frozenset({"success", "failure", "error"})
DESCRIPTION_LIMIT = 140


@dataclass(frozen=True)
class PullRequest:
    number: int
    head_sha: str
    head_repo: str
    base_ref: str
    base_sha: str
    updated_at: str
    merge_sha: str | None
    draft: bool = False


def pull_requests(github) -> list[PullRequest]:
    found = []
    for pr in github.get_all("pulls?state=open"):
        found.append(PullRequest(
            number=pr["number"], head_sha=pr["head"]["sha"], head_repo=(pr["head"].get("repo") or {}).get("full_name", ""),
            base_ref=pr["base"]["ref"], base_sha=pr["base"]["sha"], updated_at=pr["updated_at"], merge_sha=None, draft=bool(pr.get("draft")),
        ))
    return found


def with_merge_commit(github, pr: PullRequest) -> PullRequest:
    """The pull request with GitHub's test merge commit (what the suite must run on). None while GitHub has not computed it or it conflicts."""
    detail = github.get(f"pulls/{pr.number}")
    return PullRequest(**{**pr.__dict__, "merge_sha": detail.get("merge_commit_sha") if detail.get("mergeable") is not False else None})


def same_repository(prs: list[PullRequest], repo: str) -> list[PullRequest]:
    return [pr for pr in prs if pr.head_repo == repo]


def current_statuses(github, sha: str) -> dict[str, dict]:
    return {s["context"]: s for s in github.get(f"commits/{sha}/status").get("statuses", [])}


def is_finished(statuses: dict[str, dict], names: dict[str, str] = GATE_NAMES) -> bool:
    return all(statuses.get(names[check], {}).get("state") in FINAL for check in CHECKS)


def tested_success(github, tree: str, candidates: list[str], names: dict[str, str] = GATE_NAMES, skip: str | None = None) -> dict | None:
    """The first of these commits whose `ts` and `python` are both success for this code tree. The tree is read from the status descriptions
    (ci_status.statuses writes `tree <sha>` into them), so a success for other code never counts. Used by the worker (to reuse a result) and by
    release.yml and stack-deploy.yml (to refuse to deploy a tree nobody tested)."""
    seen = set()
    for sha in candidates:
        if sha in seen or sha == skip:
            continue
        seen.add(sha)
        statuses = current_statuses(github, sha)
        if all(statuses.get(names[check], {}).get("state") == "success" and f"tree {tree}" in statuses[names[check]].get("description", "") for check in CHECKS):
            return {"sha": sha, "description": statuses[names["ts"]]["description"]}
    return None


def order(prs: list[PullRequest]) -> list[PullRequest]:
    return sorted(prs, key=lambda pr: (0 if pr.base_ref == "main" else 1, pr.updated_at, pr.number))


@dataclass(frozen=True)
class Board:
    """One reading of GitHub: which pull requests wait, in the order they run, and which are being tested."""

    waiting: list[PullRequest]
    running: list[tuple[PullRequest, LeaseState]]  # a live lease on the pull request's current head commit
    leases: dict[int, LeaseState]
    statuses: dict[str, dict[str, dict]]  # head commit -> context -> status
    open_numbers: set[int]


def read_board(github, repo: str, names: dict[str, str] = GATE_NAMES, book: LeaseBook | None = None) -> Board:
    """The pull requests of this repository that still need a result for their head commit, apart from drafts, and the leases of the workers. One call for
    each pull request and one for each lease that changed: the workers of one person share that login's hourly limit."""
    leases = (book or LeaseBook(github)).all()
    everyone = pull_requests(github)
    candidates = [pr for pr in same_repository(everyone, repo) if not pr.draft]
    statuses = {pr.head_sha: current_statuses(github, pr.head_sha) for pr in candidates}
    waiting, running = [], []
    for pr in order([pr for pr in candidates if not is_finished(statuses[pr.head_sha], names)]):
        lease = leases.get(pr.number)
        if lease and lease.live and lease.running == pr.head_sha:
            running.append((pr, lease))
        else:
            waiting.append(pr)
    return Board(waiting, running, leases, statuses, {pr.number for pr in everyone})


def queue(github, repo: str, names: dict[str, str] = GATE_NAMES) -> list[PullRequest]:
    """The pull requests that wait for a run, in the order they run."""
    return read_board(github, repo, names).waiting


NO_MERGE_COMMIT = "waiting for GitHub's test merge commit (a conflict with the base, or not computed yet)"


def pending_description(position: int, total: int) -> str:
    return f"queued: position {position} of {total}; the suite runs on our own hardware, one pull request on each machine"[:DESCRIPTION_LIMIT]


def running_description(started: float) -> str:
    """The same text whoever writes it, so that any worker can put it back."""
    return f"running now on our own hardware, started {datetime.fromtimestamp(int(started), timezone.utc):%Y-%m-%d %H:%M} UTC"


def post_pending(github, sha: str, text: str, statuses: dict[str, dict], names: dict[str, str] = GATE_NAMES) -> None:
    """Say `text` on both checks. Posts only what changes, so a poll every minute does not flood the pull request (GitHub refuses the 1001st status of a
    commit), and never replaces a result: the statuses are read again right before posting, because another worker may have finished meanwhile."""
    def stale(have: dict[str, dict]) -> list[str]:
        shown = {names[check]: have.get(names[check], {}) for check in CHECKS}
        return [name for name, status in shown.items() if status.get("state") not in FINAL and (status.get("state"), status.get("description")) != ("pending", text)]

    if not stale(statuses):
        return
    for name in stale(current_statuses(github, sha)):
        github.send("POST", f"statuses/{sha}", state="pending", context=name, description=text)


def mark_pending(github, repo: str, only: int | None = None, names: dict[str, str] = GATE_NAMES, board: Board | None = None) -> list[tuple[int, int]]:
    """Make the pending `ts` and `python` of every pull request without a result (or only one) say where it stands: its queue position, or that it is
    running. Returns (pull request, position) for each one that waits."""
    board = board or read_board(github, repo, names)
    marked = []
    for position, pr in enumerate(board.waiting, start=1):
        if only is not None and pr.number != only:
            continue
        have = board.statuses[pr.head_sha]
        if any(have.get(names[check], {}).get("description") != NO_MERGE_COMMIT for check in CHECKS):  # the worker says that, and replaces it when it runs
            post_pending(github, pr.head_sha, pending_description(position, len(board.waiting)), have, names)
        marked.append((pr.number, position))
    for pr, lease in board.running:
        if only is None or pr.number == only:
            post_pending(github, pr.head_sha, running_description(lease.started), board.statuses[pr.head_sha], names)
    return marked


def _ago(seconds: float) -> str:
    return f"{seconds / 60:.0f} min" if seconds >= 60 else f"{max(0, seconds):.0f} s"


def status_lines(board: Board, now: float) -> list[str]:
    """What is running, one line for each worker, then the queue."""
    tested = {pr.number: pr for pr, _ in board.running}
    live = sorted((lease for lease in board.leases.values() if lease.live), key=lambda lease: lease.started)
    lines = [f"running ({len(live)}):" if live else "running: nothing"]
    for lease in live:
        what = f"into {tested[lease.number].base_ref}" if lease.number in tested else f"at {lease.running[:9]}, not the newest commit or already decided"
        lines.append(f"  #{lease.number} {what}, for {_ago(now - lease.started)}, worker {lease.holder}, last heartbeat {_ago(now - lease.beat)} ago")
    lines.append(f"waiting ({len(board.waiting)}):" if board.waiting else "waiting: nothing")
    lines += [f"  {position}. #{pr.number} into {pr.base_ref}, updated {pr.updated_at}" for position, pr in enumerate(board.waiting, start=1)]
    return lines


def current_repository() -> str:
    return subprocess.run(["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"], check=True, capture_output=True, text=True).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="The queue for runs of the suite on our own hardware.")
    parser.add_argument("command", choices=["status", "mark", "enqueue"])
    parser.add_argument("pr", nargs="?", type=int)
    parser.add_argument("--repo", help="OWNER/NAME; default the repository gh sees")
    parser.add_argument("--mode", choices=sorted(MODES), default="gate", help="which status names: gate (the required ts and python) or shadow (ts (local, shadow) and python (local, shadow))")
    options = parser.parse_args()
    repo = options.repo or current_repository()
    github = GitHub(repo)
    names = MODES[options.mode]
    if options.command == "enqueue":
        if options.pr is None:
            parser.error("enqueue needs a pull request number")
        board = read_board(github, repo, names)
        marked = mark_pending(github, repo, only=options.pr, names=names, board=board)
        if options.pr in {pr.number for pr, _ in board.running}:
            print(f"#{options.pr} is being tested now.")
            return 0
        if not marked:
            print(f"#{options.pr} is not waiting: it already has a result for its head commit, or it is not a pull request from this repository.")
            return 1
        print(f"#{options.pr} is queued at position {marked[0][1]}. A worker takes it in turn; nothing runs in this session.")
        return 0
    if options.command == "mark":
        for number, position in mark_pending(github, repo, names=names):
            print(f"#{number} pending, position {position}")
        return 0
    print("\n".join(status_lines(read_board(github, repo, names), time.time())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
