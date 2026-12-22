# Draft previews

Show a person a Story as readers will see it before it is published, and show the drafts on an index page when asked. Ryan, 2026-12-14: "we often will publish articles before we really should, just to see what they look like on the website. So, if we had a way to preview it, then that would enable us to be more disciplined about setting scheduled delivery, scheduled publishing times rather than doing it just to see what it looks like." Board: epic PPY-8b3eb5 (stable Story addresses), story PPY-afcd94, its follow-up tasks.

## What it is

- **A preview** is the Story's page, drawn by the same build a publish uses (template, cover, figures, citations, translations), at the Story's own **id address** `/<type base>/<id>/<slug>/`, with a large transparent **DRAFT** across it. It is `noindex, nofollow`, has no canonical link and no Markdown twin, and is in no sitemap, feed, `llms.txt`, search, announcement or email. When the Story is published the same address is the live page, with no redirect; when it is spiked or deleted the page is taken down. The design and the mechanics (storage, trigger, take-down): [Story public ids, "Draft previews"](story-public-ids.md#draft-previews).
- **`?drafts`** on an index page lists the drafts above the page, each with a DRAFT pill. The index pages stay static: the site writes one small file, `papyrus-drafts.json`, and the page's script reads it only when the address has `?drafts`. Without the option nothing is fetched, and the page is the page every reader sees. The view says it is not published and asks search engines not to index it.

## Privacy

A preview is **unlisted by link**, not secret. The id is eight hex characters; anyone who has the address can read the draft. This is Ryan's decision of 2026-12-11 ("It doesn't need to be a secure secret, a draft is already semi-public since we show the revision history going back before the publication date anyway"). The pages are plain files in the site's bucket; there is no per-request check and no sign-in, because a static site has nowhere to make one. Send the address only to the people who should see the draft.

The drafts list is on by default with previews (Ryan, 2026-12-14: "a default feature that should just always be enabled on Papyrus sites by default"), and a site can turn it off. The reason to: the drafts file names every draft (title, dek, address), so a visitor who adds `?drafts` sees them all without being given a link. A site where that is a privacy problem sets `urls.draftIndex` to `false`; previews by link stay on.

## Settings (`urls` in `web/projection.json`)

The preview itself has no setting: every site that addresses Stories by id serves drafts at their id addresses (Ryan, 2026-12-14: they cannot be discovered, because the address has the eight-character id in it, and an option to turn them off can wait until someone cares). `urls.draftPreviews`, which existed for a short time, is gone; a `projection.json` that still sets it fails with "Unknown urls settings: draftPreviews". A slug site has no stable address for a draft, so it has no previews.

| Setting | Default | Meaning |
| --- | --- | --- |
| `draftIndex` | `true` | `true`: the drafts file is written and the index pages carry the `?drafts` script. `false` is the opt-out, for a site that wants its drafts private: no file, no script, and the next full render takes an existing file down. |

`draftIndex` is a fixed site setting; a change reaches the pages with the next full render (`papyrus system pages project --all`).

## Getting the link

```sh
papyrus stories preview link STORY
```

prints the Story's preview address and a note; the same command runs over MCP. The state is `draft-preview` (the address is served now), `published` (the Story is live; the address is its page) or `unavailable` (previews are off, the site addresses Stories by slug, or the Story is spiked, retired or a kind with no page; no address is printed). `papyrus stories preview show STORY` draws the same draft inside the Papyrus app instead of on the site. After every saved revision the answer's hints name `stories preview link`. The guides `write-story` and `publish` and the `copywriting` skill say: preview, then schedule the publish ([Scheduled publishing](scheduled-publishing.md)); never publish to look.

In the newsroom, an unpublished Story has a **Copy preview link** button, in its drawer on the Board and on its own page. It asks the site for the same answer as the command when it is pressed, copies the address, and shows it with the note on who can read it; a Story with no preview address says why instead. A published Story has no button, because its address is the live page.

A save of a Story's text changes the preview within moments, because the page is rebuilt when the Item changes, never on a request. A Story that is already live shows its published version at its address: a newer unpublished version does not replace that address. Use the private editorial preview below.

## What the build does

`projection/standard/draft_marking.py` marks the page; `projection/engine.py` writes it and its record (`state/draft-previews/<lineage>`), and, unless `urls.draftIndex` is false, rebuilds `papyrus-drafts.json` from those records whenever a draft is added, changed or leaves (`_sync_draft_manifest`); `projection/standard/draft_index.py` is the file's shape and the script. The link command is `projection/draft_preview.py` (`preview_link`).

Specs: `features_backend/site/draft-previews.feature`, `features_backend/guidance/story-next-step-hints.feature`. Code tests: `src/papyrus_content/story_preview_link_test.py`, `projection/standard/draft_index_test.py`.

## Not built yet

- A signed-in-only policy for the static first-draft preview. Its address is served from the public projection, not the private editorial review route below.
- Anth.us's legacy `state: draft` / `?drafts` feature (`web/cards.py`) can be replaced by this; it is left as it is until Anth.us is on a release that has this (PPY-5815c8).

## Reviewing a pending change to a live Story

On a dedicated publication, open the saved draft in the newsroom and choose **Preview this revision on the publication**. The production-host link opens the pending revision in the publication's article layout. The clean draft is the default. **Show changes** adds a labelled comparison of the changed text blocks, without replacing the article or its figures and links. **Hide changes** goes back to the clean view.

The preview is not the live article. The separate `/api/story-preview/<public-id>/<newsroom-version>` route requires the publication's verified editor or admin sign-in, even if someone knows the link. On sites with a separate newsroom host, sign in there in a normal tab, then return to the preview. The publication URL displays a private, sandboxed render from that newsroom host without sending credentials or draft text through the publication shell. The route pins the exact draft and the published record it was compared with; copy the resulting address to review the same pair. If either record's content changes it refuses rather than silently comparing different revisions. This uses the actual published record, not the previous newsroom version. The response is private and not cached, indexed, saved to the public bucket, or included in listings and announcements. Publishing and existing previews for never-published Stories are unchanged.

Agents can ask for the same pinned editorial link via the CLI or MCP: `papyrus stories preview link STORY --version N`. Use the saved newsroom version number, not a published revision counter. Without `--version`, the command still gives the public first-draft or live address. The exact form refuses if that revision is not a pending editorial draft.

This first version serves original-language Stories on dedicated CMS deployments with the existing uncached `/api/*` CMS behavior. Shared deployments fail closed until the route can use a verified tenant session, and localized versions may still be reviewed in the newsroom. The diff labels removed and added blocks rather than using color alone; it is a textual comparison alongside the real layout, not a visual markup diff.

Pending reviews use the same article renderer and stylesheets as publication, with bounded reads for the draft, its nearby published links, and cited sources. They do not rebuild the publication's whole index. If an optional destination cannot be identified by a current Story/Reference association, a stable public ID, or exact canonical newsroom URL-intake identity, its normal citation/link is kept rather than searching the entire corpus. Site-wide rankings and incidental chrome populated by a whole-site build can differ; the article body, figures, and citation markers use the normal renderer.

Each pending article’s optional projection context uses at most 13 batched AppSync calls and 680 returned rows: two first pages of up to 32 direct Story edges, eight canonical corpus candidates, up to 32 exact citation lineages and 32 citation-edge keys with eight rows each, and three sets of up to 32 point reads (linked References, stable-ID claims, and PublishedItems). Secondary indexed queries request only the matching fields. This does not bound the pre-existing saved-version history lookup used to resolve the pinned revision.
