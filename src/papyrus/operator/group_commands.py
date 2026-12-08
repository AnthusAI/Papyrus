"""The subcommands of each `papyrus <group>`, one place for dispatch and for `--help`."""
from __future__ import annotations

SECTIONS_COMMANDS = {
  "import": "import-sections",
  "import-doctrine": "import-doctrine",
  "doctrine": "set-doctrine",
  "update": "update-section",
  "concepts": "section-concepts",
  "labels": "section-labels",
  "recount-summary": "recount-summary",
  "repair-message-status": "repair-message-status",
  "backfill-feed-fields": "backfill-feed-fields",
  "backfill-operational-indexes": "backfill-operational-indexes",
  "prune-attachments": "prune-attachments",
}
OPS_GROUPS = ("content", "corpora", "categories", "relations", "messages", "site")
CONTENT_GROUPS_BY_PAPYRUS_GROUP = {"stories": "stories", "editions": "editions", "batch": "batch", "videos": "videos", "analysis": "analysis", "messages": "messages", "reader": "reader", "proposals": "proposals", "ideas": "ideas", "items": "items", "home-page": "home-page"}

# --- PPY-50ce3b: the commands that ran the newsroom CLI, as functions the operator verbs of the grammar call with the words after the verb ---
def _newsroom(argv: list[str]) -> int:
  from papyrus_newsroom import cli as newsroom_cli

  return newsroom_cli.main(argv)


def assignments_run_story_cycle(argv: list[str]) -> int:
  return _newsroom(["assignments", "run-story-cycle", *argv])


def assignments_story_cycle_output(argv: list[str]) -> int:
  return _newsroom(["assignments", "story-cycle-output", *argv])


def assignments_build_agent_context(argv: list[str]) -> int:
  return _newsroom(["build-assignment-agent-context", *argv])


def procedures_execute_tactus(argv: list[str]) -> int:
  return _newsroom(["execute-tactus", *argv])
# --- end PPY-50ce3b ---

