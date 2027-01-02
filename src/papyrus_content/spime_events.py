"""Private story activity records shared by editorial writers and the story history reader."""
from __future__ import annotations

from datetime import datetime, timezone


from .spime_query import story_key


def event_time(iso: str) -> str:
    value = datetime.fromisoformat(iso)
    if value.tzinfo is None:
        raise ValueError("An activity timestamp must include its time zone.")
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def make_event(*, tenant_id: str | None, lineage_id: str, operation_id: str, at: str, kind: str, source_kind: str,
               source_id: str, provenance: dict | None, version_id: str | None = None, visibility: str = "private", **details) -> dict:
    occurred_at = event_time(at)
    return {**details, "storyKey": story_key(tenant_id, lineage_id), "eventKey": f"{occurred_at}#{operation_id}",
            "tenantId": tenant_id, "lineageId": lineage_id, "operationId": operation_id, "occurredAt": occurred_at,
            "kind": kind, "sourceKind": source_kind, "sourceId": source_id, "versionId": version_id,
            "visibility": visibility, "provenance": provenance}


def event_put(table: str, record: dict) -> dict:
    from boto3.dynamodb.types import TypeSerializer

    if not table:
        raise ValueError("The story activity table is required.")
    serializer = TypeSerializer()
    return {"Put": {"TableName": table, "Item": {k: serializer.serialize(v) for k, v in record.items() if v is not None},
                    "ConditionExpression": "attribute_not_exists(storyKey)"}}
