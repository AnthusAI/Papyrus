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
    from .concept_candidates import find_current_node, nodes_named
    from .knowledge_snapshot.actors import Actor
    from .knowledge_snapshot.entity_merge import merge_plan, merged_aliases
    from .knowledge_snapshot.entity_review import EntityReviewError
    from .knowledge_snapshot.loaders import relations_of_nodes
    from .knowledge_snapshot.review_writes import migration_changes
    from .records import apply_record_changes

    try:
        first, survivor = find_current_node(client, duplicate), find_current_node(client, into)
        if first.get("updatedAt") != expected_revision:
            raise ConceptStructureError(STALE)
        # The name check compares the names the survivor would hold with the Concepts that answer to them: found by name through the label index.
        clashing = nodes_named(client, merged_aliases(first, survivor), languages=[first.get("language"), survivor.get("language")])
        records, patches = merge_plan(first, survivor, clashing, relations_of_nodes(client, [first, survivor]), actor=Actor(actor_kind, None, _now()[:10]), now=_now())
    except EntityReviewError as error:
        raise ConceptStructureError(str(error)) from None
    changes = migration_changes(client, records, patches)
    if not dry_run:
        apply_record_changes(client, changes)
    return {"duplicate": first["nodeKey"], "into": survivor["nodeKey"], "changes": _counts(changes), "dryRun": bool(dry_run), "next": MERGE_NEXT}


def change_concept_kind(client: Any, key: str, kind: str, *, dry_run: bool, actor_kind: str = "human") -> dict[str, Any]:
    from .knowledge_snapshot.actors import Actor
    from .knowledge_snapshot.entity_retype import retype_plan
    from .concept_candidates import find_current_node
    from .knowledge_snapshot.entity_review import EntityReviewError
    from .knowledge_snapshot.keys import entity_key, kind_key
    from .knowledge_snapshot.loaders import relations_of_nodes
    from .knowledge_snapshot.review_writes import migration_changes
    from .records import apply_record_changes

    try:
        node = find_current_node(client, key)
        # The only clash a new kind can make is the node key it would take: one query on the node-key index.
        new_key = entity_key(kind_key(kind), " ".join(str(node.get("displayName") or "").split()))
        holders = client.list_by_index("semanticNodesByNodeKey", new_key) if new_key else []
        records, patches, new_key = retype_plan(node, kind, holders, relations_of_nodes(client, [node]), actor=Actor(actor_kind, None, _now()[:10]), now=_now())
    except EntityReviewError as error:
        raise ConceptStructureError(str(error)) from None
    changes = migration_changes(client, records, patches)
    if not dry_run:
        apply_record_changes(client, changes)
    return {"concept": node["nodeKey"], "newKey": new_key, "kind": kind, "changes": _counts(changes), "dryRun": bool(dry_run)}
