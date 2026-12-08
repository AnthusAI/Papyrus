"""Record public changes made by publishers that write PublishedItem directly."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json

from botocore.exceptions import ClientError

from .spime_events import event_put, event_time, make_event


def _metadata(row):
    value = (row or {}).get("metadata") or {}
    return json.loads(value) if isinstance(value, str) else value


def _state(row):
    if not row:
        return None
    metadata = _metadata(row)
    return [row.get(k) for k in ("sourceItemId", "versionNumber", "versionPublishedAt", "createdAt", "updatedAt")] + [
        metadata.get("sourceContentHash"), metadata.get("reviewedBy"), hashlib.sha256((row.get("bodyMarkus") or "").encode()).hexdigest()]


def publication_receipt(previous, following):
    row = following or previous
    signature = json.dumps([row.get("tenantId"), row["itemLineageId"], row["id"], _state(previous), _state(following)],
                           ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {"storyKey": {"S": "published-change#" + hashlib.sha256(signature.encode()).hexdigest()}, "eventKey": {"S": "captured"}}


def public_fields(row):
    fields = ("bodyMarkus", "headline", "title", "deck", "byline", "dateline", "slug", "shortSlug", "aliases", "section", "language", "type")
    metadata = _metadata(row)
    projected = metadata.get("projection") or {}
    front = projected.get("frontMatter") or {}
    public_keys = ("title", "subtitle", "dek", "deck", "description", "summary", "byline", "authors", "author", "date", "tags", "categories",
                   "image", "imageDark", "cover", "coverDark", "thumbnail", "thumbnailDark", "ogImage", "ogImageDark")
    return [row.get(k) for k in fields] + [projected.get("pageTitle"), [front.get(k) for k in public_keys], metadata.get("reviewedBy")]


def verified_version_actor(client, db, table, lineage, version_id):
    from boto3.dynamodb.types import TypeDeserializer
    from .spime_query import story_key
    if not version_id:
        return None
    version = client.get_record_with_fields("Item", version_id, "operationId")
    if not version or version.get("lineageId") != lineage or version.get("tenantId") != client.tenant_id:
        return None
    operation, created = version.get("operationId"), version.get("versionCreatedAt")
    if not operation or not created:
        return None
    key = {"storyKey": {"S": story_key(client.tenant_id, lineage)}, "eventKey": {"S": f"{event_time(created)}#{operation}"}}
    saved = db.get_item(TableName=table, Key=key, ConsistentRead=True).get("Item") or {}
    # Raw Item CRUD can declare labels. Only a protected writer can stamp a verified identity on the private ledger.
    if (saved.get("verifiedWriter") == {"BOOL": True} and saved.get("versionId") == {"S": version_id}
            and saved.get("kind") == {"S": "revision_saved"} and saved.get("provenance")):
        return TypeDeserializer().deserialize(saved["provenance"])
    return None


def capture_publication_record(record, *, db, table, client, rollout_at, refresh):
    from .localize.dispatch import decode_image

    images = record["dynamodb"]
    old = decode_image(images["OldImage"]) if images.get("OldImage") else None
    new = decode_image(images["NewImage"]) if images.get("NewImage") else None
    row = new or old
    if not row or not rollout_at:
        return
    tenant, lineage = row.get("tenantId"), row["itemLineageId"]
    if tenant != client.tenant_id or any(image and (image.get("tenantId") != tenant or image["itemLineageId"] != lineage) for image in (new, old)):
        raise ValueError("The published story changed tenant or lineage.")
    at = (new or {}).get("updatedAt") or datetime.fromtimestamp(float(images["ApproximateCreationDateTime"]), timezone.utc).isoformat()
    if event_time(at) < event_time(rollout_at):
        return
    marker = publication_receipt(old, new)
    if db.get_item(TableName=table, Key=marker, ConsistentRead=True).get("Item"):
        return  # The synchronous publisher committed both the dated event and its receipt with this public change.
    if old and new and public_fields(old) == public_fields(new):
        return
    prior_id = (old or {}).get("sourceItemId")
    next_id = (new or {}).get("sourceItemId")
    if not new:
        kind = "withdrawal"
    elif not old:
        kind = "first_publication" if row.get("publishedAt") == row.get("versionPublishedAt") else "revision_published"
    else:
        kind = "revision_published" if next_id != prior_id or old.get("bodyMarkus") != new.get("bodyMarkus") else "public_metadata_changed"
    from .spime_snapshots import capture_snapshot
    actor = verified_version_actor(client, db, table, lineage, next_id) if kind in ("revision_published", "first_publication") else None
    event = make_event(tenant_id=tenant, lineage_id=lineage, operation_id=record["eventID"], at=at, kind=kind,
                       version_id=next_id or prior_id, source_id=row["id"], source_kind="PublishedItem", provenance=None, versionProvenance=actor,
                       previousSnapshotId=capture_snapshot(client, old), publishedSnapshotId=capture_snapshot(client, new),
                       previousPublishedVersionId=prior_id, publishedVersionId=next_id, visibility="public")
    try:
        db.put_item(**event_put(table, event)["Put"])
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    # A scheduled rebuild is repeatable; retry it even if the event was already written before the previous invocation failed.
    refresh(row["sourceItemId"], new is None)


def process_publication_stream(records, *, client_for, schedule, projects):
    import boto3
    import os
    from .spime_settings import spime_rollout_at
    from .tenant_context import acting_for, build_invocation_tenant_context

    from .tenancy import is_shared_stack
    import json
    private_tables = {entry["name"]: entry["model"] for entry in json.loads(os.environ.get("PAPYRUS_PRIVATE_SOURCE_TABLES", "[]"))}
    db, table = boto3.client("dynamodb"), os.environ["PAPYRUS_STORY_ACTIVITY_TABLE"]
    for record in records:
        try:
            if record.get("eventSource") != "aws:dynamodb":
                raise ValueError("Unexpected stream envelope.")
            table_name = record["eventSourceARN"].partition(":table/")[2].partition("/stream/")[0]
            from .spime_public_relations import capture_relation
            if table_name == os.environ["PAPYRUS_PUBLISHED_ITEM_TABLE"]:
                capture = capture_publication_record
            elif table_name == os.environ.get("PAPYRUS_STORY_RELATION_TABLE"):
                capture = capture_relation
            elif table_name in private_tables:
                capture = None
            else:
                raise ValueError("Unexpected publication stream.")
            source = record["dynamodb"].get("NewImage") or record["dynamodb"]["OldImage"]
            tenant = (source.get("tenantId") or {}).get("S")
            if is_shared_stack():
                images = [image for key in ("OldImage", "NewImage") if (image := record["dynamodb"].get(key))]
                if not tenant or any((image.get("tenantId") or {}).get("S") != tenant for image in images):
                    continue  # Unowned or re-assigned rows do not prove a change for either tenant.
            with acting_for(build_invocation_tenant_context(tenant)):
                client = client_for()
                if table_name in private_tables:
                    from .spime_editorial_sources import capture as capture_source, owns_story_lineage
                    from .spime_item_feed import capture_item_activity
                    from .localize.dispatch import decode_image
                    model = private_tables[table_name]
                    if model == "Item":
                        capture_item_activity(record, decode_image(record["dynamodb"].get("OldImage")),
                                              decode_image(record["dynamodb"].get("NewImage")), tenant_id=client.tenant_id, table=table, db=db)
                    else:
                        capture_source(record, model, tenant_id=client.tenant_id, thread_of=lambda key: client.get_record("MessageThread", key),
                                       item_of=lambda key: client.get_record("Item", key), dynamo=db, activity_table=table,
                                       owns_lineage=lambda key: owns_story_lineage(client, key))
                    continue
                def refresh(item_id, unpublished):
                    if projects() and not schedule({"task": "item", "itemId": item_id, "unpublished": unpublished}, "published history changed"):
                        raise RuntimeError("The changed publication's page refresh was not queued.")
                capture(record, db=db, table=table, client=client, rollout_at=spime_rollout_at(client), refresh=refresh)
        except Exception:
            import logging
            logging.getLogger(__name__).exception("A public history record will be retried")
            return {"batchItemFailures": [{"itemIdentifier": record["dynamodb"]["SequenceNumber"]}]}
    return {"batchItemFailures": []}
