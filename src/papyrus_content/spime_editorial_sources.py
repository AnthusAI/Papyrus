"""Project committed newsroom sources into a story's private timeline, independent of agent subscriptions."""
from __future__ import annotations

import datetime as dt
import json

from botocore.exceptions import ClientError

from .localize.dispatch import decode_image
from .spime_events import event_put, make_event


def _object(value):
    return json.loads(value) if isinstance(value, str) else value or {}


def owns_story_lineage(client, lineage):
    """A tenantless adjunct must point to an Item in this publication. This query is keyed by lineage."""
    return any(row.get("tenantId") == client.tenant_id and row.get("lineageId") == lineage
               for row in client.iterate_newest_first("itemsByLineageAndVersion", lineage, page_size=10))


def _changes(table, old, new, thread_of, item_of, tenant_id):
    row = new or old
    if table == "Message":
        if old or not new or not row.get("threadId"):
            return
        thread = thread_of(row["threadId"])
        if (not thread or thread.get("tenantId") not in (None, tenant_id) or thread.get("primaryAnchorKind") != "item"
                or thread.get("threadKind") not in {"story_reporting", "story_conversation"} or not thread.get("primaryAnchorLineageId")):
            return
        if tenant_id and not thread.get("tenantId"):
            anchor = item_of(thread["primaryAnchorId"]) if thread.get("primaryAnchorId") else None
            if not anchor or anchor.get("tenantId") != tenant_id or anchor.get("lineageId") != thread["primaryAnchorLineageId"]:
                return
        kind = "operator_note" if row.get("authorKind") == "operator" else "story_note"
        actor = {"actorKind": "person", "actorSub": row["authorSub"]} if row.get("authorKind") == "staff" and row.get("authorSub") else None
        yield thread["primaryAnchorLineageId"], kind, {"provenance": actor, "messageKind": row.get("messageKind")}
    elif table == "ModelAttachment":
        if (new and row.get("ownerKind") == "item" and row.get("role") == "agent_note"
                and new.get("status") in {"active", "ready"} and old.get("status") not in {"active", "ready"}):
            owner = item_of(row["ownerId"])
            if owner and owner.get("tenantId") == tenant_id and owner.get("lineageId"):
                yield owner["lineageId"], "agent_note", {"version_id": owner["id"], "attachmentSha256": row.get("sha256")}
    elif table == "ReviewRequest":
        subject = _object(row.get("subject"))
        if not old and new and subject.get("type") == "story" and row.get("state") == "open":
            yield subject["id"], "review_requested", {"mode": row.get("mode")}
        if not new or subject.get("type") != "story" or new.get("state") != "answered" or old.get("state") == "answered":
            return
        answer = _object(row.get("answer"))
        # The review's recorded decision is evidence. A free-form "by" label does not establish public human approval.
        yield subject["id"], "review_answered", {"decision": answer.get("decision"), "decisionBy": answer.get("by")}
    elif table == "SemanticRelation":
        before, after = old.get("relationState"), new.get("relationState")
        if before == after or "current" not in (before, after):
            return
        lineages = dict.fromkeys(row[f"{side}LineageId"] for side in ("subject", "object") if row.get(f"{side}Kind") == "item")
        for lineage in lineages:
            yield lineage, "relation_changed", {"predicate": row["predicate"], "before": before, "after": after}

    elif table in {"ItemTag", "MediaAsset"}:
        fields = ("tagId", "tagSlug") if table == "ItemTag" else (
            "role", "type", "storagePath", "externalUrl", "alt", "caption", "credit", "sortKey", "metadata",
            "width", "height", "aspectRatio", "focalX", "focalY", "minHeight", "preferredHeight", "maxHeight", "crop", "wrapsText")
        before, after = ({key: source[key] for key in fields if key in source} for source in (old, new))
        if before == after:
            return
        owner = item_of(row["itemId"])
        if owner and owner.get("tenantId") != tenant_id:
            return
        kind = "tag_changed" if table == "ItemTag" else "image_changed"
        yield (owner or {}).get("lineageId"), kind, {"version_id": row["itemId"], "before": before, "after": after}


def capture(record, table, *, tenant_id, thread_of, item_of, dynamo, activity_table,
            relation_is_public=None, refresh=None, trusted_at=None, owns_lineage=None):
    """A redelivery has exactly the same key. An interrupted symmetric link can finish its second story on retry."""
    image = record["dynamodb"]
    old, new = decode_image(image.get("OldImage")) or {}, decode_image(image.get("NewImage")) or {}
    row = new or old
    if not row or any(image.get("tenantId") not in (None, tenant_id) for image in (old, new)):
        return
    # The Message stream can carry NEW_IMAGE only. A MODIFY on it is never a second posting of a note.
    if table == "Message" and record["eventName"] != "INSERT":
        return
    public = None
    for lineage, kind, details in _changes(table, old, new, thread_of, item_of, tenant_id):
        if table in {"ReviewRequest", "SemanticRelation"} and tenant_id and not row.get("tenantId"):
            if owns_lineage is None or not owns_lineage(lineage):
                continue
        at = _object(row.get("answer")).get("at") if table == "ReviewRequest" else None
        at = trusted_at or at or (new.get("updatedAt") if old else new.get("createdAt"))
        if not at:
            at = dt.datetime.fromtimestamp(image["ApproximateCreationDateTime"], dt.timezone.utc).isoformat()
        fresh_operation = new.get("operationId") if new.get("operationId") != old.get("operationId") else None
        actor = details.pop("provenance", None) or (new.get("provenance") if fresh_operation else None)
        if public is None:
            public = bool(relation_is_public and relation_is_public(old, new))
        if public and table == "SemanticRelation":
            details.update(publicLinkBefore=old.get("relationState") == "current", publicLinkAfter=new.get("relationState") == "current")
        if public and actor:
            details["declaredProvenance"], actor = actor, None
        event_fields = dict(tenant_id=tenant_id, at=at, kind="public_metadata_changed" if public else kind,
                           operation_id=record["eventID"] if public else fresh_operation or record["eventID"], source_kind=table, source_id=row["id"],
                           provenance=actor, visibility="public" if public else "private", **details)
        if lineage is None:
            from .spime_ownership import pending_owner
            pending_owner(dynamo, activity_table, event_fields)
            continue
        event = make_event(lineage_id=lineage, **event_fields)
        try:
            dynamo.put_item(**event_put(activity_table, event)["Put"])
        except ClientError as error:
            if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
        if public:
            refresh(lineage)
