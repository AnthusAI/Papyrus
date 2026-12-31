# Checks

Check a draft before it is published: the guidelines, the facts and citations, the four review lenses, measurements and links.

### Check a draft before publishing
**Lane:** both. Read only unless noted.

```sh
papyrus guidelines checks run --body-file body.md --story LINEAGE  # (command line only)
papyrus guidelines versions check LINEAGE-v3
papyrus stories check-lenses LINEAGE
papyrus stories list-link-problems --story LINEAGE  # (command line only)
papyrus references list-link-problems --reference REFERENCE_ID  # (command line only)
papyrus stories procedure show LINEAGE
papyrus stories citations worklist LINEAGE
papyrus stories steps complete LINEAGE --step copy_edit --state done --note "Checked against the house rules"
```

- Illustration (step `illustration`, required for the Story types that need a cover, articles by default): it closes by itself when the current version has a stored cover (no approval is required on any site; a person's approval is metadata in the front matter `coverImage` record (`approvedBy`), never a credit line, and an `Approved by NAME` statement in an image credit is dropped at render; generated covers get no credit line and third-party ones keep theirs), with its dark picture where the site requires one. `stories steps complete --step illustration --state done` is refused unless the records prove it; publishing refuses a covered type without it. A person (not an agent) can record an exception: `stories steps complete LINEAGE --step illustration --state skipped --reason "WHY"`. See `docs/story-procedure.md`, The Illustration step.
- Rated (step `rated`, only for a site that turns on the design-system setting `publishRequiresRating`, off by default; to check a site, run `papyrus figures design show` and look for it under settings, or run `papyrus stories procedure show LINEAGE` and read the `rated` step: `not_applicable` means the site has not turned the setting on): it closes by itself when the current version has an editor's star rating of 1 to 5 recorded by a person (`papyrus stories set-rating LINEAGE --version-id <version-id> --revision <revision> --stars N`; 0 clears it and a model's prediction never counts). `stories steps complete --step rated --state done` is refused unless the rating proves it, and it cannot be skipped or marked not applicable. Publishing and republishing refuse an unrated Story and name the command; a new version keeps its rating, and a Story already published stays published. See `docs/story-procedure.md`, The Rated step.
- `guidelines checks run --body-file FILE` (command line only) checks a body before it is saved and runs every check a saved version gets, including the cross-story boilerplate check (a passage of 12 or more words that another story on the site also has), so there is no need to save a version to learn about it. Pass `--story LINEAGE` (lineage id or slug) when the draft revises an existing story, so that story's own saved version is not reported as another story; without it the draft is compared with every story. `--pack FILE` checks against a policy file instead of the site, and a policy file has no stories, so the boilerplate check cannot run with it: the output's `notRun` list then names `cross-story-boilerplate` and the reason (`notRun` is an empty list otherwise). `editorial suggest --draft` takes the same `--story`.
- `guidelines languages list` shows how the site serves its languages and prints the `--revision` that `guidelines set-languages` quotes (public, URL prefix and slug policy of each, defaults marked). `--enable es-419[,zh-Hans]` starts writing in a language (checked against the languages Humanus has a pack for, stored in Humanus's spelling, never public, its starter policy packs imported) and prints what it did and the next commands; `--disable TAG` stops, and is refused for the primary language and for a language with translations; both honour `--dry-run`, change nothing already as asked, and work on the editor and operator lanes. A new language still needs its writing and glossary overlays (`papyrus guidelines save-revision --kind writing|glossary --language TAG`) before it translates well. `--set-public es-419` makes a language public (the primary always is), `--set-prefix es-419=es` and `--set-slug es-419=primary` set one language's value, and `--dry-run` shows the result without writing. It writes by default and refuses what the projection would refuse before it writes. See [multilingual serving](multilingual-serving.md).
- `guidelines versions check` runs the editorial rules on a saved version and stores the result with it. `stories check-lenses` prints `finding LENS RULE STATE ...` rows; four problems must be fixed before a lens step can close (image without alt text, third-party image without credit, video without title or credit, Markdown copy that differs from the source). A local picture with no credit counts as ours and passes the credit check (leave credit off for a generated picture; `credit="Generated."` still works but is not needed); only a remote address, the stock cover record and a Reference's picture need a credit. The checks that judge a Story against the site's own settings (the share and search tags, the site's addresses, P19) read the site's `projection.json` from one place wherever they run: `web/projection.json` when you run `papyrus` from the site's checkout, or the web directory `PAPYRUS_SITE_STATIC_DIR` names; the hosted tools read the copy the site's deploy bundles into the function (the site's `staticDir`), so a session that has only the hosted tools gets them with nothing to set. With none of these the checks answer `Could not check` and say which places work. `--no-network` skips the share-picture fetch.
- Social review (`--lens social`, step `review_social`): `stories check-lenses` fetches the Story's planned share picture (check C4) and reports its absolute HTTPS address, status, Content-Type, format, size and shape. A built address is never a pass. JPEG or PNG at least 600x315 passes; WebP, AVIF or GIF, a small or oddly shaped picture, a missing, invalid or non-image picture, or a Content-Type that does not match the file is a warning; a picture that could not be requested (no network, `--no-network`, site without a public address) is `Could not check`, which means not verified. For cross-platform use make a JPEG or PNG share rendition (about 1200x630) and keep WebP/AVIF for the page; do not pad or upscale a small image without saying so in the note. Then read title, description and picture together for relevance, legibility, alt text and misleading context. The `--note` of `stories steps complete --step review_social` must record the tested URL, format, dimensions, result, and any platform uncertainty (a passing check says the file looks compatible, not that a platform displayed it). The share picture comes from front matter `image`, then `cover`, then `ogImage`, then `thumbnail`, so `ogImage` is only a fallback and a different share picture needs `image` itself, which also becomes the card picture.
- After publishing, fetch the live page and check that `og:image` and `twitter:image` are the tested address, then fetch that address publicly (status 200, image Content-Type). Report a stale CDN or a platform's own preview cache separately; do not assume a platform shows the card.
- `stories list-link-problems` lists links and tags that are not the official shape (`legacy: migrate`, `concept has no public page`, `state not current`) and, with the site's `projection.json` found (`web/projection.json` in the working directory, or `PAPYRUS_SITE_STATIC_DIR`) on a site addressed by id, links in a Story's text to one of the site's own Stories that have no id or whose id names no published Story (`text link: no id`, `text link: no Story has this id`, `text link: the Story is not published`), naming the id address when one Story clearly matches. `stories check-lenses` reports the same links as P19, a warning that blocks no lens step and no publish: a link that reaches no published Story is worded as broken, a link with no id that may still answer is a note suggesting the id address. P19 and the `text link:` rows need the site's `projection.json`; the hosted `stories check-lenses` has it from the deploy when the site's `staticDir` is set (a shared stack names none), and otherwise says it could not check. A Story's address is `/<base>/<id>/<slug>/`: the id selects the page and the slug only decorates it, so write the link with the id. Read only; fixing is out of scope.
- `stories procedure show` is the one answer about what remains: a `status` line (`complete`, `ready`, `blocked` or `stale`, and how many steps remain), a `step` line per step, a `version` line per checklist step, and a `remaining` line per step still to do, in order (`next` is the first). The Story's stored checklist decides each state; the records only add a `hint`. A review lens or the copy edit recorded against an earlier version is reopened when a rewrite that edits the text is saved (note: `Reopened: version M edits the text ...`), and the publish gate refuses it; a tweak leaves it done (`carried: done on vN; the versions since are tweaks`). One that only reads `STALE: ...` is an older answer the next save or checklist sync reopens. Record it again for the current version. For a Story that is published, the `open` lines list every required step still open (a step published before it existed is marked so) and the `publishing` line says whether publishing the current version would be judged as a tweak, a rewrite or a first publication, and which steps would block it; a published Story has no `next` step in order, so read `open` and `publishing`. `13/13` and `status complete` mean nothing remains. `--json` has the same fields. There is no `stories checklist`: the checklist is `next` (read) and `step` (write). A skipped or not-applicable step needs `--reason`; a review step needs `--note` with the findings; use honest notes.

### Fact-check the citations
**Lane:** both (the command line and the hosted tools). The worklist reads only; `citations record` writes only when every answer holds.

```sh
papyrus stories citations worklist LINEAGE
papyrus stories citations record LINEAGE   # the filled-in answers are the body: --body-file answers.yaml on the command line, the body argument over the hosted tools
```

- Step `fact_check`, required for every Story, after the draft and before the copy edit. The worklist lists each cited source (`sources.KEY`: its title and address) and each cited passage (`passages[]`: the text up to its `[@key]` marker, or the sentence holding an inline link, and the sources it cites). An ordinary inline link to an outside address (`[words](https://...)`) is a source too, keyed `inline-link-N`; links within the site and pictures are not. Fill in, for every source: `exists: confirmed` once you have opened it; `sourceKind` (official transcript, government record, original paper, organization's own report, news report, blog, ...); `primary: true` or `false`; and, when it is not primary, `primarySearch`: where you looked for the transcript, record, paper or report it rests on and why none can be cited. For every passage, `support.KEY`: the line in that source that supports the passage, copied word for word (an ellipsis may join two pieces). A `<Citation data={{...}}/>` component is not a Papyrus body syntax: a save or a publish refuses it, naming each one, and `papyrus stories citations convert LINEAGE` turns each into a `[@key]` marker and a front matter `citations:` entry (a dry run that prints the diffs; `--apply` saves it as the next version). A version saved earlier that still holds one is read as a source until it is converted, keyed `component-HASH` (a hash of its URL or DOI, so the same address cited twice is one source) or `component-position-N` when it has no address; its passage is the text right before it, as for a `[@key]` marker, and the worklist shows its title and author. `uncovered[]` lists citation-like markup the check cannot read (a `<Citation` that is not a plain object literal, footnotes, reference-style links): rewrite each as a `[@key]` marker or an inline link, because `citations record` refuses while any is uncovered. A source whose address redirects to a sign-in page is its own finding, `Source moved behind sign-in`: find where it is public now, or replace or cut it. A quote that is not found shows the closest line found in the source and a similarity. Quotes match past curly versus straight quotes, dashes, white space and ellipsis characters, never past a different word. Text given as `sourceText` is recorded with who supplied it.
- An X post embedded with `::tweet` is a source keyed `tweet-ID` that needs no front matter entry: cite it as `[@tweet-ID]`. The worklist lists the embedded posts under `embeddedPosts` (address and text). Its quote is checked against the snapshot saved with the Story, never against X, so copy the words from the snapshot; if the post changed on X, run `papyrus stories tweets refresh LINEAGE` and ask for a fresh worklist.
- Fix the draft first. A claim no source supports is rewritten to what the source says or cut. A blog or news write-up is replaced by the most primary source you can find, in the front matter `citations`. Each change saves a new version, and answers made for other text are refused, so ask for a fresh worklist after the last edit.
- `citations record` fetches every source and refuses with a `finding SCOPE CHECK MESSAGE` row for each problem: a source not confirmed, a source whose address answers 404 or 410, a quoted line that is not in the source, a passage with no line quoted from one of its sources, a non-primary source with no `primarySearch`. A site that refuses programs (401, 403, 429, or no answer) needs its text copied from a browser and given as `sourceText` in that source's answers; the record says the source was read from checker-supplied text. Only a check with no finding is recorded on the version (metadata `citationCheck`) and closes the step, with each supporting line in the step's note.
- It cannot be marked done by hand, and changing a sentence or a citation leaves it open again (adding a picture does not). Publishing judges the version being published; a tweak of a live Story is held only by the cited sentences and citations it changed, and the worklist marks the passages and sources whose recorded answers still hold as `carried`, which need no new answer. An exception is recorded by a person or by an agent in their session: `stories steps complete LINEAGE --step fact_check --state skipped --reason "WHY"`. See `docs/story-procedure.md`, The Fact-check step.

### Measure a draft or a story
**Lane:** both. Read only.

```sh
papyrus stories measure-text --story LINEAGE  # (command line only)
papyrus stories measure-text --story LINEAGE --body-file body.md --front-matter-file front.yaml  # (command line only)
papyrus stories measure-text --body-file body.md --language en  # (command line only)
papyrus stories measure-text --story LINEAGE --json  # (command line only)
```

- Plain numbers about the text, all computed by Humanus (Papyrus counts nothing itself), so they work before anything is saved. `size` is words (characters for `zh-Hans`) and reading minutes; `structure` is sections, paragraphs, the longest paragraph and sentence, and whether the headline (the title), dek and blurb in the front matter are present and how long; `sourcing` is links and citations, how many per 500 units, and the share of paragraphs with none; `change` is units added, removed and rewritten and the share of the text changed.
- `--story` alone measures the current saved version against the one before it. `--body-file` measures a draft; with `--story` it is compared with the story's current version and takes its language and front matter from the story (unless you pass `--language` or `--front-matter-file`). A draft with no `--story` needs `--language`: text is never read as a guessed language.
- `stories save-revision` prints the same rows for the version it saved, with the change from the version it replaced, and stores them with the version record (`metadata.measurements`, with the Humanus version that computed them).
- The numbers are guidance for judging a piece before and after an edit. There are no limits: nothing is refused, blocked or required because of a number, so do not pad, cut or add links only to move one.

### Check the stage head index (operators)
**Lane:** both. **Writes:** only with `--apply`; a dry run otherwise.

```sh
papyrus stories backfill-head-index  # (command line only)
papyrus stories backfill-head-index --stage published  # (command line only)
papyrus stories backfill-head-index --apply --rate 5  # (command line only)
```

- Each Story has one row in the head stage index (`headStageKey`, docs/plans/story-head-stage-index.md). `head-index` reads the old stage index once, prints one `set` or `remove` line per row it would change, `muddled` lines for Stories with more than one live version (fix those with `stories repair-versions --story LINEAGE`), and a summary: `rows read`, `stories`, `heads to set`, `keys to remove`, `already right`, `muddled`, `no head`, `head with no stage`, `head in a removed stage`, `superseded with key`. A `head-has-no-stage` line names a Story whose newest version has no stage, such as a translation waiting for review: it has a head and no key to set, so it needs no repair. A `head-in-a-removed-stage` line names a Story still on a stage the board no longer has: `papyrus system content migrate-board-stages` (command line only) moves it.
- Unlike most commands it is a **dry run unless `--apply`**. A dry run with `heads to set 0` and `keys to remove 0` is the health check. `--apply` writes only rows that differ, keeps each row's own `updatedAt`, never writes a superseded version, and writes at most `--rate` a second (default 5); a second run writes nothing.
- On a site whose data API has no `headStageKey` yet the dry run counts every Story as needing it and `--apply` refuses: the site needs the backend deploy that adds the index first, and that deploy and the `--apply` run each need Ryan's approval.

### Translate a published Story (editors)
**Lane:** both. The request is written on the site; the site's runner translates it. **Writes:** yes, immediately (`stories localizations create` has no `--dry-run`).

```sh
papyrus stories localizations create LINEAGE --language zh-Hans
```

- `stories localizations create` writes the translation request (`LocalizationRequest`, one per Story and language: the newest published source version); the site's own runner starts the translation, and `stories localizations list` shows where it stands. It takes no `--dry-run`, `--procedure` or `--automation`. Setup: docs/story-translation-procedure.md. The runner's translator is an agent: it is shown what the checks find (parity rules, a bilingual judge, the language's policies), revises the blocks it judges wrong, may dismiss a finding it judges wrong for the text with a recorded reason (never one about a link target, an image or figure directive, a protected attribute or the block structure), and decides itself when it is done; the code checks everything again on `done` and gives back what is neither fixed nor dismissed. It saves an unpublished version of `LINEAGE--TAG` by AI. It never publishes.

- No translation is held or failed and no review request is raised: a run ends `saved` with the agent's summary as its reason (its turns, revisions and dismissals are in the version's provenance). `--ceiling-usd` is the run's budget: at it the run waits (`waiting`, nothing saved) and the next start resumes where it stopped. A long translation also stops itself before the runner's time limit with every turn stored and asks for its own next wake through the dispatcher, so it never ends timed out; cost above the learned band never stops a run. A translation an older release held is translated again.
- A translation has its own checklist (`LINEAGE--TAG`): `translate`, `faithfulness`, `copy_edit`, `human_review`, `publish`. An agent signed in as an editor closes it by hand with `stories steps complete LINEAGE--TAG --step translate --state done --note "Checked against the English, no correction needed"` (the same tool over MCP): `done` with a findings note, `skipped` or `not_applicable` with `--reason`. Only these steps are accepted on a translation's lineage (the original's steps are refused, naming these). `human_review` is held to the version it was recorded for, so a correction or a new run drops it. Use this when a translation was checked and needed no correction, or when a step the run could not prove has to be set aside; the run, `import-translation` and `correct-translation` still write the first three steps as they save a version. Spec: `features_backend/translation/translation-language-checklist.feature`.

### Correct a published translation (editors)
**Lane:** either; the signed-in lane is the default. **Writes:** yes, unless `--dry-run`.

```sh
papyrus stories correct-translation --story LINEAGE --language es-419 --edits-file edits.json --edited-by "Person Name" --reason "why" --dry-run  # (command line only)
papyrus stories correct-translation --story LINEAGE --language es-419 --edits-file edits.json --edited-by "Person Name" --reason "why" [--author-kind person|agent] [--approved-by "Person Name"] [--publish [--verify]]  # (command line only)
```

- `edits.json` is a list: `[{"from": "old wording", "to": "new wording"}]`. The old wording must occur exactly once in the translation (add `"every": true` to change all occurrences); text that is not there, or an edit that would change a link, credit or other fixed part of a block, is refused and nothing is saved.
- Saves a new version of `LINEAGE--TAG` authored by `--edited-by`; each block it changes is the person's (owner `human`, pinned), so a later translation run keeps it exactly while its English is unchanged (when the English changes the translator agent translates the new English and the person's replaced wording is recorded). With `--author-kind agent` the blocks stay the machine's, not pinned, and a later run may rewrite them. The provenance records who edited, who applied it (the signed-in session), the reason, each block before and after, and `--approved-by` when given. The approver is metadata only and never appears on the page.
- Without `--publish` the version stays a draft; `--publish` publishes it as `papyrus stories publish` does, and `--verify` (only with `--publish`) waits for the public page. `--dry-run` prints each changed block before and after.
- Spec: `features_backend/translation/translation-correction.feature`. Design: docs/story-translation-procedure.md, "A person's correction".

### Attach finished copy as a Story's translation (editors)
**Lane:** an editor's sign-in, a person's or an agent's in that session, on the command line and on the hosted tools. **Writes:** yes, unless `--dry-run`.

```sh
papyrus stories import-translation LINEAGE --language zh-Hans --body-file zh.md --written-by "Person or agent" [--drafting-by-ai] --reason "why" --dry-run
papyrus stories import-translation LINEAGE --language zh-Hans --body-file zh.md --written-by "Person or agent" --reason "why"
```

- For copy that was written separately and is finished (not a machine translation, not a correction). The Story must be published, in a language the site writes in, and not itself a translation. `--body-file` is Markdown with the English's blocks in the same order (separated by blank lines); the front matter is YAML with `title`, `dek` (or `deck`), and `blurb` and `imageAlt` when the English has them, in `--front-matter` (the text itself) or as a leading `---` block of the body file.
- Saves an unpublished new version of `LINEAGE--TAG`, paired with the published English version, authored by `--written-by`, which is also the front matter `author` of the version (`drafting: {by: AI}` only with `--drafting-by-ai`, when bots helped; the English Story's `author` and `drafting` are not inherited), so the site's standard byline reads "By NAME" or "By various bots and NAME" and is translated into the page's language like every byline; its provenance says the copy was written, not machine-generated. Every block is the writer's (owner `human`, pinned), so a later translation run keeps it exactly. No model is called: the parity and glossary rules and the language's copy-edit policies check each block and the whole body. An error-severity faithfulness finding is printed and leaves the version's "checked against the original" step open, so it does not publish until the copy is fixed and imported again or that step is recorded skipped with a reason (`papyrus stories steps complete`); nothing is held and no review request is raised. Other findings are printed as advice.
- Refused, saving nothing: a language the site does not write in, an unpublished Story, a translation as the source, a copy whose blocks do not line up with the English's (the message gives both block counts and the first block where they stop matching), and a copy that changes a link target, address, citation, credit or a figure's settings (translate the words around them, and a figure's alt text and caption; keep the rest as the English has it).
- Writes the Story's translation request finished, so `papyrus stories localize-all` (command line only) counts the language up to date and does not overwrite it. `--dry-run` prints the alignment, the findings and the version it would replace, and writes nothing. It never publishes: `papyrus stories publish LINEAGE --version-id VERSION_ID`.
- Spec: `features_backend/translation/translation-import.feature`. Design: docs/story-translation-procedure.md, "Finished copy written elsewhere".

### Translate a whole site, and translate on publish (operators)
**Lane:** the operator lane (`--auth iam`) to run or publish here; `--dry-run` and `--automation` (queue only) on either. **Writes:** yes, unless `--dry-run`.

```sh
papyrus stories localize-all --language es-419 --dry-run  # (command line only)
papyrus stories localize-all --language es-419 [--publish-clean] [--concurrency 3] [--openai-key-parameter SSM_PARAMETER]  # (command line only)
papyrus stories localize-all --all-languages --publish-clean  # (command line only)
papyrus stories localize-all --all-languages --updated-since 7d [--updated-before DATE] --dry-run  # (command line only)
papyrus stories localize-all --language es-419 --automation SITE.story-localize [--publish-clean]  # (command line only)
papyrus guidelines languages list
papyrus guidelines set-languages --revision REVISION --enable es-419 [--dry-run]
papyrus guidelines set-languages --revision REVISION --auto on --auto-automation SITE.story-localize [--auto-publish off]
papyrus guidelines set-languages --revision REVISION --auto off
```

- Run the first two on the operator lane (`papyrus --auth iam stories localizations create --all ...`). `--all` finds every published Story written in the primary language that has no up-to-date translation in the language (`--language TAG`, or every enabled language with `--all-languages`). A translation is up to date when its `LocalizationRequest` names this very text of the Story and its run finished (saved, unchanged or published); a translation an older release held is not finished and is run again. It reads the published summaries and the request records once each, never a table per Story, and a second run does only what remains (failed, stopped and never-started ones, and Stories published again).
- `--updated-since DATE` / `--updated-before DATE` (an ISO date or datetime in UTC, or `7d`, `36h`, `1w` counted back from now; start included, end excluded) keep only the Stories whose current published version was published in the range (`versionPublishedAt` of the published summary: no extra read; a Story with no such time is left out and counted). They apply to `--dry-run`, runs here, `--automation` queueing and `--publish-clean` alike, so `--publish-clean` publishes saved translations only for Stories in the range. Malformed dates are refused; an empty range says so and does nothing. They need `--all`.
- Without `--automation` each remaining Story runs in this process, `--concurrency` at a time (default 3), and prints one row: `saved`, `failed`, `stopped` (a run waiting for budget) or `up to date`, the Story, the language, the cost and the reason. A failed Story is its own row and the others go on; the command then exits non-zero and says to run it again. `--publish-clean` publishes, through the ordinary publish path, only the translations whose run saved (including ones saved earlier and never published) while their original is still published at that text: never one an older release held.
- With `--automation ID` nothing runs here: the requests are written `wanted` with the automation and `--publish-clean`'s choice, and the site's dispatcher starts them on the site's runner (needs the release's backend deployed). `--dry-run` predicts every remaining Story's cost from the procedure's measured runs of that language (a language with none has no prediction) and writes nothing.
- `papyrus guidelines set-languages --auto on --auto-automation ID` makes a site translate every Story into every enabled language when it is published or republished (setting `languages.auto` = `{enabled, automation, publish}`; off by default; `--auto-publish off` leaves clean translations for a person to publish). Setup and behaviour: docs/story-translation-procedure.md, "Translating on publish".

### Publish a translation (editors)
**Lane:** both. **Writes:** yes, unless `--dry-run`.

```sh
papyrus stories versions list LINEAGE--es-419
papyrus stories publish LINEAGE--es-419 --version-id LINEAGE--es-419-v1
```

- A translation is a Story of its own (`LINEAGE--TAG`) and a person publishes it with the ordinary publish command and the version id; nothing publishes it by itself (docs/story-translation-procedure.md, "Publishing a translation").
- It has no English checklist and no rating of its own. It is refused with `original-unpublished` unless its original is published. Nothing is held: a run ends with the translation its agent declared done, so there is no review request to answer before publishing.
- Its page is at `/<prefix>/<its own address>/`, says in its own language that an AI translated it (with a link to the original) and lists the other languages as `hreflang`. `unpublish` takes it off; unpublishing the original takes every translation off the site until the original is published again.

### Bring every `deck` to the story's dek (operators)
**Lane:** both. **Writes:** yes, unless `--dry-run`.

```sh
papyrus stories backfill-decks --dry-run  # (command line only)
papyrus stories backfill-decks  # (command line only)
```

- It re-derives the `deck` column of every Item version and published row from the front matter that row holds (`dek`, else `deck`, `standfirst`, `description`) and writes only the rows whose stored value differs, with each row's own `updatedAt`. It never writes front matter. A row with no front matter (a checklist step, a guideline document) is left alone. It prints one line per row it would write and a summary per model (`rows read`, `rows to write`, `already right`, `without front matter`); a run with `rows to write 0` is the health check.
- You do not need to run it after a deploy: the post-deploy render runs the same code once per site, before it renders (marker `_papyrus/migrations/item-decks.json` in the site store).

### Give every Item row its language (operators)
**Lane:** both. **Writes:** yes, unless `--dry-run`.

```sh
papyrus stories backfill-languages --dry-run  # (command line only)
papyrus stories backfill-languages  # (command line only)
```

- Every Item version carries `language` (a BCP 47 tag: `en`, `es-419`, `zh-Hans`) and `languageGroupId` (the primary Story's lineage; a localization is the sibling lineage `{primary}--{language}`). Writers set them from the release that adds them; `stories backfill-languages` writes them on the rows written before: the site's primary language and the row's own lineage as its group.
- It reads the version-state index once (no table scan) and each published row by its id, prints one line per row it would write and a summary per model (`rows read`, `rows to write`, `already right`), writes only missing fields with each row's own `updatedAt`, and never changes a language a row has. A run with `rows to write 0` is the health check.
- You do not need to run it after a deploy: the post-deploy render runs the same code first, once per site, before it renders (a marker in the site store records that it is done). Run it by hand only to check (`--dry-run`) or on a backend without the post-deploy render. A row written later without a language is still refused, by the projection and by the editorial checks; the deploy does not repair it.

### Backfill published dates (operators)
**Lane:** both. **Writes:** only with `--apply`; a dry run otherwise.

```sh
papyrus stories backfill-published-dates  # (command line only)
papyrus stories backfill-published-dates --apply --rate 5  # (command line only)
```

- A Story's `publishedAt` is its first publication, carried to every later version, and `versionPublishedAt` / `versionPublishedBy` say when and by whom the served version went live (docs/site-hosting.md, "Published and updated dates"). The command moves Stories published before that change to the new meaning, using only what their versions recorded: the earliest version whose `changeReason` is `publish`, never later than the date the Story already has.
- It prints one `set` line per row it would change, an `unclear` line per Story whose first publication cannot be derived (a version was taken down, which overwrote its publish time, or no version recorded a publish) and a summary: `stories`, `rows to write`, `already right`, `unclear`. Unclear Stories keep their `publishedAt`; a person decides.
- It is a **dry run unless `--apply`**. `--apply` writes only rows that differ, keeps each row's own `updatedAt`, and writes at most `--rate` a second (default 5); a second run writes nothing. It needs the backend deploy that adds `versionPublishedAt` and `versionPublishedBy` to Item and PublishedItem first.
