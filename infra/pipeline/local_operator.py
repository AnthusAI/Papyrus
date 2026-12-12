"""The interaction layer of the account pipeline's local-operator mode (story PPY-f19db3).

stack_deploy.py does the deploying; this module is what makes it safe to run from a developer machine instead of GitHub Actions:

  * the checkout must be current: not behind or diverged from its upstream (apply also refuses unpushed commits), and the infra files must be committed;
  * the AWS credentials must be for the account the operator named (PAPYRUS_AWS_ACCOUNT_ID or AWS_ACCOUNT_ID), checked before any other call;
  * every change set is printed as a table and then executes, with no prompt; a Remove or Replace not on allowed-changes.json is still refused first.

Nothing here talks to AWS and nothing here imports stack_deploy (stack_deploy imports this file, and may run as a script). Git goes through
`runner`, which tests replace or point at a temporary repository.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path


class Refused(Exception):
    """A pre-flight check refused to go on. Nothing was created or executed."""


# Hard stop (PPY-964ed6): a Remove or Replace of one of these resource types is never allowed, not even when allowed-changes.json lists it. Losing one
# loses data or identity that cannot be rebuilt from Git (the rows, the objects, the users, the DNS zone, the key, the API), so a person does it by hand,
# on purpose, outside this tool.
PROTECTED_TYPES = {
    "AWS::DynamoDB::Table": "DynamoDB table",
    "AWS::DynamoDB::GlobalTable": "DynamoDB table",
    "AWS::S3::Bucket": "S3 bucket",
    "AWS::Cognito::UserPool": "Cognito user pool",
    "AWS::Route53::HostedZone": "Route 53 hosted zone",
    "AWS::KMS::Key": "KMS key",
    "AWS::AppSync::GraphQLApi": "AppSync API",
}


def protected_refusal(logical_id: str, resource_type: str, kind: str) -> str | None:
    """The plain refusal for a Remove or Replace (`kind`) of a protected resource type, else None. allowed-changes.json cannot lift it."""
    label = PROTECTED_TYPES.get(resource_type)
    if label is None or kind not in ("Remove", "Replace"):
        return None
    verb = "Removed" if kind == "Remove" else "Replaced"
    return (f"{logical_id} is a {label} ({resource_type}) and would be {verb}. Papyrus never {'removes' if kind == 'Remove' else 'replaces'} a {label} by itself, and allowed-changes.json cannot allow it: "
            "a person must do this by hand, outside the pipeline.")


def run_log_path(env=None) -> Path:
    """Where the local operator records each change set it executes: a JSON lines file in the user's Papyrus state folder (PAPYRUS_STATE_DIR, else ~/.papyrus)."""
    env = os.environ if env is None else env
    base = env.get("PAPYRUS_STATE_DIR") or str(Path.home() / ".papyrus")
    return Path(base).expanduser() / "local-operator-runs.jsonl"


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
    """The change set as a plain aligned table: action, logical id, type, replacement. What the run log shows about every change set before it executes."""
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


def print_change_set(stack: str, change_set: str, changes: list[dict], out=print) -> None:
    """Callable for Context.show. Prints the change set as a table so the run log records what is about to change; nothing is asked.

    Ryan decided on 2026-12-12 that a typed confirmation is not a useful safeguard here (nobody reads the tables), so a change set executes once
    it is printed. The Remove/Replace review against allowed-changes.json and the account check are what still stop a run.
    """
    out(f"\nChange set for {stack}:\n{render_table(changes)}\n")
    out(f"Executing change set {change_set}")


def record_run(stack: str, change_set: str, changes: list[dict], log: Path | None = None, now: datetime | None = None) -> dict:
    """Append one line to the run log for a change set that is about to execute: when, who, which stack, which change set and every resource change.
    The daily authority digest (`papyrus system authority digest`) reads this file."""
    entry = {
        "at": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "operator": os.environ.get("USER") or os.environ.get("USERNAME") or "unknown",
        "stack": stack,
        "changeSet": change_set,
        "changes": [{"action": i["ResourceChange"]["Action"], "logicalId": i["ResourceChange"]["LogicalResourceId"],
                     "type": i["ResourceChange"].get("ResourceType", ""), "replacement": i["ResourceChange"].get("Replacement", "")}
                    for i in changes if i.get("Type") == "Resource"],
    }
    target = log or run_log_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def show_and_record(stack: str, change_set: str, changes: list[dict], out=print, log: Path | None = None) -> None:
    """Callable for Context.show in a real local run: refuse a protected resource's Remove or Replace once more, print the table, record the run, and only then let it execute."""
    for item in changes:
        if item.get("Type") != "Resource":
            continue
        change = item["ResourceChange"]
        kind = "Remove" if change["Action"] == "Remove" else "Replace" if change.get("Replacement") == "True" else ""
        refusal = protected_refusal(change["LogicalResourceId"], change.get("ResourceType", ""), kind)
        if refusal:
            raise Refused(refusal)
    print_change_set(stack, change_set, changes, out=out)
    record_run(stack, change_set, changes, log=log)
