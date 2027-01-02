"""Steps for features_backend/stories/story-first-save-from-empty.feature: the content-actions save, run over a small in-memory Item store."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

ISSUER = "https://issuer.test"
LINEAGE = "empty-story"
ENVIRONMENT = {"PAPYRUS_USER_POOL_ISSUER": ISSUER, "PAPYRUS_ITEM_TABLE": "Item", "PAPYRUS_STORY_ACTIVITY_TABLE": "Activity"}
PROVENANCE = {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Example", "agentProduct": "Test", "modelName": "Test", "modelVersionStatus": "unavailable"}


class _Site:
    tenant_id = "tenant-a"

    def __init__(self, rows):
        self.rows = {row["id"]: row for row in rows}

    def get_record(self, model, item_id):
        return self.rows.get(item_id)

    def list_by_index(self, index, key):
        return [row for row in self.rows.values() if row["lineageId"] == key]

    def _prepared_payload(self, model, record):
        return {**record, "tenantId": self.tenant_id}


class _Dynamo:
    def __init__(self):
        self.calls = []

    def transact_write_items(self, **request):
        self.calls.append(request)


def _row(number: int, state: str) -> dict:
    return {"id": f"{LINEAGE}-v{number}", "lineageId": LINEAGE, "versionNumber": number, "versionState": state, "versionCreatedAt": f"2026-12-0{number}T10:00:00Z",
            "type": "article", "slug": LINEAGE, "status": "draft", "stage": "idea", "title": "Empty", "aliases": [], "metadata": "{}", "body": [], "updatedAt": f"2026-12-0{number}T10:00:00Z"}


def _handler():
    spec = importlib.util.spec_from_file_location("first_save_content_handler", REPO_ROOT / "amplify/functions/content-actions/handler.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _save(context, version_id):
    context.first_save_dynamo = _Dynamo()
    context.first_save_error = context.first_save_result = None
    identity = {"issuer": ISSUER, "sub": "editor", "claims": {"cognito:groups": ["editor"]}}
    arguments = {"lineageId": LINEAGE, "expectedCurrentVersionId": version_id, "body": "The first paragraph.", "reason": "First draft", "provenance": PROVENANCE}
    with mock.patch.dict(os.environ, ENVIRONMENT), mock.patch("papyrus_content.editorial_commands.check_saved_version_best_effort", lambda item_id: {"itemId": item_id, "findings": []}):
        try:
            context.first_save_result = _handler().agent_save_story_draft_action(arguments, identity, client=context.first_save_site, dynamodb=context.first_save_dynamo)
        except ValueError as error:
            context.first_save_error = str(error)


@given("a Story created with no text whose only version is its draft first version")
def only_draft(context):
    context.first_save_site = _Site([_row(1, "draft")])


@given("a Story whose working version is the second version")
def second_is_current(context):
    context.first_save_site = _Site([_row(1, "superseded"), _row(2, "current")])


@when("an editor's agent saves a body from that first version")
def save_from_first(context):
    _save(context, f"{LINEAGE}-v1")


@when("an editor's agent saves a body from the first version")
def save_from_first_stale(context):
    _save(context, f"{LINEAGE}-v1")


@then("the save is accepted and writes the second version")
def accepted(context):
    assert context.first_save_error is None, context.first_save_error
    assert context.first_save_result["ok"] is True
    put = context.first_save_dynamo.calls[0]["TransactItems"][1]["Put"]["Item"]
    assert put["id"]["S"] == f"{LINEAGE}-v2"


@then("the first version is superseded")
def superseded(context):
    update = context.first_save_dynamo.calls[0]["TransactItems"][0]["Update"]
    assert update["Key"] == {"id": {"S": f"{LINEAGE}-v1"}} and update["ExpressionAttributeValues"][":superseded"] == {"S": "superseded"}
    assert "#state = :draft" in update["ConditionExpression"]


@then("the save is refused as a stale version")
def refused(context):
    assert context.first_save_error and context.first_save_error.startswith("stale_version:"), context.first_save_error
    assert not context.first_save_dynamo.calls


@then("the refusal names the expected version, the actual version and the command to read the Story again")
def names_versions(context):
    text = context.first_save_error
    assert f"Expected {LINEAGE}-v1" in text and f"current version is {LINEAGE}-v2" in text and f"papyrus stories show {LINEAGE}" in text, text


@then("the refusal does not mention a card")
def no_card(context):
    assert "card" not in context.first_save_error.lower()
