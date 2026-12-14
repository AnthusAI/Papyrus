# Check a draft

Check draft text against the site's guideline files and its editorial policies before saving it. Give the draft as the body (on the command line `--body-file PATH`, or `-` for standard input).

Rules a program can decide (listed words, patterns, lengths) are checked without a model. A rule that needs judgement is listed as not checked offline. The site's guidelines always apply; add a section's with `--section`:

```
papyrus guidelines drafts check --section news
```

The editorial checks use the site's policies and may take a while. `--story` names the Story the draft revises, so its own saved versions are not counted as other Stories:

```
papyrus guidelines checks run --story story-1  # (command line only)
```

Ask for rewrite options for one finding by its id, or for a passage of the draft. Nothing is edited:

```
papyrus guidelines rewrites suggest --finding-id f-3 --note "shorter"  # (command line only)
```

After saving a version, check it and read its findings:

```
papyrus guidelines versions check story-1-v2
```

## Read, change and save a site's guidelines
**Lane:** editor (signed in with `papyrus login` (command line only)). A site gets the guidelines door with its data API deploy; on a site that has not deployed it yet, `papyrus guidelines show` answers `service_unavailable`. `show`, `resolve`, `diff` and `history` only read. `save` writes immediately unless you pass `--dry-run`, and only an admin may save, or an agent acting for one (see "An agent saving for an admin" below).

A site keeps its guidelines as versioned documents: one per **kind** (`writing`, `image`, `video`) for the publication, and optionally one per section laid over it. An unknown kind is refused with the list of the kinds the site knows. Text lives in S3; every save makes a new version and the old ones stay. A save creates the version's row first (state `pending`, invisible to every read), attaches the files to it, and only then makes it current; if the upload fails, running the same save again finishes that version and nothing else is left over.

```sh
papyrus guidelines show --kind writing
papyrus guidelines show --kind writing --section security
papyrus guidelines resolve --kind writing --section security
papyrus guidelines resolve --kind writing --section security --language zh-Hans
papyrus guidelines resolve --kind writing --channel x      # also the rule files scoped to channel/x; the other channels are left out
papyrus guidelines versions list --kind writing
papyrus guidelines versions diff --kind writing --body-file ./writing.yml
papyrus guidelines save-revision --kind writing --body-file ./writing.yml --reason "Narrowed the audience" --version-id item-editorial-doctrine-writing-v1
papyrus guidelines save-revision --kind video --body-file ./video.yml --reason "First video guidelines" --version-id none
papyrus guidelines save-revision --kind byline --body-file ./byline.yml --reason "Satire uses pen names" --version-id none
papyrus guidelines save-revision --kind procedure --body-file ./procedure.yml --reason "Our Story steps" --version-id none
papyrus guidelines save-revision --kind agent-instructions --body-file ./agents.yml --reason "Our agents' roles" --version-id none
```

