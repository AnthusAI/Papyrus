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


@when("the agent tries to sign the checklist as a person and then posts its declared finding")
def change_checklist(context):
    from features_backend.fixtures.tool_session import AGENT
    from papyrus_content.story_reporting import create_story
    from papyrus_content.spime_item_feed import capture_item_activity
    from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE
    from procedures.newsroom.tests.fake_client import FakeAuthoringClient
    from procedures.newsroom.tests.tenant_support import dedicated_call
    from unittest.mock import Mock

    client = FakeAuthoringClient()
    env = {TENANCY_MODE_ENVIRONMENT_VARIABLE: "dedicated", "CURATION_MCP_CLIENT_ID": "mcp", "CURATION_WEB_CLIENT_ID": "web",
           "CURATION_CLI_CLIENT_ID": "cli"}
    with patch.dict("os.environ", env), dedicated_call(), patch.object(context.spime_handler, "authoring_client", return_value=client):
        story = create_story(client, title="Budget", section_key=None, actor="reporter")
        client.create_record("EditorialCheckSettings", {"id": "settings", "spimesRolloutAt": "2026-12-01T00:00:00Z"})
        event = {"identity": context.spime_identity}
        context.check_lineage = story["lineageId"]
        args = {"lineageId": context.check_lineage, "stepKey": "review_search", "note": "Private finding"}
        call = context.spime_handler.set_story_step_action
        assert call(args, event)["errors"][0]["code"] == "invalid-provenance"
        assert call({**args, "provenance": {"actorKind": "person"}}, event)["errors"][0]["code"] == "invalid-provenance"
        assert call({**args, "provenance": AGENT}, event)["ok"]
        db = Mock()
        for row in client.tables["Item"].values():
            if row.get("type") == "sub-task":
                capture_item_activity({"eventName": "INSERT"}, None, row, tenant_id=None, table="history", db=db)
        context.check_puts = db.put_item.call_args_list


@then("only the declared agent finding is recorded in the story's private history")
def declared_finding(context):
    assert len(context.check_puts) == 1
    event = {k: TypeDeserializer().deserialize(v) for k, v in context.check_puts[0].kwargs["Item"].items()}
    assert event["visibility"] == "private" and event["kind"] == "checklist_note"
    assert event["lineageId"] == context.check_lineage
    assert event["after"]["text"] == "Private finding" and event["provenance"]["agentProduct"] == "Fixture client"
    assert event["provenance"]["onBehalfOfSub"] == "member-17"


@when("the agent requests a gated publication with its declared tool identity")
def request_gated_publish(context):
    from features_backend.fixtures.tool_session import AGENT
    from papyrus_content import publish_gate
    from papyrus_content.mcp_publish_request_test import setup, Dynamo
    from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

    from papyrus_content.tenant_context import acting_for, build_event_tenant_context

    client = setup()
    publish_gate.set_publish_approval(client, "required", by="admin")
    env = {TENANCY_MODE_ENVIRONMENT_VARIABLE: "dedicated", "PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED": "true",
           "PAPYRUS_USER_POOL_ISSUER": context.spime_identity["issuer"], "PAPYRUS_ITEM_TABLE": "Item", "PAPYRUS_REVIEW_REQUEST_TABLE": "ReviewRequest",
           "CURATION_MCP_CLIENT_ID": "mcp", "CURATION_WEB_CLIENT_ID": "web", "CURATION_CLI_CLIENT_ID": "cli"}
    args = {"lineageId": "story", "expectedCurrentVersionId": "story-v1", "provenance": AGENT}
    with patch.dict("os.environ", env), acting_for(build_event_tenant_context({"identity": context.spime_identity})):
        result = context.spime_handler.agent_request_story_publish_action(args, context.spime_identity, client=client, dynamodb=Dynamo(client))
    context.review_row = client.get_record("ReviewRequest", result["requestId"])
    assert not client.tables.get("PublishedItem")


@then("the private request keeps the tool identity and the version stays unpublished")
def check_requested_publish(context):
    from papyrus_content.spime_editorial_sources import capture
    from boto3.dynamodb.types import TypeSerializer
    from unittest.mock import Mock

    db = Mock()
    image = {key: TypeSerializer().serialize(value) for key, value in context.review_row.items()}
    record = {"eventID": "review-1", "eventName": "INSERT", "dynamodb": {"NewImage": image}}
    capture(record, "ReviewRequest", tenant_id=None, thread_of=None, item_of=None, dynamo=db, activity_table="history")
    event = {k: TypeDeserializer().deserialize(v) for k, v in db.put_item.call_args.kwargs["Item"].items()}
    assert event["kind"] == "review_requested" and event["visibility"] == "private"
    assert event["provenance"]["actorKind"] == "agent" and event["provenance"]["actorSub"] == "member-17"
    assert event["provenance"]["agentProduct"] == "Fixture client" and event["operationId"] == context.review_row["operationId"]
