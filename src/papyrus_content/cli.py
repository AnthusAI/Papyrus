from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import request_meter
from .operator_errors import run_with_operator_error_handling
from .command_help import HELP_FLAGS, content_command_help, wants_help
from .accession import (
    build_reference_accession_assignment_records,
    execute_reference_accession_assignment,
    find_reference_for_source_accession,
    next_reference_source_command,
    print_reference_accession_assignment_summary,
    require_corpus_config_by_id_or_key,
    reference_accession_assignment_id,
)
from .assignments import apply_assignment_action
from .content_commands import content_inspect, content_list, content_schema_check
from .item_content_commands import (
    content_backfill_item_body_attachments,
    content_scrub_item_inline_body,
)
from .reference_reads import attachments_for_references, reference_by_token
from .catalog import (
    assert_reference_catalog_plan_safety,
    build_prepared_reference_catalog,
    build_reference_catalog_registration_records,
    catalog_item_with_external_item_id,
    catalog_items,
)
from .corpora import (
    build_corpus_status,
    build_corpus_sync_plan,
    next_corpus_bootstrap_command,
    print_corpus_status,
    print_corpus_worker_bootstrap,
    run_or_print_corpus_sync_plan,
)
from .env import PAPYRUS_ROOT, graphql_endpoint, load_dotenv, storage_bucket_from_amplify_outputs
from .cli_body_features import install as install_cli_body_features, uninstall as uninstall_cli_body_features
from .site_selection import install as install_site_selection, uninstall as uninstall_site_selection, unsupported_command
from .graphql_authoring import create_authoring_client
from .ids import knowledge_corpus_id
from .newsroom_summary import (
    update_newsroom_summary_after_assignment_creates,
    update_newsroom_summary_after_reference_registration,
)
from .options import normalize_non_negative_integer, normalize_string, parse_boolean_option, parse_options, resolve_mutation_apply
from .records import apply_record_changes, build_record_changes
from .reference_policy import (
    normalize_reference_curation_status,
    normalize_reference_rejection_reason_code,
)
from .source_readiness import (
    SOURCE_READINESS_STATES,
    SOURCE_TEXT_STATES,
    build_extraction_index,
    build_reference_source_status_rows,
    reference_source_readiness,
)
from .seed_edition import seed_edition_content
from .steering import (
    load_steering_config,
    require_corpus_config,
    require_steering_config,
    resolve_classifier_for_corpus,
    selected_corpus_configs,
)
from .convert_bodies_commands import content_convert_bodies
from .markus_derive_commands import content_markus_derive
from .markus_export_commands import content_export_published
from .backend_copy_commands import content_copy_backend
from .markus_import_commands import content_import_markus
from .tenant_adoption_commands import content_adopt_tenant_data
from .tenant_field_backfill_commands import content_backfill_tenant_id, content_clear_tenant_id
from .preview_upload_commands import content_upload_preview
from .project_commands import content_project
from .command_registry import GENERATED_CLI_ROUTES
from .registered_commands import run_registered_command
from .renditions_commands import content_renditions
from .publish_commands import content_publish, content_rebuild, content_unpublish
from .markus_renderer.commands import markus_build


PORTED_COMMANDS = GENERATED_CLI_ROUTES | frozenset(
    {
        "content:inspect",
        "content:schema-check",
        "content:list",
        "content:seed-edition",
        "content:backfill-item-body-attachments",
        "content:scrub-item-inline-body",
        "content:markus-derive",
        "content:import-markus",
        "content:adopt-tenant-data",
        "content:backfill-tenant-id",
        "content:clear-tenant-id",
        "content:publish",
        "content:publish-gate",
        "content:unpublish",
        "content:rebuild",
        "content:convert-bodies",
        "content:export-published",
        "content:copy-backend",
        "content:upload-preview",
        "content:project",
        "content:refresh",
        "content:rerender",
        "content:update-live",
        "content:inspect-page",
        "content:renditions",
        "corpora:status",
        "corpora:worker-bootstrap",
        "corpora:sync-from-cloud",
        "corpora:sync-to-cloud",
        "renderers:markus-build",
    }
)


def is_ported_command(group: str, command: str) -> bool:
    return f"{group}:{command}" in PORTED_COMMANDS


