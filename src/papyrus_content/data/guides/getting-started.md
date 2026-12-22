# Getting started with papyrus

Papyrus is one command grammar, `<group> [<sub-noun>] <verb> [<id>] [--flag value]`, served by two tools: `papyrus` runs the commands that read, `papyrus_write` runs the commands that change something. Both take the same words, so a command is written once and sent to the tool its help names.

Discover commands in three steps. Each prints only what this site offers.

```
papyrus help
papyrus stories --help
papyrus stories show --help
```

Pass the line as `command`, or the words as `argv`. Wherever a command takes a Story `<id>`, you can pass a link to the Story as it was handed to you, or its eight-character public id, instead of the lineage id: `papyrus stories show https://site.example/articles/0b7f8be0/` and `papyrus stories show 0b7f8be0` both open it. Do not strip the link down first. Markdown for a Story goes in `body`, never in the command line. `--site` is optional on a server that serves one site and is refused when it names another.

To see which site you are on and what needs a person today, run these. With more than one signed-in site on the command line, name the site on every command with `--site <id or domain>`; nothing remembers a current site.

```
papyrus sites list
papyrus today
```

Read before you write. `show` prints the `--version-id` and `--revision` of a record, and a write must quote them. If the record changed in between, the write is refused as a stale revision; run `show` again and retry with the new values.

Every failure returns `{ok: false, error: {code, message, usage}}`, and `usage` is the exact line to correct. `papyrus guide --list` lists the workflow recipes.

## Sign in, version and site (command line)

**Lane:** both.

```sh
papyrus --version
papyrus login newsroom.machines-on-machines.anth.us  # (command line only)
papyrus whoami --no-renew  # (command line only)
export PAPYRUS_SITE=newsroom.machines-on-machines.anth.us
export PAPYRUS_GRAPHQL_TIMEOUT_SECONDS=300
```

- `papyrus login SITE` opens a browser once (Google sign-in only). **In a headless or agent session, with no browser, run `papyrus login --remote SITE`** (add `--expect-email EMAIL` when you know who approves): it prints an approval address and a short code and waits up to 10 minutes while a person opens the address on another device, signs in with Google and approves; with `--expect-email` it refuses, and stores nothing, if anyone else approved. The site must have turned remote sign-in on, or the command says so and starts nothing. `papyrus login --print-client SITE` only reads which client the site names and whether remote login is offered. `papyrus whoami` (command line only) renews and prints every signed-in site's session as JSON; a site you are not signed in to prints `No session; run papyrus login SITE`.
- `papyrus today [--day YYYY-MM-DD] [--time-zone ZONE] [--runs] [--attention-limit N] [--attention-next-token T] [--json]` answers "what did the system do today?": first what only a person can move (Waiting for you, Needs attention, each with its one action and the command for it) and what is due today in the site's time zone, then runs per responsibility by outcome (each a mark and words), the reasons for nothing to do, the agents that did not run, and cost. Read only; editors and admins. `--runs` lists each run; Needs attention shows its first 10 items with `attentionCount` the total, and `--attention-limit` and `--attention-next-token` page through the rest; `--json` prints `{ok, result}`, the envelope the hosted `papyrus` tool returns. With several signed-in sites name one with `--site`; `papyrus sites list` shows them. See `docs/automations.md`, "Today".
- `papyrus whoami --no-renew` (command line only) and `papyrus whoami` (command line only) always list every signed-in site, whatever `PAPYRUS_SITE` says.
- Choose the site for a command with `PAPYRUS_SITE=host`, or a leading `papyrus --site host <group> <command>` (only the leading position; a trailing `--site` means something else for several commands). With several sites signed in and none chosen, the CLI lists them and stops; it never guesses.
- A signed-in editor needs no `amplify_outputs.json`, no `AWS_PROFILE` and no endpoint variable. Run from any folder outside a Papyrus checkout (inside one, the root guard stops a different install; `--allow-cross-root` overrides it on purpose).
- Set `PAPYRUS_GRAPHQL_TIMEOUT_SECONDS=300` before any write. The default is 30 seconds, and a write that times out has an unknown outcome (see the safe re-run rule below).

