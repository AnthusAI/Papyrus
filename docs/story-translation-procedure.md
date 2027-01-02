# The Story translation procedure

`papyrus.story.localize` (PPY-843a7c) translates one published Story into one language per run. The translator is an agent (PPY-ca4f1e): it drafts the changed
blocks, is shown what the checks and the bilingual judge find, revises, may dismiss a finding it judges wrong (with a reason), and decides itself when the translation is
done ([the translator's loop](#the-translators-loop)). The result is an unpublished version of the Story's localization. No translation is ever held or failed, because nobody in-house can review
Spanish or Chinese, and the run never publishes: the result is published by a person, or by the site's own switches for it (`--publish-clean`, translate on publish) ([Publishing a translation](#publishing-a-translation)). Plan: [multilingual publishing](plans/multilingual-publishing.md). Design notes: the procedure stages, budgets and evaluation from the
2026-11-13 design (sections 3.1 to 3.9), with Ryan's decisions of that day.

## The record model

- Every Item version has `language` (BCP 47, Humanus spelling: `en`, `es-419`, `zh-Hans`) and `languageGroupId` (the primary Story's lineage; on a tenant backend the stored row carries the tenant prefix, `machines-on-machines#{lineage}`, which readers remove with `bare_group_id` before comparing it with a lineage).
- A localization is a sibling lineage `{primaryLineageId}--{language}`. The primary's own id may contain `--` (a Story with a long headline gets an id that ends
  `--{16-character hash}`, and its Spanish translation is `...--{hash}--es-419`): the id is never parsed. Whether a row is a translation is read from the row,
  a `languageGroupId` that is another lineage than its own (`is_localization_of`, `translation_original`), and a translation is refused as the source of a
  translation by that test. The derivation is one-to-one because a language tag never contains `--`; `localization_lineage_id` refuses one that does. Ids made
  before this rule (`{slug}--es`, `{slug}--zh`) are unchanged: there is nothing to migrate. Each version names the primary version it came from
  (`sourceLineageId`, `sourceVersionNumber`, `sourceContentHash`) and has `syncState`.
- A translation has no board stage until it is published, and it is never a card of its own on the board (Ryan, 2026-12-12): the board shows one card for each language group, the original (the row whose lineage is its own `languageGroupId`), with a badge for each language (`es-419 ✓ published`, `zh-Hans • draft`) and a Localizations section in the Story's detail view (language, stage, status, last change, a link that opens it). The badges are read for the shown cards in batched requests of the `languageGroupId + language` index (25 groups to a request). The section's Translate action asks for a translation in one of the site's enabled languages through the Stories operation `localize` (the one `papyrus stories localizations create` and the MCP tool run, through the `storyCommand` field as the signed-in person): only a published Story, only an enabled language, and only a site with its translation automation, each refused in the operation's own words; it writes the request, and the request asks for the clean translation to be published when the site's `languages.auto.publish` is on (a translation waits for nobody; the run itself never publishes). An existing translation opens for editing from its Open link. `papyrus stories list` groups the same way (`--include-translations` lists every language version). Spec: `features/newsroom-board-localizations.feature`, `features_backend/stories/story-list-language-groups.feature`.
- Its address (`slug`) is drafted once, at its first version, by the language's slug policy (`languages.slugs`: `translated` for Spanish, `characters`
  for Chinese; [serving](multilingual-serving.md#unicode-addresses)) and kept by every later version; `papyrus stories update` changes it before the
  first publish. It carries the original's stored pictures (each version copies the original's media rows for the pictures its text names), so the
  publish check that every picture is present passes.
- Its provenance is a ModelAttachment on the version (role `localization_provenance`): source, models, prompt version, Humanus, language pack,
  policy pack and glossary versions, every turn of the agent (`rounds`: the findings it was shown, its revisions, its dismissals with their reasons, its summary; `agent`
  holds the revisions, the dismissals, the summary and the wording of a person it replaced), per check how many findings it was shown and dismissed (`evaluation`), findings by category and severity, cost by purpose and the prediction, outcome, the
  alignment (each block's source block, owner, pinned flag, text and the findings dismissed for that text) and the checklist steps it proves, which the run also writes as the language's own checklist rows (see [Publishing a translation](#publishing-a-translation)).

## Setting a site up, and starting a run

A site needs four things before a run starts; none is an Automation, a monitor or a router publication.

1. **The language is enabled**: `papyrus guidelines set-languages --enable es-419` (add `--dry-run` to see it first) puts it in `languages.enabled` of the editorial check settings and imports its starter policy packs; it stays out of `languages.public` until the owner decides (`--set-public`). The command prints the next steps below as commands.
2. **The procedure is registered once**, under the key `SITE.story-localize` where SITE is the site's host (`newsroom.example.com.story-localize`). Register it again
   after a release that changes `procedures/newsroom/story_localize.tac` (the procedure's input is checked against the registered version):

   ```sh
   papyrus --auth iam procedures register --file procedures/newsroom/story_localize.tac --key SITE.story-localize --dry-run --json
   papyrus --auth iam procedures register --file procedures/newsroom/story_localize.tac --key SITE.story-localize
   ```
3. **The language's guidelines are saved** (by an admin, once; a translation reads only what the site saved, and a site with none translates with no glossary and no register note):
   - the starter glossary overlay, `src/papyrus_content/data/glossary/<language>.json` (for `es-419`: `AI` is `IA`, `computer` is `computadora`, Paris is París, and so on). The translator is
     told the entries that occur in each block and the faithfulness check verifies them:
     `papyrus guidelines save-revision --kind glossary --language es-419 --body-file src/papyrus_content/data/glossary/es-419.json --reason "Starter glossary" --version-id none`;
   - the language's register in a `writing` overlay (`--kind writing --language es-419`, field `tone`): which form of address the reader gets. Humanus's `word-choice-es-419` pack sets
     none (it only lists words that differ from Spain's), so the site decides; an unsaved overlay leaves the model free to pick tú or usted, call to call. Machines on Machines uses
     usted ("Lea la fuente"), the neutral form of the Latin American press.
4. **The model key** is available to the run: `OPENAI_API_KEY` in the process that starts it, or the site's SSM parameter named with `--openai-key-parameter`
   (read with the operator's AWS credentials and never printed).

`LocalizationRequest` (id `{languageGroupId}#{language}`) is the desired-state record: the newest published source version to translate. One command writes it
and starts the run:

```sh
papyrus stories localizations create LINEAGE --language es-419 --dry-run             # the plan: blocks to translate, glossary terms, predicted cost
papyrus --auth iam stories localizations create LINEAGE --language es-419 [--ceiling-usd 1] [--procedure KEY] [--openai-key-parameter SSM_PARAMETER]
papyrus stories localizations create LINEAGE --language es-419 --automation SITE.story-localize   # the site's runner starts it instead (needs the site's router publication to carry openaiKeyParameter: docs/automations.md#where-the-router-config-lives)
```

- **Without `--automation`** (the way a person or an agent asks for one translation) the command runs the registered procedure in its own process through the
  procedure runner's code (`procedure_runner.run_procedure_request`, `localize/start.py`): the procedure's published version is loaded from the site, a
  ProcedureRun records its status, model usage, cost and output, and a child process executes it with every tool real, signed as the operator, so it needs
  `--auth iam`. The command waits for the run and prints the run id, status, cost and the procedure's output. A failed run exits non-zero; the same command
  again continues from its finished stages.
- **With `--automation ID`** the site's runner starts the run, as it does any procedure of a monitor automation (`docs/automations.md`), and
  `papyrus procedures runs list --id ID` follows it.
- `--procedure KEY` names the registered procedure when it is not `SITE.story-localize`. The procedure's earlier ProcedureRuns, found through that key (or the
  automation's `procedureKey`), give the cost prediction; a `--dry-run` with neither names no procedure and predicts from no history.

A run with no request, or for an older source than the request names, stops before any model call. The run records its outcome on the request (`saved`,
`waiting` for budget, `failed` when the machinery failed (the model service, an unusable answer; the run starts again and continues from its stored turns), `stopped`, `unchanged`; `published` once the translation is live; there is no `held`), unless the request has moved on to a newer source meanwhile: a run
checks the request again before it saves, and a Story republished while it worked leaves the older run saving nothing (the newer request has its own run).
The procedure's inputs are snake_case (`story`, `language`, `ceiling_usd`, `source_version`, `run_key`, `automation_id`, `procedure_key`): an automation's run
accepts no other spelling ([automations](automations.md)), so register the procedure again after upgrading from a release that used camelCase.

**A run through an automation needs the translate agent.** The site's translation automation (`SITE.story-localize`) must be adopted as `translate` and the agent's rung set to `draft` (`core/translate.yaml`; [releasing](releasing.md#the-translation-agents-definition)); otherwise every run ends `nothing` with the reason `not_adopted` or `rung_off`.

## Translating the whole site

`papyrus stories localizations create --all` translates every published Story that has no up-to-date translation, in one language or all of them:

```sh
papyrus stories localizations create --all --language es-419 --dry-run                       # what remains, with the predicted cost; writes nothing
papyrus --auth iam stories localizations create --all --language es-419 --publish-clean       # run them here, publish the clean ones
papyrus --auth iam stories localizations create --all --all-languages [--concurrency 3] [--ceiling-usd 1] [--openai-key-parameter SSM_PARAMETER]
papyrus stories localizations create --all --language es-419 --automation SITE.story-localize [--publish-clean]   # queue them for the site's runner
papyrus stories localizations create --all --all-languages --updated-since 7d [--updated-before 2026-11-17] --dry-run   # only Stories updated in a range
```

- **What remains** (`localize/backfill.py`) is found without a read per Story: one paged listing of the published summaries (each has its language, its
  language group and the source text's hash) and one listing of the `LocalizationRequest` records. A Story written in the primary language (not a
  translation, not marked do not localize) has an up-to-date translation in a language when the record there names this very text and its state is
  `saved`, `unchanged` or `published`. A record for older text, a run that `failed`, `stopped`, is `waiting` for budget or
  never started (a `started` record older than an automation's longest run), and a Story with no record are remaining work. So is a translation an older release held: `held`
  is no state of a request any more (the index is not read for it, so such a request is no record at all) and a version saved with the outcome `held` is not a finished translation, so
  every one of them is planned as to do and ends with a translation the agent declared done. Running the command again does only that. When the record names this very text but does not say its run finished (`wanted`, `started`, `failed`, `stopped` or `waiting`: a run that ended, for example on a reset connection, after saving and before
  writing its outcome, or a request written again and not yet run), the survey reads that one translation: if it was made from exactly this text and its
  run saved it and an agent was shown every finding of its text, the row is up to date.
  **A translation no agent reviewed is remaining work too**, whatever its record says: a version saved from a kept draft (the English unchanged, so no block was translated) with findings that
  did not block, by a release that ran no agent for it, has findings no agent ever saw. The version records whether its agent saw them (`metadata.localization.agentReviewed`, and `agent.reviewed` in its provenance); one saved before that was
  recorded counts as reviewed when its provenance says its run took a turn or had no finding left, and a version with no provenance record at all (the pipeline before the agent loop) was never reviewed. A run key that already finished stands for the run only when its saved translation was reviewed, so a re-queued unreviewed version runs again even when the procedure version in the key has not changed. A person's copy is never planned again. The survey reads the version row of each Story that has a finished request (one read of its lineage through the index, never a scan) and plans the ones that were not reviewed, so nothing is migrated and no list of Stories is kept.
  The same transient-failure rule covers every read of the command, including the downloads and uploads of the attachment store: a read is sent again with a growing pause on a reset connection, a timeout or a data-store
  timeout, up to five attempts, and a failure that persists is that row's `cannot be planned` reason (or `failed`) with its real message.
- **`--updated-since DATE` and `--updated-before DATE`** keep only the Stories whose source text was updated in a range, for every mode: a dry run, a run in
  this process, `--automation` queueing and `--publish-clean`. A DATE is an ISO date or datetime in UTC (`2026-11-10`, `2026-11-10T06:00:00Z`; a date alone is
  midnight UTC; an offset is converted) or a duration counted back from now (`7d`, `36h`, `1w`). The start is included and the end is not; either may be
  given alone. A malformed value, a duration of zero, or a start that is not before the end is refused before anything is read or written, and the flags are
  refused without `--all`. A Story's source text was **updated when its current published version was published**: the `versionPublishedAt` of its published
  summary, which every publish of a new version sets and which the survey already reads, so the range costs no extra read. It is not `publishedAt`, the
  first publication, which never moves and says when a Story appeared. That is the time that made a translation stale, so a Story translated at its current text
  is still listed (as `up to date`) when it is in the range. A Story with no `versionPublishedAt` cannot be dated and is left out; the output counts them. A range
  that holds no Story prints `No published Story was updated ...: nothing to translate` and does nothing. Because the range narrows the survey itself,
  `--publish-clean` publishes a saved translation only when its Story is in the range: a translation saved earlier for a Story outside it stays unpublished
  until a run without that range (or `papyrus stories publish --id VERSION_ID`) publishes it.
- **In this process** (the default; needs `--auth iam`) each remaining Story is requested and run through the registered procedure exactly as
  `papyrus stories localizations create --story` does, `--concurrency` at a time (default 3; each run mostly waits for the model). One line per Story and language:
  `saved`, `failed` (its reason; the others go on), `stopped` (a run that waits for budget), `up to date`, `published`, `not published`, with the run's
  cost, and a totals row. The command exits non-zero when a run failed and says to run it again; a failed run continues from its finished stages. The
  cost ceiling is the one of the single command (`--ceiling-usd`) and the learned band of the language (no fixed cap).
- **`--publish-clean`** publishes through `publish_item`, the ordinary path, and builds the page: only translations whose run saved
  (`metadata.localization.outcome` is `saved`), that are not already live at that text, in a language the site writes in, and only while the original is
  still published at the very text they were translated from (`localize/publish.py`, one rule for this command and for translating on publish). A version an older release
  held is never published by a machine; the site's approval gate and the public-language gate apply as to any publish. It also publishes
  translations saved by an earlier run that nobody published.
- **`--dry-run`** reads the procedure's measured runs once (the procedure of `--procedure`, `--automation`, or `SITE.story-localize`) and prints each remaining
  Story's predicted cost from this language's median cost per source character; a language with no measured run has no prediction and the row says so.
- **`--automation ID`** writes the records `wanted` with the automation and the publish choice and returns; the site's dispatcher (below) starts and
  publishes them. Without the release's backend deployed nothing starts them: say so before queueing.

## Translating on publish

A site can translate every Story into every enabled language, and publish the clean results, when a Story is published or republished. It is off until the
site's `languages` setting says so (`docs/multilingual-serving.md`):

```sh
papyrus guidelines set-languages --auto on --auto-automation SITE.story-localize       # publish: true unless --auto-publish off
papyrus guidelines set-languages --auto-publish off                                    # save translations for a person to publish
papyrus guidelines set-languages --auto off                                            # the automation and the publish choice stay stored
```

`languages.auto` is `{"enabled": true, "automation": "SITE.story-localize", "publish": true}`. It needs the site's translation procedure registered and an
Automation that runs it (`papyrus procedures create-automation --id SITE.story-localize --title "Translate a Story" --monitor MONITOR --publication PUBLICATION
--procedure SITE.story-localize`, [automations](automations.md); the router publication supplies the endpoint and model key), exactly as `--automation` needs.

The mechanism, once per change and without a table read per change:

1. **The publish writes the desired state.** When a Story written in the primary language is published (the one funnel every publish path ends in:
   `publishing.publish_item`, which the console, the command line, a schedule and an import all call, so the request does not depend on which of them
   published), `localize.auto.request_translations` writes one
   `LocalizationRequest` per enabled language other than the primary: the newest published source version, `automationId`, `publish`, state `wanted`.
   A record already naming the same text asks for nothing again (unless its run `failed` or `stopped`); a newer publish overwrites the record (coalescing). A
   translation, a Story in another language and a Story marked do not localize request nothing. Every outcome is
   logged as one JSON line on stderr: `papyrus_translations_requested` (with the request ids), `papyrus_translations_skipped` (with the reason: off, a
   translation, not a Story, another language, do not localize, a different version is live, every language already requested) or
   `papyrus_translation_request_failed` (with the cause). A failure to write never fails the publish; `papyrus stories localizations create --all` writes what is missing.
2. **The dispatcher reacts on the site's runner.** A DynamoDB stream on `LocalizationRequest` invokes the `localization-dispatch` function
   (`amplify/functions/localization-dispatch`, deployed with the site's backend; not wired on a shared stack). It reads the waiting records through the
   `localizationRequestsByState` index (state `wanted`, oldest first, never the table), claims each with a conditional write (`wanted` to `started`) so
   overlapping batches never start one run twice, and starts it through the automation by the same code as Run now: the automation's `enabled`, timeout and
   `maxConcurrent` apply and the router's publication supplies the model key. At the limit the rest stay `wanted` and the next run to end starts them; its own
   put-back does not wake it. A record naming no automation is a person's in-process run and is left alone (when such a run stops at its time window and puts its request back,
   the request is given the site's `languages.auto` automation so the dispatcher continues it; with none, it ends `waiting` and says so); one naming an automation that does not exist is
   `failed` with that reason.
3. **The run** is the registered procedure as ever (draft, check, the translator's loop, save). No translation is held and no review request is raised.
4. **Clean results publish.** When a record becomes `saved` and `publish` is set, the dispatcher has the content-actions function publish it (task
   `publish-localization`) through `publish_item_action`, the console's publish: `localize.publish.publishable` allows it only while the language is
   enabled, the original is still published at the text the request names, the run saved it and it is not live already. A refusal of the publish
   itself (the site's approval gate) is written on the request's `reason` and is not retried. The language's `public` setting still decides whether the
   published translation has a page.

Each record answers "where does the Spanish translation of this Story stand" (`wanted`, `started`, `saved`, `waiting`, `failed`, `stopped`, `published`).
After the release is deployed to a site: register the procedure again (its inputs are renamed), create the automation, then `--auto on`. Turning it on does not
translate Stories already published: run `papyrus stories localizations create --all --publish-clean` once.

## Stages

1. **collect**: the published primary version, the previous localization and its alignment, the glossary entries for the language and section
   (`translation_glossary`), the language's copy-edit pack, the language overlays' register notes, earlier runs' spend; the run key.
2. **budget**: the cost predicted from this language's measured runs (`localize/budget.py`: median cost per source character; Tukey's upper
   fence as the outlier band once four runs exist). The prediction and the band are recorded to learn from and never stop a run. A caller's ceiling (`--ceiling-usd`) is the run's budget: when the prediction is above it the run waits before any model call.
3. **draft**: only the blocks whose source changed. The blocks are the title, the dek, the front matter's reader-facing texts (`blurb`, `imageAlt`: kinds `field:blurb`, `field:imageAlt`, saved back into the translation's front matter; references and picture paths stay as written) and the body's blocks. Link targets, URLs, citations, code and every directive attribute except `alt`, `caption`
   and `title` are replaced by placeholders and put back by the system, so a translator never sets a link target or a credit.
4. **first checks**: each translated block is checked against its English: the Humanus `translation-faithfulness` parity rules, the bilingual judge (GPT-6 Luna through Humanus's judge hook, two passes per block, quotes verified by code) and the language's own copy-edit policies (typography, translationese, AI-writing tells, house words, Spanish initialisms, and the formal imperative when the site's overlay chose `usted`). Repairs with a certain fix (a `replacement`) are applied by code and checked again; so are emphasis that would not render (the punctuation moves outside the closing marker) and a soft line break: where the English has a single newline inside a paragraph and the translator wrote a blank line (which makes a second paragraph), code joins them with the same single newline, on machine-owned blocks only. It does this only when the alignment is certain: the same number of lines, the same kind of line (prose, directive or fence, list item, heading, quote) and every blank line of the English a blank line of the translation. Otherwise the block is left as written and the structure check finds it. The prompts also say to keep single newlines as single newlines, to write a link as `[text]⟦n⟧` with nothing between the bracket and the placeholder, and never to write the text a placeholder stands for (`PROMPT_VERSION` `localize-prompts-6`). A translator's slip with exactly one right reading is repaired by code before the placeholders are checked (`blocks.Protected.repair`): a target placeholder a space, a fullwidth bracket or a punctuation mark away from its link text is moved against it, and a held part (a citation, a link target) the model wrote out beside its own placeholder, or in place of it when it occurs once, goes back to being the placeholder. A held part that is plain words (a credit's name) is not treated as written out when the same words stand elsewhere in the block: a video's caption names the person its credit names, which stopped the run for "Well, that launch went sideways..." on 2026-12-03. Anything less certain is refused as before and the block is asked again, now with the model's own refused answer (held parts masked) shown to it, and every retry is its own request, never the previous one answered again from the stored stage (the third attempt used to replay the second). A block still unusable after the attempts fails the run; nothing degraded is saved.

A translation saved the ordinary way (`papyrus stories save-revision`, the editor) keeps its alignment: `save_story_version` gives every new version of a translation the previous provenance with the new text, the blocks a person changed owned by the person and pinned. A person's version found with no provenance record (saved by an older release) has its alignment read back from its own text (`record.derived_alignment`): one to one with the blocks of the English version it names, every translated block the person's and pinned; when no English version lines up the run says so and the copy is imported again (`papyrus stories import-translation`).
5. **the loop**: [the translator's loop](#the-translators-loop), until the agent's `done` is accepted.
6. **record**: the new unpublished version, its provenance, and the advice on the English version (`metadata.translationAdvice`) for stock phrasing
   the copy edit found in the translation that the English block has too. The whole assembled body is checked against the English with the structure, link and directive rules; that check is a tool of the loop (`check_document`) and the last word of `done`.

Every stage's result is stored (ModelAttachment role `localize_stage` on the source version), the agent's turns included, so a run that fails or waits continues from its stored
turns; the same run key started again calls no model and saves nothing. A failure of the machinery (the model service cannot be reached, an answer that cannot be used) fails the run with its reason and the runner starts it again; no other model is tried.

The model calls (the draft, the judge and the agent's turns) are made in the procedure's tool by one client (`localize/models.py`), because the judge is a Python callable for Humanus;
their usage is reported to the runner (`model_usage`), so the run's cost counts them.

## The translator's loop

PPY-ca4f1e, Ryan 2026-11-29: "A 'hold' is a failure to localize." Machines on Machines had 49 translations held (24 Chinese, 25 Spanish) with 101 flag review requests that nobody could
answer: approved glossary forms not used, name checks that fired on heading words, judge findings about shades of meaning, a cent above the cost band, and a few real errors. The run
is now a cyclic, iterative ReAct agent (`localize/engine.py`): the translator model (the one configured in `LocalizeModels`) is the agent, and the deterministic checks and the
bilingual judge are its tools and its feedback. Spec: `features_backend/translation/story-localize.feature`; unit tests: `localize/engine_test.py`.

The agent is first shown its draft of each block next to the English (with placeholders for what code keeps), the findings the first checks made, the glossary entries that occur in
those blocks, the findings about the whole text, and any wording of a person that its English replaced. Then, each turn, it calls tools and reads their results:

| Tool | What it does |
| --- | --- |
| `check(blocks)` | The checks and the bilingual judge on the named blocks (an empty list is every block). Returns each finding with an id, its rule, its severity, its message, whether it is `blocking` (an error-severity faithfulness finding, or a finding of a rule measured right about nine times in ten in that language) and whether it is `mustFix`. Certain repairs by code are applied first and reported. |
| `check_document()` | The whole translated text against the English: structure, links, citations, code and image or figure directives, each finding with the block it is in. |
| `revise(block, text)` | The whole new text of one machine-owned block. A text that loses, repeats or invents a placeholder is refused with the reason. The block's dismissals end (they were for the earlier text). |
| `dismiss(finding, reason)` | The agent judges a finding wrong for this text and says why ("House there is the legislative body, an ordinary word in a heading"; "150 万 is 1.5 million"; "the glossary form is present"). The dismissal and its reason are recorded in the provenance and stand while the block's text does. |
| `done(summary)` | The agent judges the translation finished. |

**Done is checked.** On `done` the code runs every check again on every block and the whole text. A finding that blocks and was neither fixed nor dismissed goes back to the agent as
its next observation, and the loop goes on. **What cannot be dismissed** (`engine.INVARIANT_POLICIES`): a finding of the rules `links`, `citations`, `code`, `directives` and `structure`: a
dropped or changed link target, a missing or misplaced image or figure directive, a changed protected attribute, a block that gained or lost a paragraph. The agent must fix those. Findings about the whole
text have no dismissal at all. Advice (a finding that does not block) may be acted on and never holds `done` back.

**Every finding is shown to the agent.** The loop runs when any machine-owned block has a finding, blocking or not, that no agent has been shown for its current text; a block kept from an earlier version counts as reviewed only when that version's agent was shown its findings (`agent.reviewed` in its provenance, which a kept block carries while its English is unchanged). It is skipped only when there is no finding at all or when the earlier version's agent already reviewed the text. A `done` that comes before the agent has seen the findings of a block it revised is answered with them (`unseen`) and accepted on the next `done`: the agent may leave them, it must have seen them.

**No number of rounds.** The loop ends when `done` is accepted, when the run's budget is reached, or when the runner's time window is nearly used. The caller's ceiling pauses the run (`outcome: waiting`, nothing saved); every turn is stored, so the run
resumes where it stopped when it is started again (the site's own budget is the runner's spend stop: a paid wake at the budget waits for the next cycle and is released, `spend_stop.py`). Cost above the prediction band is recorded, never a reason to stop.
**The runner's time window.** The runner stops a procedure's process after the automation's `timeoutSeconds` (840 by default). It puts that moment in the child's environment (`PAPYRUS_RUN_DEADLINE`, seconds since the epoch, for every run), and the tool passes it into the run (`deadline`). Before each turn the run compares the time left with the longest step it has seen in this process (the draft and first checks, or a turn with its checks): when no more than that is left it stops itself with every turn stored, puts its request back to `wanted` with a new `requestedAt` (`desired_state.requeue`: the automation and the publish choice stay), and ends `waiting`, not failed. The change wakes the dispatcher, which starts the next wake of the same automation; that run replays the stored turns without a model call and continues. A wake that has made no model call yet always goes on, so every wake makes progress. No number of seconds is typed into the run. If the automation has `maxConcurrent` and is at it, the request stays `wanted` until a run ends or `localize --all` starts it. A run started in this process by a person without an automation is put back to `wanted` the same way and is continued by running the command again.
**Cost is recorded as it happens.** Each model call of a run is also written to a log the runner names for the child (`PAPYRUS_MODEL_USAGE_LOG`, `model_usage.record`); when the runner has to stop a child or it leaves no result, the runner reads the log, so the run's cost counts every call and never reads unknown.

A turn that makes no tool call is a failure of the machinery: the run fails and the runner starts it again from the stored turns.

**The outcome is always the translation the agent declared done**: `saved`, with the agent's summary as its reason. No `held` outcome, no `failed` outcome for a translation, and no `localize-*` review request. The
provenance records every round: the findings shown, the revisions (the block before and after), the dismissals with their reasons and the summary. `evaluation` counts, per check, the findings the agent was
shown and dismissed, and a later correction records on each block it changes the dismissals that block carried (`voidedDismissals`); `localize/dismissals.summarize` adds these up per check and language
so a check that is often dismissed, or whose dismissals are overruled, is visible (PPY-d130d5).

**Blocks a person corrected.** A block of a person (`owner: human`, pinned) is never sent to a model and never changed while its English is unchanged. When its English changed, the agent is shown the conflict (`personsReplacedWording`)
and translates the new English for that block; the person's replaced wording is recorded in `provenance.agent.replacedHumanWording` (and the version history keeps their version). A block corrected by an agent
(`correct-translation --author-kind agent`) is the machine's: the run may rewrite it when the English under it changes.

**Migration.** A request an older release left `held` is no state any more: `localize --all` plans every translation whose last outcome was `held` as to do. Saving a version closes every open flag an older release raised on its lineage, not only the replaced version's: the successive older runs of one Story each raised their own
(`localize-<first 24 characters of the run key>`, up to six), and the lineage's versions, read through the lineage index, give every run key (`record.close_superseded_flags`, one point read for each version, never a list of the open requests). A lineage that is never translated again is covered by a
migration the deploy runs once per site (`localize/legacy_flags.py`, called by the content-actions deploy step after the item decks): it reads the open requests of the review state index once, keeps those the translation procedure raised (`localize-*`, raised by `papyrus.story.localize` or `papyrus.story.import-translation`), and withdraws each as superseded, so the state (`withdrawn`) and the reason are in its history; a marker (`_papyrus/migrations/localize-flags.json` in the site store) makes every later deploy read one object and nothing else. After the release the site has no open `localize-*` review request. After a release, run
`papyrus --auth iam stories localizations create --all --all-languages --automation SITE.story-localize --publish-clean` once.

## Publishing a translation

A translation is published through the ordinary publish path, which checks the checklist of its own lineage. A clean translation on a site that requires a person's
review of readers (the default procedure does) stays a ready draft until a person records `human_review`, whoever publishes it; on a site that makes that review
optional, [translating on publish](#translating-on-publish) and `--publish-clean` publish what a run saved cleanly. A localization is a Story lineage of its
own, so the commands are the English Story's, with the version id of the translation:

```sh
papyrus stories versions list story-waymo--es-419        # the last column is the version id (story-waymo--es-419-vN); publish the newest
papyrus stories publish --id VERSION_ID [--verify]      # the console's Publish button does the same
papyrus stories unpublish --id VERSION_ID
```

Where the translation differs from an English Story, in one place each (`src/papyrus_content/localization_publish.py`, called by `publish_item`):

| Rule | What it does |
| --- | --- |
| **Its own checklist** | A translation has a checklist of its own (sub-task Items under `{story}--{language}`, written by `story_checklist.py`): `translate`, `faithfulness`, `copy_edit`, `human_review` and `publish`. The run that saves a version (and the imported copy and the correction, which save through the same path) records the first three for that version, done where its provenance says so; the run always records `faithfulness` done (every finding that blocks was fixed or dismissed with a recorded reason); finished copy a person imported with an error-severity finding left keeps it open. `human_review` is a person's step, with a findings note: it is required exactly when the site's procedure has `review_people` required (the default does), and it is done against one version, so a correction or a new run drops it until a person records it again (`papyrus stories steps complete LINEAGE--es-419 --step human_review --state done --note <findings>`). It is the translation's human review stamp, read from the translation's own rows and never from the original's; an agent signed in as an editor records it as that editor may (`--on-instruction-of` and `--quote` name the person, optionally). Every step of the language checklist can be recorded by hand, over the CLI and MCP alike (`papyrus stories steps complete LINEAGE--es-419 --step translate|faithfulness|copy_edit|human_review`): the step name is checked against the translation's own steps, not the original's, and done needs a findings note on `human_review`, skipped and not applicable need a reason. Rating and the cover are the original's, not rows of the translation. `publish_item` checks these rows at the version being published and refuses with `checklist-open`, naming each open step and the command, like a Story. A translation saved before language checklists has no rows and is refused the same way until a person records them or it is translated again. |
| **No translation is held** | A run ends with the translation its agent declared done, so publishing waits for no review request and the old `translation-held` refusal is gone (PPY-ca4f1e). A version an older release saved as `held` is not a finished translation: `papyrus stories localizations create` translates it again, and neither `--publish-clean` nor translate on publish publishes it. |
| **Only while the original is published** | Publishing is refused (`original-unpublished`) unless the original's published row exists. The site serves a translation by the same rule (`PublishedContentSource` leaves out a translation whose original is not published): taking the original down takes the translation's pages, listings and sitemap entry off the site without touching its record, and publishing the original again brings them back. |
| **No rating of its own** | One star rating serves every language of a Story (plan decision 10), and the original passed the site's `publishRequiresRating` gate when it was published. The run does not copy the rating, nothing asks for one, and a machine never creates one. |
| **The site's approval gate is the site's** | A site that requires a person's approval to publish (`publish-gate`) requires it for a translation like any other Story. |

Scheduled publishing and the publish step of `papyrus stories procedure show` read the same `publish_item`: a translation is refused at its moment while a required step of its checklist is open, and one whose original has been taken down by the time it fires fails with the same message and shows as overdue.

### A person's correction

A person's fix to a published translation is a new version of the translation lineage, never an edit in place and never a new translation run
(`localize/correct.py`; spec `features_backend/translation/translation-correction.feature`; PPY-ef71cd, PPY-c0aebc):

```sh
papyrus stories correct-translation --story LINEAGE --language es-419 --edits-file edits.json --edited-by "Person Name" --reason "why" --dry-run
papyrus stories correct-translation --story LINEAGE --language es-419 --edits-file edits.json --edited-by "Person Name" --reason "why" [--approved-by "Person Name"] [--publish [--verify]]
```

`edits.json` is `[{"from": "old wording", "to": "new wording"}]`; the old wording occurs once unless the entry says `"every": true`.

- The blocks the edits change are the person's in the new version's alignment (`owner: human`, `pinned: true`). The next translation run keeps them exactly while their English is
  unchanged. When it changed, the translator agent is shown the conflict and translates the new English, and the person's replaced wording is recorded in the provenance (`plan_slots`).
  With `--author-kind agent` (default `person`) the blocks are not pinned: they stay the machine's and a later run may rewrite them.
- The version is authored by `--edited-by`. Its provenance is the previous one with those blocks updated and a `corrections` entry added: who edited, who applied the edit
  (the signed-in session), the reason, each block before and after, and `approvedBy` when given. The approver is metadata only: never in the text, a credit, a caption
  or the version's change reason.
- A correction changes wording. An edit that would change a link target, citation, credit or another fixed part of a block (`blocks.protect`), that matches nothing, or
  that matches more than once without `"every": true`, is refused and saves nothing. A stored text that no longer matches its alignment is refused too.
- It never publishes unless asked: `--publish` runs the ordinary publish of the new version (`papyrus stories publish`), `--verify` waits for the public page.
- The version keeps `metadata.localization.reviewed` as it was: recording "reviewed by a person" and the page label are the correction view's (below).

### Finished copy written elsewhere

Copy that people or other agents wrote separately, and that is already finished, is attached to a published English Story as its companion edition with
one command (`localize/import_copy.py`; spec `features_backend/translation/translation-import.feature`; PPY-b64b0b). It reuses the procedure's own record-writing path
(`record.save`), so the version looks like any translation to the rest of Papyrus; what differs is who wrote it and that no model is involved.

```sh
papyrus stories import-translation LINEAGE --language es-419 --body-file es.md --written-by "Person or agent" --reason "why" --dry-run
papyrus stories import-translation LINEAGE --language es-419 --body-file es.md --written-by "Person or agent" --reason "why"
```

**The files.** `--body-file` is the body in Markdown. The front matter is YAML with the Story's own reader-facing texts: `title`, the dek (`dek` or `deck`), and `blurb` and
`imageAlt` when the English has them; it is `--front-matter` (the text), or a leading `---` block of the body file (not both). Any other key is refused: tags, sources, pictures and
section stay the English's.

**What it saves.** The next version of `{story}--{language}` (`localization_lineage_id`), unpublished, with no board stage, paired with the published English version it
translates (`languageGroupId`, `sourceLineageId`, `sourceVersionNumber`, `sourceContentHash`, `syncState: current`), the language's drafted address, and the original's
stored pictures, exactly as a machine translation is saved. The version's author is `--written-by` and its change reason is `imported copy written by NAME: REASON`. Its front matter says who made it for the site's standard byline: `author` is the writer (`--written-by`) and `drafting: {by: AI}` is there only with `--drafting-by-ai` (bots helped write the copy), in place of the English Story's `author` and `drafting`, which a machine translation keeps. The site's byline then reads "By NAME" or "By various bots and NAME", translated into the page's language like every byline. An
earlier version of the lineage (a machine translation, an earlier import) is superseded, never deleted; the command prints which it replaces.

**Provenance.** The provenance record (`localization_provenance`) has an `authorship` entry (`kind: written`, `machineGenerated: false`, who wrote it, who imported it (the
signed-in session), the reason, the version it replaces), no model and no cost, and `metadata.localization.translation` is `imported` where a machine translation has
`machine`. In its alignment every block is `owner: human`, `pinned: true`, naming the English block it pairs with, so a later translation run keeps the copy exactly: a changed or
deleted English block under it is a conflict and nothing is overwritten (`plan_slots`), as for a correction.

**Alignment.** The copy has the English's blocks in the same order: the title, the dek, the front matter texts, then the body's blocks (separated by blank lines; a `:::` container,
a fenced code block and a figure directive are one block each), and each block is of the same kind. Everything a translator never sees (`blocks.protect`: link targets, web
addresses, citations, inline code, a figure's `src`, `credit` and other settings) must be the English's, in any order within the block, and every code block, comment and rule must be
the English's as written; a figure's `alt` and `caption` and a container's `title` are the copy's own. Otherwise the import is refused, nothing is saved, and the message says how the
block counts differ and the first block where they stop matching (a paragraph split or joined), or which block changed which fixed part and how.

**Checks.** The translation run's own checks without the bilingual judge: the parity rules and the glossary (numbers, links, citations, code, directives, structure, house terms)
of each block against its English block, the same rules over the whole body, and the language's copy-edit policies on each block. No model is called, so an import costs nothing and
needs no key; it also cannot catch a changed meaning that the rules cannot see (a dropped hedge or attribution): the person or agent who wrote the copy answers for that.
Every finding is printed with its block. An error-severity faithfulness finding is kept in the provenance and leaves the version's `faithfulness` step ("checked against the original") open, so
the version does not publish until the writer fixes the copy and imports it again, or a person records that step skipped with a reason (`papyrus stories steps complete`). Nothing is held and no review request is raised. Other findings are advice.

**What it refuses, saving nothing.** A language Humanus has no pack for, or that the site does not write in (`languages.enabled`); a Story whose English version is not published
(the copy pairs with a published version, and a translation publishes only while its original is: publish the English Story first); a Story marked do not localize; a Story that
is itself a translation; a translation run in progress for the Story and language; and a copy that cannot be aligned, or that changes a link, credit or figure, as above.

**The request.** The Story's `LocalizationRequest` for the language is written finished (`saved`), for this source version and text, with no automation and no publish
choice, so `papyrus stories localizations create --all` counts the language up to date and the dispatcher leaves it alone. The same copy imported
again saves nothing new. An explicit `papyrus stories localizations create --story` asks again and runs; it keeps every block as written.

**Publishing stays the ordinary command**, `papyrus stories publish --id VERSION_ID`; the import never publishes. `--dry-run` prints the alignment (each block, its kind, the
English and the copy), the findings and the version it would replace, and writes nothing.

The page and the Markdown twin of an imported translation never say that an AI translated it, and say nothing of the writer beyond the byline (below).

### What a reader and an agent see

The page of a translation says, in the page's language and apart from the Story's text, what it is, with a link to the original. The line reads the
version's translation kind (`metadata.localization.translation`). A machine translation says an AI translated it:

> Traducido por IA del [original en inglés]

An imported translation (finished copy written by a person or another agent) never claims AI and does not say who wrote it, because the byline does; its line
is only the link, in the words of `translation.original`:

> [original en inglés]

- The words are two interface strings of the language, `translation.label` (with `{original}` where the link goes) and `translation.original`
  ([interface strings](multilingual-serving.md#interface-strings)); a public language without them is refused. The label is the page's data, computed from
  the language group (the page is in a language other than the primary's and the group's primary page is served), never text in the Story's body, so a
  correction to the Story cannot remove it and the Markdown the translator sees never contains it.
- Agents read the same facts: the JSON-LD has `inLanguage` and `translationOfWork` (`{@type, url, inLanguage}` of the original), and the Markdown twin
  says `Language: es-419 · Translation: machine · Translated from: <original URL>`; for an imported translation `Language: es-419 · Translated from: <original URL>`
  (no kind, no writer), and neither has a JSON-LD `translator`. The head has `hreflang` for each published language and `x-default`
  (the original), as for every page of a group.
- Every page of the group lists the others, so publishing or unpublishing a translation (or the original) renders the other languages of the group again,
  in the same projection (`docs/multilingual-serving.md`).
- A new Story announcement is not made for a translation: the announce agent's every-item alert (`story_wake.read_candidate` marks a translation and the run makes nothing, reason `story_is_translation`) and the weekly roundup
  leave translations out, because the English Story announced the Story. The `translation.published` notification (admin class, for correctors) is not
  built (below).

### The first live Spanish article, step by step

1. The English Story is published (its own checklist and rating, as always).
2. `papyrus --auth iam stories localizations create LINEAGE --language es-419` (it waits for the run and prints the run's cost and outcome).
3. A saved translation: look at it in the console (the review link of the version) and read the agent's summary and its dismissals in the provenance, then `papyrus stories publish --id VERSION_ID`.
4. `papyrus stories update` first if the drafted address is not the one to keep; it is fixed once published.

## Pictures in a translation

A translation shows the original's pictures by default, with the alt text, caption and `imageAlt` translated like the rest. A figure or cover that holds words may, optionally, have a language variant stored with the translation; the run keeps any variant the translation already has and never makes one. The run lists, as advice, the source's pictures whose stored figure record says they hold words and have no variant yet (`imagesWithText` in its output, `localization.imagesWithText` on the saved version); it never stops the run. How to make a variant, and the model, are in [figures.md](figures.md#figures-in-other-languages).

## Not yet

- The `translation.published` notification to correctors (admin class) and the correction flow, which records "reviewed by a person" and would change the
  page's label to "translated by AI and reviewed by a person" (PPY-ef71cd, PPY-c0aebc). Until then every translated page says it was translated by AI.
- JSON-LD `translator`: no decision yet on whom to name for a machine translation.
- Quotations marked as translated, with the original wording one tap away (PPY-c0aebc).
- Translating a Story again in the languages already published when only its text changed a little: every new text is a new request (a run translates only the changed blocks).
- Listing keys with the language (`typeStatus`, `sectionStatus`, `headStageKey`), so the console, the reader app and the board show one language at a time
  (PPY-f33254). Until then a published translation appears in those lists beside its original.
- The correction view in the newsroom (a translator role, a link from the notification, rule checks re-run on the changed blocks, Looks right). Until then the command above is how a person's correction is saved.
- Evaluation harness (PPY-d130d5). Nobody in-house can verify Chinese quality; every measure here is a proxy. The run records what the evaluation needs (the dismissals per check and language, and the corrections that overrule them) and `localize/dismissals.summarize` reads it; a command and a view over it are not built.
