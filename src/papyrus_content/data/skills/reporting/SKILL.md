---
name: reporting
description: Research a Papyrus story while recording immutable draft versions, consulted and cited references, and attributed reporting notes in its publication.
metadata:
  audience: editor
---

# Reporting

> **CLI syntax:** the exact `papyrus` commands for this work, with the flags each takes, are in the guides: `papyrus guide --list`, then `papyrus guide write-story` and `papyrus guide find`. `papyrus <group> <command> --help` prints a command's real usage, its lane and whether it writes. Do not guess a flag.

Work on the assigned topic and publication. Inspect repository instructions and active work; preserve other agents' edits. The reusable skill belongs in Papyrus, but editorial records belong in the selected publication's backend, never its product tracker. Before writing, verify the publication repository/configuration, endpoint and authoring identity, then read the existing Item to resolve its actual `lineageId`; an Item version id is not the story lineage. Keep the assigned stage and unpublished status unless authorized otherwise. Use project Kanbus for scoped development work, not as an alternative editorial store.

A story is an Item lineage. All drafts, Reference links and Messages hang off that lineage. Never overwrite historical article text: every article change is a new version. The supported save operation marks the previous version superseded without replacing its text. Attribute agent work as "AI" and do not invent human authorship, unless the site's byline policy in your context pack says otherwise. Messages come only from people: never write a `Message` for machine work, and never run `papyrus stories notes create` without `--agent` (that is a person's note, and under a person's login it would carry their name). Record your own notes with `papyrus stories notes create --agent "AI"`.

## Current editorial context

Before research, fetch current guidance from the selected publication:

```bash
papyrus guidelines context show --story STORY_LINEAGE
```

Apply its `text` and precedence, surface conflicts/warnings, and record `contextHash` plus source revisions in the change reason of the version you save. Stop on unavailable required policy, scope mismatch or authorization errors. Never silently replace hosted policy with local seeds. Keep evolving policy out of this static skill and private doctrine out of reader copy.

## Preflight and source registration

Use the installed `papyrus` CLI or the project's existing Python environment (`poetry run papyrus` where configured). Inspect current help/source before execution; mutations currently write by default, with `--dry-run` for preview and no `--apply`. Do not repair deployment/schema/authentication problems or bypass the supported CLI to make a write succeed. If unavailable or blocked, provide each unexecuted command and the complete contents of every input file, clearly identifying what actually ran.

Name the site when more than one is signed in: `papyrus --site SITE_HOST <group> <command>` (or `PAPYRUS_SITE`); the flag goes before the group. Use only commands in this skill or in `papyrus <group>` listings. If your CLI has `papyrus guide`, read it first. On older builds `--help` may print only a usage line: then `docs/operator-cli.md` and `docs/story-reporting.md` in the Papyrus repository are the reference. Never invent a command, flag or relation name; if one is missing, say so in the handoff.