## The two lanes
| | Editor lane (signed in with `papyrus login` (command line only); the default) | Operator lane (AWS credentials, named with `papyrus --auth iam` or `PAPYRUS_GRAPHQL_AUTH=iam`) |
| --- | --- | --- |
| Who | A person or an agent working inside a person's session | Operators and scheduled jobs |
| Needs | `papyrus login SITE` | `AWS_PROFILE`, an `amplify_outputs.json` or `PAPYRUS_GRAPHQL_ENDPOINT` |
| Can | Search and read; file pending References; tag and link; create Stories, save versions, publish (where the site requires a person's approval, a publish answers `approval-required` and waits for one: `papyrus guide publish`); re-render pages the site's own function allows | Everything the editor can, plus model writes, procedures, knowledge runs, `retype`, `relations import-types`, local steering files |
| Cannot | Write models directly (concepts and links go through the site's routes); `references prepare-catalog`; `references suggest-links` (no vector index ARN); relation updates | Nothing by design, so use `--dry-run` first |
| Attribution | Records the person who signed in, with `via cli` | Needs `--author-label NAME` on the commands that are not in the new grammar yet; the `stories` commands in it take no `--author-label` |

The editor lane is the default. The operator lane is used only when named: `papyrus --auth iam <group> <command>` (leading, like `--site`), or `PAPYRUS_GRAPHQL_AUTH=iam` for a worker or a CI step. With no session and no lane named, a command stops before it reads or writes anything: `Not signed in: run papyrus login <site>. ...` (exit status 2); sign in, do not reach for AWS credentials. A missing or failed user session never falls back to the operator lane, and a CLI newer than the site's backend never switches lanes to get round what the backend lacks. If a command says it needs AWS credentials, it is operator-only.

When the operator lane fails with `Error when retrieving token from sso: Token has expired and refresh failed` while `aws sts get-caller-identity` works for the same profile, the CLI and the AWS library this tool uses keep their SSO tokens in different files under `~/.aws/sso/cache`. Fix it on the machine, in the profile, not in the tool: add `credential_process = aws configure export-credentials --profile <profile>` under `[profile <profile>]` in `~/.aws/config`, or sign in again with `aws sso login --profile <profile>`. The tool prints both when it hits this.

## Write by default, and which commands cannot dry-run
Mutation commands **write unless you pass `--dry-run`**, and refuse `--apply` ("no longer accepts --apply"). `--help` never writes: it is answered before anything runs.

The exception: a few command-line commands that change how far agents may go, or that undo or rewrite many records, are **a dry run unless you pass `--apply`**, and their `--help` says so. They are `papyrus procedures set-rung` (command line only), `papyrus procedures set-budget` (command line only), `papyrus knowledge runs undo` (command line only), `papyrus knowledge runs restore` (command line only), `papyrus knowledge concepts migrate-tags` (command line only), `papyrus knowledge concepts backfill-labels` (command line only) and the backfills that say so in their help. Run one without `--apply`, read what it would change, then repeat it with `--apply`.

Commands that write with **no `--dry-run`** (their `--help` says `Writes: yes, immediately`): `papyrus knowledge concepts import-relation-types` (command line only), `papyrus system deployments start-rebuild` (command line only), `papyrus system deployments upload-preview` (command line only), `papyrus system pages project` (command line only) (only `--reconcile` takes `--dry-run`), `papyrus stories fire-triggers` (command line only), `papyrus guidelines versions check` (it stores its result with the version), `papyrus ideas generate-from-digest` (command line only) (it files the ideas it makes), `papyrus references add-to-local-pod` (command line only), `papyrus login` (command line only) and `papyrus logout` (command line only). Never run one to see what it does. `--help` prints `Writes:` for every command; when it says `not stated`, assume the command writes immediately.

`papyrus system pages rerender --story LINEAGE --no-invalidate --dry-run` (command line only) lists the pages it would rebuild without writing them, queuing a job or purging cached pages. This depends on the deployed site's function: older backends may re-render anyway when these flags are combined. If the site's backend has not been upgraded, use `papyrus system pages update-live --story LINEAGE --dry-run` (command line only) instead.

## Timeouts and the safe re-run rule
A write that prints `timed out` or `The read operation timed out` has an **unknown outcome**. Re-run the same command: `references create-from-catalog` derives the Reference id from the canonical URL, so a source already recorded is returned unchanged (printed as `already-existed` with its current status) and is not re-curated; links and stars are idempotent (the same link is reported, not duplicated). Do not change arguments between attempts. Do not re-run `stories create` blindly: it makes a new Story each time, so list first (`papyrus stories list --limit 5`).

## The relation vocabulary is closed
Only these names exist; never invent one:

| Relation | Used for |
| --- | --- |
| `see_also` | Story to Story (`stories related link`); a Story-to-Story link also needs an inline hyperlink in the body copy |
| `tagged_with` | Story or Reference to a concept (`stories concepts link`, `references concepts link`) |
| `uses_evidence` | Story to a Reference, in any role (`stories references link`; optional `--role` label: `consulted`, `cited`, `based_on`, `see_also` or any short label). Shown on the Story page's Related findings rail |

Reference-to-Reference links take a predicate (`related_to`, `cites`, `supports`, `contradicts`) and A Reference's or Story's tag on a concept is always written as `tagged_with`. Rows written before 2026-11-09 may still carry the legacy name `related_to` (`stories list-link-problems` reports them as "legacy: migrate"; an operator moves them with `papyrus knowledge concepts migrate-tags` (command line only)).

## Before you pitch: check what we already cover
Before you pitch a lead, create its Story or assign research, run `papyrus stories coverage "the lead in your words"` (or `--reference`, `--url` for a page already in the corpus, `--story`). It lists the published Stories and active drafts we already have on it, with the evidence, and fails with an error when a search is broken, which is never "no prior coverage". Read the Stories it lists, then record what your evidence adds and a recommendation (update, follow-up or new story) on the Story's `coverage` checklist step. This is separate from the trend scan that finds emerging leads. `papyrus guide find` has the recipe.

## When in doubt
1. Add `--dry-run` if the usage shows it.
2. Read `papyrus <group> <command> --help` (it prints the flags, whether it writes, the lane).
3. Run `papyrus guide` or `papyrus guide TASK`.


> **Stories commands (PPY-617c64).** Every `papyrus stories` command takes the Story's id as the first word, not `--story`. A command that changes a Story quotes the `--version-id` and `--revision` that `papyrus stories show ID` prints; a stale pair is refused. `--dry-run` remains only on `set-rating`. Run `papyrus stories --help` for the commands, and `papyrus stories procedure show ID` for the exact command that does each step still to do.
