"""Installed packages against the lock files: features/ci-lock-check.feature tells the story."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("ci_lock_check", ROOT / "infra" / "pipeline" / "ci_lock_check.py")
lock = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lock)

LOCK = '''
[[package]]
name = "Tactus"
version = "0.56.0"
groups = ["main"]
[[package]]
name = "pytest"
version = "9.0.0"
groups = ["dev"]
[[package]]
name = "docs-only"
version = "1.0.0"
groups = ["docs"]
[[package]]
name = "markus-dep"
version = "2.0.0"
optional = true
groups = ["main"]
markers = "extra == \\"markus\\""
[[package]]
name = "other-extra-dep"
version = "3.0.0"
optional = true
groups = ["main"]
markers = "extra == \\"unused\\""
[[package]]
name = "windows-only"
version = "4.0.0"
groups = ["main"]
markers = "sys_platform == \\"win32\\""
'''


def test_a_stale_and_a_missing_package_are_listed_with_both_versions():
    found = lock.python_mismatches(LOCK, {"tactus": "0.53.4", "pytest": "9.0.0"})
    assert [(m.package, m.installed, m.locked) for m in found] == [("markus-dep", "", "2.0.0"), ("Tactus", "0.53.4", "0.56.0")]


def test_groups_extras_and_platforms_ci_does_not_install_are_skipped():
    found = {m.package for m in lock.python_mismatches(LOCK, {})}
    assert not found & {"docs-only", "other-extra-dep", "windows-only"}


def test_a_matching_environment_has_no_mismatch_and_names_are_normalised():
    assert lock.python_mismatches(LOCK, {"tactus": "0.56.0", "pytest": "9.0.0", "markus-dep": "2.0.0"}) == []


def node_project(tmp_path, installed):
    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": {
        "": {"dependencies": {"react": "^19"}, "devDependencies": {"tsx": "^4"}, "optionalDependencies": {"fsevents": "*"}},
        "node_modules/react": {"version": "19.1.0"}, "node_modules/tsx": {"version": "4.20.0"},
        "node_modules/fsevents": {"version": "2.3.3", "optional": True}, "node_modules/transitive": {"version": "1.0.0"}}}))
    for name, version in installed.items():
        folder = tmp_path / "node_modules" / name
        folder.mkdir(parents=True)
        (folder / "package.json").write_text(json.dumps({"version": version}))
    return tmp_path


def test_node_modules_out_of_step_is_listed_and_optional_platform_packages_are_not(tmp_path):
    project = node_project(tmp_path, {"react": "18.0.0"})
    found = lock.node_mismatches_in(project / "package-lock.json", project / "node_modules", ".")
    assert [(m.package, m.installed, m.locked) for m in found] == [("react", "18.0.0", "19.1.0"), ("tsx", "", "4.20.0")]


def test_node_modules_in_step_pass(tmp_path):
    project = node_project(tmp_path, {"react": "19.1.0", "tsx": "4.20.0"})
    assert lock.node_mismatches_in(project / "package-lock.json", project / "node_modules", ".") == []


def test_the_failure_text_names_each_package_and_the_exact_sync_command():
    found = lock.python_mismatches(LOCK, {"tactus": "0.53.4", "pytest": "9.0.0", "markus-dep": "2.0.0"}) + [lock.Mismatch("node", ".", "react", "18.0.0", "19.1.0")]
    text = lock.describe(found)
    assert "Tactus: installed 0.53.4, locked 0.56.0" in text and "react: installed 18.0.0, locked 19.1.0" in text
    assert lock.SYNC_PYTHON in text and "npm ci" in text and "scripts/ci-local --sync" in text


def test_a_package_locked_at_two_versions_matches_either():
    text = (
        '[[package]]\nname = "click"\nversion = "8.3.1"\ngroups = ["main"]\n\n[[package]]\nname = "click"\nversion = "8.4.1"\ngroups = ["main"]\n'
    )
    assert lock.python_mismatches(text, {"click": "8.3.1"}) == [] and lock.python_mismatches(text, {"click": "8.4.1"}) == []
    found = lock.python_mismatches(text, {"click": "8.0.0"})
    assert [(m.installed, m.locked) for m in found] == [("8.0.0", "8.3.1 or 8.4.1")]


def test_the_project_itself_must_be_installed():
    pyproject = '[project]\nname = "papyrus-newsroom"\nversion = "0.1.0"\n'
    assert lock.package_mismatches(pyproject, {"papyrus-newsroom": "0.1.0"}) == []
    found = lock.package_mismatches(pyproject, {})
    assert [(m.package, m.installed) for m in found] == [("papyrus-newsroom", "")]
    assert lock.SYNC_PACKAGE in lock.describe(found)


def test_an_old_or_missing_node_is_named_with_the_version_the_suite_needs():
    assert "node 22.12.0 is too old" in lock.node_version_problem("v22.12.0\n") and "22.24.0" in lock.node_version_problem("v22.12.0\n")
    assert "too old" in lock.node_version_problem("v20.17.0")
    assert "not on the PATH" in lock.node_version_problem("")
    assert [lock.node_version_problem(v) for v in ("v22.24.0", "v22.30.1", "v24.1.0")] == [None, None, None]


def console_script(folder: Path, name: str, interpreter: str) -> Path:
    script = folder / "bin" / name
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(f"#!{interpreter}\nprint('{name} ran')\n")
    script.chmod(0o755)
    return script


def test_a_console_script_with_a_dead_interpreter_is_found_and_repaired(tmp_path):
    venv = tmp_path / "venv"
    dead = console_script(venv, "pytest", "/private/var/folders/x/ci-local-venvs-gone/papyrus/bin/python")
    good = console_script(venv, "behave", sys.executable)
    (venv / "bin" / "python").symlink_to(sys.executable)
    untouched = good.read_text()
    assert lock.broken_scripts(venv) == [dead]
    assert lock.repair_scripts(venv) == [dead] and lock.broken_scripts(venv) == []
    assert subprocess.run([str(dead)], capture_output=True, text=True, check=True).stdout == "pytest ran\n"
    assert good.read_text() == untouched


# As poetry does: conda's active base environment makes it ignore VIRTUAL_ENV, and a console script's first line has the path poetry installs through.
FAKE_POETRY = """#!/bin/bash
target="$VIRTUAL_ENV"
if [ "$CONDA_DEFAULT_ENV" = base ]; then target="$POETRY_VIRTUALENVS_PATH/another"; fi
mkdir -p "$target/bin"
printf '#!%s/bin/python\\nprint("pytest ran")\\n' "$target" > "$target/bin/pytest"
chmod +x "$target/bin/pytest"
echo "$PWD|$*" >> "$POETRY_CALLS"
"""


def test_sync_installs_through_the_virtualenvs_own_path_and_installs_the_package(tmp_path, monkeypatch):
    venv, main, tools, calls = tmp_path / "venv", tmp_path / "main", tmp_path / "tools", tmp_path / "calls"
    for folder in (venv / "bin", main, tools):
        folder.mkdir(parents=True)
    (venv / "bin" / "python").symlink_to(sys.executable)
    older = console_script(venv, "biblicus", "/private/var/folders/x/ci-local-venvs-gone/papyrus/bin/python")
    (tools / "poetry").write_text(FAKE_POETRY)
    (tools / "poetry").chmod(0o755)
    monkeypatch.setenv("CI_LOCAL_VENV", str(venv))
    monkeypatch.setenv("CI_LOCAL_MAIN_CHECKOUT", str(main))
    loader = importlib.machinery.SourceFileLoader("ci_local_under_test", str(ROOT / "scripts" / "ci-local"))
    ci_local = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    monkeypatch.setitem(sys.modules, loader.name, ci_local)
    loader.exec_module(ci_local)
    monkeypatch.setattr(ci_local.ci_lock_check, "NODE_PROJECTS", ())
    ci_local.sync_installs({"PATH": f"{tools}:/usr/bin:/bin", "POETRY_CALLS": str(calls), "CONDA_DEFAULT_ENV": "base", "CONDA_PREFIX": "/conda"})
    script = venv / "bin" / "pytest"
    assert script.read_text().startswith(f"#!{venv}/bin/python\n")
    for each, words in ((script, "pytest ran\n"), (older, "biblicus ran\n")):
        assert subprocess.run([str(each)], capture_output=True, text=True, check=True).stdout == words
    folders = [line.split("|") for line in calls.read_text().splitlines()]
    assert [Path(folder).resolve() for folder, _ in folders] == [ROOT.resolve(), main.resolve()]
    assert "--sync --no-root" in folders[0][1] and "--only-root" in folders[1][1]
