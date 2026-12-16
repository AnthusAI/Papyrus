"""Reading a batch of Stories in a few requests instead of several each (PPY-637778).

The assembler reads every Story that qualified since the list's last issue: its published copy, its versions and, for the duplicate check, the Reference it is based on. Each of those
was one request for each Story, one after another, so an issue of a busy week took longer than the 25 seconds the site's function is given. The records are the same; what changes is
how they are asked for. ``ReadAhead`` wraps the site's client: ``warm`` fetches the published copy, the version rows and the Reference links of a batch of lineages with the client's
batched reads (``get_many`` and ``index_many``: 25 keys to one request), and the unchanged readers (``read_candidate``, ``load_story``, ``story_groups``) then find each answer in hand.
Anything that was not warmed, and every other call, goes to the client as before, so a reader that is not told to warm still works, one request at a time.
"""
from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Iterable, Iterator, Mapping, Sequence

VERSIONS, RELATIONS = "itemsByLineageAndVersion", "semanticRelationsBySubjectState"
OBJECT_RELATIONS = "semanticRelationsByObjectState"
PUBLISHED_MODEL = "PublishedItem"
WORKERS = 8   # requests at a time (the site's data API answers each in about a second, so a week's reads are a few seconds)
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
        """Fetch the published copy and the versions of each lineage not yet in hand (and their Reference links when ``relations``), one request for each 25. The requests of one call
        are made side by side (``WORKERS`` at a time; each thread has its own connection), so a week of Stories is read in about the time of the slowest request, not the sum."""
        from papyrus_content.publishing import published_item_id_for

        wanted = [lineage for lineage in dict.fromkeys(lineages) if lineage]
        get_many, index_many = getattr(self._client, "get_many", None), getattr(self._client, "index_many", None)
        tasks: list[tuple[Any, Any, Any]] = []   # (where the answer goes, the reader, its keys)
        if get_many is not None:
            missing = [record_id for record_id in (published_item_id_for(lineage) for lineage in wanted) if record_id not in self._published]
            tasks += [(("published", None), lambda keys: get_many(PUBLISHED_MODEL, keys), keys) for keys in _chunks(missing)]
        if index_many is not None:
            for index, keys in ((VERSIONS, wanted), *(((RELATIONS, [relation_key(lineage) for lineage in wanted]),) if relations else ())):
                missing = [key for key in keys if (index, key) not in self._indexes]
                tasks += [(("index", index), lambda part, index=index: index_many(index, part), part) for part in _chunks(missing)]
        if not tasks:
            return
        with ThreadPoolExecutor(max_workers=min(WORKERS, len(tasks))) as pool:
            answers = list(pool.map(lambda task: task[1](task[2]), tasks))
        for (kind, task), answer in zip(((where, keys) for where, _, keys in tasks), answers):
            if kind[0] == "published":
                for record_id in task:
                    self._published[record_id] = answer.get(record_id)
            else:
                for key, rows in answer.items():
                    self._indexes[(kind[1], key)] = rows

    def warm_index(self, index_name: str, keys: Iterable[str]) -> None:
        """Fetch the rows of each partition of ``index_name`` not yet in hand, 25 partitions to one request. A read of one of them (``list_by_index``) is then answered from memory."""
        index_many = getattr(self._client, "index_many", None)
        missing = [key for key in dict.fromkeys(keys) if key and (index_name, key) not in self._indexes]
        if index_many is None or not missing:
            return
        parts = list(_chunks(missing))
        with ThreadPoolExecutor(max_workers=min(WORKERS, len(parts))) as pool:
            for answer in pool.map(lambda part: index_many(index_name, part), parts):
                for key, rows in answer.items():
                    self._indexes[(index_name, key)] = rows

    def get_record(self, model_name: str, record_id: str) -> dict[str, Any] | None:
        if model_name == PUBLISHED_MODEL and record_id in self._published:
            return _fresh(self._published[record_id])
        return self._client.get_record(model_name, record_id)

    def list_by_index(self, index_name: str, key_value: str, **options: Any) -> list[dict[str, Any]]:
        if (index_name, key_value) in self._indexes:
            rows = self._indexes[(index_name, key_value)]
            if not options:
                return [_fresh(row) for row in rows]
            if list(options) == ["sort_eq"] and options["sort_eq"] is not None:   # the partition is in hand: its rows with that sort value
                sort_key = _sort_key_of(index_name)
                if sort_key:
                    return [_fresh(row) for row in rows if row.get(sort_key) == options["sort_eq"]]
        return self._client.list_by_index(index_name, key_value, **options)

    def list_semantic_relations_by_object_state(self, object_state_key: str) -> list[dict[str, Any]]:
        return self.list_by_index(OBJECT_RELATIONS, object_state_key)


def _fresh(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """A copy a reader may change without changing what is held: a record's fields are strings and numbers, with the few that are lists or objects copied too (a deep copy of every row each
    time a Story is read took a week's run seconds)."""
    if row is None:
        return None
    return {name: (copy.deepcopy(value) if isinstance(value, (list, dict)) else value) for name, value in row.items()}


def _sort_key_of(index_name: str) -> str:
    from papyrus_content.graphql_authoring import INDEX_DEFINITIONS

    return str(INDEX_DEFINITIONS.get(index_name, {}).get("sortKey") or "")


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


def _chunks(keys: Sequence[str], size: int = BATCH) -> Iterator[list[str]]:
    for offset in range(0, len(keys), size):
        yield list(keys[offset:offset + size])
