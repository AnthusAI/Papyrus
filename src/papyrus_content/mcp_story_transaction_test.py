from __future__ import annotations
import copy
import json
import pytest
from botocore.exceptions import ClientError
from papyrus_content.mcp_story_transaction import persist_agent_story_version
from papyrus_content.mcp_story_writes import StaffStoryWrites


class Client:
    tenant_id = "tenant-a"
    def _prepared_payload(self, model, record):
        assert model == "Item"
        return {**record, "tenantId": self.tenant_id}


class Dynamo:
    def __init__(self, failure=None): self.calls, self.failure = [], failure
    def transact_write_items(self, **request):
        self.calls.append(copy.deepcopy(request))
        if self.failure: raise self.failure


def draft():
    return {"id": "story-v2", "lineageId": "story", "versionCreatedAt": "2026-01-01T00:00:00Z", "versionState": "current", "operationId": "edit-17", "bodyIr": json.dumps({"papyrus": {"images": {}}}), "rating": 1.5}


def test_atomic_request_binds_current_lineage_revision_tenant_and_new_id():
    dynamo = Dynamo()
    persist_agent_story_version(Client(), "table", dynamo, "story", "story-v1", "old-revision", draft(), activity_table="Activity", media_table="Media")
    update, put, activity = dynamo.calls[0]["TransactItems"]
    assert activity["Put"]["TableName"] == "Activity" and activity["Put"]["Item"]["kind"] == {"S": "revision_saved"}
    assert update["Update"]["Key"] == {"id": {"S": "story-v1"}}
    assert "#state = :current" in update["Update"]["ConditionExpression"]
    assert "#lineage = :lineage" in update["Update"]["ConditionExpression"]
    assert "#updated = :updated" in update["Update"]["ConditionExpression"]
    assert "#tenant = :tenant" in update["Update"]["ConditionExpression"]
    assert update["Update"]["ExpressionAttributeValues"][":tenant"] == {"S": "tenant-a"}
    assert put["Put"]["ConditionExpression"] == "attribute_not_exists(id)"
    assert put["Put"]["Item"]["id"] == {"S": "story-v2"}
    assert put["Put"]["Item"]["rating"] == {"N": "1.5"}


def test_transaction_collision_is_reported_as_stale():
    failure = ClientError({"Error": {"Code": "TransactionCanceledException", "Message": "cancelled"}, "CancellationReasons": [{"Code": "ConditionalCheckFailed"}]}, "TransactWriteItems")
    with pytest.raises(ValueError, match="stale_version"):
        persist_agent_story_version(Client(), "table", Dynamo(failure), "story", "story-v1", "rev", draft(), activity_table="Activity", media_table="Media")


PICTURE_BODY = 'Text.\n\n::image{src="assets/budget/chart.png" alt="Chart"}\n'


def story_with_picture():
    from papyrus_content.publishing import ItemFields, save_item
    from papyrus_content.story_operations_test import Site
    client = Site()
    first = save_item(client, ItemFields(id="story-v1", type="article", slug="story", section="articles", body_markus=PICTURE_BODY, front_matter_yaml="title: Story\n", aliases=[]), actor="AI", now="2026-01-01T00:00:00Z")
    client.upsert("MediaAsset", {"id": "media-v1-chart", "itemId": first["id"], "type": "image", "role": "inline", "sortKey": "1", "alt": "Chart", "storagePath": "stories/story-v1/chart.png",
                                 "metadata": json.dumps({"srcPath": "assets/budget/chart.png"})})
    client.update_record("Item", {"id": first["id"], "lineageId": "story", "versionState": "current", "updatedAt": "revision"})
    return client


def second_version(client, body):
    from papyrus_content.story_reporting import save_story_version
    captured = {}
    save_story_version(client, "story", front_matter_yaml="title: Story\n", body_markus=body, actor="AI", change_reason="Edit", expected_current_id="story-v1",
                       atomic_persist=lambda lineage, current, record: captured.update(record=record))
    return captured["record"]


def test_the_version_and_its_media_rows_are_one_transaction():
    client = story_with_picture()
    record = second_version(client, PICTURE_BODY + "More.\n")
    dynamo = Dynamo()
    persist_agent_story_version(client, "table", dynamo, "story", "story-v1", "revision", record, activity_table="Activity", media_table="Media")
    assert len(dynamo.calls) == 1
    puts = [item["Put"] for item in dynamo.calls[0]["TransactItems"] if "Put" in item and item["Put"]["TableName"] == "Media"]
    assert len(puts) == 1 and puts[0]["Item"]["itemId"] == {"S": record["id"]}
    assert puts[0]["ConditionExpression"] == "attribute_not_exists(id)"


