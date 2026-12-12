"""The interaction layer of the account pipeline's local-operator mode (story PPY-f19db3).

stack_deploy.py does the deploying; this module is what makes it safe to run from a developer machine instead of GitHub Actions:

  * the checkout must be current: not behind or diverged from its upstream (apply also refuses unpushed commits), and the infra files must be committed;
  * the AWS credentials must be for the account the operator named (PAPYRUS_AWS_ACCOUNT_ID or AWS_ACCOUNT_ID), checked before any other call;
  * every change set is printed as a table and executes only after the operator types its name back exactly.

Nothing here talks to AWS and nothing here imports stack_deploy (stack_deploy imports this file, and may run as a script). Git goes through
`runner`, which tests replace or point at a temporary repository.
"""
from __future__ import annotations

import os
import subprocess
import sys
import termios
from datetime import datetime, timezone
from pathlib import Path


class Refused(Exception):
    """A pre-flight check refused to go on. Nothing was created or executed."""


def expected_account(env=None) -> str:
    env = os.environ if env is None else env
    return (env.get("PAPYRUS_AWS_ACCOUNT_ID") or env.get("AWS_ACCOUNT_ID") or "").strip()


def assert_account(cloud, env=None) -> None:
    """The first AWS call of a local run. The caller identity must be the account the operator named; no other call is made before this passes."""
    expected = expected_account(env)
    if not expected:
        raise Refused("set PAPYRUS_AWS_ACCOUNT_ID (or AWS_ACCOUNT_ID) to the 12-digit id of the account this profile must be signed in to")
    if cloud.account() != expected:
        raise Refused("the AWS profile in use is signed in to a different account than PAPYRUS_AWS_ACCOUNT_ID / AWS_ACCOUNT_ID; check --profile and run `aws sso login`")


def _git(root: Path, *args: str, runner=subprocess.run) -> subprocess.CompletedProcess:
    return runner(["git", "-C", str(root), *args], capture_output=True, text=True)


def _git_ok(root: Path, *args: str, runner=subprocess.run) -> str:
    done = _git(root, *args, runner=runner)
    if done.returncode != 0:
        raise Refused(f"git {' '.join(args)} failed in {root}: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


def is_git_checkout(root: Path, runner=subprocess.run) -> bool:
    return _git(root, "rev-parse", "--is-inside-work-tree", runner=runner).returncode == 0


def dirty_files(root: Path, pathspecs: list[str], runner=subprocess.run) -> list[str]:
    """Files under the pathspecs that are modified, staged or untracked (ignored files do not count)."""
    done = _git(root, "status", "--porcelain", "--untracked-files=all", "--", *pathspecs, runner=runner)
    if done.returncode != 0:
        raise Refused(f"git status failed in {root}: {(done.stderr or done.stdout).strip()}")
    return [line[3:] for line in done.stdout.splitlines() if line.strip()]   # "XY path": the status columns are significant, so no strip()


def check_checkout(root: Path, infra_paths: list[str], runner=subprocess.run, allow_ahead: bool = True) -> str:
    """Refuse a stale or modified checkout. Returns the short sha of HEAD.

    `git fetch` first, then HEAD is compared with its upstream branch (origin/<branch>): behind or diverged is "pull first". With
    `allow_ahead` false (apply) unpushed commits are refused too, because the account must be defined in Git, not on one laptop.
    `infra_paths` are the pathspecs, relative to `root`, whose uncommitted changes are refused.
    """
    if not is_git_checkout(root, runner=runner):
        raise Refused(f"{root} is not a git checkout")
    fetched = _git(root, "fetch", "--quiet", runner=runner)
    if fetched.returncode != 0:
        raise Refused(f"git fetch failed, so the checkout cannot be compared with origin: {(fetched.stderr or fetched.stdout).strip()}")
    upstream = _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", runner=runner)
    if upstream.returncode != 0:
        raise Refused("the current branch has no upstream (origin/<branch>), so freshness cannot be checked; check out the branch that tracks origin")
    counts = _git_ok(root, "rev-list", "--left-right", "--count", "HEAD...@{u}", runner=runner).split()
    ahead, behind = int(counts[0]), int(counts[1])
    name = upstream.stdout.strip()
    if behind and ahead:
        raise Refused(f"this checkout has diverged from {name} ({ahead} ahead, {behind} behind): pull first (git pull --rebase), then run again")
    if behind:
        raise Refused(f"this checkout is {behind} commit(s) behind {name}: pull first (git pull), then run again")
    if ahead and not allow_ahead:
        raise Refused(f"this checkout is {ahead} commit(s) ahead of {name}: push first, because the account is defined in Git, not on one machine")
    dirty = dirty_files(root, infra_paths, runner=runner)
    if dirty:
        raise Refused("uncommitted changes in the infra files, commit and push them first: " + ", ".join(dirty))
    return _git_ok(root, "rev-parse", "--short=7", "HEAD", runner=runner)


def run_tag(short_sha: str, now: datetime | None = None) -> str:
    """`local-<short sha>-<UTC timestamp>`: the change set name's tail, which says where the change set came from."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    return f"local-{short_sha}-{stamp}"


def render_table(changes: list[dict]) -> str:
    """The change set as a plain aligned table: action, logical id, type, replacement. Everything a person must read before typing the name."""
    rows = [("Action", "Logical id", "Type", "Replacement")]
    for item in changes:
        if item.get("Type") != "Resource":
            continue
        change = item["ResourceChange"]
        rows.append((change["Action"], change["LogicalResourceId"], change.get("ResourceType", ""), change.get("Replacement", "")))
    widths = [max(len(row[i]) for row in rows) for i in range(4)]
    lines = ["  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip() for row in rows]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)


def discard_pending_input(stdin) -> None:
    """Throw away whatever was typed before now, so only keys pressed after the prompt appears can answer it.

    A stray Return, or a word typed while a long step (an `npm ci`) ran before the prompt, is already buffered by the terminal and would
    otherwise be read as the answer and cancel the change set. Standard input with no real file descriptor, or one that is not a terminal,
    has nothing to discard.
    """
    try:
        fd = stdin.fileno()
    except (AttributeError, OSError, ValueError):
        return
    if os.isatty(fd):
        termios.tcflush(fd, termios.TCIFLUSH)


class Confirmer:
    """Callable for Context.confirm. Prints the change set and returns True only when the operator types the change set name back exactly.

    Anything else (other text, an empty line, end of input) is a refusal; the caller then deletes the unexecuted change set. There is no
    default, no `--yes` and no environment switch: the only way to execute is to type the name. Input typed before the prompt appears is
    discarded (`flush`), so it can neither confirm nor cancel.
    """

    def __init__(self, stdin=None, out=print, flush=discard_pending_input):
        self.stdin = sys.stdin if stdin is None else stdin
        self.out = out
        self.flush = flush

    def __call__(self, stack: str, change_set: str, changes: list[dict]) -> bool:
        self.out(f"\nChange set for {stack}:\n{render_table(changes)}\n")
        self.out(f"To execute it, type the change set name exactly and press return (anything else cancels):\n  {change_set}")
        self.flush(self.stdin)
        line = self.stdin.readline()
        if line == "":
            self.out("end of input: cancelled")
            return False
        answer = line.rstrip("\r\n")
        if answer != change_set:
            self.out("that is not the change set name: cancelled")
            return False
        return True


def require_terminal(stdin=None) -> None:
    stdin = sys.stdin if stdin is None else stdin
    if not stdin.isatty():
        raise Refused("local-apply needs a person at a terminal: it asks you to type each change set name and never runs unattended")
