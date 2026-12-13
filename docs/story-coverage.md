# Coverage lookup: what the newsroom already covers about a lead

Specifications: [existing-coverage-lookup.feature](../features_backend/stories/existing-coverage-lookup.feature) and [coverage-check-step.feature](../features_backend/stories/coverage-check-step.feature). The checklist step that uses it is described in [the Story procedure](story-procedure.md#the-coverage-step). Epic PPY-f6ee88, stories PPY-1ef7bb (the lookup) and PPY-f6f19d (the step).

Why it exists (Ryan, 2026-12-13): an agent researching AI-assisted newsrooms searched the web before Papyrus and pitched an angle Machines on Machines had already covered in "Vibe Journalism" (the same Tucson case and Reuters Institute reporting). The new material was narrower: Stuff's system treated an updated police release as a fresh story. Nothing in the agent's path asked the archive first; "Add related associations" comes after drafting. The lookup is that question, asked before the pitch is committed.

## The command

```bash
papyrus stories coverage "Stuff's system treated an updated police release as a fresh story"   # the lead's own words
papyrus stories coverage --reference REFERENCE_ID                                              # a Reference already in the corpus
papyrus stories coverage --url https://example.org/the-report                                  # an address already in the corpus
papyrus stories coverage --story LINEAGE_OR_SLUG                                                # a Story, by its text and the References it cites
papyrus stories coverage --reference REFERENCE_ID --limit 15 --json
```

Exactly one lead. It is one read operation in the shared command registry, so the command line and the hosted `papyrus` tool run the same handler (`mcp_coverage.StaffCoverage.story_coverage`) with the same arguments (`lineageId`, `reference`, `url`, `text`, `limit`); an agent with only the MCP connector has it. It writes nothing and calls no model. It needs an editor or an admin on a hosted site.

## What it answers

A short ranked list (`--limit`, 8 by default; `total` counts every hit) of published Stories and active drafts of any Section and any age. Spiked and retired Stories and translations are left out, as in `stories search`. Each hit has:

| Field | Meaning |
| --- | --- |
| `lineageId`, `title`, `published`, `stage`, `status`, `stars`, `section`, `publishedAt` | what the Story is; a draft has `published: false` and its stage |
| `covers` | what it already says: its dek, else its blurb or subtitle |
| `show`, `console` | `papyrus stories show LINEAGE` to read it, and its newsroom console link (`console` is built from the Story's id and is absent when the console address is unknown, `consoleNote` saying so; `papyrus links --story LINEAGE` is the authority for a Story whose public id was pinned by hand) |
| `evidence` | one entry for each reason it is listed (below) |
| `evidenceKinds` | the sources that named it; more kinds rank higher |

The list is a pointer. Read the Stories (`papyrus stories show`) before deciding what overlaps.

## The three sources

Each source that ran is reported in `sources` as `{"found": N, ...}`. **If any search is broken, the command fails with that error** (the normal operator or MCP error) and there is no partial answer: an answer is never "no prior coverage" because a source could not look. The one source that can be absent without an error is **topics**: a site with no stored topic analysis (no cluster context) has no cluster source, so `sources` has no `topics` entry.

1. **keyword**: the lead's words against the search document's Stories (published or not). Each word is weighted by how rare it is among the Stories (`ln(1 + N / df)`), a word in a title, dek, blurb or address counts double, and a Story's rank is the share of the lead's weighted vocabulary it holds. Evidence: the rarest words it shares and the share. The command fails when the search document is not built or unreadable.
2. **references**: Stories that share a Reference with the lead through the Story-Reference links (`topic_stories.reference_links`, one indexed read for each Reference). A `--story` lead shares the References it cites; a `--reference` or `--url` lead is itself the shared Reference; free text has none, so the accepted References that match its words stand in, and the evidence says "cites a Reference that matches the lead's words". The command fails when the lead's links cannot be read.
3. **topics**: the lead's vector placed into the latest stored cluster context (`topic_context.place`, the same placement the pending pile uses: the nearest cluster whose reach the vector meets), and the published Stories linked to that cluster's members, of any age and any Section, with their stars. `placements` say which cluster each vector fell in (`via` names it: a Reference, or the lead's text), or that it was outside every cluster. The context is read from `topics/context/latest/` (written by `papyrus topics context`, which needs a finished `papyrus topics model` analysis) and `placedAt` says how old it is; nothing is fitted or placed again here. Where the vector comes from:
   - a `--reference` or `--url` lead: the Reference's stored summary vector; a `--story` lead: the stored vectors of the Reference(s) it cites;
   - **free text**: embedded here (`lead_embedding.py`) with the model the summary vectors use (`text-embedding-3-small`, or the site's `PAPYRUS_EMBEDDING_MODEL`, no dimension override) from the first 2,400 characters of the text, the slice of a page's text a summary vector takes. Nothing is embedded unless a cluster context exists. The call is billed to the site: its tokens go to the usage ledger, and the source reports `embedding: {model, tokens, costUsd}`.
   - The OpenAI key is read the way server-side calls read theirs: `OPENAI_API_KEY` when the process has one, else the SSM SecureString named by `PAPYRUS_OPENAI_KEY_PARAMETER` (the site's `/amplify/shared/<appId>/OPENAI_API_KEY`). The hosted tools function is given that variable and the grant to read exactly that parameter. On the command line an operator sets the variable and reads with their own AWS credentials, or sets `OPENAI_API_KEY`; a signed-in editor with neither cannot embed, and the command fails saying so.
   - **No fallback.** If the lead cannot be embedded (no key, the parameter unreadable, the request failed) or its vector does not have the clusters' dimension (another model), the command fails with that error, and it fails when the topic store or the vector index cannot be read. When no context is stored (`papyrus topics context` makes one), or the lead has no Reference with a stored vector to place, there is no topics source and nothing is embedded; that is not an error.

## Not the trend scan

`papyrus ideas generate-from-trends` and the other [idea pipeline](idea-pipeline.md) reads find emerging leads among recent References. This command takes one lead and checks it against the whole archive. They are separate on purpose.

## Costs and limits

Two indexed or keyed reads and one object read: the search document's shards (kept 20 seconds by the reader), the link index (25 keys to a request), the stored context and the lead's Reference vectors (100 keys to a request). No table is scanned and nothing is embedded or fitted.