# Usage lines for commands whose flags are worth showing in group help.
COMMAND_USAGE = {
  ("stories", "create"): "--title TEXT [--section KEY] [--stage idea|assignment|reporting] [--summary TEXT] [--brief TEXT] [--reference ID ...] [--with-assignment] [--dry-run]",
  ("items", "link-references"): "--site KEY [--role consulted|cited|based_on] [--json] [--dry-run]",
  ("stories", "assign-research"): "--story LINEAGE --direction TEXT|--direction-file FILE [--type research.multi] [--title TEXT] [--dry-run]  (an idea Story moves to the assignment stage; the run opens and reads the sources it finds, and its packet lists any it could not open)",
  ("content", "refresh"): "--path PATH [--path PATH ...] | --story LINEAGE | --indexes  [--run] [--force-paths N] [--dry-run] [--json]  (purge pages at the edge now: both URL forms and the Markdown twin; never the whole site; over 5 paths is a dry run until --run; cap 25 paths unless --force-paths N)",
  ("content", "update-live"): "--story LINEAGE [--run] [--force-paths N] [--verify-seconds N] [--dry-run] [--json]  (re-project one Story, purge exactly its pages and the index pages that list it, check the live page shows the new version)",
  ("content", "inspect-page"): "--path PATH | --story LINEAGE [--fix] [--run] [--force-paths N] [--json]  (read only unless --fix: the record, the stored page and what the edge serves, with one verdict)",
  ("content", "rerender"): "--story LINEAGE | --indexes [--under /PREFIX/ ...] | --all  [--no-invalidate] [--dry-run] [--json]  (rebuild pages from the deployed hooks, then purge what was written)",
  ("stories", "show"): "--story LINEAGE  (read only; prints its References by lineage id, which references show accepts, and its related stories)",
  ("stories", "move"): "--story LINEAGE --stage STAGE [--reason TEXT] [--author-label NAME] [--dry-run]  (board stage only: --stage published publishes no page and --stage spiked takes none down; use ops content publish, or stories withdraw to take a page down)",
  ("stories", "withdraw"): "--story LINEAGE [--reason TEXT] [--author-label NAME] [--run] [--force-paths N] [--dry-run]  (take a published Story down: prints the exact pages and purge paths first, unpublishes, projects the pages away, spikes the card, records the withdrawal; over 5 paths is a dry run until --run; the old address shows the 404 page)",
  ("stories", "restore"): "--story LINEAGE [--author-label NAME] [--run] [--force-paths N] [--dry-run]  (republish the withdrawn version, stage back to published, clear the record, purge the same pages)",
  ("stories", "set-type"): "--story LINEAGE|SLUG --type TYPE [--dry-run]  (sets the Story type the site uses, for example post or article; a new version, never a rewrite of history)",
  ("stories", "link-story"): "--story LINEAGE|SLUG (--to LINEAGE|SLUG [--to ...] | --reference REFERENCE_ID [--reference ...]) [--note TEXT] [--dry-run] [--json]  (links stories, or accepted References, for the See also block; either direction counts as the same link, so repeating writes nothing)",
  ("stories", "link-concept"): "--story LINEAGE|SLUG --concept NAME|#HASHTAG|NODEKEY [--concept ...] [--note TEXT] [--dry-run] [--json]  (tags a story with existing accepted concepts, exact match only; never creates one)",
  ("stories", "suggest-links"): "--story LINEAGE|SLUG [--kinds articles,posts,references] [--limit N] [--min-score S] [--json]  (read only; ranked related articles, posts and References from the story's concepts, with the shared concepts and the ready link command)",
  ("stories", "suggest-associations"): "(--story LINEAGE|SLUG | --reference ID) [--kinds articles,posts,references] [--limit N] [--json]  (read only, no embedding key needed; concepts named in the item's own text, then related articles, posts and References, each with its link command)",
  ("relations", "related"): "--concept NAME|#HASHTAG|NODEKEY [--limit N] [--json]  (read only; the concepts near a concept: confirmed links, aliases, co-occurrence; `papyrus knowledge concepts related`)",
  ("relations", "search"): "\"free text\" [--limit N] [--json] | --list  (read only; accepted concepts by meaning, name matches first, duplicates flagged; `papyrus knowledge concepts search`)",
  ("stories", "check-links"): "[--story LINEAGE|SLUG] [--json]  (read only; lists story links and concept tags that are not the official shape)",
  ("references", "link-concept"): "--reference ID --concept NAME|#HASHTAG|NODEKEY [--concept ...] [--note TEXT] [--dry-run] [--json]  (tags a Reference with existing accepted concepts, exact match only; never creates one)",
  ("references", "check-links"): "--reference ID | --corpus-id ID [--json]  (read only; lists Reference concept tags that are not the official shape)",
  ("stories", "note"): "--story LINEAGE --body TEXT|--body-file FILE [--summary TEXT] [--kind note|...] [--reference LINEAGE] [--version N]  (a person's note; the newsroom names you from your sign-in; an AI agent uses agent-note)",
  ("stories", "agent-note"): "--story LINEAGE --agent NAME --body TEXT|--body-file FILE [--summary TEXT] [--reference LINEAGE] [--version N] [--dry-run]  (an AI agent's note, shown labelled as AI; never a Message)",
  ("stories", "save-version"): "--story LINEAGE --body-file FILE --reason TEXT --author-label NAME [--stage STAGE | --advance]",
  ("home-page", "snapshot"): "[--site KEY] [--site-bucket B | --out DIR] [--static-dir DIR] [--auth user|iam] [--amplify-outputs FILE] [--dry-run] [--json]",
  ("reader", "feedback"): "export [--since ISO_TIME] [--out FILE]",
  ("proposals", "create"): "--kind KIND --title TEXT (--body TEXT | --body-file FILE) [--summary LINE] [--target TYPE:ID ...] [--signals N --source TEXT] [--json]",
  ("proposals", "list"): "[--state STATE] [--json]",
  ("proposals", "show"): "PROPOSAL_ID [--json]",
  ("proposals", "transition"): "PROPOSAL_ID --to STATE [--reason TEXT] [--result approved|declined] [--json]",
  ("proposals", "approve"): "PROPOSAL_ID [--reason TEXT] [--json]  (editor review to approved; editors only)",
  ("proposals", "decline"): "PROPOSAL_ID [--reason TEXT] [--json]  (editors only)",
  ("proposals", "override"): "PROPOSAL_ID --result approved|declined --reason TEXT [--json]  (against the community; the reason is public; editors only)",
  ("proposals", "pin"): "PROPOSAL_ID [--json]  (editors only)",
  ("proposals", "unpin"): "PROPOSAL_ID [--json]  (editors only)",
  ("proposals", "hold"): "PROPOSAL_ID [--json]  (a held proposal cannot move; editors only)",
  ("proposals", "release"): "PROPOSAL_ID [--json]  (editors only)",
  ("proposals", "exclude-votes"): "PROPOSAL_ID --rule new-accounts-24h [--json]  (editors only)",
  ("proposals", "undo-exclusion"): "PROPOSAL_ID --exclusion EXCLUSION_ID [--json]  (editors only)",
  ("proposals", "needs-a-look"): "[--json]  (vote spikes, new-account surges, community vs AI; editors only, never published)",
  ("proposals", "publish"): "[--json]  (runs the reader snapshot, which writes _data/proposals/)",
  ("ideas", "digest"): "--publication KEY [--since 7d] [--status accepted[,pending]] [--max-references N] [--excerpts] [--out DIR] [--json]",
  ("ideas", "synthesize"): "--publication KEY [--digest ID|PATH | --since 7d] [--max 5] [--store items|json] [--feedback FILE] [--report FILE] [--out DIR] [--json]",
  ("publication", "init"): "--key KEY --name NAME",
  ("site", "google-secrets"): "set|check [--site PATH] [--profile NAME] [--account ID] [--region R] [--app-id ID] [--branch NAME] [--client-id ID] [--secret-stdin]",
  ("sections", "doctrine"): "set --kind mission|policy --file MD [--dry-run]",
  ("sections", "update"): "--id SECTION [--editorial-mission-file F] [--editorial-policy-file F] [--assignment-guidance-file F] [--kill-criteria-file F] [--enabled true|false] [--dry-run]",
}


