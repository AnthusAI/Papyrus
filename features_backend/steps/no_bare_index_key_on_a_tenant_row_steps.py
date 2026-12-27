"""Steps for the client's refusal to write an index key without the tenant on a row that carries one."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient  # noqa: E402
from papyrus_content.tenancy import TenantError  # noqa: E402

STORY_ROW_ID = "story-rivers-v2"


class SiteHoldingOneStoryRow(PapyrusGraphQLAuthoringClient):
    """The real authoring client with the transport replaced by a site that holds one Story row and records every mutation."""

    def __init__(self, *, tenant_id: str | None, stored_row: dict | None) -> None:
        super().__init__(endpoint="https://one-story.example.test/graphql", header_factory=lambda body: {}, tenant_id=tenant_id, site_tenant=False)
        self.stored_row = stored_row
        self.mutations_sent: list[dict] = []

    def _send_graphql(self, query, variables=None):
        if query.lstrip().startswith("mutation"):
            self.mutations_sent.append(dict((variables or {}).get("input") or {}))
            return {}
        if "GetEditorialCheckSettings" in query:
            return {"getEditorialCheckSettings": None}
        return {"getItem": self.stored_row}


def stored_story_row(tenant: str | None) -> dict:
    row = {"id": f"{tenant}#{STORY_ROW_ID}" if tenant else STORY_ROW_ID, "lineageId": "story-rivers", "versionState": "current", "stage": "reporting",
           "type": "article", "language": "en", "languageGroupId": "story-rivers", "updatedAt": "2026-12-24T06:17:51.000Z"}
    return {**row, "tenantId": tenant, "headStageKey": f"{tenant}#reporting"} if tenant else {**row, "headStageKey": "reporting"}


@given('the site holds a Story row that carries the tenant "{tenant}"')
def step_site_holds_a_tenant_row(context, tenant):
    context.stored_row = stored_story_row(tenant)


@given("the site holds a Story row that carries no tenant")
def step_site_holds_an_untenanted_row(context):
    context.stored_row = stored_story_row(None)


@given("the site holds no row for the Story")
def step_site_holds_no_row(context):
    context.stored_row = None


@given("an authoring client that names no tenant")
def step_client_without_a_tenant(context):
    context.site = SiteHoldingOneStoryRow(tenant_id=None, stored_row=getattr(context, "stored_row", None))


@given('an authoring client that names the tenant "{tenant}"')
def step_client_with_a_tenant(context, tenant):
    context.site = SiteHoldingOneStoryRow(tenant_id=tenant, stored_row=context.stored_row)


def write_and_keep_the_refusal(context, write) -> None:
    try:
        write()
        context.refusal = None
    except TenantError as refusal:
        context.refusal = refusal


@when('the client moves the Story to the stage "{stage}"')
def step_move_the_story(context, stage):
    write_and_keep_the_refusal(context, lambda: context.site.update_record("Item", {"id": STORY_ROW_ID, "stage": stage, "headStageKey": stage}))


@when('the client creates a Story row that carries the tenant "{tenant}" and a head stage key')
def step_create_a_copied_row(context, tenant):
    copied_row = {**stored_story_row(tenant), "id": "story-rivers-v3", "headStageKey": "reporting"}
    write_and_keep_the_refusal(context, lambda: context.site.create_record("Item", copied_row))


@when("the client saves the Story in place with a head stage key")
def step_save_the_story_in_place(context):
    write_and_keep_the_refusal(context, lambda: context.site.upsert("Item", {"id": STORY_ROW_ID, "stage": "reporting", "headStageKey": "reporting"}))


@then('the refusal names the missing setting and how to give it for the tenant "{tenant}"')
def step_refusal_names_the_setting(context, tenant):
    assert "The setting that is missing is PAPYRUS_TENANT_ID" in str(context.refusal), str(context.refusal)
    assert f"PAPYRUS_TENANT_ID={tenant} papyrus <command>" in str(context.refusal), str(context.refusal)


@then('the write is refused because the row belongs to the tenant "{tenant}" and the client names none')
def step_refused_for_no_tenant(context, tenant):
    assert context.refusal is not None, context.site.mutations_sent
    assert f"belongs to the tenant {tenant}" in str(context.refusal) and "this run names no tenant" in str(context.refusal), str(context.refusal)
    assert "Nothing was written" in str(context.refusal)


@then("no change was sent to the site")
def step_no_mutation_sent(context):
    assert context.site.mutations_sent == [], context.site.mutations_sent


@then('the change sent to the site carries the head stage key "{key}"')
def step_mutation_carries_the_key(context, key):
    assert context.refusal is None, str(context.refusal)
    assert [sent.get("headStageKey") for sent in context.site.mutations_sent] == [key], context.site.mutations_sent