Read the captured text instead of re-fetching: `papyrus references text show LINEAGE --length 5000` prints a slice with its total length and `truncated yes|no`. When `truncated` is yes (the router reads about 400 KB of a page's HTML), a `note:` says the text stops mid-sentence, or it says `No captured text is stored`, say so in your notes rather than quoting the missing part. For sec.gov, EDGAR needs a declared `User-Agent` with a contact: never invent an address; ask the person for one or use the configured one, and prefer `data.sec.gov` submissions and companyfacts JSON for deal terms.

Find existing References by exact source URL in the selected publication. `stories references link --reference` takes a **Reference record id**: it loads that record and derives its lineage. `stories agent-note --reference` takes the **Reference lineage id**. Resolve both from records, never guess them.

If a source needs registration, register it by its address; it is approved at once, so register only a source you read and mean to use:

```bash
papyrus references create https://example.org/source --title "Source title" --rationale "why this source matters"
```

Read back the resulting Reference id and lineage. Do not fabricate a Reference id or silently accept a pending source; follow the publication's intake policy before promoting it to evidence. Record the registration command in the handoff.

## Check existing coverage before you pitch

Before you pitch a lead, create its Story or assign research, ask Papyrus what the newsroom already has on it. Searching the web first does not replace this: Papyrus holds what we have published and are drafting, and a pitch that repeats it wastes the research. The first step of every Story's checklist is `coverage` ("Check existing coverage"); do it before the research is committed, and keep it separate from the trend scan (`papyrus ideas generate-from-trends` (command line only) finds emerging leads among recent References; this checks one lead against the whole archive).

```bash
papyrus stories coverage "the lead in your own words"     # or --reference REFERENCE_ID, --url ADDRESS_ALREADY_IN_THE_CORPUS, --story LINEAGE
```

1. Run it with the lead as you would pitch it. Do not name the Stories you expect to find; the lookup finds them by words, shared References and topic clusters.
2. Read the Stories it lists with `papyrus stories show LINEAGE` (and open their console links); the list and the deks only point at them. Decide from what they actually say, not from their titles.
3. If the command fails with an error, a search is broken: you may not conclude there is no prior coverage, and the step cannot be completed from it. Fix the cause or report it (a free-text lead that cannot be embedded can be given as `--reference` or `--url` once it is in the corpus) and run it again. A site with no stored topic analysis has no cluster source; that is not an error.
4. Record the finding on the Story: `papyrus stories steps complete LINEAGE --step coverage --state done --note "FINDINGS"`. The note says what your new evidence adds beyond what the overlapping Stories already cover, and **one recommendation: update** (revise that Story), **follow-up** (a new Story building on it) **or new story**. For an update or follow-up, link the two Stories with both: a natural inline hyperlink in the copy, built from the existing Story's public address (never a slug), and `papyrus stories related link`. Skip the step only with a reason (`--state skipped --reason "why"`).
5. Pitch only after that. The step is enforced at the pitch: an idea at the idea stage cannot be given research (`stories assign-research`) or moved to the next stage while it is open. It never blocks editing or publishing a Story already under way, and a Story past the idea stage has no such step. A pitch that names the overlapping Story and says what is new in it is the standard.

Run it before `papyrus stories create`: with a lead that has no Story yet, the lookup takes the lead's text, and you record the finding on the checklist right after the Story exists. Details and the answer's shape: `docs/story-coverage.md`.

## Reporting sequence

The order of the steps for a Story, who does each and what comes next is defined once, in the Story procedure. Run `papyrus stories procedure show LINEAGE` to see it for this Story; the outline is the editor's step and comes after the research. Every Story has a checklist made from it: record a step you skip or find not applicable with `papyrus stories steps complete LINEAGE --step KEY --state skipped|not_applicable --reason "why"` (a skip without a reason is refused), and a review step is done only with a findings note. An open required step blocks publishing. Trust the `status` and `remaining` lines of `stories procedure show`: they come from the stored checklist, and a review or copy edit recorded against an earlier version reads `STALE: recorded against vN, story is now vM` and stays in `remaining` until you record it again (`stories steps complete --state done --note ...`) for the current version. Save the final version first, then run the reviews, so they are not stale.

1. Read back the story and its versions (`papyrus stories show`, `papyrus stories versions list`).
2. Research. Immediately attach every source you read as `consulted`; register it through supported intake if missing. Record findings with `papyrus stories notes create --agent "AI"` and in each saved version's change reason; do not append Messages. Separate source findings, attributed claims, inference and open questions; never claim more than the source establishes.
3. After each substantial article change, save a new version with a clear reason. Use valid Markus citation syntax and keys supported by the current renderer.
4. Change every Reference actually cited in the draft to `cited` with its matching Markus citation key. Leave uncited sources `consulted`.
5. Associate (below): tag Concepts, then link related Stories and References. Do it once the Story has a draft or a settled outline, and again if its subject changes.
6. Finish with a handoff (your final report, not a Message) listing unresolved questions, limitations and next reporting steps; raise a review request (`papyrus reviews raise --subject-type item --subject-id <version id> --mode soft_review ...` (command line only)) when a person must decide something. Read back versions, Reference roles/keys and notes; verify the publication, stage and unpublished status. Report the lineage, versions, references, notes, all commands executed, input files and any blockers.

```bash
papyrus stories show LINEAGE
papyrus stories versions list LINEAGE
papyrus stories save-revision LINEAGE --version-id <version-id> --body-file draft.md --front-matter "$(cat front-matter.yml)" --reason "what changed"
papyrus stories references link LINEAGE --reference REFERENCE_ID --role consulted --note "why it matters"   # --role is optional: any short label, or none
papyrus stories references link LINEAGE --reference REFERENCE_ID --role cited --citation-key KEY
papyrus stories notes create LINEAGE --summary "one line" --body-file note.md --reference REFERENCE_LINEAGE_ID --version 3
```

An agent note is saved on the story and shown labelled as AI in `stories show` and the Reporting trail. The newsroom records who ran the agent from the sign-in and the declared provenance (`papyrus guide provenance`); `--reference` and `--version` are optional.

**Required: show the editor the console link** of every Story you create, save a version of or materially change, and of every Reference or Concept you file or curate, right after the save and before you ask for approval to publish. Give the `story` row (`/stories/<public id>`, the current version, which survives slug edits); the `story-version` row means one exact version. Say so if a link was unavailable or not opened; never guess one. `stories create`, `stories save-revision`, `stories show` and `references show` print a `console` row; for anything else (a Concept, an Assignment, a review item, a Story you only read) run `papyrus links --story LINEAGE|SLUG [--version N] [--reference ID] [--concept NAME] [--assignment ID] [--review ID]`. Put the links in your final report, one per item, and say that a `story` link opens the current version. Never build a link by hand and never describe where to click; if the console address is unknown the command says so, and you report that instead. Addresses and what each does: docs/console-links.md.

`--front-matter-file` is optional after the initial outline when unchanged. Keep an auditable record of command results and inputs; do not claim a dry run or prepared command was executed as a write.

## Associations: Concepts and related content

Read `papyrus skills show reporting --file references/associations.md` before you tag a Story or link related content: which relations exist and how to choose.