def group_subcommands(group: str) -> list[str] | None:
  """Subcommand names of a group that has no argparse parser, or None when the group is unknown."""
  if group == "sections":
    return list(SECTIONS_COMMANDS)
  if group == "publication":
    return ["init"]
  if group == "site":
    return ["google-secrets"]
  if group == "ops":
    return list(OPS_GROUPS)
  if group == "images":
    from papyrus_content.images.cli import route_tree

    return list(route_tree())
  if group == "guidelines":
    from papyrus_content.guidelines.cli import route_tree as guidelines_route_tree

    return list(guidelines_route_tree())
  if group == "ratings":
    from papyrus_content.rating_cli import route_tree as ratings_route_tree

    return list(ratings_route_tree())
  if group == "design-system":
    from papyrus_content.figures.design_system_cli import COMMANDS as DESIGN_SYSTEM_COMMANDS

    return list(DESIGN_SYSTEM_COMMANDS)
  if group == "figures":
    from papyrus_content.figures.cli import COMMANDS

    return list(COMMANDS)
  if group in CONTENT_GROUPS_BY_PAPYRUS_GROUP:
    from papyrus_content.cli import PORTED_COMMANDS

    names = sorted(route.split(":", 1)[1] for route in PORTED_COMMANDS if route.split(":", 1)[0] == group)
    if group == "analysis":
      names = sorted({*names, "test"})
    return names
  return None


def generic_group_help(group: str) -> str | None:
  names = group_subcommands(group)
  if names is None:
    return None
  lines = [f"Usage: papyrus {group} <command> [options]", "", "Commands:"]
  for name in names:
    usage = COMMAND_USAGE.get((group, name))
    lines.append(f"  {name}" + (f"  {usage}" if usage else ""))
  if group not in {"site", "proposals", "ideas"}:
    lines.append("")
    lines.append("Mutating commands write by default; pass --dry-run to preview.")
  return "\n".join(lines)
