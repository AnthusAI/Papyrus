"""`papyrus stories schedule-publish` and `papyrus stories schedule-list` (docs/scheduled-publishing.md). Both ask the site's ``scheduleItem`` mutation to run an operation of
``story_schedule.OPERATIONS``, the table the console and the MCP tools use too."""

from __future__ import annotations

import json
from typing import Any

from .graphql_authoring import create_authoring_client
from .options import normalize_string, parse_options
from .story_schedule import call_remote, refused_message


def _when(entry: dict[str, Any]) -> str:
    return f"{entry.get('label') or entry.get('scheduledPublishAt')} ({entry.get('scheduledPublishAt')})" if entry.get("label") else str(entry.get("scheduledPublishAt"))


def schedule_line(entry: dict[str, Any]) -> list[str]:
    """The columns that describe one schedule, after ``stories <command> <verb> <lineage>``."""
    columns = [str(entry.get("title") or ""), f"version {entry.get('versionNumber')}", str(entry.get("state")), _when(entry), f"by {entry.get('scheduledBy') or 'unknown'}"]
    if entry.get("message"):
        columns.append(str(entry["message"]))
    return columns


def stories_schedule_suggest(flags: list[str]) -> None:
    """papyrus stories schedule-suggest [--story LINEAGE] [--json]

    Read only. The next time to schedule a Story, learned from the publication's own history of first publications: the earliest hour after now and after the latest
    scheduled time plus the mean gap between first publications, in the hour of the following day the publication has used most. --story leaves that Story's own schedule
    out. A publication with no publishing history has no suggestion and the command says so."""
    options = parse_options(flags)
    story = normalize_string(options.get("story"))
    client, _ = create_authoring_client()
    response = call_remote(client, "schedule_suggest", {"storyLineageId": story} if story else {})
    if response.get("ok") is False:
        raise ValueError(f"stories schedule-suggest refused: {refused_message(response)}")
    if options.get("json"):
        print(json.dumps(response, indent=2))
        return
    suggestion = response.get("suggestion")
    if not suggestion:
        print("\t".join(["stories", "schedule-suggest", "none", str(response.get("reason") or "")]))
        return
    print("\t".join(["stories", "schedule-suggest", str(suggestion.get("label")), str(suggestion.get("at")),
                     f"from {suggestion.get('publications')} first publications, a mean gap of {suggestion.get('meanGapHours')} hours"]))


def stories_schedule_list(flags: list[str]) -> None:
    """papyrus stories schedule-list [--story LINEAGE] [--from TIME] [--to TIME] [--state scheduled|publishing|blocked|overdue ...] [--json]

    Read only. The Story's schedule (--story) or every schedule of the site between --from and --to (inclusive; both optional), soonest first, from the schedule index:
    one line each with the Story, version, state, time and who scheduled it. State `overdue` is a version whose time has passed and that has not published; `blocked`
    is one a newer version superseded. TIME is read as `schedule --at` reads it."""
    from .options import parse_repeated_option

    options = parse_options(flags)
    arguments: dict[str, Any] = {}
    for flag, name in (("story", "storyLineageId"), ("from", "from"), ("to", "to")):
        if normalize_string(options.get(flag)):
            arguments[name] = normalize_string(options.get(flag))
    states = parse_repeated_option(flags, "state")
    if states:
        arguments["states"] = list(states)
    client, _ = create_authoring_client()
    response = call_remote(client, "schedule_list", arguments)
    if response.get("ok") is False:
        raise ValueError(f"stories schedule-list refused: {refused_message(response)}")
    if options.get("json"):
        print(json.dumps(response, indent=2))
        return
    for entry in response.get("schedules") or []:
        print("\t".join(["stories", "schedule-list", str(entry.get("lineageId")), *schedule_line(entry)]))
    print(f"stories\tschedule-list\t{len(response.get('schedules') or [])} schedules\tnow {response.get('now')}\tpublication time zone {response.get('timeZone') or 'not set'}")
