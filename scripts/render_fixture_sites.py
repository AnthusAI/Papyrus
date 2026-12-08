"""Runs the post-deploy render (`deploy_render`) over every fixture site and prints the papyrus modules loaded by the end, as JSON.

Used by `src/papyrus_content/projection/render_code_closure_test.py`, which checks that the render-code hash covers every one of them.
Local directories only; nothing leaves the machine."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from papyrus_content.projection.deploy_render import deploy_render
from papyrus_content.projection.directory_source import DirectoryContentSource
from papyrus_content.projection.engine import ProjectionContext
from papyrus_content.projection.runtime import SITE_STATIC_DIRECTORY_ENV, load_projector
from papyrus_content.projection.writers import LocalDirectoryWriter

FIXTURES = Path(__file__).resolve().parents[1] / "features_backend" / "fixtures"
SITES = [*sorted(path for path in (FIXTURES / "standard-site").iterdir() if (path / "content").is_dir()), FIXTURES / "projection-site"]

for site in SITES:
    with tempfile.TemporaryDirectory() as output:
        context = ProjectionContext(
            source=DirectoryContentSource(site / "content"),
            projector=load_projector({SITE_STATIC_DIRECTORY_ENV: str(site)}),
            writer=LocalDirectoryWriter(Path(output)),
            keep_state=False,
        )
        report = deploy_render(context)
        if not report.ok or not report.render.written:
            raise SystemExit(f"the deploy render of {site.name} failed or wrote no page")
print(json.dumps(sorted(name for name in sys.modules if name.split(".")[0] in ("papyrus_content", "papyrus_knowledge_query"))))
