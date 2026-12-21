---
name: editorial-improvement
description: >
  Take full editorial ownership of one published or drafted Papyrus Story and
  make it better in every way that matters, then publish the result: a
  sharper thesis and structure, rewritten headline, dek and blurb, copy
  editing, fact checking and new sources, figures and headline-picture
  candidates, and typesetting (pull quotes, two-column comparisons, notes,
  callouts). The agent decides and acts on its own, and a person reviews the
  finished article as a whole, not each edit. Use this whenever someone
  hands an agent an article URL or Story and says to improve it, rework it,
  make it more engaging or accessible, give it a point, restructure it, fix
  its pictures or layout, or "do an editorial pass", even when they only name
  one problem (a headline word, a missing thesis, a confusing section) and
  say the agent may change anything else. Also use it for a batch of such
  articles, or to write approved article ideas end to end in the same
  trusted mode.
metadata:
  audience: editor
---

# Editorial improvement

> **CLI syntax:** the exact `papyrus` commands are in the guides: `papyrus guide --list`, then `papyrus guide write-story`. Write commands run by default. Preview with `--dry-run`. Never guess a flag.

This skill is the trusted, whole-article mode. Whoever assigned the work has
handed you editorial judgment. They want to come back to a finished,
published article that is clearly better, and review it as a whole. They do
not want a list of proposed edits or a question every few minutes.

So act. Choose the thesis, rewrite the headline, cut the weak section, redraw
the diagram, add the pull quote, publish, check the live page, and then
report what you did and why. Be assertive about quality. Be careful about
what is true and about anything that is hard to undo. The rest of this page
says where that line falls.

It is the opposite of the editorial copy-edit cycle (`papyrus skills show editorial-copyedit-cycle`),
where findings are advice and a person picks each change. Use that skill when
someone wants to choose edits one by one. Use this one when they said "make
it better, I trust you." For drawing a figure, follow the figures
skill (`papyrus skills show figures`). For new sources and reporting notes, see
`papyrus skills show reporting`.

## What you may change without asking

- **Thesis and structure.** What the piece argues, the order of sections,
  which examples stay, which go, and what gets added.
- **Headline, dek and blurb.** The dek sits under the headline. The blurb is
  shown on index pages and cards. Each makes the point at once, and the two
  must say it differently (see Write the dek and the blurb
  differently" in `papyrus guide write-story`).
- **Body copy.** Copy editing, plain-language rewrites, tone, length and a
  little humour where it fits.
- **Facts and sources.** New research, new References, corrected or narrowed
  claims, and citations.
- **Pictures.** New or redrawn figures, a different headline picture,
  captions and alt text.
- **Typesetting.** Pull quotes, two-column comparisons, notes and callouts,
  image layout and section headings.
- **Links.** Internal links to related Stories, and see-also relations.
- **Publishing.** Publish the improved version and verify it live.
- **Showing the draft.** After every saved version, run `papyrus stories preview show LINEAGE`, and again after each later save. In an MCP client that draws app views, it opens the draft beside the chat in the site's own layout and redraws with each new version. In one that draws none, the result is text (title and version), so also give the person the console link or `papyrus stories preview link LINEAGE` to see the layout.

## What stays the person's call

These are hard to undo or belong to someone else. Leave them alone, and say
in the report if you think one should change.

- **The slug.** Changing it breaks links unless a redirect is written. Keep
  it even when the headline changes.
- **Retiring, unpublishing or merging Stories.**
- **Star ratings, and accepting or rating References in an editor's name.**
  File new References as pending.
- **Approval records.** Never write an `approvedBy` record, an "Approved by
  NAME" credit or a figure approval for a person who did not give one. If a
  publish gate demands one, stop and report the gate. Do not satisfy it.
- **CDN purges beyond the Story's own pages, and new sections or concepts.**
  Use the nearest existing ones and say what is missing.
- **Anything the site's AGENTS.md or the assigner's brief reserves.**

## How to work

Read `papyrus skills show editorial-improvement --file references/how-to-work.md` when you start the work: the order of the passes and what each checks.

## Report

The assigner reviews the whole article from your report and the live page,
so make the report easy to check:

- **Live URL and version.** The published version id, and the URL you
  verified.
- **Thesis.** The candidate theses you considered, the one you chose, and
  why.
- **What the assigner named.** How you solved the specific problem they
  raised, with the new passage quoted.
- **Opening and closing.** The new opening and closing paragraphs, quoted
  verbatim.
- **Structure.** A short summary of what moved, what was added and what was
  cut.
- **Sources.** Sources added, and claims narrowed or dropped, with why.
- **Pictures.** What is live, plus the candidate pictures for A/B tests,
  each with its path.
- **Alternative headlines.** Two or three for A/B tests.
- **Problems hit.** Policy flags, Papyrus defects and site rendering
  problems.
- **Left alone.** What you chose not to do, and anything on the person's-call
  list that you think should change.

## Assigning this work

When briefing an agent with this skill, give it:
- the article URL or lineage
- the specific problem, in the person's own words
- the site, and the CLI version to use if it differs from the default
- a working folder
- anything else reserved for a person

Then let it work, and review the published result.
