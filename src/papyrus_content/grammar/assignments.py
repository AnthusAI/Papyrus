"""The ``papyrus assignments`` commands: work handed to people and agents (PPY-50ce3b).

The status commands (claim, release, complete, cancel, reopen) run for a signed-in editor and for the operator: signed in, each asks the data API's own status mutation; on the
operator lane they write the rows directly.

The editorial verbs (list, show, create) run on the hosted tools too. Every other command this group had is an operator verb that passes the words after it, unparsed, to the
function it always ran; ``--help`` on it prints the text here and runs nothing.
"""
from ._wrapped import wrapped
from ..command_registry import CLI_ANY, Former, Group, Verb, Positional, RID, PAGE_HELP, OPERATOR_WRITE  # noqa: F401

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
    "fact-check": "--message message-3 --format text", "context-pack": "--story story-1 --format text", "process-proposals": "--dry-run", "process-research-now": "--dry-run",
    "run-story-cycle": "--story story-1 --dry-run", "story-cycle-output": "--story story-1", "orphan-research-packets": "", "backfill-section-indexes": "--dry-run",
    "backfill-content-items": "--dry-run", "demote-undrafted-content-items": "--dry-run", "cleanup-automatic": "--dry-run", "migrate-content-item-stages": "--dry-run",
    "for-object": "--object-id story-1", "process-queue": "--queue research:news:exploratory",
}


def _operator(words: str, function: str, stage: str, summary: str, help_text: str, *, lane: str, writes: bool) -> Verb:
    """A command-line command that passes the words after it, unparsed, to the function it always ran."""
    return wrapped("assignments", words, function, stage, summary, help_text, _EXAMPLE_FLAGS.get(words, "--assignment assignment-7"), lane=lane, writes=writes,
                   note=" The words after the command are passed through unchanged; mutations write unless --dry-run is given.")


