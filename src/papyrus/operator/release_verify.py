"""`papyrus system release verify [--site S] [--since-version V]`: run the post-release checks (infra/pipeline/post-release-checks.yaml).

Read-only. Each applicable check prints PASS, FAIL or MANUAL with its evidence. The exit code is 1 when any check fails, so a script can gate on it.
The process runner and the CloudWatch Logs client are injected, so tests run with fakes.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from papyrus_content.operator_errors import OperatorError

CHECKS_FILE = Path("infra") / "pipeline" / "post-release-checks.yaml"
KINDS = ("exit_within", "output_contains", "output_lacks", "logs_absent", "manual")
PASS, FAIL, MANUAL = "pass", "fail", "manual"
EVIDENCE_LINES = 12


@dataclass(frozen=True)
class Check:
    id: str
    site: str
    proves: tuple[str, ...]
    kind: str
    pass_means: str
    command: str = ""
    max_seconds: float = 0
    text: str = ""
    log_group_prefix: str = ""
    pattern: str = ""
    hours: int = 24
    since_version: str = ""


@dataclass
class Result:
    check: Check
    verdict: str
    evidence: str = ""
    seconds: float = 0.0


@dataclass
class Completed:
    exit_code: int
    output: str


Runner = Callable[[list[str]], Completed]
LogsClientFactory = Callable[[], Any]


def default_checks_path() -> Path:
    return Path(__file__).resolve().parents[3] / CHECKS_FILE


def load_checks(path: Path) -> list[Check]:
    if not path.is_file():
        raise OperatorError(f"No checks file at {path}. Run from a Papyrus checkout, or pass --checks PATH.")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise OperatorError(f"{path} is not valid YAML: {error}") from None
    rows = raw.get("checks") if isinstance(raw, dict) else None
    if not isinstance(rows, list) or not rows:
        raise OperatorError(f"{path} has no checks list.")
    checks: list[Check] = []
    seen: set[str] = set()
    for row in rows:
        check = _parse(row, path)
        if check.id in seen:
            raise OperatorError(f"{path}: check id {check.id} appears twice.")
        seen.add(check.id)
        checks.append(check)
    return checks


def _parse(row: Any, path: Path) -> Check:
    if not isinstance(row, dict):
        raise OperatorError(f"{path}: every check must be a mapping.")
    name = str(row.get("id") or "")
    for field_name in ("id", "site", "kind", "pass", "proves"):
        if not row.get(field_name):
            raise OperatorError(f"{path}: check {name or row} has no {field_name}.")
    kind = row["kind"]
    if kind not in KINDS:
        raise OperatorError(f"{path}: check {name} has kind {kind}; use one of {', '.join(KINDS)}.")
    needs = {"exit_within": ("command", "max_seconds"), "output_contains": ("command", "text"), "output_lacks": ("command", "text"),
             "logs_absent": ("log_group_prefix", "pattern"), "manual": ()}[kind]
    for field_name in needs:
        if not row.get(field_name):
            raise OperatorError(f"{path}: check {name} ({kind}) needs {field_name}.")
    return Check(id=name, site=str(row["site"]), proves=tuple(str(p) for p in row["proves"]), kind=kind, pass_means=str(row["pass"]), command=str(row.get("command") or ""),
                 max_seconds=float(row.get("max_seconds") or 0), text=str(row.get("text") or ""), log_group_prefix=str(row.get("log_group_prefix") or ""),
                 pattern=str(row.get("pattern") or ""), hours=int(row.get("hours") or 24), since_version=str(row.get("since_version") or ""))


def _version_key(version: str) -> tuple[int, ...]:
    numbers = re.findall(r"\d+", version.split("-")[0])
    if not numbers:
        raise OperatorError(f"{version} is not a version number.")
    return tuple(int(n) for n in numbers)


def applicable(checks: list[Check], site: str = "", since_version: str = "") -> list[Check]:
    """Checks for the site (all of them when no site is named; `all`-site checks always) and not older than ``since_version``."""
    chosen = []
    for check in checks:
        if site and check.site not in ("all", site):
            continue
        if since_version and check.since_version and _version_key(check.since_version) < _version_key(since_version):
            continue
        chosen.append(check)
    return chosen


def _tail(output: str) -> str:
    lines = [line for line in output.strip().splitlines() if line.strip()]
    if len(lines) > EVIDENCE_LINES:
        lines = [f"... ({len(lines) - EVIDENCE_LINES} earlier lines)"] + lines[-EVIDENCE_LINES:]
    return "\n".join(lines)


def _argv(check: Check, site: str) -> list[str]:
    line = check.command.replace("{site}", site if site and site != "all" else check.site)
    return line.split()


def _manual_site(check: Check, site: str) -> str:
    return site if site and check.site == "all" else check.site


def run_check(check: Check, runner: Runner, logs_factory: LogsClientFactory, site: str = "", now: Callable[[], float] = time.time) -> Result:
    if check.kind == "logs_absent":
        return _run_logs(check, logs_factory, now)
    effective = site if check.site == "all" and site else check.site
    argv = check.command.replace("{site}", effective).split() if check.command else []
    if check.site == "all" and site and argv and argv[0] == "papyrus" and "--site" not in argv:
        argv = [argv[0], "--site", site, *argv[1:]]
    if check.kind == "manual":
        if not argv:
            return Result(check, MANUAL, "No command to show; a person judges it.")
        done = runner(argv)
        return Result(check, MANUAL, f"$ {' '.join(argv)} (exit {done.exit_code})\n{_tail(done.output)}")
    started = time.monotonic()
    done = runner(argv)
    seconds = time.monotonic() - started
    shown = f"$ {' '.join(argv)} (exit {done.exit_code}, {seconds:.1f} s)\n{_tail(done.output)}"
    if done.exit_code != 0:
        return Result(check, FAIL, shown, seconds)
    if check.kind == "exit_within":
        verdict = PASS if seconds <= check.max_seconds else FAIL
        return Result(check, verdict, shown + (f"\ntook {seconds:.1f} s, over {check.max_seconds:g} s" if verdict == FAIL else ""), seconds)
    present = check.text in done.output
    verdict = PASS if present == (check.kind == "output_contains") else FAIL
    note = "" if verdict == PASS else f"\noutput {'lacks' if check.kind == 'output_contains' else 'contains'} {check.text!r}"
    return Result(check, verdict, shown + note, seconds)


def _run_logs(check: Check, logs_factory: LogsClientFactory, now: Callable[[], float]) -> Result:
    client = logs_factory()
    start_ms = int((now() - check.hours * 3600) * 1000)
    groups: list[str] = []
    for page in client.get_paginator("describe_log_groups").paginate(logGroupNamePrefix=check.log_group_prefix):
        groups.extend(group["logGroupName"] for group in page.get("logGroups", []))
    if not groups:
        return Result(check, FAIL, f"No log group starts with {check.log_group_prefix}; nothing was checked.")
    hits: list[str] = []
    for group in groups:
        for page in client.get_paginator("filter_log_events").paginate(logGroupName=group, startTime=start_ms, filterPattern=check.pattern):
            hits.extend(f"{group}: {event.get('message', '').strip()[:200]}" for event in page.get("events", []))
    scanned = f"{len(groups)} log group(s) searched for {check.pattern} over the last {check.hours} h"
    if hits:
        return Result(check, FAIL, f"{scanned}; {len(hits)} match(es):\n" + _tail("\n".join(hits)))
    return Result(check, PASS, f"{scanned}; no matches.")


def verify(checks: list[Check], runner: Runner, logs_factory: LogsClientFactory, site: str = "", now: Callable[[], float] = time.time) -> list[Result]:
    results = []
    for check in checks:
        try:
            results.append(run_check(check, runner, logs_factory, site, now))
        except Exception as error:  # a check that cannot run is a failure with its reason, never a silent skip
            results.append(Result(check, FAIL, f"The check could not run: {type(error).__name__}: {error}"))
    return results


def render(results: list[Result]) -> str:
    out = []
    for result in results:
        check = result.check
        out.append(f"{result.verdict.upper():6} {check.id} [{check.site}] proves {', '.join(check.proves)}")
        out.append(f"       pass means: {check.pass_means}")
        out.extend(f"       {line}" for line in result.evidence.splitlines())
    counts = {v: sum(1 for r in results if r.verdict == v) for v in (PASS, FAIL, MANUAL)}
    out.append(f"{counts[PASS]} pass, {counts[FAIL]} fail, {counts[MANUAL]} manual")
    return "\n".join(out)


def default_runner(argv: list[str]) -> Completed:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=300)
    except FileNotFoundError:
        return Completed(127, f"{argv[0]}: command not found")
    except subprocess.TimeoutExpired:
        return Completed(124, f"timed out after 300 s: {' '.join(argv)}")
    return Completed(done.returncode, done.stdout + done.stderr)


def default_logs_factory() -> Any:
    import boto3

    return boto3.client("logs")


USAGE = """\
Usage: papyrus --auth iam system release verify [--site SITE] [--since-version VERSION] [--checks PATH] [--json]

