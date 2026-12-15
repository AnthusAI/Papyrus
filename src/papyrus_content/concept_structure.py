"""Merging a Concept into another and changing a Concept's kind: the plan, the change list and its write, on whatever client runs it.

Both move rows an editor's token cannot write (retiring a node, moving its links), so they run with the site's own rights: the command line with AWS credentials
(``--auth iam``), or the site's ``storyCommand`` function for a signed-in session, a person's or an agent working in that person's sign-in (the function checks the
editor; ``story_operations.py`` holds the two operations). One plan decides both, so a merge means the same whoever asked.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

MERGE_NEXT = "Rebuild the registry and snapshot, then run the wiki sync; the duplicate's page is left as it is."
STALE = "The Concept changed since you read it. Read it again and retry with the new revision."


class ConceptStructureError(ValueError):
    """A refusal in the site's own words (an unknown Concept, a merge the rules forbid, a stale revision)."""


def _counts(changes: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for change in changes:
        label = f"{change['modelName']} {change['action']}"
        counts[label] = counts.get(label, 0) + 1
    return counts


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def merge_concepts(client: Any, duplicate: str, into: str, expected_revision: str, *, dry_run: bool, actor_kind: str = "human") -> dict[str, Any]:
    from . import request_meter
    from .knowledge_snapshot.actors import Actor
    from .knowledge_snapshot.entity_merge import merge_plan
    from .knowledge_snapshot.entity_review import EntityReviewError, find_node
    from .knowledge_snapshot.loaders import relations_of_nodes
    from .knowledge_snapshot.review_writes import migration_changes
    from .records import apply_record_changes

    with request_meter.sweep("knowledge-concept-merge"):   # the alias check reads every Concept of the kind
        rows = client.list_records("SemanticNode")
    try:
        first, survivor = find_node(rows, duplicate), find_node(rows, into)
        if first.get("updatedAt") != expected_revision:
            raise ConceptStructureError(STALE)
        records, patches = merge_plan(first, survivor, rows, relations_of_nodes(client, [first, survivor]), actor=Actor(actor_kind, None, _now()[:10]), now=_now())
    except EntityReviewError as error:
        raise ConceptStructureError(str(error)) from None
    changes = migration_changes(client, records, patches)
    if not dry_run:
        apply_record_changes(client, changes)
    return {"duplicate": first["nodeKey"], "into": survivor["nodeKey"], "changes": _counts(changes), "dryRun": bool(dry_run), "next": MERGE_NEXT}


def change_concept_kind(client: Any, key: str, kind: str, *, dry_run: bool, actor_kind: str = "human") -> dict[str, Any]:
    from .knowledge_snapshot.actors import Actor
    from .knowledge_snapshot.entity_retype import retype_plan
    from .knowledge_snapshot.entity_review import EntityReviewError, find_node
    from .knowledge_snapshot.loaders import relations_of_nodes
    from .knowledge_snapshot.review_writes import migration_changes
    from .records import apply_record_changes

    rows = client.list_records("SemanticNode")
    try:
        node = find_node(rows, key)
        records, patches, new_key = retype_plan(node, kind, rows, relations_of_nodes(client, [node]), actor=Actor(actor_kind, None, _now()[:10]), now=_now())
    except EntityReviewError as error:
        raise ConceptStructureError(str(error)) from None
    changes = migration_changes(client, records, patches)
    if not dry_run:
        apply_record_changes(client, changes)
    return {"concept": node["nodeKey"], "newKey": new_key, "kind": kind, "changes": _counts(changes), "dryRun": bool(dry_run)}
