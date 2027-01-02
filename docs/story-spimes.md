# Story spimes

A story’s spime lets a reader answer a question such as “Which version said $1.5 million, and when did the newsroom correct it to $150,000?” The public timeline begins with the original publication date. Each subsequent entry records a change readers could see. A private draft, note or rating stays in the newsroom and leaves the reader’s Updated date unchanged.

## Put the history on a page

Use a standard Markus include in a story layout. The detailed form presents a timeline in reverse chronological order. A full story spime starts collapsed, while the detailed published revision history starts expanded. Readers open individual entries to inspect attribution, a correction’s public explanation or the comparison of published versions.

```markdown
::include{kind="spime" mode="detailed"}
```

Use `::include{kind="spime" mode="summary"}` for a compact timeline, collapsed by default. Add `expanded="true"` or `expanded="false"` to either form to set the initial state explicitly. Individual entries start collapsed. The Updated include renders a date only after a public change later than first publication.

The article page ships the history control. The browser requests the public timeline when the panel opens and requests an individual comparison when its entry opens. Published history responses live under the site's `_story-history/` path. The generated `robots.txt` excludes that path for compliant crawlers while the article and its Markdown twin remain available as usual. History responses use a `no-store` cache policy and are regenerated or removed when the corresponding public history changes.

```markdown
::include{kind="story-updated"}
```

Python site hooks can call `page.story_spime(mode="detailed", expanded=False)` and `page.story_updated_date()` on the item page. Machines on Machines uses the latter beside the original publication date on articles and posts. The updated date is empty when it falls on the same calendar day as the first publication, read in `site.timeZone` (Ryan, 2026-12-14: an update on the day of publication is not shown); a site that draws its own pair asks `components.shows_updated(published, updated, time_zone)`. The generic component supplies accessible disclosure controls and side-by-side comparisons of rendered Markus blocks and retained pictures.

## Set the site's history mode

A site administrator selects one mode for every published story. Templates place and format the history within that policy.

| Mode | What readers see |
| --- | --- |
| `off` | No public history or derived Updated date. Newsroom audit records remain available to staff. |
| `published` | First publication and recorded changes to the public story. Sites that already activated published history keep their existing coverage. |
| `full` | Retained versions from the story's development through its currently published version, plus its public revisions. This includes records saved before the mode was enabled. |

For example, a story may have two saved drafts before first publication and a third saved after publication. Full mode shows the two drafts that led to publication. The third stays private until its version becomes public. A development entry shows the recorded time, attribution and the available content comparison. If an older version, image or actor was never captured or is no longer retained, the history indicates what is available. The existing correction and sensitive-material suppression workflow applies to development comparisons.

Retained headline images can show their public credit in the comparison. For a recorded cover approval that may be published, place the approved public display name in `coverImage.publicApprovalLabel` on the story version. Use the same `coverImage.srcPath` as the headline image and retain the recorded `approvedBy` and `approvedAt` or `pickedBy` and `pickedAt`. The comparison uses the public label. The newsroom account and internal approval fields stay private.

A "Headline image updated" comparison shows the headline picture on both sides. When one side had no headline picture (the first cover, or a cover removed), that side says "No headline image." A development version's pictures are read from its own MediaAsset rows, of its own tenant, and the stored file must match the digest each row records; this holds for a picture put on with `images apply` (the sign-in-only picture tools) and for one saved with its file from the command line. A row with no tenant on a tenant's Story is shown as "Historical picture unavailable."; such rows came from saves by a client with no tenant scope before PPY-716252 and are repaired with `papyrus system content adopt-tenant-data --tenant <id> --models MediaAsset` ([multi-tenancy](multi-tenancy.md#adopting-data-written-before-tenant-scoping)). Spec: `features_backend/site/spime-headline-image.feature`.

Use the site operator CLI after deploying a release that supports the setting. Apply the mode to already projected pages with the normal site-wide re-render and invalidation workflow. Use `--status` to check the re-render if it is still running. The page refresh guard reports the path count before a large invalidation.

```sh
papyrus --site YOUR-SITE --auth iam system config set-spime-mode full
papyrus --site YOUR-SITE --auth iam system pages rerender --all --dry-run
papyrus --site YOUR-SITE --auth iam system pages rerender --all --run
```

Use the same workflow to change modes, including switching to Off. A mode change leaves retained history intact. Existing sites keep their current public behavior until their site administrator changes the setting.

## Record a correction

Use the ordinary story publication workflow. An editor or authorized agent can identify a publication as a correction and supply a reason and evidence approved for public display. The site’s existing approval rules still apply.

```sh
papyrus stories publish STORY --version-id VERSION \
  --public-correction 'The approved project budget was $150,000.' \
  --public-evidence-url https://example.org/public-minutes \
  --public-evidence-label "Approved meeting minutes"
```

A correction identifies its date and affected published version. Reader-facing version numbers come from the published record. Private draft saves do not advance them. A historical comparison requires retained snapshots, and a snapshot without a verified publication number has an unnumbered Before or After label. A recorded approval can accompany it. For AI edits, the entry identifies the vendor, product, model and version when disclosed. Interactive edits can also show the human’s approved public name. A provider withholding the version is reported as such. Earlier activity with no provenance stays unattributed. See `papyrus guide provenance` for session setup.

## Suppress sensitive material

Use the public correction’s identifier to withhold earlier versions across the story’s comparisons. Supply the retained picture’s source SHA-256 as well when it must be withheld anywhere it recurs. The dated correction stays in the timeline. A comparison containing a suppressed snapshot is withheld in full, including its earlier explanation and evidence links. A later comparison that reintroduces a recorded withdrawn paragraph or picture is also withheld. The affected version number remains visible.

```sh
papyrus stories history suppress STORY --correction-id CORRECTION
```

Repeat the same request if regeneration fails or the cache purge is still running. The result distinguishes a saved suppression from completed cache invalidation. Historical pictures are stored privately and appear in comparisons as embedded verified renditions. A missing historical picture gets an unavailable label.

## Read a newsroom history

The staff-only GraphQL query `storyActivityPage(lineageId:, limit:, cursor:)` returns `items` and a continuation `cursor`. Use the stable story lineage. Each page uses one DynamoDB Query on the tenant and lineage partition, newest first. Pass the returned cursor unchanged with the same story and publication. Equal timestamps are ordered by the event ID. A null cursor means the end. The public projector checks publication, disclosure and suppression before it renders entries.
