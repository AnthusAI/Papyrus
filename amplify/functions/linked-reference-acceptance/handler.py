"""Accepts a pending Reference the moment someone links it to a Story, a concept or another Reference: a DynamoDB stream consumer on the SemanticRelation table.

All the logic is ``papyrus_content.linked_reference_acceptance``; this file decodes the stream records and builds the site's authoring client with the function's
own role. A batch whose handling fails reports every record as failed, so Lambda retries it; the work is idempotent (an accepted Reference is left alone).
"""
from __future__ import annotations

import json
import os
from typing import Any

from papyrus_content.linked_reference_acceptance import handle_relation_changes
from papyrus_content.localize.dispatch import decode_image


def events_from_stream(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"event": record["eventName"], "old": decode_image(record["dynamodb"].get("OldImage")), "new": decode_image(record["dynamodb"].get("NewImage"))}
            for record in records if record.get("eventName") in ("INSERT", "MODIFY")]


def handler(event: dict[str, Any], context: Any = None, *, client=None) -> dict[str, Any]:
    from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient

    events = events_from_stream(event.get("Records", []))
    if not events:
        return {"batchItemFailures": []}
    os.environ.setdefault("PAPYRUS_GRAPHQL_AUTH", "iam")
    try:
        totals = handle_relation_changes(events, client or PapyrusGraphQLAuthoringClient(endpoint=os.environ.get("PAPYRUS_GRAPHQL_ENDPOINT")))
    except Exception as error:
        print(json.dumps({"event": "papyrus_linked_reference_acceptance_failed", "error": f"{type(error).__name__}: {error}"[:500]}))
        return {"batchItemFailures": [{"itemIdentifier": record["dynamodb"]["SequenceNumber"]} for record in event["Records"]]}
    if totals["accepted"]:
        print(json.dumps({"event": "papyrus_linked_reference_acceptance", **{key: value for key, value in totals.items() if key != "references"},
                          "referenceIds": [row["referenceId"] for row in totals["references"]]}))
    return {"batchItemFailures": []}
