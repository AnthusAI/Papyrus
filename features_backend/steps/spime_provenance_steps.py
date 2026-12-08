from __future__ import annotations

import importlib.util
from pathlib import Path
from unittest.mock import patch

from behave import given, when, then
from boto3.dynamodb.types import TypeDeserializer


@given("an authenticated story editing agent with a current draft")
def spime_draft_setup(context):
    path = Path(__file__).resolve().parents[2] / "amplify/functions/content-actions/handler.py"
    spec = importlib.util.spec_from_file_location("spime_content_actions", path)
    context.spime_handler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(context.spime_handler)
    context.spime_identity = {"issuer": "https://issuer.test", "sub": "member-17", "claims": {
        "sub": "member-17", "token_use": "access", "client_id": "mcp", "cognito:groups": ["editor"]}}
    context.spime_calls = []

    class Dynamo:
        def transact_write_items(self, **request):
            context.spime_calls.append(request["TransactItems"])

    class Client:
        tenant_id = "tenant-7"

        def _prepared_payload(self, model, record):
            return {**record, "tenantId": self.tenant_id}

        def get_record(self, model, key):
            return {"id": "story-v1", "lineageId": "story", "versionNumber": 1, "versionState": "current", "type": "article",
                    "slug": "story", "stage": "reporting", "status": "draft", "title": "Story", "updatedAt": "earlier",
                    "provenance": {"actorKind": "person", "actorSub": "previous-editor"}}

        def list_by_index(self, index, key):
            return [self.get_record("Item", "story-v1")]

    context.spime_client = Client()
    context.spime_dynamo = Dynamo()


def save_spime_draft(context, declaration):
    args = {"lineageId": "story", "expectedCurrentVersionId": "story-v1", "body": "The correct amount is $150,000.",
            "reason": "Correct amount", "provenance": declaration}
    env = {"PAPYRUS_USER_POOL_ISSUER": "https://issuer.test", "PAPYRUS_ITEM_TABLE": "Item", "PAPYRUS_STORY_ACTIVITY_TABLE": "Spime",
           "CURATION_WEB_CLIENT_ID": "web", "CURATION_CLI_CLIENT_ID": "cli", "CURATION_MCP_CLIENT_ID": "mcp"}
    with patch.dict("os.environ", env), patch("papyrus_content.editorial_commands.check_saved_version_best_effort", return_value=None):
        try:
            context.spime_result = context.spime_handler.agent_save_story_draft_action(
                args, context.spime_identity, client=context.spime_client, dynamodb=context.spime_dynamo)
        except (ValueError, PermissionError) as error:
            context.spime_error = str(error)


@when("the agent saves a revision declaring its product and unavailable model version")
def spime_save(context):
    save_spime_draft(context, {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Example vendor",
                               "agentProduct": "Example product", "modelName": "Example model", "modelVersionStatus": "unavailable"})


@when("the agent supplies a human identity in its revision declaration")
def spime_impersonate(context):
    save_spime_draft(context, {"actorKind": "person", "actorSub": "somebody-else"})


@then("the draft and its private history entry are written together with the agent provenance")
def spime_check_records(context):
    assert len(context.spime_calls) == 1, getattr(context, "spime_error", "")
    decoder = TypeDeserializer()
    puts = {op["Put"]["TableName"]: {k: decoder.deserialize(v) for k,v in op["Put"]["Item"].items()} for op in context.spime_calls[0] if "Put" in op}
    assert puts["Spime"]["visibility"] == "private"
    assert puts["Spime"]["provenance"] == puts["Item"]["provenance"]
    assert puts["Spime"]["operationId"] == puts["Item"]["operationId"]
    context.spime_actor = puts["Spime"]["provenance"]
    assert context.spime_actor["actorKind"] == "agent" and context.spime_actor["modelVersionStatus"] == "unavailable"
    assert context.spime_actor["agentVendor"] == "Example vendor" and context.spime_actor["agentProduct"] == "Example product"


@then("the delegated person comes from the signed-in account")
def spime_check_actor(context):
    assert context.spime_actor["onBehalfOfSub"] == "member-17"


@then("the editor refuses the declaration before saving the draft")
def spime_check_refused(context):
    assert getattr(context, "spime_error", "") and not context.spime_calls
