"""The DynamoDB stream consumer that keeps the search document current (PPY-388a28).

It reads the Item stream directly and the Reference stream through the word index's consumer (``change_feed_relay.relay_to``), so the Reference stream
gains no reader. Each record becomes at most one change to one entry; the changes of a batch are grouped by shard and written once per shard. A failed
shard reports every one of its records for a retry, and the writes are idempotent, so a retried batch is harmless.

On a shared stack the tables hold every tenant's rows, so each record goes to its own tenant's document (``document_prefix``): a Story by the row's
``tenantId``, a Reference by the tenant its corpus-prefixed feed key names (``<tenant>.knowledge-corpus-...#rated``). A record that names no tenant, or
names two, is logged and skipped; it is never written to another tenant's document. A dedicated stack has one document and keeps its keys.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Callable

from papyrus_knowledge_query.reference_words import deserialize_image, is_indexed

from ..content_item_lifecycle import is_story_item_type
from ..tenancy import TenantError, is_shared_stack, validate_tenant_id
from ..tenant_knowledge_keys import tenant_of_corpus_key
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


def record_tenant(kind: str, old: dict[str, Any] | None, new: dict[str, Any] | None) -> str | None:
    """The tenant whose document a shared stack's record belongs to, or None when the record cannot be shown to belong to exactly one tenant.

    A Story is its row's ``tenantId``. A Reference is the tenant its feed key names (the key of the image the change is about: the new one while it is in
    a feed, else the old one); a ``tenantId`` on the row that names a different tenant makes the record ambiguous, so it names none."""
    if kind == "stories":
        tenants = {row.get("tenantId") for row in (old, new) if row is not None}
        named = next(iter(tenants)) if len(tenants) == 1 else None
    else:
        source = new if new is not None and new.get("feedStateKey") else old
        named = tenant_of_corpus_key((source or {}).get("feedStateKey"))
        stamped = {row.get("tenantId") for row in (old, new) if row is not None and row.get("tenantId")}
        if stamped and stamped != {named}:
            named = None
    if not isinstance(named, str) or not named:
        return None
    try:
        return validate_tenant_id(named)
    except TenantError:
        return None


def stream_handler(event: dict[str, Any], context: Any = None, *, writer: SearchDocumentWriter | None = None, text_reader: Callable[[dict[str, Any]], str | None] | None = None,
                   tenant: str | None = None, previous_reader: Callable[[str], dict[str, Any] | None] | None = None) -> dict[str, list[dict[str, str]]]:
    """The Lambda entry. Returns ``{"batchItemFailures": [...]}`` naming the records of every shard that could not be written.

    ``writer`` is the site's document on a dedicated stack. On a shared stack it names no tenant, and each tenant's records are written through
    ``writer.for_tenant``; ``tenant`` (the dedicated stack's fixed tenant) is not used there."""
    writer = writer or SearchDocumentWriter.from_environment()
    shared = is_shared_stack()
    if not shared:
        tenant = tenant if tenant is not None else (os.environ.get("PAPYRUS_TENANT_ID") or "")
    writers: dict[str | None, SearchDocumentWriter] = {}

    def writer_of(owner: str | None) -> SearchDocumentWriter:
        if owner not in writers:
            writers[owner] = writer.for_tenant(owner) if owner is not None else writer
        return writers[owner]

    text_readers: dict[str | None, Callable[[dict[str, Any]], str | None]] = {}
    previous_readers: dict[str | None, Callable[[str], dict[str, Any] | None]] = {}
    changes: dict[tuple[str | None, str], list[dict[str, Any]]] = {}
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
            if kind == "stories" and not is_story_item_type(row.get("type")):
                continue
            owner: str | None = None
            if shared:
                owner = record_tenant(kind, old, new)
                if owner is None:
                    LOGGER.warning("search document: %s record %s names no single tenant on a shared stack; skipped", kind, sequence)
                    continue
            elif tenant and row.get("tenantId") and row["tenantId"] != tenant:
                continue
            if kind == "stories":
                change = _story_change(old, new, sequence)
            else:
                if owner not in text_readers:
                    text_readers[owner] = text_reader or _environment_text_reader(writer_of(owner))
                    previous_readers[owner] = previous_reader or _stored_entry(writer_of(owner))
                change = _reference_change(old, new, sequence, text_for=text_readers[owner], previous_for=previous_readers[owner])
            if change is not None:
                changes.setdefault((owner, kind), []).append(change)
        except Exception:   # noqa: BLE001 - a record that cannot be understood is reported alone
            LOGGER.exception("search document: record failed")
            if not sequence:
                raise
            unreadable.append({"itemIdentifier": str(sequence)})
    failures = {item["itemIdentifier"]: item for item in unreadable}
    failed_tenants: set[str | None] = set()
    for (owner, kind), group in changes.items():
        for sequences in writer_of(owner).apply(kind, group).values():
            failed_tenants.add(owner)
            failures.update({number: {"itemIdentifier": number} for number in sequences})
    if shared:
        for owner in {owner for owner, _ in changes} - failed_tenants:
            _mark_built(writer_of(owner))
    LOGGER.info("search document: %d records, %d changes, %d failed", len(event.get("Records") or []), sum(len(group) for group in changes.values()), len(failures))
    return {"batchItemFailures": list(failures.values())}


#: The shared-stack documents this container has seen marked as built, so the marker is asked for once per tenant, not once per batch.
_MARKED: set[tuple[str, str]] = set()


def _mark_built(writer: SearchDocumentWriter) -> None:
    """A shared stack's tenant document is built by its stream: the stream is wired before the stack holds any tenant's rows (docs/multi-tenancy.md), so
    every row passes through it and there is nothing earlier to rebuild. The first write to a tenant's document writes its marker, so search answers
    from it instead of saying it is not built. ``papyrus --tenant <id> system search-document rebuild --write`` rebuilds one tenant's document."""
    key = (writer.bucket, writer.prefix)
    if key in _MARKED:
        return
    if not writer.is_built():
        writer.write_built_marker({}, by="stream")
    _MARKED.add(key)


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
    """Reads a Reference's text with the function's own role: its site client (the operator lane) and its S3 client. The client is made on first use, for the
    writer's tenant on a shared stack (the tenant of the record, ``record_tenant``)."""
    held: list[Any] = []

    def read(reference: dict[str, Any]) -> str | None:
        from ..graphql_authoring import PapyrusGraphQLAuthoringClient
        from .reference_text import reference_text

        if not held:
            os.environ.setdefault("PAPYRUS_GRAPHQL_AUTH", "iam")
            held.append(PapyrusGraphQLAuthoringClient(endpoint=os.environ.get("PAPYRUS_GRAPHQL_ENDPOINT", ""), tenant_id=writer.tenant))
        return reference_text(held[0], writer.s3, writer.bucket, reference)
    return read
