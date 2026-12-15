"""The consumer of the concept table's change stream: the one writer of the primary-language label rows.

Every change of a ``SemanticNode`` reaches ``handle_changes``, whoever made it (the console, a command, the knowledge run, a merge). The rows are brought to
what the node's text says (``primary.sync_node``) only when the text, the key, the language or the version state actually changed, so the writes the
consumer itself makes (the language, the label rows) never start another round of work, and a concept nobody renamed costs nothing.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from .. import concept_match_keys as match_keys
from ..localize.dispatch import decode_image
from .keys import CONCEPT, entity_key
from .primary import PRIMARY, lineage_of, sync_node
from .settings import site_primary_language  # noqa: F401 (the consumer's own name for it)
from .store import LabelStore

WATCHED = ("displayName", "aliases", "description", "nodeKey", "language", "versionState")
#: What the match keys (``concept_match_keys``) are made from: the names, the kind, and whether the Concept is accepted.
MATCH_WATCHED = ("displayName", "aliases", "nodeKind", "status", "versionState")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _current(row: dict[str, Any] | None) -> bool:
    return row is not None and row.get("versionState", "current") == "current"


def changed(old: dict[str, Any] | None, new: dict[str, Any]) -> bool:
    return old is None or any(old.get(name) != new.get(name) for name in WATCHED)


def match_changed(old: dict[str, Any] | None, new: dict[str, Any]) -> bool:
    return old is None or any(old.get(name) != new.get(name) for name in MATCH_WATCHED)


def handle_changes(events: list[dict[str, Any]], client: Any, *, now: str | None = None) -> dict[str, int]:
    """``events`` are ``{"event": INSERT|MODIFY|REMOVE, "old": row|None, "new": row|None}``. Counts of the label rows written."""
    totals = {"nodes": 0, "created": 0, "updated": 0, "deleted": 0, "language": 0, "stale": 0, "matchKeysCreated": 0, "matchKeysDeleted": 0}
    stamp = now or _now()
    primary = None
    for event in events:
        old, new = event.get("old"), event.get("new")
        if event.get("event") == "REMOVE":
            if old is not None:
                store = LabelStore(client)
                for row in store.of_entity(entity_key(CONCEPT, lineage_of(old))):
                    if row.get("origin") == PRIMARY:
                        store.delete(row["id"])
                        totals["deleted"] += 1
                if _current(old):
                    totals["matchKeysDeleted"] += match_keys.remove_node(client, old)
            continue
        if not _current(new):
            continue
        if match_changed(old, new):
            for name, value in match_keys.sync_node(client, new, now=stamp).items():
                totals["matchKeys" + name.capitalize()] += value
        if not changed(old, new):
            continue
        primary = primary or site_primary_language(client)
        counts = sync_node(client, new, primary_language=primary, now=stamp)
        totals["nodes"] += 1
        for name, value in counts.items():
            totals[name] += value
    return totals


def events_from_stream(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"event": record["eventName"], "old": decode_image(record["dynamodb"].get("OldImage")), "new": decode_image(record["dynamodb"].get("NewImage"))}
            for record in records if record.get("eventName") in ("INSERT", "MODIFY", "REMOVE")]
