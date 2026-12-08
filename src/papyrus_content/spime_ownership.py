"""Resolve child events even when a story version disappears before its tag or image stream is delivered."""
from __future__ import annotations

import json

from boto3.dynamodb.types import TypeDeserializer
from botocore.exceptions import ClientError

from .spime_events import event_put, make_event


def _partition(tenant, version_id):
    return "version-owner#" + json.dumps([tenant, version_id], separators=(",", ":"))


def _key(partition, suffix):
    return {"storyKey": {"S": partition}, "eventKey": {"S": suffix}}


def _put_once(db, table, record):
    try:
        db.put_item(**event_put(table, record)["Put"])
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise


def _finish(db, table, event, lineage, key):
    _put_once(db, table, make_event(lineage_id=lineage, **event))
    db.delete_item(TableName=table, Key=key)


def pending_owner(db, table, event):
    """First make the event durable, then read the owner's receipt, covering either order of delivery."""
    partition = _partition(event["tenant_id"], event["version_id"])
    suffix = "change#" + event["operation_id"]
    _put_once(db, table, {"storyKey": partition, "eventKey": suffix, "change": event})
    receipt = db.get_item(TableName=table, Key=_key(partition, "owner"), ConsistentRead=True).get("Item")
    if receipt:
        _finish(db, table, event, receipt["lineage"]["S"], _key(partition, suffix))


def remember_deleted_version(db, table, tenant, old):
    """Only a committed Item deletion proves past ownership. A stream retry can finish any interrupted child."""
    if not old.get("lineageId") or old.get("tenantId") != tenant:
        return
    partition = _partition(tenant, old["id"])
    lineage = old["lineageId"]
    _put_once(db, table, {"storyKey": partition, "eventKey": "owner", "lineage": lineage})
    receipt = db.get_item(TableName=table, Key=_key(partition, "owner"), ConsistentRead=True)["Item"]
    if receipt["lineage"]["S"] != lineage:
        raise ValueError("A deleted Item identifier was reused for another story.")
    query = {"TableName": table, "KeyConditionExpression": "storyKey = :owner AND begins_with(eventKey, :prefix)",
             "ExpressionAttributeValues": {":owner": {"S": partition}, ":prefix": {"S": "change#"}}, "ConsistentRead": True}
    while True:
        page = db.query(**query)
        for item in page["Items"]:
            event = TypeDeserializer().deserialize(item["change"])
            _finish(db, table, event, lineage, _key(partition, item["eventKey"]["S"]))
        if "LastEvaluatedKey" not in page:
            break
        query["ExclusiveStartKey"] = page["LastEvaluatedKey"]
