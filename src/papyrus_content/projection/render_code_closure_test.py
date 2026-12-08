"""The render-code hash covers the modules the render loads (amplify/functions/shared/render-code-hash.mjs).

The hash reads import statements from source. These tests hold that reading against what Python does: every module the render loads when it starts is in the
hash's closure, and the one place the render imports by a computed name is the one the hash knows about."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SOURCE_ROOT = REPO_ROOT / "src"
RENDER_ENTRY_MODULES = ["papyrus_content.projection.deploy_render", "papyrus_content.projection.standard.projector", "papyrus_content.projection.runtime"]


def closure() -> dict:
    done = subprocess.run(["node", str(REPO_ROOT / "scripts" / "render-code-closure.mjs"), str(REPO_ROOT)], capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def loaded_by_importing(modules: list[str]) -> set[str]:
    script = "import json, sys\n" + "\n".join(f"import {name}" for name in modules) + "\nprint(json.dumps(sorted(name for name in sys.modules if name.split('.')[0] in ('papyrus_content', 'papyrus_knowledge_query'))))\n"
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True, env={"PYTHONPATH": str(SOURCE_ROOT), "PATH": ""})
    return set(json.loads(done.stdout.strip().splitlines()[-1]))


def test_every_module_the_render_loads_is_in_the_closure() -> None:
    found = closure()
    loaded = loaded_by_importing(RENDER_ENTRY_MODULES)
    missing = sorted(name for name in loaded if name not in found["modules"])
    assert not missing, f"the render loads these modules but the render-code hash does not cover them: {missing}"


#: Modules only the test's own harness loads: the render reads the CMS through `PublishedContentSource` in production, and a directory of Markdown here.
HARNESS_MODULES = {"papyrus_content.projection.directory_source"}


def test_every_module_a_real_render_of_the_fixture_sites_loads_is_in_the_closure() -> None:
    """The closure is proven from running code: the deploy render over every fixture site (articles, pages, wiki pages, authors, sections, the home page,
    feeds, the showcase), then every papyrus module Python has loaded must be inside what the render-code hash covers. A module reached by a longer chain of
    function-level imports than the hash follows shows up here."""
    done = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "render_fixture_sites.py")],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "PYTHONPATH": str(SOURCE_ROOT)},
    )
    loaded = set(json.loads(done.stdout.strip().splitlines()[-1])) - HARNESS_MODULES
    assert len(loaded) > 100, "the render loaded suspiciously little: the fixtures did not render"
    missing = sorted(loaded - set(closure()["modules"]))
    assert not missing, f"a real render loads these modules but the render-code hash does not cover them: {missing}"


def test_the_render_imports_by_a_computed_name_in_one_place_only() -> None:
    """A module named at run time cannot be found by reading imports. The site's own projector is one (its code is a site file, hashed with the site's files)."""
    found = closure()
    computed = []
    for name in found["modules"]:
        file = SOURCE_ROOT / Path(*name.split("."))
        path = file / "__init__.py" if file.is_dir() else file.with_suffix(".py")
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            call = re.search(r"(?:import_module|__import__)\(\s*(?![\"'])", line)
            if call:
                computed.append(f"{path.relative_to(SOURCE_ROOT)}:{line_number}")
    assert computed == ["papyrus_content/projection/runtime.py:77"], (
        f"a module imported by a computed name is outside what the render-code hash can see: {computed}. "
        "Add its module to RENDER_ENTRY_POINTS.modules in render-code-hash.mjs, or say here why it cannot change a page."
    )


@pytest.mark.parametrize("name", ["papyrus_content.cli", "papyrus_content.command_registry", "papyrus_content.mcp_discovery"])
def test_the_command_line_is_outside_the_closure(name: str) -> None:
    assert name not in closure()["modules"]
