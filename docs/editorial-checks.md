# Editorial checks

> **Editorial Checks** apply a publication's own policies to a draft. Findings warn and never block publishing. A bot can run them with the `papyrus_check_story_version` tool, which is how a Stage Bot copy-edits. See [feature-names.md](feature-names.md#editorial-checks).

Editorial checks are core Papyrus functionality, built into every site's backend and newsroom.
The editorial context they apply (mission, policy, section guidance) is data in the site's cloud
backend, edited in the newsroom; see `docs/editorial-context.md`.


**What it is.** The article editor checks drafts against the publication's own
editorial policies and offers rewrite options, through
[Humanus](https://github.com/AnthusAI/Humanus) (`humanus[jev]`, bundled into the
editing function). Papyrus owns the policies, the settings and the editors'
decisions; Humanus is stateless and receives a policy pack with every call.

**Tables and quotations (Humanus 0.34).** Text in Markdown table cells is checked like any other
prose, by both lanes, so claims kept in a table are no longer skipped. Rule findings that fall
entirely inside a direct quotation (double quotes or a block quote) are not reported, because the
words are the source's, not the publication's; tool artifacts such as placeholder leaks still are.
A policy or detector can opt back in with `quotations: "check"`.

**Every check is in one language (Humanus 0.35 and later, PPY-d0132d).** Humanus reads text in a language only when it ships a
language pack for it (`en`, `es`, the `es-419` overlay and `zh-Hans`, which also serves `zh-CN`, `zh-SG` and `zh-MY`), and every
request states the language: a language with no pack is refused with an error that names it, never read as English. Papyrus
answers the language questions in one module, `src/papyrus_content/editorial_languages.py`:

- **The site's languages are a setting.** `EditorialCheckSettings.settings.languages` is `{primary, enabled}` (default
  `{"primary": "en", "enabled": ["en"]}`), edited in Administration → Editorial checks → Settings. Each enabled tag is the exact
  variant the site writes: a site that writes neutral Latin American Spanish, like Machines on Machines, enables `es-419`, so its
  Spanish is checked with the `es-419` overlay and the Latin American word-choice rules. A request for `es` on that site means
  `es-419`. A request for a language the site does not write in is refused, naming it; so is a setting that names a language
  Humanus has no pack for.
  The same `languages` object also holds how the site serves each language: `prefixes`, `public` and `slugs` ([multilingual serving](multilingual-serving.md)).
  Settings has a control for each (which enabled languages are public, each language's URL prefix and slug policy, with the defaults shown), and
  `papyrus guidelines languages list [--set-public TAGS] [--set-prefix TAG=PREFIX] [--set-slug TAG=POLICY] [--dry-run]` shows and sets the same keys. Both are
  checked by the one validation in `language_serving.py` before saving (the console through the `describeEditorialLanguages` query), and a save keeps every
  key of the stored object that it did not edit.
- **A Story's language.** `story_language(item, settings)` is the one place that says which language a Story is written in.
  Every Story today is a primary-language Story; when the multilingual plan's `Item.language` field exists, this function reads it
  and nothing else changes. `checkItemVersion`, the copy-edit gate, the idea gate and the agent context pack all ask it.
  `checkEditorial`, `suggestEditorialRewrite` and `tryEditorialPolicy` take a required `language` argument; the article editor
  sends the Story's language (`storyLanguage` in `lib/editorial-checks-settings.ts`). `papyrus guidelines checks run|suggest|pack`
  take `--language`, default the site's primary language.
- **Every policy has a language.** `EditorialPolicy.language` is a tag or `*` for a language-neutral policy (placeholder leaks, tool
  URL parameters). A check composes the pack for its language: the `*` policies, the base language's (`es`) and the variant's own
  (`es-419`). Where two share a key, a section's policy replaces the publication's, and within a scope the more specific language
  wins. English phrase rules never run on Chinese text and Chinese rules never on English. The pack version starts with the
  language (`zh-Hans-<section>-<fingerprint>`); its fingerprint also covers the version of Humanus's language pack (1.1.0 in
  Humanus 0.37), so a stored check is not reused once Humanus reads that language differently, and the check result names the Humanus language pack and its version
  (`language: {tag, version}`). Because the pack version changed shape, the first check of each saved version after this
  release runs once more (only for versions someone checks or saves; there is no sweep). A starter-pack policy is written for its pack's language; a policy drawn from the writing
  guidelines for the site's primary language, or for its overlay's language. Two languages may use the same key (both the
  Spanish and the Chinese typography packs have `quotation-marks`), so new policy ids are `<scope>#<language>#<key>`.
