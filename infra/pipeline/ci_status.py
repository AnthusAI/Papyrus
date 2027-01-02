#!/usr/bin/env python3
"""Turn a `scripts/ci-local --report` file into the two commit statuses the branch rules require, `ts` and `python` (PPY-9c048e).

The rulesets `develop-needs-green-tests` and `main-needs-green-tests` require checks named `ts` and `python`. A run on our own hardware reports
under those names as commit statuses on the pull request's head sha, so the rulesets do not change. Only people with write access to the
repository can post a status, which is the whole of the trust model: the private site repos trust a local script by convention, and this
adds only the part the rulesets can see.

A status is `success` only when every group of its aggregate ran and passed. A group that failed makes its aggregate `failure` and names the
first failed group. A report whose `lock_check` is missing or not ok posts nothing at all (a pass on packages that differ from the lock proves nothing). A report that lacks a group (a run with --only, an interrupted run) and has no failure posts nothing for that aggregate:
absence is never a pass, and never a false failure either. The description holds the code tree (the key of reuse_green_tests.py), the base sha
and the seconds; nothing about the machine, its paths or its user.

Usage:  python3 infra/pipeline/ci_status.py --report FILE --sha HEAD_SHA [--repo OWNER/NAME] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from typing import Callable, NamedTuple

#: Which ci-local groups make up each required check. Together they are every group of scripts/ci-local (a test holds the two lists equal).
AGGREGATES: dict[str, tuple[str, ...]] = {
    "ts": ("ts-check", "ts-policy", "ts-boundary", "ts-build", "ts-misc", "ts-test"),
    "python": ("python-unit", "python-behave", "python-checks"),
}
KNOWN_GROUPS = frozenset(group for groups in AGGREGATES.values() for group in groups)
SCHEMA = 1
DESCRIPTION_LIMIT = 140  # GitHub's limit for a status description
SHA = re.compile(r"[0-9a-f]{40}")


class Status(NamedTuple):
    context: str
    state: str  # success | failure
    description: str


def load_report(text: str) -> dict:
    report = json.loads(text)
    if report.get("schema") != SCHEMA:
        raise ValueError(f"unknown report schema {report.get('schema')!r}")
    if not SHA.fullmatch(report.get("code_tree", "")):
        raise ValueError("the report has no valid code tree")
    return report


def _facts(report: dict, seconds: float) -> str:
    base = str(report.get("base") or "")[:7]
    return f"tree {report['code_tree']}" + (f" base {base}" if base else "") + f" in {seconds:.0f}s"


def statuses(report: dict) -> tuple[list[Status], list[str]]:
    """The statuses to post and, for each aggregate left out, why. Group names come from AGGREGATES, never from the report's text."""
    results = {group["name"]: group for group in report.get("groups", []) if group.get("name") in KNOWN_GROUPS}
    posted: list[Status] = []
    left_out: list[str] = []
    lock_check = report.get("lock_check")
    if not (isinstance(lock_check, dict) and lock_check.get("ok") is True):
        # The installed packages were not shown to match the lock files, so no group's pass vouches for what ships: post nothing.
        return [], [f"{context}: the lock check did not pass (installed packages not proven to match poetry.lock and package-lock.json)" for context in AGGREGATES]
    for context, groups in AGGREGATES.items():
        ran = [results[name] for name in groups if name in results]
        failed = [group["name"] for group in ran if group.get("result") != "pass"]
        missing = [name for name in groups if name not in results]
        seconds = sum(float(group.get("seconds", 0)) for group in ran)
        if failed:
            posted.append(Status(context, "failure", f"{failed[0]} failed; {_facts(report, seconds)}"[:DESCRIPTION_LIMIT]))
        elif missing:
            left_out.append(f"{context}: no result for {', '.join(missing)}")
        else:
            posted.append(Status(context, "success", f"every {context} group passed; {_facts(report, seconds)}"[:DESCRIPTION_LIMIT]))
    return posted, left_out


def gh_post(repo: str, sha: str, status: Status) -> None:
    subprocess.run(
        ["gh", "api", f"repos/{repo}/statuses/{sha}", "-f", f"state={status.state}", "-f", f"context={status.context}", "-f", f"description={status.description}"],
        check=True, capture_output=True, text=True,
    )


def post_all(repo: str, sha: str, report: dict, post: Callable[[str, str, Status], None] = gh_post) -> tuple[list[Status], list[str]]:
    if not SHA.fullmatch(sha):
        raise ValueError(f"not a full commit sha: {sha!r}")
    posted, left_out = statuses(report)
    for status in posted:
        post(repo, sha, status)
    return posted, left_out


def current_repository() -> str:
    return subprocess.run(["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"], check=True, capture_output=True, text=True).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="Post the ts and python commit statuses from a ci-local report.")
    parser.add_argument("--report", required=True)
    parser.add_argument("--sha", required=True, help="the full sha of the pull request's head commit")
    parser.add_argument("--repo", help="OWNER/NAME; default the repository gh sees")
    parser.add_argument("--dry-run", action="store_true", help="print what would be posted")
    options = parser.parse_args()
    report = load_report(open(options.report, encoding="utf-8").read())
    if options.dry_run:
        posted, left_out = statuses(report)
    else:
        posted, left_out = post_all(options.repo or current_repository(), options.sha, report)
    for status in posted:
        print(f"{'would post' if options.dry_run else 'posted'} {status.context}: {status.state}: {status.description}")
    for reason in left_out:
        print(f"not posted ({reason})")
    return 0 if posted or not left_out else 1


if __name__ == "__main__":
    sys.exit(main())
