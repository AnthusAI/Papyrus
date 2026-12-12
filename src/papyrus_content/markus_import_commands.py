"""CLI entry for ``papyrus content import-markus`` (PPY-22a3b4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .media_store import S3MediaStore, configured_media_bucket
from .graphql_authoring import create_authoring_client
from .markus_import import (
    AbsentMediaStore,
    ImportOptions,
    plan_import,
    run_import,
)
from .projection_trigger import ALL_TASK, SKIP_LINE, projection_enabled, skipped_projection, trigger_projection
from .rebuild_trigger import reader_target_from_environment, trigger_rebuild
from .tenancy import tenant_id_from_options
from .options import normalize_string, parse_comma_list, parse_options, resolve_mutation_apply


def parse_draft_dirs(value: str | None) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for entry in parse_comma_list(value) if value else []:
        source, separator, target = entry.partition("=")
        if not separator or not source.strip() or not target.strip():
            raise ValueError("--draft-dirs entries must look like drafts=articles.")
        mapping[source.strip()] = target.strip()
    return mapping


def import_options_from_flags(options: dict[str, Any]) -> ImportOptions:
    content_dir = normalize_string(options.get("content-dir"))
    if not content_dir:
        raise ValueError("--content-dir is required.")
    article_dirs = parse_comma_list(normalize_string(options.get("article-dirs"))) or ["articles"]
    aliases_file = normalize_string(options.get("aliases-file"))
    image_source_dir = normalize_string(options.get("image-source-dir"))
    return ImportOptions(
        content_dir=Path(content_dir),
        article_dirs=tuple(article_dirs),
        draft_dirs=parse_draft_dirs(normalize_string(options.get("draft-dirs"))),
        aliases_file=Path(aliases_file) if aliases_file else None,
        publish=not options.get("no-publish"),
        force=bool(options.get("force")),
        image_source_dir=Path(image_source_dir) if image_source_dir else None,
        tenant_id=tenant_id_from_options(options),
    )


def content_import_markus(flags: list[str]) -> None:
    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "content import-markus")
    import_options = import_options_from_flags(options)
    client, _claims = create_authoring_client(import_options.tenant_id)
    bucket = configured_media_bucket(normalize_string(options.get("bucket")))
    if bucket:
        store = S3MediaStore(bucket)
    elif apply:
        raise ValueError("Pass --bucket or provide amplify_outputs.json with a storage bucket.")
    else:
        store = AbsentMediaStore()
    plan = plan_import(import_options, client, store)
    report = run_import(plan, client, store, apply=apply)
    payload = report.to_dict()
    app_id = normalize_string(options.get("rebuild-app-id")) or reader_target_from_environment()[0]
    if apply and report.ok and payload["published"] and app_id and not options.get("no-trigger"):
        branch = normalize_string(options.get("rebuild-branch")) or reader_target_from_environment()[1]
        payload["rebuild"] = trigger_rebuild(reader_app_id=app_id, reader_branch=branch)
    if apply and report.ok and payload["published"] and projection_enabled():
        payload["projection"] = skipped_projection() if options.get("no-trigger") else trigger_projection(ALL_TASK)
    if options.get("json"):
        print(json.dumps(payload, indent=2))
    else:
        mode = "dry run" if not apply else "applied"
        print(f"content import-markus ({mode}): ok={payload['ok']}")
        for key in (
            "created", "updated", "unchanged", "skippedEditedInCms", "published", "storiesForAPerson",
            "mediaUploaded", "mediaUnchanged", "readerOwnedAssets",
        ):
            print(f"  {key}: {payload[key]}")
        print(f"  board-only items (created on the board, not in the source; left untouched): {payload['notInSource']}")
        if "rebuild" in payload:
            print(f"  rebuild: {json.dumps(payload['rebuild'])}")
        if payload.get("projection", {}).get("skipped"):
            print(f"  {SKIP_LINE}")
        elif "projection" in payload:
            print(f"  projection: {json.dumps(payload['projection'])}")
        for message in payload["errors"]:
            print(f"  error: {message}")
    if apply and report.ok and (payload["created"] or payload["updated"]) and not options.get("no-check"):
        from .editorial_commands import check_unchecked_drafts

        try:
            check_unchecked_drafts(client)
        except Exception as error:
            print(f"editorial\tcheck-drafts\tnot checked\t{str(error)[:200]} (run: papyrus guidelines check-unchecked-drafts)")
    if not report.ok:
        raise SystemExit(1)
