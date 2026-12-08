"""The DynamoDB stream consumer that keeps the search document current (PPY-388a28).

It reads the Item stream directly and the Reference stream through the word index's consumer (``change_feed_relay.relay_to``), so the Reference stream
gains no reader. Each record becomes at most one change to one entry; the changes of a batch are grouped by shard and written once per shard. A failed
shard reports every one of its records for a retry, and the writes are idempotent, so a retried batch is harmless.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Callable

from papyrus_knowledge_query.reference_words import deserialize_image, is_indexed

from ..content_item_lifecycle import is_story_item_type
from .entries import needs_text, reference_entry, shard_of, story_entry
from .store import SearchDocumentWriter

LOGGER = logging.getLogger(__name__)
LOGGER.setLevel(logging.INFO)


def _kind_of(record: dict[str, Any]) -> str | None:
    """The table a record came from, by its stream ARN: ``...:table/Item-<api>-<env>/stream/...``. ``ItemLink`` or ``ReferenceAttachment`` are other tables."""
    found = re.search(r"table/(Item|Reference)-", str(record.get("eventSourceARN") or ""))
    return {"Item": "stories", "Reference": "references"}[found.group(1)] if found else None


def _removal(row: dict[str, Any], sequence: str | None) -> dict[str, Any]:
    return {"lineageId": row["lineageId"], "entry": None, "rowId": row.get("id"), "removeIfRowId": row.get("id"), "sequence": sequence}


def _upsert(entry: dict[str, Any], sequence: str | None) -> dict[str, Any]:
    return {"lineageId": entry["lineageId"], "entry": entry, "rowId": entry["id"], "versionNumber": entry["versionNumber"], "updatedAt": entry["updatedAt"],
            "removeIfRowId": None, "sequence": sequence}


def _story_change(old: dict[str, Any] | None, new: dict[str, Any] | None, sequence: str | None) -> dict[str, Any] | None:
    if new is not None and new.get("headStageKey"):
        entry = story_entry(new)
        return _upsert(entry, sequence) if entry else None
    # The row lost its head key (a newer version took over, or the Story was withdrawn) or was deleted: the entry goes only while it still names this row.
    if old is not None and old.get("headStageKey") and old.get("lineageId"):
        return _removal(old, sequence)
    return None


def _reference_change(old: dict[str, Any] | None, new: dict[str, Any] | None, sequence: str | None, *, text_for: Callable[[dict[str, Any]], str | None],
                      previous_for: Callable[[str], dict[str, Any] | None]) -> dict[str, Any] | None:
    if new is not None and is_indexed(new):
        read = needs_text(old, new)
        text = text_for(new) if read else None
        entry = reference_entry(new, text=text, previous=None if read else previous_for(new["lineageId"]), text_read=read)
        return _upsert(entry, sequence) if entry else None
    if old is not None and is_indexed(old):
        return _removal(old, sequence)
    return None


def stream_handler(event: dict[str, Any], context: Any = None, *, writer: SearchDocumentWriter | None = None, text_reader: Callable[[dict[str, Any]], str | None] | None = None,
                   tenant: str | None = None, previous_reader: Callable[[str], dict[str, Any] | None] | None = None) -> dict[str, list[dict[str, str]]]:
    """The Lambda entry. Returns ``{"batchItemFailures": [...]}`` naming the records of every shard that could not be written."""
    writer = writer or SearchDocumentWriter.from_environment()
    tenant = tenant if tenant is not None else (os.environ.get("PAPYRUS_TENANT_ID") or "")
    text_reader = text_reader or _environment_text_reader(writer)
    previous_reader = previous_reader or _stored_entry(writer)
    changes: dict[str, list[dict[str, Any]]] = {"stories": [], "references": []}
    unreadable: list[dict[str, str]] = []
    for record in event.get("Records") or []:
        sequence = (record.get("dynamodb") or {}).get("SequenceNumber")
        try:
            kind = _kind_of(record)
            if kind is None:
                continue
            images = record.get("dynamodb") or {}
            old, new = deserialize_image(images.get("OldImage")), deserialize_image(images.get("NewImage"))
            row = new or old or {}
            if tenant and row.get("tenantId") and row["tenantId"] != tenant:
                continue
            if kind == "stories" and not is_story_item_type(row.get("type")):
                continue
            change = (_story_change(old, new, sequence) if kind == "stories"
                      else _reference_change(old, new, sequence, text_for=text_reader, previous_for=previous_reader))
            if change is not None:
                changes[kind].append(change)
        except Exception:   # noqa: BLE001 - a record that cannot be understood is reported alone
            LOGGER.exception("search document: record failed")
            if not sequence:
                raise
            unreadable.append({"itemIdentifier": str(sequence)})
    failures = {item["itemIdentifier"]: item for item in unreadable}
    for kind, group in changes.items():
        if group:
            for sequences in writer.apply(kind, group).values():
                failures.update({number: {"itemIdentifier": number} for number in sequences})
    LOGGER.info("search document: %d records, %d changes, %d failed", len(event.get("Records") or []), sum(len(group) for group in changes.values()), len(failures))
    return {"batchItemFailures": list(failures.values())}


def _stored_entry(writer: SearchDocumentWriter) -> Callable[[str], dict[str, Any] | None]:
    """The entry a Reference has now, for a change that leaves its text alone. Each shard is read once per batch."""
    shards: dict[int, dict[str, dict]] = {}

    def previous(lineage_id: str) -> dict[str, Any] | None:
        shard = shard_of("references", lineage_id)
        if shard not in shards:
            shards[shard] = writer.stored("references", shard)
        return shards[shard].get(lineage_id)
    return previous


def _environment_text_reader(writer: SearchDocumentWriter) -> Callable[[dict[str, Any]], str | None]:
    """Reads a Reference's text with the function's own role: its site client (the operator lane) and its S3 client. The client is made on first use."""
    held: list[Any] = []

    def read(reference: dict[str, Any]) -> str | None:
        from ..graphql_authoring import PapyrusGraphQLAuthoringClient
        from .reference_text import reference_text

        if not held:
            os.environ.setdefault("PAPYRUS_GRAPHQL_AUTH", "iam")
            held.append(PapyrusGraphQLAuthoringClient(endpoint=os.environ.get("PAPYRUS_GRAPHQL_ENDPOINT", "")))
        return reference_text(held[0], writer.s3, writer.bucket, reference)
    return read
