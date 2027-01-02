"""Page a single story's private activity partition in reverse chronological order."""
from __future__ import annotations

import base64
import json
import os
from decimal import Decimal

from boto3.dynamodb.types import TypeDeserializer

TABLE_ENV = "PAPYRUS_STORY_ACTIVITY_TABLE"


def story_key(tenant_id: str | None, lineage_id: str) -> str:
    if not isinstance(lineage_id, str) or not lineage_id.strip():
        raise ValueError("A story lineage is required.")
    return json.dumps([tenant_id, lineage_id], separators=(",", ":"), ensure_ascii=False)


def _start_key(cursor: str, partition: str) -> dict:
    try:
        saved = json.loads(base64.b64decode(cursor, altchars=b"-_", validate=True))
        if not isinstance(saved, list) or len(saved) != 2:
            raise ValueError
        saved_partition, event_key = saved
        if saved_partition != partition or not isinstance(event_key, str) or not event_key:
            raise ValueError
    except (ValueError, TypeError) as error:
        raise ValueError("Invalid cursor for this story.") from error
    return {"storyKey": {"S": partition}, "eventKey": {"S": event_key}}


class _JsonDeserializer(TypeDeserializer):
    """DynamoDB numbers in an AWSJSON response must be JSON serializable."""
    def _deserialize_n(self, value: str) -> int | float:
        number = Decimal(value)
        return int(number) if number == number.to_integral_value() else float(number)


def story_activity_page(tenant_id: str | None, lineage_id: str, *, limit: int | None = None,
                        cursor: str | None = None, dynamodb=None, table_name: str | None = None) -> dict:
    partition = story_key(tenant_id, lineage_id)
    limit = 25 if limit is None else limit
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("The page size must be a positive integer.")
    request = {
        "TableName": table_name or os.environ[TABLE_ENV],
        "KeyConditionExpression": "storyKey = :story",
        "ExpressionAttributeValues": {":story": {"S": partition}},
        "ScanIndexForward": False, "ConsistentRead": True, "Limit": limit,
    }
    if cursor is not None:
        request["ExclusiveStartKey"] = _start_key(cursor, partition)
    if dynamodb is None:
        import boto3
        dynamodb = boto3.client("dynamodb")
    page = dynamodb.query(**request)
    end = page.get("LastEvaluatedKey")
    next_cursor = None
    if end:
        token = json.dumps([partition, end["eventKey"]["S"]], separators=(",", ":")).encode()
        next_cursor = base64.urlsafe_b64encode(token).decode("ascii")
    decode = _JsonDeserializer().deserialize
    items = [{key: decode(value) for key, value in row.items()} for row in page["Items"]]
    return {"items": items, "cursor": next_cursor}
