#!/usr/bin/env python3
"""Compare what is installed with what the lock files pin, for the packages CI installs (PPY-a429d2).

`scripts/ci-local` runs against a shared virtualenv and node_modules it never installs into, so without this check a local pass says nothing
about what ships. Python: every package of poetry.lock in the groups CI installs (main, dev, cyclotron) and the extras it installs
(newsroom, markus, priming), whose marker holds on this machine. Node: the top-level packages of package-lock.json, for the repository root
and for infra/amplify-app-shell.

As a script it runs inside the virtualenv under test and prints JSON:  python ci_lock_check.py python POETRY_LOCK
"""
from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from importlib import metadata
from pathlib import Path
from typing import NamedTuple

#: What .github/actions/python-deps installs: `poetry install --extras "newsroom markus priming" --with cyclotron` (dev is poetry's default).
CI_EXTRAS = ("newsroom", "markus", "priming")
CI_GROUPS = frozenset({"main", "dev", "cyclotron"})
NODE_PROJECTS = (".", "infra/amplify-app-shell")
SYNC_PYTHON = 'poetry install --sync --no-root --no-interaction --extras "newsroom markus priming" --with cyclotron'
#: The package itself, as CI's install has it, from the main checkout: the shared virtualenv's editable install must not point at a worktree that goes away.
SYNC_PACKAGE = "poetry install --only-root --no-interaction"
SYNC_NODE = "npm ci"
#: 22.12.0 fails scripts/test-kanbus-themes.mts and scripts/test-backend-synth.mjs; 22.24.0 passes the whole suite (fresh Mac, 2026-12-22). CI installs the newest 22.
MINIMUM_NODE = (22, 24, 0)


class Mismatch(NamedTuple):
    ecosystem: str  # python | node
    project: str
    package: str
    installed: str  # "" when not installed
    locked: str

    def line(self) -> str:
        where = f" ({self.project})" if self.ecosystem == "node" and self.project != "." else ""
        return f"  {self.ecosystem}: {self.package}{where}: installed {self.installed or 'nothing'}, locked {self.locked}"


def canonical(name: str) -> str:
    return "-".join(part for part in "".join(c if c.isalnum() else "-" for c in name.lower()).split("-") if part)


def wanted_in_ci(package: dict) -> bool:
    """Whether `poetry install` with the CI groups and extras installs this locked package here."""
    if not CI_GROUPS.intersection(package.get("groups", ["main"])):
        return False
    marker = package.get("markers")
    if isinstance(marker, dict):  # per-group markers: any group CI installs
        markers = [m for g, m in marker.items() if g in CI_GROUPS]
    else:
        markers = [marker] if marker else []
    if not markers:
        return True
    from packaging.markers import Marker
    for text in markers:
        for extra in ("", *CI_EXTRAS):
            if Marker(text).evaluate({"extra": extra}):
                return True
    return False


def installed_python() -> dict[str, str]:
    return {canonical(d.metadata["Name"]): d.version for d in metadata.distributions() if d.metadata["Name"]}


def python_mismatches(lock_text: str, installed: dict[str, str]) -> list[Mismatch]:
    """A package the lock lists at several versions (poetry does, for different markers and extras) matches when the installed version is any of them:
    poetry installs exactly one, and the same `poetry install` is what CI runs."""
    wanted: dict[str, tuple[str, list[str]]] = {}
    for package in tomllib.loads(lock_text).get("package", []):
        if wanted_in_ci(package):
            wanted.setdefault(canonical(package["name"]), (package["name"], []))[1].append(package["version"])
    found = []
    for key, (name, versions) in wanted.items():
        have = installed.get(key, "")
        if have not in versions:
            found.append(Mismatch("python", ".", name, have, " or ".join(versions)))
    return sorted(found, key=lambda m: m.package.lower())


