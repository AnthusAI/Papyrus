"""Capture committed Story versions and direct editorial changes from the Item stream."""
from datetime import datetime, timezone

from botocore.exceptions import ClientError

from .content_item_lifecycle import is_story_item_type
from .item_change_feed import _last_move
from .spime_events import event_put, make_event


def capture_item_activity(record, old, new, *, tenant_id, table, db):
    if not new or not is_story_item_type(new.get("type")) or new.get("tenantId") != tenant_id:
        return
    identifier = new["id"]
    lineage = new.get("lineageId") or identifier
    if old and (old.get("tenantId") != tenant_id or (old.get("lineageId") or old["id"]) != lineage):
        raise ValueError("The Story changed tenant or lineage.")
    stream = record["dynamodb"]
    inserted = record["eventName"] == "INSERT"
    fresh_id = new.get("operationId") if new.get("operationId") != (old or {}).get("operationId") else None
    provenance = new.get("provenance") if fresh_id else None
    changes = []
    if inserted:
        # Protected draft saves already committed this event atomically with the Item under this exact key.
        changes.append(("revision_saved", new.get("versionCreatedAt"), fresh_id, provenance, {}))
    elif old:
        names = {"stars": "starRating", "actor": "starRatedBy", "at": "starRatedAt"}
        before = {name: old.get(key) for name, key in names.items()}
        after = {name: new.get(key) for name, key in names.items()}
        atomic_rating = new.get("starRevision") != old.get("starRevision") and str(new.get("starRevision")).startswith("rating:")
        if before != after and not atomic_rating:
            changes.append(("rating", None, None, provenance, {"before": before, "after": after}))
        if old.get("stage") != new.get("stage") and new.get("stage"):
            move = _last_move(new) or {}
            if move == _last_move(old):
                move = {}
            changes.append(("stage_changed", move.get("at"), move.get("operationId"), move.get("provenance"),
                            {"before": {"stage": old.get("stage")}, "after": {"stage": new["stage"]}}))
        display_fields = ("headline", "title", "deck", "byline", "section", "slug", "shortSlug")
        edited = [key for key in display_fields if old.get(key) != new.get(key)]
        if edited:
            changes.append(("metadata_changed", None, None, provenance, {"before": {key: old.get(key) for key in edited},
                                                              "after": {key: new.get(key) for key in edited}}))
    for kind, at, operation, actor, details in changes:
        at = at or datetime.fromtimestamp(float(stream["ApproximateCreationDateTime"]), timezone.utc).isoformat()
        event = make_event(tenant_id=tenant_id, lineage_id=lineage, kind=kind, at=at, version_id=identifier,
                           operation_id=operation or f"{record['eventID']}:{kind}", source_kind="Item", source_id=identifier,
                           provenance=actor, **details)
        try:
            db.put_item(**event_put(table, event)["Put"])
        except ClientError as error:
            if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
