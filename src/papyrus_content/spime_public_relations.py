"""Disclose a changed See also link only when both ends were published at the recorded change."""
from __future__ import annotations

from datetime import datetime, timezone

from .publishing import published_item_id_for
from .spime_events import event_time
from .spime_query import story_activity_page


def _published_when(client, db, table, lineage, at):
    live = client.get_record("PublishedItem", published_item_id_for(lineage))
    if live and (live.get("itemLineageId") != lineage or live.get("tenantId") != client.tenant_id):
        live = None
    # DynamoDB stream timestamps have second precision. A publication transition within that second is ambiguous.
    cutoff = at[:19]
    cursor = None
    first_later = None
    while True:
        page = story_activity_page(client.tenant_id, lineage, cursor=cursor, dynamodb=db, table_name=table)
        for event in page["items"]:
            if event.get("sourceKind") != "PublishedItem" or event.get("visibility") != "public":
                continue
            then = event_time(event["occurredAt"])[:19]
            if then == cutoff:
                return False
            if then < cutoff:
                return event["kind"] != "withdrawal"
            first_later = event
        cursor = page["cursor"]
        if not cursor:
            break
    if first_later:
        # A later first publication or republication from an empty reader row cannot establish earlier publication.
        return bool(first_later.get("previousPublishedVersionId"))
    baseline = (live or {}).get("versionPublishedAt") or (live or {}).get("publishedAt")
    return bool(baseline and event_time(baseline)[:19] < cutoff)


def capture_relation(record, *, db, table, client, rollout_at, refresh):
    from .spime_editorial_sources import capture, owns_story_lineage

    at = datetime.fromtimestamp(record["dynamodb"]["ApproximateCreationDateTime"], timezone.utc).isoformat()
    def public(before, after):
        if not rollout_at or event_time(at) < event_time(rollout_at):
            return False
        row = after or before
        if row.get("subjectKind") != "item" or row.get("predicate") != "see_also":
            return False
        if row.get("objectKind") == "reference":
            from .projection.site_relations import _reference_entry
            reference = client.get_record("Reference", row["objectId"])
            if (not reference or reference.get("tenantId") != client.tenant_id or reference.get("curationStatus") != "accepted"):
                return False
            cleared = reference.get("curationStatusUpdatedAt") or reference.get("updatedAt")
            from .public_text import WithheldReference
            try:
                card = _reference_entry(reference, "")
            except WithheldReference:
                return False   # its address carries identity: the link is not public, so it is not a public change
            return bool(cleared and event_time(cleared)[:19] < event_time(at)[:19] and card["url"] and card["title"]
                        and _published_when(client, db, table, row["subjectLineageId"], event_time(at)))
        if row.get("objectKind") != "item" or row["subjectLineageId"] == row["objectLineageId"]:
            return False
        return all(_published_when(client, db, table, lineage, event_time(at)) for lineage in (row["subjectLineageId"], row["objectLineageId"]))
    def rerender(lineage):
        live = client.get_record("PublishedItem", published_item_id_for(lineage))
        if live and live.get("itemLineageId") == lineage and live.get("tenantId") == client.tenant_id:
            refresh(live["sourceItemId"], False)
    capture(record, "SemanticRelation", tenant_id=client.tenant_id, thread_of=None, item_of=None, dynamo=db, activity_table=table,
            relation_is_public=public, refresh=rerender, trusted_at=at,
            owns_lineage=lambda lineage: owns_story_lineage(client, lineage))
