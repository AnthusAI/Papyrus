"""The subcommands of each `papyrus <group>`, one place for dispatch and for `--help`."""
from __future__ import annotations

CONTENT_GROUPS_BY_PAPYRUS_GROUP: dict[str, str] = {}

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

# --- references and knowledge operator commands (legacy-routes slice): the commands that ran the newsroom CLI or the operator backend, as functions the verbs of the grammar call ---
def references_add_to_local_pod(argv: list[str]) -> int:
  from papyrus_content.operator_errors import OperatorError

  from .runtime import dispatch_operator_command

  for index, word in enumerate(argv):
    if word == "--backend" and (index + 1 >= len(argv) or argv[index + 1].startswith("--")):
      raise OperatorError("--backend requires a value: local or cloud.")
  return dispatch_operator_command("references", "register", argv)


def _references(command: str):
  def run(argv: list[str]) -> int:
    return _newsroom(["references", command, *argv])

  run.__name__ = f"references_{command.replace('-', '_')}"
  return run


references_curate_recent = _references("curate-recent")
references_curate_quality = _references("quality")
references_resolve_subtitles = _references("title-subtitle")
references_show_summary = _references("summaries")
references_refresh_summary = _references("summarize")
references_summarize_corpus = _references("summarize-batch")
references_delete_legacy_summaries = _references("summary-cleanup-legacy")


def knowledge_query_corpus(argv: list[str]) -> int:
  return _newsroom(["knowledge-query", *argv])


def knowledge_update_vector_index(argv: list[str]) -> int:
  return _newsroom(["knowledge-vector-index", *argv])


def knowledge_report_concepts(argv: list[str]) -> int:
  return _newsroom(["signals", "concept-report", *argv])


def knowledge_report_trends(argv: list[str]) -> int:
  return _newsroom(["signals", "trend-report", *argv])
# --- end references and knowledge operator commands ---

# Usage lines for commands whose flags are worth showing in group help.
COMMAND_USAGE = {
  ("content", "refresh"): "--path PATH [--path PATH ...] | --story LINEAGE | --indexes  [--run] [--force-paths N] [--dry-run] [--json]  (purge pages at the edge now: both URL forms and the Markdown twin; never the whole site; over 5 paths is a dry run until --run; cap 25 paths unless --force-paths N)",
  ("content", "update-live"): "--story LINEAGE [--run] [--force-paths N] [--verify-seconds N] [--dry-run] [--json]  (re-project one Story, purge exactly its pages and the index pages that list it, check the live page shows the new version)",
  ("content", "inspect-page"): "--path PATH | --story LINEAGE [--fix] [--run] [--force-paths N] [--json]  (read only unless --fix: the record, the stored page and what the edge serves, with one verdict)",
  ("content", "rerender"): "--story LINEAGE | --indexes [--under /PREFIX/ ...] | --all  [--no-invalidate] [--dry-run] [--json]  (rebuild pages from the deployed hooks, then purge what was written)",
}


def group_subcommands(group: str) -> list[str] | None:
  """Subcommand names of a group that has no argparse parser, or None when the group is unknown."""
  if group in CONTENT_GROUPS_BY_PAPYRUS_GROUP:
    from papyrus_content.cli import PORTED_COMMANDS

    names = sorted(route.split(":", 1)[1] for route in PORTED_COMMANDS if route.split(":", 1)[0] == group)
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
  lines.append("")
  lines.append("Mutating commands write by default; pass --dry-run to preview.")
  return "\n".join(lines)
