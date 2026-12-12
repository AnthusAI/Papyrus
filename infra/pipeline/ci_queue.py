#!/usr/bin/env python3
"""The queue of pull requests waiting for a run on our own hardware, and the pending `ts` and `python` statuses that show it (PPY-403a15).

The queue lives on GitHub, not on any machine: it is the open pull requests of this repository whose head commit has no final `ts` and `python`
status yet. A pull request with no finished run is pending with its queue position, never green and never skipped (a skipped check counts as
passing a required one, PPY-173f00), so it cannot merge until a run on that exact commit says so. Nothing here runs the suite; the worker
(ci_worker.py) does, one run at a time.

Order: pull requests into main first (the release), then the one updated longest ago. A draft pull request is not queued either (it cannot merge, and it must not hold the one slot; marking it ready for review queues it). A pull request from a fork is never queued: its code
never runs on our hardware (the fork task, PPY-f778d3, adds the explaining comment).

Usage:  scripts/ci-queue status                 print the queue
        scripts/ci-queue mark                   post pending statuses with positions (what the worker does on every poll)
        scripts/ci-queue enqueue <pr number>    the same for one pull request; an agent's way to join the queue, it never starts a suite
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable

CHECKS = ("ts", "python")
#: The status name each check is posted under. `gate` is the real name the rulesets require; `shadow` is what the worker posts while hosted CI
#: still gates (PPY-b02495): the same results under names no ruleset requires, so they can be compared with the hosted checks first.
GATE_NAMES = {"ts": "ts", "python": "python"}
SHADOW_NAMES = {"ts": "ts (local, shadow)", "python": "python (local, shadow)"}
MODES = {"shadow": SHADOW_NAMES, "gate": GATE_NAMES}
FINAL = frozenset({"success", "failure", "error"})
DESCRIPTION_LIMIT = 140


class NotFound(Exception):
    """GitHub answered 404."""


class Conflict(Exception):
    """GitHub answered 422: the ref exists, or the update is not a fast-forward of what is there."""


class GitHub:
    """The few GitHub calls the queue and the worker make, through the `gh` CLI and the login already on this machine. Tests replace it with a fake."""

    def __init__(self, repo: str) -> None:
        self.repo = repo

    def _run(self, args: list[str]) -> str:
        done = subprocess.run(["gh", "api", *args], capture_output=True, text=True)
        if done.returncode != 0:
            message = done.stderr + done.stdout
            if "HTTP 404" in message:
                raise NotFound(message.strip())
            if "HTTP 422" in message:
                raise Conflict(message.strip())
            raise subprocess.CalledProcessError(done.returncode, ["gh", "api", *args], done.stdout, done.stderr)
        return done.stdout

    def get(self, path: str):
        return json.loads(self._run([f"repos/{self.repo}/{path}"]))

    def get_all(self, path: str) -> list:
        items: list = []
        page = 1
        joiner = "&" if "?" in path else "?"
        while True:
            chunk = self.get(f"{path}{joiner}per_page=100&page={page}")
            items += chunk
            if len(chunk) < 100:
                return items
            page += 1

    def send(self, method: str, path: str, **fields):
        args = ["-X", method, f"repos/{self.repo}/{path}"]
        for key, value in fields.items():
            for item in (value if isinstance(value, list) else [value]):
                args += ["-f", f"{key}{'[]' if isinstance(value, list) else ''}={item}"]
        out = self._run(args)
        return json.loads(out) if out.strip() else {}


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


def queue(github, repo: str, names: dict[str, str] = GATE_NAMES) -> list[PullRequest]:
    """Pull requests of this repository that still need a result for their head commit, in the order they run."""
    waiting = [pr for pr in same_repository(pull_requests(github), repo) if not pr.draft and not is_finished(current_statuses(github, pr.head_sha), names)]
    return order(waiting)


def pending_description(position: int, total: int) -> str:
    return f"queued: position {position} of {total}; the suite runs on our own hardware, one pull request at a time"[:DESCRIPTION_LIMIT]


def mark_pending(github, repo: str, only: int | None = None, pending_text: Callable[[int, int], str] = pending_description, names: dict[str, str] = GATE_NAMES) -> list[tuple[int, int]]:
    """Post pending `ts` and `python` with the queue position on every waiting pull request (or only one). A status is posted only when its text
    would change, so a poll every minute does not flood the pull request. Returns (pull request, position) for each one marked."""
    waiting = queue(github, repo, names)
    marked = []
    for position, pr in enumerate(waiting, start=1):
        if only is not None and pr.number != only:
            continue
        text = pending_text(position, len(waiting))
        have = current_statuses(github, pr.head_sha)
        for check in CHECKS:
            name = names[check]
            if have.get(name, {}).get("state") == "pending" and have[name].get("description") == text:
                continue
            github.send("POST", f"statuses/{pr.head_sha}", state="pending", context=name, description=text)
        marked.append((pr.number, position))
    return marked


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
        marked = mark_pending(github, repo, only=options.pr, names=names)
        if not marked:
            print(f"#{options.pr} is not waiting: it already has a result for its head commit, or it is not a pull request from this repository.")
            return 1
        print(f"#{options.pr} is queued at position {marked[0][1]}. The suite runs on the machine in use for coding; nothing runs in this session.")
        return 0
    if options.command == "mark":
        for number, position in mark_pending(github, repo, names=names):
            print(f"#{number} pending, position {position}")
        return 0
    for position, pr in enumerate(queue(github, repo, names), start=1):
        print(f"{position}. #{pr.number} into {pr.base_ref}, updated {pr.updated_at}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
