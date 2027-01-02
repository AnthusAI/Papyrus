"""The ``papyrus assignments`` commands: work handed to people and agents (PPY-50ce3b).

The status commands (claim, release, complete, cancel, reopen) run for a signed-in editor and for the operator: signed in, each asks the data API's own status mutation; on the
operator lane they write the rows directly.

The editorial verbs (list, show, create) run on the hosted tools too. Every other command this group had is an operator verb that passes the words after it, unparsed, to the
function it always ran; ``--help`` on it prints the text here and runs nothing.
"""
from ._flag_types import COUNT, POSITIVE_COUNT, SWITCH, TEXT, TRUE_OR_FALSE, WHOLE_NUMBER
from ._wrapped import wrapped
from .system import ANALYSIS_PLAN_OPTIONS, ASSIGNMENT_EXECUTION_OPTIONS
from ..command_registry import CLI_ANY, Group, Verb, Positional, RID, PAGE_HELP, OPERATOR_WRITE  # noqa: F401

GROUP = Group("assignments", "Automation", "Work handed to people and agents.", ("Discover", "Create & Run", "Operate"), cli_migrated=True)

STORY = Positional("story", "story")

VERBS: tuple[Verb, ...] = (
    Verb("assignments:list", "assignments", "list", "Discover", "List the Assignments for one Story.",
         f"List the Assignments for the Story named by --story. --status, --type, --queue and --section narrow the list. On the command line with no --story, "
         f"--queue, --status, --type or --section list across the site's queue. On the command line --backend local|cloud picks where to list from for this run (the operator config chooses otherwise); "
         f"the local backend lists the local pod and needs no site, sign-in or AWS credentials. {PAGE_HELP}",
         ("papyrus assignments list --story story-1", "papyrus assignments list --story story-1 --status open --type research.multi"), flags={"storyLineageId": "story"},
         cli_flags={"queue": "queue", "status": "status", "type": "type", "section": "section", "backend": "backend"}),
    Verb("assignments:show", "assignments", "show", "Discover", "Read one Assignment.",
         "Read an Assignment by its id.", ("papyrus assignments show assignment-7",), positionals=(RID,)),
    Verb("assignments:create", "assignments", "create", "Create & Run", "Create research, reporting or handoff work on a Story.",
         "Create an assignment on the Story. --kind research or reporting needs --title; --direction (or the body) tells the researcher what to find or the reporter what to gather, "
         "and --section, --type and --priority place it. --kind handoff asks the agent named by --responsibility to do work on the Story, with the direction as the reason; it wakes "
         "that agent. Run a research or reporting assignment afterwards with assignments run, which is a command-line command.",
         ('papyrus assignments create story-1 --kind research --title "Who owns the old mill" --section news --type research.multi',
          'papyrus assignments create story-1 --kind handoff --responsibility fact-checker'),
         positionals=(STORY,), body="direction"),
)


_EXAMPLE_FLAGS = {
    "run": "assignment-7", "research-multi": "assignment-7 --dry-run", "run-tavily-deep-research": "--assignment assignment-7 --corpus-key news --wait",
    "fact-check": "--message message-3 --format text", "context-pack": "--story story-1 --format text", "process-proposals": "--assignment assignment-7 --dry-run",
    "process-research-now": "--assignment assignment-7 --config corpora/papyrus-steering.yml --corpus-key news --dry-run", "run-story-cycle": "--date 2026-12-08 --topic \"the old mill\" --dry-run",
    "story-cycle-output": "--run-id run-1", "orphan-research-packets": "", "backfill-section-indexes": "--dry-run", "backfill-content-items": "--dry-run", "demote-undrafted-content-items": "--dry-run",
    "cleanup-automatic": "--dry-run", "migrate-content-item-stages": "--dry-run", "for-object": "--kind story --lineage story-1", "process-queue": "--queue research:news:exploratory",
    "build-assignment-agent-context": "--assignment-id assignment-7", "apply-research-packet": "--assignment assignment-7 --research-json packet.json",
    "apply-reporting-packet": "--assignment assignment-7 --reporting-json packet.json", "review-reporting-packet": "--assignment assignment-7 --message message-3 --decision approve",
    "copywriting-output": "", "events": "--assignment assignment-7", "research-packets": "--assignment assignment-7",
}

