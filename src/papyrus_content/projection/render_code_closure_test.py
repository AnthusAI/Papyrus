"""The render-code hash covers the definitions the render runs (amplify/functions/shared/render-code-hash.mjs, render_code_hash.py).

The hash resolves names in source. These tests hold that reading against what Python does: every function a real render of the fixture sites runs is one
the hash covers, and the one place the render imports by a computed name is the one the hash knows about."""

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


def closure() -> dict:
    done = subprocess.run(["node", str(REPO_ROOT / "scripts" / "render-code-closure.mjs"), str(REPO_ROOT)], capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


#: What only the test's own harness runs: the render reads the CMS through `PublishedContentSource` and writes to S3 in production, a directory of Markdown and
#: a directory of files here.
HARNESS = {"papyrus_content.projection.directory_source", "papyrus_content.projection.writers:LocalDirectoryWriter"}


def covered(found: dict, module: str, qualified_name: str) -> bool:
    """Whether the hash covers the function a trace names: a top-level function, a method (``Class.method``), or the class it sits in."""
    top = qualified_name.split(".<locals>")[0]
    parts = top.split(".")
    units = set(found["units"])
    return any(f"{module}:{candidate}" in units for candidate in (top, ".".join(parts[:2]), parts[0]))


def test_every_function_a_real_render_of_the_fixture_sites_runs_is_covered() -> None:
    """The proof from running code: the deploy render over every fixture site (articles, pages, wiki pages, authors, sections, the home page, feeds, the
    showcase) is traced, and each papyrus function it runs must be a definition the hash covers. A name the reading of the source cannot resolve shows up here."""
    done = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "render_fixture_sites.py")],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "PYTHONPATH": str(SOURCE_ROOT)},
    )
    ran = json.loads(done.stdout.strip().splitlines()[-1])
    assert len(ran) > 300, "the render ran suspiciously little: the fixtures did not render"
    found = closure()
    missing = sorted(
        f"{entry['module']}:{entry['name']}"
        for entry in ran
        if not entry["name"].split(".<locals>")[0].startswith("<")
        and entry["module"] not in HARNESS
        and not any(f"{entry['module']}:{entry['name']}".startswith(prefix) for prefix in HARNESS)
        and not covered(found, entry["module"], entry["name"])
    )
    assert not missing, f"a real render runs these functions but the render-code hash does not cover them: {missing}"


def test_the_hash_leaves_out_functions_a_render_never_runs() -> None:
    found = closure()
    units = set(found["units"])
    assert "papyrus_content.projection.deploy_render:deploy_render_shell" in units
    assert "papyrus_content.story_provenance:PERSON_COMMAND" not in units, "a message only the command line prints"
    assert "papyrus_content.reference_images:attach_preview_for" not in units, "the asynchronous preview task, which the render never runs"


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
    assert computed == ["papyrus_content/projection/runtime.py:75"], (
        f"a module imported by a computed name is outside what the render-code hash can see: {computed}. "
        "Add its module to RENDER_ENTRY_POINTS.modules in render-code-hash.mjs, or say here why it cannot change a page."
    )


@pytest.mark.parametrize("name", ["papyrus_content.cli", "papyrus_content.command_registry", "papyrus_content.mcp_discovery"])
def test_the_command_line_is_outside_the_closure(name: str) -> None:
    assert name not in closure()["modules"]
