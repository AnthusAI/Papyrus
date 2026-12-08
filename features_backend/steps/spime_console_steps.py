import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from behave import given, when, then
from boto3.dynamodb.types import TypeDeserializer

from papyrus_content.publishing import ItemFields, publish_item, save_item
from papyrus_content.story_operations_test import FakeDynamo, Site
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures/newsroom/tests"))
from test_content_actions_handler import content_actions_handler as console_handler


@given("detailed history is active on a live article about the council")
def live_council_article(context):
    client = Site()
    initial = save_item(client, ItemFields("article", "town-budget", "news", "title: Budget", "The council voted.", [], id="budget"), actor="Reporter")
    publish_item(client, initial["id"], actor="Reporter")
    client.tables["Item"]["budget"]["updatedAt"] = "2026-12-01T12:00:00Z"
    client.upsert("EditorialCheckSettings", {"id": "settings", "spimesRolloutAt": "2026-12-01T12:00:00Z"})
    state = context.console_spime = SimpleNamespace(client=client, initial=initial)
    decode = TypeDeserializer().deserialize
    def transaction(**request):
        if list(request["TransactItems"][0].values())[0]["TableName"] == "Item":
            FakeDynamo(client).transact_write_items(**request)
            return
        for op in request["TransactItems"]:
            put = op["Put"]
            value = {k: decode(v) for k,v in put["Item"].items()}
            if put["TableName"] == "Published":
                client.upsert("PublishedItem", value)
            elif "kind" in value:
                client.tables["StoryActivity"][(value["storyKey"], value["eventKey"])] = value
    def lookup(TableName, Key, ConsistentRead):
        from boto3.dynamodb.types import TypeSerializer
        row = client.tables["StoryActivity"].get(tuple(Key[k]["S"] for k in ("storyKey", "eventKey")))
        return {"Item": {k: TypeSerializer().serialize(v) for k,v in row.items()}} if row else {}
    state.db = SimpleNamespace(transact_write_items=transaction, get_item=lookup)


@when("its signed-in editor saves new text from the newsroom")
def edit_live_council_article(context):
    state = context.console_spime
    env = {TENANCY_MODE_ENVIRONMENT_VARIABLE: "dedicated", "CURATION_WEB_CLIENT_ID": "web", "CURATION_CLI_CLIENT_ID": "cli",
           "PAPYRUS_ITEM_TABLE": "Item", "PAPYRUS_PUBLISHED_ITEM_TABLE": "Published", "PAPYRUS_STORY_ACTIVITY_TABLE": "StoryActivity"}
    with patch.dict("os.environ", env), patch.object(console_handler, "authoring_client", return_value=state.client), \
            patch("papyrus_content.spime_snapshots.capture_snapshot", return_value="fixture"), patch("boto3.client", return_value=state.db), patch.object(console_handler, "projection_configured", return_value=True), \
            patch.object(console_handler, "project_item_action", return_value={"projected": True}):
        state.answer = console_handler.handler({"fieldName": "saveItemDraft", "arguments": {"input": {
            "id": "budget", "type": "article", "slug": "town-budget", "section": "news", "aliases": [],
            "frontMatterYaml": "title: Budget", "bodyMarkus": "The council approved $150,000.", "expectedContentHash": state.initial["contentHash"]}},
            "identity": {"issuer": "site", "sub": "editor-id", "username": "Editor", "claims": {"aud": "web", "sub": "editor-id",
                         "cognito:groups": ["editor"]}}}, None)


@then("the prior version still has its original text and the new version is public")
def both_council_versions(context):
    state = context.console_spime
    assert state.answer["ok"] and state.answer["item"]["status"] == "published"
    rows = state.client.tables["Item"]
    assert rows["budget"]["bodyMarkus"] == "The council voted."
    assert state.answer["item"]["id"] != "budget" and rows[state.answer["item"]["id"]]["bodyMarkus"] == "The council approved $150,000."
    assert state.client.tables["PublishedItem"]["published-budget"]["sourceItemId"] == state.answer["item"]["id"]


@then("its public revision has the signed-in editor's attribution")
def public_council_editor(context):
    state = context.console_spime
    row, = [e for e in state.client.tables["StoryActivity"].values() if e["visibility"] == "public"]
    assert row["kind"] == "revision_published" and row["previousPublishedVersionId"] == "budget"
    assert row["provenance"] == {"actorKind": "person", "actorSub": "editor-id"}
