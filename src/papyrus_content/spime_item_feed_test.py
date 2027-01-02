from boto3.dynamodb.types import TypeDeserializer
from botocore.exceptions import ClientError

from .item_change_feed import Site, handle
from .spime_item_feed import capture_item_activity


def test_stream_activity_keeps_one_event_per_committed_edit_even_without_subscribers():
    items = {}
    decrypt = TypeDeserializer().deserialize

    class DB:
        def put_item(self, *, TableName, Item, ConditionExpression):
            assert TableName == "activities" and ConditionExpression == "attribute_not_exists(storyKey)"
            row = {key: decrypt(value) for key, value in Item.items()}
            key = row["storyKey"], row["eventKey"]
            if key in items:
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
            items[key] = row

    def record(old, new, seq):
        return {"eventID": str(seq), "eventName": "MODIFY" if old else "INSERT", "dynamodb": {
            "NewImage": new, "OldImage": old, "SequenceNumber": str(seq), "ApproximateCreationDateTime": 1733700000}}

    actor = {"actorKind": "person", "actorSub": "editor"}
    first = {"id": "s-v2", "type": "article", "lineageId": "s", "tenantId": "a", "stage": "copywriting",
             "operationId": "new-version", "versionCreatedAt": "2026-12-08T12:00:00.000Z", "provenance": actor}
    stage = {**first, "stage": "copyediting", "metadata": {"stageMoves": [
        {"at": "2026-12-08T13:00:00.000Z", "operationId": "move", "provenance": actor}]}}
    rated = {**stage, "starRating": 4, "starRevision": "rating:atomic"}
    raw = {**rated, "starRating": 3, "starRevision": "old-client"}
    renamed = {**raw, "headline": "A new headline"}
    records = [record(None, first, 1), record(first, stage, 2), record(stage, rated, 3), record(rated, raw, 4),
               record(raw, renamed, 5), record(None, {**first, "tenantId": "different"}, 6)]
    for _ in range(2):
        outcome = handle(records, decode=lambda value: value, listeners=lambda: {}, send=lambda *_: None,
                         wakes=lambda *_: [], site=Site("site", "endpoint", "a"),
                         record_activity=lambda r, o, n: capture_item_activity(r, o, n, tenant_id="a", table="activities", db=DB()))
        assert outcome == {"batchItemFailures": [], "wakesSent": 0}
    rows = list(items.values())
    assert [row["kind"] for row in rows] == ["revision_saved", "stage_changed", "rating", "metadata_changed"]
    assert rows[0]["eventKey"] == "2026-12-08T12:00:00.000Z#new-version"
    assert rows[1]["eventKey"] == "2026-12-08T13:00:00.000Z#move"
    assert rows[1]["before"]["stage"] == "copywriting" and rows[1]["provenance"] == actor
    assert [rows[2][image]["stars"] for image in ("before", "after")] == [4, 3]
    assert "provenance" not in rows[2]
    assert rows[3]["after"] == {"headline": "A new headline"}
    assert all(row["storyKey"] == '["a","s"]' and row["visibility"] == "private" for row in rows)
