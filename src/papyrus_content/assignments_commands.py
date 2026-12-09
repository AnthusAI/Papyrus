from __future__ import annotations

import json

from .assignments_workflow import (
    apply_reporting_packet,
    apply_research_packet,
    backfill_content_items,
    backfill_section_indexes,
    demote_undrafted_content_items,
    migrate_content_item_stages,
    build_assignment_context,
    copywriting_output,
    create_reporting_assignment,
    create_research_assignment,
    intake_research_packet_proposals,
    list_assignment_events,
    list_assignment_research_packets,
    list_assignments_for_object,
    mutate_assignment,
    orphan_research_packets,
    process_assignment_queue,
    review_reporting_packet,
    run_copywriting_assignment,
    run_reporting_assignment,
    run_research_assignment,
    run_story_cycle,
    story_cycle_output,
)
from .multi_search_research import research_multi_command
from .tavily_deep_research import poll_tavily_deep_research_command, run_tavily_deep_research
from .automatic_assignments import (
    apply_automatic_assignment_cleanup,
    plan_automatic_assignment_cleanup,
)
from .graphql_authoring import create_authoring_client
from .options import normalize_string, parse_options, resolve_mutation_apply


def operator_assignments_list(client, *, queue=None, status=None, assignment_type=None, section=None) -> dict:
    from .assignments_workflow import assignment_section_key, assignment_sort_key

    assignments = client.list_records("Assignment")
    if queue:
        assignments = [row for row in assignments if row.get("queueKey") == queue]
    if status:
        assignments = [row for row in assignments if row.get("status") == status]
    if assignment_type:
        assignments = [row for row in assignments if row.get("assignmentTypeKey") == assignment_type]
    if section:
        assignments = [row for row in assignments if assignment_section_key(row) == section]
    assignments.sort(key=assignment_sort_key)
    return {"assignments": [{"status": row.get("status"), "id": row.get("id"), "assignmentTypeKey": row.get("assignmentTypeKey"), "queueKey": row.get("queueKey"),
                             "section": assignment_section_key(row) or "", "title": row.get("title")} for row in assignments]}


def assignments_list_rows(result: dict) -> list[str]:
    return [f"{row['status']}\t{row['id']}\t{row['assignmentTypeKey']}\t{row['queueKey']}\tsection={row['section']}\t{row['title']}" for row in result["assignments"]]


def operator_assignment_show(client, assignment_id: str) -> dict:
    """The Assignment's status, type, section, Story and who holds it, its direction (what it asks for, whole), then its events, newest last.

    The direction is the text the editor wrote when assigning the work. It lives in the Assignment's metadata attachment."""
    from .assignments import assignment_metadata
    from .assignments_workflow import assignment_section_key, read_assignment_events

    assignment = client.get_record("Assignment", assignment_id)
    if not assignment:
        raise ValueError(f"Assignment not found: {assignment_id}")
    fields = [[label, value] for label, value in (
        ("status", assignment.get("status")), ("type", assignment.get("assignmentTypeKey")), ("title", assignment.get("title")),
        ("queue", assignment.get("queueKey")), ("section", assignment_section_key(assignment)),
        ("story", assignment.get("contentItemLineageId") or assignment.get("itemLineageId")), ("priority", assignment.get("priority")),
        ("held by", assignment.get("assigneeKey")),
        ("created", assignment.get("createdAt")), ("updated", assignment.get("updatedAt"))) if value not in (None, "")]
    direction = assignment_metadata(client, assignment).get("direction")
    events = read_assignment_events(client, assignment_id)
    return {"id": assignment_id, "fields": fields, "direction": direction if isinstance(direction, str) and direction.strip() else None,
            "events": [{"createdAt": str(event.get("createdAt") or ""), "eventType": event.get("eventType") or "",
                        "transition": f"{event.get('fromStatus') or ''}->{event.get('toStatus') or ''}", "note": event.get("note") or ""} for event in events]}


