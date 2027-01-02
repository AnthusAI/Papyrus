"""How a knowledge review's changes are written, shared by the ``papyrus knowledge`` commands and the hosted ``papyrus_write`` tool.

This module imports nothing heavy: the hosted tool must not pull in ``knowledge_snapshot.commands`` (yaml, projection, the whole snapshot).
"""
from __future__ import annotations

from typing import Any

from ..records import apply_record_changes, build_record_change_from_current


def apply_knowledge_patches(client: Any, patches: list[dict]) -> dict[str, Any]:
    """Write review patches (``{modelName, expected}``) and say how many were applied and where the site says it came from.

    A signed-in person's token cannot write the graph directly (the model rules allow AWS credentials only), so on that lane the site's
    ``applyKnowledgeReview`` mutation checks and writes them, and an ``expectedUpdatedAt`` on a patch makes the site refuse it when the row has changed.
    With AWS credentials (``--auth iam``) they are written to the models."""
    from ..signed_in_concepts import apply_review_patches, on_signed_in_lane

    if on_signed_in_lane(client):
        return {**apply_review_patches(client, patches), "viaSite": True}
    apply_record_changes(client, [{"modelName": patch["modelName"], "expected": {key: value for key, value in patch["expected"].items() if key != "expectedUpdatedAt"},
                                   "current": None, "action": "update"} for patch in patches])
    return {"applied": len(patches), "origin": "", "viaSite": False}


def migration_changes(client: Any, records: list[dict], patches: list[dict]) -> list[dict]:
    """The changes a migration makes: its records against what is stored, and its partial updates."""
    return [
        build_record_change_from_current(record["modelName"], record["expected"], client.get_record(record["modelName"], record["expected"]["id"]))
        for record in records
    ] + [{"modelName": patch["modelName"], "expected": patch["expected"], "current": None, "action": "update"} for patch in patches]
