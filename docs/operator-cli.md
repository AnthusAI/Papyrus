# Operator CLI (dual backend)

Specifications: [the cli chapter](../features_backend/cli/README.md) and [the pods chapter](../features_backend/pods/README.md) list the features that prove what this page describes, in reading order.

> **Agents and anyone using the CLI for editing work:** start with `papyrus guide --list` and the [packaged guides](../src/papyrus_content/data/guides/): task-first recipes with exact syntax and what each prints, the two lanes (signed-in editor and IAM operator) and which commands write by default (`papyrus guide getting-started`), and a troubleshooting table (`papyrus guide troubleshooting`). `papyrus <group> <command> --help` prints each command's usage, lane and write behaviour from the command declarations in `src/papyrus_content/grammar/`. This page is the reference for operators.

One `papyrus` command against a local pod or the cloud newsroom. Executable spec: `features_backend/cli/operator-cli.feature`.

Operators use **one** `papyrus` command on PATH (`[project.scripts] papyrus =
papyrus.cli:main`). It is a thin facade over `papyrus_content` and
`papyrus_newsroom` today; the operator surface is converging on the same argv for
**local pod** and **cloud** backends.

- **Same verbs, same flags.** Core operator commands include `papyrus references
  list`, `papyrus references show <id>`, and `papyrus assignments list`. Local pod and cloud must accept the same argv and
  return the same human-readable output shape (tabular list rows, detail blocks,
  exit codes). Executable specs live in `features_backend/cli/operator-cli.feature`.
- **Backend is config, not a second command tree.** Select `local` or `cloud`
  from project config (`backend`, `local.podPath`, `cloud.graphqlEndpoint`) or
  with `--backend local|cloud`. Do not fork the noun vocabulary per backend.
- **Local pod backend** reads the Anth.us publication submodule
  (`pods/anthus-blog`, repo `AnthusAI/anthus-semantic-knowledge-base`): story
  artifacts, hooks, and pod reference rows. It does
  **not** revive a local Markdown content store (`content/articles/`) or emulate
  hosted corpus sync, editions, or the layout solver.
- **Cloud backend** uses the existing GraphQL/AppSync newsroom (`Reference`,
  `Assignment`, editions, knowledge-query). `references show`
  without `--corpus-key` use, in order: the operator config's `defaultCorpusKey`, the
  canonical corpus of a steering file the site chose (`PAPYRUS_STEERING_CONFIG` or a
  `corpora/` file in a site's own checkout; the steering file inside the Papyrus source
  tree is the product's development default, not a site's choice), and, on a signed-in session, the backend's one
  canonical publication corpus (the same one `reporting create` uses). If the backend
  has none or several, the command fails and says to pass `--corpus-key`. Only the
  IAM lane and the local backend still fall back to the steering default shipped in
  the wheel (`threat-intelligence` today). Operators should not need `--corpus-key`
  or `PYTHONPATH=src` for the common path. A corpus key is the publication's key; the
  record id `knowledge-corpus-<key>` is accepted and means the same corpus. A list for a
  corpus that does not exist is an error that names the corpus the site serves, never an
  empty table (an existing corpus with no References still lists as empty).
  `references show <id> [--corpus-key KEY]` takes any id the other commands print: the
  record id (`...-v1`) or the lineage id that `references list` and `stories show`
  prints. With `--corpus-key` a Reference from another corpus is an error that says which
  corpus it is in.
- **Reading one thing.** `papyrus stories list` and `papyrus references list` rank from the site's [search document](search-document.md) (see below). `papyrus assignments show --assignment ID` prints one
  Assignment's status, type, queue, section, Story and holder, then its direction (what it asks for, read whole from the Assignment's
  metadata attachment), then its events. The direction prints as one `direction` row per line so a multi-line direction stays
  readable in the tab-separated output. Both are read only.
  `stories create --section` and `assignments create-research|create-reporting --section` take a
  section's id, slug or name, the same as `editorial context --section`, and store the id.
- **Object kinds are explicit.** Cloud `assignments list` rows are GraphQL
  `Assignment` work records (`kind: newsroom-assignment`). Local `assignments
  list` rows are Kanbus **pod stories** (`kind: pod-story`), not GraphQL
  Assignments. A pod story's `assignment` **stage** is Kanbus workflow state —
  use `kbs` for board columns and transitions. Cloud `references` rows are
  GraphQL `Reference` records (`kind: cloud-reference`); local rows are pod
  evidence/source artifacts (`kind: pod-reference`).
- **`kbs` stays the board.** Kanbus owns issues, columns, screenshots, and
  workflow transitions. `papyrus` owns newsroom objects (references, assignments,
  editions, knowledge). Do not merge `kbs` into `papyrus`.