def package_mismatches(pyproject_text: str, installed: dict[str, str]) -> list[Mismatch]:
    """The project itself must be installed: without its metadata the CLI calls itself version 0.0.0+source, and a CLI spec fails."""
    project = tomllib.loads(pyproject_text)["project"]
    return [] if canonical(project["name"]) in installed else [Mismatch("python", ".", project["name"], "", project["version"])]


def node_version_problem(version: str) -> str | None:
    """What is wrong with this `node --version`, if anything."""
    need = ".".join(map(str, MINIMUM_NODE))
    numbers = re.match(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    if not numbers:
        return f"node is not on the PATH (or does not say its version); the suite needs {need} or newer"
    if tuple(map(int, numbers.groups())) < MINIMUM_NODE:
        return f"node {numbers.group(0).lstrip('v')} is too old for the suite: it needs {need} or newer (nvm install {MINIMUM_NODE[0]})"
    return None


def broken_scripts(virtualenv: Path) -> list[Path]:
    """Console scripts whose interpreter is gone ("bad interpreter"): until 2026-12-22 --sync installed through a link in a temporary directory."""
    broken = []
    for script in sorted((virtualenv / "bin").iterdir()):
        if script.is_symlink() or not script.is_file():
            continue
        with script.open("rb") as file:
            first = file.readline(4096)
        interpreter = first[2:].split() if first.startswith(b"#!") else []
        if interpreter and not Path(os.fsdecode(interpreter[0])).exists():
            broken.append(script)
    return broken


def repair_scripts(virtualenv: Path) -> list[Path]:
    """Point those scripts at the virtualenv's own Python."""
    repaired = broken_scripts(virtualenv)
    for script in repaired:
        rest = script.read_bytes().split(b"\n", 1)[1]
        script.write_bytes(b"#!" + os.fsencode(virtualenv / "bin" / "python") + b"\n" + rest)  # keeps the file's mode
    return repaired


def node_mismatches_in(lock_path: Path, modules: Path, project: str) -> list[Mismatch]:
    if not lock_path.is_file():
        return []
    packages = json.loads(lock_path.read_text(encoding="utf-8")).get("packages", {})
    top = packages.get("", {})
    names = sorted({*top.get("dependencies", {}), *top.get("devDependencies", {}), *top.get("optionalDependencies", {})})
    found = []
    for name in names:
        locked = packages.get(f"node_modules/{name}", {})
        if not locked.get("version"):
            continue
        manifest = modules / name / "package.json"
        have = json.loads(manifest.read_text(encoding="utf-8")).get("version", "") if manifest.is_file() else ""
        if have != locked["version"] and not (not have and locked.get("optional")):  # an optional package may not install on this platform
            found.append(Mismatch("node", project, name, have, locked["version"]))
    return found


def sync_commands(mismatches: list[Mismatch]) -> list[str]:
    commands = []
    if any(m.ecosystem == "python" for m in mismatches):
        commands += [SYNC_PYTHON, SYNC_PACKAGE]
    for project in NODE_PROJECTS:
        if any(m.ecosystem == "node" and m.project == project for m in mismatches):
            commands.append(SYNC_NODE if project == "." else f"(cd {project} && {SYNC_NODE})")
    return commands


def describe(mismatches: list[Mismatch]) -> str:
    """The failure text: each package with installed and locked versions, then the exact sync command."""
    lines = ["the installed packages do not match the lock files, so a pass here would not vouch for what ships:"]
    lines += [m.line() for m in mismatches]
    lines.append("sync with:  scripts/ci-local --sync   (runs: " + "; ".join(sync_commands(mismatches)) + ")")
    return "\n".join(lines)


if __name__ == "__main__":
    kind, lock = sys.argv[1], Path(sys.argv[2])
    have = installed_python()
    found = python_mismatches(lock.read_text(encoding="utf-8"), have) + package_mismatches(lock.with_name("pyproject.toml").read_text(encoding="utf-8"), have)
    print(json.dumps([m._asdict() for m in found]))
