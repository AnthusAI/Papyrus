"""Withhold pre-correction snapshots and verify the resulting edge invalidation."""
from __future__ import annotations

import hashlib
import json
import re
from uuid import uuid4

from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

from .spime_events import event_put, make_event
from .spime_query import story_activity_page
from .story_provenance import current_provenance


def suppression_evidence(tenant, lineage, events, correction, asset_digest):
    from .projection.spimes import withdrawn_text_hashes
    from .spime_snapshots import load_snapshot

    after_key = (correction["publishedVersionId"], correction.get("publishedSnapshotId"))
    pairs = set()
    for event in events:
        if event["eventKey"] <= correction["eventKey"] and event.get("visibility") == "public":
            pairs.add((event.get("publishedVersionId"), event.get("publishedSnapshotId")))
            pairs.add((event.get("previousPublishedVersionId"), event.get("previousSnapshotId")))
    pairs.discard(after_key)
    earlier = [(version, snapshot) for version, snapshot in pairs if version]
    version_ids = {version for version, _ in earlier}.union(correction.get("affectedVersionIds") or [])
    version_ids.discard(after_key[0])
    snapshot_ids = {snapshot for _, snapshot in earlier if snapshot}
    assets = {asset_digest} if asset_digest else set()
    text = set()
    def resolved(version, snapshot):
        try:
            return load_snapshot(tenant, lineage, version, snapshot) if snapshot else None
        except Exception:
            # A missing or inaccessible retained object must not prevent the editor's order from taking effect.
            return None
    after = resolved(*after_key)
    held = after is None or after.tags is None
    for version, snapshot in earlier:
        if held:
            break
        before = resolved(version, snapshot)
        if before is None or before.tags is None:
            held = True
            break
        try:
            text.update(withdrawn_text_hashes(before, after))
            assets.update({a.asset_id for a in before.media.values()} - {a.asset_id for a in after.media.values()})
        except Exception:
            held = True
    result = {"suppressedVersionIds": sorted(version_ids), "suppressedSnapshotIds": sorted(snapshot_ids),
              "suppressedAssetIds": sorted(assets), "suppressedTextHashes": sorted(text), "withholdFutureComparisons": held,
              "publicMetadataChecked": not held}
    # A long history can exceed DynamoDB's item size. Withhold every comparison instead of failing to record the takedown.
    if len(json.dumps(result).encode()) > 300_000:
        return {"withholdFutureComparisons": True, "suppressedAssetIds": [asset_digest] if asset_digest else []}
    return result


def suppress_history(client, arguments, caller, services):
    from .story_operations import Refused, _now

    actor = current_provenance() or {}
    # storyCommand verified editor group membership before dispatch. The declaration records authorship only.
    lineage, correction_id = arguments["lineageId"], arguments["correctionId"]
    digest = arguments.get("assetSha256")
    if digest and not re.fullmatch("[a-f0-9]{64}", digest):
        raise Refused("invalid-input", "The retained image needs its lowercase SHA-256 digest.")
    db, table = services.dynamodb, services.activity_table
    tenant = client.tenant_id
    signature = hashlib.sha256(json.dumps([tenant, lineage, correction_id, digest]).encode()).hexdigest()
    # Receipts are outside the chronological partition. A retry and a concurrent request share this one key.
    receipt_key = {"storyKey": {"S": "suppression#" + signature}, "eventKey": {"S": "decision"}}
    refresh_key = {**receipt_key, "eventKey": {"S": "invalidation"}}
    def receipt(key):
        return {k: TypeDeserializer().deserialize(v) for k, v in db.get_item(TableName=table, Key=key, ConsistentRead=True).get("Item", {}).items()}

    if not receipt(receipt_key):
        cursor, events = None, []
        while True:
            page = story_activity_page(tenant, lineage, cursor=cursor, limit=100, dynamodb=db, table_name=table)
            events.extend(page["items"])
            cursor = page["cursor"]
            if cursor is None:
                break
        correction = next((e for e in events if e.get("operationId") == correction_id and e.get("kind") == "correction" and e.get("visibility") == "public"), None)
        if not correction:
            raise Refused("not-found", "This story has no published correction with that ID.")
        decision = make_event(tenant_id=tenant, lineage_id=lineage, operation_id=str(uuid4()), at=_now(services), kind="suppression",
                              source_kind="StoryActivity", source_id=correction_id, provenance=actor,
                              **suppression_evidence(tenant, lineage, events, correction, digest))
        try:
            db.transact_write_items(TransactItems=[
                {"Put": {"TableName": table, "Item": {**receipt_key, "decisionEventKey": {"S": decision["eventKey"]}},
                         "ConditionExpression": "attribute_not_exists(storyKey)"}},
                event_put(table, decision),
            ])
        except ClientError as error:
            if error.response["Error"]["Code"] != "TransactionCanceledException" or not receipt(receipt_key):
                raise
    saved = receipt(refresh_key)
    if saved:
        distribution, requests = saved["distributionId"], saved["requestIds"]
    else:
        result = services.suppression_refresh(lineage)
        invalidated = result.get("invalidation") or {}
        requests = [r["id"] for r in invalidated.get("requests") or [] if r.get("id")]
        distribution = invalidated.get("distributionId")
        if not result.get("ok") or not (result.get("rendered") or {}).get("ok") or not distribution or not requests:
            raise Refused("refresh-failed", "The suppression is recorded. Refreshing the site's pages failed. Retry this request.",
                          {"invalidation": invalidated.get("status")})
        db.put_item(TableName=table, Item={**refresh_key, "distributionId": {"S": distribution}, "requestIds": TypeSerializer().serialize(requests)})
    completed = all(services.invalidation_complete(distribution, request) for request in requests)
    return {"lineageId": lineage, "correctionId": correction_id, "suppressionRecorded": True,
            "edgeStatus": "completed" if completed else "in-progress", "requestIds": requests}