- `--language TAG` (writing and video) names a language overlay: only what is particular to that language (register notes, words to prefer and avoid, the locale's naming conventions, glossary entries), laid over the guidelines every language shares. `resolve --language` lays the language's overlays over the publication's and the section's and says which layer each field came from. An overlay cannot set binding rules. A language that offers a register (Spanish: `usted` or `tu`) takes it as the overlay's `register` field, which switches that register's checks on or off (`papyrus guidelines save-revision --kind writing --language es-419` with `"register": "usted"`); the shared guidelines refuse it. See [editorial checks](editorial-checks.md).
- Some kinds are site rules, the publication's alone with no section layer (`byline`, `figure-rules`, `procedure` and `agent-instructions`; see [site rules](newsroom-context-packs.md#site-rules)); a site with no saved document gets the default named there.
- `show` prints the stored document and its `expectedCurrentVersionId`: pass that to `save` as `--version-id`. A kind with nothing stored yet answers `not_found` with `expectedCurrentVersionId: none` in `details`: pass `none` for the first save. `--version N` reads an older version.
- `resolve` prints the effective document and `fieldSources` (which layer gave each field: the publication, the section, or locked by the publication) and `layers` (each layer's version and hash). A section with no document of its own resolves to the publication's. A site with no document of that kind resolves to nothing with the warning `<kind>_guidelines_missing`; that is not an error. Image guidelines are resolved for a Story and a use, with `papyrus images style resolve`.
- `diff` and `save --dry-run` compare the file with what is stored, field by field, and list the binding-rule changes (`constraintChanges`); they save nothing. A dry run of `save` prints `result.preview` with the same diff.
- `save` takes the document whole (JSON or YAML) from `--file`; the document is validated and every problem is listed by field in `details.problems`. A document equal to the current one makes no version (`unchanged: true`). `--version-id` must name the version you read: if someone saved since, the answer is `stale_version`; read again and apply your change to the new version.
- **An agent saving for an admin.** An agent in a signed-in admin's session saves any kind as that admin's session allows. An agent on the operator lane (`papyrus --auth iam`, the AWS credentials) names the person it acts for, their words and itself: `papyrus --site SITE --auth iam guidelines save-revision --kind image --body-file ./image.yml --reason "Review after the fact" --version-id ID --on-instruction-of PERSON --quote "THEIR WORDS" --agent NAME` (`--agent` defaults to the declared provenance's name). The saved version records the agent and the person with their words (`delegatedBy` and `instruction` on its `savedBy`), and `versions list` shows both. Nothing can verify the words; they are a record. The binding-rule limit below still holds.
- **Binding rules** (`constraints`) belong to the publication. Adding, changing or removing one needs an admin who is a person: with `PAPYRUS_ACTOR_KIND=agent` the answer is `human_required` and nothing is saved, even in an admin's session. An editor's `save` is `not_authorized`.
- `history` lists the versions newest first with who saved each, whether a person or an agent, when, and why.
- **Guideline files, checked offline.** A guideline can also be a folder with a `GUIDELINE.md`: flat front matter (`id`, `type: papyrus:Guideline`, `name` equal to the folder's name, `description`, `kind` writing, image or announcement, `scope` publication, `section/<id>` or `channel/<name>` such as `channel/x`, `channel/linkedin` or `channel/email`, `severity` error, warn or guidance, and optionally `language`, `avoid`, `prefer`, `pattern`, `maxLength`) and the prose as the body. Keys are flat, an unknown key or a nested value is refused, and the whole set is valid or refused. `papyrus guidelines files check --dir guidelines/ [--scope channel/x] [--language es] FILE...` (command line only) needs no site, sign-in or model: it reports listed words (whole words, any case), patterns and lengths, and lists every rule that needs judgement as `notCheckedOffline`, never guessing. The publication's guidelines always apply; `--scope` adds a section's or a channel's. `guidance` is never checked, `warn` is reported, and the exit status is 1 only when an `error` guideline finds something (2 when the guideline folders are refused). It reads and writes nothing. **Writing guidelines are stored as these files (schema version 2).** `papyrus guidelines save-revision --kind writing --dir guidelines/ --reason TEXT --version-id ID|none [--section KEY] [--language TAG] [--dry-run]` stores the folder as the next version of that kind and scope (a stale version is refused, as for any save); `papyrus guidelines files export --kind writing --dir OUT [--section KEY] [--language TAG] [--version N]` (command line only) writes the stored files back byte for byte; `diff --dir` lists the files that would be added, changed or removed. Every file of the set is for the lineage it is saved into: `scope` `publication` (or `section/<key>` for a section's set) and `language` the overlay's tag or none. A guideline with a fixed name is a **field**: the kebab-case name of a field of the writing document (`tone`, `voice-patterns`, `lexicon`, `glossary`, `headline`, `constraints`, `body-markus`, ...), severity `guidance`, and its value in the body (text, a `- ` list of sentences, or one fenced `json` block); `show` still prints those fields as the document, and the console (Administration, Policies, Writing guidelines) is a files editor: it lists the set, edits each file's front matter and body, adds and removes field files and rule files, shows each file's severity and derived check, and saves the whole set with `files`. Any other name is a **rule file**: `error` and `warn` ones each derive one editorial check (`guideline-<name>`), and `resolve` lists them as `guidelineFiles`, publication first, a section adding and never replacing one of the same name (`rule_file_shadowed`). A version saved before the conversion is history only (`legacy_version`); `papyrus system content convert-guideline-files [--apply]` (command line only) converts a site's JSON documents once (a dry run unless `--apply`, an admin who is a person), and is removed once every site has been converted; see [the cutover](guidelines-files-cutover.md). A `pods check` for guideline files comes with the pod checker, which does not exist yet.
- **Applying a picture** (`papyrus images apply C --story L --use cover --alt "..." --version-id V`). `--alt` is required and describes what the picture shows, written by someone who has seen it. Never copy the generation brief: it is an instruction to the image model ("No devils, horns..."), and alt text that is empty, equal to the brief or containing it is refused with `checks_failed`; the Story's `illustration` step stays open for a cover with such alt text. Apply leaves the picture `unreviewed`, with the site's review setting recorded on it; `--reviewed` (a person says they looked) is the only way to `human-verified`, an agent that passes it gets `human_required`, and `images review --decision keep` is person-only. If you have not seen the picture, say so and let the review request carry it; do not invent alt text.
- `--kind image` runs the image profile operations (the image style is read and saved here; `papyrus images style resolve` resolves it for a use). With `--section` it reads and saves that section's image document, the section layer `papyrus images style resolve` lays over the profile; a section without one keeps using its old visual style and visual guidance fields.
