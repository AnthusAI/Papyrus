"""An operator links Stories to their References in bulk (features_backend/stories/story-references-link-in-bulk.feature). In-memory backend."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from fake_client import FakeAuthoringClient  # noqa: E402
from papyrus_content import items_commands  # noqa: E402
from papyrus_content.story_reporting import link_reference_to_story, story_references  # noqa: E402

NOW = "2026-12-12T09:00:00Z"
AGENT = {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "anthropic", "agentProduct": "claude-code", "modelName": "claude-sonnet-5-5",
         "modelVersionStatus": "unavailable"}


def story_row(lineage):
    return {"id": f"{lineage}-v1", "lineageId": lineage, "versionNumber": 1, "versionState": "current", "type": "article", "slug": lineage, "section": None,
            "status": "draft", "stage": "reporting", "headline": lineage, "title": lineage, "aliases": [], "metadata": json.dumps({}), "bodyMarkus": "Body.",
            "createdAt": NOW, "updatedAt": NOW, "versionCreatedAt": NOW}


def reference_row(identifier):
    return {"id": identifier, "lineageId": identifier, "versionNumber": 1, "versionState": "current", "title": identifier, "sourceUri": f"https://example.test/{identifier}"}


@given('the site holds the Stories "{first}" and "{second}" and the References "{one}" and "{two}"')
def site(context, first, second, one, two):
    context.backend = FakeAuthoringClient({"Item": [story_row(first), story_row(second)], "Reference": [reference_row(one), reference_row(two)]})
    context.refusal = None
    context.output = ""


@given('"{story}" cites "{reference}"')
def cites(context, story, reference):
    link_reference_to_story(context.backend, story, reference, role="cited", actor="Editor", now=NOW)


@given('"{story}" is based on "{reference}"')
def based(context, story, reference):
    link_reference_to_story(context.backend, story, reference, role="based_on", actor="Editor", now=NOW)


def run(context, pairs, *, apply=True, provenance=AGENT):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "pairs.json"
        path.write_text(json.dumps([{"story": s, "reference": r, "role": role} for s, r, role in pairs]), encoding="utf-8")
        flags = ["--file", str(path)] + ([] if apply else ["--dry-run"])
        environment = {"PAPYRUS_PROVENANCE": json.dumps(provenance)} if provenance else {}
        out = io.StringIO()
        context.refusal = None
        with patch.dict(os.environ, environment, clear=False), patch.object(items_commands, "create_authoring_client", lambda: (context.backend, None)), redirect_stdout(out):
            if provenance is None:
                os.environ.pop("PAPYRUS_PROVENANCE", None)
            try:
                items_commands.items_link_story_references(flags)
            except ValueError as error:
                context.refusal = str(error)
        context.output = out.getvalue()


def parse(text):
    import re
    return [(m.group(1), m.group(2), m.group(3)) for m in re.finditer(r'"([^"]+)" to "([^"]+)" as (\w+)', text)]


@when('an agent dry-runs linking {text}')
def dry(context, text):
    run(context, parse(text), apply=False)


@when('an agent links {text}')
def links(context, text):
    run(context, parse(text))


@when('an agent without declared provenance links "{story}" to "{reference}" as {role}')
def no_provenance(context, story, reference, role):
    run(context, [(story, reference, role)], provenance=None)


def held(context, story, reference):
    return next((row["role"] for row in story_references(context.backend, story) if row["referenceLineageId"] == reference), None)


@then("{count:d} links are listed as would be written")
def listed(context, count):
    assert f"{count} would be written (dry run)" in context.output, context.output


@then('"{story}" is not linked to "{reference}"')
def not_linked(context, story, reference):
    assert held(context, story, reference) is None


@then('"{story}" is linked to "{reference}" as {role}')
def linked(context, story, reference, role):
    assert context.refusal is None, context.refusal
    assert held(context, story, reference) == role, (held(context, story, reference), context.output)


@then('"{story}" still cites "{reference}"')
def still_cites(context, story, reference):
    assert held(context, story, reference) == "cited"


@then("the links record the agent's declared provenance")
def provenance_recorded(context):
    relations = [row for row in context.backend._table("SemanticRelation").values() if row.get("objectLineageId") == "ref-1"]
    assert relations and all("agent:claude-sonnet-5-5" in str(row.get("metadata")) for row in relations), relations


@then("{written:d} link is written and {existing:d} reported as already linked")
def counts(context, written, existing):
    assert f"{existing} already linked\t{written} written" in context.output, context.output


@then('"{story}" is still based_on "{reference}"')
def still_based(context, story, reference):
    assert held(context, story, reference) == "based_on"


@then('the run is refused saying "{text}"')
def refused(context, text):
    assert context.refusal and text in context.refusal, context.refusal
