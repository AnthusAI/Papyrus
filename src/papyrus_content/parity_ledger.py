"""The ledger of what the command line has that the connector does not: one file per work item in ``data/cli_only/``.

A command-line-only verb, a registered verb the hosted tools withhold, a command-line flag that is not a local file, a ``principal.is_operator`` branch and a command
with ``cli_available=False`` each need a written reason here. The lasting categories are local, machine and break-glass. ``move`` and ``delete`` are temporary: their
count may not exceed the ceiling stored in ``GW1.json``, and the ceiling may only be lowered, never above ``HIGHEST_CEILING_EVER``.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

LEDGER_DIRECTORY = Path(__file__).parent / "data" / "cli_only"
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT_FOR_OPERATOR_BRANCHES = Path(__file__).resolve().parents[1]

LASTING_CATEGORIES = ("local", "machine", "break-glass")
TEMPORARY_CATEGORIES = ("move", "delete")
CATEGORIES = LASTING_CATEGORIES + TEMPORARY_CATEGORIES
HIGHEST_CEILING_EVER = 312
CEILING_KEY = "ceiling_of_move_and_delete_entries"
OPERATOR_BRANCH_PATTERN = re.compile(r'principal\.is_operator|"is_operator"')
SECTIONS_KEYED_BY_WORDS = ("verbs", "hosted_withheld", "non_local_cli_flags", "cli_unavailable_commands")
MINIMUM_WORDS_IN_A_REASON = 8


def ledger_files() -> list[Path]:
    return sorted(path for path in LEDGER_DIRECTORY.glob("*.json") if not path.name.startswith("_"))


def load_ledger_files() -> dict[str, dict[str, Any]]:
    return {path.stem: json.loads(path.read_text()) for path in ledger_files()}


def entries_of(section: str, files: dict[str, dict[str, Any]] | None = None) -> dict[str, tuple[str, dict[str, Any]]]:
    """Every entry of one section, keyed by its words or route, with the item file that holds it. A key held by two files is reported by ``duplicated_keys``."""
    found: dict[str, tuple[str, dict[str, Any]]] = {}
    for item, body in (files if files is not None else load_ledger_files()).items():
        for key, entry in body.get(section, {}).items():
            found.setdefault(key, (item, entry))
    return found


def duplicated_keys(files: dict[str, dict[str, Any]] | None = None) -> list[str]:
    seen: dict[tuple[str, str], str] = {}
    duplicates = []
    for item, body in (files if files is not None else load_ledger_files()).items():
        for section in SECTIONS_KEYED_BY_WORDS:
            for key in body.get(section, {}):
                if (section, key) in seen:
                    duplicates.append(f"{section}: {key} is in {seen[(section, key)]} and {item}")
                seen[(section, key)] = item
    return duplicates


def is_a_written_reason(reason: object) -> bool:
    return isinstance(reason, str) and reason[:1].isupper() and reason.rstrip().endswith(".") and len(reason.split()) >= MINIMUM_WORDS_IN_A_REASON


def problems_with_verb_entry(words: str, entry: dict[str, Any], lane_of_verb: str | None) -> list[str]:
    problems = []
    category = entry.get("category")
    if category not in CATEGORIES:
        return [f"{words}: unknown category {category}"]
    if not is_a_written_reason(entry.get("reason")):
        problems.append(f"{words}: the reason must be a full sentence of at least {MINIMUM_WORDS_IN_A_REASON} words ending in a full stop")
    if not str(entry.get("tracked", "")).startswith("PPY-"):
        problems.append(f"{words}: no board item")
    if lane_of_verb is not None and entry.get("lane") != lane_of_verb:
        problems.append(f"{words}: listed as lane {entry.get('lane')} but is {lane_of_verb}")
    if category == "machine":
        definition = entry.get("defined_in")
        if not definition or not (REPOSITORY_ROOT / definition).exists():
            problems.append(f"{words}: a machine verb must name the path of the file that runs it, and {definition} does not exist")
    if category == "break-glass" and not str(entry.get("decision", "")).strip():
        problems.append(f"{words}: a break-glass verb must name the owner's decision id")
    return problems


def temporary_entry_count(files: dict[str, dict[str, Any]] | None = None) -> int:
    return sum(1 for _, entry in entries_of("verbs", files).values() if entry.get("category") in TEMPORARY_CATEGORIES)


def stored_ceiling(files: dict[str, dict[str, Any]] | None = None) -> int:
    return (files if files is not None else load_ledger_files())["GW1"][CEILING_KEY]


def operator_branch_counts() -> dict[str, int]:
    counts = {}
    for path in sorted(PACKAGE_ROOT_FOR_OPERATOR_BRANCHES.rglob("*.py")):
        if path.name.endswith("_test.py") or path == Path(__file__).resolve():
            continue
        count = len(OPERATOR_BRANCH_PATTERN.findall(path.read_text()))
        if count:
            counts[path.relative_to(PACKAGE_ROOT_FOR_OPERATOR_BRANCHES).as_posix()] = count
    return counts