def test_a_picture_that_is_not_stored_is_refused_before_the_transaction():
    client = story_with_picture()
    record = second_version(client, PICTURE_BODY + '::image{src="assets/budget/missing.png" alt="Gone"}\n')
    dynamo = Dynamo()
    with pytest.raises(ValueError, match="assets/budget/missing.png"):
        persist_agent_story_version(client, "table", dynamo, "story", "story-v1", "revision", record, activity_table="Activity", media_table="Media")
    assert not dynamo.calls


def test_more_pictures_than_one_transaction_holds_are_refused_in_words():
    client = story_with_picture()
    names = [f"assets/budget/p{number}.png" for number in range(98)]
    for number, name in enumerate(names):
        client.upsert("MediaAsset", {"id": f"media-v1-{number}", "itemId": "story-v1", "type": "image", "role": "inline", "sortKey": str(number + 2), "alt": "p",
                                     "metadata": json.dumps({"srcPath": name})})
    record = second_version(client, "".join(f'::image{{src="{name}" alt="p"}}\n\n' for name in names))
    dynamo = Dynamo()
    with pytest.raises(ValueError, match="at most 97"):
        persist_agent_story_version(client, "table", dynamo, "story", "story-v1", "revision", record, activity_table="Activity", media_table="Media")
    assert not dynamo.calls


def test_mcp_mixin_uses_user_scoped_graphql_mutation():
    class Graph:
        def graphql(self, query, variables):
            assert "agentSaveStoryDraft" in query
            assert json.loads(variables["input"])["expectedCurrentVersionId"] == "story-v1"
            return {"agentSaveStoryDraft": json.dumps({"ok": True, "item": {"id": "story-v2"}})}
    adapter = StaffStoryWrites(); adapter.client = Graph()
    assert adapter.story_save_revision(object(), lineageId="story", expectedCurrentVersionId="story-v1", body="Text", reason="Edit")["item"]["id"] == "story-v2"


def test_handler_verifies_staff_and_reports_committed_draft_when_check_fails(monkeypatch):
    import importlib.util
    import sys
    import types
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "amplify/functions/content-actions/handler.py"
    spec = importlib.util.spec_from_file_location("mcp_content_handler", path)
    handler = importlib.util.module_from_spec(spec); spec.loader.exec_module(handler)
    monkeypatch.setenv("PAPYRUS_USER_POOL_ISSUER", "https://issuer.test")
    monkeypatch.setenv("PAPYRUS_ITEM_TABLE", "table")
    monkeypatch.setenv("PAPYRUS_STORY_ACTIVITY_TABLE", "Activity")
    module = types.ModuleType("papyrus_content.editorial_commands")
    def failure(_): raise RuntimeError("offline")
    module.check_saved_version_best_effort = failure
    monkeypatch.setitem(sys.modules, "papyrus_content.editorial_commands", module)
    class StoryClient(Client):
        tenant_id = "tenant-a"
        def get_record(self, model, item_id):
            return {"id": "story-v1", "lineageId": "story", "versionNumber": 1, "versionState": "current", "type": "article", "slug": "story", "status": "draft", "stage": "reporting", "title": "Story", "aliases": [], "metadata": "{}", "updatedAt": "old-revision"}
        def list_by_index(self, index, key): return [self.get_record("Item", "story-v1")]
    args = {"lineageId": "story", "expectedCurrentVersionId": "story-v1", "body": "Draft.", "reason": "Edit", "provenance": {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Example", "agentProduct": "Test", "modelName": "Test", "modelVersionStatus": "unavailable"}}
    dynamo = Dynamo()
    with pytest.raises(PermissionError): handler.agent_save_story_draft_action(args, {"issuer": "https://issuer.test", "sub": "user", "claims": {"cognito:groups": ["reader"]}}, client=StoryClient(), dynamodb=dynamo)
    assert not dynamo.calls
    result = handler.agent_save_story_draft_action(args, {"issuer": "https://issuer.test", "sub": "user", "claims": {"cognito:groups": ["editor"]}}, client=StoryClient(), dynamodb=dynamo)
    assert result["ok"] is True and result["editorialCheck"]["notChecked"]
    assert dynamo.calls[0]["TransactItems"][1]["Put"]["Item"]["versionCreatedBy"] == {"S": "AI"}
