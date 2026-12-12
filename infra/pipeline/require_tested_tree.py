#!/usr/bin/env python3
"""Stop a release or a stack deploy unless the local gate posted success for this commit's code tree (PPY-213725).

release.yml and stack-deploy.yml used to call the hosted tests before they published or deployed. The suite now runs on our own hardware (ci_worker.py) and
its result is the commit statuses `ts` and `python` on a pull request's head commit, whose descriptions carry the code tree they vouch for. This finds a
success for the code tree of the commit being released (reuse_green_tests.py's key: the tree without the board), looking where the same tree turns up:
the commit itself, the pull requests it came from, the heads of the newest closed and open pull requests, and the newest commits of develop and main (the
worker's own lookup, ci_worker.earlier_success). No result means the run stops and says so; nothing here starts a run.

Usage (from a workflow, with GH_TOKEN): python3 infra/pipeline/require_tested_tree.py [--sha SHA] [--repo OWNER/NAME]
Defaults: GITHUB_SHA, GITHUB_REPOSITORY. Writes a line to GITHUB_STEP_SUMMARY when it is set. Exit 0 found, 1 not found.
"""
from __future__ import annotations

import argparse
import os
import sys

import ci_queue
import ci_worker
import reuse_green_tests

HOW_TO_GET_ONE = (
    "Run `scripts/ci-queue status` to see whether the pull request is waiting, start `scripts/ci-worker` on the machine in use for coding "
    "(docs/ci-local-gate.md), or follow the break-glass steps there. Nothing was deployed."
)


def candidates_for(github, repo: str, sha: str) -> list[str]:
    heads: list[str] = [sha]
    for pr in github.get(f"commits/{sha}/pulls"):
        heads += [c["sha"] for c in github.get_all(f"pulls/{pr['number']}/commits")]
    heads += [pr.head_sha for pr in ci_queue.same_repository(ci_queue.pull_requests(github), repo)]
    return heads + ci_worker.recent_heads(github, repo)


def find(github, repo: str, sha: str, tree_of=None) -> tuple[str, dict | None]:
    tree = (tree_of or (lambda commit: reuse_green_tests.commit_tree(repo, commit)))(sha)
    return tree, ci_queue.tested_success(github, tree, candidates_for(github, repo, sha), ci_queue.GATE_NAMES)


def message(sha: str, tree: str, found: dict | None) -> str:
    if found:
        return f"Code tree {tree} of {sha[:9]} has ts and python success on {found['sha'][:9]}: {found['description']}"
    return f"No success for ts and python exists for the code tree {tree} of {sha[:9]}, so nothing is released or deployed from it. {HOW_TO_GET_ONE}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Require ts and python success for this commit's code tree.")
    parser.add_argument("--sha", default=os.environ.get("GITHUB_SHA"))
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    options = parser.parse_args()
    if not options.sha or not options.repo:
        parser.error("--sha and --repo, or GITHUB_SHA and GITHUB_REPOSITORY, are required")
    tree, found = find(ci_queue.GitHub(options.repo), options.repo, options.sha)
    text = message(options.sha, tree, found)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(text + "\n")
    if not found:
        print(f"::error::{text}")
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