def main(argv: list[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    if wants_help(args):
        # Before .env, sign-in, site selection or any command: help never reads or writes anything.
        return run_with_operator_error_handling(lambda: content_command_help(args))
    load_dotenv()
    if len(args) < 2:
        print_usage()
        return 1
    group, command, *rest = args
    rest, budget_override = request_meter.split_budget_flag(rest)   # `--budget N` raises this command's request budget (logged)
    def run_dispatch() -> int:
        dispatch(group, command, rest)
        return 0

    install_site_selection()
    install_cli_body_features()
    try:
        # One metered run for the command: its AppSync requests are counted by caller and summarised on stderr when it ends (docs/request-meter.md).
        with request_meter.run(f"cli:{group} {command}", units=request_meter.cli_units(rest), emit="stderr", budget=budget_override,
                               sweep=request_meter.is_sweep_command(group, command)):
            return run_with_operator_error_handling(run_dispatch)
    finally:
        uninstall_cli_body_features()
        uninstall_site_selection()


def dispatch(group: str, command: str, flags: list[str]) -> None:
    if command in HELP_FLAGS or wants_help(flags):
        # The one place every delegated command passes through: none of them sees `--help`, and mutations write by default.
        content_command_help([group] if command in HELP_FLAGS else [group, command])
        return
    route = f"{group}:{command}"
    if not is_ported_command(group, command):
        raise unsupported_command(f"command: {group} {command}")
    if route in GENERATED_CLI_ROUTES:
        exit_code = run_registered_command(route, flags)
        if exit_code:
            raise SystemExit(exit_code)
        return
    if route == "content:inspect":
        content_inspect(flags)
    elif route == "content:schema-check":
        content_schema_check(flags)
    elif route == "content:list":
        positional = [token for token in flags if not token.startswith("--")]
        content_list(positional[0] if positional else None, flags)
    elif route == "content:seed-edition":
        seed_edition_content(flags)
    elif route == "content:backfill-item-body-attachments":
        content_backfill_item_body_attachments(flags)
    elif route == "content:scrub-item-inline-body":
        content_scrub_item_inline_body(flags)
    elif route == "content:markus-derive":
        content_markus_derive(flags)
    elif route == "content:import-markus":
        content_import_markus(flags)
    elif route == "content:adopt-tenant-data":
        content_adopt_tenant_data(flags)
    elif route == "content:backfill-tenant-id":
        content_backfill_tenant_id(flags)
    elif route == "content:clear-tenant-id":
        content_clear_tenant_id(flags)
    elif route == "content:publish":
        content_publish(flags)
    elif route == "content:publish-gate":
        from .publish_gate import run_command as publish_gate_command
        publish_gate_command(flags[0] if flags and not flags[0].startswith("--") else "", flags[1:] if flags and not flags[0].startswith("--") else flags)
    elif route == "content:unpublish":
        content_unpublish(flags)
    elif route == "content:rebuild":
        content_rebuild(flags)
    elif route == "content:convert-bodies":
        content_convert_bodies(flags)
    elif route == "content:copy-backend":
        content_copy_backend(flags)
    elif route == "content:export-published":
        content_export_published(flags)
    elif route == "content:upload-preview":
        content_upload_preview(flags)
    elif route == "content:project":
        content_project(flags)
    elif route == "content:refresh":
        from .page_refresh.cli import content_refresh
        content_refresh(flags)
    elif route == "content:update-live":
        from .page_refresh.cli import content_update_live
        content_update_live(flags)
    elif route == "content:inspect-page":
        from .page_refresh.cli import content_inspect_page
        content_inspect_page(flags)
    elif route == "content:rerender":
        from .page_refresh.cli import content_rerender
        content_rerender(flags)
    elif route == "content:renditions":
        content_renditions(flags)
    elif route == "corpora:status":
        corpora_status(flags)
    elif route == "corpora:worker-bootstrap":
        corpora_worker_bootstrap(flags)
    elif route == "corpora:sync-from-cloud":
        corpora_sync(flags, direction="from-cloud")
    elif route == "corpora:sync-to-cloud":
        corpora_sync(flags, direction="to-cloud")
    elif route == "renderers:markus-build":
        markus_build(flags)
    else:
        raise unsupported_command(f"command: {group} {command}")


def corpora_status(flags: list[str]) -> None:
    options = parse_options(flags)
    steering_config = require_steering_config(options.get("config"))
    client, _ = create_authoring_client()
    graph_state = load_corpus_graph_state(client)
    statuses = [
        build_corpus_status(
            corpus,
            graph_state=graph_state,
            endpoint=graphql_endpoint(),
            force=bool(options.get("force")),
        )
        for corpus in selected_corpus_configs(steering_config, options.get("corpus-key"))
    ]
    payload = {
        "ok": all(status["readiness"]["readyForWorker"] for status in statuses),
        "command": "corpora status",
        "endpoint": graphql_endpoint(),
        "expectedBucket": storage_bucket_from_amplify_outputs(),
        "configPath": steering_config["configPath"],
        "corpora": statuses,
    }
    if options.get("json"):
        print(json.dumps(payload, indent=2))
    else:
        print_corpus_status(payload)


def corpora_worker_bootstrap(flags: list[str]) -> None:
    options = parse_options(flags)
    steering_config = require_steering_config(options.get("config"))
    client, _ = create_authoring_client()
    graph_state = load_corpus_graph_state(client)
    statuses = []
    for corpus in selected_corpus_configs(steering_config, options.get("corpus-key")):
        status = build_corpus_status(
            corpus,
            graph_state=graph_state,
            endpoint=graphql_endpoint(),
            force=bool(options.get("force")),
        )
        status["next"] = next_corpus_bootstrap_command(status)
        statuses.append(status)
    payload = {
        "ok": all(status["target"]["ok"] and status["local"]["exists"] for status in statuses),
        "command": "corpora worker-bootstrap",
        "endpoint": graphql_endpoint(),
        "expectedBucket": storage_bucket_from_amplify_outputs(),
        "configPath": steering_config["configPath"],
        "corpora": statuses,
    }
    if options.get("json"):
        print(json.dumps(payload, indent=2))
    else:
        print_corpus_worker_bootstrap(payload)


def corpora_sync(flags: list[str], *, direction: str) -> None:
    options = parse_options(flags)
    resolve_mutation_apply(options, f"system corpora sync-{direction}")
    if not options.get("corpus-key"):
        raise ValueError(f"corpora sync-{direction.replace('_', '-')} requires --corpus-key <key>.")
    steering_config = require_steering_config(options.get("config"))
    corpus = require_corpus_config(steering_config, options["corpus-key"], "--corpus-key")
    plan = build_corpus_sync_plan(corpus, direction=direction, options=options)
    run_or_print_corpus_sync_plan(plan, options)


def references_make_catalog(flags: list[str]) -> None:
    options = parse_options(flags)
    if not options.get("input"):
        raise ValueError("references make-catalog requires --input <sources.txt|sources.md>.")
    if not options.get("output"):
        raise ValueError("references make-catalog requires --output <catalog.json>.")
    text = Path(options["input"]).read_text(encoding="utf-8")
    url_regex = re.compile(r"(https?://[^\s)]+)(?:\))?")
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        for match in url_regex.finditer(line):
            url = match.group(1).strip()
            if not url or url in seen:
                continue
            seen.add(url)
            before = line.split(url, 1)[0].strip(" \t>-*0123456789.:—")
            items.append(
                catalog_item_with_external_item_id({"source_uri": url, "title": before or None})
            )
    catalog = {"schema_version": 1, "items": items}
    Path(options["output"]).write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    print(f"references\tmake-catalog\t{len(items)}\t{options['output']}")


def references_prepare_catalog(flags: list[str]) -> None:
    options = parse_options(flags)
    if not options.get("catalog"):
        raise ValueError("references prepare-catalog requires --catalog <catalog.json>.")
    if not options.get("output"):
        raise ValueError("references prepare-catalog requires --output <prepared-catalog.json>.")
    if not options.get("corpus-key"):
        raise ValueError("references prepare-catalog requires --corpus-key <key>.")
    steering_config = require_steering_config(options.get("config"))
    corpus_config = require_corpus_config(steering_config, options["corpus-key"], "--corpus-key")
    catalog = load_json_file(options["catalog"])
    prepared = build_prepared_reference_catalog(
        catalog,
        {
            "corpusConfig": corpus_config,
            "corpusKey": options["corpus-key"],
            "publicationName": steering_config["publication"]["name"],
        },
    )
    write_json_file(options["output"], prepared)
    items = catalog_items(prepared)
    rationale_count = sum(1 for item in items if item.get("ingestion_rationale") or item.get("ingestionRationale"))
    print(
        f"references\tprepare-catalog\t{options['corpus-key']}\t{options['output']}\t"
        f"{len(items)} items\t{rationale_count} rationales"
    )


def attach_previews_for_created(client, changes: list[dict]) -> int:
    """Give each Reference a plan just created its link-preview attachment, as the signed-in intake and the router do. Newly created ones only; one
    that fails (a page that will not answer) is logged by ``attach_preview`` and never fails the command. Returns how many were tried."""
    from .reference_images import attach_preview
    created = [change["expected"] for change in changes if change.get("modelName") == "Reference" and change.get("action") == "create"]
    for reference in created:
        attach_preview(client, reference)
    return len(created)


def references_register_catalog(flags: list[str]) -> None:
    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "references create-from-catalog")
    if not options.get("catalog"):
        raise ValueError("references create-from-catalog requires --catalog <catalog.json>.")
    client, _ = create_authoring_client()
    from .user_auth_mode import user_auth_requested
    if user_auth_requested():
        from .reference_intake_cli import register_pending_catalog
        register_pending_catalog(client, options, apply=apply)
        return
    result = plan_reference_catalog_registration(client, {**options, "__apply": apply})
    print_reference_registration_summary(result["plan"], result["changes"], apply=apply)
    if not apply:
        print("references\tcreate-from-catalog\tapply\tskipped\tuse --dry-run to preview without writes")
        return
    apply_record_changes(client, result["changes"])
    update_newsroom_summary_after_reference_registration(client, result["changes"], result["plan"])
    from .reference_prediction_queue import request_for_created
    request_for_created(client, result["changes"], "references\tcreate-from-catalog")   # one Cyclotron prediction (and the enrichment that precedes it) per new Reference, requested once, here
    attach_previews_for_created(client, result["changes"])   # as the signed-in intake does; a video's own thumbnail still needs `capture-thumbnails`


def references_register_catalog_split(flags: list[str]) -> None:
    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "references create-from-catalog-split")
    if not options.get("catalog"):
        raise ValueError("references create-from-catalog-split requires --catalog <catalog.json>.")
    steering_config = require_steering_config(options.get("config"))
    research_key = options.get("research-corpus-key") or steering_config["canonicalTopicSet"]["corpusKey"]
    news_key = options.get("news-corpus-key")
    catalog = maybe_enrich_reference_catalog_title_subtitle(load_json_file(options["catalog"]), options)
    items = catalog_items(catalog)
    buckets = {"research": [], "news": []}
    for item in items:
        bucket = infer_reference_corpus_bucket(item)
        buckets["research" if bucket == "research" else "news"].append(item)
    client, _ = create_authoring_client()
    for bucket_name, corpus_key, bucket_items in (
        ("research", research_key, buckets["research"]),
        ("news", news_key, buckets["news"]),
    ):
        if not bucket_items:
            continue
        if not corpus_key:
            raise ValueError(f"--{bucket_name}-corpus-key is required because the catalog has {bucket_name} items.")
        bucket_options = {**options, "__apply": apply}
        bucket_options["corpus-key"] = corpus_key
        bucket_catalog = {**catalog, "items": bucket_items}
        write_json_file(
            str(Path(tempfile.gettempdir()) / f"papyrus-register-{bucket_name}.json"),
            bucket_catalog,
        )
        result = plan_reference_catalog_registration(
            client,
            {
                **bucket_options,
                "catalog": bucket_catalog,
            },
        )
        print(
            f"references\tcreate-from-catalog-split\tbucket\t{bucket_name}\tcorpus\t{corpus_key}\t"
            f"items\t{result['plan']['itemCount']}\tapply\t{'yes' if apply else 'no'}"
        )
        print_reference_registration_summary(result["plan"], result["changes"], apply=apply)
        if apply:
            apply_record_changes(client, result["changes"])
            update_newsroom_summary_after_reference_registration(client, result["changes"], result["plan"])
            from .reference_prediction_queue import request_for_created
            request_for_created(client, result["changes"], f"references\tcreate-from-catalog-split\t{bucket_name}")
            attach_previews_for_created(client, result["changes"])


