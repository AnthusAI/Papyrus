"""Capture committed Story versions and direct editorial changes from the Item stream."""
from datetime import datetime, timezone

from botocore.exceptions import ClientError

from .content_item_lifecycle import is_story_item_type
from .item_change_feed import _last_move
from .spime_events import event_put, make_event


def capture_item_activity(record, old, new, *, tenant_id, table, db):
    if record["eventName"] == "REMOVE" and old and is_story_item_type(old.get("type")):
        from .spime_ownership import remember_deleted_version
        remember_deleted_version(db, table, tenant_id, old)
        return
    if new and new.get("type") == "sub-task" and new.get("tenantId") == tenant_id:
        if record["eventName"] == "INSERT":
            capture_checklist_activity(new, tenant_id, table, db)
        return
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
        put_once(db, table, event)


def put_once(db, table, event):
    try:
        db.put_item(**event_put(table, event)["Put"])
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise


def capture_checklist_activity(row, tenant, table, db):
    from .story_checklist import SUMMARY_KEY, _metadata_of

    checklist = _metadata_of(row).get(SUMMARY_KEY) or {}
    entry = checklist.get("entry") or {}
    notes = checklist.get("notes") or []
    is_note = checklist.get("change") == "note" and bool(notes)
    change = notes[-1] if is_note else entry
    if not row.get("parentLineageId") or not checklist.get("stepKey") or change.get("actorKind") not in ("person", "agent"):
        return
    event = make_event(tenant_id=tenant, lineage_id=row["parentLineageId"], at=row["versionCreatedAt"],
                       operation_id=row.get("operationId") or f"checklist:{row['id']}", source_kind="Item", source_id=row["id"],
                       kind="checklist_note" if is_note else "checklist_changed", provenance=row.get("provenance"),
                       after={"step": checklist["stepKey"], **change})
    put_once(db, table, event)
