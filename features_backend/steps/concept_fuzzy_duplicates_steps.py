"""features_backend/knowledge/concept-fuzzy-duplicates.feature: the near-duplicate check of a Concept create, on an in-memory site (no network, no AWS)."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import concept_match_keys  # noqa: E402
from papyrus_content.entity_labels.backfill import backfill_entity_labels  # noqa: E402
from papyrus_content.entity_labels.fakes import FakeSite  # noqa: E402
from papyrus_content.entity_labels.primary import sync_node  # noqa: E402
from papyrus_content.story_operations import Caller, Refused, Services, _concept_create  # noqa: E402

NOW = "2026-12-15T12:00:00Z"


class UnlistableSite(FakeSite):
    def __init__(self):
        super().__init__()
        self.listed: list[str] = []
        self.graphql = lambda query, variables=None: {"listSemanticNodes": {"items": list(self.tables["SemanticNode"].values()), "nextToken": None}}

    def list_records(self, model, **_):
        self.listed.append(model)
        raise AssertionError(f"a whole-table read of {model}")

    safe_list_records = list_records


def _add(context, kind, name):
    slug = "-".join(name.lower().split())
    return context.site.add_node(f"{kind}-{slug}", f"{kind}--{slug}", name, language="en")


@given("a site whose Concept table cannot be listed")
def step_site(context):
    context.site, context.refusal, context.made = UnlistableSite(), None, None


@given('the accepted Concept of kind {kind} "{name}" is filed')
@when('the accepted Concept of kind {kind} "{name}" is filed')
def step_filed(context, kind, name):
    node = _add(context, kind, name)
    sync_node(context.site, node, primary_language="en", now=NOW)
    concept_match_keys.sync_node(context.site, node, now=NOW)


@given('the accepted Concept of kind {kind} "{name}" exists but is not filed')
def step_unfiled(context, kind, name):
    _add(context, kind, name)


@when("the label backfill is applied")
def step_backfill(context):
    backfill_entity_labels(context.site, apply=True, now=NOW)


@when('the Concept "{name}" is renamed "{new_name}"')
def step_rename(context, name, new_name):
    node = next(row for row in context.site.tables["SemanticNode"].values() if row["displayName"] == name)
    node["displayName"] = new_name
    concept_match_keys.sync_node(context.site, node, now=NOW)


@when('an editor tries to create the {kind} "{name}"')
@when('an editor tries to create the {kind} "{name}" distinct from "{key}"')
def step_create(context, kind, name, key=""):
    context.refusal, context.made = None, None
    try:
        context.made = _concept_create(context.site, {"name": name, "kind": kind, "distinctFrom": key, "actorKind": "ai"}, Caller("agent:1", None, "cli"), Services())
    except Refused as error:
        context.refusal = str(error)


@then('the Concept create is refused with a warning that it looks like "{name}"')
def step_refused(context, name):
    assert context.refusal is not None and f"looks like {name!r}" in context.refusal, context.refusal


@then("the Concept is made")
def step_created(context):
    assert context.refusal is None and context.made and context.made["created"] is True, context.refusal


@then("the Concept table was never listed")
def step_not_listed(context):
    assert context.site.listed == [] and context.site.scans == 0


@then('the refusal says how to go on: add the name as an alias, or repeat with --distinct-from "{key}"')
def step_how_to_go_on(context, key):
    assert "edit-aliases" in context.refusal and f"--distinct-from {key}" in context.refusal, context.refusal
