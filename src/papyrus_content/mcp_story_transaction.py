"""Conditional Item version persistence for the agent draft operation."""
from __future__ import annotations
import json
from decimal import Decimal
from typing import Any
from boto3.dynamodb.types import TypeSerializer


TRANSACTION_WRITE_LIMIT = 100
WRITES_BESIDE_THE_PICTURES = 3
MISSING_PICTURE = "missing_picture"
TOO_MANY_PICTURES = "too_many_pictures"


def _source_of(row: dict) -> str | None:
    metadata = row.get("metadata")
    if isinstance(metadata, str):
        metadata = json.loads(metadata or "{}")
    return (metadata or {}).get("srcPath")


def persist_agent_story_version(client: Any, table: str, dynamodb: Any, lineage: str, expected: str,
                                expected_updated_at: str, record: dict, *, activity_table: str, media_table: str, added_media_rows: Any = None) -> None:
    """Writes the new Item version, the superseding of the expected one, its activity event and the MediaAsset rows of every stored picture it names, in one transaction.

    ``added_media_rows(new_item_id)`` gives the rows of pictures this version adds (``images apply``); they join the rows carried forward from earlier versions."""
    from .story_reporting import carried_media_rows, referenced_media_paths, story_versions, version_media_row

    if not table or not expected_updated_at:
        raise ValueError("A current version revision and Item table are required.")
    envelope = record.get("bodyIr") or {}
    if isinstance(envelope, str):
        envelope = json.loads(envelope)
    metadata = record.get("metadata") or {}
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    front_matter = metadata.get("frontMatterYaml")
    names_pictures = bool(referenced_media_paths(envelope, front_matter))
    media_rows, missing = carried_media_rows(client, record["id"], envelope, front_matter, story_versions(client, lineage)) if names_pictures else ([], [])
    added = list(added_media_rows(record["id"])) if added_media_rows else []
    added_ids = {row["id"] for row in added}
    media_rows = [*[row for row in media_rows if row["id"] not in added_ids], *added]
    added_sources = {_source_of(row) for row in added}
    missing = [path for path in missing if path not in added_sources]
    if missing:
        raise ValueError(f"{MISSING_PICTURE}: This Story has no stored picture {missing[0]!r}. Add the picture to the Story before saving text that names it.")
    room = TRANSACTION_WRITE_LIMIT - WRITES_BESIDE_THE_PICTURES
    if len(media_rows) > room:
        raise ValueError(f"{TOO_MANY_PICTURES}: This Story's text names {len(media_rows)} pictures, and one save can carry at most {room}. Name fewer pictures in the text and save again.")
    if media_rows and not media_table:
        raise ValueError("A MediaAsset table is required to save a Story with pictures.")
    prepared = client._prepared_payload("Item", record)
    tenant = client.tenant_id
    prepared.update({"__typename": "Item", "createdAt": record["versionCreatedAt"], "updatedAt": record["versionCreatedAt"]})
    for json_field in ("bodyIr", "metadata", "editorial", "layout"):
        if isinstance(prepared.get(json_field), str):
            prepared[json_field] = json.loads(prepared[json_field])
    serializer = TypeSerializer()
    def dynamo_safe(value):
        if isinstance(value, float): return Decimal(str(value))
        if isinstance(value, list): return [dynamo_safe(item) for item in value]
        if isinstance(value, dict): return {key: dynamo_safe(item) for key, item in value.items()}
        return value
    encode = lambda obj: {key: serializer.serialize(dynamo_safe(value)) for key, value in obj.items()}
    from .content_item_lifecycle import HEAD_STAGE_KEY_FIELD

    def media_put(row: dict) -> dict:
        stored = client._prepared_payload("MediaAsset", version_media_row(row, record))
        stored.update({"__typename": "MediaAsset", "createdAt": record["versionCreatedAt"], "updatedAt": record["versionCreatedAt"]})
        if isinstance(stored.get("metadata"), str):
            stored["metadata"] = json.loads(stored["metadata"])
        return {"Put": {"TableName": media_table, "Item": encode(stored), "ConditionExpression": "attribute_not_exists(id)"}}

    # The superseded row leaves the head stage index (as story_reporting.superseding_update does), so only the new version is the Story's head.
    names = {"#state": "versionState", "#lineage": "lineageId", "#updated": "updatedAt", "#tenant": "tenantId", "#head": HEAD_STAGE_KEY_FIELD}
    values = {":current": "current", ":draft": "draft", ":superseded": "superseded", ":lineage": lineage, ":updated": expected_updated_at, ":now": record["versionCreatedAt"]}
    tenant_condition = "attribute_not_exists(#tenant)"
    if tenant:
        values[":tenant"] = tenant
        tenant_condition = "#tenant = :tenant"
    from .spime_events import event_put, make_event
    event = make_event(tenant_id=tenant, lineage_id=lineage, operation_id=record["operationId"], at=record["versionCreatedAt"],
                       kind="revision_saved", source_kind="Item", source_id=record["id"], version_id=record["id"],
                       provenance=record.get("provenance"), verifiedWriter=True)
    try:
        dynamodb.transact_write_items(TransactItems=[
            {"Update": {"TableName": table, "Key": encode({"id": expected}), "UpdateExpression": "SET #state = :superseded, #updated = :now REMOVE #head", "ConditionExpression": f"(#state = :current OR #state = :draft) AND #lineage = :lineage AND #updated = :updated AND {tenant_condition}", "ExpressionAttributeNames": names, "ExpressionAttributeValues": encode(values)}},
            {"Put": {"TableName": table, "Item": encode(prepared), "ConditionExpression": "attribute_not_exists(id)"}},
            event_put(activity_table, event),
            *[media_put(row) for row in media_rows],
        ])
    except Exception as error:
        response = getattr(error, "response", {})
        reasons = response.get("CancellationReasons", [])
        if response.get("Error", {}).get("Code") == "TransactionCanceledException" and any(reason.get("Code") == "ConditionalCheckFailed" for reason in reasons):
            raise ValueError("stale_version: The Story changed; reload it before saving.") from error
        raise
