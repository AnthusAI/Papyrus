#!/usr/bin/env python3
"""Compare the shadow results of the local worker with the hosted `tests` results, per commit (PPY-b02495).

While the cutover has not happened, the worker posts `ts (local, shadow)` and `python (local, shadow)` as commit statuses on every open pull
request's head commit (ci_queue.SHADOW_NAMES), and the hosted `tests` workflow still reports its check runs named `ts` and `python` (`ts (hosted)`
and `python (hosted)` after the cutover; both are read). This reads both for every pull request updated since a time and says, for each commit and
each check, whether they agree. Two results agree when both are final and both are success or both are not. Everything else is listed:

  disagree    both final and different. Each one has to be explained and fixed before the cutover (the first thing to look at is the local
              status's description: it names the failed group or the reason the suite could not run).
  incomplete  one side has no final result yet (missing, pending, cancelled). Not a disagreement, but not evidence of agreement either.

It also reports the wall clock from the first check posted on a commit to its last final `ts`/`python` result, hosted and local, as median and
90th percentile (the hosted gate was median 18 minutes, p90 45), and how many commits are pull requests into main or board-only
(only `project/` files changed), which the cutover needs shown.

Exit status: 0 when no check disagrees, 1 when one does, 2 when the command is wrong.

Usage:  scripts/ci-shadow-compare --since <time> [--repo OWNER/NAME] [--json]
        <time> is an ISO date or date-time (2026-12-12, 2026-12-12T08:00:00-05:00; no zone means this machine's) or an age such as 90m, 6h, 2d.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

import ci_queue

CHECKS = ci_queue.CHECKS
HOSTED_NAMES = {"ts": ("ts (hosted)", "ts"), "python": ("python (hosted)", "python")}  # the renamed one wins when both exist
AGE = re.compile(r"(\d+)\s*([mhd])")
UNITS = {"m": 60, "h": 3600, "d": 86400}
TARGET_COMPARED = 20  # PPY-b02495: at least twenty pull requests


def parse_since(text: str, now: float | None = None) -> float:
    """Epoch seconds. An age (90m, 6h, 2d) counts back from now; otherwise an ISO date or date-time."""
    now = time.time() if now is None else now
    age = AGE.fullmatch(text.strip())
    if age:
        return now - int(age.group(1)) * UNITS[age.group(2)]
    try:
        moment = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"cannot read {text!r} as a time: use an ISO date or date-time, or an age such as 90m, 6h, 2d") from None
    return (moment if moment.tzinfo else moment.astimezone()).timestamp()


def _epoch(text: str | None) -> float | None:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() if text else None


@dataclass
class Result:
    state: str  # success | failure | pending | missing
    detail: str = ""
    finished_at: float | None = None


@dataclass
class Check:
    name: str
    local: Result
    hosted: Result

    @property
    def verdict(self) -> str:
        final = ("success", "failure")
        if self.local.state not in final or self.hosted.state not in final:
            return "incomplete"
        return "agree" if self.local.state == self.hosted.state else "disagree"


@dataclass
class Commit:
    pr: int
    sha: str
    base: str
    board_only: bool
    checks: list[Check] = field(default_factory=list)
    hosted_seconds: float | None = None
    local_seconds: float | None = None

    @property
    def verdict(self) -> str:
        verdicts = {check.verdict for check in self.checks}
        return "disagree" if "disagree" in verdicts else "incomplete" if "incomplete" in verdicts else "agree"


def local_result(statuses: list[dict], name: str) -> Result:
    """The newest status of that name (the list is newest first, as GitHub returns it). error counts as failure."""
    for status in statuses:
        if status["context"] == name:
            state = {"success": "success", "failure": "failure", "error": "failure", "pending": "pending"}.get(status["state"], "pending")
            return Result(state, status.get("description") or "", _epoch(status.get("created_at")) if state in ("success", "failure") else None)
    return Result("missing")


def hosted_result(runs: list[dict], names: tuple[str, ...]) -> Result:
    """The newest check run under the first of the names that exists. Cancelled, skipped or neutral is not a result."""
    for name in names:
        named = sorted((run for run in runs if run["name"] == name), key=lambda run: run.get("started_at") or "", reverse=True)
        if not named:
            continue
        run = named[0]
        if run.get("status") != "completed":
            return Result("pending")
        conclusion = run.get("conclusion")
        state = "success" if conclusion == "success" else "failure" if conclusion in ("failure", "timed_out") else "pending"
        detail = "" if state != "pending" else f"hosted run {conclusion}"
        return Result(state, detail, _epoch(run.get("completed_at")) if state != "pending" else None)
    return Result("missing")


def compare_commit(pr: dict, statuses: list[dict], runs: list[dict], board_only: bool) -> Commit:
    commit = Commit(pr["number"], pr["head"]["sha"], pr["base"]["ref"], board_only)
    for check in CHECKS:
        commit.checks.append(Check(check, local_result(statuses, ci_queue.SHADOW_NAMES[check]), hosted_result(runs, HOSTED_NAMES[check])))
    local_names = set(ci_queue.SHADOW_NAMES.values())
    local_starts = [_epoch(s.get("created_at")) for s in statuses if s["context"] in local_names]
    hosted_starts = [_epoch(run.get("started_at")) for run in runs]
    local_ends = [check.local.finished_at for check in commit.checks if check.local.finished_at]
    hosted_ends = [check.hosted.finished_at for check in commit.checks if check.hosted.finished_at]
    if local_starts and len(local_ends) == len(CHECKS):
        commit.local_seconds = max(local_ends) - min(t for t in local_starts if t)
    if hosted_starts and len(hosted_ends) == len(CHECKS):
        commit.hosted_seconds = max(hosted_ends) - min(t for t in hosted_starts if t)
    return commit


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]


def minutes(seconds: float | None) -> str:
    return "-" if seconds is None else f"{seconds / 60:.1f}"


def collect(github, since: float, repo: str, board_only_of: Callable[[int], bool] | None = None) -> list[Commit]:
    """Every pull request of this repository updated since `since`, newest first, with both sides' results for its head commit."""
    board_only_of = board_only_of or (lambda number: all(f["filename"].startswith("project/") for f in github.get_all(f"pulls/{number}/files")) )
    found: list[Commit] = []
    page = 1
    while True:
        chunk = github.get(f"pulls?state=all&sort=updated&direction=desc&per_page=100&page={page}")
        for pr in chunk:
            if _epoch(pr["updated_at"]) < since:
                return found
            if (pr["head"].get("repo") or {}).get("full_name") != repo:
                continue  # a fork's commit never gets a local result
            sha = pr["head"]["sha"]
            statuses = github.get_all(f"commits/{sha}/statuses")
            runs = github.get(f"commits/{sha}/check-runs?per_page=100").get("check_runs", [])
            if not any(s["context"] in ci_queue.SHADOW_NAMES.values() for s in statuses):
                continue  # never seen by the worker: the shadow run did not exist for it, so there is nothing to compare
            found.append(compare_commit(pr, statuses, runs, board_only_of(pr["number"])))
        if len(chunk) < 100:
            return found
        page += 1