_ASSIGNMENT = "assignments_commands:"
VERBS += (
    _operator("run", f"{_ASSIGNMENT}assignments_run", "Create & Run", "Run one research or reporting Assignment.",
              "Run the Assignment named by its id (assignments run <id>): research.multi runs the multi-search research, research.tavily-deep the Tavily deep research, any other research.* the "
              "research run, and reporting.* the reporting run. A handoff (responsibility.*) is not run here: it wakes its agent when it is made; use procedures wake.", writes=True, lane=OPERATOR_WRITE),
    _operator("research-multi", f"{_ASSIGNMENT}assignments_research_multi", "Create & Run", "Run the multi-search research for an Assignment.", "Usage: research-multi ASSIGNMENT [--dry-run] [--json].", writes=True, lane=OPERATOR_WRITE),
    _operator("run-tavily-deep-research", f"{_ASSIGNMENT}assignments_run_tavily_deep_research", "Create & Run", "Start Tavily deep research for an Assignment.",
              "Usage: --assignment ID --corpus-key KEY [--wait].", writes=True, lane=OPERATOR_WRITE),
    _operator("poll-tavily-deep-research", f"{_ASSIGNMENT}assignments_poll_tavily_deep_research", "Create & Run", "Poll a Tavily deep research request and collect its packet.", "Usage: --assignment ID.", writes=True, lane=OPERATOR_WRITE),
    _operator("apply-research-packet", f"{_ASSIGNMENT}assignments_apply_research_packet", "Create & Run", "Apply a finished research packet to its Story.", "Usage: --assignment ID [--dry-run].", writes=True, lane=OPERATOR_WRITE),
    _operator("apply-reporting-packet", f"{_ASSIGNMENT}assignments_apply_reporting_packet", "Create & Run", "Apply a finished reporting packet to its Story.", "Usage: --assignment ID [--dry-run].", writes=True, lane=OPERATOR_WRITE),
    _operator("review-reporting-packet", f"{_ASSIGNMENT}assignments_review_reporting_packet", "Create & Run", "Review a reporting packet with a model before it is applied.", "Usage: --assignment ID.", writes=True, lane=OPERATOR_WRITE),
    _operator("run-copywriting", f"{_ASSIGNMENT}assignments_run_copywriting", "Create & Run", "Run the copywriting step of an Assignment.", "Usage: --assignment ID.", writes=True, lane=OPERATOR_WRITE),
    _operator("copywriting-output", f"{_ASSIGNMENT}assignments_copywriting_output", "Create & Run", "Show what a copywriting run produced.", "Usage: --assignment ID.", writes=False, lane=OPERATOR_WRITE),
    _operator("fact-check", "multi_search_research:fact_check_command", "Create & Run", "Check the claims of a research packet against its sources (read only).",
              "Usage: --message RESEARCH_PACKET_MESSAGE_ID [--judge true|false] [--format text|json]. --judge true makes one model call per claim.", writes=False, lane=OPERATOR_WRITE),
    _operator("context-pack", "newsroom_context_pack:context_pack_command", "Create & Run", "Build the context pack an agent reads for a Story (read only).",
              "Usage: --story LINEAGE [--assignment ID] [--direction TEXT] [--format text|json] [--max-characters N].", writes=False, lane=OPERATOR_WRITE),
    _operator("process-proposals", f"{_ASSIGNMENT}assignments_intake_proposals", "Operate", "Turn accepted proposals into research Assignments.", "Takes the flags the old research process-proposals took.", writes=True, lane=OPERATOR_WRITE),
    _operator("process-research-now", f"{_ASSIGNMENT}assignments_research_intake_now", "Operate", "Process the research intake queue now.", "Takes the flags the old research process took.", writes=True, lane=OPERATOR_WRITE),
    _operator("run-story-cycle", "papyrus.operator.group_commands:assignments_run_story_cycle", "Operate", "Run one Story through the assignment cycle.",
              "Usage: --story LINEAGE [--dry-run]. Other commands run this one by its words, so they must not change.", writes=True, lane=OPERATOR_WRITE),
    _operator("story-cycle-output", "papyrus.operator.group_commands:assignments_story_cycle_output", "Operate", "Show what a Story cycle produced.", "Usage: --story LINEAGE.", writes=False, lane=OPERATOR_WRITE),
    _operator("build-assignment-agent-context", "papyrus.operator.group_commands:assignments_build_agent_context", "Operate", "Build the context an agent reads for an Assignment.", "Usage: --assignment ID.", writes=False, lane=OPERATOR_WRITE),
    _operator("orphan-research-packets", f"{_ASSIGNMENT}assignments_orphan_research_packets", "Operate", "List research packets whose Assignment is gone.", "Takes the options the old command took.", writes=False, lane=OPERATOR_WRITE),
    _operator("backfill-section-indexes", f"{_ASSIGNMENT}assignments_backfill_section_indexes", "Operate", "Write the section index keys on older Assignments.", "Takes the options the old command took.", writes=True, lane=OPERATOR_WRITE),
    _operator("backfill-content-items", f"{_ASSIGNMENT}assignments_backfill_content_items", "Operate", "Create the Story each older Assignment should have had.", "Takes the options the old command took.", writes=True, lane=OPERATOR_WRITE),
    _operator("demote-undrafted-content-items", f"{_ASSIGNMENT}assignments_demote_undrafted_content_items", "Operate", "Move Stories that were never drafted back to the idea stage.", "Takes the options the old command took.", writes=True, lane=OPERATOR_WRITE),
    _operator("cleanup-automatic", f"{_ASSIGNMENT}assignments_cleanup_automatic", "Operate", "Delete automatic Assignments that nobody used.",
              "It prints the plan first and deletes unless --dry-run is given.", writes=True, lane=OPERATOR_WRITE),
    _operator("migrate-content-item-stages", f"{_ASSIGNMENT}assignments_migrate_content_item_stages", "Operate", "Move Stories to the current stage names.", "Takes the options the old command took.", writes=True, lane=OPERATOR_WRITE),
    _operator("for-object", f"{_ASSIGNMENT}assignments_for_object", "Operate", "List the Assignments that name one record.", "Takes the options the old command took.", writes=False, lane=OPERATOR_WRITE),
    _operator("build-context", f"{_ASSIGNMENT}assignments_build_context", "Operate", "Build the context a research or reporting run reads.", "Takes the options the old command took.", writes=False, lane=OPERATOR_WRITE),
    _operator("research-packets", f"{_ASSIGNMENT}assignments_research_packets", "Operate", "List the research packets of an Assignment.", "Takes the options the old command took.", writes=False, lane=OPERATOR_WRITE),
    _operator("events", f"{_ASSIGNMENT}assignments_events", "Operate", "List an Assignment's events, oldest first.", "Takes the options the old command took.", writes=False, lane=OPERATOR_WRITE),
    _operator("process-queue", f"{_ASSIGNMENT}assignments_process_queue", "Operate", "Process the open Assignments of a queue.", "Takes the options the old command took.", writes=True, lane=OPERATOR_WRITE),
    _operator("claim", f"{_ASSIGNMENT}assignments_claim", "Operate", "Claim an Assignment for yourself.", "Usage: --assignment ID.", lane=CLI_ANY, writes=True),
    _operator("release", f"{_ASSIGNMENT}assignments_release", "Operate", "Give a claimed Assignment back to its queue.", "Usage: --assignment ID.", lane=CLI_ANY, writes=True),
    _operator("complete", f"{_ASSIGNMENT}assignments_complete", "Operate", "Mark an Assignment complete.", "Usage: --assignment ID.", lane=CLI_ANY, writes=True),
    _operator("cancel", f"{_ASSIGNMENT}assignments_cancel", "Operate", "Cancel an Assignment.", "Usage: --assignment ID.", lane=CLI_ANY, writes=True),
    _operator("reopen", f"{_ASSIGNMENT}assignments_reopen", "Operate", "Reopen a completed or cancelled Assignment.", "Usage: --assignment ID.", lane=CLI_ANY, writes=True),
)

FORMER = (
    Former("assignments create-research", ("assignments create",)),
    Former("assignments create-reporting", ("assignments create",)),
    Former("assignments run-research", ("assignments run",)),
    Former("assignments run-reporting", ("assignments run",)),
    Former("handoffs request", ("assignments create",)),
    Former("research create", ("assignments create",)),
    Former("research run", ("assignments run",)),
    Former("research run-tavily-deep", ("assignments run-tavily-deep-research",)),
    Former("research poll-tavily-deep", ("assignments poll-tavily-deep-research",)),
    Former("research multi", ("assignments research-multi",)),
    Former("research apply", ("assignments apply-research-packet",)),
    Former("research process", ("assignments process-research-now",)),
    Former("research packets", ("assignments research-packets",)),
    Former("research process-proposals", ("assignments process-proposals",)),
    Former("reporting create", ("assignments create",)),
    Former("reporting run", ("assignments run",)),
    Former("reporting apply", ("assignments apply-reporting-packet",)),
    Former("reporting review", ("assignments review-reporting-packet",)),
    Former("reporting copywriting", ("assignments run-copywriting",)),
    Former("reporting copywriting-output", ("assignments copywriting-output",)),
)
