---
name: citation-check
description: Do the Fact-check step of a Papyrus Story — for every citation, confirm the source exists, quote the line that supports the sentence citing it, and swap in the most primary source available — then record it with `papyrus stories citations record`, which proves the quotes and closes the publish gate. Use when `papyrus stories procedure show` names `fact_check`, when someone asks to fact-check, source-check or verify a draft's citations, or before handing any draft to an editor to publish.
metadata:
  audience: editor
---

# Citation check

> **CLI syntax:** the exact commands are in `papyrus guide checks` (section "Fact-check the citations"). `papyrus stories procedure show LINEAGE` says what the fact-check step needs. Do not guess a flag.

Every Story publishes only after every citation has been checked. You do the reading and the judging; the command proves what code can (the source answers at its address, each quote is in its source, every source and passage is answered) and refuses anything less. It never judges support for you, so the honesty of the answers is yours.

A Story cites a source in any of three ways, and both are checked: a `[@key]` marker naming an entry in the front matter `citations`, or an ordinary inline link to an outside address (`[words](https://...)`). An inline link becomes a source keyed `inline-link-N` in the worklist, and the sentence holding it is its cited passage. Links within the site and pictures are not sources. Which way a Story cites is the publication's editorial choice; the check is the same. A passage or source the worklist marks `"carried": true` is a sentence (same words, same citations, same source address) that an earlier passing check already answered: leave it as it is and answer only the rest, which is what a tweak of a live Story needs. A `<Citation data={{...}}/>` component is not a Papyrus body syntax: a save or a publish refuses it, naming each one, and `papyrus stories citations convert LINEAGE` turns each into a `[@key]` marker and a front matter `citations:` entry (a dry run that prints the diffs; `--apply` saves it as the next version). A version saved earlier that still holds one is read as a source until it is converted, keyed `component-HASH` (a hash of its URL or DOI, so the same address cited twice is one source) or `component-position-N` when it has no address; its passage is the text right before it, as for a `[@key]` marker, and the worklist shows its title and author. `uncovered[]` lists citation-like markup the check cannot read (a `<Citation` that is not a plain object literal, footnotes, reference-style links): rewrite each as a `[@key]` marker or an inline link, because `citations record` refuses while any is uncovered. A source whose address redirects to a sign-in page is its own finding, `Source moved behind sign-in`: find where it is public now, or replace or cut it. A quote that is not found shows the closest line found in the source and a similarity. Quotes match past curly versus straight quotes, dashes, white space and ellipsis characters, never past a different word. Text given as `sourceText` is recorded with who supplied it.

An X post embedded with `::tweet{url="..."}` is a source too, keyed `tweet-ID`, and a passage cites it as `[@tweet-ID]` with no front matter entry. The worklist lists it under `embeddedPosts` with its address and the text of the snapshot saved with the Story. That snapshot is the source you read: the check never asks X, and your quote has to match it word for word. If the post changed on X since it was embedded, run `papyrus stories tweets refresh LINEAGE`, then ask for a fresh worklist. An embedded post that is a person's claim is a primary source for what the person said, and for nothing else the passage claims.

## The three questions, for every source

1. **Does it exist?** Open the citation's address yourself. A citation you cannot find at its address, by its title, or by its DOI is not a source: find where it lives now, or replace it, or cut the claim. Never invent a URL, a title, an author or a date.
2. **Does it say what we say?** For each passage citing it, find the line that supports the passage and copy it exactly. If the source says less than the passage (a number rounded up, "may" turned into "will", an allegation stated as fact, the wrong country or year), rewrite the passage to what the source says. If nothing in it supports the passage, find a source that does or cut the claim.
3. **Is it the most primary source available?** A news story, blog post or explainer usually rests on something you can cite directly: the official transcript or video of a speech, the order or bill or court ruling, the agency's own record or dataset, the original paper (the publisher's or the authors' copy, arXiv, PubMed Central), the organization's own report or announcement. Search for it, read it, and if it supports the passage, cite it instead (it may support it better, or show the write-up got it wrong). Keep a secondary source only when nothing more primary exists or can be read, and say where you looked.

## Steps

1. `papyrus stories procedure show LINEAGE` shows whether `fact_check` is open. Pull the version you are checking (`papyrus stories versions list`, then `stories export-files --version N` if the current one is not the one to publish).
2. Get the worklist: `papyrus stories citations worklist LINEAGE` (it is data: the version, a digest of its text, each source and each cited passage).
3. Read every source and fix the draft before answering: rewrite or cut unsupported claims, swap in primary sources (in the front matter `citations`, or in the inline link's address), and save the new version with `stories save-revision`. Every edit makes a new version, so get a fresh worklist after the last edit and fill that one in.
4. Fill in each source: `exists: confirmed`, `sourceKind`, `primary: true|false`, and `primarySearch` for any source that is not primary. Fill in each passage's `support.KEY` with the exact line. A site that will not give its text to a program (paywall, bot block, a PDF behind a form) needs its text copied from a browser into that source's answers as `sourceText`.
5. Record: `papyrus stories citations record LINEAGE` with the filled-in answers as its body (on the command line `--body-file answers.yaml`). Every finding is listed and nothing is recorded until none is left: fix each and record again. The step closes by you, with your quotes in its note.

## Rules

- Never mark the step done or skipped yourself. An exception is a decision for the editor; if a claim cannot be verified and cannot be cut without breaking the Story, ask the editor.
- A quote is evidence, not decoration: the shortest line that fully supports the passage, word for word, from the source the passage cites.
- Name a source by its own publisher and document, and prefer the original language and the issuing body's own site.
- Do not route around a site that refuses readers through scraper mirrors; read it in a browser and save its text, or use the authors' or the issuer's own copy.
- Do not contact anyone to verify a claim unless the publication's own policy says you may.