ASSIGNMENT = {"assignment": TEXT}
DRY_RUN_AND_JSON = {"dry-run": SWITCH, "json": SWITCH}
KNOWLEDGE_SCOPE_OPTIONS = {name: TEXT for name in ("knowledge-include-kinds", "knowledge-exclude-kinds", "knowledge-include-message-kinds", "knowledge-exclude-message-kinds",
                                                     "knowledge-include-assignment-types", "knowledge-exclude-assignment-types")}
PROPOSAL_INTAKE_OPTIONS = {
    "assignment": TEXT, "corpus-key": TEXT, "cited-only": SWITCH, "message": TEXT, "run-id": TEXT, "config": TEXT, "status": TEXT, "reason-code": TEXT, "note": TEXT, "actor": TEXT,
    "actor-label": TEXT, "url-text": TRUE_OR_FALSE, "url-text-max-count": COUNT, "url-text-force": SWITCH, "metadata-from-text": TRUE_OR_FALSE, "metadata-max-count": COUNT,
    "metadata-model": TEXT, "bucket": TEXT, **DRY_RUN_AND_JSON,
}
RESEARCH_MULTI_OPTIONS = {
    "assignment": TEXT, "research-mode": TEXT, "corpus-key": TEXT, "actor-label": TEXT, "model": TEXT, "leave-status": SWITCH, "intake-proposals": TRUE_OR_FALSE, "config": TEXT,
    "status": TEXT, "cited-only": SWITCH, "url-text": TRUE_OR_FALSE, "metadata-from-text": TRUE_OR_FALSE, **DRY_RUN_AND_JSON,
}
TAVILY_START_OPTIONS = {
    "assignment": TEXT, "research-mode": TEXT, "corpus-key": TEXT, "actor-label": TEXT, "intake-proposals": TRUE_OR_FALSE, "config": TEXT, "status": TEXT, "url-text": TRUE_OR_FALSE,
    "metadata-from-text": TRUE_OR_FALSE, "wait": SWITCH, "input": TEXT, "research-questions": TEXT, "tavily-model": TEXT, "tavily-output-length": TEXT, "tavily-include-domains": TEXT,
    "tavily-exclude-domains": TEXT, **DRY_RUN_AND_JSON,
}
TAVILY_POLL_OPTIONS = {"assignment": TEXT, "request-id": TEXT, "task-message-id": TEXT, "max-wait-seconds": COUNT, "actor-label": TEXT, **DRY_RUN_AND_JSON}
RESEARCH_RUN_OPTIONS = {
    "assignment": TEXT, "corpus-key": TEXT, "research-mode": TEXT, "researchMode": TEXT, "run-id": TEXT, "research-questions": TEXT, "question": TEXT, "context-profile": TEXT,
    "max-evidence-items": COUNT, "actor": TEXT, **KNOWLEDGE_SCOPE_OPTIONS, **DRY_RUN_AND_JSON,
}
REPORTING_RUN_OPTIONS = {
    "assignment": TEXT, "corpus-key": TEXT, "run-id": TEXT, "context-profile": TEXT, "actor": TEXT, "source-research-assignment-id": TEXT, "source-research-packet-id": TEXT,
    **KNOWLEDGE_SCOPE_OPTIONS, **DRY_RUN_AND_JSON,
}
ASSIGNMENT_ACTION_OPTIONS = {"assignment": TEXT, "assignee-key": TEXT, "assignee": TEXT, "actor": TEXT, "note": TEXT, "claim-ttl-seconds": WHOLE_NUMBER, "json": SWITCH}
STORY_CYCLE_OPTIONS = {
    "date": TEXT, "topic": TEXT, "category": TEXT, "category-key": TEXT, "corpus-key": TEXT, "coverage-key": TEXT, "sections": TEXT, "section-budgets": TEXT, "run-id": TEXT,
    "through": {"type": "string", "enum": ["plan", "rotating-desk", "research", "reporting"]}, "research-mode": TEXT, "max-parallel-research": WHOLE_NUMBER, "max-parallel-reporting": WHOLE_NUMBER,
    "allow-fallback": SWITCH, "require-agent-success": SWITCH, "refresh-packets": SWITCH, "dry-run": SWITCH, "refresh-forum-kickoff": SWITCH, "refresh-forum": SWITCH, "skip-rotating-desk": SWITCH,
    "select-rotating-desk": SWITCH, "selected-optional-desk": TEXT, "include-optional-desks": SWITCH, "rotating-desk-steering-notes": TEXT, "json": SWITCH,
}


