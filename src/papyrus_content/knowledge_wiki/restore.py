"""Put wiki pages back as a backup file had them (PPY: a way back before a bulk wiki write is accepted).

``papyrus.knowledge_wiki.backup`` files are made by dumping, before a plan is accepted, the working version of every page the plan would revise or update
(``pages``: ``{action, section, slug, lineageId, itemId, livePublishedSourceItemId, row}``, ``row`` the whole Item row). Restoring saves each page's stored front
matter and body as a NEW version of the same lineage (the sync's own save path), so nothing is deleted and the history shows the restore. It saves drafts only: a
restored page goes live when ``papyrus knowledge wiki publish --all-drafts`` runs (its stored review stamp is in the front matter, so the stamp check passes).
Pages the plan CREATED are not in the backup; take those down with ``papyrus knowledge runs undo --run-id ...``.

    python -m papyrus_content.knowledge_wiki.restore BACKUP.json                  dry run: lists the saves, writes nothing
    python -m papyrus_content.knowledge_wiki.restore BACKUP.json --apply          writes them (tenant and backend options as the other knowledge commands)
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping

from ..story_reporting import save_story_version
from .sync import front_matter_of, working_version

ACTOR = "knowledge-wiki-restore"


def stored_front_matter_yaml(row: Mapping[str, Any]) -> str:
    metadata = row.get("metadata")
    parsed = json.loads(metadata) if isinstance(metadata, str) and metadata.strip() else dict(metadata or {})
    text = parsed.get("frontMatterYaml")
    if not isinstance(text, str):
        raise ValueError(f"{row.get('id')}: the backup row holds no front matter text")
    return text


def plan_restore(backup: Mapping[str, Any], current_rows: list[dict] | None = None) -> list[dict[str, Any]]:
    """One entry per page: what would be saved, and whether the page already reads as the backup did (``current_rows``: the site's Item rows, optional)."""
    by_lineage: dict[str, list[dict]] = defaultdict(list)
    for row in current_rows or ():
        by_lineage[str(row.get("lineageId") or row.get("id"))].append(row)
    entries = []
    for page in backup["pages"]:
        row = page["row"]
        entry = {
            "lineageId": page["lineageId"], "page": f"{page['section']}/{page['slug']}", "fromVersionId": row["id"], "fromVersionNumber": row.get("versionNumber"),
            "frontMatterYaml": stored_front_matter_yaml(row), "bodyMarkus": row.get("bodyMarkus") or "", "alreadyRestored": False,
        }
        if page["lineageId"] in by_lineage:
            working = working_version(by_lineage[page["lineageId"]])
            entry["alreadyRestored"] = (working.get("bodyMarkus") or "") == entry["bodyMarkus"] and front_matter_of(working) == front_matter_of(row)
        entries.append(entry)
    return entries


def restore(client: Any, backup: Mapping[str, Any], *, apply: bool, actor: str = ACTOR, now: str | None = None) -> dict[str, int]:
    """Save every page of the backup back as a new version (``apply``), or only count them. Pages already as the backup had them are skipped."""
    entries = plan_restore(backup, client.list_records("Item"))
    counts = {"saves": 0, "alreadyRestored": 0}
    for entry in entries:
        if entry["alreadyRestored"]:
            counts["alreadyRestored"] += 1
            continue
        counts["saves"] += 1
        if apply:
            save_story_version(
                client, entry["lineageId"], front_matter_yaml=entry["frontMatterYaml"], body_markus=entry["bodyMarkus"], actor=actor, now=now,
                change_reason=f"restore: the page as backup version {entry['fromVersionId']} (v{entry['fromVersionNumber']}) had it",
            )
    return counts


def main(argv: list[str]) -> int:
    from ..knowledge_snapshot.commands import authoring_client  # noqa: PLC0415 - the same backend selection as the other knowledge commands
    from ..options import parse_options  # noqa: PLC0415

    if not argv or argv[0].startswith("--"):
        print("usage: python -m papyrus_content.knowledge_wiki.restore BACKUP.json [--apply] [--auth iam --amplify-outputs FILE --tenant ID]", file=sys.stderr)
        return 2
    backup = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    options = parse_options(argv[1:])
    apply = options.get("apply") is True
    client = authoring_client(options)
    entries = plan_restore(backup, client.list_records("Item"))
    for entry in entries:
        print(f"restore\t{'skip (already)' if entry['alreadyRestored'] else 'save'}\t{entry['page']}\tfrom {entry['fromVersionId']} v{entry['fromVersionNumber']}")
    counts = restore(client, backup, apply=apply)
    print(f"restore\t{'applied' if apply else 'dry run'}\t{json.dumps(counts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