def assignment_show_rows(result: dict) -> list[str]:
    assignment_id = result["id"]
    rows = [f"assignments\tshow\t{assignment_id}\t{label}\t{value}" for label, value in result["fields"]]
    if result["direction"]:
        rows += [f"assignments\tshow\t{assignment_id}\tdirection\t{line.rstrip().replace(chr(9), ' ')}"
                 for line in result["direction"].replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    rows += ["\t".join([event["createdAt"], event["eventType"], event["transition"], event["note"]]) for event in result["events"]]
    rows.append(f"assignments\tevents\t{assignment_id}\t{len(result['events'])}")
    return rows


def assignments_create_research(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    result = create_research_assignment(client, options)
    if options.get("json"):
        print(json.dumps({"ok": True, **result}, indent=2))


def assignments_create_reporting(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    result = create_reporting_assignment(client, options)
    if options.get("json"):
        print(json.dumps({"ok": True, **result}, indent=2))


def assignments_run(argv: list[str]) -> None:
    """``papyrus assignments run <id> [flags]``: run the Assignment by its type. ``<id>`` becomes ``--assignment``; the other flags pass through unchanged.

    research.multi is the multi-search research, research.tavily-deep the Tavily deep research, any other research.* the research run and reporting.* the reporting run. A handoff
    (responsibility.*) is refused: it woke its agent when it was made."""
    flags = list(argv)
    if flags and not flags[0].startswith("--"):
        flags = ["--assignment", flags[0], *flags[1:]]
    options = parse_options(flags)
    assignment_id = normalize_string(options.get("assignment"))
    if not assignment_id:
        raise ValueError("papyrus assignments run needs the Assignment's id: papyrus assignments run <id>.")
    client, _ = create_authoring_client()
    row = client.get_record("Assignment", assignment_id)
    if not row:
        raise ValueError(f"Assignment not found: {assignment_id}")
    type_key = str(row.get("assignmentTypeKey") or "")
    if type_key == "research.multi":
        research_multi_command(flags)
    elif type_key == "research.tavily-deep":
        run_tavily_deep_research(flags)
    elif type_key.startswith("research."):
        run_research_assignment(flags)
    elif type_key.startswith("reporting."):
        run_reporting_assignment(flags)
    elif type_key.startswith("responsibility."):
        raise ValueError("A handoff wakes its agent when it is made; use procedures wake to wake it again.")
    else:
        raise ValueError(f"Assignment {assignment_id} is of type {type_key or 'none'}, which papyrus assignments run does not run.")


def assignments_run_research(flags: list[str]) -> None:
    run_research_assignment(flags)


def assignments_run_tavily_deep_research(flags: list[str]) -> None:
    run_tavily_deep_research(flags)


def assignments_poll_tavily_deep_research(flags: list[str]) -> None:
    poll_tavily_deep_research_command(flags)


def assignments_research_multi(flags: list[str]) -> None:
    research_multi_command(flags)


def assignments_run_reporting(flags: list[str]) -> None:
    run_reporting_assignment(flags)


def assignments_apply_research_packet(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    result = apply_research_packet(client, options)
    if options.get("json"):
        print(json.dumps({"ok": True, **result}, indent=2))


def assignments_apply_reporting_packet(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    result = apply_reporting_packet(client, options)
    if options.get("json"):
        print(json.dumps({"ok": True, **result}, indent=2))


def _assignment_reminder(client, assignment_id: str, apply: bool):
    """The Story procedure reminder for an Assignment that works on a Story; None for a dry run, no Story, or a failure (printed to stderr)."""
    if not apply:
        return None
    from .newsroom_process import reminder_assessment

    try:
        lineage = normalize_string((client.get_record("Assignment", assignment_id) or {}).get("itemLineageId"))
    except Exception as error:
        import sys

        print(f"next\tnot computed\t{type(error).__name__}: {str(error)[:160]}", file=sys.stderr)
        return None
    return reminder_assessment(client, lineage, sync_checklist=True) if lineage else None


def assignments_intake_proposals(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    result = intake_research_packet_proposals(client, options)
    if result.get("citedOnly") and resolve_mutation_apply(options, "assignments process-proposals"):
        from .assignments import assignment_metadata
        from .multi_search_research import take_in_found_references
        from .newsroom_context_pack import PROFILES

        assignment = client.get_record("Assignment", result["assignmentId"]) or {}
        story_lineage = normalize_string(assignment.get("itemLineageId"))
        if story_lineage and normalize_string(assignment_metadata(client, assignment).get("contextProfile")) in PROFILES:
            taken_in = take_in_found_references(client, result["assignmentId"], story_lineage, result,
                                                actor_label=normalize_string(options.get("actor-label")) or "Papyrus content CLI")
            result = {**result, "linkedToStory": taken_in["linked"], "curation": taken_in["curation"]}
    reminder = _assignment_reminder(client, result["assignmentId"], resolve_mutation_apply(options, "assignments process-proposals"))
    if options.get("json"):
        print(json.dumps({"ok": True, **result, **({"next": reminder["next"]} if reminder else {})}, indent=2))
        return
    print(f"assignments\tprocess-proposals\tassignment\t{result['assignmentId']}")
    print(f"assignments\tprocess-proposals\tcatalog\t{result.get('catalogPath')}")
    print(f"assignments\tprocess-proposals\tregistered\t{result.get('registeredReferenceCount')}")
    if result.get("citedOnly"):
        print(f"assignments\tprocess-proposals\tcited-only\t{result.get('consideredSourceCount')} sources in the packet, {result.get('heldReferenceCount')} already held")
    if result.get("linkedToStory") is not None:
        curation = result.get("curation") or {}
        print(f"assignments\tprocess-proposals\tlinked\t{len(result['linkedToStory'])} new links to the Story, {len(curation.get('curated') or [])} curated, {len(curation.get('failed') or [])} not curated")
    if reminder:
        from .newsroom_process import next_lines

        for line in next_lines(reminder):
            print(line)


def assignments_research_intake_now(flags: list[str]) -> None:
    options = parse_options(flags)
    resolve_mutation_apply(options, "assignments process-research-now")
    if not options.get("assignment"):
        raise ValueError("assignments process-research-now requires --assignment <id>.")
    if not options.get("config"):
        raise ValueError("assignments process-research-now requires --config <steering.yml>.")
    if not options.get("corpus-key"):
        raise ValueError("assignments process-research-now requires --corpus-key <key>.")
    research_flags = [
        "--assignment",
        str(options["assignment"]),
        "--corpus-key",
        str(options["corpus-key"]),
        "--research-mode",
        str(options.get("research-mode") or "source_discovery"),
    ]
    if options.get("run-id"):
        research_flags.extend(["--run-id", f"{options['run-id']}-research"])
    run_research_assignment(research_flags)
    client, _ = create_authoring_client()
    intake_result = intake_research_packet_proposals(client, options)
    if options.get("json"):
        print(json.dumps({"ok": True, **intake_result}, indent=2))
        return
    print(f"assignments\tprocess-research-now\tassignment\t{intake_result['assignmentId']}")
    print(f"assignments\tprocess-research-now\tregistered\t{intake_result.get('registeredReferenceCount')}")


def assignments_run_story_cycle(flags: list[str]) -> None:
    run_story_cycle(flags)


def assignments_story_cycle_output(flags: list[str]) -> None:
    story_cycle_output(flags)


def assignments_orphan_research_packets(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    orphan_research_packets(client, options)


def assignments_backfill_section_indexes(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    backfill_section_indexes(client, options)


def assignments_backfill_content_items(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    backfill_content_items(client, options)


def assignments_demote_undrafted_content_items(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    demote_undrafted_content_items(client, options)


def assignments_migrate_content_item_stages(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    migrate_content_item_stages(client, options)


def assignments_for_object(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    list_assignments_for_object(client, options)


def assignments_build_context(flags: list[str]) -> None:
    build_assignment_context(flags)


def assignments_research_packets(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    list_assignment_research_packets(client, options)


def assignments_review_reporting_packet(flags: list[str]) -> None:
    options = parse_options(flags)
    client, auth = create_authoring_client()
    review_reporting_packet(client, auth, options)


def assignments_run_copywriting(flags: list[str]) -> None:
    options = parse_options(flags)
    client, auth = create_authoring_client()
    run_copywriting_assignment(client, auth, options)


def assignments_copywriting_output(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    copywriting_output(client, options)


def assignments_events(flags: list[str]) -> None:
    options = parse_options(flags)
    client, _ = create_authoring_client()
    list_assignment_events(client, options)


def assignments_process_queue(flags: list[str]) -> None:
    options = parse_options(flags)
    client, auth = create_authoring_client()
    process_assignment_queue(client, auth, options)


def assignments_claim(flags: list[str]) -> None:
    mutate_assignment(*create_authoring_client(), "claim", parse_options(flags))


def assignments_release(flags: list[str]) -> None:
    mutate_assignment(*create_authoring_client(), "release", parse_options(flags))


def assignments_complete(flags: list[str]) -> None:
    mutate_assignment(*create_authoring_client(), "complete", parse_options(flags))


def assignments_cancel(flags: list[str]) -> None:
    mutate_assignment(*create_authoring_client(), "cancel", parse_options(flags))


def assignments_reopen(flags: list[str]) -> None:
    mutate_assignment(*create_authoring_client(), "reopen", parse_options(flags))


def assignments_cleanup_automatic(flags: list[str]) -> None:
    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "assignments cleanup-automatic")
    client, _ = create_authoring_client()
    deletions = plan_automatic_assignment_cleanup(
        assignments=client.list_records("Assignment"),
        assignment_events=client.safe_list_records("AssignmentEvent"),
        semantic_relations=client.safe_list_records("SemanticRelation"),
    )
    for model_name in ("Assignment", "AssignmentEvent", "SemanticRelation"):
        count = sum(1 for deletion in deletions if deletion["modelName"] == model_name)
        print(f"assignments\tcleanup-automatic\tplanned\t{model_name}\t{count}")
    for deletion in deletions:
        if deletion["modelName"] == "Assignment":
            print(f"assignment\t{deletion['id']}\t{deletion['assignmentTypeKey']}\t{deletion['status']}\t{deletion['title']}")
    if not apply:
        print("assignments\tcleanup-automatic\tapply\tskipped\tdry run; rerun without --dry-run to delete")
        return
    apply_automatic_assignment_cleanup(client, deletions, actor_label=options.get("actor") or "papyrus-cli")
    print(f"assignments\tcleanup-automatic\tdeleted\t{len(deletions)}")