- **Policies saved before languages existed** have no `language`. The deploy's `ensure_default_policies` (and `papyrus guidelines
  ensure-default-policies`) writes it once: the starter pack's language for a `starter:<pack>` policy, otherwise the site's primary
  language. The record keeps its id and version. Until then a check that meets such a policy is refused, naming it; nothing guesses.
- **Enabling a language brings its starter rules.** `ensure_default_policies` imports the default starter packs of every enabled
  language once (`DEFAULT_STARTER_PACKS`): English `ai-writing-tells`; Spanish `typography-es`, `ai-writing-tells-es` and `initialisms-es` (standalone "AI" becomes "IA"; DNA, HIV, GDP, NATO and WHO become ADN, VIH, PIB, OTAN and OMS; "OpenAI" and other English names stay), plus
  `word-choice-es-419` for `es-419`; Simplified Chinese `typography-zh-hans`, `translationese-zh-hans` and
  `ai-writing-tells-zh-hans`. They run on the next deploy after the setting changes, or at once with `papyrus guidelines
  ensure-default-policies`; `papyrus guidelines set-languages --enable TAG` changes the setting and imports them in one step. All of them are advice (`info` or `warn`): Humanus marks each policy's evidence grade (measured, normative,
  folk), and a rule may only drive rewrites once it is about 9 in 10 correct on held-out examples in that language. A pack added to a
  language's starters later reaches a site that enabled the language earlier on its next deploy, once (the packs applied are recorded in the
  settings' `defaultStarterPacks`); a policy an admin edited or deleted is never added back.
- **A language's register is a choice of the language's overlay.** The writing guidelines overlay for a language that offers a register
  takes `register` (`usted` or `tu` for Spanish; `REGISTER_PACKS` in `editorial_languages.py`). Saving the overlay with `register: usted`
  draws the policies of Humanus's `register-es-usted` pack for that language (it flags a `tú` imperative that opens link text, such as
  `[Lee la fuente]`, with the formal repair `Lea`); saving it with `tu`, or without a register, disables them again. Nothing in the code
  guesses a register from the tone's prose. The shared guidelines, and a language that offers no register choice, refuse the field. The
  translator is told the register with the overlay's other notes. A repair with a `replacement` is applied by code in a translation run, so the
  correction needs no model call.
- **Writing guidelines per language.** The publication's voice, audience and binding rules are written once and apply in every
  language. A language overlay (`papyrus guidelines save-revision --kind writing --language zh-Hans`, optionally with `--section`) holds only
  what is particular to the language: register notes, words to prefer and avoid, the target locale's conventions for naming
  people and organisations, glossary entries. `papyrus guidelines resolve --kind writing --section security --language zh-Hans`
  lays the publication's document, the section's, the Chinese overlay and the section's Chinese overlay over each other and says
  which layer each field came from. Saving an overlay draws checks written for that language only. An overlay cannot set binding
  rules (they are ignored with the warning `language_constraint_ignored`). The locale's conventions are expressed there and in the
  glossary, never by leaving out or changing a fact.

**Always there, configured as data.** Every Papyrus site's backend and newsroom include editorial
checks; there is nothing to enable in `papyrus.config.ts` and no per-site code. They are on by
default. A publication turns them off, or changes how they run, in Administration → Editorial
checks → Settings, which writes `EditorialCheckSettings` in the site's own backend (`enabled`,
default true when no record exists). Turning them off only stops checks and rewrites: the function,
its least-privilege IAM grants and the policies stay. Before the first deploy, set
the Amplify secrets `TYPESAFE_API_KEY` (Jev, the decision model) and
`OPENAI_API_KEY` (rewrite suggestions and drafted questions). Without
`TYPESAFE_API_KEY` judgment policies report "not configured" and rule policies
still run.

**Data.**

| Model | Who | What |
|---|---|---|
| `EditorialPolicy` | editors read, admins manage | One policy: key, scope (`publication` or a section key), language (a tag or `*`), version, title, guidance, severity (`info`/`warn`/`error`), enabled, detectors (Humanus `policy-pack-v1` detectors), examples, rewrite guidance, source (`custom` or `starter:<pack>`). A section policy replaces the publication policy with the same key for that section's articles. |
| `EditorialCheckSettings` | editors read, admins manage | One row, id `settings`: `enabled` (default true), `languages` (primary and enabled, and how each is served: public, prefixes, slugs), lanes, decision and rewrite models, the judgment-check deadline (default 20 s, inside AppSync's 30 s), token budget, examples per question, house guidance, check while typing, publish warning. |
| `EditorialFeedback` | editors create and read, admins manage | An editor's decision on a finding (`accepted`, `fixed`, `dismissed`, optional reason). Judgment decisions keep the sentence's text so later checks can use it as an example; `recalibrateEditorialPolicies` turns them into per-detector calibration. |

**Operations.** All are handled by one function that composes the policy pack
and calls Humanus: `checkEditorial` and `suggestEditorialRewrite` (editors),
`tryEditorialPolicy`, `draftEditorialQuestions`, `importEditorialStarterPack` and
`recalibrateEditorialPolicies` (admins), and `describeEditorialLanguages` (the `languages` setting checked by the serving rules, reads and writes nothing). Nothing is open to guests. The function
may call `appsync:GraphQL` only on the model operations it needs (the list is `EDITORIAL_CHECKS_FUNCTION_FIELDS` in `amplify/functions/editorial-checks/wire.ts`).

**Newsroom.** The article body is a CodeMirror editor; when checks are on,
findings are underlined in place (wavy for violations, dotted for "needs your
judgment") and listed beside the editor, grouped by policy. An editor can apply a
deterministic fix, ask for rewrite options for a finding or for any selected text
(with an optional note), mark an unsure finding as a real problem, or dismiss it
with a reason. Publishing is never blocked: open findings only produce a warning.

**The copy-edit step's flags.** On a Story's checklist the copy-edit step lists the
flags it waits on: each open violation or review finding of warning or error severity
of the working version, with a Dismiss that asks for a reason, and the dismissed ones
with their reason, who dismissed them and when. When the step cannot close, the panel
says which flags are open. The panel reads them with the `copyEditFlags` query and
dismisses with the `dismissFinding` mutation of the site's content function; both run
the same `dismiss_on_version` as `papyrus guidelines findings dismiss`, so the reason
lands in the version's `findingDismissals` metadata the same way. The person's name
comes from their own profile, never from the request
(`features_backend/stories/copy-edit-flags.feature`).
Administration has an Editorial checks panel for policies (including the
AI-writing tells starter pack, a "try it" box and drafted judgment questions),
settings and recalibration.

**Checks run by themselves.** The editor checks the body a moment (two seconds) after the body or section
stops changing, one check at a time (a result for text that has since changed is dropped), and again as soon as
a save finishes. Findings mark the body and fill the panel with no click. `checkWhileTyping` in the settings
controls this: on by default, and a missing or null value counts as on; only an admin setting it to false stops it
(the Check now button still works). A failed check shows its error in the panel and is not retried until the text
changes. Each save also asks the server to check the saved version (`checkItemVersion`), as `papyrus stories
save-version` and `papyrus_save_story_version` do, and the result is stored in `EditorialCheckRun` for that version.
Results are keyed by the version's content hash plus its section: identical content is never checked again (the
stored result is kept, or copied to a new version with the same content), while a check whose judgment lane did not
finish is retried on the next update. A failed server check never undoes the save.

**The copy-edit gate.** After copywriting saves a version, `papyrus guidelines apply-copy-edits --story LINEAGE [--version ID] [--no-suggest] [--dry-run] [--json]` (and the Tactus tool `papyrus_copy_edit_story_version`) sorts the findings. It never publishes and never moves a stage.

- **Mechanical fixes are applied.** Mechanical means a deterministic replacement that the site's own policies declare: a rules finding that carries a `replacement`. That is a phrase policy that names what the phrase becomes (a stale product name, say), or the built-in `uncontracted_forms` check in a policy the site enabled because its house voice wants contractions. Policy data decides what is mechanical: a policy with no replacement, and every judgment (classifier) finding, is never rewritten by this step. Overlapping edits keep the first; an edit whose text no longer matches the finding is skipped. All the fixes land as one new version with the reason `copy edit: N mechanical fixes (policy ids)` and the author `AI`.
- **Everything else stays a finding with rewrite options.** The new version is checked in full, and each surviving violation or review finding that quotes text (not `info` severity) gets up to three rewrite options from the same operation as the editor's Rewrite options button. They are stored in the version's `EditorialCheckRun` on the finding as `suggest` (id, replacement, rationale, `factVerificationRequired`, `unresolvedQuestions`), and the run's `lanes.copyEdit` records the count of fixes and how many options were attached. Nothing is applied. No provider key means no options: the result and `lanes.copyEdit.options.unavailable` say so once.
- **A surviving error finding holds the story.** If a violation of `error` severity survives, the result has `hold: true` and a `reason`. Return `{version, hold, reason}` from a stage bot and the engine raises a flag review request instead of advancing ([automations](automations.md)); the command line raises that flag itself (`rr-copy-edit-<version id>`). A clean or warn-only version carries `hold: false` and the engine advances it as it does after any bot.
- **Running again on the same text does nothing**: a version whose stored check already carries `lanes.copyEdit` is skipped without a model call.
- `--dry-run` prints the mechanical fixes and writes nothing. The step writes through the caller's credentials, so a role that may not write `EditorialCheckRun` still gets the new version and the result, with `checkRun.stored: false`.

**Odd editorial context never stops a check.** A section value that matches no `NewsroomSection` (matched by id,
slug or name, ignoring case; or ambiguous) checks against the publication's policies with no section guidance. A
publication with no current mission, or more than one, checks without the mission and its judgment lane is
skipped. Both log a warning that names the publication. Real failures (the provider or Humanus being unavailable)
still surface as an error in the panel.

**Reading a check from the command line.** `papyrus guidelines versions check --item VERSION_ID` prints the summary line and then every finding, violations first and then those for review: status, severity, policy, probability, id, message and excerpt. `--json` prints the summary and the full findings. A judgment that is about the whole story has no passage to quote, so Humanus gives it an empty excerpt (and one id per detector, so the id does not change when the text does); Papyrus starts its message with "Applies to the whole story." so it never reads as a missing excerpt.

**When a stored check is reused.** A saved version is not sent to the provider again when a stored check of this
version, or of a recent earlier version of the same story, has the same content hash, the same section and the same pack
version, finished every lane the settings turn on (`ran`, or `skipped` for want of a mission), and left no lane
`unavailable`, `failed` or `partial`. The pack version (`packVersion` on the check run) ends in a fingerprint of the full
text of the policies that apply and the pack guidance, so a policy that was added, edited in place without a new version
number, enabled or disabled makes the stored check stale. Nothing else is checked when a policy changes: the version is
checked again when someone asks (`papyrus guidelines versions check`) or on its next save. A reused answer says so: the
JSON has `reused: true`, `reusedFrom` and the original `checkedAt`, and the summary line reads `reused: not checked
again, same text and policies as the check of <time>`; a fresh one reads `checked now`. Cross-story boilerplate findings
are the one part that is recomputed on a reused check. A check stored before the fingerprint existed has an old pack
version, so the first check of each such version after the release runs once more (one provider call per version, only
for versions someone checks or saves; there is no sweep). A lane that did not run is named on the summary line
(`judgment questions did not run (unavailable: no decision model is configured)`) and in `lanesNotRun` from the
Tactus `papyrus_check_story_version` tool, which also stops calling such a result `clean`.

**Passages copied across stories.** Each server check of a saved version (`checkItemVersion`, which `papyrus
editorial check-version`, `papyrus stories save-revision` and the article editor's save all use) and each `papyrus
editorial check --draft` (and `suggest --draft`) also looks for
boilerplate: a run of 12 or more consecutive words (the same `COPIED_RUN_WORDS` the reference copy guard uses) that
also appears, in the same order, in the latest version of another story on the same site. Each shared passage becomes
one finding under the policy id `cross-story-boilerplate`, severity `warn`, whose message names the other stories by
slug and lineage. It exists because a closing section pasted into seven articles goes stale in all of them at once.
It lives in Papyrus, not Humanus, because it needs the site's other stories; it is string matching with no model
call. The other stories' windows are built once per check. Rules:

- Compared: the latest current or draft version of every other story. A story's own earlier versions never count. Newsletter issues and their landing pages (any Story made with an `issueKey`) are never compared, in either direction: an issue copies the openings of the stories it carries by design.
- Not compared: front matter, code, directive lines such as `::citations{}`, `[@key]` citation markers, link and
  image addresses, block quotes, and quoted text (inside straight or curly double quotes).
- Runs do not cross those excluded spans, so a quotation in the middle of a paragraph splits it.
- These findings are recomputed on every check, even when the story's own text is unchanged, because another story
  may have changed. They are stored in the version's `EditorialCheckRun` like any finding, so the editor and the
  filing gate show them. A policy-pack file (`--pack`) has no corpus, so the check cannot run there (see `notRun` below).
- A draft check runs this check through the same function a saved version uses (`with_cross_story_findings`), so the
  same passage gives the same finding either way. A draft file that revises an existing story names it with
  `--story LINEAGE` (lineage id or slug) so that story's own saved version is not counted as another story; without
  `--story` the draft is compared with every story on the site. A `--story` the site does not have is refused.
- A draft check lists every check that did not run in `notRun` (always present, an empty list when all ran), each
  entry `{"check", "reason"}`. With `--pack` it holds `{"check": "cross-story-boilerplate", "reason": "a policy file has
  no stories to compare with"}`. The command prints JSON only, so the same list is in the printed output.
- The function's role needs `listItemsByVersionStateAndUpdatedAt` (added to the least-privilege list); a site picks
  it up when its backend next deploys.

**From a file.** Operators and agents without a signed-in admin can load policies,
including judgment (classifier) questions, from a Humanus `policy-pack-v1` file with
`papyrus guidelines add-policies --file pack.json`, and write the site's policies back
out with `papyrus guidelines export-policies --file pack.json`. `add` saves what the
panel saves (new policies at version 1, changed ones at the next version, identical
ones untouched), `--dry-run` shows the plan first, and each policy's source records
the pack and actor. A judgment question is a `classifier` detector:
`{"id": "...", "lane": "classifier", "scope": "document", "question": {"type": "noul",
"instructions": "..."}, "violation": {"answer": "yes"}, "threshold": 0.7, "reviewAt": 0.4,
"message": "..."}`. Details: [operator-cli.md](operator-cli.md#editorial-policies).

## Content measurements

Besides policy findings, Humanus (0.42 and later) gives plain numbers about a text, and Papyrus shows them. Humanus owns every count: Papyrus hands it
the text, the Story's language and the headline, dek and blurb from the front matter, and lays out the answer (`src/papyrus_content/story_measure.py`).
They are deterministic (no model is called) and read the text in its language: words in English and Spanish, characters in Simplified Chinese.

- **Size:** units (words or characters) and reading minutes from the language's reading rate.
- **Structure:** sections (headings), paragraphs, the longest paragraph and sentence, and whether the headline, dek and blurb are present and how long.
- **Sourcing:** links and citations, how many per 500 units, and the share of paragraphs with none.
- **Change:** units added, removed and rewritten against another version, and the share of the text changed. Markup-only edits are not changes.

`papyrus stories measure-text` works on a saved Story or on a draft file before it is saved, and `papyrus stories save-revision` prints the same rows for the
version it saved and stores them on the version record (`metadata.measurements`, with `humanusVersion`, `measure` and `changeFromPrevious`). They are
guidance for an editor or an agent, never a gate: no limit is applied, nothing is blocked, and a check or a publish never reads them. Concept density,
which would take the Story's concepts as input, is a later slice. Executable spec: `features_backend/stories/story-measurements.feature`. Usage:
[checks guide](../src/papyrus_content/data/guides/checks.md#measure-a-draft-or-a-story) (`papyrus guide checks`).

## Names are left alone

A Story can declare the names in it with the front matter field `names` (a list: marks, parties, products). A style finding of the rules lane (hollow intensifiers, banned words) that lies wholly inside one of those names is dropped, because a name is spelled as its owner spells it and is not prose to restyle (TRULY inside the mark TRULY GREEK). A finding that reaches outside the name stays, and so does a finding from the judgment lane. The names are never guessed from capital letters; the Story's author (a person or the analysis procedure) lists them. A check that dropped findings says so in `leftAlone` (the names and how many findings). Spec: `features_backend/stories/editorial-checks.feature`.