def references_source_status(flags: list[str]) -> None:
    options = parse_options(flags)
    if not options.get("corpus-key"):
        raise ValueError("references show-process-status requires --corpus-key <key>.")
    steering_config = load_steering_config(options.get("config")) or require_steering_config()
    corpus_config = require_corpus_config(steering_config, options["corpus-key"], "--corpus-key")
    corpus_id = knowledge_corpus_id(corpus_config)
    status = normalize_source_status_filter(options.get("status"))
    client, _ = create_authoring_client()
    references = client.list_records("Reference")
    attachments = client.list_records("ReferenceAttachment")
    extraction_index = build_extraction_index(corpus_config.get("path"))
    rows = build_reference_source_status_rows(
        references=references,
        attachments=attachments,
        corpus_id=corpus_id,
        curation_status=status,
        extraction_index=extraction_index,
    )
    counts: dict[str, int] = {}
    processing_counts: dict[str, int] = {}
    text_counts: dict[str, int] = {}
    for row in rows:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
        process_status = row.get("processingStatus") or row["readiness"].get("processingStatus") or "blocked"
        processing_counts[process_status] = processing_counts.get(process_status, 0) + 1
        text_state = row["readiness"].get("textState") or SOURCE_TEXT_STATES["NOT_APPLICABLE"]
        text_counts[text_state] = text_counts.get(text_state, 0) + 1
    limit = normalize_non_negative_integer(options.get("limit"), "--limit")
    if limit is None:
        limit = 50
    selected = rows if limit == 0 else rows[:limit]
    print(f"references\tprocess-status\tcorpus\t{corpus_id}")
    print(f"references\tprocess-status\tstatus\t{status}")
    for process_status in ("created", "processable", "processed", "blocked"):
        print(f"references\tprocess-status\t{process_status}\t{processing_counts.get(process_status, 0)}")
    for state in SOURCE_READINESS_STATES.values():
        print(f"references\tprocess-status\treadiness-{state}\t{counts.get(state, 0)}")
    for state in SOURCE_TEXT_STATES.values():
        print(f"references\tprocess-status\ttext-{state}\t{text_counts.get(state, 0)}")
    print(f"references\tprocess-status\textraction-snapshots\t{len(extraction_index.snapshot_ids)}")
    print(f"references\tprocess-status\trows\t{len(rows)}")
    for row in selected:
        reference = row["reference"]
        print(
            "\t".join(
                [
                    "reference-process",
                    row.get("processingStatus") or row["readiness"].get("processingStatus") or "blocked",
                    row["state"],
                    row["readiness"].get("textState") or SOURCE_TEXT_STATES["NOT_APPLICABLE"],
                    reference.get("curationStatus") or "-",
                    reference.get("id") or "-",
                    reference.get("externalItemId") or "-",
                    row["readiness"].get("storagePath") or "-",
                    row["readiness"].get("textStoragePath") or "-",
                    reference.get("sourceUri") or "-",
                    next_reference_source_command(row),
                    reference.get("title") or "-",
                ]
            )
        )
    if len(rows) > len(selected):
        print(f"references\tprocess-status\tomitted\t{len(rows) - len(selected)}\tpass --limit {len(rows)} to print every row")


