"""Steps for features_backend/site/no-redirect-mechanism.feature.

The scenarios reuse the steps of the incremental projection, the retire command, the id addresses and the edge function features; the steps here only
check that the pieces of a redirect mechanism are gone: the projection's context and reports, and the edge function's source.
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

from behave import then

from papyrus_content.projection import engine, writers
from papyrus_content.projection.engine import ProjectionContext

REPO_ROOT = Path(__file__).resolve().parents[2]
EDGE_FUNCTION = REPO_ROOT / "amplify" / "publication" / "redirect-and-index.js"


@then("the projection has no redirect store, and its reports have no redirect key")
def step_no_redirect_store(context):
    fields = [field.name for field in dataclasses.fields(ProjectionContext)]
    assert "source" in fields and "writer" in fields, fields   # the context is the real one
    assert not [name for name in fields if "redirect" in name.lower()], fields
    assert not [name for name in vars(writers) if "redirect" in name.lower()], "the writers module still has a redirect store"
    assert not [name for name in vars(engine) if "redirect" in name.lower() and not name.startswith("__")], "the engine still has redirect code"
    reports = context.site.reports
    assert reports, "no projection report was kept, so the check proves nothing"
    for report in reports:
        keys = [key for key in report.to_dict() if re.search("redirect|legacy", key, re.I)]
        assert not keys, keys
        assert not [name for name in vars(report) if re.search("redirect|legacy", name, re.I)], vars(report)


@then("the edge function source imports nothing")
def step_edge_imports_nothing(context):
    source = EDGE_FUNCTION.read_text(encoding="utf-8")
    assert source.strip(), "the edge function source is empty"
    found = re.findall(r"^\s*(?:import\b|.*\brequire\s*\(|.*\bcloudfront\.)", source, re.M)
    assert not found, found
