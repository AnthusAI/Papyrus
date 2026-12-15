"""Reading a batch of Stories in a few requests instead of several each (PPY-637778).

The assembler reads every Story that qualified since the list's last issue: its published copy, its versions and, for the duplicate check, the Reference it is based on. Each of those
was one request for each Story, one after another, so an issue of a busy week took longer than the 25 seconds the site's function is given. The records are the same; what changes is
how they are asked for. ``ReadAhead`` wraps the site's client: ``warm`` fetches the published copy, the version rows and the Reference links of a batch of lineages with the client's
batched reads (``get_many`` and ``index_many``: 25 keys to one request), and the unchanged readers (``read_candidate``, ``load_story``, ``story_groups``) then find each answer in hand.
Anything that was not warmed, and every other call, goes to the client as before, so a reader that is not told to warm still works, one request at a time.
"""
from __future__ import annotations

import copy
from typing import Any, Iterable, Iterator, Mapping, Sequence

VERSIONS, RELATIONS = "itemsByLineageAndVersion", "semanticRelationsBySubjectState"
PUBLISHED_MODEL = "PublishedItem"
BATCH = 25   # the client's own batch size (``graphql_authoring.ALIAS_BATCH_SIZE``)


class ReadAhead:
    """The client, with the records of warmed lineages answered from memory. It is for one run's reads: it never writes and never outlives the run."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self._published: dict[str, dict[str, Any] | None] = {}
        self._indexes: dict[tuple[str, str], list[dict[str, Any]]] = {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)

    def warm(self, lineages: Iterable[str], *, relations: bool = False) -> None:
        """Fetch the published copy and the versions of each lineage not yet in hand (and their Reference links when ``relations``), one request for each 25."""
        from papyrus_content.publishing import published_item_id_for

        wanted = [lineage for lineage in dict.fromkeys(lineages) if lineage]
        get_many, index_many = getattr(self._client, "get_many", None), getattr(self._client, "index_many", None)
        if get_many is not None:
            missing = [record_id for record_id in (published_item_id_for(lineage) for lineage in wanted) if record_id not in self._published]
            if missing:
                found = get_many(PUBLISHED_MODEL, missing)
                for record_id in missing:
                    self._published[record_id] = found.get(record_id)
        if index_many is not None:
            self._index(index_many, VERSIONS, wanted)
            if relations:
                self._index(index_many, RELATIONS, [relation_key(lineage) for lineage in wanted])

    def _index(self, index_many: Any, index: str, keys: Sequence[str]) -> None:
        missing = [key for key in keys if (index, key) not in self._indexes]
        if missing:
            for key, rows in index_many(index, missing).items():
                self._indexes[(index, key)] = rows

    def get_record(self, model_name: str, record_id: str) -> dict[str, Any] | None:
        if model_name == PUBLISHED_MODEL and record_id in self._published:
            return copy.deepcopy(self._published[record_id])
        return self._client.get_record(model_name, record_id)

    def list_by_index(self, index_name: str, key_value: str, **options: Any) -> list[dict[str, Any]]:
        if not options and (index_name, key_value) in self._indexes:
            return copy.deepcopy(self._indexes[(index_name, key_value)])
        return self._client.list_by_index(index_name, key_value, **options)


def relation_key(lineage: str) -> str:
    """The partition of a Story's current relations (``story_reporting.story_references`` reads it)."""
    return f"item#{lineage}#current"


def in_batches(rows: Iterable[Mapping[str, Any]], size: int = BATCH) -> Iterator[list[Mapping[str, Any]]]:
    """The rows in lists of ``size``, taking each from the source only when the batch before it has been used, so a reader that stops early reads no further."""
    batch: list[Mapping[str, Any]] = []
    for row in rows:
        batch.append(row)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch
