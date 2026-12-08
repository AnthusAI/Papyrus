"""The ``papyrus stories`` commands."""
from ..command_registry import (
    OPERATOR_WRITE, Former, Group, Verb, ID, QUERY, REV_FLAGS, PAGE_HELP, STALE,
)

GROUP = Group("stories", "Editorial & Visuals", "Stories: read, write, check, link, rate, schedule and publish.",
              ("Discover", "Write & Edit", "Checklist & Links", "Publish & Lifecycle"), cli_migrated=True)

VER_FLAGS = {"expectedCurrentVersionId": "version-id"}
VERSION_NOTE = "--version-id is the current version-id that stories show printed; a stale one is refused, so read the Story again and retry."
READ_BEFORE_WRITING = "Read the Story with stories show first: it prints the version-id and revision this command must quote."

VERBS: tuple[Verb, ...] = (
    Verb("stories:show", "stories", "show", "Discover", "Read a Story's current version, or one saved version.",
         "Read the current version of a Story: its editorial metadata, linked References and Concepts, rating signals and schedule. --version N reads the text of saved version N instead. "
         "--bucket day, week or none sets the rolling window the signals are counted in. The version-id and revision it prints are what the write commands must quote.",
         ("papyrus stories show story-1", "papyrus stories show story-1 --version 3", "papyrus stories show story-1 --bucket week"), positionals=(ID,)),
    Verb("stories:versions", "stories", "list-versions", "Discover", "List a Story's saved versions without their text.",
         "List every saved version of a Story: who saved it, when, why and where the Story stood, without the text. Read one version's text with stories show --version N.",
         ("papyrus stories list-versions story-1",), positionals=(ID,)),
    Verb("stories:list-localizations", "stories", "list-localizations", "Discover", "List a Story's translations, one row for each enabled language.",
         "For each language the site translates into: whether a translation is requested, the request's state and the source version it names, the translation's version-id and status, and whether it is up to date with the published text.",
         ("papyrus stories list-localizations story-1",), positionals=(ID,)),
    # --- Write & Edit ---------------------------------------------------------------------------------------------------------------------------
    Verb("stories:create", "stories", "create", "Write & Edit", "Create a Story at the idea, assignment or reporting stage.",
         "Create a new Story and its checklist; it always makes a new one, so search first. --type sets the Story type (article, post); without it the site's default applies. "
         "--section names the section by id, slug or name. --stage is idea (the default), assignment or reporting. --summary is one line about the Story. "
         "--reference is the id of the Reference the Story is based on; it is linked as based_on. --with-assignment also opens a reporting assignment for it; if that fails the Story and its reference stay and the answer says so. "
         "--type is checked against the site's types where the site's projection.json can be read (run from the site checkout or set PAPYRUS_SITE_STATIC_DIR). Prints the new Story's id, version-id and revision, then the next step.",
         ('papyrus stories create --title "School board votes on budget" --section news --reference ref-1', 'papyrus stories create --title "Council vote" --with-assignment')),
    Verb("stories:save-draft", "stories", "save-revision", "Write & Edit", "Save a new version of a Story's text.",
         "Save a new immutable version of a Story. --version-id is the current version-id that stories show printed; if the Story has changed since, the save is refused as a stale revision, so read the Story again and retry. --reason says why the text changed. Give the Markdown in the tool's body field rather than the command line. --front-matter replaces the YAML front matter. A Story whose text has pictures cannot be revised this way.",
         ('papyrus stories save-revision story-1 --version-id v-3 --reason "Tighten the opening"',), positionals=(ID,), flags=REV_FLAGS, body="body"),
    Verb("stories:save-revision-from-files", "stories", "save-revision-from-files", "Write & Edit", "Save a new version of a Story from a body file and a folder of pictures.",
         "Save a new version from the Markdown in the body (on the command line, --body-file PATH) and upload the pictures it names from the folder --images, as the newsroom editor's Insert image does: "
         "the stored paths replace the local ones in the body, and a figure with no dark picture is refused where the site requires one. The version is saved with a measurement of its size, structure and sourcing, then checked. "
         "--version-id is the current version-id that stories show printed; a stale one is refused before anything is uploaded. --advance moves the Story to the next stage with the save; --stage names one. "
         "Runs only with AWS credentials (papyrus --auth iam): the pictures are written to the site's storage.",
         ('papyrus stories save-revision-from-files story-1 --version-id v-3 --reason "Add the cover" --images ./pictures',),
         positionals=(ID,), flags=VER_FLAGS, body="body", lane=OPERATOR_WRITE),
    Verb("stories:update", "stories", "update", "Write & Edit", "Change a Story's title, blurb, slug, section or type.",
         f"Save a new version that changes only the fields given (at least one): --title, --subtitle and --blurb go in the front matter; --slug is lowercase words joined by hyphens and must be free in the section; --section is an id, slug or name; --type is the Story type. "
         f"A published Story gets a new draft: its address moves only when that draft is published. {STALE}",
         ('papyrus stories update story-1 --version-id v-3 --revision \'["2026-12-07T10:00:00Z",null]\' --slug school-board-budget',), positionals=(ID,), flags=REV_FLAGS),
    Verb("stories:set-stars", "stories", "set-rating", "Write & Edit", "Rate a Story from 1 to 5 stars.",
         f"Set a Story's star rating, recorded as the person you are signed in as. --dry-run checks the version and revision and says what would change without writing. --agent NAME records which agent made the rating ({{person}} via cli (NAME)). {STALE} A rating is removed with stories clear-rating.",
         ("papyrus stories set-rating story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --stars 3", "papyrus stories set-rating story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --stars 4 --agent Claude --dry-run"),
         positionals=(ID,), flags={**REV_FLAGS, "agentLabel": "agent"}),
    Verb("stories:clear-rating", "stories", "clear-rating", "Write & Edit", "Remove a Story's star rating.",
         f"Remove the Story's rating, who rated it and when, through the same conditional write as set-rating. {STALE}",
         ("papyrus stories clear-rating story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]'",), positionals=(ID,), flags=REV_FLAGS),
    Verb("stories:localize", "stories", "localize", "Write & Edit", "Ask for a translation of a published Story.",
         "Ask for a translation of the Story's published text into one enabled language. This writes the request for the newest published version; the site's own runner then translates it and saves an unpublished translation, which this command never publishes. "
         "Asking again refreshes the request to the newest published text. A Story that is not published, or a language the site does not translate into, is refused. Follow it with stories list-localizations.",
         ("papyrus stories localize story-1 --language es-419",), positionals=(ID,)),
    # --- Checklist & Links ----------------------------------------------------------------------------------------------------------------------
    Verb("stories:evidence", "stories", "list-evidence", "Checklist & Links", "List the evidence linked to a Story.",
         f"List the evidence linked to a Story. {PAGE_HELP}", ("papyrus stories list-evidence story-1 --limit 20",), positionals=(ID,)),
    Verb("stories:next", "stories", "next-steps", "Checklist & Links", "Show where a Story stands in its procedure and what is next.",
         "Show each step of the procedure with its state, the next step, and under suggest the exact command that does each step still to do. A value only you know (a reason, the stars, your findings) is listed under needs and is not guessed. --verbose adds each step's role and status.",
         ("papyrus stories next-steps story-1", "papyrus stories next-steps story-1 --verbose"), positionals=(ID,)),
    Verb("stories:complete-step", "stories", "complete-step", "Checklist & Links", "Mark one step of a Story's checklist.",
         "Mark the checklist step named by --step (a name stories next-steps prints) as done (the default), skipped or not_applicable, and record who did it and when. A skipped or not-applicable step needs --reason; a review step needs --note with the findings to be done. "
         "An agent closes a review of people only on a person's instruction: --on-instruction-of names the person and --quote gives their words, both recorded with the change; without them it is refused. --evidence names what proves the step.",
         ('papyrus stories complete-step story-1 --step review_search --note "Title and dek read well in a result"',), positionals=(ID,)),
    Verb("stories:link-reference", "stories", "link-reference", "Checklist & Links", "Link a Reference to a Story with a role.",
         "Link the Reference --reference (its id) to the Story as consulted, cited or based_on (--role). Linking again changes the role, except that based_on is never weakened. --citation-key sets the key the text cites it by; --note says why.",
         ("papyrus stories link-reference story-1 --reference ref-9 --role cited --citation-key smith2026",), positionals=(ID,)),
    Verb("stories:unlink-reference", "stories", "unlink-reference", "Checklist & Links", "Take a Reference link back from a Story.",
         "Take the link between the Story and the Reference --reference back. The link is kept as superseded and is written again if you link the pair again. A link that is not there is reported and nothing changes.",
         ("papyrus stories unlink-reference story-1 --reference ref-9",), positionals=(ID,)),
    Verb("stories:link-concept", "stories", "link-concept", "Checklist & Links", "Tag a Story with an accepted Concept.",
         "Tag the Story with the accepted Concept --concept, found exactly by node key, hashtag, name or alias; a Concept is never created here. A tag that exists, or one a person rejected, is reported and nothing is written. A published Story's page is re-rendered with no purge; it shows within about five minutes.",
         ('papyrus stories link-concept story-1 --concept "School boards" --note "The Story is about the board"',), positionals=(ID,)),
    Verb("stories:unlink-concept", "stories", "unlink-concept", "Checklist & Links", "Take a Concept tag back from a Story.",
         "Take back the tag between the Story and the Concept --concept (found exactly, as when tagging). The tag is kept as superseded; a tag that is not there is reported and nothing changes.",
         ('papyrus stories unlink-concept story-1 --concept "School boards"',), positionals=(ID,)),
    Verb("stories:link-story", "stories", "link-story", "Checklist & Links", "Link a Story to another Story (see also).",
         "Link the Story to the Story --to (an id or slug) for the See also block. The link goes both ways, so one that exists in either direction is reported and nothing is written. A target that is not published gets a warning: the public block shows published Stories only.",
         ("papyrus stories link-story story-1 --to story-2 --note \"Earlier coverage\"",), positionals=(ID,)),
    Verb("stories:unlink-story", "stories", "unlink-story", "Checklist & Links", "Take a see-also link between two Stories back.",
         "Take back the see-also link between the Story and the Story --to. A link that is not there is reported and nothing changes.",
         ("papyrus stories unlink-story story-1 --to story-2",), positionals=(ID,)),
    # --- Publish & Lifecycle --------------------------------------------------------------------------------------------------------------------
    Verb("stories:schedule-publish", "stories", "schedule-publish", "Publish & Lifecycle", "Schedule a Story's version to publish at a time.",
         f"Pin the version --version-id to a time (--at) when it is published by the normal publish path, once. A time without an offset is read in the publication's time zone; a time that does not exist there is refused. A newer version saved first blocks the schedule. {VERSION_NOTE}",
         ('papyrus stories schedule-publish story-1 --version-id v-3 --at "2026-12-09 09:00"',), positionals=(ID,), flags=VER_FLAGS),
    Verb("stories:cancel-schedule", "stories", "cancel-schedule", "Publish & Lifecycle", "Remove a Story's schedule.",
         "Remove the schedule of every version of the Story. A Story with no schedule is reported and nothing changes.",
         ("papyrus stories cancel-schedule story-1",), positionals=(ID,)),
    Verb("stories:request-publish", "stories", "request-publish", "Publish & Lifecycle", "Ask a person to approve publishing a Story.",
         f"Request a person's approval to publish the Story. Nothing is published until that person approves. {VERSION_NOTE}",
         ("papyrus stories request-publish story-1 --version-id v-3",), positionals=(ID,), flags=VER_FLAGS),
    Verb("stories:publish", "stories", "publish", "Publish & Lifecycle", "Publish a Story's current version once a person has approved it.",
         f"Publish the current version. Where the site needs a person's approval, the approval is checked first: a command line or an agent never approves its own publish, so the answer is approval-required with the request to make (stories request-publish). "
         f"The data is saved at once and the pages are built in the background. {VERSION_NOTE}",
         ("papyrus stories publish story-1 --version-id v-3",), positionals=(ID,), flags=VER_FLAGS),
    Verb("stories:unpublish", "stories", "unpublish", "Publish & Lifecycle", "Take a published Story's page down.",
         "Take the published version's page down and have the site project the pages away; every version stays and the Story can be published again. --version-id is the version that is published now (stories list-versions shows it); --reason says why and is recorded. Removing a Story from the site for good is stories retire or stories delete.",
         ('papyrus stories unpublish story-1 --version-id v-3 --reason "Correction pending"',), positionals=(ID,), flags=VER_FLAGS),
    Verb("stories:refresh-page", "stories", "refresh-page", "Publish & Lifecycle", "Make a Story's page show its latest text now.",
         "Re-render the Story's page and the index pages that list it, then purge them from the edge cache, so an edit shows now instead of when the cache expires. More than five paths are a dry run until you repeat the command with --confirm.",
         ("papyrus stories refresh-page story-1", "papyrus stories refresh-page story-1 --confirm"), positionals=(ID,)),
    Verb("stories:move-stage", "stories", "move-stage", "Publish & Lifecycle", "Move a Story to another board stage.",
         f"Move the Story to the board stage --stage (idea, assignment, reporting, copywriting, illustration, typesetting or held) and record who moved it and why. Publishing, spiking and retiring are their own commands. {STALE}",
         ("papyrus stories move-stage story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --stage copywriting --reason \"Reporting is done\"",),
         positionals=(ID,), flags=REV_FLAGS),
    Verb("stories:spike", "stories", "spike", "Publish & Lifecycle", "Spike a Story that is not published.",
         f"Move a Story that is not published to the spiked stage, with the reason recorded. A published Story is refused: unpublish it first. {STALE}",
         ("papyrus stories spike story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --reason \"Not enough sources\"",), positionals=(ID,), flags=REV_FLAGS),
    Verb("stories:retire", "stories", "retire", "Publish & Lifecycle", "Take a published Story down and redirect its address to another Story.",
         f"Unpublish the Story, move it to the retired stage and redirect every address it was served at (301) to the published Story --redirect-to. The target must be published and not itself retired. Announcements about the Story are withdrawn; every version stays. {STALE}",
         ("papyrus stories retire story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --redirect-to story-2 --reason \"Merged into story-2\"",), positionals=(ID,), flags=REV_FLAGS),
    Verb("stories:delete", "stories", "delete", "Publish & Lifecycle", "Delete a Story that is not published, with all its records.",
         f"Delete a Story for good. It is refused while the Story is published (unpublish it first), while it has translations, and without --reason. Before anything is removed, who deleted it, why and which versions are written to a record the site keeps. "
         f"Then every version, checklist step, picture row, attachment, relation, translation request and schedule of the Story is deleted, its pages are projected away and its search entry is removed. {STALE}",
         ("papyrus stories delete story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --reason \"Duplicate of story-2\"",), positionals=(ID,), flags=REV_FLAGS),
)

# Second words of the old stories dispatch that the grammar does not replace yet. They are reached as before until their own migration.
LEGACY_ROUTES = (
    "pull", "suggest-links", "suggest-associations", "check-links", "note", "agent-note", "checklist-backfill", "lens-check", "fact-check", "measure",
    "outline", "draft", "fire-triggers", "assign-research", "repair-versions", "head-index", "languages", "decks", "correct-translation", "import-translation",
    "import-edition", "backfill-published-dates", "repair-image-paths", "schedule-suggest", "schedule-list", "restore", "localize-all",
)

FORMER = (
    Former("stories save-version", ("stories save-revision", "stories save-revision-from-files")),
    Former("stories save-draft", ("stories save-revision",)),
    Former("stories set-stars", ("stories set-rating", "stories clear-rating")),
    Former("stories versions", ("stories list-versions",)),
    Former("stories next", ("stories next-steps",)),
    Former("stories evidence", ("stories list-evidence",)),
    Former("stories move", ("stories move-stage", "stories spike")),
    Former("stories step", ("stories complete-step",)),
    Former("stories set-slug", ("stories update",)),
    Former("stories set-type", ("stories update",)),
    Former("stories schedule", ("stories schedule-publish", "stories cancel-schedule")),
    Former("stories withdraw", ("stories unpublish",)),
)


# --- text output -----------------------------------------------------------------------------------------------------------------------------------

def _cell(value) -> str:
    return " ".join(str(value if value is not None else "").split())


def _console_rows(command: str, lineage: str, version_id: str, note: str) -> list[str]:
    """The console link of the version a command worked on, or one row saying the console address is unknown (never a guess, never a lost result)."""
    from ..console_links import console_row_lines, story_links

    return console_row_lines("stories", command, lambda base: story_links(base, lineage, version_id, note))


def _type_note(command: str, arguments: dict) -> list[str]:
    """A ``--type`` that could not be checked says so (a site's list is read from its checkout), so a person is not told it was validated."""
    from ..story_types import offered_story_types

    name = arguments.get("type")
    if not name or offered_story_types():
        return []
    return [f"stories\t{command}\tnote\t{name} was not checked against the site's list of types (run from the site checkout or set PAPYRUS_SITE_STATIC_DIR)"]


def _follow_up_lines(result: dict) -> list[str]:
    from ..story_next_commands import follow_up_lines

    return follow_up_lines(result)


def _create_lines(result: dict, arguments: dict) -> list[str]:
    lineage, version = result["lineageId"], result["versionId"]
    lines = [*_type_note("create", arguments), "\t".join(["stories", "create", "created", version]), "\t".join(["stories", "create", "lineage", lineage]),
             *_console_rows("create", lineage, version, "editor page of the first version")]
    reference = result.get("reference")
    if reference and reference.get("error"):
        lines.append(f"stories\tcreate\tnot attached\t{arguments.get('reference')}\t{reference['error']}")
    elif reference:
        lines.append(f"stories\tcreate\tbased on\t{reference['referenceLineageId']}")
    assignment = result.get("assignment")
    if assignment and assignment.get("created"):
        lines.append("\t".join(["stories", "create", "assignment", assignment["id"], assignment["assignmentTypeKey"]]))
    elif assignment:
        lines.append(f"stories\tcreate\tsummary\tStory created (lineage {lineage}); assignment NOT created: {assignment['error']}")
        lines.append(f"stories\tcreate\tretry\t{assignment['retry']}")
    return [*lines, *_follow_up_lines(result)]


def _update_lines(result: dict, arguments: dict) -> list[str]:
    import json

    return [*_type_note("update", arguments), json.dumps(result, indent=2, ensure_ascii=False, default=str)]


def _move_stage_lines(result: dict, arguments: dict) -> list[str]:
    lineage = result.get("lineageId") or arguments.get("lineageId", "")
    return ["\t".join(["stories", "move-stage", lineage, str(result.get("stage")), "write"]),
            "\t".join(["stories", "move-stage", "moved" if result.get("changed") else "unchanged", str(result.get("from")), str(result.get("stage"))]), *_follow_up_lines(result)]


def _save_from_files_lines(result: dict, arguments: dict) -> list[str]:
    lineage = result["lineageId"]
    return ["\t".join(["stories", "save-revision-from-files", lineage, f"version {result['versionNumber']}", result["versionId"]]),
            *_console_rows("save-revision-from-files", lineage, result["versionId"], f"editor page of the version just saved (version {result['versionNumber']})"),
            *(f"stories\tsave-revision-from-files\twarning\t{warning}" for warning in result.get("warnings") or []), *_follow_up_lines(result)]


def _show_lines(result: dict, arguments: dict) -> list[str]:
    story = result["story"]
    lineage = story.get("lineageId") or arguments.get("lineageId", "")
    title = story.get("headline") or story.get("title") or ""
    if arguments.get("version") is not None:
        return ["\t".join(["stories", "show", lineage, _cell(title), f"version {story.get('versionNumber')}", f"id {story.get('id')}"]), "", story.get("bodyMarkus") or ""]
    lines = ["\t".join(["stories", "show", lineage, _cell(title), f"stage {story.get('stage')}", f"status {story.get('status')}", f"stars {story.get('starRating') or 0}",
                        f"version-id {story.get('id')}", f"revision {story.get('revision')}"])]
    signal = result.get("signals")
    if signal:
        lines.append("\t".join(["stories", "show", "signals", f"type {signal['type']}", f"section {signal['section']}", f"bucket {signal['bucket']}", f"stars {signal['stars']}",
                                f"source {signal['source']}", f"votes {signal['votes']}", f"words {signal['words']}", f"published {signal['published']}"]))
    for row in result.get("schedule") or []:
        lines.append("\t".join(["stories", "show", "schedule", _cell(row.get("state")), f"version {row.get('versionNumber')}", f"publish at {row.get('scheduledPublishAt') or row.get('at')} (UTC)",
                                _cell(row.get("note") or row.get("notes") or "")]))
    if result.get("scheduleNote"):
        lines.append(f"stories\tshow\tschedule\tunavailable\t{_cell(result['scheduleNote'])}")
    lines += _console_rows("show", lineage, story["id"], f"editor page of the current version (version {story.get('versionNumber')})")
    links = story.get("links") or {}
    for reference in links.get("references") or []:
        lines.append("\t".join(["stories", "show", "reference", _cell(reference.get("referenceLineageId")), _cell(reference.get("role")), _cell(reference.get("citationKey")), _cell(reference.get("title"))]))
    for concept in links.get("concepts") or []:
        lines.append("\t".join(["stories", "show", "concept", _cell(concept.get("conceptLineageId")), _cell(concept.get("name"))]))
    if result.get("newsroom"):
        from ..story_commands import story_show_rows

        lines += story_show_rows(result["newsroom"])
    return lines


def _versions_lines(result: dict, arguments: dict) -> list[str]:
    return ["\t".join(["stories", "list-versions", str(version.get("versionNumber")), str(version.get("versionState")), str(version.get("versionCreatedAt") or version.get("updatedAt") or ""),
                       str(version.get("versionCreatedBy") or ""), _cell(version.get("changeReason")), str(version["id"])]) for version in result["versions"]]


def _next_lines(result: dict, arguments: dict) -> list[str]:
    procedure = result["procedure"]
    lineage = arguments.get("lineageId", "")
    lines = [f"stories\tnext-steps\t{lineage}\tstage {procedure['stage']}"]
    for step in procedure["steps"]:
        lines.append("\t".join(["step", step["key"], step["state"], _cell(step["title"]), "optional" if step.get("optional") else "required"]))
    following = procedure.get("next")
    lines.append(f"next\t{following['key']}\t{_cell(following['title'])}" if following else "next\tnothing: every live step is closed")
    for suggestion in result.get("suggest") or []:
        needs = "".join(f"\tadd {flag} ({words})" for flag, words in (suggestion.get("needs") or {}).items())
        body = "\tgive the Markdown with --body-file" if suggestion.get("body") else ""
        lines.append(f"suggest\t{suggestion.get('step') or 'stage'}\t{suggestion['command']}{needs}{body}")
    return lines


def _rating_lines(result: dict, arguments: dict) -> list[str]:
    word = "clear-rating" if arguments.get("stars") is None and "expectedRevision" in arguments and "stars" not in arguments else "set-rating"
    return ["\t".join(["stories", word, result["lineageId"], f"previous {result['previous']}", f"stars {result['stars']}", "write" if result["applied"] else "dry-run: nothing sent"])]


TEXT_RENDERERS = {
    "stories create": _create_lines,
    "stories update": _update_lines,
    "stories move-stage": _move_stage_lines,
    "stories save-revision-from-files": _save_from_files_lines,
    "stories show": _show_lines,
    "stories list-versions": _versions_lines,
    "stories next-steps": _next_lines,
    "stories set-rating": _rating_lines,
    "stories clear-rating": _rating_lines,
}
