# Agent briefs and definition of done

Put the brief below in every brief you give to an agent that changes this repository. It comes from the always-on agents track report of 2026-11-16, which found tasks closed with acceptance lines unmet, a merge before checks finished, and scenarios that tested a helper instead of the path a site runs.

## The brief

> Merge only when every check on the last commit you pushed has finished and passed; "cancelled", "pending" and "no checks" are not green, and after a merge you watch the `develop` run for your merge commit to the end. Close a task only when every acceptance line is true in the code a site runs; if a line is not met, leave the task open or file a named follow-up that blocks what depends on it, and say which. Each Gherkin scenario must go through the entry point a site uses (the runner, the handler, the command), never only a helper or a fake that repeats the logic. Before you finish: mark the task in progress when you start, write one board comment (check for an existing one first), remove your worktree and its Poetry environment, and paste the exact test commands and their last lines into the pull request.

## Definition of done for an agent pull request

1. A board task exists, is `in_progress`, and names the branch.
2. Every acceptance line and every named Gherkin scenario is listed in the pull request body as met, with the file, or as not met, with the follow-up task id.
3. All checks have finished and are green on the final commit. The test commands and their closing lines are pasted.
4. No new cap, time window, baseline entry, suppression, fallback or second reader. If a schema changes: the index added is named, both resource counts are printed, and the release order is stated.
5. After the merge: the `develop` run for the merge commit is green; one closing comment is on the task; the worktree and its environment are removed; the report says "merged to develop, not released".

The gate: never run the full suite yourself and never post `ts` or `python` statuses by hand; push, or `scripts/ci-queue enqueue <pr>`, and read [ci-local-gate.md](ci-local-gate.md) when a status is missing.

See also: [AGENTS.md](../AGENTS.md) (branching, merging and releasing) and [agent-rules-detail.md](agent-rules-detail.md).

## Parity brief: moving a verb

Every feature works from both the command line and the hosted MCP server, and none needs an AWS login. A verb that is still command-line-only or AWS-only has an entry in the ledger, one file for each work item in `src/papyrus_content/data/cli_only/<ITEM>.json`. Moving a verb is adding one new file and deleting that verb's ledger entry. Put this section in every brief for an agent that moves verbs.

> You move the verbs of one work item. Work in your own worktree on the branch `parity/<item>` (lower case). Touch only these files: one new module `src/papyrus_content/parity/<item>.py` (it exports `MOVED`, `COMMANDS`, `VERBS` and `HANDLERS`; read the module's docstring in `src/papyrus_content/parity/__init__.py` and the worked example in `src/papyrus_content/parity/fixtures_for_tests/moved_example.py`), its test beside it, its feature file under `features_backend/` with the chapter line left to the integrator, and the entries in `src/papyrus_content/data/cli_only/<ITEM>.json` for your verbs. Delete each moved verb's entry from that ledger file, and nothing else in it; delete the file only if the item is left with no entry. Never edit `command_registry.py`, `registry_automation.py`, `command_runner.py`, `hosted_commands.py`, `grammar/*.py`, `docs/operator-cli.md`, `docs/mcp.md`, `features_backend/*/README.md`, any other item's ledger file or `project/`; if the verb needs a change in a command module, wrap it in a shim inside your own file. A verb with the words of a wrapped command-line verb replaces it; do not remove the old wrapped entry yourself, because the integrator does.
>
> Declare each verb's least role (default admin; editor only for single-record work), its file inputs and outputs, and where it is offered. Run the verb as the caller's token, with no AWS call. Tests to run, and to paste into the pull request: `python3 -m pytest src/papyrus_content/parity src/papyrus_content/cli_only_commands_test.py src/papyrus_content/command_registry_test.py src/papyrus_content/hosted_commands_test.py` and your own test. Do not run the full suite.

The integrator runs `python3 scripts/parity_integrate.py merge --work-items work-items.json ITEM [ITEM ...]` (add `--plan` to see the order and any file that two branches both change, without merging), then `python3 scripts/parity_integrate.py` on the integration branch. The second step removes the ledger entries of verbs a parity module now declares, deletes a ledger file with nothing left, lowers the ceiling to the number of `move` and `delete` entries left, regenerates the command docs and the chapter pages, and prints the verbs moved. Run twice, it changes nothing.