def report(commits: list[Commit]) -> tuple[str, int]:
    lines = []
    agree = [c for c in commits if c.verdict == "agree"]
    disagree = [c for c in commits if c.verdict == "disagree"]
    incomplete = [c for c in commits if c.verdict == "incomplete"]
    lines.append(f"compared {len(commits)} commits: {len(agree)} agree, {len(disagree)} disagree, {len(incomplete)} incomplete (target {TARGET_COMPARED} compared)")
    for title, group in (("DISAGREEMENTS", disagree), ("INCOMPLETE (no final result on one side)", incomplete)):
        if not group:
            continue
        lines += ["", title]
        for commit in group:
            for check in commit.checks:
                if check.verdict == ("disagree" if group is disagree else "incomplete") :
                    lines.append(f"  #{commit.pr} {commit.sha[:9]} {check.name}: local {check.local.state}, hosted {check.hosted.state}"
                                 + (f" | local says: {check.local.detail}" if check.local.detail else "")
                                 + (f" | hosted: {check.hosted.detail}" if check.hosted.detail else ""))
    both = [c for c in commits if c.hosted_seconds is not None and c.local_seconds is not None]
    lines += ["", f"push-to-result minutes (first check posted on the commit to its last final ts/python), {len(both)} commits with both sides final:"]
    for label, values in (("hosted", [c.hosted_seconds for c in both]), ("local ", [c.local_seconds for c in both])):
        lines.append(f"  {label}  median {minutes(statistics.median(values) if values else None)}  p90 {minutes(percentile(values, 0.9) if values else None)}")
    into_main = [c for c in commits if c.base == "main"]
    board = [c for c in commits if c.board_only]
    failing = [c for c in commits if any(ch.local.state == "failure" and ch.hosted.state == "failure" for ch in c.checks)]
    lines += ["", f"coverage: {len(into_main)} into main, {len(board)} board-only, {len(failing)} failing on both sides (the deliberately failing one belongs here)"]
    return "\n".join(lines), (1 if disagree else 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare local shadow results with hosted tests results, per commit.")
    parser.add_argument("--since", required=True)
    parser.add_argument("--repo", help="OWNER/NAME; default the repository gh sees")
    parser.add_argument("--json", action="store_true", help="print the comparison as JSON")
    options = parser.parse_args()
    try:
        since = parse_since(options.since)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    repo = options.repo or ci_queue.current_repository()
    commits = collect(ci_queue.GitHub(repo), since, repo)
    text, code = report(commits)
    if options.json:
        from dataclasses import asdict
        print(json.dumps([{**asdict(c), "verdict": c.verdict, "checks": [{**asdict(k), "verdict": k.verdict} for k in c.checks]} for c in commits], indent=2))
    else:
        print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
