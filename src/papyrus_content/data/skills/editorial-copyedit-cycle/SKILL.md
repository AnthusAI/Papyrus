---
name: editorial-copyedit-cycle
description: >
  Copy-edit Papyrus articles against the site's editorial policies with Humanus:
  `papyrus guidelines checks run` (command line only) (rule and judgment lanes), `papyrus guidelines rewrites suggest` (command line only)
  (rewrite options), a person's choice, then a new Papyrus version and, when
  authorized, a publish. Use when someone asks to check, lint, proofread or
  copy-edit a draft or recently published articles, to find AI-writing tells or
  claims that break house rules, or for rewrite options for a passage. Findings
  and options are advice; apply only what a person chose.
metadata:
  audience: editor
---

# Editorial copy-edit cycle

> **CLI syntax:** the exact `papyrus` commands for this work, with the flags each takes, are in the guides: `papyrus guide --list`, then `papyrus guide check-a-draft`. `papyrus <group> <command> --help` prints a command's real usage, its lane and whether it writes. Do not guess a flag.

Articles live in the site's **newsroom backend** (AppSync and DynamoDB in AWS),
not in Git. A site repository holds settings only. If a site repository still
has a content folder or submodule, it is stale: editing it changes nothing on
the site. Read a site repository's AGENTS.md from `origin/develop` after a fetch,
never from a local checkout that may be behind.

Papyrus keeps the publication's editorial policies in the CMS (Administration →
Editorial checks: `EditorialPolicy`, `EditorialCheckSettings`). Humanus checks
text against them in two lanes: **rule** policies (phrases, patterns, built-in
checks) and **judgment** policies, which a decision model (TypeSafe Jev) answers
sentence by sentence with a probability. Editors see the same findings in the
article editor.

## Before you start

Read `papyrus skills show editorial-copyedit-cycle --file references/before-you-start.md` before the first check: sign-in, the guidelines and what to read first.

## The cycle

Read `papyrus skills show editorial-copyedit-cycle --file references/the-cycle.md` for each round of checks and rewrites: the order, what to fix and when to stop.

## Save and publish

**Required:** after each `papyrus stories save-revision`, show the editor the console link of the version you saved (the `console ... story` row, or `papyrus links --story LINEAGE --version N`) before you ask to publish. Say so if the link is unavailable or unopened; never guess one.

**Show the draft.** After every saved version, run `papyrus stories preview show LINEAGE`, and again after each later save. In an MCP client that draws app views, it opens the draft beside the chat in the site's own layout and redraws with each new version. In one that draws none, the result is text (title and version), so also give the person the console link or `papyrus stories preview link LINEAGE` to see the layout.

- **Save** each edited article as a new version. The original version is kept,
  and the front matter carries over:

  ```bash
  papyrus stories save-revision <lineage --version-id <version-id>> --body-file new/<slug>.md \
    --reason "<what changed; who approved>" --author-label "AI" --dry-run
  ```

  `papyrus stories save-revision` writes unless `--dry-run` is passed. Run the dry run first, then
  the real save. Every save checks the new version. If that check fails (for
  example an authorization error under IAM), the save still stands. Re-run
  `papyrus guidelines versions check --item <lineage>-vN` from a signed-in session.
- **Publish** only when a person authorized publishing these edits. Copy editing
  never publishes as a side effect:

  ```bash
  papyrus stories publish <lineage> --version-id <version id of vN>
  ```

  Where the site requires a person's approval, the publish answers
  `approval-required` and files a review request instead of publishing: a person
  approves it in the Notification Center, which publishes that version. Do not
  publish again; report the request id. Publishing re-renders the site's pages for that item. `image-missing` means
  the version has no media row for an image its body uses. Report it; do not
  hand-edit `MediaAsset` rows.
- **Verify**: fetch the live page and look for an edited sentence. Check the
  version list with `papyrus stories versions list <lineage>`.
- **Roll back**: save the previous version's body as a new version and publish
  it.

## Policies

- `papyrus guidelines show-policy-pack [--section <section>]` (command line only) prints the composed policy pack.
- `papyrus guidelines import-style-profile --profile publications/<pub>/style-profile.yml` (command line only)
  turns a legacy style profile's lexicon, banned phrases, patterns, checks and
  guidance into publication policies (`--replace` overwrites policies with the
  same key).
- `papyrus guidelines add-policies --file pack.json [--dry-run]` (command line only) creates or
  versions policies from a policy pack, including judgment questions.
- New policies, the AI-writing tells starter pack, drafted judgment questions and
  recalibration from editors' decisions are also in Administration → Editorial
  checks.

Never loosen a policy (disable it, raise a threshold) to make a draft pass;
report the conflict instead.
