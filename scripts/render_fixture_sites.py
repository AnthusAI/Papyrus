"""Runs the post-deploy render the page-building function runs (`deploy_render_shell`, then the item-pages pass it queues) over every fixture site and prints, as JSON, the papyrus functions it ran (`{"module": ..., "name": ...}`).

Used by `src/papyrus_content/projection/render_code_closure_test.py`, which checks that the render-code hash covers every one of them.
Local directories only; nothing leaves the machine."""

from __future__ import annotations

import inspect
import json
import sys
import tempfile
from pathlib import Path

from papyrus_content.projection.deploy_render import deploy_render_shell
from papyrus_content.projection.engine import project_item_pages
from papyrus_content.projection.directory_source import DirectoryContentSource
from papyrus_content.projection.engine import ProjectionContext
from papyrus_content.projection.runtime import SITE_STATIC_DIRECTORY_ENV, load_projector
from papyrus_content.projection.writers import LocalDirectoryWriter

PACKAGES = ("papyrus_content", "papyrus_knowledge_query")
ran: set[tuple[str, str]] = set()


def trace(frame, event, _argument):
    if event == "call":
        module = frame.f_globals.get("__name__", "")
        if module.split(".")[0] in PACKAGES and frame.f_code.co_name != "<module>" and frame.f_code.co_filename.endswith(".py") and frame.f_code.co_flags & inspect.CO_OPTIMIZED:   # a function, not a class body (it runs when the module loads) or code a dataclass generates
            ran.add((module, frame.f_code.co_qualname))


FIXTURES = Path(__file__).resolve().parents[1] / "features_backend" / "fixtures"
SITES = [*sorted(path for path in (FIXTURES / "standard-site").iterdir() if (path / "content").is_dir()), FIXTURES / "projection-site"]

sys.setprofile(trace)
for site in SITES:
    with tempfile.TemporaryDirectory() as output:
        context = ProjectionContext(
            source=DirectoryContentSource(site / "content"),
            projector=load_projector({SITE_STATIC_DIRECTORY_ENV: str(site)}),
            writer=LocalDirectoryWriter(Path(output)),
            keep_state=False,
        )
        report = deploy_render_shell(context)
        pages = project_item_pages(context)
        if not report.ok or not report.render.written or not pages.ok:
            raise SystemExit(f"the deploy render of {site.name} failed or wrote no page")
sys.setprofile(None)
print(json.dumps([{"module": module, "name": name} for module, name in sorted(ran)]))
