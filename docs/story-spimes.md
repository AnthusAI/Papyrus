# Story spimes

A story’s spime lets a reader answer a question such as “Which version said $1.5 million, and when did the newsroom correct it to $150,000?” The public timeline begins with the original publication date. Each subsequent entry records a change readers could see. A private draft, note or rating stays in the newsroom and leaves the reader’s Updated date unchanged.

## Put the history on a page

Use a standard Markus include in a story layout. The detailed form presents an open timeline in reverse chronological order. Readers open individual entries to inspect attribution, a correction’s public explanation or the comparison of published versions.

```markdown
::include{kind="spime" mode="detailed"}
```

Use `::include{kind="spime" mode="summary"}` for a compact timeline. The Updated include renders a date only after a public change later than first publication.

```markdown
::include{kind="story-updated"}
```

Python site hooks can call `page.story_spime(mode="detailed")` and `page.story_updated_date()` on the item page. Machines on Machines uses the latter beside the original publication date on articles and posts. The generic component supplies accessible disclosure controls, per-entry links, and side-by-side comparisons of rendered Markus blocks and retained pictures.

## Start coverage

After deploying and approving the completed feature, run the following operator command for the intended site. It stores the current UTC instant in that publication’s settings. Repeating it returns the same instant. Regenerate the site’s story pages through the normal projection workflow to show coverage on existing stories.

```sh
papyrus --auth iam system config start-spime-history
```

A story published earlier keeps its original date and shows when detailed coverage began. Its first later revision can compare against the version that was public at rollout. The rollout boundary supplies no authorship claim about the historical version.

## Record a correction

Use the ordinary story publication workflow. An editor or authorized agent can identify a publication as a correction and supply a reason and evidence approved for public display. The site’s existing approval rules still apply.

```sh
papyrus stories publish STORY --version-id VERSION \
  --public-correction 'The approved project budget was $150,000.' \
  --public-evidence-url https://example.org/public-minutes \
  --public-evidence-label "Approved meeting minutes"
```

The correction’s link identifies its dated entry and affected published version. Reader-facing version numbers come from the published record. Private draft saves do not advance them. A historical comparison requires retained snapshots, and a snapshot without a verified publication number has an unnumbered Before or After label. A recorded approval can accompany it. For AI edits, the entry identifies the vendor, product, model and version when disclosed. Interactive edits can also show the human’s approved public name. A provider withholding the version is reported as such. Earlier activity with no provenance stays unattributed. See `papyrus guide provenance` for session setup.

## Suppress sensitive material

Use the public correction’s identifier to withhold earlier versions across the story’s comparisons. Supply the retained picture’s source SHA-256 as well when it must be withheld anywhere it recurs. The correction retains its date and permalink. A comparison containing a suppressed snapshot is withheld in full, including its earlier explanation and evidence links. A later comparison that reintroduces a recorded withdrawn paragraph or picture is also withheld. The affected version number remains visible.

```sh
papyrus stories suppress-history STORY --correction-id CORRECTION
```

Repeat the same request if regeneration fails or the cache purge is still running. The result distinguishes a saved suppression from completed cache invalidation. Historical pictures are stored privately and appear in comparisons as embedded verified renditions. A missing historical picture gets an unavailable label.

## Read a newsroom history

The staff-only GraphQL query `storyActivityPage(lineageId:, limit:, cursor:)` returns `items` and a continuation `cursor`. Use the stable story lineage. Each page uses one DynamoDB Query on the tenant and lineage partition, newest first. Pass the returned cursor unchanged with the same story and publication. Equal timestamps are ordered by the event ID. A null cursor means the end. The public projector checks publication, disclosure and suppression before it renders entries.
