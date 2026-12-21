---
name: copywriting
description: Turn Papyrus reporting and References into reader-facing story copy for a publication — evidence-first, in the publication's voice, attributed to AI, checked against the site's editorial policies before every save, saved as a new version, never published. Use when writing or rewriting a story, the body of a story that started as an idea, or a trend story drawn from several References.
metadata:
  audience: editor
---

# Copywriting

> **CLI syntax:** the exact `papyrus` commands for this work, with the flags each takes, are in the guides: `papyrus guide --list`, then `papyrus guide write-story` and `papyrus guide checks`. `papyrus <group> <command> --help` prints a command's real usage, its lane and whether it writes. Do not guess a flag.

Stories live in the publication's newsroom backend, not in Git. Resolve the
publication and the story lineage from its configuration and live records (an
item version id is not a lineage). Read the story's current version, its linked
References (`papyrus stories show LINEAGE`), and any reporting packets.
Do not substitute assumptions for missing reporting. Name the site when several are signed in (`papyrus --site SITE_HOST <group> <command>`). Use only documented commands and never invent a command, flag or relation name. A post has no byline: never write "By ..." into a post body.

The order of the steps for a Story, and what comes next, is defined once, in the Story procedure: run `papyrus stories procedure show LINEAGE` to see it. Every Story has a checklist made from it: record a step you skip or find not applicable with `papyrus stories steps complete LINEAGE --step KEY --state skipped|not_applicable --reason "why"` (a skip without a reason is refused), and a review step is done only with a findings note. An open required step blocks publishing. Every save is a **tweak** unless you say it is a **rewrite**: save with `--rewrite` when the claims, the argument or the structure of the Story changed (a new draft, a new angle, a reordered case, a conclusion that now says something else). A tweak (a fixed typo, a clearer sentence, a corrected number, a new cover) keeps the copy edit, the review lenses and skips, and a live Story publishes it judged only on what it changed; a rewrite reopens them. There is no size threshold, so judge by what the text now claims.

## Fetch guidance first

```bash
papyrus guidelines context show --story STORY_LINEAGE
```

Then read the site's writing guidelines resolved for the Story's section, with the
layer every field came from, before anything else you write:

```bash
papyrus guidelines resolve --kind writing --section SECTION
```

The agent context pack carries the same guidelines first (`papyrus assignments context-pack
--story STORY_LINEAGE --profile copywriter`). They are the site's voice, audience, words to prefer and
avoid, and binding rules; they add to this skill and never replace it. A `writing_guidelines_missing`
warning means the site has none yet: say so, and do not invent a voice.

The context `text` is the publication's mission and policy (and the section's,
when the story has one), in precedence order. The pack's policies carry the
house voice, banned phrases and judgment questions. **The same data instructs the
writer and the checker**: read each policy's guidance before writing, not only
after the check flags you. Required-policy or authorization failures stop the
pass. There is no offline policy mode, and doctrine is never copied into reader copy, public
repositories or logs.

## The writing contract

Read `papyrus skills show copywriting --file references/the-writing-contract.md` before you write or rewrite: what the copy must do and must never do.

## Check before you save

Run the site's checks on your own draft and fix what you can before anyone sees
it:

```bash
papyrus guidelines checks run --body-file draft.md  # (command line only)
```

Read `lanes`: if the judgment lane ran with zero detectors, or did not run,
claims and voice were not checked. Say so in your handoff. Fix rule and judgment
violations yourself. For anything you can't fix without new evidence, leave the
finding and report it. Then follow
`papyrus skills show editorial-copyedit-cycle` for options a person chooses.

## Social preview review (`review_social`)

Run `papyrus stories check-lenses LINEAGE --lens social`. Check C4 fetches the planned share picture; read its finding, do not assume. A built address proves nothing about the file. A WebP, AVIF, small, oddly shaped, missing, invalid or unreachable picture is a warning or "Could not check" (not verified), never a pass: make a JPEG or PNG share rendition and keep modern formats for the page, and do not pad or upscale a small image without recording it. Read title, description and picture together for relevance, legibility, alt text and misleading context. Record the tested URL, format, dimensions and result in the `--note` of `stories steps complete --step review_social`, saying what you verified directly and what you only infer about a platform. After publishing, fetch the live page, check `og:image` and `twitter:image` match the tested address and that the address fetches publicly; report CDN or platform preview-cache staleness separately. A separate share picture needs front matter `image` (`ogImage` is only a fallback after `image` and `cover`). Details: `papyrus guide publish`.

## Save, record, hand off

