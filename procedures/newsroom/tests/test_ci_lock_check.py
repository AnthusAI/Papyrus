"""Installed packages against the lock files: features/ci-lock-check.feature tells the story."""
from __future__ import annotations

import importlib.util
import json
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