def references_create_accession_assignments(flags: list[str]) -> None:
    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "references create-accession-assignments")
    if not options.get("corpus-key"):
        raise ValueError("references create-accession-assignments requires --corpus-key <key>.")
    steering_config = load_steering_config(options.get("config")) or require_steering_config()
    corpus_config = require_corpus_config(steering_config, options["corpus-key"], "--corpus-key")
    corpus_id = knowledge_corpus_id(corpus_config)
    status = normalize_source_status_filter(options.get("status") or "pending")
    if status == "all":
        raise ValueError(
            "references create-accession-assignments requires --status pending|accepted|rejected|archived, not all."
        )
    client, _ = create_authoring_client()
    references = client.list_records("Reference")
    attachments = client.list_records("ReferenceAttachment")
    assignments = client.list_records("Assignment")
    rows = build_reference_source_status_rows(
        references=references,
        attachments=attachments,
        corpus_id=corpus_id,
        curation_status=status,
        extraction_index=None,
    )
    rows = [row for row in rows if row["state"] == SOURCE_READINESS_STATES["URL_ONLY"]]
    now = _utc_now()
    actor_label = normalize_string(options.get("actor")) or "Papyrus content CLI"
    records = build_reference_accession_assignment_records(
        rows,
        corpus_config=corpus_config,
        corpus_id=corpus_id,
        assignments=assignments,
        actor_label=actor_label,
        now=now,
    )
    changes = build_record_changes(client, records)
    print_reference_accession_assignment_summary(rows, changes, apply=apply)
    if not apply:
        print("references\tprocess-create-accession-assignments\tapply\tskipped\tuse --dry-run to preview without writes")
        return
    apply_record_changes(client, changes)
    update_newsroom_summary_after_assignment_creates(
        client,
        changes,
        actor_label=actor_label,
        reason=f"references process-create-accession-assignments {corpus_id}",
    )


