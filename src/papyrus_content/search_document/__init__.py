"""The per-site search document behind ``stories list``, ``stories search``, ``references list`` and ``references search`` (PPY-388a28).

Each site keeps one small, derived document in its storage bucket under ``search/v1/``: one entry for every Story (its head version) and for every
Reference that is in a feed, split into a fixed number of gzipped JSON shards. A stream consumer updates one entry whenever a Story or a Reference
changes, so a search never scans a table. The tools Lambda and the command line read the shards and keep them for a few seconds.

* ``entries``: the pure functions that turn a stored row into an entry.
* ``store``: the shard writer (conditional writes, a version guard) and the cached reader.
* ``stream``: the DynamoDB stream consumer.
* ``ranking`` and ``query``: scoring, filters, paging.
* ``backfill`` and ``cli``: ``papyrus system search-document rebuild``.

The document is derived data: deleting ``search/v1/`` and running the rebuild restores it. docs/search-document.md describes the format.
"""
from __future__ import annotations

from typing import Any

KINDS = ("stories", "references")
SHARDS = {"stories": 16, "references": 64}
PREFIX = "search/v1/"
BUCKET_ENV = "PAPYRUS_SEARCH_DOCUMENT_BUCKET"


def remove_from_search(kind: str, lineage_id: str, *, writer: Any = None, reader: Any = None) -> dict:
    """Take one Story or Reference out of the search document now. Returns ``{"removed": bool}``.

    With no writer available (the signed-in command line, whose storage rule is read-only) it returns ``{"removed": False, "pending": "stream"}``: the
    stream consumer removes the entry within seconds of the row's deletion. The reader's cached copy forgets it either way."""
    from .store import SearchDocumentWriter, reader_from_environment

    if reader is None:
        reader = reader_from_environment()
    if reader is not None:
        reader.forget(kind, lineage_id)
    if writer is None:
        writer = SearchDocumentWriter.available()
    if writer is None:
        return {"removed": False, "pending": "stream"}
    return {"removed": writer.remove(kind, lineage_id)}


def remove_story(client: Any, lineage_id: str) -> dict:
    """The hook a Story's deletion calls after its rows are gone (``search_document_hooks.story_removed``). ``client`` is the caller's site client; the
    removal does not need it."""
    return remove_from_search("stories", lineage_id)
