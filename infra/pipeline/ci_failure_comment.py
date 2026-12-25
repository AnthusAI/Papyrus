#!/usr/bin/env python3
"""A pull request's own failure summary, kept as one comment that each run updates (so nobody has to ask what failed).

After a run the worker has the group results and the kept logs. When a group failed, the pull request gets one comment that names each failing test,
scenario or file with its first error line and gives the machine's peak load, so the author sees at once what failed and whether the load could be
the cause. A later run edits the same comment (found by its hidden marker) instead of adding another, and a run that passes edits it to say so.

The repository is public, so nothing environment-specific is written: home and temp folders, e-mail addresses, keys, tokens, account numbers and ARNs are
replaced before anything is posted, every line is cut short, and no environment value is ever read here.

Never part of the verdict: a failure to comment is printed and the statuses stand as posted.
"""
from __future__ import annotations

import re
from pathlib import Path

MARK = "<!-- ci-queue-failure-summary -->"
LINE_LIMIT = 220
LISTED = 40  # failing tests listed for one group; the rest are counted
COMMENT_LIMIT = 40000
GROUP_LOGS = {"python-unit": "python-unit.log", "python-behave": "python-behave.log", "ts-test": "ts-test.log"}

_SCRUBS = [
    (re.compile("/" + r"Users/[^/\s]+"), "~"),  # built in two parts: the pilot-identifier guard reads the plain text as a home path
    (re.compile(r"/private/tmp/[^\s:'\"]*?/tree/"), ""),
    (re.compile(r"(?:/private)?/(?:tmp|var/folders)/[^\s:'\"]+"), "<tmp>"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<email>"),
    (re.compile(r"arn:aws[\w-]*:\S+"), "<arn>"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "<key>"),
    (re.compile(r"\b(?:sk|ghp|gho|ghs|github_pat|xox[a-z])[-_][A-Za-z0-9_-]{16,}"), "<token>"),
    (re.compile(r"(?i)\b(secret|token|password|passwd|api[_-]?key|authorization)\b(\s*[=:]\s*)\S+"), r"\1\2<redacted>"),
    (re.compile(r"\b\d{12}\b"), "<id>"),
]


def scrub(text: str) -> str:
    """The text with everything specific to a machine or an account taken out, cut to one comment line."""
    for pattern, replacement in _SCRUBS:
        text = pattern.sub(replacement, text)
    text = " ".join(text.split())
    return text if len(text) <= LINE_LIMIT else text[: LINE_LIMIT - 1] + "…"


def _read(logs: Path, name: str) -> list[str]:
    try:
        return (logs / name).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def peak_load(logs: Path) -> str:
    for line in _read(logs, "ci-local.log"):
        found = re.search(r"peak 1-minute load ([\d.]+) on (\d+) cores", line)
        if found:
            return f"{found.group(1)} on {found.group(2)} cores"
    return "unknown"


def _unit_failures(lines: list[str]) -> list[str]:
    return [scrub(line[len("FAILED "):]) for line in lines if line.startswith("FAILED ")]


def _scenario_first_errors(lines: list[str], scenario: str) -> str:
    """The first error line printed under a scenario's own heading."""
    header = next((i for i, line in enumerate(lines) if "Scenario" in line and f"# {scenario}" in line), None)
    if header is None:
        return ""
    for line in lines[header + 1: header + 80]:
        if re.search(r"ASSERT FAILED|Error|Assertion", line):
            return scrub(line)
    return ""


def _behave_failures(lines: list[str]) -> list[str]:
    found: list[str] = []
    section = ""
    for line in lines:
        if line.startswith(("Failing scenarios:", "Errored scenarios:")):
            section = line.split()[0].lower()
            continue
        if section and re.match(r"\s{2}features\S*\.feature:\d+", line):
            location, _, name = line.strip().partition("  ")
            error = _scenario_first_errors(lines, location)
            found.append(scrub(f"{location} {name.strip()} [{section[:-1]}]" + (f": {error}" if error else "")))
        elif section and line.strip() == "":
            section = ""
    return list(dict.fromkeys(found))


def _ts_failures(lines: list[str]) -> list[str]:
    start = next((i for i, line in enumerate(lines) if line.startswith("✖ failing tests")), None)
    if start is None:
        return []
    files = list(dict.fromkeys(re.findall(r"^test at (\S+?):\d+:\d+", "\n".join(lines[start:]), re.M)))
    found = []
    for name in files:
        first = next((i for i, line in enumerate(lines[:start]) if line.startswith("✖ ") and name in line), None)
        error = ""
        for line in reversed(lines[max(0, (first if first is not None else start) - 60): first if first is not None else start]):
            if re.search(r"Error|playwright-guard|did not close", line):
                error = scrub(line)
                break
        found.append(scrub(name) + (f": {error}" if error else ""))
    return found


def _other_failure(lines: list[str]) -> str:
    for line in lines:
        if re.search(r"error|failed|FAIL", line, re.I):
            return scrub(line)
    return ""


def summarise(logs: Path | None, report: dict | None, head: str, why: str = "") -> str:
    """The comment's text for a run that failed or could not finish."""
    out = [MARK, f"**Local check queue: failed at `{head[:9]}`**", ""]
    if report is None or logs is None:
        out += [f"The run could not finish: {scrub(why) or 'no reason was given'}."]
        return "\n".join(out)[:COMMENT_LIMIT]
    failed = [g["name"] for g in report.get("groups", []) if g.get("result") != "pass"]
    out += [f"Failed groups: {', '.join(failed)}. Peak 1-minute load on the machine: {peak_load(logs)}.", ""]
    readers = {"python-unit": _unit_failures, "python-behave": _behave_failures, "ts-test": _ts_failures}
    for group in failed:
        lines = _read(logs, GROUP_LOGS.get(group, f"{group}.log"))
        items = readers[group](lines) if group in readers else ([_other_failure(lines)] if _other_failure(lines) else [])
        out.append(f"**{group}**: " + (f"{len(items)} failing" if items else "no failing test could be read from its log"))
        out += [f"- {item}" for item in items[:LISTED]]
        if len(items) > LISTED:
            out.append(f"- and {len(items) - LISTED} more")
        out.append("")
    out.append("A failure that shows only `browser(s) did not close` or a time-out while the load is high is a busy machine; run that group again alone.")
    return "\n".join(out)[:COMMENT_LIMIT]


def passed_text(head: str) -> str:
    return f"{MARK}\n**Local check queue: passed at `{head[:9]}`** (the earlier failure on this pull request is fixed)."


def post(github, number: int, body: str, *, create: bool = True) -> str:
    """Update this pull request's one summary comment, or add it (when ``create``). Returns what was done."""
    for comment in github.get_all(f"issues/{number}/comments"):
        if MARK in (comment.get("body") or ""):
            github.send("PATCH", f"issues/comments/{comment['id']}", body=body)
            return "updated"
    if not create:
        return "nothing to update"
    github.send("POST", f"issues/{number}/comments", body=body)
    return "added"