def references_accession_now(flags: list[str]) -> None:
    options = parse_options(flags)
    if not options.get("reference"):
        raise ValueError("references run-accession-now requires --reference <reference-id>.")
    client, auth = create_authoring_client()
    reference = find_reference_for_source_accession(reference_by_token(client, options["reference"]), options["reference"])
    if not reference:
        raise ValueError(f"Reference {options['reference']} was not found.")
    steering_config = load_steering_config(options.get("config")) or require_steering_config()
    corpus_config = require_corpus_config_by_id_or_key(
        steering_config,
        reference["corpusId"],
        options.get("corpus-key"),
    )
    corpus_id = knowledge_corpus_id(corpus_config)
    attachments = attachments_for_references(client, [reference])
    assignments = client.list_records("Assignment")
    readiness = reference_source_readiness(reference, attachments, None)
    if readiness["state"] != SOURCE_READINESS_STATES["URL_ONLY"]:
        raise ValueError(
            f"Reference {reference['id']} is {readiness['state']}, not url_only; accession is only needed for URL-only source material."
        )
    rows = [{"reference": reference, "readiness": readiness, "state": readiness["state"]}]
    now = _utc_now()
    actor_label = (
        normalize_string(options.get("assignee-key"))
        or normalize_string(options.get("assignee"))
        or normalize_string(options.get("actor"))
        or "Papyrus content CLI"
    )
    records = build_reference_accession_assignment_records(
        rows,
        corpus_config=corpus_config,
        corpus_id=corpus_id,
        assignments=assignments,
        actor_label=actor_label,
        now=now,
    )
    changes = build_record_changes(client, records)
    if any(change.get("action") != "noop" for change in changes):
        apply_record_changes(client, changes)
        update_newsroom_summary_after_assignment_creates(
            client,
            changes,
            actor_label=actor_label,
            reason=f"references process-accession-now create {reference['id']}",
        )
    assignment_id = reference_accession_assignment_id(reference, corpus_id)
    apply_assignment_action(
        client,
        auth_claims=auth,
        action="claim",
        assignment_id=assignment_id,
        options=options,
        actor_label=actor_label,
    )
    assignment = client.get_record("Assignment", assignment_id)
    if not assignment:
        raise ValueError(f"Assignment {assignment_id} was not found after planning.")
    execution = execute_reference_accession_assignment(client, assignment, options)
    apply_assignment_action(
        client,
        auth_claims=auth,
        action="complete",
        assignment_id=assignment_id,
        options=options,
        actor_label=actor_label,
    )
    print(f"reference-process-accession-now\tassignment\t{assignment_id}")
    print(f"reference-process-accession-now\trun\t{execution['runId']}")
    print(f"reference-process-accession-now\tmanifest\t{execution['manifestPath']}")
    print(f"reference-process-accession-now\tstorage-path\t{execution.get('storagePath') or '-'}")


