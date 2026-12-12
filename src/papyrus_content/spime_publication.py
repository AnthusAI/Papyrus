"""Commit a reader-facing publication row and its timeline entry in one transaction."""
from __future__ import annotations

import os
from uuid import uuid4

from .spime_events import event_put, make_event
from .story_provenance import current_provenance


class PublicationActivity:
    def __init__(self, dynamo, published_table: str, activity_table: str):
        if not published_table or not activity_table:
            raise ValueError("A published story table and its activity table are required.")
        self.dynamo = dynamo
        self.published_table = published_table
        self.activity_table = activity_table

    @classmethod
    def for_site(cls, client):
        from .spime_settings import spime_rollout_at

        if not spime_rollout_at(client):
            return None
        import boto3

        return cls(boto3.client("dynamodb"), os.environ["PAPYRUS_PUBLISHED_ITEM_TABLE"], os.environ["PAPYRUS_STORY_ACTIVITY_TABLE"])

    def existing_correction(self, client, lineage, version_id, requested):
        from .spime_query import story_activity_page
        cursor = None
        while True:
            page = story_activity_page(client.tenant_id, lineage, limit=100, cursor=cursor, dynamodb=self.dynamo, table_name=self.activity_table)
            for event in page["items"]:
                if (event.get("kind") == "correction" and event.get("visibility") == "public" and event.get("publishedVersionId") == version_id
                        and all(event.get(key) == requested.get(key) for key in ("publicReason", "publicEvidence"))):
                    return event["operationId"]
            cursor = page["cursor"]
            if cursor is None:
                return None

    def commit(self, client, previous: dict | None, following: dict | None, *, at: str, correction: dict | None = None,
               approved_label: str | None = None) -> str:
        from .story_operations import _encode

        row = following or previous
        if not row:
            raise ValueError("A publication transition needs a previous or next published row.")
        tenant = client.tenant_id
        if previous and (previous.get("tenantId") != tenant or previous["itemLineageId"] != row["itemLineageId"] or previous["id"] != row["id"]):
            raise ValueError("The previous publication belongs to another tenant or story.")
        if following and following.get("tenantId") not in (None, tenant):
            raise ValueError("The publication belongs to another tenant.")
        prior_id = previous and previous["sourceItemId"]
        version_id = following and following["sourceItemId"]
        if correction and (not prior_id or not version_id or prior_id == version_id):
            raise ValueError("Publish a distinct revised version to correct an earlier publication.")
        details = {"previousPublishedVersionId": prior_id, "publishedVersionId": version_id}
        from .spime_publication_feed import public_change_kind, publication_receipt, verified_version_actor
        version_author = verified_version_actor(client, self.dynamo, self.activity_table, row["itemLineageId"], version_id) if version_id != prior_id else None
        from .spime_snapshots import capture_snapshot, native_images
        previous_images, following_images = (native_images(client, side) for side in (previous, following))
        if previous is None:
            from .spime_events import event_time

            kind = "revision_published" if row.get("publishedAt") and event_time(row["publishedAt"]) != event_time(at) else "first_publication"
        elif following is None:
            kind = "withdrawal"
        elif correction:
            kind = "correction"
            details["affectedVersionIds"] = [prior_id]
            from .projection.spimes import publication_number
            prior_number = publication_number(previous.get("versionNumber"))
            if prior_number is not None:
                details["affectedPublishedVersionNumbers"] = [prior_number]
            details.update(correction)
        else:
            kind = public_change_kind(previous, following, previous_images, following_images)
        visibility = "public" if kind else "private"
        kind = kind or "published_version_linked"
        if visibility == "public":
            if previous_images or following_images:
                details["verifiedMediaCapture"] = True
            details["previousSnapshotId"] = capture_snapshot(client, previous, images=previous_images)
            details["publishedSnapshotId"] = capture_snapshot(client, following, images=following_images)
        if approved_label:
            details["publicApprovalLabel"] = approved_label
        event = make_event(tenant_id=tenant, lineage_id=row["itemLineageId"], operation_id=str(uuid4()), at=at,
                           kind=kind, version_id=version_id or prior_id, source_kind="PublishedItem", source_id=row["id"],
                           provenance=current_provenance(), visibility=visibility,
                           versionProvenance=version_author, **details)
        command = {"TableName": self.published_table}
        if previous:
            names = {"#prev": "sourceItemId", "#at": "versionPublishedAt", "#tenant": "tenantId"}
            values = {":previous": prior_id}
            condition = "#prev = :previous"
            names["#body"] = "bodyMarkus"
            if previous.get("bodyMarkus") is None:
                condition += " AND (attribute_not_exists(#body) OR attribute_type(#body, :null))"
                values[":null"] = "NULL"
            else:
                condition += " AND #body = :body"
                values[":body"] = previous["bodyMarkus"]
            names["#ordinal"] = "versionNumber"
            if previous.get("versionNumber") is not None:
                condition += " AND #ordinal = :ordinal"
                values[":ordinal"] = previous["versionNumber"]
            else:
                condition += " AND attribute_not_exists(#ordinal)"
            previous_at = previous.get("versionPublishedAt")
            if previous_at:
                condition += " AND #at = :at"
                values[":at"] = previous_at
            else:
                condition += " AND attribute_not_exists(#at)"
            if previous.get("updatedAt"):
                names["#updated"] = "updatedAt"
                values[":updated"] = previous["updatedAt"]
                condition += " AND #updated = :updated"
            if tenant:
                condition += " AND #tenant = :tenant"
                values[":tenant"] = tenant
            else:
                condition += " AND attribute_not_exists(#tenant)"
            command.update(ConditionExpression=condition, ExpressionAttributeNames=names, ExpressionAttributeValues=_encode(values))
        else:
            command["ConditionExpression"] = "attribute_not_exists(id)"
        prepared = None
        if following is None:
            command["Key"] = _encode({"id": row["id"]})
            change = {"Delete": command}
        else:
            from datetime import datetime, timezone
            prepared = client._prepared_payload("PublishedItem", following)
            prepared.update({"__typename": "PublishedItem", "createdAt": (previous or {}).get("createdAt") or row.get("publishedAt") or at,
                             "updatedAt": datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")})
            # AppSync AWSJSON arguments are JSON strings on the wire and native values in the table.
            import json
            for key in ("bodyIr", "metadata", "layout", "editorial"):
                if isinstance(prepared.get(key), str):
                    prepared[key] = json.loads(prepared[key])
            command["Item"] = _encode(prepared)
            change = {"Put": command}
        receipt = publication_receipt(previous, prepared)
        self.dynamo.transact_write_items(TransactItems=[
            change, event_put(self.activity_table, event),
            {"Put": {"TableName": self.activity_table, "Item": {**receipt, "eventId": {"S": event["operationId"]}}}},
        ])
        return event["operationId"]

def correction_details(reason, evidence_url, evidence_label) -> dict | None:
    if all(value is None for value in (reason, evidence_url, evidence_label)):
        return None
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Supply a public correction statement.")
    if bool(evidence_url) != bool(evidence_label):
        raise ValueError("Provide both the public evidence label and its URL.")
    record = {"publicReason": reason.strip()}
    if evidence_url:
        from .projection.spimes import safe_link

        if not isinstance(evidence_label, str) or not evidence_label.strip() or not isinstance(evidence_url, str) or not safe_link(evidence_url):
            raise ValueError("A public evidence link needs a label and a public HTTPS or site path.")
        record["publicEvidence"] = [{"label": evidence_label.strip(), "url": evidence_url}]
    return record