def _queue_options() -> dict:
    return {**ANALYSIS_PLAN_OPTIONS, **ASSIGNMENT_EXECUTION_OPTIONS, "type": TEXT, "queue": TEXT, "section": TEXT, "status": TEXT, "max-count": POSITIVE_COUNT, "assignee": TEXT, "stop-on-error": TRUE_OR_FALSE}


def _operator(words: str, function: str, stage: str, summary: str, help_text: str, *, lane: str, writes: bool, options: dict, required: tuple[str, ...] = (), positionals: tuple[Positional, ...] = ()) -> Verb:
    """A command-line command that checks its line against ``options`` and hands the words after it, unchanged, to the function it always ran."""
    return wrapped("assignments", words, function, stage, summary, help_text, _EXAMPLE_FLAGS.get(words, "--assignment assignment-7"), lane=lane, writes=writes,
                   note=" The words after the command are passed through unchanged; mutations write unless --dry-run is given.", options=options, positionals=positionals, required=required)


_ASSIGNMENT = "assignments_commands:"
_ID = Positional("assignment", "assignment")
VERBS += (
    _operator("run", f"{_ASSIGNMENT}assignments_run", "Create & Run", "Run one research or reporting Assignment.",
              "Run the Assignment named by its id (assignments run <id>): research.multi runs the multi-search research, research.tavily-deep the Tavily deep research, any other research.* the "
              "research run, and reporting.* the reporting run. A handoff (responsibility.*) is not run here: it wakes its agent when it is made; use procedures wake. It takes the flags of the run it chooses.",
              writes=True, lane=OPERATOR_WRITE, options={**RESEARCH_MULTI_OPTIONS, **TAVILY_START_OPTIONS, **RESEARCH_RUN_OPTIONS, **REPORTING_RUN_OPTIONS}, positionals=(_ID,), required=("assignment",)),
    _operator("research-multi", f"{_ASSIGNMENT}assignments_research_multi", "Create & Run", "Run the multi-search research for an Assignment.",
              "Run the multi-search research of the Assignment, and take its proposals in unless --intake-proposals false.", writes=True, lane=OPERATOR_WRITE,
              options=RESEARCH_MULTI_OPTIONS, positionals=(_ID,), required=("assignment",)),
    _operator("run-tavily-deep-research", f"{_ASSIGNMENT}assignments_run_tavily_deep_research", "Create & Run", "Start Tavily deep research for an Assignment.",
              "Start Tavily deep research for the Assignment; --wait polls until it finishes.", writes=True, lane=OPERATOR_WRITE, options=TAVILY_START_OPTIONS, required=("assignment",)),
    _operator("poll-tavily-deep-research", f"{_ASSIGNMENT}assignments_poll_tavily_deep_research", "Create & Run", "Poll a Tavily deep research request and collect its packet.",
              "Poll the Assignment's Tavily deep research request and collect its packet when it has finished.", writes=True, lane=OPERATOR_WRITE, options=TAVILY_POLL_OPTIONS, required=("assignment",)),
    Verb("assignments:apply-research-packet", "assignments", "apply-research-packet", "Create & Run", "Apply a finished research packet to its Story.",
         "Apply a finished research packet (JSON) to the Assignment's Story: an editor's, or an agent's in an editor's session. On the command line give the packet with --body-file packet.json; on the hosted "
         "tools it is the research argument. --research-mode names the mode when the packet does not. This closes the research step of the Story procedure.",
         ('papyrus assignments apply-research-packet assignment-7 --research-mode source_discovery',), positionals=(_ID,), body="research"),
    _operator("apply-reporting-packet", f"{_ASSIGNMENT}assignments_apply_reporting_packet", "Create & Run", "Apply a finished reporting packet to its Story.",
              "Apply the reporting packet in --reporting-json (a file or JSON text) to the Assignment's Story.", writes=True, lane=OPERATOR_WRITE,
              options={"assignment": TEXT, "reporting-json": TEXT, "id": TEXT, "actor-label": TEXT, **DRY_RUN_AND_JSON}, required=("assignment", "reporting-json")),
    _operator("review-reporting-packet", f"{_ASSIGNMENT}assignments_review_reporting_packet", "Create & Run", "Review a reporting packet with a model before it is applied.",
              "Record a decision on the reporting packet Message of an Assignment.", writes=True, lane=OPERATOR_WRITE,
              options={"assignment": TEXT, "message": TEXT, "target-item": TEXT, "actor-label": TEXT, "decision": TEXT, "note": TEXT, "dry-run": SWITCH}, required=("assignment", "message")),
    _operator("run-copywriting", f"{_ASSIGNMENT}assignments_run_copywriting", "Create & Run", "Run the copywriting step of an Assignment.",
              "Run the copywriting step of the Assignment from its source reporting packet.", writes=True, lane=OPERATOR_WRITE,
              options={"assignment": TEXT, "message": TEXT, "actor-label": TEXT, "dry-run": SWITCH}, required=("assignment",)),
    _operator("copywriting-output", f"{_ASSIGNMENT}assignments_copywriting_output", "Create & Run", "Show what a copywriting run produced.",
              "Show what the copywriting run of one Assignment, or of every copywriting Assignment, produced.", writes=False, lane=OPERATOR_WRITE, options={"assignment": TEXT, "json": SWITCH}),
    _operator("fact-check", "multi_search_research:fact_check_command", "Create & Run", "Check the claims of a research packet against its sources (read only).",
              "Check the claims of a research packet Message against its sources. --judge true (the default) makes one model call per claim.", writes=False, lane=OPERATOR_WRITE,
              options={"message": TEXT, "judge": TRUE_OR_FALSE, "format": {"type": "string", "enum": ["text", "json"]}}, required=("message",)),
    _operator("context-pack", "newsroom_context_pack:context_pack_command", "Create & Run", "Build the context pack an agent reads for a Story (read only).",
              "Build the context pack an agent would be given for a Story or a section, and print it. It changes nothing.", writes=False, lane=OPERATOR_WRITE,
              options={"story": TEXT, "section": TEXT, "assignment": TEXT, "direction": TEXT, "profile": TEXT, "format": {"type": "string", "enum": ["text", "json"]}, "max-characters": WHOLE_NUMBER}),
    _operator("process-proposals", f"{_ASSIGNMENT}assignments_intake_proposals", "Operate", "Turn accepted proposals into research Assignments.",
              "Take the sources of an Assignment's research packet in as pending References.", writes=True, lane=OPERATOR_WRITE, options=PROPOSAL_INTAKE_OPTIONS, required=("assignment",)),
    _operator("process-research-now", f"{_ASSIGNMENT}assignments_research_intake_now", "Operate", "Process the research intake queue now.",
              "Run the research of an Assignment and take its proposals in at once.", writes=True, lane=OPERATOR_WRITE,
              options={**PROPOSAL_INTAKE_OPTIONS, "research-mode": TEXT}, required=("assignment", "config", "corpus-key")),
    _operator("run-story-cycle", "papyrus.operator.group_commands:assignments_run_story_cycle", "Operate", "Run one Story through the assignment cycle.",
              "Run the coverage theme cycle for one day and topic. Other commands run this one by its words, so they must not change.", writes=True, lane=OPERATOR_WRITE,
              options=STORY_CYCLE_OPTIONS, required=("date", "topic")),
    _operator("story-cycle-output", "papyrus.operator.group_commands:assignments_story_cycle_output", "Operate", "Show what a Story cycle produced.",
              "Show the research and reporting packets a story cycle produced.", writes=False, lane=OPERATOR_WRITE,
              options={"run-id": TEXT, "edition": TEXT, "edition-id": TEXT, "coverage-key": TEXT, "section": TEXT, "input": TEXT, "json": SWITCH}),
    _operator("build-assignment-agent-context", "papyrus.operator.group_commands:assignments_build_agent_context", "Operate", "Build the context an agent reads for an Assignment.",
              "Build the budgeted context an agent reads for an Assignment.", writes=False, lane=OPERATOR_WRITE,
              options={"assignment-id": TEXT, "context-profile": TEXT, "max-tokens": WHOLE_NUMBER, "recent-days": WHOLE_NUMBER}, required=("assignment-id",)),
    _operator("orphan-research-packets", f"{_ASSIGNMENT}assignments_orphan_research_packets", "Operate", "List research packets whose Assignment is gone.",
              "List the research packet Messages that no Assignment owns.", writes=False, lane=OPERATOR_WRITE, options={"json": SWITCH}),
    _operator("backfill-section-indexes", f"{_ASSIGNMENT}assignments_backfill_section_indexes", "Operate", "Write the section index keys on older Assignments.",
              "Write the section index keys on older Assignments; --section limits it to one section.", writes=True, lane=OPERATOR_WRITE, options={"section": TEXT, "dry-run": SWITCH}),
    _operator("backfill-content-items", f"{_ASSIGNMENT}assignments_backfill_content_items", "Operate", "Create the Story each older Assignment should have had.",
              "Create the Story each older reporting and copywriting Assignment should have had.", writes=True, lane=OPERATOR_WRITE, options={"actor": TEXT, "dry-run": SWITCH}),
    _operator("demote-undrafted-content-items", f"{_ASSIGNMENT}assignments_demote_undrafted_content_items", "Operate", "Move Stories that were never drafted back to the idea stage.",
              "Move Stories that were never drafted back to the idea stage.", writes=True, lane=OPERATOR_WRITE, options={"dry-run": SWITCH}),
    _operator("cleanup-automatic", f"{_ASSIGNMENT}assignments_cleanup_automatic", "Operate", "Delete automatic Assignments that nobody used.",
              "It prints the plan first and deletes unless --dry-run is given.", writes=True, lane=OPERATOR_WRITE, options={"dry-run": SWITCH}),
    _operator("migrate-content-item-stages", f"{_ASSIGNMENT}assignments_migrate_content_item_stages", "Operate", "Move Stories to the current stage names.",
              "Move Stories to the current stage names.", writes=True, lane=OPERATOR_WRITE, options={"dry-run": SWITCH}),
    _operator("for-object", f"{_ASSIGNMENT}assignments_for_object", "Operate", "List the Assignments that name one record.",
              "List the Assignments that request work on one record, named by --kind and --lineage.", writes=False, lane=OPERATOR_WRITE, options={"kind": TEXT, "lineage": TEXT}, required=("kind", "lineage")),
    _operator("build-context", f"{_ASSIGNMENT}assignments_build_context", "Operate", "Build the context a research or reporting run reads.",
              "Build the context a research or reporting run reads and write it to --output.", writes=False, lane=OPERATOR_WRITE,
              options={"assignment": TEXT, "output": TEXT, "context-profile": TEXT, "max-tokens": WHOLE_NUMBER, "recent-days": WHOLE_NUMBER}, required=("assignment",)),
    _operator("research-packets", f"{_ASSIGNMENT}assignments_research_packets", "Operate", "List the research packets of an Assignment.",
              "List the research packets of an Assignment.", writes=False, lane=OPERATOR_WRITE, options={"assignment": TEXT, "json": SWITCH}, required=("assignment",)),
    _operator("events", f"{_ASSIGNMENT}assignments_events", "Operate", "List an Assignment's events, oldest first.",
              "List an Assignment's events, oldest first.", writes=False, lane=OPERATOR_WRITE, options={"assignment": TEXT}, required=("assignment",)),
    _operator("process-queue", f"{_ASSIGNMENT}assignments_process_queue", "Operate", "Process the open Assignments of a queue.",
              "Process the open Assignments of a queue, or of an Assignment type or section, up to --max-count (default 10). Execution and analysis flags go to the run each Assignment starts.",
              writes=True, lane=OPERATOR_WRITE, options=_queue_options()),
    _operator("claim", f"{_ASSIGNMENT}assignments_claim", "Operate", "Claim an Assignment for yourself.", "Claim the Assignment; --claim-ttl-seconds makes the claim expire.",
              lane=CLI_ANY, writes=True, options=ASSIGNMENT_ACTION_OPTIONS, required=("assignment",)),
    _operator("release", f"{_ASSIGNMENT}assignments_release", "Operate", "Give a claimed Assignment back to its queue.", "Give a claimed Assignment back to its queue.",
              lane=CLI_ANY, writes=True, options=ASSIGNMENT_ACTION_OPTIONS, required=("assignment",)),
    _operator("complete", f"{_ASSIGNMENT}assignments_complete", "Operate", "Mark an Assignment complete.", "Mark the Assignment complete.",
              lane=CLI_ANY, writes=True, options=ASSIGNMENT_ACTION_OPTIONS, required=("assignment",)),
    _operator("cancel", f"{_ASSIGNMENT}assignments_cancel", "Operate", "Cancel an Assignment.", "Cancel the Assignment.",
              lane=CLI_ANY, writes=True, options=ASSIGNMENT_ACTION_OPTIONS, required=("assignment",)),
    _operator("reopen", f"{_ASSIGNMENT}assignments_reopen", "Operate", "Reopen a completed or cancelled Assignment.", "Reopen a completed or cancelled Assignment.",
              lane=CLI_ANY, writes=True, options=ASSIGNMENT_ACTION_OPTIONS, required=("assignment",)),
)