def plan_reference_catalog_registration(client, options: dict[str, Any]) -> dict[str, Any]:
    from .publication import resolve_catalog_corpus

    corpus_config, steering_config = resolve_catalog_corpus(client, options)
    catalog_path = options.get("catalog")
    catalog = maybe_enrich_reference_catalog_title_subtitle(
        load_json_file(catalog_path) if catalog_path else options["catalog"],
        options,
        persist=bool(options.get("__apply") and catalog_path),
    )
    catalog = {**catalog, "items": catalog_items_with_external_ids(catalog)}
    existing = None
    if options.get("skip-existing", True) is not False and str(options.get("skip-existing", "true")).lower() != "false":
        existing = client.list_records("Reference")   # read once: the identity gate below uses this same listing
        corpus_id = knowledge_corpus_id(corpus_config)
        existing_ids = {
            ref["externalItemId"]
            for ref in existing
            if ref.get("corpusId") == corpus_id and ref.get("externalItemId")
        }
        filtered = [
            item
            for item in catalog_items(catalog)
            if (item.get("item_id") or item.get("externalItemId") or item.get("id")) not in existing_ids
        ]
        skipped = len(catalog_items(catalog)) - len(filtered)
        if skipped:
            print(f"references\tcreate-from-catalog\tskip-existing\t{skipped} duplicates")
        catalog = {**catalog, "items": filtered}
    from .reference_identity import IdentityIndex, split_by_identity
    from .ids import reference_lineage_id_for

    registration_corpus_id = knowledge_corpus_id(corpus_config)
    registration_status = normalize_reference_curation_status(options.get("status"), "pending")
    skipping_existing = options.get("skip-existing", True) is not False and str(options.get("skip-existing", "true")).lower() != "false"
    fresh_items, identity_rows = split_by_identity(
        IdentityIndex(existing if existing is not None else client.list_records("Reference")), catalog_items(catalog), corpus_id=registration_corpus_id, status=registration_status,
        reimport_lineage_of=None if skipping_existing else lambda item: reference_lineage_id_for(
            registration_corpus_id, str(item.get("item_id") or item.get("externalItemId") or item.get("id") or "")))
    if identity_rows:
        print(f"references\tcreate-from-catalog\tidentity-existing\t{len(identity_rows)} items match a Reference the publication already holds")
        for row in identity_rows:
            print(f"references\tcreate-from-catalog\tidentity-existing\t{row.get('action')}\t{row.get('referenceId') or '-'}\t{row.get('status')}\t{row.get('url')}")
        catalog = {**catalog, "items": fresh_items}
    plan_options = {
        "corpusConfig": corpus_config,
        "corpusId": knowledge_corpus_id(corpus_config),
        "classifierId": options.get("classifier")
        or (resolve_classifier_for_corpus(steering_config, corpus_config, None) if steering_config else None),
        "status": normalize_reference_curation_status(options.get("status"), "pending"),
        "reasonCode": normalize_reference_rejection_reason_code(
            options.get("reason-code") or options.get("reasonCode"),
            required=normalize_reference_curation_status(options.get("status"), "pending") == "rejected",
        ),
        "note": options.get("note"),
        "ingestionRationale": options.get("ingestion-rationale") or options.get("ingestionRationale"),
        "actor": options.get("actor") or "Papyrus content CLI",
    }
    plan = build_reference_catalog_registration_records(catalog, plan_options)
    existing_run = client.get_record("KnowledgeImportRun", plan["importRunId"])
    if existing_run and existing_run.get("importedAt"):
        plan = build_reference_catalog_registration_records(
            catalog,
            {**plan_options, "importedAt": existing_run["importedAt"]},
        )
    assert_reference_catalog_plan_safety(plan)
    changes = build_record_changes(client, plan["records"])
    return {"plan": plan, "changes": changes, "corpusConfig": corpus_config, "options": options}


def catalog_items_with_external_ids(catalog: dict[str, Any]) -> list[dict[str, Any]]:
    """Every item with an `item_id`, computed from its source URI as `references make-catalog` does."""
    items = []
    for position, item in enumerate(catalog_items(catalog), start=1):
        item = catalog_item_with_external_item_id(item)
        if not (item.get("item_id") or item.get("externalItemId") or item.get("id")):
            raise ValueError(
                f"Catalog item {position} has no item_id and no source_uri (or url) to compute one from; "
                "add either, or build the catalog with `papyrus references make-catalog`."
            )
        items.append(item)
    return items


def print_reference_registration_summary(plan: dict[str, Any], changes: list[dict[str, Any]], *, apply: bool) -> None:
    action_counts = {"create": 0, "update": 0, "noop": 0}
    for change in changes:
        action_counts[change.get("action", "noop")] = action_counts.get(change.get("action", "noop"), 0) + 1
    print(f"references\tcreate-from-catalog\timport-run\t{plan['importRunId']}")
    print(f"references\tcreate-from-catalog\titems\t{plan['itemCount']}")
    print(
        f"references\tcreate-from-catalog\tsummary\tcreate={action_counts['create']}\t"
        f"update={action_counts['update']}\tnoop={action_counts['noop']}"
    )
    print(f"references\tcreate-from-catalog\tapply\t{'yes' if apply else 'no'}")