```bash
papyrus stories save-revision LINEAGE --version-id <version-id> --body-file draft.md \
  --front-matter "$(cat front-matter.yml)" --reason "what changed; context hash; sources"
```

Every substantial change is a new version; earlier
versions are kept. Follow the byline policy in your context pack (the default: attribute your work as "AI" and never invent human authorship).

- **Record provenance on the record, not in Messages.** Messages come only from
  people. Put the context hash and source revisions in the version's change
  reason. Report open evidence gaps and unresolved questions in your handoff.
  When a person must decide something, raise a review request:
  `papyrus reviews raise --subject-type item --subject-id <version id> --mode soft_review --reason "…" --ask "…"` (command line only).
- Keep the assigned stage and unpublished status unless separately authorized.
  **Never publish as a side effect of writing or editing.** Publishing is a
  person's decision, or a site's explicit automatic-publish setting.
- **Required, after every saved version and before you ask anyone to approve a publish: show the editor the Story's console link.** `stories save-revision` prints it as a `console ... story <url>` row: `/stories/<public id>`, which opens the current version whatever it is when followed (the `story-version` row is one exact version, and its page says when a newer one exists). The editor reviews the draft in the web console, not on a production page. If the row says `unavailable` (the console address is unknown) say so and give `papyrus links --story LINEAGE --version N --console-url ...` once they supply it; never guess an address, and say plainly if you did not open the link. Details: docs/console-links.md.
- **Show the draft.** After every saved version, run `papyrus stories preview show LINEAGE`, and again after each later save. In an MCP client that draws app views, it opens the draft beside the chat in the site's own layout and redraws with each new version. In one that draws none, the result is text (title and version), so also give the person the console link or `papyrus stories preview link LINEAGE` to see the layout.
- **To show a person how the Story will look on the site, give them its preview link: `papyrus stories preview link LINEAGE`.** The link is a public address that draws the draft in the site's real layout with DRAFT across it, never indexed, listed or announced. Never publish a Story just to see it, and never publish early to share it: send the preview link, then schedule the publish (`papyrus stories schedule`, see `papyrus guide publish`).
- Read back the result: `papyrus stories versions list LINEAGE`.

## Associate before publish

After the draft and the copy edit, the Story needs its Concepts and related associations. The full procedure, with decision rules, is in the reporting skill (`../reporting/SKILL.md`, "Associations"). In short:

```bash
papyrus knowledge concepts search "main subject of the story" --limit 10     # or: --list; names only if no vector index
papyrus stories concepts link LINEAGE --concept "Name" --note "why"
papyrus stories links suggest LINEAGE --limit 8
papyrus stories related link LINEAGE --to OTHER_LINEAGE --note "why"
papyrus stories steps complete LINEAGE --step concepts --state done --note "Tagged A, B. Left out C (too broad)."
papyrus stories procedure show LINEAGE     # related_content names what is missing and the exact command; it closes by itself once linked
```

- Relations are `tagged_with` (Concept tag, exact existing Concepts only, never created) and `see_also` (read this too, between Stories). A Reference is tied to a Story with `papyrus stories references link LINEAGE --reference REFERENCE_ID [--role LABEL]`, whatever the reason (consulted, cited, based on, or simply goes with the Story): one link, shown on the page's Related findings rail unless the citations list already has it. `related_to` is legacy: never write it.
- **"Link" one Story to another means both, every time.** (1) Work a natural inline hyperlink into the body copy, built from the other Story's public address (`story_public_path`: the id address on id-address sites, never a slug), and save it as a new draft version. (2) Store the relation with `papyrus stories related link`. A relation with no hyperlink in the copy, or a hyperlink with no relation, is not a link.
- Tag the Story first: `suggest-links` starts from the Story's Concepts and returns nothing without them.
- Do not purge anything; a link shows on the page within about five minutes.
- **Associations are part of drafting.** When the draft is saved, Papyrus stores the ranked suggestions on the Story and links the well-matching References itself (role `see_also`). The ranked Stories are not linked for you, because each needs its inline hyperlink in your copy: read them in `papyrus stories procedure show LINEAGE` (the `related_content` hint) or `papyrus stories links suggest LINEAGE`, work the good ones into the text, save, then store each relation. Do this before the Story goes to rating or publishing.
- The step "Add related associations" (`related_content`) is measured: it closes by itself when the Story has at least one linked Story and one linked Reference, and cannot be marked done by hand. Skip it only with a specific reason (it stays on the record and shows when the Story publishes). "Associate with relevant Concepts" (`concepts`) is closed with a findings note (what you added and what you left out, and why) or skipped with a reason. Run `papyrus stories procedure show LINEAGE` for the keys on your build.