Runs the post-release checks of infra/pipeline/post-release-checks.yaml and prints pass, fail or manual with evidence. Read-only.
  --site SITE            Only the checks for that site (and the checks for all sites).
  --since-version V      Only the checks for changes released in V or later.
  --checks PATH          Another checks file.
  --json                 Print the results as JSON.
Exits 1 when any check fails.
"""


def verify_command(argv: list[str], *, runner: Runner = default_runner, logs_factory: LogsClientFactory = default_logs_factory, out=None) -> int:
    out = out or sys.stdout
    parser = argparse.ArgumentParser(prog="papyrus system release verify", add_help=False)
    parser.add_argument("--site", default="")
    parser.add_argument("--since-version", default="")
    parser.add_argument("--checks", default="")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--help", "-h", action="store_true")
    args = parser.parse_args(argv)
    if args.help:
        out.write(USAGE)
        return 0
    checks = applicable(load_checks(Path(args.checks) if args.checks else default_checks_path()), args.site, args.since_version)
    results = verify(checks, runner, logs_factory, args.site)
    if args.json:
        out.write(json.dumps([{"id": r.check.id, "site": r.check.site, "proves": list(r.check.proves), "verdict": r.verdict, "pass": r.check.pass_means, "evidence": r.evidence} for r in results], indent=2) + "\n")
    else:
        out.write(render(results) + "\n")
    return 1 if any(r.verdict == FAIL for r in results) else 0