def sync_reference_vectors_after_registration(result: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
    if parse_boolean_option(options.get("vector-sync"), True, "--vector-sync") is False:
        return {"lines": ["references\tvector-sync\tdisabled"]}
    reference_ids = sorted(
        {
            change["expected"].get("lineageId") or change["expected"].get("id")
            for change in result["changes"]
            if change.get("modelName") == "Reference" and change.get("action") in {"create", "update"}
        }
    )
    if not reference_ids:
        return {"lines": ["references\tvector-sync\tskipped\tno GraphQL Reference changes"]}
    lines = []
    for index in range(0, len(reference_ids), 100):
        batch = reference_ids[index : index + 100]
        args = [
            "run",
            "papyrus",
            "knowledge-vector-index",
            "--action",
            "sync",
            "--force",
            "--progress-every",
            "0",
            *sum([["--reference-id", reference_id] for reference_id in batch], []),
        ]
        completed = subprocess.run(["poetry", *args], cwd=PAPYRUS_ROOT, capture_output=True, text=True, check=False)
        if completed.returncode != 0:
            message = completed.stderr.strip() or completed.stdout.strip() or "vector sync failed"
            lines.append(f"references\tvector-sync\tfailed\t{len(batch)}\t{message}")
            raise RuntimeError(f"Reference registration updated GraphQL state but vector sync failed: {message}")
        lines.append(f"references\tvector-sync\tsynced\t{len(batch)}")
    return {"lines": lines}


def maybe_enrich_reference_catalog_title_subtitle(
    catalog: dict[str, Any],
    options: dict[str, Any],
    *,
    persist: bool = False,
) -> dict[str, Any]:
    if parse_boolean_option(options.get("title-subtitle-enrichment"), False, "--title-subtitle-enrichment") is False:
        return catalog
    raise ValueError(
        "Pre-registration title/subtitle enrichment is disabled. "
        "Register references first, fetch extracted text, then run "
        "`references generate-metadata-from-text`."
    )


def infer_reference_corpus_bucket(item: dict[str, Any]) -> str:
    source_uri = normalize_string(item.get("source_uri") or item.get("sourceUri") or item.get("url")) or ""
    media_type = normalize_string(item.get("media_type") or item.get("mediaType")) or ""
    host = ""
    pathname = ""
    try:
        from urllib.parse import urlparse

        parsed = urlparse(source_uri)
        host = parsed.hostname or ""
        pathname = parsed.path.lower()
    except ValueError:
        pass
    uri = source_uri.lower()
    if media_type == "application/pdf" or uri.endswith(".pdf") or pathname.endswith(".pdf"):
        return "research"
    research_hosts = {
        "arxiv.org",
        "aclanthology.org",
        "openreview.net",
        "proceedings.neurips.cc",
        "neurips.cc",
        "dl.acm.org",
        "doi.org",
        "pmc.ncbi.nlm.nih.gov",
        "drops.dagstuhl.de",
    }
    if host in research_hosts or host.endswith(".ijcai.org"):
        return "research"
    if host.endswith("nature.com") and "/articles/" in pathname:
        return "research"
    return "news"


def load_corpus_graph_state(client) -> dict[str, Any]:
    return {
        "corpora": client.list_records("KnowledgeCorpus"),
        "references": client.list_records("Reference"),
        "referenceAttachments": client.list_records("ReferenceAttachment"),
        "importRuns": client.list_records("KnowledgeImportRun"),
    }


def normalize_source_status_filter(value: Any) -> str:
    normalized = str(value or "all").strip().lower()
    if normalized in {"pending", "accepted", "rejected", "archived", "all"}:
        return normalized
    raise ValueError("--status must be pending, accepted, rejected, archived, or all.")


def load_json_file(path: str) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return payload


def write_json_file(path: str, payload: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def require_reference_process_runtime(command_name: str) -> None:
    runtime_role = str(os.environ.get("PAPYRUS_RUNTIME_ROLE") or "").strip().lower()
    if runtime_role and runtime_role not in {"cli", "worker"}:
        raise ValueError(
            f"{command_name} requires utility worker runtime with reachable GROBID service/container. "
            f"Current PAPYRUS_RUNTIME_ROLE={runtime_role!r} is not supported."
        )
    if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        raise ValueError(
            f"{command_name} requires utility worker runtime with reachable GROBID service/container. "
            "API/Lambda runtime is not supported for process commands."
        )


def print_usage() -> None:
    print("Usage: poetry run papyrus <group> <command> [options]")
    print("Python-native: content inspect, content schema-check, content list articles,")
    print("  corpora status/worker-bootstrap/sync-*, references create/process/curate/export commands,")
    print("  assignments list,")
    print("  reviews list|show|raise|answer|withdraw|wait|steering|applied|recipients [--id ID] [--mode flag|soft_review|hard_gate] [--decision approve|acknowledge|reject|feedback] [--feedback T] [--steer adjust|not_this_kind] [--json],")
    print("  automations list|show|runs [--id ID] [--limit N] [--json] / run --id ID [--input JSON] [--dry-run] / create|update --id ID [--title T] [--kind monitor --monitor M --publication P | --on-stage S [--next-stage T] --monitor M --publication P [--max-hops N]] [--procedure KEY] [--input JSON] [--enabled true|false] [--dry-run],")
    print("  relations import-types/backfill, ontology preflight/rank/status/explain/profile/associate/dedupe/recompute-authority/doctor,")
    print("  categories import/export/draft/review/curation-cycle/rebuild-roots commands,")
    print("    note: rebuild-roots + taxonomy discovery run BERTopic clustering;")
    print("    semi-supervised classifier behavior lives in Biblicus topic-classifier train/project,")
    print("  content convert-bodies [--models Item,PublishedItem] [--dry-run | --apply] [--json],")
    print("  content export-published --out DIR [--tenant ID] [--drafts] [--clean] [--allow-empty] [--bucket B] [--auth guest] [--json],")
    print("  content upload-preview --dir DIR [--bucket B] [--prefix preview/] [--json],")
    print("  content project (--all | --listings | --item-pages | --reconcile [--dry-run] [--only SITE_RELATIVE_PREFIX] [--amplify-outputs PATH] | --item <item-id> [--unpublished] | --unpublished-items FILE (a JSON list of source item ids: take their pages off the site in one pass)) [--from-dir CONTENT_DIR (with --all and --out: read Markdown files, no CMS)] [--out DIR] [--static-dir DIR] [--knowledge-dir DIR (read the knowledge snapshot from DIR, not the site store)] [--allow-deletions (let --all or --reconcile delete a large share of the site's pages, or the pages of a published item)] [--bucket B] [--json],")
    print("  content renditions (--backfill | --source <srcPath>) [--dry-run] [--media-bucket B] [--function-name F] [--workers N] [--json]  (signed in with `papyrus login` and no --function-name it needs no AWS login: it asks the site's image function through the editor's own bucket access),")
    print("  content markus-derive (--file article.md | --stdin) [--emit-ir],")
    print("  content adopt-tenant-data --tenant ID [--models A,B] [--apply] [--json]  (dry run unless --apply; adopts pre-tenant rows),")
    print("  content clear-tenant-id --ids A,B [--model Automation] [--apply] [--json]  (dry run unless --apply; on a site with no tenant, removes only the tenantId of the named rows),")
    print("  content backfill-tenant-id --tenant ID [--models A,B] [--apply] [--json]  (dry run unless --apply; stamps tenantId on rows written without one, so the tenantId indexes list them),")
    print("  content import-markus --content-dir DIR [--article-dirs a,b] [--draft-dirs drafts=articles] [--aliases-file F] [--image-source-dir D] [--bucket B] [--tenant ID] [--no-publish] [--force] [--dry-run] [--rebuild-app-id ID] [--json],")
    print("  content publish-gate show | set --approval required|not_required [--dry-run] [--json]  (the site's publish approval setting; default not_required),")
    print("  stories import-translation --story LINEAGE --language TAG --body-file FILE [--front-matter-file FILE] --written-by NAME [--drafting-by-ai] --reason TEXT [--dry-run] [--json]  (attaches finished copy written by a person or another agent as the translation of a published Story: an unpublished version whose every block is pinned to the writer, checked with the parity, glossary and language rules and no model; a copy that does not line up block for block, or changes a link, credit or figure, is refused; an error finding leaves its checked-against-the-original step open; docs/story-translation-procedure.md),")
    print("  stories correct-translation --story LINEAGE --language TAG --edits-file FILE --edited-by PERSON --reason TEXT [--author-kind person|agent] [--approved-by PERSON] [--publish [--verify]] [--dry-run] [--json]  (saves a correction of a translation as a new version whose edited blocks are pinned to the person (--author-kind agent leaves them the machine's); FILE is [{\"from\": \"old\", \"to\": \"new\"}]; the approver is metadata only; docs/story-translation-procedure.md),")
    print("  stories measure-text [--story LINEAGE] [--body-file FILE] [--front-matter-file FILE] [--language TAG] [--json]  (read only; size, structure, sourcing and change from Humanus: guidance, never a limit; a draft with no --story needs --language; docs/editorial-checks.md),")
    print("  content publish|unpublish (--id <item-id> | --slug <slug> [--section <s>]) [--dry-run] [--no-trigger] [--rebuild-app-id ID] [--rebuild-branch B] [--json]  (several --id, or --batch, publish them as one batch in the signed-in lane: every version is saved, each page build is queued without starting one, and the site builds the queue once under one hold of the projection lease, so a backfill never fights a deploy; s3-projection sites also project the pages; the kind and the content-actions function come from amplify_outputs.json, PAPYRUS_PUBLICATION_KIND and PAPYRUS_CONTENT_ACTIONS_FUNCTION override; with no function it runs locally; signed in with `papyrus login` it asks the newsroom's publishItem/unpublishItem mutation instead; each stage (saved, projected, cache invalidated, publicly verified) is reported on its own, --verify [--verify-seconds N] waits for the public page, and the exit code names the failed stage: 1 save, 3 checklist open (--json lists openSteps), 4 page not built, 5 page still building, 6 cache not purged, 7 public page stale (docs/site-hosting.md); publish refuses a placeholder draft-<section>-<hash> slug: run `stories update` first; a translation (`<story>--<language>`) publishes only while its original is published, and a held one only after a person answers its review request: docs/story-translation-procedure.md),")
    print("  content rebuild (--reader | --staging) [--app-id ID] [--branch B],")
    print("  and renderers markus-build (--content web/content --out web/dist --theme hackerman)")