- **Auth: signed in by default, IAM only when named.** Every command runs as the
  person signed in with `papyrus login <site>`. Operator work names the operator
  lane, `papyrus --auth iam <group> <command>` (or `PAPYRUS_GRAPHQL_AUTH=iam`),
  and then signs with the AWS credential chain (`AWS_PROFILE`). With no session
  and no lane named, a command refuses before it does anything and names both
  (`papyrus login <site>`, `papyrus --auth iam`); it never picks AWS credentials
  by itself. Workers and the deploy and CI steps that run as their own role
  declare the lane in their own definitions ([CLI login](cli-login.md#the-signed-in-lane-is-the-default-iam-only-when-named)).
  Missing credentials on either lane print recovery guidance, not a Python traceback.
- **Local pod references** live under `stories/<story-id>/references/*.json`.
  `papyrus references add-to-local-pod --backend local` requires `--story <story-id>`
  or `local.defaultStory` in operator CLI config; never hard-code a story path.
  Same URL within the same corpus is an identity: re-register must refuse rather
  than overwrite accepted `status`/`why`/`title`. `accepted` and `pending` rows
  require a non-empty `--why`; `rejected` with empty why writes no row. List
  output includes `url`; show output includes `url` and `why`.
- **Kanbus `project_key` is stable.** Changing `.kanbus.yml` `project_key` does
  **not** remint existing issue ids or filenames under `project/issues/`. After a
  key change, legacy ids (for example `WIKI-*` rows when the key is `ANTH`) keep
  their old prefix; `papyrus` local-pod commands warn when legacy prefixes are
  detected. Pass `--story` explicitly; do not assume new work lands on a retired
  story id.

`lib/layout-plan.ts` owns the edition layout-plan contract:

- `EditionLayoutPlan` is stored with edition content as editorial intent, not
  solved geometry.
- Amplify stores this shape on `Edition.layoutPlan`.
- The plan is composable: `pages[]` contain `regions[]`, and regions contain
  typed `blocks[]`.
- Page presets currently include `front.mosaic`, `page.regionStack`,
  `page.railMain`, and `page.full`.
- Region types currently include `stack`, `split`, `railMain`, `strip`, and
  `fullPage`.
- Block types currently include `articleFrame`, `itemFrame`, `mediaCluster`,
  `itemStack`, `promoStrip`, `adBlock`, `rule`, and `masthead`.
- `articleFrame` presets currently include `front.teaser`,
  `article.standard`, `article.mediaInset`, and `article.mediaPrelude`.
- Media placement uses responsive intent: anchor, span range, vertical
  placement, collapse policy, crop policy, and wrap behavior.
- `articleFrame.typography.headlineScale` names the headline treatment with
  canonical newspaper terms: `banner`, `feature`, `standard`, `rail`, or
  `brief`. Do not infer headline scale from array position or patch it with CSS.
  When a user asks for a larger or smaller headline, map that request to one of
  these scale names and state the chosen name back in the implementation notes.
- `articleFrame.editorialPriority` names sequential importance with canonical
  terms: `primary`, `secondary`, `tertiary`, or `supporting`. This is separate
  from visual role and headline scale. In `front.mosaic`, one-column layouts
  use this priority so the `primary story` appears first even if it is centered
  or offset in a wide layout.
- `articleFrame.composition` can place label, headline, deck, byline, media,
  and pull quote slots on a local grid. Title slots reserve chrome above the
  body. Lead slots become solver-owned display obstacles inside the body and do
  not consume article cursors.
- Runtime validation uses Zod. A missing or invalid required plan is a
  publishing error; do not add a compatibility layer for previous plan shapes.
- Solved geometry, line positions, selected rectangles, and Pretext cursors must
  not be stored in the plan.

`lib/newspaper-layout.ts` owns layout and solver state:

- `ArticleFlow` tracks one article's current Pretext cursor and placed ranges.
- `PlacedTextRange` records `{ articleId, pageId, blockId, startCursor,
  endCursor, exhausted }`. Treat this as the source of truth for continuation
  correctness.
- `SolvedPage`, `SolvedRegion`, and `SolvedBlock` are the renderer contracts.
- `SolvedFurniture` includes image, pull quote, media cluster, and ad
  furniture with explicit solver-owned geometry.
- `buildNewspaperLayout(items, pageWidth, viewportHeight, layoutPlan)` receives
  generic publication items and the validated edition plan.
- The browser/client solver trusts the repository-normalized plan. Keep Zod
  validation in the content boundary and server/tooling path so Zod does not
  bloat the client newspaper bundle.

`components/newspaper.tsx` should remain mostly a renderer. It can map solved
objects to markup and CSS variables, but it should not decide text cutpoints,
page heights, section splits, or image variant scores.

`features/` owns executable BDD layout scenarios:

- `.feature` files are the durable behavior artifact. Keep them readable and
  product-level.
- Step definitions may use Playwright and geometry helpers to inspect DOM
  rectangles, but do not copy those details into scenario prose.
- Prefer adding a named fixture set in `lib/layout-scenarios.ts` when a bug
  depends on article length, viewport size, images, or pull quotes.
- Do not store test scenarios or edge-case fixtures in production edition
  records.
- The home page accepts `?scenario=<id>` as a content-source selector. It should
  go through `ContentRepository.loadEditionContent`, not bypass the content
  boundary in the renderer.
- The client exposes `window.__PAPYRUS_LAYOUT__` plus
  `window.__PAPYRUS_SCENARIO__` for test assertions.
- Scenarios should assert both rendered geometry and solver choices when a rule
  matters. For example, a blank-column repair should check that no continuation
  column is dead and that the intended image or furniture template won.

## Picking the site without a file

Signed in with `papyrus login`, an editor runs a newsroom command from any directory with no `amplify_outputs.json`,
`PAPYRUS_GRAPHQL_ENDPOINT`, `PAPYRUS_TENANT_ID` or AWS login. Name the site before the command,
`papyrus --site shipped.anth.us guidelines context show`, or set `PAPYRUS_SITE`; otherwise the site the
working directory declares in `infra/site.json` is used, then an `amplify_outputs.json`, then the only signed-in site. Several
signed-in sites and no choice is an error that lists them. The flag is leading because several commands take their own `--site`
after the command name, and those keep their meaning. An operator on the IAM lane (`papyrus --auth iam`) is never sent to a signed-in site
by the directory or the only-site rules. Full order, the site file that carries the tenant, and the upgrade hint for an unknown
command: [CLI login](cli-login.md#picking-the-site-for-a-command). Executable spec: `features_backend/cli/cli-site-selection.feature`.

`stories save-revision` follows the same lane rule as `link-reference`: signed in, the version names the signed-in person and
`--author-label` is optional and ignored; on the IAM lane (`--auth iam`) it is required. `stories save-revision-from-files --images` is an
editor's command that needs only the sign-in: its pictures go through upload slots and the site's image function stores them and saves the
version in one step ([story-reporting.md](story-reporting.md#saving-a-draft-with-its-pictures)). The hosted tools do not offer it, because it
reads a folder.

Picture work is sign-in only, for operators too (PPY-7ddedb). Every `images` command and `stories save-revision-from-files` is refused on the
IAM lane before anything reaches the site: `papyrus --auth iam images apply ...` answers `forbidden` with the usage `papyrus login <site>`.
The site's image door admits an editor's sign-in and records the client it came through; AWS credentials carry neither. Sign in with
`papyrus login`, unset `PAPYRUS_GRAPHQL_AUTH`, and run the command without `--auth iam`. Each command's help says "sign-in only".
[Operating without AWS](operating-without-aws.md#pictures). Executable spec: `features_backend/cli/picture-work-needs-sign-in.feature`.

Run from inside a Papyrus checkout, an installed `papyrus` stops at `papyrus-root-guard`, because it is a different install from that
checkout's. The message tells you to run it from another folder (any folder outside a Papyrus checkout) or to use the checkout's own
`poetry run papyrus`. `--allow-cross-root` (or `PAPYRUS_ALLOW_CROSS_ROOT=1`) is an explicit choice to run the install there anyway; the
check itself is unchanged.

## One grammar, one transition

`papyrus` is moving to the same command grammar the hosted `papyrus` tool serves: `<group> [<sub-noun>] <verb> [<id>] [--flag value]`, defined once in `src/papyrus_content/command_registry.py` and parsed by `command_grammar.py`. A group moves when its own `grammar/<group>.py` sets `Group(..., cli_migrated=True)`. The first two are `today` and `sites`.

- **Every group is claimed whole.** Bare `papyrus`, `help`, `guide` and every group are answered by `grammar_cli.py`; the old dispatch (`papyrus/cli.py`) keeps no group and only reports an unknown word as unsupported. An old route of a moved group is an `unknown_command` like any other unknown word; the grammar keeps no table of removed names.
- **Bare `papyrus`** prints the grammar's groups by newsroom job and then the signing-in and backend notes. `papyrus guide` lists the guides, the same ones the hosted tools serve; `papyrus guide NAME` prints one.
- **`--json`** prints the envelope the hosted tool returns: `{"ok": true, "result": ...}`, or `{"ok": false, "error": {code, message, usage}}`. Without it, a command prints its text form. A mistake in the line exits 2 and prints the message and the usage line; a refusal from the site or a tool exits 1.
- **`--body-file PATH`** fills a command's text argument (the Markdown of a Story) from a file, and `--body-file -` reads standard input. It is the CLI spelling of the tool's `body`.
- **`--front-matter-file PATH`** fills a Story write's `--front-matter` (the YAML front matter) from a file, the file `stories export-files` writes. It is the CLI spelling of the tool's `frontMatter` and applies to `stories save-revision`, `save-revision-from-files` and `create`; the commands that take their own `--front-matter-file` (`export-files`, `measure-text`, `import-translation`, `import-edition`) are unchanged.
- **`--site`** names the site by id or domain, before or after the command (or `PAPYRUS_SITE`). With one signed-in site it is optional. With several, and no `infra/site.json` in the directory, a command that names none is refused with `site_required` and the list; nothing on the server remembers a current site. `papyrus sites list` shows each signed-in site with your role and the one a bare command would use. A site you are not signed in to is `unknown_site`.
- **Operator commands.** An editorial verb runs on either lane with the same result as the hosted tool. An operator-write verb is refused unless you run it with AWS credentials: `papyrus --auth iam <words>`.

`papyrus today` has changed with the move: `--json` now prints `{ok, result}` rather than `{ok, command, ...}`, the runs are listed only with `--runs`, and it passes the root guard like every grammar command. Executable spec: `features_backend/cli/cli-grammar-front-end.feature`.

`references` and `knowledge` have moved too (PPY-617c64, PPY-08bb30). `references show|read-text|add|approve|reject|set-rating|clear-rating|set-section|link-concept|unlink-concept` and `knowledge proposals|concepts|sections|relations` are grammar commands, so `references show <id>` takes the id as a word (an accepted Reference carries `acceptance`: automatic by the Cyclotron or a rule, a person's, an agent's, the catalog's or unrecorded, and `references list` marks each accepted row the same way), a `--json` flag prints `{ok, result}`, `references create` takes `--stars` and `--section` (PPY-22f25f; the old `--rating` is refused with a hint), and every write quotes the revision it read (`--version-id` and `--revision` for a Reference, `--revision` for knowledge) and is refused as stale when the row moved. Removed: `references text` (now `read-text`), `references decide`, `references set-stars` (now `set-rating`; `clear-rating` clears), `references concept-search|concept-get` (now `knowledge concepts search|show`), `references approve|reject --delegation-file` (the delegated relay is retired), `knowledge entities accept|reject|merge|list`, `knowledge clusters list|accept|reject` and `knowledge relations accept|reject` (now `knowledge concepts adopt|merge`, `knowledge proposals list|approve|reject`); each prints a hint with the new words. The rest of the two groups moved after them (legacy-routes slice, nothing is left in the old dispatch). Typed commands, also on the hosted tools: `references related link ID --to REF [--predicate related_to|cites|supports|contradicts] [--note TEXT]` (the old `references link --to-reference`) and `guidelines context show [--section S] [--story S] [--assignment A] [--max-characters N]` (the old `editorial context`; it prints the pack's text, `--json` prints the whole pack, and `--publication` and `--backend cloud` are gone). Command-line commands that pass their words through unchanged, each with `--help`: `references create-concept` (the old `references link --concept NAME --create`, the only way to make a Concept, so the hosted tools never can), `references add-to-local-pod`, `list-link-problems`, `list-duplicates`, `add-label|remove-label|list-labels`, the catalog commands, the text and metadata pipeline (`fetch-source-documents`, `extract-text`, `generate-metadata-from-text`, `show-process-status` and the rest, without the old `find-` and `process-` prefixes), `curate-quality`, `backfill-*` and the proofs, `knowledge runs run-cloud-stage|list|undo|restore|publish|extract-concepts`, `knowledge snapshot write|archive`, `knowledge corpus export|query|update-vector-index`, `knowledge concepts rename|edit-aliases|describe|accept-description|set-page|link|change-kind|create|list-duplicates|write-registry|import-relation-types|backfill-relations|migrate-tags|backfill-labels|list-labels|localize-labels`, `knowledge proposals name-cluster`, `knowledge ontology ...`, `knowledge topics ...`, `knowledge signals report-concepts|report-trends`, `knowledge wiki sync|publish` and `guidelines show-policy-pack|import-style-profile|list-policies|import-starter-policies|ensure-default-policies|add-policies|export-policies|apply-copy-edits|check-unchecked-drafts`. A command an editor can run signed in works on a `papyrus login` session; the others need AWS credentials (`papyrus --auth iam`), as `knowledge concepts merge` does. `references request-delegation` is gone with the delegated curation relay. An old word answers with its new words and runs nothing; where an old word became a sub-noun (`knowledge runs`, `knowledge snapshot`, `knowledge signals`) it answers with that sub-noun's own list of commands. The scheduled knowledge run's container now starts `papyrus knowledge runs run-cloud-stage`, so the scheduled-jobs stack and the image are released together. Executable specs: `features_backend/references/reference-curation-grammar.feature`, `features_backend/knowledge/knowledge-curation-grammar.feature`.

### images, figures, guidelines and system

These four moved to the grammar (PPY-9ee137, PPY-7f1d9e), and the `ops` group is gone. An old route answers with its new words and runs nothing.

| Was | Now |
|---|---|
| `images capabilities`, `prompt`, `round`, `show` | `images capabilities show`, `preview-prompt`, `list-candidates`, `show-candidate` |
| `images profile get`, `diff`, `save`, `history` | `guidelines show`, `diff`, `save-version`, `list-versions` with `--kind image` |
| `images profile resolve`, `init`, `example add`, `example remove` | `images style resolve`, `draft-style`, `add-style-example`, `remove-style-example` (and `upload-picture` for the file) |
| `figures directive`, `rules`, `primitives`, `variant` | `figures directive show`, `show-rules`, `show-primitives`, `save-variant` (and the new `figures check`) |
| `guidelines history`, `save`, `check`, `export`, `convert` | `guidelines versions list`, `save-version` or `save-files`, `check-files` or `check-draft`, `export-files`, `system content convert-guideline-files` |
| `editorial check`, `suggest`, `check-version`, `languages` | `guidelines checks run`, `suggest-rewrite`, `check-version`, `list-languages` and `set-languages` |
| `ops content update-live`, `rerender`, `inspect-page`, `project`, `renditions` | `system pages update-live`, `rerender`, `inspect`, `project`, `create-renditions` |
| `ops content rebuild`, `upload-preview` | `system deployments start-rebuild`, `upload-preview` |
| `ops content publish-gate`, `inspect`, `schema-check` | `system config set-publish-approval` (the setting is read with `system config show`), `check-access`, `check-schema` |
| `ops content list`, `seed-edition`, `markus-derive`, `import-markus`, `export-published`, `copy-backend`, `convert-bodies`, `adopt-tenant-data`, `backfill-tenant-id` | `system content list-published`, `seed-edition`, `derive-markus`, `import-markus`, `export-published`, `copy-backend`, `convert-bodies`, `adopt-tenant-data`, `backfill-tenant-id` |
| `ops content publish`, `unpublish`, `refresh` | `stories publish`, `unpublish`, `refresh-page` (the stories slice) |
| `ops corpora status`, `worker-bootstrap`, `sync-from-cloud`, `sync-to-cloud`, `ops site copy` | `system corpora check-local` (the local steering check; `system corpora show` reads the site's corpora), `bootstrap-worker`, `sync-from-cloud`, `sync-to-cloud`, `system site copy` |
| `ops categories`, `ops relations`, `ops messages` | `knowledge topics`, `knowledge concepts import-relation-types`, `backfill-relations`, `list-labels` and `migrate-tags`, `system messages` |

- **Operator commands of `system`** take every word after the verb unchanged (`--json`, `--help` and all), exactly as the command they replaced did; `--help` is answered first, with no credentials and no site, and never runs the command. They need `papyrus --auth iam`, except one that names its own lane, such as `system content export-published --auth guest`.
- **`--version-id` and `--revision`** replace `--expected-current-version-id` and the language settings' `--dry-run`-only editing: `guidelines save-revision` and `save-files` quote the version-id `show` printed, `set-languages` quotes the revision `list-languages` printed, and a stale one is refused.
- **Commands that run on this machine** (`figures render`, `show-directive`, `localize`, `save-variant`, `show-rules`, `show-primitives` and `guidelines files check`) need no site and no sign-in until they read the site's design system or rules.
- A figure command that finds problems, and `guidelines files check` when an error rule finds something, exits 1.

### ideas, editions, videos, readers and the other editorial commands

Four groups moved whole to the grammar: `ideas`, `editions`, `videos` and a new `readers` group, which takes in the old `proposals` commands and `reader feedback export` (a top-level `proposals` beside `knowledge proposals` invited mistakes). The rest joined existing groups. An old route answers with its new words and runs nothing; every command still passes the words after it, unchanged, to the function it always ran, on the lane it always ran on (signed in with `papyrus login`, or AWS credentials with `papyrus --auth iam`), apart from the two that need `--auth iam`: `stories backfill-reference-links` and `knowledge sections translate-labels`.

| Was | Now |
|---|---|
| `ideas digest`, `synthesize`, `trends`, `monitor-stories`, `migrate-proposals`, `labels`, `select` | `ideas write-digest`, `generate-from-digest`, `generate-from-trends`, `generate-from-monitors`, `convert-old-proposals`, `export-decisions`, `choose-for-sections` |
| `videos seed` (`render` and `attach` keep their words) | `videos render-lead-stories` |
| `proposals create`, `list`, `show`, `transition` | `readers file-proposal`, `list-proposals`, `show-proposal`, `move-proposal` |
| `proposals approve`, `decline`, `override`, `pin`, `unpin`, `hold`, `release` | `readers approve-proposal`, `decline-proposal`, `override-proposal`, `pin-proposal`, `unpin-proposal`, `hold-proposal`, `release-proposal` |
| `proposals exclude-votes`, `undo-exclusion`, `needs-a-look`, `publish`; `reader feedback export` | `readers exclude-votes`, `restore-votes`, `list-vote-alerts`, `publish-proposals`, `export-feedback` |
| `ratings set`, `suggest`, `confirm`, `suggestions-review` | `stories set-rating` (it quotes the `--version-id` and `--revision` that `stories show` printed), `suggest-rating`, `confirm-rating`, `raise-rating-review` |
| `items link-references` | `stories backfill-reference-links` (operator) |
| `sections import`, `update`, `concepts`, `labels` | `knowledge sections import-from-file`, `update`, `list-concepts`, `link-concept` and `unlink-concept`, `translate-labels` (operator) |
| `sections import-doctrine`, `doctrine set` | `knowledge doctrine import-from-file`, `update` |
| `sections recount-summary`, `backfill-feed-fields`, `backfill-operational-indexes`, `prune-attachments`, `repair-message-status` | `system content recount-newsroom-summary`, `backfill-feed-fields`, `backfill-operational-indexes`, `prune-attachments`, and `system messages repair-status` |
| `messages export-legacy-comments`, `import-legacy-comments`, `scrub-inline-content`, `backfill-message-body`, `backfill-note-message-body`, `migrate-insights-to-notes` | `system messages export-legacy-comments`, `import-legacy-comments`, `scrub-inline-content`, `backfill-bodies`, `backfill-note-bodies`, `convert-insights-to-notes` |
| `messages list`, `messages handle` | `reviews list-submissions`, `reviews mark-submission-handled` |
| `home-page snapshot`, `batch register-catalog`, `batch enrich-references`, `publication init` | `system pages write-home-page-snapshot`, `system corpora register-catalog-in-batches`, `system corpora enrich-references-in-batches`, `system site create-publication` |

- **An agent suggests and a person confirms.** `stories rating suggest` and `stories rating confirm` run on the hosted `papyrus_write` tool too (they run the rating operations): an agent's suggestion is recorded beside the rating and never in it, and an agent's `confirm-rating` is refused as a person's decision.
- **`--site` after one of these commands** is the command's own flag (`ideas generate-from-monitors --site shipped` names a publication, `stories backfill-reference-links --site KEY` a corpus); only a leading `papyrus --site SITE` chooses the signed-in site.

## Hints after a command

An answer may end with `hint` lines (with `--json`, a `hints` list beside `result`): a command worth running next, with this answer's values filled in, and one sentence saying why. They never run anything. Shape and rules: [agent guidance](agent-guidance.md#hints).

## Creating stories and discovering commands

`papyrus stories related link LINEAGE|SLUG --to LINEAGE|SLUG [--note TEXT]` links a story to one related story for its See also block with the one official `see_also` relation (no relation can be chosen; one target for each command); a link in either direction counts as the same link, so repeating writes nothing, and a target that is not published yet is warned about. `papyrus stories related unlink LINEAGE|SLUG --to LINEAGE|SLUG` takes the link back (it is kept as superseded). `stories show` lists a story's related stories and see-also References (and any item-to-item relation under a non-official name). After a write that created a link the site re-renders the affected published story pages with no purge (visible within about five minutes; a failure is a warning). `stories concepts link` does the same for its story; `references concepts link` re-renders nothing (`references concepts unlink` removes a Reference's tag). See [Linking stories to each other](story-reporting.md#linking-stories-to-each-other).

`papyrus stories concepts link LINEAGE|SLUG --concept NAME|#HASHTAG|NODEKEY [--note TEXT]` (and `stories concepts unlink`) and `papyrus references concepts link ID --concept NAME [--note TEXT]` tag a story or a Reference with existing accepted concepts (`tagged_with`; exact matches only; a concept is never created; an existing or rejected tag is left alone; the public wiki page is checked). `papyrus stories list-link-problems [--story ...]` and `papyrus references list-link-problems (--reference ID | --corpus-id ID)` are read only audits of links and tags that are not the official shape. `papyrus knowledge concepts migrate-tags [--site KEY|--corpus-key KEY] [--limit N] [--apply]` (IAM lane; **dry run by default**) moves the legacy `related_to` concept tags of stories and References to `tagged_with` and retires the old rows (`superseded`, never deleted); `check-links --legacy-only` counts what is left. See [Tagging with concepts](story-reporting.md#tagging-with-concepts) and the [migration runbook](concept-tag-migration-runbook.md).

`papyrus stories links suggest LINEAGE|SLUG [--kinds articles,posts,references] [--limit N] [--min-score S] [--include-linked] [--json]` (read only) ranks related articles, posts and accepted References from the story's concepts and the concepts near them, with the shared concepts, the path and the ready `link-story` command; `papyrus knowledge related list NAME|#HASHTAG|NODEKEY [--limit N]` lists the concepts near a concept; `papyrus knowledge concepts search "free text" [--limit N]` (or `--list`) finds accepted concepts by name and, where the site has a concept index, by meaning, exact names first, duplicates flagged. See [Suggesting related content](story-reporting.md#suggesting-related-content).

`papyrus stories suggest-associations (--story LINEAGE|SLUG | --reference ID) [--kinds articles,posts,references] [--limit N] [--json]` (read only, no embedding key needed) builds one query from the item's own title, summary and opening words, finds the accepted concepts that text names (name, alias or #hashtag as whole words, ranked by rarity and position; by meaning too when an embedding key and vector index exist), seeds `suggest-links` with them so an untagged item still gets related articles, posts and References, and prints the exact `link-concept` / `link-story` command for each. See [Suggesting related content](story-reporting.md).

`papyrus stories backfill-reference-links --site KEY [--role LABEL] [--json] [--dry-run]` links the stories whose text already links to a Reference's address to that Reference (see [Stories based on a Reference](reference-curation-pipeline.md#6a-stories-based-on-a-reference-core-rules)); it writes unless `--dry-run`.

`papyrus system content migrate-reference-links [--apply] [--json]` (operator lane) folds the retired story-to-Reference `see_also` links into the one Reference link (`papyrus stories references link`, role `see_also`) once per site, right after the release that carries it. It is a dry run until `--apply`: it prints the old edges found, how many it would link, how many Stories and the existing links by role, and writes nothing. It retires each old edge and deletes nothing, and a repeat finds none. Then project the site again (`papyrus system pages project --reconcile`, dry run first). See [story reporting](story-reporting.md#references-one-link-an-optional-role) and [the Related findings rail](surfable-site.md#the-related-findings-rail).

`papyrus references list-duplicates [--format text|json] [--groups] [--skip-text-hashes]` is a read-only report of duplicate References in the publication the CLI is configured for. It groups current References that share an identity key (canonical URL, arXiv id, DOI, captured-text hash; [the identity gate](automated-processes.md#reference-identity-the-one-gate-for-every-path-that-creates-a-reference)) and counts same-title groups as candidates, never as duplicates. `--format json` prints the counts and every group's members; `--groups` adds them to the text output; `--skip-text-hashes` skips reading the attachments. It writes nothing. Spec: `features_backend/references/reference-identity.feature`.

`papyrus references backfill-publication-dates --corpus-id ID [--parallel N] [--dry-run] [--json]` fills in `Reference.sourcePublishedAt` for References curated before the publication-date stage existed. For every current http(s) Reference of the corpus whose curation card has no `publicationDate` it captures the HTML page the way curation does (same link exploration, so the same robots and timeout rules) and runs only the date stage (the date goes on `sourcePublishedAt`, the provenance on the curation card, which a Reference without one gets in minimal form): no summary, no GROBID, no model cost. A Reference that already has a date is recorded as source `monitor` without a fetch; a page that declares none stays null; PDFs are skipped (the PDF path resolves them). It writes unless `--dry-run`, which prints `would-set` lines (reference id, date, source, precision). `--parallel` sets the worker count (default 8). The summary line counts scanned, alreadyResolved, resolved (by source), keptMonitorDate, unknown, fetchFailures and skippedPdf. Re-running touches only what is still unresolved. The p.apyr.us corpus is `knowledge-corpus-ai-ml-research`; an empty corpus prints a message naming the id it looked for. See [idea context packs](idea-context-packs.md#23-two-dates-on-every-reference).

`papyrus references suggest-links --corpus-id ID --reference-id ID [--dry-run]` suggests related References and concepts for one Reference from the vector index (the Reference's stored summary vector is the query; no embedding call) and writes them as `suggested` links; it writes unless `--dry-run`. How many it keeps is the largest drop in similarity among the first half of the top results. The p.apyr.us corpus is `knowledge-corpus-ai-ml-research`; an empty corpus prints a message naming the id it looked for. See [idea context packs](idea-context-packs.md#32-suggesting-related-references-and-concepts).

`papyrus stories list|search` and `papyrus references list|search` rank Stories and References best first from the site's [search document](search-document.md): `papyrus stories list [--stage STAGE] [--status S] [--type TYPE] [--section ID|SLUG|NAME] [--min-stars N] [--since DATE|7d] [--include-archived] [--language TAG|all] [--sort quality|recent|stars] [--limit N] [--next-token T]`, `papyrus stories search <words> [same flags]`, `papyrus references list [--status pending|accepted|rejected] [--section S] [--min-stars N] [--min-prediction 0-1] [--since DATE|7d] [--sort quality|recent|stars|prediction] [--limit N] [--next-token T]` and `papyrus references search <words> [same flags]`. `--type` takes one of the site's own Story types (`storyTypes` in its `projection.json`, such as `release`, `article` or `post`), read from the checkout or `PAPYRUS_SITE_STATIC_DIR`, the same list `create` and `update` check against; a command line with no `projection.json` to read accepts any lowercase type name, and the hosted tool does the same. They run on a `papyrus login` session (editors and admins, no AWS credentials), read only, and need the document built on the site. They replaced `stories list --sort rank|--bucket|--stars|--max-stars`, `references list --order|--corpus-key` and `references search --show|--cursor`. On the command line `references list --backend local|cloud` picks where one run lists from (the operator config chooses otherwise): `local` lists the local pod, newest first, in the publication's default corpus, with no site, sign-in or AWS credentials; `cloud` is the search document above. `--backend` is never a hosted tool argument. Search by meaning (`references search --by-meaning`) is a follow-up; its code stays in `references_search_cli.py`. A Story told in several languages is **one row** in `stories list`, its original, with a `translations` list (language, stage, status, sync state, last change), the same one-card-per-Story picture as the newsroom board (Ryan, 2026-12-12); the default is grouped so that an MCP-only agent sees what an editor sees, and `--include-translations` lists every language version as a row of its own with no `translations` list. The translations of a page are read in batches of the language-group index (25 groups to a request), never one request for each Story.

`papyrus system search-document rebuild [--kind stories|references|all] [--corpus-key KEY[,KEY...]] [--no-text] [--write]` (operator lane, `papyrus --auth iam`) builds that document; it previews unless `--write`, reads Stories by head stage and References by curation status (no scan), and writes nothing on a second run.

`papyrus references capture-transcripts [--site HOST] [--corpus-key KEY[,KEY...]] [--status accepted,pending] [--limit N] [--pace SECONDS] [--dry-run]` reads the transcripts of videos the newsroom holds no content for and saves them. **Run it on a non-cloud connection**: YouTube refuses cloud and data-centre addresses (no cloud function tries, see [the curation pipeline](reference-curation-pipeline.md#4d-video-transcripts-the-worker-2026-11-04)), and on one it stops after two waits with a message saying so. Anyone signed in with `papyrus login` can run it (editors and admins; no AWS credentials, no new permission): it saves each transcript with the same `correctReferenceCapture` action the newsroom's capture panel uses, as you. It finds the videos through the sparse content-needed index ([reference feed indexes](reference-feed-indexes.md#the-content-needed-index)), newest first, never by scanning. **Unlike the backfills it writes unless you pass `--dry-run`**, and `--help` is safe to run. `--status` takes `pending`, `accepted`, `rejected` or `all` (default `accepted,pending`); `--corpus-key` defaults to the site's one canonical publication corpus (read through its role index, the corpus `reporting create` uses; no table is listed); `--pace` is the wait between YouTube requests (default 3 seconds); `--limit` is the only cap and is off by default. Each video prints one flushed line (`captured`, `no_transcript`, `unavailable`, `unsupported_platform`, `failed`, `already_handled`, `too_large`); a failure never stops the run, and a second run continues where the first stopped. `--dry-run` lists what would be read and contacts neither YouTube nor the save action. It needs the optional package: `poetry install --extras transcripts` (or `pip install "papyrus-newsroom[transcripts]"`); without it the command says so before doing anything. Exit status: 0 done, 2 refused or not signed in, 3 YouTube blocked this connection.

`papyrus references capture-thumbnails [--site HOST] [--corpus-key KEY[,KEY...]] [--status accepted,pending] [--limit N] [--pace SECONDS] [--bucket NAME] [--identity-pool-id ID] [--write]` gives each video Reference its own thumbnail ([the curation pipeline](reference-curation-pipeline.md#4e-video-thumbnails-2026-11-04)): it fetches the picture from the platform (YouTube's address is built from the video id; Vimeo, Dailymotion, Loom, Wistia and TED are asked through oEmbed), checks it is a real picture, copies it to `media/assets/reference-thumbnails/` in the site's media bucket and records the path on the Reference with the `correctReferenceCapture` action. **On the command line, run it where the platforms answer, not on a cloud machine.** Through the hosted tools the site's own server fetches and stores, at most 5 videos a call with `--write`, and takes neither `--bucket` nor `--identity-pool-id`; if a platform refuses the server, nothing is recorded and the command line is the way. Signed in with `papyrus login` as an editor or admin; no AWS credentials. **It previews by default** (like `backfill-medium`, unlike `capture-transcripts`): it lists the videos that would be fetched and contacts nothing until you pass `--write`. The first `--write` run is the one-time backfill; it finds videos through the medium index and skips every video that already has a thumbnail or a recorded `none`, so a second run does nothing for them. `--pace` is the wait between videos (default 1 second); `--limit` is the only cap. Each video prints one line (`stored`, `none`, `failed`, `already_have`, `would_fetch`, `not_a_video`). Three platform refusals in a row stop the run with exit status 3; a storage fault stops it with 2. It needs a site whose data API has the `thumbnailPath` field.
`papyrus references create-from-catalog` prints `created` for each Reference it filed and `already-existed` (with the Reference's current status; the requested status is not applied) for a URL already recorded in the corpus, and queues, for each new Reference, one request that the router's five minute task answers by capturing the text, writing the summary and copying the curation onto the Reference before it predicts ([enrichment of a Reference created by hand](reference-curation-pipeline.md#2b-a-reference-created-by-hand-is-enriched-before-it-is-predicted-ppy-d683da-ppy-47e246)). With AWS credentials it also attaches the link preview. When the catalog holds videos it prints `N videos need a local run: papyrus references capture-thumbnails --write and papyrus references capture-transcripts`: the cloud cannot read a video platform's picture or transcript, so run those two where the platform answers (`capture-transcripts` writes by default, `capture-thumbnails` previews until `--write`).

`papyrus references queue-enrichment (--site KEY | --corpus-key KEY[,KEY...]) [--dry-run]` is the one-time backfill that queues the same enrichment for References created before that change and not captured in full. It writes queue rows in production, so run it with `--dry-run` first and only with the owner's approval; a second run adds nothing.

`papyrus references repair-titles [--site HOST] [--corpus-key KEY[,KEY...]] [--status accepted,pending] [--limit N] [--pace SECONDS] [--fetch] [--write]` is the one-time repair for References whose title is their own web address ([the curation pipeline](reference-curation-pipeline.md#4f-a-reference-is-titled-with-its-page-not-its-address-2026-11-05)). Signed in with `papyrus login` as an editor or admin; no AWS credentials. **It previews by default**: it reads the site's own records only and prints, per Reference, `would_set` (the page's title is already stored in the link preview or the capture card, so no fetch is needed) or `would_fetch` (nothing stored). `--write` records the stored titles with the `correctReferenceCapture` action (`pageTitle`), which the server accepts only for a title that is still an address; `--write --fetch` also reads the pages of the rest, one page per Reference, paced by `--pace` (default 1 second), and says `no_title` with the reason and the readable name the card will show for a page that is blocked, unreadable or declares no usable title. It finds the References through the feed-state index (never a scan), skips every title that is not an address, and a second run only meets what is left. The site's backend must carry the `pageTitle` action first: an older one answers with a one-line advice to deploy, and nothing is written. Exit status: 0 done, 2 refused or not signed in. Spec: `features_backend/references/reference-page-titles.feature`.



`papyrus references backfill-word-index (--site KEY | --corpus-key KEY[,KEY...] | --all-corpora) [--word-table NAME] [--outputs PATH] [--write]` fills the [word index](reference-search.md#word-index) the References search reads, for the References that existed before the table did. Run it once per site, right after the deploy that adds the table. It previews by default (one line per Reference it would index, then the counts) and writes nothing until `--write`. It reads References by curation status (never a scan), skips a Reference already indexed so a second run writes nothing, and changes no Reference. It needs AWS credentials for the word table (the operator lane); the table name is `--word-table`, `PAPYRUS_REFERENCE_WORD_TABLE`, or `custom.referenceWordIndex.tableName` in `amplify_outputs.json`.

`papyrus references backfill-public-fields (--site KEY | --corpus-key KEY[,KEY...] | --all-corpora) [--write]` sets the attributes a public block will read from an index ([the public-blocks attributes](reference-feed-indexes.md#the-public-blocks-attributes), PPY-7f1e54): `publicFeedKey` and `publicOrderKey` on every accepted Reference and on every pending one with a stored prediction of at least 0.5, and `cardImage`, `cardSummary`, `cardSiteName` and `cardPageTitle` copied from each such Reference's preview (a video's picture is its own thumbnail copy). It previews by default (like `backfill-medium`): one line per Reference it would change, then the counts, and nothing is written until `--write`. It is an operator command (AWS credentials, `PAPYRUS_GRAPHQL_AUTH=iam`). It reads the pending index only down to a prediction of 0.5 and each public row's preview once, changes no vote, and writes nothing on a second run. Run `backfill-feed-keys` first on a site whose pending rows have no prediction keys, and run this once per site before the release that adds the index.

`papyrus references retire-junk-suggestions [--execute]` lists the open vector-made concept suggestions whose concept is an author or a bookkeeping node (comment, rating, relevance, coverage, editorial form). It writes nothing without `--execute`; with it, each is marked rejected (by `auto:cleanup`, reason `not_a_concept`), so it leaves the queue and is not offered again. Nothing is deleted.

`papyrus stories create --title TEXT [--type TYPE] [--section KEY] [--stage idea|assignment|reporting] [--summary TEXT] [--brief TEXT] [--reference ID ...] [--with-assignment]` mints a content item at the chosen stage (default `idea`) without opening an Assignment (each `--reference` is a Reference the story is based on, linked `based_on`); `--with-assignment` also opens the `reporting.candidate` Assignment on it (the same path as `papyrus assignments create <story> --kind reporting`). `reporting create`, `research create` and the `run` commands resolve the corpus from the backend's canonical publication corpus when `--corpus-key` is omitted (`papyrus system site create-publication` creates it on a fresh backend).

`papyrus stories update LINEAGE --version-id <version-id> --revision <revision> --type TYPE [--dry-run]` changes the type of a story that is not published yet (a draft, idea or in review). `--type` on `create` and on `set-type` is a lowercase name that is not a system type and not `untyped`; when the site's own list is known (a `projection.json` in `PAPYRUS_SITE_STATIC_DIR`, or in `./web` of a site checkout) it must be one the site offers, and with no list the name is accepted with a note. A story created with no type and no site default is `untyped` and cannot be published until it has one; `create` warns when it made one. A published story is refused: the address of its page depends on its type. Spec: `features_backend/stories/story-type-flag.feature`.

Every command group prints its own subcommands for `papyrus <group>` and `papyrus <group> --help`.

## Editorial policies

`papyrus guidelines list-policies | import-starter NAME | ensure-defaults | add | export` manages the site's `EditorialPolicy` records (what the newsroom's Editorial checks panel edits). They read and write the site's AppSync API with the same auth as the other operator commands, for example `PAPYRUS_GRAPHQL_AUTH=iam` with the site's `PAPYRUS_GRAPHQL_ENDPOINT` and an AWS profile whose role may write `EditorialPolicy`.

`papyrus guidelines add-policies --file PACK [--dry-run] [--publication KEY] [--actor NAME]`

- `PACK` is a Humanus `policy-pack-v1` file (JSON or YAML), validated before anything is read from the site. Every policy in it becomes a `publication`-scope policy, with its rule and classifier (judgment) detectors exactly as the file gives them: scope, `question`, `violation`, `threshold`, `reviewAt` and `message` (the text shown on each finding).
- A policy the site lacks is created as version 1. A policy whose title, guidance, severity, enabled flag, detectors, examples or rewrite guidance differ is saved as the stored version plus one, as the panel does. An identical policy is left alone, so re-running a file changes nothing. The pack's own `version` fields are not stored; `tags` have no field and are dropped.
- `--dry-run` prints one line per policy (`would create`, `would update ... version 2 -> 3`, `unchanged`) and writes nothing.
- `--publication KEY` refuses the run unless the site's canonical publication has that key.
- Each written policy's `source` is `operator-cli:<packId>:<actor>` (the actor defaults to `papyrus-cli`), which the panel shows in the policy list.

`papyrus guidelines export-policies --file PACK [--language TAG] [--pack-id ID] [--pack-version V]` writes the site's `publication` policies written for exactly one language (default the site's primary language; `*` for the language-neutral ones) as a pack (`.yml`/`.yaml` for YAML, otherwise JSON) that `add` loads back unchanged. Section policies and other languages' policies are left out and counted, since a pack has one language and no scope. `add` writes each policy for the pack's `language`.

## Site commands

`papyrus system site <command>` runs from a site repository (the one with `infra/site.json`), not from the Papyrus checkout.

`papyrus system site set-google-secrets|check-google-secrets [--site PATH] [--profile NAME] [--account ID] [--region R] [--app-id ID] [--branch NAME]` manages the CMS app's Google OAuth client id and secret, the Amplify secrets that `amplify/auth/resource.ts` reads with `secret("GOOGLE_CLIENT_ID")` and `secret("GOOGLE_CLIENT_SECRET")`.

- `set-google-secrets` asserts the AWS account with STS (refusing on a mismatch, before any write), prompts for the client id (visible) and the secret (hidden), or takes `--client-id ID` plus `--secret-stdin` for automation. There is no `--secret` argument. It writes SSM SecureStrings at `/amplify/<appId>/<branch>-branch-<hash>/GOOGLE_CLIENT_ID` and `.../GOOGLE_CLIENT_SECRET`, confirms by fingerprint, and prints the Google Cloud Console origin and `/oauth2/idpresponse` redirect URI and the redeploy step.
- `check-google-secrets` reports whether both parameters exist (last modified, fingerprint), whether the deployed Cognito Google provider uses the same client id (fingerprint compare), the state of `PAPYRUS_DISABLE_GOOGLE_OAUTH` on the branch, and the URIs to register. It exits 1 when anything is missing or different. No value is ever printed.
- Account, profile and region come from the flags, then, for the account, `PAPYRUS_AWS_ACCOUNT_ID`, then the optional `aws` block of `infra/site.json` (`profile`, `accountId`, `region`), then `AWS_PROFILE` / `AWS_REGION`. An expected account is mandatory.
- It never enables or disables Google OAuth.

Walkthrough: [site-hosting.md](site-hosting.md#google-sign-in). Executable spec: `procedures/newsroom/tests/test_site_google_secrets.py`.

## Command reference

Generated from the command registry: every command of the grammar, its usage, its lane and whether the hosted MCP tools offer it. `papyrus <group> --help` and `papyrus <group> <verb> --help` print the same text with examples.

### today

<!-- generated:commands:today -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

What needs a person today, and what it cost.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus today [--day VALUE] [--time-zone VALUE] [--runs] [--attention-limit N] [--attention-next-token VALUE]` | What needs a person today, what the agents did and what it cost. | editorial | MCP and CLI |
<!-- /generated:commands:today -->

### references

<!-- generated:commands:references -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Sources the newsroom has collected, to accept or reject.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus references show <id>` | Read one Reference with its version-id and revision. | editorial | MCP and CLI |
| `papyrus references text show <id> [--offset N] [--length N]` | Read a slice of a Reference's captured text. | editorial | MCP and CLI |
| `papyrus references uploads create <id> --filename VALUE --bytes N --sha256 VALUE` | Ask for an upload address for a Reference's PDF. | editorial | MCP and CLI |
| `papyrus references attach-pdf <id> [--upload VALUE] [--dry-run]` | Attach a PDF to a Reference and use its full text. | editorial | MCP and CLI |
| `papyrus references create <url> --title VALUE --rationale VALUE [--stars N] [--section VALUE]` | Add a source by its address; it is approved at once. | editorial | MCP and CLI |
| `papyrus references approve <id> --version-id VALUE --revision VALUE [--note VALUE] [--reason-code duplicate|low_quality|other|out_of_scope|policy_exclusion|provenance|unavailable] [--on-instruction-of VALUE] [--quote VALUE]` | Accept a Reference into the newsroom's sources. | editorial | MCP and CLI |
| `papyrus references reject <id> --version-id VALUE --revision VALUE --note VALUE [--reason-code duplicate|low_quality|other|out_of_scope|policy_exclusion|provenance|unavailable] [--on-instruction-of VALUE] [--quote VALUE]` | Reject a Reference, with a reason. | editorial | MCP and CLI |
| `papyrus references set-rating <id> --version-id VALUE --revision VALUE --stars N [--on-instruction-of VALUE] [--quote VALUE]` | Rate a Reference from 1 to 5 stars. | editorial | MCP and CLI |
| `papyrus references clear-rating <id> --version-id VALUE --revision VALUE` | Remove a Reference's star rating. | editorial | MCP and CLI |
| `papyrus references set-section <id> --version-id VALUE --revision VALUE [--section VALUE] [--clear]` | Set or clear an accepted Reference's section. | editorial | MCP and CLI |
| `papyrus references concepts link <id> --concept VALUE [--note VALUE] [--reinstate]` | Tag a Reference with an accepted Concept. | editorial | MCP and CLI |
| `papyrus references concepts unlink <id> --concept VALUE [--note VALUE]` | Remove a Concept tag from a Reference. | editorial | MCP and CLI |
| `papyrus references related link <id> --to VALUE [--predicate related_to|cites|supports|contradicts] [--note VALUE] [--reinstate]` | Link a Reference to another Reference. | editorial | MCP and CLI |
| `papyrus references create-concept <REF> --concept VALUE [--display-name VALUE] [--predicate VALUE] [--note VALUE] [--dry-run]` | Make a Concept and tag a Reference with it. | editorial | MCP and CLI |
| `papyrus references add-to-local-pod --url VALUE --title VALUE [--status VALUE] [--why VALUE] [--story VALUE] [--corpus-key VALUE] [--id VALUE] [--backend VALUE]` | Register a Reference in the local pod; no site is touched. | cli | CLI only |
| `papyrus references make-catalog --input VALUE --output VALUE` | Turn a text file of URLs into a catalog file. | cli | CLI only |
| `papyrus references prepare-catalog --catalog VALUE --output VALUE --corpus-key VALUE [--config VALUE]` | Add steering-config defaults to a catalog. | operator | CLI only |
| `papyrus references create-from-catalog [--corpus-key VALUE] [--status VALUE] [--ingestion-rationale VALUE] [--dry-run] [--limit N] [--next-token VALUE] [--catalog-text VALUE] [--body TEXT] [--after VALUE]` | File a catalog's sources as pending References. | editorial | MCP and CLI |
| `papyrus references create-from-catalog-split --catalog VALUE [--config VALUE] [--status VALUE] [--reason-code VALUE] [--ingestion-rationale VALUE] [--note VALUE] [--actor VALUE] [--classifier VALUE] [--skip-existing VALUE] [--title-subtitle-enrichment VALUE] [--dry-run] [--corpus-key VALUE] [--research-corpus-key VALUE] [--news-corpus-key VALUE]` | Split a catalog into research and news corpora and file each. | operator | CLI only |
| `papyrus references capture-transcripts [--site VALUE] [--corpus-key VALUE] [--status VALUE] [--limit N] [--pace N] [--dry-run] [--operator]` | Capture the transcripts of video References. | cli | CLI only |
| `papyrus references capture-thumbnails [--corpus-key VALUE] [--status VALUE] [--limit N] [--pace N] [--bucket VALUE] [--identity-pool-id VALUE] [--write]` | Capture thumbnails for References that have none. | editorial | MCP and CLI |
| `papyrus references discover-cited-sources [--config VALUE] [--anchor-corpus-key VALUE] [--corpus-key VALUE] [--query VALUE] [--run-id VALUE] [--from-year N] [--to-year N] [--anchor-limit N] [--feed-limit N] [--output VALUE]` | Find the sources that accepted References cite. | operator | CLI only |
| `papyrus references fetch-source-documents [--config VALUE] [--corpus-key VALUE] [--reference VALUE] [--external-item-id VALUE] [--status all|pending|accepted|rejected|archived] [--dry-run] [--limit N] [--actor VALUE] [--max-count N] [--force] [--bucket VALUE] [--pdf-only]` | Fetch the documents behind References, ready to extract text. | operator | CLI only |
| `papyrus references fetch-queued-pdf-sources [--config VALUE] [--corpus-key VALUE] [--reference VALUE] [--external-item-id VALUE] [--status all|pending|accepted|rejected|archived] [--dry-run] [--limit N] [--actor VALUE] [--max-count N] [--force] [--bucket VALUE] [--pdf-only]` | Fetch the queued PDF sources, ready to extract text. | operator | CLI only |
| `papyrus references resolve-citation-stubs [--config VALUE] [--corpus-key VALUE] [--reference VALUE] [--external-item-id VALUE] [--status all|pending|accepted|rejected|archived] [--dry-run] [--limit N] [--max-count N] [--force] [--promote-external-id]` | Turn citation stubs into full References. | operator | CLI only |
| `papyrus references retire-citation-stubs --corpus-key VALUE [--dry-run] [--on-instruction-of VALUE] [--quote VALUE]` | Retire the citation stubs that were resolved or are junk. | editorial | MCP and CLI |
| `papyrus references extract-text [--config VALUE] [--corpus-key VALUE] [--reference VALUE] [--external-item-id VALUE] [--status all|pending|accepted|rejected|archived] [--dry-run] [--limit N] [--actor VALUE] [--max-count N] [--force] [--bucket VALUE] [--model VALUE] [--pdf-only] [--grobid-url VALUE]` | Extract the text of References from their fetched documents. | operator | CLI only |
| `papyrus references extract-queued-pdf-text [--config VALUE] [--corpus-key VALUE] [--reference VALUE] [--external-item-id VALUE] [--status all|pending|accepted|rejected|archived] [--dry-run] [--limit N] [--actor VALUE] [--max-count N] [--force] [--bucket VALUE] [--model VALUE] [--pdf-only] [--grobid-url VALUE]` | Extract the text of the queued PDF sources. | operator | CLI only |
| `papyrus references extract-text-now --corpus-key VALUE [--assignee-key VALUE] [--assignee VALUE] [--actor VALUE] [--claim-ttl-seconds N] [--config VALUE] [--run-id VALUE] [--stage VALUE] [--configuration VALUE] [--force] [--max-workers N] [--biblicus-workdir VALUE]` | Extract the text of one Reference now. | operator | CLI only |
| `papyrus references attach-extracted-text --corpus-key VALUE [--config VALUE] [--actor VALUE] [--max-count N] [--limit N] [--dry-run]` | Attach extracted text to its References. | operator | CLI only |
| `papyrus references filter-extracted-text [--config VALUE] [--corpus-key VALUE] [--reference VALUE] [--external-item-id VALUE] [--status all|pending|accepted|rejected|archived] [--dry-run] [--limit N] [--actor VALUE] [--max-count N] [--force VALUE] [--bucket VALUE] [--model VALUE] [--metadata-from-text VALUE] [--metadata-model VALUE]` | Filter boilerplate out of extracted text. | operator | CLI only |
| `papyrus references generate-metadata-from-text [--config VALUE] [--corpus-key VALUE] [--reference VALUE] [--external-item-id VALUE] [--status all|pending|accepted|rejected|archived] [--dry-run] [--limit N] [--max-count N] [--model VALUE] [--bucket VALUE]` | Fill in a Reference's metadata from its extracted text. | operator | CLI only |
| `papyrus references recount-citations [--config VALUE] [--corpus-key VALUE] [--reference VALUE] [--external-item-id VALUE] [--status all|pending|accepted|rejected|archived] [--dry-run] [--limit N]` | Recount how often each Reference is cited. | operator | CLI only |
| `papyrus references merge-duplicate-identifiers [--config VALUE] [--corpus-key VALUE] [--reference VALUE] [--external-item-id VALUE] [--status all|pending|accepted|rejected|archived] [--dry-run] [--limit N] [--force]` | Merge Reference identifiers that name the same work. | operator | CLI only |
| `papyrus references show-process-status --corpus-key VALUE [--config VALUE] [--status all|pending|accepted|rejected|archived] [--limit N]` | Show how far the source-processing pipeline has got. | operator | CLI only |
| `papyrus references create-accession-assignments --corpus-key VALUE [--config VALUE] [--status pending|accepted|rejected|archived] [--actor VALUE] [--dry-run]` | Create the assignments that accession sources. | operator | CLI only |
| `papyrus references run-accession-now --reference VALUE [--assignee-key VALUE] [--assignee VALUE] [--actor VALUE] [--claim-ttl-seconds N] [--config VALUE] [--corpus-key VALUE] [--run-id VALUE] [--biblicus-workdir VALUE] [--download-uri VALUE] [--sync-s3] [--sync-s3-apply] [--json]` | Accession sources now, without waiting for an assignment. | operator | CLI only |
| `papyrus references backfill-doi-now --corpus-key VALUE [--config VALUE] [--types VALUE] [--run-id VALUE] [--use-llm] [--only-missing VALUE] [--llm-model VALUE] [--llm-reasoning-effort VALUE] [--persist-sidecars VALUE] [--progress-every N] [--write-chunk-size N] [--max-count N] [--scan-limit N] [--assignee-key VALUE] [--assignee VALUE] [--actor VALUE] [--claim-ttl-seconds N] [--only-missing-doi VALUE]` | Look up missing DOIs now. | operator | CLI only |
| `papyrus references backfill-identifiers-now --corpus-key VALUE [--config VALUE] [--types VALUE] [--run-id VALUE] [--use-llm] [--only-missing VALUE] [--llm-model VALUE] [--llm-reasoning-effort VALUE] [--persist-sidecars VALUE] [--progress-every N] [--write-chunk-size N] [--max-count N] [--scan-limit N] [--assignee-key VALUE] [--assignee VALUE] [--actor VALUE] [--claim-ttl-seconds N]` | Look up missing identifiers now. | operator | CLI only |
| `papyrus references create-doi-backfill-assignment --corpus-key VALUE [--config VALUE] [--types VALUE] [--run-id VALUE] [--use-llm] [--only-missing VALUE] [--llm-model VALUE] [--llm-reasoning-effort VALUE] [--persist-sidecars VALUE] [--progress-every N] [--write-chunk-size N] [--max-count N] [--scan-limit N] [--actor VALUE] [--only-missing-doi VALUE] [--dry-run]` | Create the assignment that looks up missing DOIs. | operator | CLI only |
| `papyrus references execute-doi-backfill --assignment VALUE [--run-id VALUE] [--max-count N] [--scan-limit N] [--llm-model VALUE] [--only-missing-doi VALUE]` | Run a DOI backfill assignment. | operator | CLI only |
| `papyrus references create-identifier-backfill-assignment --corpus-key VALUE [--config VALUE] [--types VALUE] [--run-id VALUE] [--use-llm] [--only-missing VALUE] [--llm-model VALUE] [--llm-reasoning-effort VALUE] [--persist-sidecars VALUE] [--progress-every N] [--write-chunk-size N] [--max-count N] [--scan-limit N] [--actor VALUE] [--dry-run]` | Create the assignment that looks up identifiers. | operator | CLI only |
| `papyrus references execute-identifier-backfill --assignment VALUE [--run-id VALUE] [--max-count N] [--scan-limit N] [--llm-model VALUE]` | Run an identifier backfill assignment. | operator | CLI only |
| `papyrus references repair-titles [--corpus-key VALUE] [--status VALUE] [--limit N] [--pace N] [--fetch] [--write]` | Repair References whose title is a placeholder. | editorial | MCP and CLI |
| `papyrus references resolve-subtitles <resolve|batch|enrich-catalog> [--reference VALUE] [--corpus-key VALUE] [--status VALUE] [--max-count N] [--model VALUE] [--web-search VALUE] [--only-missing VALUE] [--scan-limit N] [--source-text VALUE] [--source-text-file VALUE] [--dry-run] [--refresh] [--summary VALUE] [--summary-max-tokens N] [--refresh-summary] [--persist-local-metadata VALUE] [--vector-sync VALUE] [--catalog VALUE] [--output VALUE]` | Split each Reference's title from its subtitle. | operator | CLI only |
| `papyrus references show-summary --reference VALUE [--max-tokens N]` | Show the stored summaries of References. | operator | CLI only |
| `papyrus references refresh-summary --reference VALUE [--max-tokens N] [--summary-text VALUE] [--source-text VALUE] [--source-text-file VALUE] [--model VALUE] [--dry-run] [--refresh]` | Write a new summary for one Reference. | operator | CLI only |
| `papyrus references summarize-corpus --corpus-key VALUE [--budgets VALUE] [--only-missing VALUE] [--max-count N] [--max-parallel N] [--scan-limit N] [--model VALUE] [--dry-run] [--refresh]` | Write summaries for every Reference that has none. | operator | CLI only |
| `papyrus references delete-legacy-summaries --reference VALUE [--dry-run]` | Delete summaries written in the old format. | operator | CLI only |
| `papyrus references enrich-images [--corpus VALUE] [--limit N] [--refresh] [--dry-run]` | Find an image for each Reference that has none. | editorial | MCP and CLI |
| `papyrus references queue-enrichment [--site VALUE] [--corpus-key VALUE] [--dry-run] [--on-instruction-of VALUE] [--quote VALUE]` | Queue image enrichment for References that need it. | editorial | MCP and CLI |
| `papyrus references accept-linked --corpus-key VALUE [--agent VALUE] [--dry-run] [--json]` | Accept every pending Reference already linked to a Story or Concept. | editorial | MCP and CLI |
| `papyrus references promote-to-article [<reference>] --section VALUE [--actor-label VALUE] [--dry-run]` | Save a draft article from a monitor record's Reference. | editorial | MCP and CLI |
| `papyrus references suggest-links --corpus-id VALUE --reference-id VALUE [--dry-run]` | Suggest related References and Concepts from the vector index. | operator | CLI only |
| `papyrus references accept-automatically --site VALUE [--corpus-key VALUE] [--positive-label VALUE] [--start-bar N] [--floor-bar N] [--half-life-votes N] [--latency-quantile N] [--since VALUE] [--monitor VALUE] [--dry-run]` | Run the router's automatic acceptance against one site. | operator | CLI only |
| `papyrus references undo-automatic-acceptance --corpus-key VALUE --since VALUE --reason VALUE [--apply] [--agent VALUE] [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Return to pending what automatic acceptance accepted since a time. | editorial | MCP and CLI |
| `papyrus references teach-site-sections --corpus-key VALUE [--tenant VALUE] [--bucket VALUE] [--json]` | Teach the site cyclotron from people's Section choices. | operator | CLI only |
| `papyrus references assign-sections-automatically [--config VALUE] [--doctrine VALUE] [--all] [--worker VALUE] [--dry-run] [--json] [--corpus-key VALUE] [--tenant VALUE] [--bucket VALUE]` | Give accepted References the section the site is sure of. | cli | CLI only |
| `papyrus references curate --corpus VALUE [--status pending|accepted|rejected|archived|all] [--limit N] [--force] [--dry-run] [--start-grobid] [--grobid-url VALUE] [--stages VALUE] [--only-uncaptured] [--arrived-on VALUE] [--json]` | Curate a corpus's References with the site's rules. | operator | CLI only |
| `papyrus references curate-recent --corpus-key VALUE [--reference VALUE] [--since-hours N] [--since VALUE] [--all] [--max-count N] [--scan-limit N] [--max-parallel N] [--model VALUE] [--summary-max-tokens N] [--refresh-summary] [--actor-label VALUE] [--resume VALUE] [--dry-run] [--pick-only] [--stages VALUE] [--only-uncaptured] [--arrived-on VALUE] [--status VALUE] [--json]` | Curate the References that arrived recently. | operator | CLI only |
| `papyrus references curate-quality <set|assess|assess-batch|get|list> [--reference VALUE] [--rating N] [--min-rating N] [--note VALUE] [--actor-label VALUE] [--dry-run] [--refresh] [--persist-local-metadata VALUE] [--model VALUE] [--source-text VALUE] [--source-text-file VALUE] [--corpus-key VALUE] [--max-count N] [--status VALUE] [--only-missing VALUE] [--scan-limit N] [--limit N]` | Check the quality of curation decisions. | operator | CLI only |
| `papyrus references review-curation --action VALUE [--reference VALUE] [--reference-id VALUE] [--note VALUE] [--reason-code VALUE] [--actor VALUE] [--section VALUE] [--section-id VALUE]` | Review how curation decided a set of References. | editorial | MCP and CLI |
| `papyrus references review-classification --action VALUE [--relation VALUE] [--relation-id VALUE] [--note VALUE] [--on-instruction-of VALUE] [--quote VALUE]` | Review how References were classified. | editorial | MCP and CLI |
| `papyrus references decide-relevance [--config VALUE] [--doctrine VALUE] [--max-count N] [--worker VALUE] [--apply] [--json] [--sample N] [--seed VALUE] [--sample-include-housekeeping] [--sample-list VALUE] [--sample-manifest VALUE]` | Decide each pending Reference's relevance. | operator | CLI only |
| `papyrus references decide-site-sections [--config VALUE] [--doctrine VALUE] [--sections-file VALUE] [--tenant VALUE] [--max-count N] [--worker VALUE] [--apply] [--json]` | Decide each accepted Reference's section. | operator | CLI only |
| `papyrus references queue-predictions [--site VALUE] [--corpus-key VALUE] [--dry-run] [--on-instruction-of VALUE] [--quote VALUE]` | Queue a Cyclotron prediction for each pending Reference. | editorial | MCP and CLI |
| `papyrus references list-predictions [--corpus-key VALUE] [--status VALUE] [--limit N] [--category-set VALUE] [--config VALUE]` | List the Cyclotron's predictions for a corpus. | editorial | MCP and CLI |
| `papyrus references audit-relevance [--json]` | Audit the relevance decisions against people's decisions. | editorial | MCP and CLI |
| `papyrus references retire-junk-suggestions [--execute] [--on-instruction-of VALUE] [--quote VALUE]` | Retire suggested links that are junk. | editorial | MCP and CLI |
| `papyrus references export-analysis-manifest --output VALUE --corpus-key VALUE [--config VALUE]` | Export the manifest an analysis run reads. | operator | CLI only |
| `papyrus references export-scope-training --output VALUE --corpus-key VALUE [--config VALUE]` | Export the training set for the scope classifier. | operator | CLI only |
| `papyrus references export-relevance-recording --output VALUE [--config VALUE] [--doctrine VALUE] [--store VALUE] [--no-explanations] [--optimizer-price VALUE] [--optimizer-price-source VALUE]` | Export a recording of relevance decisions. | operator | CLI only |
| `papyrus references freeze-priming-held-out --proof-id VALUE --output VALUE [--size N] [--config VALUE] [--doctrine VALUE]` | Freeze the held-out set for a priming proof. | operator | CLI only |
| `papyrus references freeze-priming-cross-validation --proof-id VALUE --output VALUE [--folds N] [--config VALUE] [--doctrine VALUE]` | Freeze the folds for a cross-validated priming proof. | operator | CLI only |
| `papyrus references prove-priming --held-out VALUE --teach-from reviews|catalog|both --output VALUE [--catalog VALUE] [--list-id VALUE] [--classifiers VALUE] [--schedule VALUE] [--config VALUE] [--doctrine VALUE]` | Prove priming helps on the held-out set. | operator | CLI only |
| `papyrus references prove-priming-cross-validated --folds-file VALUE --output VALUE [--schedule VALUE] [--config VALUE] [--doctrine VALUE]` | Prove priming helps across the frozen folds. | operator | CLI only |
| `papyrus references prove-site-sections --proof-id VALUE [--output VALUE] [--folds N] [--apply] [--config VALUE] [--sections-file VALUE] [--tenant VALUE] [--corpus-key VALUE] [--bucket VALUE]` | Prove the section classifier against people's decisions. | operator | CLI only |
| `papyrus references list-duplicates [--format text|json] [--groups] [--skip-text-hashes]` | List References that duplicate each other. | editorial | MCP and CLI |
| `papyrus references list-link-problems [--reference VALUE] [--corpus-id VALUE] [--legacy-only] [--json]` | List Concept tags that are not the official shape. | editorial | MCP and CLI |
| `papyrus references add-label --reference VALUE --category VALUE --category-set VALUE --note VALUE [--actor VALUE] [--dry-run]` | Give a Reference an authoritative label. | editorial | MCP and CLI |
| `papyrus references remove-label [--relation VALUE] [--relation-id VALUE] [--dry-run] [--on-instruction-of VALUE] [--quote VALUE]` | Remove an authoritative label from a Reference. | editorial | MCP and CLI |
| `papyrus references list-labels [--reference VALUE] [--category VALUE] [--category-set VALUE] [--limit N]` | List the authoritative labels of References. | editorial | MCP and CLI |
| `papyrus references backfill-corpus-storage-paths [--reference VALUE] [--config VALUE] [--corpus-key VALUE] [--mirror-s3] [--dry-run]` | Fill in each Reference's storage path in its corpus. | operator | CLI only |
| `papyrus references backfill-feed-keys [--site VALUE] [--corpus-key VALUE] [--all-corpora] [--positive-label VALUE] [--dry-run]` | Fill in the feed key of each Reference. | operator | CLI only |
| `papyrus references backfill-medium [--site VALUE] [--corpus-key VALUE] [--all-corpora] [--write] [--dry-run]` | Fill in the medium of each Reference. | operator | CLI only |
| `papyrus references backfill-monitor-deliveries [--dry-run]` | Copy each delivery's monitor and details onto its Reference. | operator | CLI only |
| `papyrus references backfill-public-fields [--site VALUE] [--corpus-key VALUE] [--all-corpora] [--write] [--dry-run]` | Fill in the public fields of each Reference. | operator | CLI only |
| `papyrus references backfill-publication-dates [--corpus-id VALUE] [--corpus VALUE] [--parallel N] [--dry-run] [--json]` | Fill in each Reference's publication date. | operator | CLI only |
| `papyrus references backfill-reviewed-feed-key [--dry-run]` | Fill in the reviewed feed key of each Reference. | operator | CLI only |
| `papyrus references backfill-vote-details [--human-authors VALUE] [--dry-run]` | Copy each Reference's vote details to its record. | operator | CLI only |
| `papyrus references backfill-word-index [--site VALUE] [--corpus-key VALUE] [--all-corpora] [--write] [--dry-run] [--word-table VALUE] [--outputs VALUE]` | Rebuild the word index of each Reference. | operator | CLI only |
| `papyrus references list [--status pending|accepted|rejected] [--since VALUE] [--sort recent|prediction] [--limit N] [--next-token VALUE]` | List References newest first. | editorial | MCP and CLI |
| `papyrus references search <query...> [--status pending|accepted|rejected] [--section VALUE] [--min-stars N] [--min-prediction N] [--since VALUE] [--sort quality|recent|stars|prediction] [--limit N] [--next-token VALUE]` | Find References by the words in any text field, best first. | editorial | MCP and CLI |
<!-- /generated:commands:references -->

### reviews

<!-- generated:commands:reviews -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Requests for a person's judgment, and the answers.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus reviews list [--subject-type VALUE] [--subject-id VALUE] [--state VALUE] [--mode VALUE] [--kind flag|soft-review|hard-gate|publish-approval|handoff] [--limit N] [--next-token VALUE]` | List review requests: all of a state or kind, or those about one record. | editorial | MCP and CLI |
| `papyrus reviews show <id>` | Read one review request with its revision. | editorial | MCP and CLI |
| `papyrus reviews answer <id> --revision VALUE --decision VALUE [--feedback VALUE] [--steer VALUE] [--on-instruction-of VALUE] [--quote VALUE]` | Answer a review request. | editorial | MCP and CLI |
| `papyrus reviews reopen <id> [--note VALUE] [--on-instruction-of VALUE] [--quote VALUE]` | Put an answered hard gate back to waiting. | editorial | MCP and CLI |
| `papyrus reviews raise --subject-type VALUE --subject-id VALUE --mode VALUE --reason VALUE [--ask VALUE] [--raised-by VALUE] [--deadline VALUE] [--links VALUE] [--id VALUE] [--wait] [--json] [--deadline-days N] [--poll-seconds N] [--max-wait-seconds N]` | Raise a review request. | editorial | MCP and CLI |
| `papyrus reviews withdraw --id VALUE [--note VALUE] [--json]` | Withdraw an open review request. | editorial | MCP and CLI |
| `papyrus reviews wait --id VALUE [--json] [--poll-seconds N] [--max-wait-seconds N]` | Wait for a review request to be answered. | editorial | MCP and CLI |
| `papyrus reviews list-steering [--raised-by VALUE] [--all] [--json]` | List the steering that answers gave and nothing has applied yet. | editorial | MCP and CLI |
| `papyrus reviews mark-applied --id VALUE --run VALUE [--json]` | Record that a run applied an answer's steering. | editorial | MCP and CLI |
| `papyrus reviews show-recipients [--mode VALUE] [--automation VALUE] [--json]` | Show who is told about a review. | editorial | MCP and CLI |
| `papyrus reviews set-recipients --scope VALUE [--key VALUE] [--roles VALUE] [--emails VALUE] [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Set who is told about reviews. | editorial | MCP and CLI |
| `papyrus reviews backfill-state-index [--apply] [--json]` | Write the state key on review requests that predate the state index. | operator | CLI only |
| `papyrus reviews list-submissions --kind VALUE [--form VALUE] [--json] [--limit N] [--status open|handled|all]` | List the form submissions readers sent. | editorial | MCP and CLI |
| `papyrus reviews mark-submission-handled --message-id VALUE [--note VALUE] [--author-label VALUE] [--dry-run] [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Mark a form submission handled. | editorial | MCP and CLI |
<!-- /generated:commands:reviews -->

### stories

<!-- generated:commands:stories -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Stories: read, write, check, link, rate, schedule and publish.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus stories show <id> [--version N] [--bucket day|week|none]` | Read a Story's current version, or one saved version. | editorial | MCP and CLI |
| `papyrus stories preview show <id> [--version N] [--full]` | Draw a saved version of a Story in the site's layout. | editorial | MCP and CLI |
| `papyrus stories preview link <id> [--version N]` | Show the live or draft link, or pin an exact pending revision. | editorial | MCP and CLI |
| `papyrus stories versions list <id>` | List a Story's saved versions without their text. | editorial | MCP and CLI |
| `papyrus stories localizations list <id>` | List a Story's translations, one row for each enabled language. | editorial | MCP and CLI |
| `papyrus stories create --title VALUE [--type VALUE] [--section VALUE] [--stage idea|reporting] [--summary VALUE] [--reference VALUE] [--with-assignment]` | Create a Story at the idea or reporting stage. | editorial | MCP and CLI |
| `papyrus stories save-revision <id> --version-id VALUE --body TEXT --reason VALUE [--front-matter VALUE] [--outline] [--rewrite] [--guidance VALUE]` | Save a new version of a Story's text. | editorial | MCP and CLI |
| `papyrus stories save-revision-from-files <id> --version-id VALUE --body TEXT --reason VALUE [--images VALUE] [--front-matter VALUE] [--advance] [--stage VALUE] [--dry-run] [--rewrite] [--guidance VALUE]` | Save a new version of a Story from a body file and a folder of pictures. | editorial | CLI only |
| `papyrus stories update <id> --version-id VALUE --revision VALUE [--title VALUE] [--dek VALUE] [--blurb VALUE] [--slug VALUE] [--section VALUE] [--type VALUE] [--reason VALUE]` | Change a Story's title, blurb, slug, section or type. | editorial | MCP and CLI |
| `papyrus stories set-rating <id> --version-id VALUE --revision VALUE --stars N [--dry-run] [--agent VALUE]` | Rate a Story from 1 to 5 stars. | editorial | MCP and CLI |
| `papyrus stories clear-rating <id> --version-id VALUE --revision VALUE` | Remove a Story's star rating. | editorial | MCP and CLI |
| `papyrus stories localizations create <id> --language VALUE` | Ask for a translation of a published Story. | editorial | MCP and CLI |
| `papyrus stories evidence list <id> [--limit N] [--next-token VALUE]` | List the evidence linked to a Story. | editorial | MCP and CLI |
| `papyrus stories procedure show <id> [--verbose]` | Show where a Story stands in its procedure and what is next. | editorial | MCP and CLI |
| `papyrus stories steps complete <id> --step VALUE [--state done|skipped|not_applicable] [--reason VALUE] [--note VALUE] [--evidence VALUE] [--on-instruction-of VALUE] [--quote VALUE]` | Mark one step of a Story's checklist. | editorial | MCP and CLI |
| `papyrus stories references link <id> --reference VALUE [--role VALUE] [--note VALUE] [--citation-key VALUE]` | Link a Reference to a Story, with an optional role. | editorial | MCP and CLI |
| `papyrus stories citations worklist <id> [--version N]` | Print a Story's citation worklist as data. | editorial | MCP and CLI |
| `papyrus stories citations record <id> --body TEXT [--version N]` | Check and record a Story's citation check. | editorial | MCP and CLI |
| `papyrus stories citations convert <id> [--apply]` | Convert a Story's <Citation> components to [@key] citations. | editorial | MCP and CLI |
| `papyrus stories tweets refresh <id> [--post VALUE]` | Fetch a Story's embedded X posts again. | editorial | MCP and CLI |
| `papyrus stories references unlink <id> --reference VALUE` | Take a Reference link back from a Story. | editorial | MCP and CLI |
| `papyrus stories concepts link <id> --concept VALUE [--note VALUE] [--reinstate]` | Tag a Story with an accepted Concept. | editorial | MCP and CLI |
| `papyrus stories concepts unlink <id> --concept VALUE` | Take a Concept tag back from a Story. | editorial | MCP and CLI |
| `papyrus stories related link <id> --to VALUE [--note VALUE] [--reinstate]` | Link a Story to another Story (see also). | editorial | MCP and CLI |
| `papyrus stories related unlink <id> --to VALUE` | Take a see-also link between two Stories back. | editorial | MCP and CLI |
| `papyrus stories assign-research <id> --direction VALUE [--type VALUE] [--title VALUE]` | Open a research assignment: the Story's research direction. | editorial | MCP and CLI |
| `papyrus stories schedule <id> --version-id VALUE --at VALUE` | Schedule a Story to publish at a time. | editorial | MCP and CLI |
| `papyrus stories clear-schedule <id>` | Remove a Story's schedule. | editorial | MCP and CLI |
| `papyrus stories check-lenses <id> [--lens people|agents|search|social] [--no-network]` | Check a Story's audience lenses. | editorial | MCP and CLI |
| `papyrus stories import-translation <id> --language VALUE --body TEXT --written-by VALUE --reason VALUE [--front-matter VALUE] [--drafting-by-ai] [--dry-run] [--include-text]` | Attach finished copy as a published Story's translation. | editorial | MCP and CLI |
| `papyrus stories request-publish <id> --version-id VALUE` | Request publication; it publishes where no approval is needed. | editorial | MCP and CLI |
| `papyrus stories publish <id> --version-id VALUE [--public-correction VALUE] [--public-evidence-url VALUE] [--public-evidence-label VALUE] [--no-factual-change]` | Publish a Story’s current version under the site’s approval rules. | editorial | MCP and CLI |
| `papyrus stories history suppress <id> --correction-id VALUE [--asset-sha256 VALUE]` | Withhold all snapshots preceding a dated correction. | editorial | MCP and CLI |
| `papyrus stories unpublish <id> --version-id VALUE --reason VALUE` | Take a published Story's page down. | editorial | MCP and CLI |
| `papyrus stories page refresh <id> [--confirm]` | Make a Story's page show its latest text now. | editorial | MCP and CLI |
| `papyrus stories page status <id> [--job-key VALUE]` | Say how a Story's page re-render ended. | editorial | MCP and CLI |
| `papyrus stories set-stage <id> --version-id VALUE --revision VALUE --stage VALUE [--reason VALUE]` | Move a Story to another board stage. | editorial | MCP and CLI |
| `papyrus stories spike <id> --version-id VALUE --revision VALUE --reason VALUE` | Spike a Story that is not published. | editorial | MCP and CLI |
| `papyrus stories retire <id> --version-id VALUE --revision VALUE [--reason VALUE] [--dry-run] [--undo]` | Take a published Story down and move it to the retired stage. | editorial | MCP and CLI |
| `papyrus stories delete <id> --version-id VALUE --revision VALUE --reason VALUE` | Delete a Story that is not published, with all its records. | editorial | MCP and CLI |
| `papyrus stories notes create <id> --body TEXT [--summary VALUE] [--kind note|research_packet|reporting_context_packet|draft_note|editor_note] [--reference VALUE] [--version N] [--agent VALUE] [--author-label VALUE] [--dry-run]` | Add a note to a Story, as an agent's note or a person's. | editorial | MCP and CLI |
| `papyrus stories links suggest <id> [--kinds VALUE] [--limit N] [--min-score N] [--include-linked]` | Rank related articles, posts and References for a Story. | editorial | MCP and CLI |
| `papyrus stories scheduled list [--story VALUE] [--from VALUE] [--to VALUE] [--states VALUE]` | List scheduled, overdue and blocked Stories, soonest first. | editorial | MCP and CLI |
| `papyrus stories times suggest [--story VALUE]` | Suggest the next time to schedule a Story. | editorial | MCP and CLI |
| `papyrus stories export-files --story VALUE --body-file VALUE --front-matter-file VALUE [--version VALUE] [--json]` | Write a Story's stored text and front matter to two files. | cli | CLI only |
| `papyrus stories suggest-associations [--story VALUE] [--reference VALUE] [--kinds VALUE] [--json] [--limit N]` | Suggest related content for a Story or a Reference. | cli | CLI only |
| `papyrus stories list-link-problems [--story VALUE] [--legacy-only] [--json]` | List Story links and concept tags that are not the official shape. | editorial | MCP and CLI |
| `papyrus stories backfill-checklists [--dry-run] [--only-note-rule] [--page-size N] [--stage VALUE]` | Add the procedure checklist to Stories that lack one. | operator | CLI only |
| `papyrus stories measure-text [--story VALUE] [--front-matter VALUE] [--language VALUE] [--json] [--body-file-text VALUE] [--front-matter-file-text VALUE] [--body TEXT]` | Measure a Story's text: size, structure and sourcing. | editorial | MCP and CLI |
| `papyrus stories write-outline --story VALUE [--direction VALUE] [--model VALUE] [--dry-run]` | Outline a Story with the writing model. | operator | CLI only |
| `papyrus stories write-draft --story VALUE [--direction VALUE] [--model VALUE] [--dry-run]` | Draft a Story's body with the writing model. | operator | CLI only |
| `papyrus stories fire-triggers --story VALUE` | Deliver the stage-entry triggers of a Story's current stage. | operator | CLI only |
| `papyrus stories repair-versions --story VALUE [--dry-run] [--on-instruction-of VALUE] [--quote VALUE]` | Repair a Story's version records. | editorial | MCP and CLI |
| `papyrus stories backfill-head-index [--apply] [--dry-run] [--rate N] [--stage VALUE]` | Fill in and check the head stage key of every Story. | cli | CLI only |
| `papyrus stories backfill-languages [--dry-run] [--rate N]` | Write the language and language group on older Item rows. | cli | CLI only |
| `papyrus stories backfill-decks [--dry-run] [--rate N]` | Bring every deck column to the dek its front matter holds. | cli | CLI only |
| `papyrus stories correct-translation --story VALUE --language VALUE --edited-by VALUE --reason VALUE [--approved-by VALUE] [--dry-run] [--publish] [--verify] [--json] [--author-kind person|agent] [--edits-file-text VALUE] [--body TEXT]` | Save a correction of a translation as a new version. | editorial | MCP and CLI |
| `papyrus stories import-edition --story VALUE --language VALUE --written-by VALUE --author-kind person|agent --reason VALUE [--dry-run] [--body-file-text VALUE] [--front-matter-file-text VALUE] [--body TEXT]` | Save separately written copy as a companion edition. | editorial | MCP and CLI |
| `papyrus stories backfill-published-dates [--apply] [--dry-run] [--rate N]` | Give published Stories their first publication time. | cli | CLI only |
| `papyrus stories repair-image-paths --story VALUE [--bucket VALUE] [--identity-pool-id VALUE] [--write]` | Repair image paths in a Story's versions. | operator | CLI only |
| `papyrus stories localize-all [--language VALUE] [--procedure VALUE] [--automation VALUE] [--openai-key-parameter VALUE] [--updated-since VALUE] [--updated-before VALUE] [--all-languages] [--publish-clean] [--dry-run] [--json] [--concurrency N] [--ceiling-usd N]` | Translate every published Story that lacks an up-to-date translation. | cli | CLI only |
| `papyrus stories list [--stage idea|reporting|review|published|held|spiked|retired] [--status VALUE] [--type VALUE] [--since VALUE] [--include-translations] [--limit N] [--next-token VALUE]` | List Stories newest first. | editorial | MCP and CLI |
| `papyrus stories search <query...> [--stage idea|reporting|review|published|held|spiked|retired] [--status VALUE] [--type VALUE] [--section VALUE] [--min-stars N] [--since VALUE] [--include-archived] [--language VALUE] [--sort quality|recent|stars] [--limit N] [--next-token VALUE]` | Find Stories by the words in any text field, best first. | editorial | MCP and CLI |
| `papyrus stories coverage [<text...>] [--story VALUE] [--reference VALUE] [--url VALUE] [--limit N]` | Check what the newsroom already covers about a lead, before pitching it. | editorial | MCP and CLI |
| `papyrus stories rating suggest <id> --stars N` | Suggest stars for a Story nobody has rated. | editorial | MCP and CLI |
| `papyrus stories rating confirm <id> [--stars N]` | Make a Story's suggested stars your rating. | editorial | MCP and CLI |
| `papyrus stories quality show [--type VALUE]` | Read the quality rubric for a Story type, or all of the site's rubrics. | editorial | MCP and CLI |
| `papyrus stories quality set-rubric --reason VALUE --version-id VALUE [--text VALUE] [--type VALUE] [--clear] [--on-instruction-of VALUE] [--quote VALUE] [--agent VALUE]` | Write the quality rubric for a Story type, or for the whole site. | editorial | MCP and CLI |
| `papyrus stories quality teach [--type VALUE] [--tenant VALUE] [--bucket VALUE] [--json]` | Teach the star suggestion from the ratings people gave. | operator | CLI only |
| `papyrus stories quality prove --proof-id VALUE [--type VALUE] [--tenant VALUE] [--bucket VALUE] [--apply] [--json] [--folds N]` | Measure the star suggestion against held-out person ratings. | operator | CLI only |
| `papyrus stories raise-rating-review --day VALUE [--dry-run] [--input-file-text VALUE] [--body TEXT]` | Raise the day's one review of suggested ratings. | editorial | MCP and CLI |
| `papyrus stories backfill-reference-links --site VALUE [--json] [--dry-run] [--role consulted|cited|based_on]` | Link each Story to the References it used (operator backfill). | operator | CLI only |
| `papyrus stories link-references [--json] [--dry-run] [--file-text VALUE] [--body TEXT] [--on-instruction-of VALUE] [--quote VALUE]` | Link Stories to References in bulk. | editorial | MCP and CLI |
<!-- /generated:commands:stories -->

### assignments

<!-- generated:commands:assignments -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Work handed to people and agents.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus assignments list [--story VALUE] [--queue VALUE] [--status VALUE] [--type VALUE] [--section VALUE] [--limit N] [--next-token VALUE]` | List the Assignments for one Story. | editorial | MCP and CLI |
| `papyrus assignments show <id>` | Read one Assignment. | editorial | MCP and CLI |
| `papyrus assignments create <story> --kind research|reporting|handoff [--title VALUE] [--direction VALUE] [--section VALUE] [--type VALUE] [--priority N] [--responsibility VALUE]` | Create research, reporting or handoff work on a Story. | editorial | MCP and CLI |
| `papyrus assignments run <assignment> [--research-mode VALUE] [--corpus-key VALUE] [--actor-label VALUE] [--model VALUE] [--leave-status] [--intake-proposals 1|true|yes|on|0|false|no|off] [--config VALUE] [--status VALUE] [--cited-only] [--url-text 1|true|yes|on|0|false|no|off] [--metadata-from-text 1|true|yes|on|0|false|no|off] [--dry-run] [--json] [--wait] [--input VALUE] [--research-questions VALUE] [--tavily-model VALUE] [--tavily-output-length VALUE] [--tavily-include-domains VALUE] [--tavily-exclude-domains VALUE] [--research-mode VALUE] [--run-id VALUE] [--question VALUE] [--context-profile VALUE] [--max-evidence-items N] [--actor VALUE] [--knowledge-include-kinds VALUE] [--knowledge-exclude-kinds VALUE] [--knowledge-include-message-kinds VALUE] [--knowledge-exclude-message-kinds VALUE] [--knowledge-include-assignment-types VALUE] [--knowledge-exclude-assignment-types VALUE] [--source-research-assignment-id VALUE] [--source-research-packet-id VALUE]` | Run one research or reporting Assignment. | operator | CLI only |
| `papyrus assignments research-multi <assignment> [--research-mode VALUE] [--corpus-key VALUE] [--actor-label VALUE] [--model VALUE] [--leave-status] [--intake-proposals 1|true|yes|on|0|false|no|off] [--config VALUE] [--status VALUE] [--cited-only] [--url-text 1|true|yes|on|0|false|no|off] [--metadata-from-text 1|true|yes|on|0|false|no|off] [--dry-run] [--json]` | Run the multi-search research for an Assignment. | operator | CLI only |
| `papyrus assignments run-tavily-deep-research --assignment VALUE [--research-mode VALUE] [--corpus-key VALUE] [--actor-label VALUE] [--intake-proposals 1|true|yes|on|0|false|no|off] [--config VALUE] [--status VALUE] [--url-text 1|true|yes|on|0|false|no|off] [--metadata-from-text 1|true|yes|on|0|false|no|off] [--wait] [--input VALUE] [--research-questions VALUE] [--tavily-model VALUE] [--tavily-output-length VALUE] [--tavily-include-domains VALUE] [--tavily-exclude-domains VALUE] [--dry-run] [--json]` | Start Tavily deep research for an Assignment. | operator | CLI only |
| `papyrus assignments poll-tavily-deep-research --assignment VALUE [--request-id VALUE] [--task-message-id VALUE] [--max-wait-seconds N] [--actor-label VALUE] [--dry-run] [--json]` | Poll a Tavily deep research request and collect its packet. | operator | CLI only |
| `papyrus assignments apply-research-packet <assignment> --research VALUE [--research-mode VALUE] [--dry-run]` | Apply a finished research packet to its Story. | editorial | MCP and CLI |
| `papyrus assignments apply-reporting-packet --assignment VALUE [--id VALUE] [--actor-label VALUE] [--dry-run] [--json] [--reporting-json-text VALUE] [--body TEXT] [--on-instruction-of VALUE] [--quote VALUE]` | Apply a finished reporting packet to its Story. | editorial | MCP and CLI |
| `papyrus assignments review-reporting-packet --assignment VALUE --message VALUE [--target-item VALUE] [--actor-label VALUE] [--decision VALUE] [--note VALUE] [--dry-run]` | Review a reporting packet with a model before it is applied. | operator | CLI only |
| `papyrus assignments run-copywriting --assignment VALUE [--message VALUE] [--actor-label VALUE] [--dry-run]` | Run the copywriting step of an Assignment. | operator | CLI only |
| `papyrus assignments copywriting-output [--assignment VALUE] [--json]` | Show what a copywriting run produced. | editorial | MCP and CLI |
| `papyrus assignments fact-check --message VALUE [--judge 1|true|yes|on|0|false|no|off] [--format text|json]` | Check the claims of a research packet against its sources (read only). | operator | CLI only |
| `papyrus assignments context-pack [--story VALUE] [--section VALUE] [--assignment VALUE] [--direction VALUE] [--profile VALUE] [--format text|json] [--max-characters N] [--context-profile VALUE]` | Build the context pack an agent reads for a Story (read only). | editorial | MCP and CLI |
| `papyrus assignments process-proposals --assignment VALUE [--corpus-key VALUE] [--cited-only] [--message VALUE] [--run-id VALUE] [--config VALUE] [--status VALUE] [--reason-code VALUE] [--note VALUE] [--actor VALUE] [--actor-label VALUE] [--url-text 1|true|yes|on|0|false|no|off] [--url-text-max-count N] [--url-text-force] [--metadata-from-text 1|true|yes|on|0|false|no|off] [--metadata-max-count N] [--metadata-model VALUE] [--bucket VALUE] [--dry-run] [--json]` | Turn accepted proposals into research Assignments. | operator | CLI only |
| `papyrus assignments process-research-now --assignment VALUE --corpus-key VALUE --config VALUE [--cited-only] [--message VALUE] [--run-id VALUE] [--status VALUE] [--reason-code VALUE] [--note VALUE] [--actor VALUE] [--actor-label VALUE] [--url-text 1|true|yes|on|0|false|no|off] [--url-text-max-count N] [--url-text-force] [--metadata-from-text 1|true|yes|on|0|false|no|off] [--metadata-max-count N] [--metadata-model VALUE] [--bucket VALUE] [--dry-run] [--json] [--research-mode VALUE]` | Process the research intake queue now. | operator | CLI only |
| `papyrus assignments run-story-cycle --date VALUE --topic VALUE [--category VALUE] [--category-key VALUE] [--corpus-key VALUE] [--coverage-key VALUE] [--sections VALUE] [--section-budgets VALUE] [--run-id VALUE] [--through plan|rotating-desk|research|reporting] [--research-mode VALUE] [--max-parallel-research N] [--max-parallel-reporting N] [--allow-fallback] [--require-agent-success] [--refresh-packets] [--dry-run] [--refresh-forum-kickoff] [--refresh-forum] [--skip-rotating-desk] [--select-rotating-desk] [--selected-optional-desk VALUE] [--include-optional-desks] [--rotating-desk-steering-notes VALUE] [--json]` | Run one Story through the assignment cycle. | operator | CLI only |
| `papyrus assignments story-cycle-output [--run-id VALUE] [--edition VALUE] [--edition-id VALUE] [--coverage-key VALUE] [--section VALUE] [--input VALUE] [--json]` | Show what a Story cycle produced. | operator | CLI only |
| `papyrus assignments build-assignment-agent-context --assignment-id VALUE [--context-profile VALUE] [--max-tokens N] [--recent-days N]` | Build the context an agent reads for an Assignment. | operator | CLI only |
| `papyrus assignments orphan-research-packets [--json]` | List research packets whose Assignment is gone. | editorial | MCP and CLI |
| `papyrus assignments backfill-section-indexes [--section VALUE] [--dry-run]` | Write the section index keys on older Assignments. | operator | CLI only |
| `papyrus assignments backfill-content-items [--actor VALUE] [--dry-run]` | Create the Story each older Assignment should have had. | operator | CLI only |
| `papyrus assignments demote-undrafted-content-items [--dry-run]` | Move Stories that were never drafted back to the idea stage. | operator | CLI only |
| `papyrus assignments cleanup-automatic [--dry-run]` | Delete automatic Assignments that nobody used. | operator | CLI only |
| `papyrus assignments migrate-content-item-stages [--dry-run]` | Move Stories to the current stage names. | operator | CLI only |
| `papyrus assignments for-object --kind VALUE --lineage VALUE` | List the Assignments that name one record. | editorial | MCP and CLI |
| `papyrus assignments build-context --assignment VALUE [--output VALUE] [--context-profile VALUE] [--max-tokens N] [--recent-days N]` | Build the context a research or reporting run reads. | operator | CLI only |
| `papyrus assignments research-packets --assignment VALUE [--json]` | List the research packets of an Assignment. | editorial | MCP and CLI |
| `papyrus assignments events --assignment VALUE` | List an Assignment's events, oldest first. | editorial | MCP and CLI |
| `papyrus assignments process-queue [--profile VALUE] [--config VALUE] [--corpus-key VALUE] [--mode VALUE] [--category-set VALUE] [--category-key VALUE] [--full-corpus] [--override VALUE] [--run-id VALUE] [--biblicus-workdir VALUE] [--profiles VALUE] [--actor VALUE] [--assignee-key VALUE] [--max-runtime-seconds N] [--sync-from-cloud] [--skip-sync-from-cloud] [--dry-run] [--force] [--include-analysis] [--delete] [--sync-s3] [--sync-s3-apply] [--stage VALUE] [--configuration VALUE] [--max-workers VALUE] [--types VALUE] [--use-llm] [--only-missing] [--persist-sidecars 1|true|yes|on|0|false|no|off] [--llm-model VALUE] [--llm-reasoning-effort VALUE] [--progress-every VALUE] [--write-chunk-size N] [--max-count N] [--scan-limit N] [--model VALUE] [--summary-max-tokens N] [--type VALUE] [--queue VALUE] [--section VALUE] [--status VALUE] [--assignee VALUE] [--stop-on-error 1|true|yes|on|0|false|no|off]` | Process the open Assignments of a queue. | operator | CLI only |
| `papyrus assignments claim --assignment VALUE [--assignee-key VALUE] [--assignee VALUE] [--actor VALUE] [--note VALUE] [--claim-ttl-seconds N] [--json]` | Claim an Assignment for yourself. | editorial | MCP and CLI |
| `papyrus assignments release --assignment VALUE [--assignee-key VALUE] [--assignee VALUE] [--actor VALUE] [--note VALUE] [--claim-ttl-seconds N] [--json]` | Give a claimed Assignment back to its queue. | editorial | MCP and CLI |
| `papyrus assignments complete --assignment VALUE [--assignee-key VALUE] [--assignee VALUE] [--actor VALUE] [--note VALUE] [--claim-ttl-seconds N] [--json]` | Mark an Assignment complete. | editorial | MCP and CLI |
| `papyrus assignments cancel --assignment VALUE [--assignee-key VALUE] [--assignee VALUE] [--actor VALUE] [--note VALUE] [--claim-ttl-seconds N] [--json]` | Cancel an Assignment. | editorial | MCP and CLI |
| `papyrus assignments reopen --assignment VALUE [--assignee-key VALUE] [--assignee VALUE] [--actor VALUE] [--note VALUE] [--claim-ttl-seconds N] [--json]` | Reopen a completed or cancelled Assignment. | editorial | MCP and CLI |
<!-- /generated:commands:assignments -->

### procedures

<!-- generated:commands:procedures -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Procedures, their runs and agents.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus procedures list` | List the site's procedures with their last run. | editorial | MCP and CLI |
| `papyrus procedures show <id>` | Read one procedure. | editorial | MCP and CLI |
| `papyrus procedures runs list <id> [--limit N]` | List a procedure's recent runs. | editorial | MCP and CLI |
| `papyrus procedures runs show <run>` | Read one run, with what it wrote and its conduct. | editorial | MCP and CLI |
| `papyrus procedures pauses list` | Show what is paused on the site. | editorial | MCP and CLI |
| `papyrus procedures runbook show [<id>]` | Show an agent's runbook, or list the site's agents. | editorial | MCP and CLI |
| `papyrus procedures evidence show <id> [--all-rungs]` | Show the evidence for raising an agent's rung. | editorial | MCP and CLI |
| `papyrus procedures run <id> [--input JSON]` | Start a run of a procedure now. | editorial | MCP and CLI |
| `papyrus procedures wake <agent> --subject VALUE --reason VALUE` | Wake an agent now for one subject. | editorial | MCP and CLI |
| `papyrus procedures redirect <agent> --subject VALUE --say VALUE` | Redirect an agent for one subject. | editorial | MCP and CLI |
| `papyrus procedures overdue wake <id> --record Delivery|ReviewRequest --reason VALUE` | Wake now one Overdue record. | editorial | MCP and CLI |
| `papyrus procedures pause [<agent>] --reason VALUE` | Pause one agent, or every agent on the site. | editorial | MCP and CLI |
| `papyrus procedures resume [<agent>] --reason VALUE` | Resume one agent, or the site. | editorial | MCP and CLI |
| `papyrus procedures adopt --id VALUE --responsibility VALUE [--from VALUE] [--on-instruction-of VALUE] [--quote VALUE] [--agent VALUE] [--dry-run]` | Name the standing responsibility a procedure fills. | editorial | MCP and CLI |
| `papyrus procedures set-rung --id VALUE --rung off|observe|propose|draft|prepare|publish_soft|publish_auto --reason VALUE [--scope VALUE] [--apply]` | Set how far one agent may go on this site. | editorial | MCP and CLI |
| `papyrus procedures runs undo <run> --reason VALUE` | Undo what one run wrote. | editorial | MCP and CLI |
| `papyrus procedures validate-definitions --dir VALUE [--core VALUE]` | Check a folder of agent definition files offline. | cli | CLI only |
| `papyrus procedures apply-definitions [--dir VALUE] [--core VALUE] [--root VALUE] [--site-registry VALUE] [--dry-run] [--check]` | Apply the agent definitions to the site, as its deploy does. | operator | CLI only |
| `papyrus procedures sync-schedules --brand VALUE [--entry VALUE] [--dry-run] [--check] [--as-if-enabled]` | Make the site's schedule group agree with the applied definitions. | operator | CLI only |
| `papyrus procedures write-listeners [--dir VALUE] [--core VALUE] [--root VALUE] [--dry-run] [--check]` | Write the site's listener index from the agent definitions. | operator | CLI only |
| `papyrus procedures set-budget --reason VALUE [--period VALUE] [--agent VALUE] [--apply] [--amount N] [--per-run N] [--on-instruction-of VALUE] [--quote VALUE]` | Set the site's AI budget, or one agent's budget for a run. | editorial | MCP and CLI |
| `papyrus procedures catch-up --agent VALUE --subject VALUE --monitor VALUE --publication VALUE [--send] [--on-instruction-of VALUE] [--quote VALUE]` | Send an agent the wakes it missed for one Story. | editorial | MCP and CLI |
| `papyrus procedures seed-required [--site-registry VALUE] [--root VALUE] [--dry-run] [--check] [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Register the procedures every site needs. | editorial | MCP and CLI |
| `papyrus procedures register --key VALUE [--root VALUE] [--title VALUE] [--description VALUE] [--dry-run] [--json] [--file-text VALUE] [--body TEXT] [--on-instruction-of VALUE] [--quote VALUE]` | Register a Tactus procedure file on the site. | editorial | MCP and CLI |
| `papyrus procedures check-wake-guard --procedure-key VALUE [--request-id VALUE] [--dry-run] [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Check that every procedure that wakes an agent has its wake guard. | editorial | MCP and CLI |
| `papyrus procedures convert-run-bodies [--json]` | Move old run bodies to the stored form. | operator | CLI only |
| `papyrus procedures execute-tactus [<tactus>] [--file VALUE] [--harness VALUE] [--assignment-id VALUE] [--assignment-item-json VALUE] [--corpus-key VALUE] [--research-mode VALUE] [--max-evidence-items N]` | Run a Tactus procedure here. | operator | CLI only |
| `papyrus procedures check-backend-node-scripts` | Check the backend's Node scripts against the policy. | operator | CLI only |
| `papyrus procedures check-reference-action-contract` | Check the Reference action contract. | editorial | MCP and CLI |
| `papyrus procedures create-automation [--id VALUE] [--title VALUE] [--description VALUE] [--procedure VALUE] [--enabled VALUE] [--input VALUE] [--kind VALUE] [--monitor VALUE] [--publication VALUE] [--config VALUE] [--on-stage VALUE] [--next-stage VALUE] [--timeout-seconds VALUE] [--max-concurrent VALUE] [--max-hops VALUE] [--serial-by VALUE] [--dry-run] [--json]` | Create an automation record. | operator | CLI only |
| `papyrus procedures update-automation --id VALUE [--title VALUE] [--description VALUE] [--procedure VALUE] [--enabled VALUE] [--input VALUE] [--kind VALUE] [--monitor VALUE] [--publication VALUE] [--config VALUE] [--on-stage VALUE] [--next-stage VALUE] [--timeout-seconds VALUE] [--max-concurrent VALUE] [--max-hops VALUE] [--serial-by VALUE] [--dry-run] [--json]` | Change an automation record. | operator | CLI only |
| `papyrus procedures list-attention [--json]` | List the runs that need a person. | cli | CLI only |
| `papyrus procedures acknowledge-run --run VALUE [--dry-run] [--json]` | Take one run off the attention list. | cli | CLI only |
| `papyrus procedures list-failed-runs [--day VALUE] [--json]` | List one day's failed runs by cause, as the daily list says it. | cli | CLI only |
| `papyrus procedures set-failed-runs-list [--enabled VALUE] [--recipients VALUE] [--hour VALUE] [--dry-run] [--json]` | Show or change the settings of the daily list of failed runs. | cli | CLI only |
| `papyrus procedures acknowledge-failed-runs --before VALUE --reason VALUE [--dry-run] [--json]` | Take every failed run before a date off the attention list. | cli | CLI only |
| `papyrus procedures list-acknowledgements [--id VALUE] [--json]` | List the bulk acknowledgements of failed runs. | cli | CLI only |
| `papyrus procedures skip-trigger --monitor VALUE --source VALUE --reason VALUE [--procedure VALUE] [--dry-run] [--json]` | Close a monitor's waiting item so it is never started. | editorial | MCP and CLI |
| `papyrus procedures runs cancel <run> --reason VALUE [--on-instruction-of VALUE] [--quote VALUE]` | Cancel a job that was started and is not finished. | editorial | MCP and CLI |
<!-- /generated:commands:procedures -->

### monitors

<!-- generated:commands:monitors -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

What monitors collect.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus monitors list [--section feeds|runs|router-runs|items|email-submissions|classifier-status|feedback-waiting] [--cursor VALUE] [--held] [--scope publication|all]` | List the site's monitoring feeds, or one page of a monitoring list. | editorial | MCP and CLI |
| `papyrus monitors status <id> [--scope publication|all]` | Read a monitor's settings, routing and when it runs next. | editorial | MCP and CLI |
| `papyrus monitors create <id> --type VALUE [--settings JSON] [--routing JSON] [--reason VALUE] [--scope publication|all]` | Create a monitor of any type, as data. | editorial | MCP and CLI |
| `papyrus monitors update <id> [--settings JSON] [--routing JSON] [--reason VALUE] [--scope publication|all]` | Change a monitor's settings or your site's routing to it. | editorial | MCP and CLI |
| `papyrus monitors run <id> [--mode VALUE] [--reason VALUE] [--scope publication|all]` | Run a monitor now, in the background. | editorial | MCP and CLI |
| `papyrus monitors enable <id> [--reason VALUE] [--scope publication|all]` | Let a monitor run. | editorial | MCP and CLI |
| `papyrus monitors disable <id> [--reason VALUE] [--scope publication|all]` | Stop a monitor from running. | editorial | MCP and CLI |
| `papyrus monitors prime-rubric <id> [--send] [--reason VALUE] [--body TEXT] [--replaces VALUE]` | Show, or send, the rubric that primes your site's classifier. | editorial | MCP and CLI |
| `papyrus monitors pause <publication> [--monitor VALUE] [--dry-run] [--reason VALUE] [--scope publication|all]` | Stop one site's deliveries from a monitor, or from every monitor. | editorial | MCP and CLI |
| `papyrus monitors resume <publication> [--monitor VALUE] [--dry-run] [--reason VALUE] [--scope publication|all]` | Let a site receive deliveries from a monitor again. | editorial | MCP and CLI |
| `papyrus monitors show <id>` | Read one monitoring feed. | editorial | MCP and CLI |
| `papyrus monitors run-worker --config VALUE --auth iam [--watch] [--max-runs N] [--force]` | Collect one due Hacker News batch through the worker intake. | operator | CLI only |
| `papyrus monitors show-checkpoint --config VALUE` | Read the worker's local checkpoint. | operator | CLI only |
| `papyrus monitors collect-local --directory VALUE [--interval-seconds N] [--shown-records VALUE]` | Collect public Hacker News RSS into private review files. | operator | CLI only |
| `papyrus monitors backfill-history --monitor VALUE --since VALUE [--until VALUE] [--apply]` | Load a Hugging Face monitor's history for its configured filters. | operator | CLI only |
| `papyrus monitors backfill-decision-relations [--monitor VALUE] [--publication VALUE] [--since VALUE] [--apply] [--dry-run]` | Write the relevance-decision relations the router left out. | operator | CLI only |
| `papyrus monitors draft-web-queries [--publication VALUE] [--all] [--execute] [--approved-by VALUE] [--retire-editor] [--out VALUE]` | Draft one web-search query for each enabled section and for the site. | operator | CLI only |
| `papyrus monitors migrate --monitors-file VALUE [--saved-posts-parameter VALUE] [--saved-posts-version N] [--apply]` | Move monitor definitions into the monitoring table (dry run first). | operator | CLI only |
<!-- /generated:commands:monitors -->

### knowledge

<!-- generated:commands:knowledge -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Concepts, sections, doctrine and relations.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus knowledge proposals list [--kind concept|relation|cluster] [--status proposed|accepted|rejected|all] [--concept VALUE] [--import-run VALUE] [--limit N] [--next-token VALUE]` | List Concepts, topic clusters or relations waiting for a decision. | editorial | MCP and CLI |
| `papyrus knowledge proposals show <id>` | Read one proposal with the evidence for it. | editorial | MCP and CLI |
| `papyrus knowledge proposals approve <id> --revision VALUE [--name VALUE] [--actor ai|human]` | Approve a proposal. | editorial | MCP and CLI |
| `papyrus knowledge proposals reject <id> --revision VALUE [--reason VALUE] [--actor ai|human]` | Reject a proposal, with a reason. | editorial | MCP and CLI |
| `papyrus knowledge concepts search [<query...>] [--list] [--limit N] [--next-token VALUE]` | Find Concepts by a phrase, or list them all. | editorial | MCP and CLI |
| `papyrus knowledge concepts show <id>` | Read one Concept. | editorial | MCP and CLI |
| `papyrus knowledge related list <concept> [--limit N]` | Find the Concepts near one Concept. | editorial | MCP and CLI |
| `papyrus knowledge concepts adopt <concept> --revision VALUE [--actor ai|human]` | Adopt a proposed Concept. | editorial | MCP and CLI |
| `papyrus knowledge concepts create --name VALUE [--kind VALUE] [--aliases VALUE] [--description VALUE] [--distinct-from VALUE] [--actor ai|human]` | Create a Concept, with its other names and its description. | editorial | MCP and CLI |
| `papyrus knowledge concepts describe <concept> --text VALUE [--actor ai|human]` | Set a Concept's description. | editorial | MCP and CLI |
| `papyrus knowledge concepts accept-description <concept> [--actor ai|human]` | Accept the description a Concept already has. | editorial | MCP and CLI |
| `papyrus knowledge concepts set-page <concept> --set yes|no|machine [--actor ai|human]` | Decide whether a Concept has a public page. | editorial | MCP and CLI |
| `papyrus knowledge concepts publish-page <concept>` | Write and publish a Concept's page from its current words. | editorial | MCP and CLI |
| `papyrus knowledge concepts merge <duplicate> --into VALUE --revision VALUE [--dry-run]` | Merge a duplicate Concept into the one that stays. | editorial | MCP and CLI |
| `papyrus knowledge concepts change-kind <concept> --kind VALUE [--dry-run]` | Change a Concept's kind. | editorial | MCP and CLI |
| `papyrus knowledge sections list [--include-disabled]` | List the site's sections. | editorial | MCP and CLI |
| `papyrus knowledge sections show <section>` | Read one section. | editorial | MCP and CLI |
| `papyrus knowledge sections create <slug> --title VALUE --editorial-mission VALUE --editorial-policy VALUE [--short-title VALUE] [--type canonical|floating] [--sort-order N] [--enabled]` | Create a section. | editorial | MCP and CLI |
| `papyrus knowledge relations list [--state proposed|accepted|rejected|all] [--concept VALUE] [--limit N] [--next-token VALUE]` | List relations between Concepts. | editorial | MCP and CLI |
| `papyrus knowledge sections import-from-file [--tenant VALUE] [--config-text VALUE] [--body TEXT] [--on-instruction-of VALUE] [--quote VALUE]` | Create the sections a seed file lists that the site lacks. | editorial | MCP and CLI |
| `papyrus knowledge sections update --id VALUE [--editorial-mission VALUE] [--editorial-policy VALUE] [--assignment-guidance VALUE] [--kill-criteria VALUE] [--enabled] [--dry-run]` | Change a section's mission, policy, guidance or whether it shows. | editorial | MCP and CLI |
| `papyrus knowledge sections list-concepts --section VALUE` | List a section's core concepts. | editorial | MCP and CLI |
| `papyrus knowledge sections link-concept --section VALUE --concept VALUE [--note VALUE] [--create] [--display-name VALUE] [--dry-run]` | Add a core concept to a section. | editorial | MCP and CLI |
| `papyrus knowledge sections unlink-concept --section VALUE --concept VALUE [--dry-run]` | Remove a core concept from a section. | editorial | MCP and CLI |
| `papyrus knowledge sections translate-labels [--approved-file VALUE] [--reviewed-by VALUE] [--descriptions-file VALUE] [--dry-run] [--json] [--language VALUE] [--section VALUE]` | Translate section names and descriptions into other languages. | operator | CLI only |
| `papyrus knowledge doctrine import-from-file [--config-text VALUE] [--body TEXT] [--on-instruction-of VALUE] [--quote VALUE]` | Create the doctrine records a seed file lists that the site lacks. | editorial | MCP and CLI |
| `papyrus knowledge doctrine update --kind mission|policy [--tenant VALUE] [--dry-run] [--file-text VALUE] [--body TEXT] [--on-instruction-of VALUE] [--quote VALUE]` | Set the publication's mission or policy from a Markdown file. | editorial | MCP and CLI |
| `papyrus knowledge runs run-cloud-stage --stage VALUE` | Run one stage of the scheduled cloud knowledge run. | operator | CLI only |
| `papyrus knowledge runs list --site VALUE [--region VALUE] [--table VALUE] [--json] [--last N]` | List the latest knowledge runs with what each stage took and cost. | editorial | MCP and CLI |
| `papyrus knowledge runs start [--dry-run] [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Start the site's knowledge run once, now. | editorial | MCP and CLI |
| `papyrus knowledge runs undo --run-id VALUE [--apply] [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Undo one knowledge run (a dry run unless --apply). | editorial | MCP and CLI |
| `papyrus knowledge runs restore --run-id VALUE [--apply] [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Restore what an undone knowledge run changed (a dry run unless --apply). | editorial | MCP and CLI |
| `papyrus knowledge runs publish [--corpus-id VALUE] [--corpus-key VALUE] [--actor-name VALUE] [--monitor-ledger VALUE] [--category-set VALUE] [--types VALUE] [--apply] [--skip-front-matter] [--monitor-full] [--confirm-resolved] [--json] [--parallel N] [--identity-text VALUE] [--trends-text VALUE] [--entities-text VALUE] [--monitor-records-text VALUE] [--reference-documents-text VALUE] [--stop-words-text VALUE] [--vocabulary-text VALUE] [--on-instruction-of VALUE] [--quote VALUE]` | Import a workstation run's clusters and Concepts. | editorial | MCP and CLI |
| `papyrus knowledge runs extract-concepts --corpus VALUE --extraction-snapshot VALUE --vocabulary VALUE --out VALUE [--registry VALUE] [--cache VALUE] [--usage-out VALUE]` | Find the Concepts named in a corpus's extracted texts. | operator | CLI only |
| `papyrus knowledge snapshot write [--records VALUE] [--out VALUE] [--site-bucket VALUE] [--bucket VALUE] [--static-dir VALUE] [--amplify-outputs VALUE] [--from-dir VALUE] [--reference-documents VALUE] [--monitor-records VALUE] [--beats-config VALUE] [--beats-category-set VALUE] [--beat-href VALUE] [--as-of VALUE] [--entity-href VALUE] [--cluster-href VALUE] [--maker-kind VALUE] [--concept-kinds VALUE] [--public-kinds VALUE] [--vocabulary VALUE] [--types VALUE] [--allow-deletions] [--reproject] [--json] [--parallel N] [--unaccepted-clusters hide|unnamed]` | Write the public knowledge files for a site. | operator | CLI only |
| `papyrus knowledge snapshot archive [--records VALUE] [--out VALUE] [--site-bucket VALUE] [--bucket VALUE] [--static-dir VALUE] [--amplify-outputs VALUE] [--from-dir VALUE] [--reference-documents VALUE] [--monitor-records VALUE] [--beats-config VALUE] [--beats-category-set VALUE] [--beat-href VALUE] [--as-of VALUE] [--entity-href VALUE] [--cluster-href VALUE] [--maker-kind VALUE] [--concept-kinds VALUE] [--public-kinds VALUE] [--vocabulary VALUE] [--types VALUE] [--allow-deletions] [--replace] [--json] [--parallel N] [--unaccepted-clusters hide|unnamed]` | Archive the week's knowledge snapshot under its history. | operator | CLI only |
| `papyrus knowledge corpus export --out VALUE [--types VALUE] [--monitor-sources VALUE] [--corpus-key VALUE] [--as-of VALUE] [--monitor-records-out VALUE] [--reference-documents-bucket VALUE] [--reference-documents-out VALUE] [--reference-documents-extractor VALUE] [--bucket VALUE] [--static-dir VALUE] [--amplify-outputs VALUE] [--records-in-topic-model] [--reference-documents-accepted] [--json] [--monitor-weeks N]` | Export a site's published items as a Biblicus-ready folder. | operator | CLI only |
| `papyrus knowledge corpus query [--input VALUE] [--query VALUE] [--site VALUE] [--max-tokens N] [--depth N] [--top-k N] [--anchor VALUE] [--include-kind VALUE] [--exclude-kind VALUE] [--include-message-kind VALUE] [--exclude-message-kind VALUE] [--include-assignment-type VALUE] [--exclude-assignment-type VALUE] [--profile researcher|reporter|reporting|editor|reviewer|chat] [--format structured|markdown|both] [--execution auto|remote|local]` | Query the shared knowledge engine for ranked records. | cli | CLI only |
| `papyrus knowledge corpus update-vector-index [--corpus-id VALUE] [--category-set-id VALUE] [--no-source-vectors] [--no-passage-vectors] [--no-ontology-vectors] [--no-concept-cards] [--include-ontology-vectors] [--force] [--dry-run] [--max-references N] [--max-chunks-per-reference N] [--chunk-words N] [--batch-size N] [--progress-every N] [--workers N] [--reference-id VALUE] [--action audit|sync|rebuild]` | Update the vector index the knowledge query reads. | operator | CLI only |
| `papyrus knowledge signals report-concepts --corpus-key VALUE [--node-kinds VALUE] [--run-id VALUE] [--now VALUE] [--input VALUE] [--json] [--limit N] [--trend-window-days N] [--pagerank-iterations N] [--max-nodes-per-reference N] [--pagerank-damping N] [--report-type all|popularity|trending|pagerank]` | Report how Concepts are moving in the reference signals. | operator | CLI only |
| `papyrus knowledge signals report-trends --corpus-key VALUE [--date VALUE] [--category VALUE] [--category-key VALUE] [--topic VALUE] [--coverage-key VALUE] [--sections VALUE] [--run-id VALUE] [--input VALUE] [--json] [--since-days N] [--limit N]` | Report the trends in the reference signals. | operator | CLI only |
| `papyrus knowledge wiki sync [--public-kinds VALUE] [--vocabulary VALUE] [--section VALUE] [--topics-section VALUE] [--beats-config VALUE] [--beats-category-set VALUE] [--topics-url VALUE] [--topic-sections VALUE] [--run-id VALUE] [--tenant VALUE] [--amplify-outputs VALUE] [--reference-documents VALUE] [--monitor-records VALUE] [--beat-href VALUE] [--types VALUE] [--apply] [--no-topics] [--json] [--subtopic-min-items N] [--items-per-topic N] [--parallel N]` | Write wiki drafts for accepted Concepts and topics. | operator | CLI only |
| `papyrus knowledge wiki publish [<page>] --actor ai|human [--actor-name VALUE] [--on VALUE] [--section VALUE] [--tenant VALUE] [--amplify-outputs VALUE] [--rebuild-app-id VALUE] [--rebuild-branch VALUE] [--all-drafts] [--apply] [--no-trigger] [--json] [--keep-stamps]` | Publish reviewed wiki drafts with a review stamp. | operator | CLI only |
| `papyrus knowledge proposals name-cluster --uid VALUE --name VALUE --actor VALUE [--actor-name VALUE] [--dry-run]` | Name a topic cluster (--actor ai or human). | editorial | MCP and CLI |
| `papyrus knowledge concepts rename --key VALUE --name VALUE --actor VALUE [--actor-name VALUE] [--dry-run]` | Rename a Concept. | editorial | MCP and CLI |
| `papyrus knowledge concepts edit-aliases --key VALUE --actor VALUE [--add VALUE] [--remove VALUE] [--actor-name VALUE] [--dry-run]` | Add an alias to a Concept, or take one off. | editorial | MCP and CLI |
| `papyrus knowledge concepts link --key VALUE --to VALUE --note VALUE [--dry-run]` | Link two Concepts with the words that say how they relate. | editorial | MCP and CLI |
| `papyrus knowledge concepts list-duplicates [--kind VALUE] [--json]` | List pairs of accepted Concepts where one duplicates the other. | editorial | MCP and CLI |
| `papyrus knowledge concepts write-registry [--vocabulary-text VALUE] [--body TEXT]` | Write the Concept registry file the extraction reads. | editorial | MCP and CLI |
| `papyrus knowledge concepts import-relation-types [--config-text VALUE] [--body TEXT] [--on-instruction-of VALUE] [--quote VALUE]` | Import the relation-type vocabulary. | editorial | MCP and CLI |
| `papyrus knowledge concepts backfill-relations [--config VALUE] [--dry-run]` | Backfill the relations between Concepts. | operator | CLI only |
| `papyrus knowledge concepts migrate-tags [--site VALUE] [--corpus-key VALUE] [--apply] [--dry-run] [--json] [--limit N]` | Move old Concept tags to the current kind of tag. | operator | CLI only |
| `papyrus knowledge concepts backfill-labels [--apply] [--json] [--limit N]` | Give every Concept its language and name rows. | operator | CLI only |
| `papyrus knowledge concepts list-labels --concept VALUE [--json]` | Show every name of a Concept in every language. | editorial | MCP and CLI |
| `papyrus knowledge concepts localize-labels [--concept VALUE] [--needed] [--sweep] [--dry-run] [--json] [--ceiling-usd N] [--language VALUE]` | Name a Concept in other languages. | operator | CLI only |
| `papyrus knowledge ontology check-ready [--json]` | Check that the ontology is ready to enrich. | operator | CLI only |
| `papyrus knowledge ontology show-status [--relation-id VALUE] [--relation VALUE] [--concept-id VALUE] [--concept VALUE] [--json] [--ranked] [--include-operational] [--deep-context] [--limit N]` | Show the state of the ontology enrichment. | operator | CLI only |
| `papyrus knowledge ontology remove-duplicates [--concept-id VALUE] [--concept VALUE] [--dry-run] [--json] [--ranked] [--include-operational] [--limit N] [--threshold N]` | Remove duplicate ontology entries. | operator | CLI only |
| `papyrus knowledge ontology diagnose [--json] [--deep-context] [--limit N]` | Diagnose problems in the ontology. | operator | CLI only |
| `papyrus knowledge ontology rank [--json] [--include-operational] [--skip-freshness] [--deep-context] [--limit N]` | Rank ontology entries. | operator | CLI only |
| `papyrus knowledge ontology explain [--relation-id VALUE] [--relation VALUE] [--concept-id VALUE] [--concept VALUE] [--dry-run] [--json] [--ranked] [--include-operational] [--force] [--no-llm] [--limit N]` | Explain how an ontology entry was scored. | operator | CLI only |
| `papyrus knowledge ontology profile [--concept-id VALUE] [--concept VALUE] [--dry-run] [--json] [--ranked] [--include-operational] [--force] [--no-llm] [--limit N]` | Profile the ontology. | operator | CLI only |
| `papyrus knowledge ontology associate [--concept-id VALUE] [--concept VALUE] [--dry-run] [--json] [--ranked] [--include-operational] [--limit N] [--threshold N]` | Associate ontology entries with each other. | operator | CLI only |
| `papyrus knowledge ontology recompute-authority [--concept-id VALUE] [--concept VALUE] [--lineage-id VALUE] [--node-key VALUE] [--corpus-id VALUE] [--dry-run] [--json] [--include-operational] [--deep-context] [--limit N]` | Recompute each ontology entry's authority. | operator | CLI only |
| `papyrus knowledge topics import-steering [--config VALUE] [--lexical-config VALUE] [--bundle VALUE] [--topic-governance-snapshot VALUE] [--corpus-key VALUE] [--corpus VALUE] [--classifier VALUE]` | Import a steering file for the topic classifier. | operator | CLI only |
| `papyrus knowledge topics import-config [--config VALUE] [--lexical-config VALUE]` | Import a topic configuration. | operator | CLI only |
| `papyrus knowledge topics write-sandbox-steering-config --output VALUE [--config VALUE] [--bucket VALUE] [--amplify-outputs VALUE]` | Write a sandbox steering configuration. | operator | CLI only |
| `papyrus knowledge topics export-category-set --category-set VALUE` | Export a category set. | editorial | MCP and CLI |
| `papyrus knowledge topics export-category-tree --category-set VALUE` | Export a category tree. | editorial | MCP and CLI |
| `papyrus knowledge topics export-steering-feedback --category-set VALUE` | Export the feedback that steers the topics. | editorial | MCP and CLI |
| `papyrus knowledge topics export-lexical-steering [--lexical-config-text VALUE] [--body TEXT]` | Export the lexical steering of the topics. | editorial | MCP and CLI |
| `papyrus knowledge topics export-classifier-seed-manifest --category-set VALUE --corpus-key VALUE --output VALUE [--config VALUE]` | Export the classifier's seed manifest. | operator | CLI only |
| `papyrus knowledge topics import-projection --bundle VALUE [--config VALUE] [--category-set VALUE] [--target-corpus-key VALUE] [--authority-corpus-key VALUE] [--target-corpus-id VALUE] [--authority-corpus-id VALUE] [--classifier VALUE]` | Import a topic projection. | operator | CLI only |
| `papyrus knowledge topics create-draft --from-category-set VALUE --title VALUE [--actor VALUE] [--id VALUE] [--description VALUE] [--reason VALUE] [--dry-run]` | Create a draft topic set. | editorial | MCP and CLI |
| `papyrus knowledge topics add-draft-topic --category-set VALUE --display-name VALUE [--actor VALUE] [--category-key VALUE] [--parent-key VALUE] [--lineage VALUE] [--short-title VALUE] [--subtitle VALUE] [--description VALUE] [--aliases VALUE] [--reason VALUE] [--pinned] [--dry-run] [--rank N]` | Add a topic to a draft topic set. | editorial | MCP and CLI |
| `papyrus knowledge topics update-draft-topic --category VALUE [--display-name VALUE] [--short-title VALUE] [--subtitle VALUE] [--description VALUE] [--aliases VALUE] [--reason VALUE] [--dry-run] [--rank N]` | Change a topic in a draft topic set. | editorial | MCP and CLI |
| `papyrus knowledge topics archive-draft-topic --category VALUE [--reason VALUE] [--dry-run]` | Archive a topic in a draft topic set. | editorial | MCP and CLI |
| `papyrus knowledge topics promote-draft --category-set VALUE [--reason VALUE] [--dry-run] [--on-instruction-of VALUE] [--quote VALUE]` | Make a draft topic set the current one. | editorial | MCP and CLI |
| `papyrus knowledge topics rebuild-roots --yes [--config VALUE] [--lexical-config VALUE] [--corpus-key VALUE] [--classifier VALUE] [--root-range VALUE] [--run-id VALUE] [--output-dir VALUE] [--biblicus-workdir VALUE] [--category-set VALUE] [--extraction-snapshot VALUE] [--actor VALUE] [--reason VALUE] [--draft-id VALUE] [--dry-run]` | Rebuild the root topics as a draft. | operator | CLI only |
| `papyrus knowledge topics promote-rebuilt-roots --category-set VALUE --yes [--config VALUE] [--lexical-config VALUE] [--reason VALUE] [--run-id VALUE] [--output-dir VALUE] [--biblicus-workdir VALUE] [--extraction-snapshot VALUE] [--dry-run]` | Make the rebuilt root topics the current ones. | operator | CLI only |
| `papyrus knowledge topics review-proposal [--proposal VALUE] [--proposal-id VALUE] [--action VALUE] [--actor VALUE] [--target-category-set VALUE] [--note VALUE] [--display-name VALUE] [--short-title VALUE] [--subtitle VALUE] [--description VALUE] [--dry-run] [--on-instruction-of VALUE] [--quote VALUE]` | Review a proposed topic change. | editorial | MCP and CLI |
| `papyrus knowledge topics reset --yes [--config VALUE] [--lexical-config VALUE] [--category-set VALUE] [--corpus-key VALUE] [--classifier VALUE] [--output-dir VALUE] [--dry-run]` | Reset the topic set to its starting point. | operator | CLI only |
| `papyrus knowledge topics run-curation-cycle [--config VALUE] [--lexical-config VALUE] [--output-dir VALUE] [--biblicus-workdir VALUE]` | Run one curation cycle over the topics. | operator | CLI only |
| `papyrus knowledge topics write-config --out VALUE [--stop-words VALUE]` | Write the topic model configuration with its stop words. | operator | CLI only |
<!-- /generated:commands:knowledge -->

### announcements

<!-- generated:commands:announcements -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Social announcements.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus announcements scheduled list [--limit N] [--before VALUE] [--after VALUE]` | List the Deliveries waiting for a time, soonest first. | editorial | MCP and CLI |
| `papyrus announcements history list [--limit N] [--before VALUE] [--text]` | List the Announcements, newest first, and what is overdue. | editorial | MCP and CLI |
| `papyrus announcements preview <story>` | Build the exact post a Story would get, sending nothing. | editorial | MCP and CLI |
| `papyrus announcements deliveries preview <delivery> [--version N] [--text VALUE] [--language VALUE] [--email-settings VALUE]` | Show a Delivery's words as its channel will show them. | editorial | MCP and CLI |
| `papyrus announcements stories list <story>` | Where a Story was announced. | editorial | MCP and CLI |
| `papyrus announcements opportunities search --query VALUE [--reference VALUE] [--request-id VALUE]` | Run one X search; list the posts and their links. | editorial | MCP and CLI |
| `papyrus announcements blocked list` | List the Stories that qualified and are waiting. | editorial | MCP and CLI |
| `papyrus announcements explain [--story VALUE] [--delivery VALUE]` | Why a Story was or was not announced. | editorial | MCP and CLI |
| `papyrus announcements missed list [--days N] [--quiet-hours N]` | List the Stories that met a rule and were never announced. | editorial | MCP and CLI |
| `papyrus announcements hashtags list <story>` | List the hashtags a Story's announcement may use. | editorial | MCP and CLI |
| `papyrus announcements versions list <delivery> [--version N] [--candidate VALUE]` | List a Delivery's versions and candidates. | editorial | MCP and CLI |
| `papyrus announcements save-revision <delivery> [--replaces N] [--text VALUE] [--image-key VALUE] [--candidate]` | Save a Delivery's words as the next version. | editorial | MCP and CLI |
| `papyrus announcements candidates select <delivery> <candidate> --replaces N` | Choose one candidate as the Delivery's words. | editorial | MCP and CLI |
| `papyrus announcements pins update <delivery> --replaces N --block N [--text VALUE] [--unpin]` | Change or unpin a block a person pinned. | editorial | MCP and CLI |
| `papyrus announcements unlock <delivery> [--lock-at VALUE] [--release-at VALUE]` | Unlock a Delivery so it can be edited again. | editorial | MCP and CLI |
| `papyrus announcements threads show <delivery> [--version N]` | Show a thread Delivery as the posts to edit. | editorial | MCP and CLI |
| `papyrus announcements threads create <story> [--agent VALUE] [--changes VALUE]` | Write the X thread for a Story before it publishes. | editorial | MCP and CLI |
| `papyrus announcements threads save-revision <delivery> --replaces N [--version N] [--agent VALUE] [--changes VALUE]` | Save the whole thread as the Delivery's next version. | editorial | MCP and CLI |
| `papyrus announcements schedule <delivery> --at VALUE [--zone VALUE] [--agent VALUE]` | Move a Delivery's release to a time. | editorial | MCP and CLI |
| `papyrus announcements examples create <delivery> [--scope this_one|channel|kind|publication] [--reason VALUE]` | Say how far a person's edit should teach later drafts. | editorial | MCP and CLI |
| `papyrus announcements set-preferred-version <delivery> --replaces N --text VALUE [--scope this_one|channel|kind|publication] [--reason VALUE]` | Save how a sent Delivery should have read. | editorial | MCP and CLI |
| `papyrus announcements release <delivery> [--on-instruction-of VALUE] [--quote VALUE] [--agent VALUE]` | Release a Delivery now. | editorial | MCP and CLI |
| `papyrus announcements retry <delivery>` | Try a failed Delivery again. | editorial | MCP and CLI |
| `papyrus announcements recheck <delivery>` | Run the facts check on a Delivery's newest words. | editorial | MCP and CLI |
| `papyrus announcements withdraw <delivery>` | Withdraw a Delivery. | editorial | MCP and CLI |
| `papyrus announcements correct <delivery> --text VALUE` | Correct a Delivery that went, with a new public text. | editorial | MCP and CLI |
| `papyrus announcements posts create <delivery> --url VALUE` | Record the address of a post a person made by hand. | editorial | MCP and CLI |
| `papyrus announcements pause [--reason VALUE]` | Pause announcements. | editorial | MCP and CLI |
| `papyrus announcements resume [--reason VALUE]` | Resume announcements. | editorial | MCP and CLI |
| `papyrus announcements budget show` | Show the mode, the pause, the cycle's spend and the connected account. | editorial | MCP and CLI |
| `papyrus announcements set-budget --amount VALUE [--billing-cycle-day N]` | Set the announcement budget. | editorial | MCP and CLI |
| `papyrus announcements settings show` | Show the announcement settings. | editorial | MCP and CLI |
| `papyrus announcements settings update [--mode off|dry_run|on] [--require-native-image] [--budget VALUE] [--billing-cycle-day N] [--label-confirmed] [--changes VALUE]` | Change the announcement settings. | editorial | MCP and CLI |
| `papyrus announcements settings check [--mode off|dry_run|on] [--require-native-image] [--budget VALUE] [--billing-cycle-day N] [--label-confirmed] [--changes VALUE]` | Check a settings change without saving it. | editorial | MCP and CLI |
| `papyrus announcements lists show [<list>]` | Show the site's newsletter and subscription lists. | editorial | MCP and CLI |
| `papyrus announcements lists check <list> [--entry VALUE]` | Check a list's settings without saving them. | editorial | MCP and CLI |
| `papyrus announcements lists assemble <list> [--dry-run]` | Make or refill a list's coming issue now. | editorial | MCP and CLI |
| `papyrus announcements lists update <list> --reason VALUE [--entry VALUE]` | Add a list or replace one whole. | editorial | MCP and CLI |
| `papyrus announcements lists delete <list> --reason VALUE` | Remove a list from the site's settings. | editorial | MCP and CLI |
| `papyrus announcements learned show [--state proposed|accepted|rejected|retired] [--rule VALUE]` | Show the learned rules. | editorial | MCP and CLI |
| `papyrus announcements learned propose --channel VALUE --kind VALUE --guidance VALUE --reason VALUE --evidence VALUE [--severity guidance|warn] [--against VALUE]` | Propose a rule for the drafter. | editorial | MCP and CLI |
| `papyrus announcements learned list [--channel x] [--kind VALUE]` | List everything the drafter has learned, and how each is doing. | editorial | MCP and CLI |
| `papyrus announcements examples stop <delivery> --reason VALUE` | Turn an example off. | editorial | MCP and CLI |
| `papyrus announcements learned learn [--channel x] [--kind VALUE]` | Run the learner now. | editorial | MCP and CLI |
| `papyrus announcements learned accept <learned rule> --reason VALUE` | Accept a proposed rule. | editorial | MCP and CLI |
| `papyrus announcements learned reject <learned rule> --reason VALUE` | Reject a proposed rule. | editorial | MCP and CLI |
| `papyrus announcements learned retire <learned rule> --reason VALUE` | Retire an accepted rule. | editorial | MCP and CLI |
| `papyrus announcements review show [--channel VALUE] [--kind VALUE] [--list VALUE]` | Show the announcement review policy. | editorial | MCP and CLI |
| `papyrus announcements set-review --approval none|soft|hard|inherit --reason VALUE [--channel VALUE] [--kind VALUE] [--list VALUE] [--on-instruction-of VALUE] [--quote VALUE] [--agent VALUE]` | Set the announcement review. | editorial | MCP and CLI |
| `papyrus announcements set-delivery-review <delivery> --approval none|soft|hard [--on-instruction-of VALUE] [--quote VALUE] [--agent VALUE]` | Change the review of one Delivery that has not gone. | editorial | MCP and CLI |
| `papyrus announcements connection show` | Print the page where the X account is connected. | editorial | MCP and CLI |
| `papyrus announcements issues list [--list-id VALUE] [--status VALUE] [--limit N]` | List the newsletter issues with their list, status and console link. | editorial | MCP and CLI |
| `papyrus announcements issues show <delivery>` | Show one newsletter issue and its console link. | editorial | MCP and CLI |
| `papyrus announcements deliveries test-send <delivery> [--dry-run] [--to VALUE]` | Mail one test copy of a newsletter issue to the signed-in account. | editorial | MCP and CLI |
| `papyrus announcements deliveries render <delivery>` | Show the exact HTML and text of an issue's email as it would go. | editorial | MCP and CLI |
| `papyrus announcements copies show <message id>` | Show what the mail provider reported for one test copy. | editorial | MCP and CLI |
| `papyrus announcements testers list` | List the addresses besides yours that may be sent a test copy. | editorial | MCP and CLI |
| `papyrus announcements testers create <address>` | Allow an address to be sent test copies (admins). | editorial | MCP and CLI |
| `papyrus announcements testers delete <address>` | Stop allowing an address to be sent test copies (admins). | editorial | MCP and CLI |
| `papyrus announcements linkedin show` | Show the LinkedIn connection and how long its access lasts. | editorial | MCP and CLI |
| `papyrus announcements linkedin author --author-type organization|person [--author-id VALUE]` | Choose who posts on LinkedIn: a company page or a member. | editorial | MCP and CLI |
| `papyrus announcements linkedin mode --mode off|dry_run|on` | Choose whether Stories are announced on LinkedIn. | editorial | MCP and CLI |
| `papyrus announcements linkedin connect [--redirect-uri VALUE]` | Start signing in to LinkedIn and print the address to open. | editorial | MCP and CLI |
| `papyrus announcements linkedin complete --code VALUE --state VALUE --redirect-uri VALUE` | Finish signing in to LinkedIn with the code LinkedIn gave. | editorial | MCP and CLI |
| `papyrus announcements linkedin disconnect` | Forget the LinkedIn tokens and pause LinkedIn announcements. | editorial | MCP and CLI |
| `papyrus announcements save-linkedin-app-keys [--client-id VALUE] [--dry-run] [--input-file VALUE]` | Save the LinkedIn app's client ID and secret. | cli | CLI only |
| `papyrus announcements save-x-app-keys [--client-id VALUE] [--dry-run] [--input-file VALUE]` | Save the X app's client ID and secret. | cli | CLI only |
<!-- /generated:commands:announcements -->

### pods

<!-- generated:commands:pods -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

A folder of Markdown notes as a pod: create, check and load.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus pods create <pod> --id-base VALUE [--namespace VALUE]` | Start a level 1 pod in a folder. | cli | CLI only |
| `papyrus pods generate-ids <pod> [<n>]` | Print new permanent ids for notes. | cli | CLI only |
| `papyrus pods check <pod>` | Report a pod's level and every problem. | cli | CLI only |
| `papyrus pods build <pod>` | Refuses a pod that names a site; nothing is built. | cli | CLI only |
| `papyrus pods load <pod> [--dry-run] [--tenant VALUE]` | Load a pod's notes into a site as private newsroom data. | cli | CLI only |
<!-- /generated:commands:pods -->

### images

<!-- generated:commands:images -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Cover art and the publication's visual style.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus images capabilities show` | Say which image models this site can use. | editorial | MCP and CLI |
| `papyrus images prompt preview --use cover|inline|social --brief VALUE [--story VALUE] [--reference VALUE] [--section VALUE] [--image-type VALUE] [--count N] [--spread variations|types] [--image-types VALUE] [--model VALUE] [--accept-fallback VALUE] [--references VALUE] [--speed auto|standard|batch]` | Show what would be asked of the image model, and what it would cost. | editorial | MCP and CLI |
| `papyrus images generate --use cover|inline|social --brief VALUE [--story VALUE] [--reference VALUE] [--section VALUE] [--image-type VALUE] [--count N] [--spread variations|types] [--image-types VALUE] [--model VALUE] [--accept-fallback VALUE] [--references VALUE] [--speed auto|standard|batch] [--request-id VALUE]` | Make pictures from a brief in the publication's style. | editorial | CLI only |
| `papyrus images candidates list <round-id>` | List the pictures of a round and say whether they are done. | editorial | MCP and CLI |
| `papyrus images candidates show <candidate-id>` | Read one picture's record with a preview address. | editorial | MCP and CLI |
| `papyrus images candidates select <candidate-id> --reason VALUE` | Record a picture as the pick of its round. | editorial | MCP and CLI |
| `papyrus images apply <candidate-id> --use cover|inline|social --alt VALUE --version-id VALUE [--story VALUE] [--reference VALUE] [--image-type VALUE] [--caption VALUE] [--reviewed] [--after-heading VALUE] [--after-paragraph N] [--guidance VALUE]` | Put a candidate picture on a Story as its cover or an inline picture. | editorial | MCP and CLI |
| `papyrus images unapply --media-asset VALUE --reason VALUE --version-id VALUE [--story VALUE] [--reference VALUE]` | Take an applied picture off a Story. | editorial | MCP and CLI |
| `papyrus images candidates discard [<candidate-id>] --reason VALUE [--round VALUE]` | Reject a picture, or a whole round. | editorial | MCP and CLI |
| `papyrus images style resolve --use cover|inline|social [--story VALUE] [--reference VALUE] [--section VALUE] [--image-type VALUE]` | Show the style that applies to a Story, section and use. | editorial | MCP and CLI |
| `papyrus images style create` | Draft a starting visual style from the brand. | editorial | MCP and CLI |
| `papyrus images examples create --attachment-id VALUE --kind exemplar|negative --image-type VALUE --note VALUE --reason VALUE --version-id VALUE [--send-to-provider]` | Add an example or avoid-this picture to the visual style. | editorial | MCP and CLI |
| `papyrus images examples delete <attachment-id> --reason VALUE --version-id VALUE [--image-type VALUE]` | Remove an example picture from the visual style. | editorial | MCP and CLI |
| `papyrus images uploads create --filename VALUE --media-type VALUE --bytes N --sha256 VALUE [--story VALUE] [--reference VALUE] [--image-type VALUE] [--for-figure]` | Ask for an upload address for one picture. | editorial | MCP and CLI |
| `papyrus images candidates create --image-type VALUE [--story VALUE] [--reference VALUE] [--upload VALUE] [--dark-upload VALUE] [--url VALUE] [--dark-url VALUE] [--credit VALUE] [--licence VALUE] [--source-url VALUE] [--ours] [--dry-run] [--guidance VALUE]` | Bring a picture in as a candidate, with its dark twin and its credit. | editorial | MCP and CLI |
| `papyrus images pictures create <path> --kind exemplar|negative` | Upload an example picture from a file on this machine. | editorial | CLI only |
<!-- /generated:commands:images -->

### figures

<!-- generated:commands:figures -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Charts and diagrams, in light and dark.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus figures check --body TEXT --metadata JSON [--neutral-default] [--with-design-system]` | Check a figure's source against the site's design system and rules. | editorial | MCP and CLI |
| `papyrus figures rules show [--packaged] [--with-design-system]` | Print the figure rules for this site. | editorial | MCP and CLI |
| `papyrus figures primitives show [--with-design-system]` | Print the shape library every figure can use. | editorial | MCP and CLI |
| `papyrus figures render <folders...> [--design-system VALUE] [--neutral-default] [--out VALUE] [--check-only]` | Check figure folders and draw their light and dark pictures. | editorial | CLI only |
| `papyrus figures directive show <folder>` | Print the ::image line for a figure's Story. | editorial | CLI only |
| `papyrus figures variants create <folder> --story VALUE --language VALUE [--design-system VALUE] [--neutral-default] [--out VALUE] [--check-only] [--save] [--reason VALUE] [--original VALUE] [--author-label VALUE] [--dry-run]` | Make a language variant of a figure (optional). | editorial | CLI only |
| `papyrus figures variants save-revision --story VALUE --language VALUE --original VALUE --light VALUE --reason VALUE [--dark VALUE] [--alt VALUE] [--caption VALUE] [--author-label VALUE] [--dry-run] [--guidance VALUE]` | Save picture files as a figure's language variant. | editorial | CLI only |
| `papyrus figures design show [--version N] [--guide]` | Read the site's stored design system. | editorial | MCP and CLI |
| `papyrus figures download-design-system <dir> [--version N] [--force]` | Write the stored design system into a folder. | cli | CLI only |
| `papyrus figures publish-design-system <dir> --reason VALUE [--author-label VALUE] [--dry-run]` | Publish a design system folder as the site's next version. | cli | CLI only |
<!-- /generated:commands:figures -->

### guidelines

<!-- generated:commands:guidelines -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Writing, image and video guidelines.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus guidelines show --kind VALUE [--section VALUE] [--language VALUE] [--version N]` | Read a kind of guidelines for the site or one section. | editorial | MCP and CLI |
| `papyrus guidelines resolve --kind VALUE [--section VALUE] [--language VALUE] [--channel VALUE]` | Show the effective guidelines, with where each field came from. | editorial | MCP and CLI |
| `papyrus guidelines versions list --kind VALUE [--section VALUE] [--language VALUE]` | List the versions of a kind of guidelines. | editorial | MCP and CLI |
| `papyrus guidelines versions diff --kind VALUE [--section VALUE] [--language VALUE] [--body TEXT] [--files JSON]` | Show what saving a guideline document would change. | editorial | MCP and CLI |
| `papyrus guidelines save-revision --kind VALUE --reason VALUE --version-id VALUE [--section VALUE] [--language VALUE] [--body TEXT] [--files JSON] [--on-instruction-of VALUE] [--quote VALUE] [--agent VALUE]` | Save a guideline document as the next version. | editorial | MCP and CLI |
| `papyrus guidelines drafts check --body TEXT [--kind VALUE] [--section VALUE] [--language VALUE] [--channel VALUE]` | Check draft text against the site's guideline files. | editorial | MCP and CLI |
| `papyrus guidelines checks run --body TEXT [--story VALUE] [--section VALUE] [--language VALUE]` | Check draft text against the editorial policies. | editorial | CLI only |
| `papyrus guidelines announcements check --body TEXT [--section VALUE] [--language VALUE]` | Check announcement words against the site's announcement rules. | editorial | MCP and CLI |
| `papyrus guidelines rewrites suggest --body TEXT [--finding-id VALUE] [--select VALUE] [--note VALUE] [--story VALUE] [--section VALUE] [--language VALUE]` | Suggest rewrites for one finding or passage. | editorial | CLI only |
| `papyrus guidelines versions check <item-id>` | Run the editorial checks on a saved Story version. | editorial | MCP and CLI |
| `papyrus guidelines findings dismiss <item-id> --finding-id VALUE --reason VALUE` | Dismiss one finding of a saved version's check, with a reason. | editorial | MCP and CLI |
| `papyrus guidelines languages list` | Show how the site serves its languages. | editorial | MCP and CLI |
| `papyrus guidelines set-languages --revision VALUE [--enable VALUE] [--disable VALUE] [--set-public VALUE] [--set-prefix VALUE] [--set-slug VALUE] [--set-segment VALUE] [--auto on|off] [--auto-automation VALUE] [--auto-publish on|off] [--dry-run]` | Change which languages the site writes in and serves. | editorial | MCP and CLI |
| `papyrus guidelines files check <dir> <files...> [--scopes VALUE] [--language VALUE]` | Check files on this machine against guideline files in a folder. | editorial | CLI only |
| `papyrus guidelines files diff <dir> --kind VALUE [--section VALUE] [--language VALUE]` | Show what saving a folder of guideline files would change. | editorial | CLI only |
| `papyrus guidelines files save-revision <dir> --kind VALUE --reason VALUE --version-id VALUE [--section VALUE] [--language VALUE] [--on-instruction-of VALUE] [--quote VALUE] [--agent VALUE]` | Save a folder of guideline files as the next version. | editorial | CLI only |
| `papyrus guidelines files export <dir> --kind VALUE [--section VALUE] [--language VALUE] [--version N]` | Write a kind's guideline files to a folder. | editorial | CLI only |
| `papyrus guidelines context show [--section VALUE] [--story VALUE] [--assignment VALUE] [--max-characters N] [--with-design-system]` | Read the editorial context pack for a section, Story or assignment. | editorial | MCP and CLI |
| `papyrus guidelines show-policy-pack [--section VALUE] [--language VALUE] [--output VALUE]` | Print the site's effective policy pack for a desk. | editorial | MCP and CLI |
| `papyrus guidelines import-style-profile [--replace] [--profile-text VALUE] [--body TEXT] [--on-instruction-of VALUE] [--quote VALUE]` | Add a style profile's controls as editorial policies. | editorial | MCP and CLI |
| `papyrus guidelines list-policies [--json]` | List the site's editorial policies. | editorial | MCP and CLI |
| `papyrus guidelines import-starter-policies <pack> [--on-instruction-of VALUE] [--quote VALUE]` | Add a starter pack's policies the site does not have. | editorial | MCP and CLI |
| `papyrus guidelines ensure-default-policies [--on-instruction-of VALUE] [--quote VALUE]` | Import the starter packs of every enabled language once. | editorial | MCP and CLI |
| `papyrus guidelines add-policies [--publication VALUE] [--actor VALUE] [--scope VALUE] [--dry-run] [--file-text VALUE] [--body TEXT] [--on-instruction-of VALUE] [--quote VALUE]` | Create or version policies from a policy pack file. | editorial | MCP and CLI |
| `papyrus guidelines export-policies [--language VALUE] [--pack-id VALUE] [--pack-version VALUE] [--publication VALUE]` | Write the site's policies as a policy pack file. | editorial | MCP and CLI |
| `papyrus guidelines apply-copy-edits --story VALUE [--version VALUE] [--no-suggest] [--dry-run] [--json]` | Apply a policy's mechanical fixes to a Story version. | cli | CLI only |
| `papyrus guidelines check-unchecked-drafts [--dry-run] [--limit N]` | Check every unpublished draft that has no stored check. | operator | CLI only |
<!-- /generated:commands:guidelines -->

### skills

Skills live once, in the package (`src/papyrus_content/data/skills/<name>/SKILL.md`), and `papyrus skills show NAME` prints the file that an editor's agent, a procedure agent and the repository all read. Each skill's front matter says who it is for: `metadata.audience: editor` or `agent`. On the command line `skills list` lists both audiences; on the `papyrus` tool it lists editor skills only, and `skills show` answers `not_found` for an agent skill. Neither verb needs a site or a sign-in on the command line.

<!-- generated:commands:skills -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

The skills your agent can load.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus skills list` | List the skills an agent can load, with what each is for. | editorial | MCP and CLI |
| `papyrus skills show <name> [--file VALUE] [--with-design-system]` | Print a skill's instructions, or one of its supporting files. | editorial | MCP and CLI |
<!-- /generated:commands:skills -->

### files

`papyrus files request` is for an agent that could not fetch a picture. It reads and writes nothing and takes no upload slot: in a host that draws the Papyrus app the result is the upload view, and anywhere else it is the one line to run on the command line (`images candidates create --file`). Only `image` is accepted so far.

<!-- generated:commands:files -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Ask a person for a file you could not fetch.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus files request --purpose VALUE --accept VALUE [--image-type VALUE] [--story VALUE] [--reference VALUE]` | Ask the person for a file you could not fetch. | editorial | MCP and CLI |
<!-- /generated:commands:files -->

### sites

<!-- generated:commands:sites -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

The sites you can work on and your role on each.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus sites list` | List the sites you can work on, with your role on each. | editorial | MCP and CLI |
<!-- /generated:commands:sites -->

### login

<!-- generated:commands:login -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Sign in to a site with Google newsroom sign-in, in a browser.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus login [<site-host...>] [--all] [--config VALUE] [--publication VALUE] [--remote] [--expect-email VALUE] [--print-client]` | Sign in to a site with Google newsroom sign-in, in a browser. | cli | CLI only |
<!-- /generated:commands:login -->

### logout

<!-- generated:commands:logout -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Sign out of a site and remove its local session.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus logout [<site-host...>] [--all] [--config VALUE] [--publication VALUE]` | Sign out of a site and remove its local session. | cli | CLI only |
<!-- /generated:commands:logout -->

### whoami

<!-- generated:commands:whoami -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Who you are signed in as.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus whoami [<site-host...>] [--all] [--config VALUE] [--publication VALUE] [--no-renew]` | Show who you are signed in as on each site. | editorial | MCP and CLI |
<!-- /generated:commands:whoami -->

### doctor

<!-- generated:commands:doctor -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Check the install, the sign-in and the site connection.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus doctor [--offline]` | Check the install, the sign-in and the site connection. | cli | CLI only |
<!-- /generated:commands:doctor -->

### links

<!-- generated:commands:links -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Console addresses of records.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus links [--story VALUE] [--version VALUE] [--reference VALUE] [--concept VALUE] [--assignment VALUE] [--review VALUE] [--console-url VALUE] [--json]` | Console addresses of a Story, Reference, Concept, Assignment or review. | editorial | MCP and CLI |
<!-- /generated:commands:links -->

### system

<!-- generated:commands:system -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Deployments, costs and site settings.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus system analysis list-profiles [--profiles VALUE] [--json]` | List the corpus analysis profiles. | cli | CLI only |
| `papyrus system analysis validate-profiles [--profiles VALUE]` | Check that the analysis profiles file is valid. | cli | CLI only |
| `papyrus system analysis preview-reindex --profile VALUE [--config VALUE] [--corpus-key VALUE] [--mode VALUE] [--category-set VALUE] [--category-key VALUE] [--full-corpus] [--override VALUE] [--run-id VALUE] [--biblicus-workdir VALUE] [--profiles VALUE] [--output VALUE]` | Show what a reindex of a corpus would run, and write nothing. | cli | CLI only |
| `papyrus system analysis check-entity-graph-run [--profile VALUE] [--config VALUE] [--corpus-key VALUE] [--mode VALUE] [--category-set VALUE] [--category-key VALUE] [--full-corpus] [--override VALUE] [--run-id VALUE] [--biblicus-workdir VALUE] [--profiles VALUE] [--json]` | Check that an entity graph run has everything it needs. | cli | CLI only |
| `papyrus system analysis list-graph-artifacts [--corpus-key VALUE] [--config VALUE] [--json] [--corpus-id VALUE]` | List the imported graph artifacts, newest first. | editorial | MCP and CLI |
| `papyrus system analysis check-entity-graph [--corpus-key VALUE] [--config VALUE] [--json] [--corpus-id VALUE]` | Check the entity graph against the accepted References. | editorial | MCP and CLI |
| `papyrus system analysis create-reindex-assignment --profile VALUE [--config VALUE] [--corpus-key VALUE] [--mode VALUE] [--category-set VALUE] [--category-key VALUE] [--full-corpus] [--override VALUE] [--run-id VALUE] [--biblicus-workdir VALUE] [--profiles VALUE] [--section VALUE] [--actor VALUE] [--output VALUE] [--dry-run]` | Create the Assignment that runs a reindex. | operator | CLI only |
| `papyrus system analysis run-profile --profile VALUE [--config VALUE] [--corpus-key VALUE] [--mode VALUE] [--category-set VALUE] [--category-key VALUE] [--full-corpus] [--override VALUE] [--run-id VALUE] [--biblicus-workdir VALUE] [--profiles VALUE] [--actor VALUE] [--assignee-key VALUE] [--max-runtime-seconds N] [--sync-from-cloud] [--skip-sync-from-cloud] [--dry-run] [--force] [--include-analysis] [--delete] [--sync-s3] [--sync-s3-apply] [--stage VALUE] [--configuration VALUE] [--max-workers VALUE] [--types VALUE] [--use-llm] [--only-missing] [--persist-sidecars 1|true|yes|on|0|false|no|off] [--llm-model VALUE] [--llm-reasoning-effort VALUE] [--progress-every VALUE] [--write-chunk-size N] [--max-count N] [--scan-limit N] [--model VALUE] [--summary-max-tokens N] [--section VALUE]` | Run one analysis profile now. | operator | CLI only |
| `papyrus system analysis run-assignment --assignment VALUE [--run-id VALUE] [--actor VALUE] [--assignee-key VALUE] [--config VALUE] [--biblicus-workdir VALUE] [--max-runtime-seconds N] [--sync-from-cloud] [--skip-sync-from-cloud] [--dry-run] [--force] [--include-analysis] [--delete] [--sync-s3] [--sync-s3-apply] [--stage VALUE] [--configuration VALUE] [--max-workers VALUE] [--corpus-key VALUE] [--types VALUE] [--use-llm] [--only-missing] [--persist-sidecars 1|true|yes|on|0|false|no|off] [--llm-model VALUE] [--llm-reasoning-effort VALUE] [--progress-every VALUE] [--write-chunk-size N] [--max-count N] [--scan-limit N] [--model VALUE] [--summary-max-tokens N]` | Run an analysis Assignment. | operator | CLI only |
| `papyrus system analysis publish-graph-snapshot --corpus-key VALUE --snapshot VALUE [--item-id VALUE] [--max-items N] [--config VALUE] [--biblicus-workdir VALUE] [--json] [--dry-run]` | Publish an extraction snapshot as a graph artifact. | operator | CLI only |
| `papyrus system analysis import-graph-artifact --import-run VALUE [--include-changes] [--chunk-size N] [--max-parallel N] [--fast-apply] [--resume 1|true|yes|on|0|false|no|off] [--checkpoint VALUE] [--json] [--dry-run]` | Import a graph artifact into the site's Concepts and relations. | operator | CLI only |
| `papyrus system cyclotron export-priming --publication VALUE --corpus-key VALUE [--include-unlabeled] [--out VALUE]` | Export a publication's editor labels as priming JSON Lines. | cli | CLI only |
| `papyrus system cyclotron export-examples --classifier reference-link-fit|idea-pack-fit --corpus-id VALUE [--split train|held-out|all] [--held-out-share N]` | Export the decisions people made as labeled examples for a classifier. | editorial | MCP and CLI |
| `papyrus system cyclotron evaluate-promotion --classifier reference-link-fit|idea-pack-fit --corpus-id VALUE --predictions VALUE --store VALUE [--held-out-share N]` | Check whether a trained classifier version may be promoted. | cli | CLI only |
| `papyrus system account plan [--definition VALUE] [--check]` | Read the live AWS account against its definition; report drift. | cli | CLI only |
| `papyrus system account apply [--definition VALUE] [--check]` | Plan the account; this version reports changes and applies none. | cli | CLI only |
| `papyrus system account write-stacks-file [--definition VALUE] [--check]` | Write infra/stacks.json, the deployer's config, from the definition. | cli | CLI only |
| `papyrus system site set-google-secrets [--site VALUE] [--profile VALUE] [--account VALUE] [--region VALUE] [--app-id VALUE] [--branch VALUE] [--client-id VALUE] [--secret-stdin]` | Store a site's Google sign-in client id and secret. | cli | CLI only |
| `papyrus system site check-google-secrets [--site VALUE] [--profile VALUE] [--account VALUE] [--region VALUE] [--app-id VALUE] [--branch VALUE]` | Check a site's Google sign-in client id and secret. | cli | CLI only |
| `papyrus system authority digest --since VALUE [--repo VALUE] [--no-local] [--json]` | List what ran on delegated authority since a time. | operator | CLI only |
| `papyrus system release verify [--site VALUE] [--since-version VALUE] [--checks VALUE] [--json]` | Run the post-release checks; print pass, fail or manual. | operator | CLI only |
| `papyrus system newsroom hold <action> --outputs VALUE [--profile VALUE] [--expect-account VALUE] [--region VALUE] [--json]` | Hold a newsroom for a move, lift the hold, or say whether it is held. | cli | CLI only |
| `papyrus system deployments show [--limit N]` | Show the recent build and deploy jobs. | system read (site admins) | CLI only |
| `papyrus system costs show [--period day|week|month] [--responsibility VALUE]` | Show what the site's AI work has cost this day, week and month. | system read (site admins) | CLI only |
| `papyrus system costs impact` | Show which agents count as paid and whether a week fits the budget. | system read (site admins) | CLI only |
| `papyrus system corpora show [--corpus-key VALUE]` | Show each corpus, its catalog file and whether it matches the records. | system read (site admins) | MCP and CLI |
| `papyrus system config show` | Show the site's deployed configuration and settings. | system read (site admins) | MCP and CLI |
| `papyrus system pages rerender [--dry-run] [--run] [--force-paths N] [--json] [--story VALUE] [--indexes] [--all] [--under VALUE] [--no-invalidate] [--status] [--on-instruction-of VALUE] [--quote VALUE]` | Rebuild pages from the deployed hooks, then purge what was written. | editorial | MCP and CLI |
| `papyrus system pages project [--all] [--listings] [--item-pages] [--reconcile] [--item VALUE] [--unpublished] [--unpublished-items VALUE] [--dry-run] [--only VALUE] [--amplify-outputs VALUE] [--from-dir VALUE] [--out VALUE] [--static-dir VALUE] [--knowledge-dir VALUE] [--allow-deletions] [--bucket VALUE] [--json]` | Project the site's pages from the content store. | operator | CLI only |
| `papyrus system pages inspect [--json] [--story VALUE] [--path VALUE] [--paths VALUE]` | Compare a page's record, its stored page and what the edge serves. | editorial | MCP and CLI |
| `papyrus system pages update-live --story VALUE [--dry-run] [--run] [--force-paths N] [--json] [--verify-seconds N]` | Re-project one Story, purge its pages and check the live page. | editorial | MCP and CLI |
| `papyrus system pages create-renditions [--backfill] [--source VALUE] [--dry-run] [--media-bucket VALUE] [--function-name VALUE] [--identity-pool-id VALUE] [--workers N] [--originals] [--json]` | Create image renditions (sizes) for stored pictures. | operator | CLI only |
| `papyrus system deployments start-rebuild [--reader] [--staging] [--app-id VALUE] [--branch VALUE] [--on-instruction-of VALUE] [--quote VALUE]` | Start an Amplify rebuild of the reader or staging site. | editorial | MCP and CLI |
| `papyrus system deployments upload-preview --dir VALUE [--bucket VALUE] [--prefix VALUE] [--json]` | Upload a built preview folder to the preview bucket. | operator | CLI only |
| `papyrus system config start-spime-history [--on-instruction-of VALUE] [--quote VALUE]` | Record when this site starts showing detailed story history. | editorial | MCP and CLI |
| `papyrus system config set-spime-mode <mode> [--on-instruction-of VALUE] [--quote VALUE]` | Set site-wide story history to off, published or full. | editorial | MCP and CLI |
| `papyrus system config set-publish-approval [--approval required|not_required] [--live-change-note required|optional] [--dry-run] [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Set publish approval and the note a live Story's change needs. | editorial | MCP and CLI |
| `papyrus system config check-access` | Check that the site's GraphQL API and the AWS identity can be reached. | editorial | MCP and CLI |
| `papyrus system config check-schema [--type VALUE] [--fields VALUE] [--field VALUE]` | Check that a GraphQL type has the named fields. | editorial | MCP and CLI |
| `papyrus system content list-published` | List the published articles. | editorial | MCP and CLI |
| `papyrus system content seed-edition [--seed VALUE] [--profile VALUE] [--upload-media 1|true|yes|on|0|false|no|off] [--bucket VALUE] [--dry-run] [--json]` | Seed an edition's content. | operator | CLI only |
| `papyrus system content backfill-body-attachments [--dry-run] [--items 1|true|yes|on|0|false|no|off] [--published-items 1|true|yes|on|0|false|no|off] [--max-scan N] [--json]` | Backfill the body attachments of item versions. | operator | CLI only |
| `papyrus system content scrub-inline-bodies [--dry-run] [--items 1|true|yes|on|0|false|no|off] [--published-items 1|true|yes|on|0|false|no|off] [--max-scan N] [--json]` | Remove inline bodies that are stored as attachments. | operator | CLI only |
| `papyrus system content derive-markus [--file VALUE] [--stdin] [--emit-ir]` | Derive the Markus intermediate form of a Markdown file. | operator | CLI only |
| `papyrus system content import-markus [--content-dir VALUE] [--article-dirs VALUE] [--draft-dirs VALUE] [--aliases-file VALUE] [--image-source-dir VALUE] [--bucket VALUE] [--tenant VALUE] [--no-publish] [--force] [--dry-run] [--rebuild-app-id VALUE] [--rebuild-branch VALUE] [--no-trigger] [--no-check] [--json] [--replace] [--bundle-text VALUE] [--body TEXT] [--on-instruction-of VALUE] [--quote VALUE]` | Import Markus files as items. | editorial | MCP and CLI |
| `papyrus system content export-published [--out VALUE] [--tenant VALUE] [--drafts] [--clean] [--allow-empty] [--bucket VALUE] [--json]` | Export the published items as Markus files. | editorial | MCP and CLI |
| `papyrus system content copy-backend --source-outputs VALUE --target-outputs VALUE [--source-profile VALUE] [--target-profile VALUE] [--expect-source-account VALUE] [--expect-target-account VALUE] [--s3-transfer VALUE] [--s3-workers N] [--models VALUE] [--s3-prefixes VALUE] [--s3-keys VALUE] [--key-field-defaults VALUE] [--stamp-tenant VALUE] [--manifest-dir VALUE] [--apply] [--dry-run] [--json]` | Copy one backend's content to another. | operator | CLI only |
| `papyrus system content convert-bodies [--models VALUE] [--dry-run] [--apply] [--json]` | Convert stored bodies to the current format. | operator | CLI only |
| `papyrus system content adopt-tenant-data --tenant VALUE [--models VALUE] [--rows-of-tenant-stories] [--only-steps] [--apply] [--json]` | Adopt rows written before tenants into a tenant. | operator | CLI only |
| `papyrus system content backfill-tenant-id --tenant VALUE [--models VALUE] [--apply] [--json]` | Stamp the tenant id on rows written without one. | operator | CLI only |
| `papyrus system content clear-tenant-id --ids VALUE [--model VALUE] [--apply] [--json]` | Clear the tenant id of named rows on a site that has no tenant. | operator | CLI only |
| `papyrus system content convert-guideline-files [--apply] [--section VALUE] [--language VALUE]` | Convert the writing guidelines to guideline files, once. | operator | CLI only |
| `papyrus system corpora check-local [--corpus-key VALUE] [--force] [--json] [--config-text VALUE] [--body TEXT]` | Check a corpus's local folder and storage against the steering config. | editorial | MCP and CLI |
| `papyrus system corpora bootstrap-worker [--corpus-key VALUE] [--force] [--json] [--config-text VALUE] [--body TEXT]` | Print what a worker needs to start on a corpus. | editorial | MCP and CLI |
| `papyrus system corpora sync-from-cloud --corpus-key VALUE [--config VALUE] [--include-analysis] [--apply] [--dry-run] [--overwrite-changed] [--json] [--after VALUE] [--on-instruction-of VALUE] [--quote VALUE]` | Copy a corpus from storage to this machine. | editorial | MCP and CLI |
| `papyrus system corpora sync-to-cloud --corpus-key VALUE [--config VALUE] [--include-analysis] [--apply] [--dry-run] [--overwrite-changed] [--json] [--files-text VALUE] [--body TEXT] [--on-instruction-of VALUE] [--quote VALUE]` | Copy a corpus from this machine to storage. | editorial | MCP and CLI |
| `papyrus system site copy --from-api VALUE --corpus-key-map VALUE [--to-api VALUE] [--from-media-bucket VALUE] [--to-media-bucket VALUE] [--models VALUE] [--media-prefixes VALUE] [--skip-media-prefix VALUE] [--owner-map VALUE] [--keep-unmapped-owners] [--region VALUE] [--from-profile VALUE] [--to-profile VALUE] [--apply] [--dry-run] [--verify] [--json]` | Copy a whole site. | operator | CLI only |
| `papyrus system search-document rebuild [--kind stories|references|all] [--corpus-key VALUE] [--no-text] [--write] [--dry-run] [--tenant VALUE]` | Build the search document from the Stories and References that exist. | operator | CLI only |
| `papyrus system content recount-newsroom-summary [--dry-run] [--json] [--output VALUE]` | Recount the newsroom summary from the records. | cli | CLI only |
| `papyrus system content backfill-feed-fields [--dry-run] [--json]` | Write the feed keys on records that predate them. | cli | CLI only |
| `papyrus system content backfill-public-id-claims [--dry-run] [--json]` | Claim the public id of every Story, published or not. | cli | CLI only |
| `papyrus system content list-claims-naming-a-translation [--json]` | List public id claims that record a translation's lineage. | cli | CLI only |
| `papyrus system content migrate-board-stages [--apply] [--json]` | Move Stories off the removed board stages (one time per site). | cli | CLI only |
| `papyrus system content migrate-reference-links [--apply] [--json]` | Fold story-to-Reference see-also links into the Reference link. | cli | CLI only |
| `papyrus system content record-pre-switch-addresses [--dry-run] [--json]` | Record, once, the old address of each Story at the switch to ids. | cli | CLI only |
| `papyrus system pages verify-addresses --site-url VALUE [--json] [--pre-switch-file-text VALUE] [--body TEXT]` | Check that every Story is served at its id address. | editorial | MCP and CLI |
| `papyrus system content backfill-operational-indexes [--dry-run] [--json]` | Write the operational index keys on Assignments and import runs. | cli | CLI only |
| `papyrus system content prune-attachments [--bucket VALUE] [--prefix VALUE] [--dry-run] [--json]` | Remove stored payloads whose owner record is gone. | cli | CLI only |
| `papyrus system messages repair-status [--status VALUE] [--max-scan N] [--dry-run] [--json]` | Give Messages that have no status the active status. | cli | CLI only |
| `papyrus system messages export-legacy-comments --output VALUE` | Export the legacy knowledge comments to a file. | cli | CLI only |
| `papyrus system messages import-legacy-comments --input VALUE [--dry-run]` | Import legacy knowledge comments as Messages. | cli | CLI only |
| `papyrus system messages scrub-inline-content [--message-id VALUE] [--message-kind VALUE] [--max-scan N] [--dry-run] [--json]` | Remove inline content from Messages whose body is stored. | cli | CLI only |
| `papyrus system messages backfill-bodies [--message-id VALUE] [--message-kind VALUE] [--max-scan N] [--dry-run] [--json]` | Store the body of Messages that keep it inline. | cli | CLI only |
| `papyrus system messages backfill-note-bodies [--message-id VALUE] [--assignment-id VALUE] [--tavily-only 1|true|yes|on|0|false|no|off] [--max-scan N] [--dry-run] [--json]` | Store the body of note Messages that keep it inline. | cli | CLI only |
| `papyrus system messages convert-insights-to-notes [--dry-run] [--json]` | Convert legacy insight Messages and relations to notes. | cli | CLI only |
| `papyrus system pages write-home-page-snapshot [--site VALUE] [--site-bucket VALUE] [--out VALUE] [--static-dir VALUE] [--auth user|iam] [--amplify-outputs VALUE] [--dry-run] [--json]` | Write the home page's data file of accepted and recommended References. | cli | CLI only |
| `papyrus system corpora register-catalog-in-batches --corpus-key VALUE [--batch-size N] [--start-batch N] [--max-batches N] [--run-dir VALUE] [--dry-run] [--config VALUE] [--catalog VALUE] [--ingestion-rationale VALUE]` | Register a catalog's References in batches. | cli | CLI only |
| `papyrus system corpora enrich-references-in-batches --corpus-key VALUE [--batch-size N] [--start-batch N] [--max-batches N] [--run-dir VALUE] [--dry-run] [--scan-limit N] [--summary-max-tokens N] [--model VALUE] [--recent-only]` | Run the post-ingestion enrichment over a corpus in batches. | cli | CLI only |
| `papyrus system site create-publication --key VALUE --name VALUE` | Create a publication's corpus if the site has none. | cli | CLI only |
<!-- /generated:commands:system -->

### ideas

<!-- generated:commands:ideas -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Story ideas and what editors decided.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus ideas leads list [--limit N] [--next-token VALUE]` | List the story leads the newsroom's signals found today. | editorial | MCP and CLI |
| `papyrus ideas leads show <id>` | Show one story lead with its References. | editorial | MCP and CLI |
| `papyrus ideas write-digest --publication VALUE [--since VALUE] [--status VALUE] [--max-references N] [--excerpts] [--out VALUE] [--json]` | Digest recent References by section and label into a local file. | cli | CLI only |
| `papyrus ideas generate-from-digest --publication VALUE [--digest VALUE] [--since VALUE] [--status VALUE] [--excerpts] [--max-references N] [--max N] [--store items|json] [--feedback VALUE] [--model VALUE] [--dedupe-threshold N] [--max-cost-usd N] [--story-days N] [--out VALUE] [--report VALUE] [--json]` | Write private story ideas from a digest and file them. | cli | CLI only |
| `papyrus ideas generate-from-trends --site VALUE --snapshot VALUE [--store items|json] [--dry-run] [--max N] [--trend-config VALUE] [--exclude-host VALUE] [--model VALUE] [--dedupe-threshold N] [--max-cost-usd N] [--story-days N] [--out VALUE] [--report VALUE] [--json]` | File ideas from a weekly knowledge snapshot's trends. | cli | CLI only |
| `papyrus ideas generate-from-monitors --site VALUE [--corpus-key VALUE] [--limit N] [--since VALUE] [--status VALUE] [--store items|json] [--dry-run] [--exclude-host VALUE] [--packs-only] [--single-only] [--model VALUE] [--dedupe-threshold N] [--max-cost-usd N] [--story-days N] [--out VALUE] [--report VALUE] [--json]` | File a cited idea for monitored References that have none. | cli | CLI only |
| `papyrus ideas convert-old-proposals [--write] [--json]` | Move open story-draft Proposals to Stories at the idea stage. | cli | CLI only |
| `papyrus ideas export-decisions` | Export editors' accept and decline decisions as JSON Lines. | editorial | MCP and CLI |
| `papyrus ideas choose-for-sections [--section VALUE] [--all-sections] [--recent-section VALUE] [--recent-site VALUE] [--max-new-stories N] [--per-days N] [--again] [--model VALUE] [--dry-run] [--json]` | Select Stories for a feed or page by the site's signals. | cli | CLI only |
<!-- /generated:commands:ideas -->

### topics

<!-- generated:commands:topics -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Topic analyses by Section and period.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus topics model [--section VALUE] [--period week|month|quarter|year] [--from VALUE] [--to VALUE] [--sample N] [--seed VALUE] [--dry-run]` | Start a topic analysis of a scope and period, or preview it. | editorial | MCP and CLI |
| `papyrus topics list [--run VALUE] [--section VALUE] [--period week|month|quarter|year] [--from VALUE] [--to VALUE] [--sample N] [--seed VALUE] [--uncovered]` | List an analysis's topics with counts, direction and examples. | editorial | MCP and CLI |
| `papyrus topics context [--run VALUE] [--section VALUE] [--period week|month|quarter|year] [--from VALUE] [--to VALUE] [--sample N] [--seed VALUE]` | Place the pending References into an analysis's clusters. | editorial | MCP and CLI |
| `papyrus topics show <id> [--run VALUE] [--section VALUE] [--period week|month|quarter|year] [--from VALUE] [--to VALUE] [--sample N] [--seed VALUE]` | Show one topic: keywords, trend window and example References. | editorial | MCP and CLI |
| `papyrus topics members <id> [--run VALUE] [--section VALUE] [--period week|month|quarter|year] [--from VALUE] [--to VALUE] [--sample N] [--seed VALUE] [--limit N] [--next-token VALUE]` | List the sampled References that belong to one topic. | editorial | MCP and CLI |
| `papyrus topics fit --run VALUE` | Fit a recorded topic analysis by hand. | operator | CLI only |
<!-- /generated:commands:topics -->

### editions

<!-- generated:commands:editions -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Plan an edition, dispatch its work and purge old ones.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus editions plan --date VALUE [--slug VALUE] [--section-budgets VALUE] [--section-targets VALUE] [--top-desks VALUE] [--slots N] [--ratio VALUE] [--max-assignments N] [--rotating-sections VALUE] [--focus-categories VALUE] [--track-lenses VALUE] [--context-profile VALUE] [--target-system-type VALUE] [--category-key VALUE] [--corpus-key VALUE] [--output VALUE] [--signal-report VALUE] [--dry-run] [--json]` | Plan an edition from the section budgets and the signals. | editorial | MCP and CLI |
| `papyrus editions dispatch-research --date VALUE [--slug VALUE] [--section-budgets VALUE] [--section-targets VALUE] [--top-desks VALUE] [--slots N] [--ratio VALUE] [--max-assignments N] [--rotating-sections VALUE] [--focus-categories VALUE] [--track-lenses VALUE] [--context-profile VALUE] [--target-system-type VALUE] [--category-key VALUE] [--corpus-key VALUE] [--output VALUE] [--signal-report VALUE] [--dry-run] [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Create research Assignments for an edition. | editorial | MCP and CLI |
| `papyrus editions dispatch-reporting --date VALUE [--slug VALUE] [--section-budgets VALUE] [--section-targets VALUE] [--top-desks VALUE] [--slots N] [--ratio VALUE] [--max-assignments N] [--rotating-sections VALUE] [--focus-categories VALUE] [--track-lenses VALUE] [--context-profile VALUE] [--target-system-type VALUE] [--category-key VALUE] [--corpus-key VALUE] [--output VALUE] [--signal-report VALUE] [--dry-run] [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Create reporting Assignments for an edition. | editorial | MCP and CLI |
| `papyrus editions purge --mode edition-only|edition-and-items [--edition VALUE] [--all] [--dry-run] [--json] [--confirm] [--on-instruction-of VALUE] [--quote VALUE]` | Delete one edition or all of them, with or without their items. | editorial | MCP and CLI |
<!-- /generated:commands:editions -->

### videos

<!-- generated:commands:videos -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Render narrated videos from articles and attach them.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus videos render --article VALUE [--theme VALUE] [--from-article] [--provider VALUE] [--probe-only] [--edition-overview]` | Render one article's video, in the dark and light themes. | cli | CLI only |
| `papyrus videos render-lead-stories [--slug VALUE] [--theme VALUE] [--jobs N] [--from-article] [--provider VALUE] [--dry-run] [--probe-only]` | Render the videos of the site's lead stories. | cli | CLI only |
| `papyrus videos attach --article VALUE` | Upload a rendered video and attach it to its article. | cli | CLI only |
<!-- /generated:commands:videos -->

### readers

<!-- generated:commands:readers -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

Reader proposals, the votes on them and reader feedback.

| Command | What it does | Lane | Where |
| --- | --- | --- | --- |
| `papyrus readers file-proposal --kind VALUE --title VALUE [--summary VALUE] [--source VALUE] [--json] [--signals N] [--target VALUE] [--body-file-text VALUE] [--body TEXT]` | File a proposal readers can vote on. | editorial | MCP and CLI |
| `papyrus readers list-proposals [--state VALUE] [--json]` | List proposals, newest first. | editorial | MCP and CLI |
| `papyrus readers show-proposal <proposal-id> [--json]` | Read one proposal with its history and flags. | editorial | MCP and CLI |
| `papyrus readers move-proposal <proposal-id> --to VALUE [--reason VALUE] [--result VALUE] [--json]` | Move a proposal to another state. | editorial | MCP and CLI |
| `papyrus readers approve-proposal <proposal-id> [--reason VALUE] [--json]` | Approve a proposal that is in editor review. | editorial | MCP and CLI |
| `papyrus readers decline-proposal <proposal-id> [--reason VALUE] [--json]` | Decline a draft or a proposal in editor review. | editorial | MCP and CLI |
| `papyrus readers override-proposal <proposal-id> --result approved|declined --reason VALUE [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Decide against the community's vote, with a public reason. | editorial | MCP and CLI |
| `papyrus readers pin-proposal <proposal-id> [--json]` | Pin a proposal so it is shown first. | editorial | MCP and CLI |
| `papyrus readers unpin-proposal <proposal-id> [--json]` | Unpin a proposal. | editorial | MCP and CLI |
| `papyrus readers hold-proposal <proposal-id> [--json]` | Hold a proposal so it cannot move. | editorial | MCP and CLI |
| `papyrus readers release-proposal <proposal-id> [--json]` | Release a held proposal. | editorial | MCP and CLI |
| `papyrus readers exclude-votes <proposal-id> --rule VALUE [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Leave a group of votes out of a proposal's count. | editorial | MCP and CLI |
| `papyrus readers restore-votes <proposal-id> --exclusion VALUE [--json] [--on-instruction-of VALUE] [--quote VALUE]` | Count the votes an exclusion left out again. | editorial | MCP and CLI |
| `papyrus readers list-vote-alerts [--json]` | List proposals whose votes need an editor's look. | editorial | MCP and CLI |
| `papyrus readers publish-proposals [--json]` | Run the reader snapshot that publishes the proposals. | cli | CLI only |
| `papyrus readers export-feedback [--since VALUE]` | Export reader comments and their ratings as JSON Lines. | editorial | MCP and CLI |
<!-- /generated:commands:readers -->

