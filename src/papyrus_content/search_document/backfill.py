"""Build the search document from the rows that exist (``papyrus system search-document rebuild``, PPY-388a28).

Stories are read through the head stage index, one partition per stage (``itemsByHeadStage``) and then by id in batches; References through the curation
status index of each corpus (``referencesByCurationStatusKey``), the same reads the other backfills make. Nothing scans a table. Entries go through the
writer's version guard, so a rebuild that overlaps the stream never replaces a newer entry. The built marker is written last. Running it again writes
nothing, because an entry that is already right is not rewritten. ``dry_run`` reads the document and reports what it would write.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Callable, Iterable

from ..content_item_lifecycle import is_story_item_type
from . import KINDS
from .entries import reference_entry, shard_of, story_entry
from .query import STORY_STAGES

REFERENCE_STATUSES = ("pending", "accepted", "rejected")   # an archived Reference is in no feed and has no entry


def _story_changes(client: Any, progress: Callable[[str], None]) -> Iterable[dict[str, Any]]:
    for stage in STORY_STAGES:
        heads = client.list_by_index("itemsByHeadStage", stage)
        rows = client.get_records_by_id("Item", [row["id"] for row in heads if row.get("id")])
        progress(f"stories\t{stage}\t{len(rows)}")
        for row in rows.values():
            row = {**row, "headStageKey": row.get("headStageKey") or stage}   # it was found through the head index
            if is_story_item_type(row.get("type")) and (entry := story_entry(row)):
                yield {"lineageId": entry["lineageId"], "entry": entry, "rowId": entry["id"], "versionNumber": entry["versionNumber"],
                       "updatedAt": entry["updatedAt"], "removeIfRowId": None}


def _reference_changes(client: Any, corpus_ids: list[str], with_text: bool, reference_text: Callable[[dict[str, Any]], str | None] | None,
                       progress: Callable[[str], None]) -> Iterable[dict[str, Any]]:
    for corpus_id in corpus_ids:
        for status in REFERENCE_STATUSES:
            rows = client.list_by_index("referencesByCurationStatusKey", f"{corpus_id}#{status}")
            progress(f"references\t{corpus_id}\t{status}\t{len(rows)}")
            for row in rows:
                if not row or row.get("versionState", "current") != "current":
                    continue
                text = reference_text(row) if with_text and reference_text else None
                entry = reference_entry(row, text=text, previous=None, text_read=with_text)
                if entry:
                    yield {"lineageId": entry["lineageId"], "entry": entry, "rowId": entry["id"], "versionNumber": entry["versionNumber"],
                           "updatedAt": entry["updatedAt"], "removeIfRowId": None}


def rebuild(client: Any, writer: Any, *, kinds: Iterable[str] = KINDS, dry_run: bool = True, with_text: bool = True, reference_text: Callable[[dict[str, Any]], str | None] | None = None,
            corpus_ids: list[str] | None = None, progress: Callable[[str], None] = lambda line: None) -> dict[str, int]:
    """Write every entry of ``kinds``. Returns ``{kind: entries, "<kind>Written": entries that were new or different}``; a second run writes none."""
    counts: dict[str, int] = {}
    for kind in kinds:
        source = (_story_changes(client, progress) if kind == "stories"
                  else _reference_changes(client, corpus_ids or [], with_text, reference_text, progress))
        by_shard: dict[int, list[dict[str, Any]]] = defaultdict(list)
        total = 0
        for change in source:
            by_shard[shard_of(kind, change["lineageId"])].append(change)
            total += 1
        written = 0
        for shard, changes in sorted(by_shard.items()):
            stored = writer.stored(kind, shard)
            fresh = [change for change in changes if _differs(stored.get(change["lineageId"]), change["entry"])]
            written += len(fresh)
            if fresh and not dry_run:
                failed = writer.apply(kind, fresh)
                if failed:
                    raise RuntimeError(f"search document: shard {kind}/{shard:02d} could not be written.")
        counts[kind], counts[f"{kind}Written"] = total, written
    if not dry_run:
        built = {name: counts[name] for name in KINDS if name in counts}
        writer.write_built_marker(built)
    return counts


def _differs(stored: dict[str, Any] | None, entry: dict[str, Any]) -> bool:
    """True when the entry is new or would change what is stored. A newer stored entry is left to the version guard, which refuses the older one."""
    return stored != entry
