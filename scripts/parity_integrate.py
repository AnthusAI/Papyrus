#!/usr/bin/env python3
"""Integrate the parity work-item branches.

Two steps, both safe to repeat:

* ``merge ITEM [ITEM ...]`` puts the branches ``parity/<item>`` into the current integration branch in dependency order. It first reports every file that more than
  one branch changes and refuses to merge when there is one, unless ``--allow-conflicts`` is given. ``--plan`` reports and merges nothing.
* ``finish`` (the default) runs on the integration branch after the merges. It removes the ledger entries of verbs a parity module now declares, deletes a ledger file
  that has nothing left, checks that every file left names an item, lowers the ceiling to the number of temporary entries left, regenerates the command docs and the
  feature chapter pages, and prints the verbs moved. A second run changes nothing.

The work items and their dependencies come from ``--work-items`` (the ``work-items.json`` of the plan); without it the items merge in the order given.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
LEDGER_RELATIVE_DIRECTORY = Path("src/papyrus_content/data/cli_only")
CEILING_ITEM = "GW1"
CEILING_KEY = "ceiling_of_move_and_delete_entries"
TEMPORARY_CATEGORIES = ("move", "delete")
SECTIONS_KEYED_BY_WORDS = ("verbs", "hosted_withheld", "non_local_cli_flags", "cli_unavailable_commands")
DOCUMENT_GENERATORS = ("scripts/generate_command_docs.py", "scripts/generate_feature_chapters.py")
BRANCH_PREFIX = "parity/"


class IntegrationError(Exception):
    pass


def branch_of_item(item: str) -> str:
    return f"{BRANCH_PREFIX}{item.lower()}"


def dependencies_by_item(work_items_path: Path | None) -> dict[str, tuple[str, ...]]:
    if work_items_path is None:
        return {}
    items = json.loads(work_items_path.read_text())["items"]
    return {item["key"]: tuple(item.get("depends_on", ())) for item in items}


def merge_order(requested: Sequence[str], dependencies: dict[str, tuple[str, ...]]) -> list[str]:
    """The requested items so that each comes after the requested items it depends on, directly or through an item that is not requested. Ties keep the requested order."""
    requested_set = set(requested)

    def requested_ancestors(item: str, seen: frozenset[str] = frozenset()) -> set[str]:
        found: set[str] = set()
        for parent in dependencies.get(item, ()):
            if parent in seen:
                raise IntegrationError(f"The dependencies of {item} loop back through {parent}.")
            if parent in requested_set:
                found.add(parent)
            found |= requested_ancestors(parent, seen | {item})
        return found

    ancestors = {item: requested_ancestors(item) for item in requested}
    ordered: list[str] = []
    waiting = list(dict.fromkeys(requested))
    while waiting:
        ready = [item for item in waiting if ancestors[item] <= set(ordered)]
        if not ready:
            raise IntegrationError(f"No order satisfies the dependencies of {', '.join(waiting)}.")
        ordered.append(ready[0])
        waiting.remove(ready[0])
    return ordered


def run_git(root: Path, *arguments: str, check: bool = True) -> subprocess.CompletedProcess:
    completed = subprocess.run(["git", *arguments], cwd=root, capture_output=True, text=True)
    if check and completed.returncode != 0:
        raise IntegrationError(f"git {' '.join(arguments)} failed: {(completed.stderr or completed.stdout).strip()}")
    return completed


def files_changed_by_branch(root: Path, branch: str, into: str = "HEAD") -> frozenset[str]:
    base = run_git(root, "merge-base", into, branch).stdout.strip()
    changed = run_git(root, "diff", "--name-only", f"{base}..{branch}").stdout.split()
    return frozenset(changed)


def file_conflicts(changes_by_item: dict[str, frozenset[str]]) -> dict[str, list[str]]:
    """Each file that more than one item changes, with the items that change it."""
    owners: dict[str, list[str]] = {}
    for item, files in changes_by_item.items():
        for path in sorted(files):
            owners.setdefault(path, []).append(item)
    return {path: items for path, items in sorted(owners.items()) if len(items) > 1}


def merge_branches(root: Path, requested: Sequence[str], dependencies: dict[str, tuple[str, ...]], *, plan_only: bool, allow_conflicts: bool, out=print) -> list[str]:
    order = merge_order(requested, dependencies)
    for item in order:
        if run_git(root, "rev-parse", "--verify", "--quiet", branch_of_item(item), check=False).returncode != 0:
            raise IntegrationError(f"The branch {branch_of_item(item)} does not exist.")
    changes = {item: files_changed_by_branch(root, branch_of_item(item)) for item in order}
    conflicts = file_conflicts(changes)
    out(f"Merge order: {', '.join(order)}")
    for item in order:
        out(f"  {item}: {len(changes[item])} files")
    if conflicts:
        out("Files changed by more than one branch:")
        for path, items in conflicts.items():
            out(f"  {path}: {', '.join(items)}")
    else:
        out("No file is changed by more than one branch.")
    if conflicts and not allow_conflicts:
        raise IntegrationError("Refusing to merge: fix the overlap on the branches, or pass --allow-conflicts.")
    if plan_only:
        return []
    merged = []
    for item in order:
        message = f"Merge branch '{branch_of_item(item)}' into the integration branch"
        outcome = run_git(root, "merge", "--no-ff", "-m", message, branch_of_item(item), check=False)
        if outcome.returncode != 0:
            run_git(root, "merge", "--abort", check=False)
            raise IntegrationError(f"Merging {branch_of_item(item)} failed and was aborted: {(outcome.stdout + outcome.stderr).strip()}")
        merged.append(item)
        out(f"Merged {branch_of_item(item)}")
    return merged


def write_ledger_file(path: Path, body: dict) -> None:
    path.write_text(json.dumps(body, indent=1, ensure_ascii=True) + "\n")


def is_empty_of_entries(body: dict) -> bool:
    return not any(body.get(section) for section in (*SECTIONS_KEYED_BY_WORDS, "operator_branches"))


@dataclass
class FinishReport:
    removed_entries: dict[str, list[str]] = field(default_factory=dict)
    deleted_files: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    previous_ceiling: int = 0
    new_ceiling: int = 0
    moved_verbs: list[str] = field(default_factory=list)

    @property
    def changed_anything(self) -> bool:
        return bool(self.removed_entries or self.deleted_files or self.new_ceiling != self.previous_ceiling)


def finish_ledger(ledger_directory: Path, moved_verbs: Iterable[str], known_items: Iterable[str] | None = None) -> FinishReport:
    """Prune the ledger in place. A ``move`` or ``delete`` entry for a verb a parity module declares is removed; a lasting entry for such a verb is a contradiction
    and is reported, not removed."""
    moved = set(moved_verbs)
    report = FinishReport(moved_verbs=sorted(moved))
    bodies = {path.stem: json.loads(path.read_text()) for path in sorted(ledger_directory.glob("*.json"))}
    for item, body in bodies.items():
        path = ledger_directory / f"{item}.json"
        verbs = body.get("verbs", {})
        for words in sorted(verbs):
            if words not in moved:
                continue
            if verbs[words].get("category") in TEMPORARY_CATEGORIES:
                del verbs[words]
                report.removed_entries.setdefault(item, []).append(words)
            else:
                report.problems.append(f"{item}: {words} is declared by a parity module but its ledger entry is the lasting category {verbs[words].get('category')}.")
        if item in report.removed_entries:
            write_ledger_file(path, body)
    for item, body in list(bodies.items()):
        if body.get("item") != item:
            report.problems.append(f"{item}.json names the item {body.get('item')!r}.")
        if known_items is not None and item not in set(known_items):
            report.problems.append(f"{item}.json belongs to no work item.")
        if item != CEILING_ITEM and is_empty_of_entries(body):
            (ledger_directory / f"{item}.json").unlink()
            del bodies[item]
            report.deleted_files.append(f"{item}.json")
    temporary_count = sum(1 for body in bodies.values() for entry in body.get("verbs", {}).values() if entry.get("category") in TEMPORARY_CATEGORIES)
    ceiling_body = bodies.get(CEILING_ITEM)
    if ceiling_body is None:
        report.problems.append(f"{CEILING_ITEM}.json, which holds the ceiling, is missing.")
        return report
    report.previous_ceiling = ceiling_body[CEILING_KEY]
    report.new_ceiling = min(report.previous_ceiling, temporary_count)
    if report.new_ceiling != report.previous_ceiling:
        ceiling_body[CEILING_KEY] = report.new_ceiling
        write_ledger_file(ledger_directory / f"{CEILING_ITEM}.json", ceiling_body)
    return report


def moved_verbs_of_parity_modules(root: Path) -> list[str]:
    for entry in (root / "src", root):
        if str(entry) not in sys.path:
            sys.path.insert(0, str(entry))
    from papyrus_content.parity import discover

    return sorted(words for module in discover() for words in module.moved)


def regenerate_documents(root: Path, out=print) -> None:
    for generator in DOCUMENT_GENERATORS:
        completed = subprocess.run([sys.executable, generator], cwd=root, capture_output=True, text=True)
        if completed.returncode != 0:
            raise IntegrationError(f"{generator} failed: {(completed.stderr or completed.stdout).strip()}")
        out(f"Ran {generator}")


def print_report(report: FinishReport, out=print) -> None:
    for item, words_list in sorted(report.removed_entries.items()):
        for words in words_list:
            out(f"Removed from the ledger ({item}): {words}")
    for name in report.deleted_files:
        out(f"Deleted the empty ledger file {name}")
    out(f"Ceiling: {report.previous_ceiling} -> {report.new_ceiling}")
    out(f"Verbs moved ({len(report.moved_verbs)}):")
    for words in report.moved_verbs:
        out(f"  {words}")
    for problem in report.problems:
        out(f"PROBLEM: {problem}")


def parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=REPOSITORY_ROOT)
    parser.add_argument("--work-items", type=Path, default=None)
    commands = parser.add_subparsers(dest="command")
    merge_parser = commands.add_parser("merge", help="merge parity branches in dependency order")
    merge_parser.add_argument("items", nargs="+")
    merge_parser.add_argument("--plan", action="store_true", help="report the order and the overlapping files; merge nothing")
    merge_parser.add_argument("--allow-conflicts", action="store_true")
    finish_parser = commands.add_parser("finish", help="prune the ledger, lower the ceiling, regenerate docs (the default)")
    finish_parser.add_argument("--skip-docs", action="store_true")
    arguments = parser.parse_args(argv)
    if arguments.command is None:
        arguments = parser.parse_args([*argv, "finish"])
    return arguments


def main(argv: Sequence[str]) -> int:
    arguments = parse_arguments(argv)
    dependencies = dependencies_by_item(arguments.work_items)
    try:
        if arguments.command == "merge":
            merge_branches(arguments.root, arguments.items, dependencies, plan_only=arguments.plan, allow_conflicts=arguments.allow_conflicts)
            return 0
        report = finish_ledger(arguments.root / LEDGER_RELATIVE_DIRECTORY, moved_verbs_of_parity_modules(arguments.root), dependencies.keys() or None)
        if not arguments.skip_docs:
            regenerate_documents(arguments.root)
        print_report(report)
        return 1 if report.problems else 0
    except IntegrationError as error:
        print(f"parity_integrate: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
