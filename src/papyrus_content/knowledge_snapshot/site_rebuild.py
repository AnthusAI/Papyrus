"""Rebuild a site's knowledge snapshot and the concept pages that read it, from an editor's sign-in (PPY-fd9fcb20).

``papyrus knowledge snapshot --site-bucket`` writes into the site store with the operator's AWS rights, so an editor who tagged Stories with a
concept could not make the concept's page show them. The ``knowledge-snapshot`` projection task does the same work in the content-actions
function, with that function's rights: it builds the snapshot from the stored records, writes the files that changed, and re-renders each
published wiki page whose entity file changed, so the page lists what is tagged now.

A site whose weekly knowledge run builds topic beats keeps that run as the only writer: the editor lane builds no beats and would drop them.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import date, datetime, timezone
from pathlib import PurePosixPath
from typing import Any, Callable

from ..reader_steering.task import snapshot_key
from .builder import CLUSTERS_FILE, ENTITY_DIRECTORY, INDEX_FILE, build_files
from .weeks import current_monday

KNOWLEDGE_SNAPSHOT_TASK = "knowledge-snapshot"
KNOWLEDGE_SNAPSHOT_OPERATION = "knowledge_snapshot"
KNOWLEDGE_SNAPSHOT_JOB_KEY = "knowledge#snapshot"
SITE_ENTITY_HREF_TEMPLATE = "/wiki/{slug}/"
WIKI_PAGE_ENTITY_KEY_FIELD = "entityKey"


class KnowledgeRebuildRefused(Exception):
    """The editor lane will not write this site's snapshot; the message says why and what writes it instead."""


def stored_beat_count(context: Any) -> int:
    stored = context.writer.get(snapshot_key(context.projector, INDEX_FILE))
    if stored is None:
        return 0
    try:
        beats = json.loads(stored).get("beats")
    except (TypeError, ValueError, AttributeError):
        return 0
    return len(beats) if isinstance(beats, list) else 0


def changed_entity_keys(written_and_deleted_keys: list[str], projector: Any) -> set[str]:
    entity_prefix = snapshot_key(projector, ENTITY_DIRECTORY + "/")
    return {PurePosixPath(key[len(entity_prefix):]).stem for key in written_and_deleted_keys if key.startswith(entity_prefix) and key.endswith(".json")}


def wiki_pages_reading_entities(site_index: Any, entity_keys: set[str]) -> list[Any]:
    return [
        summary
        for summary in site_index.items
        if isinstance(summary.front_matter, dict) and summary.front_matter.get(WIKI_PAGE_ENTITY_KEY_FIELD) in entity_keys
    ]


def rebuild_site_knowledge(
    context: Any,
    client: Any,
    *,
    as_of: date | None = None,
    project_page: Callable[[Any, str], Any] | None = None,
    load_data: Callable[[Any, Any], Any] | None = None,
) -> dict:
    """Build the snapshot from the stored records, write what changed under the projection lease, then re-render the concept pages it changed."""
    from . import commands  # noqa: PLC0415 - the CLI module, loaded only when a rebuild runs

    if project_page is None:
        from ..projection.engine import project as project_page  # noqa: PLC0415

    beats = stored_beat_count(context)
    if beats:
        raise KnowledgeRebuildRefused(
            f"This site's snapshot has {beats} topic beats, which only its weekly knowledge run builds. The editor rebuild builds none and would drop them, "
            "so it leaves the snapshot to that run (`papyrus knowledge run start`)."
        )
    snapshot_options = dataclasses.replace(
        commands._snapshot_options({"parallel": 1}),
        as_of=as_of or current_monday(datetime.now(timezone.utc).date()),
        entity_href_template=commands.based_template(context.projector, SITE_ENTITY_HREF_TEMPLATE),
    )
    data = load_data(client, context.projector) if load_data is not None else commands.load_knowledge_data(client, context.projector, {"parallel": 1})
    files = build_files(data, snapshot_options, commands.previous_cluster_history(context, snapshot_options))
    with context.leased():
        outcome = commands.write_files(context, files, projector=context.projector)
        entity_keys = changed_entity_keys([*outcome["written"], *outcome["deleted"]], context.projector)
        pages = wiki_pages_reading_entities(context.source.site_index(), entity_keys) if entity_keys else []
        rendered_paths: list[str] = []
        errors: list[str] = []
        for summary in pages:
            report = project_page(context, summary.item_id)
            rendered_paths.extend(report.written)
            errors.extend(f"{summary.output_path}: {error}" for error in report.errors)
    return {
        "ok": not errors,
        "asOf": snapshot_options.as_of.isoformat(),
        "snapshot": {
            "entities": sum(1 for key in files if key.startswith(ENTITY_DIRECTORY + "/")),
            "clusters": len(files[CLUSTERS_FILE]["clusters"]),
            "written": len(outcome["written"]),
            "unchanged": len(outcome["unchanged"]),
            "deleted": len(outcome["deleted"]),
            "purged": len(outcome["purged"]),
            "purgeError": outcome["purgeError"][0] if outcome["purgeError"] else None,
        },
        "rendered": {"ok": not errors, "pages": len(pages), "count": len(rendered_paths), "written": rendered_paths, "errors": errors},
        "invalidation": {"ok": not outcome["purgeError"], "status": "with-each-page", "count": len(outcome["purged"])},
    }
