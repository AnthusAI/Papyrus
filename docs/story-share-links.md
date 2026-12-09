# Share a Story by URL

An editor can show a Story in progress, in the website's real public layout and labelled DRAFT, to people who have no newsroom sign-in. Open it with the **Share a draft** icon (Lucide `Share2`) on the Story, or with `papyrus stories share`. This is a general Papyrus feature for every site that builds its public pages with the standard front end. Status: built, not deployed to any site.

It is not the newsroom preview (that needs a sign-in and shows the editor), and it is not staging (whole site, editor and admin only, banner says STAGING). Giving a stakeholder editor access to show them a draft would also give them write access; a link does not.

## What the person chooses

| Choice | Options | Default |
| --- | --- | --- |
| Who can open it | **Anyone with the link**: a copy of the draft is put on the website itself, at an address nobody can guess; anyone who has the address can read it with no sign-in until it expires or is revoked. **Only people signed in to the newsroom**: nothing is put on the website; the newsroom shows the draft to editors and admins who are signed in. | Anyone |
| What it shows | **The current version**, which follows new versions as they are saved. **One version only**, which stays put. | Current |
| How long it lasts | 7, 30 or 90 days. There is no link that never expires. | 30 |

The dialog lists the Story's links: who made each, who can view, what it shows, when it expires, which version a static page shows, and a **Copy link** button for each active one. Publishing the Story ends its links; spiking it ends them too. A link made after publishing, for a later draft of a live Story, is fine; a link to the published version itself is refused, because that page is public.

## The two kinds

### A link for anyone: a static page, published like a Story

The content-actions function (the same path publish uses, never a laptop), holding the projection lease, draws the real page with the site's own projector and the DRAFT shell and writes it to the site's bucket:

```
<root>drafts/<token>/index.html          the page
<root>drafts/<token>/img/<hash>.<ext>    its own copies of its pictures
```

`<root>` is empty, or the site's `urls.basePath` plus `/` (so a site that serves only `/articles` from its own host keeps drafts under `/articles/drafts/`). Every object is `Cache-Control: no-store`. There is no server at view time. The URL is `<public origin>/drafts/<token>/`, on the site's own domain, so the stylesheets and links are the site's own and are left site-relative.

- **The only writer is `DraftStore`** (`projection/drafts.py`). It refuses any key that is not `<root>drafts/<token>/<name>` for a well-formed 43-character token, any `..`, empty or odd segment, and it never writes `drafts/index.html`. A laptop is never given one: `story_share_runtime.py` builds it from the function's own environment (site bucket, media bucket, CloudFront invalidation, lease). The 10-31 rule is therefore: **writes go only to the reserved drafts prefix, and only from the function.** No laptop guard was changed.
- **The projector leaves the folder alone.** This was a real hazard, shown by a probe on `develop`: `owns_page_key("drafts/<token>/index.html")` was true (any `.html` outside `css/`, `assets/` and `_` is a page the projector owns) and a `reconcile` listed it as an orphan to delete. The reserved prefix is now excluded in `reconcile` (the object listing, the orphan list, the deletion guard's count), in `project_item_pages`, and in both projectors' `owns_page_key`. A draft is never in the site index, so no sitemap, feed, `llms` file, search index, listing or Markdown twin is built from it, and the function writes no `.md` twin. A test projects the whole site with a draft present and compares every output byte for byte.
- **Not listable.** Nothing writes a `drafts/index.html`; the edge reads objects by key only (an origin access control on the bucket, no listing permission), and a request for `/drafts/` maps to the missing `drafts/index.html`, which is the site's 404.
- **A site that publishes its own pages under `/drafts/`** cannot share (refused at creation with the reason), because a reserved folder and a published page must never meet.
- **Pictures are copied.** Every picture the page asks for is read (a rendition from the site bucket by its public path, an upload from the media store through the Story version's own `MediaAsset` rows) and written under the draft's own `img/` folder with a content-hash name, and the page names only those copies. Nothing in a draft points at a shared media or rendition path, and everything is deleted with the page. The media store and the site's renditions are only read. Only `image/*` with a raster suffix (png, jpg, gif, webp, avif) is copied: SVG is not, because S3 cannot send a `Content-Security-Policy` and an SVG opened by itself on the site's own origin can run script, so a draft shows an SVG picture as missing.
- **Redrawing.** A link that follows the current version is drawn again after a save: the save schedules a `draft-refresh` task (an asynchronous invocation after the response, exactly like a publish's projection retry), so the save never waits on a render and a failure never fails it. A failed redraw is kept on the link (`renderError`, shown in the dialog and by `stories shares`), the previous page stays up, the task fails loudly so Lambda retries it and then dead-letters it, and the five-minute sweep tries again. The sweep also catches a save made by any path (the CLI, an agent, an in-place edit), by comparing the version and content hash on the page with the Story's current one. Pinned links are never redrawn.
- **Ending and removal.** Revoking through the function deletes the page and pictures, then asks CloudFront to forget them, before the answer returns. Publishing and spiking mark the links ended (a hook in `publish_item` and `move_story_stage`, so every path does it) and schedule a sweep, which removes the pages. If the edge call fails after the delete, the link says the page is "being removed" and the sweep asks again. See *Timing*.

### A link for signed-in people: a route in the newsroom app

`/newsroom/share/<token>` is a Next route in the newsroom app behind the normal sign-in. It asks the `renderStoryShare` query as the visitor's own session (AppSync allows only the `editor` and `admin` groups; the function checks the groups again from the identity AppSync supplies), and returns the same rendered page with real response headers. No page is stored. A visitor with no session is sent to `/newsroom/share/<token>/sign-in`, which signs in and goes on to the link. A signed-in visitor who is not an editor or admin, and every unknown, revoked, expired or ended link, gets the same plain "This link is not available" page. Pictures: renditions by their public address, uploads through the console's existing `/api/media` proxy.

## Timing

- **Revoke:** the page is deleted from the origin before the revoke answers. The edge is asked to forget it in the same call. Objects are `no-store`, so a default edge does not hold a copy; a site whose edge rewrites `Cache-Control` (the Anth.us viewer-response function sets `s-maxage=60` on every 200) can serve a cached copy until the invalidation completes, normally within a minute or two. If the invalidation call fails, the sweep retries within five minutes.
- **Publish or spike:** the links are ended at once; the pages are removed by the scheduled sweep that follows the save of the publish, normally within a minute, never later than one sweep interval (5 minutes) plus the sweep run.
- **Expiry:** nothing runs at view time, so an EventBridge rule runs the sweep every **5 minutes** (`amplify/publication/draft-sweep.ts`). A page can outlive its expiry by up to those 5 minutes plus the run (a few seconds, longer if the projection lease is busy) plus edge invalidation (about a minute): **under about 8 minutes**. S3 lifecycle rules cannot do it exactly: they expire by object age in whole days, and a redrawn page would start its age again.
- **Redraw after a save:** normally within a minute (the asynchronous task); if it fails, within 5 minutes of the problem clearing.

## What is lost compared with serving the page

S3 can set only a fixed list of response headers from object metadata (`Cache-Control`, `Content-Type`, `Content-Encoding`, `Content-Disposition`, `Expires`). So for a static draft:

- `Cache-Control: no-store` is set on every object, but a site whose edge overwrites `Cache-Control` (Anth.us does) can cache a 200 for up to its `s-maxage` (60 s there). Removal still invalidates.
- **`X-Robots-Tag` cannot be sent.** The page carries `<meta name="robots" content="noindex, nofollow">`, which covers the HTML. The pictures have no noindex, and rely on their unguessable paths and on being referenced only from a noindexed page.
- **`Referrer-Policy` cannot be sent.** The page carries `<meta name="referrer" content="no-referrer">`, which covers links and pictures on the page, but not a visitor's navigation to the page itself.
- **`Disallow: /drafts/` is not added to `robots.txt`.** Adding it changes every site's `robots.txt` on its next projection, breaks the tests that pin `robots.txt` byte for byte to Anth.us's, and adds little: the page is noindexed, the address is unguessable and nothing links to it. It would be a one-line follow-up if Ryan wants it.
- **No visit counts.** A static page has no server and no analytics, so "last opened" and the `opened` event are gone for links for anyone, and the dialog says so. They remain for signed-in links, where the newsroom serves the page (by day, nothing about the viewer).
- **The token is in a public object key.** It is in the URL and so in browser history, any proxy or CDN access logs and S3 or CloudFront access logs if those are on. Treat "anyone with the link" as exactly that. Rotating means making a new link and revoking the old one.

## The token

256 bits from `secrets.token_urlsafe(32)` (43 URL-safe characters). The `StoryShare` record's id is its SHA-256 (a lookup key for the signed-in route), and the record also holds the token, because removing a static page needs the folder name and because an editor may reasonably want to copy a link again. I kept the token in the record and **dropped "shown once"**: once the page exists at that address it is as public as the link, so hiding the token from the person who made it protected nothing and only forced them to make a new link when they lost it. The record is readable through the API only by admins and by the content-actions function, and the list (editors and admins) returns the address only for active links. The token is never written to a log (the function logs an error's class and the share id), never put on the Story's record, and not printed by `stories shares` unless `--show-urls` is given. Anything that is not exactly 43 URL-safe characters is refused before any lookup or write.

## Where it works

- **Works:** sites with an `s3-projection` publication and the standard projector (Shipped, Distinctive Mark, DataParade, Machines on Machines and the like), including sites under `urls.basePath`.
- **Refused at creation, with the reason:** a site with no projection ("not available on this site"; this includes Next-rendered Pretext publications, which render drafts on their own staging branch), a site with no public address configured, a Story whose type has no public page, a Story that has never been saved, a site that uses `/drafts/` for its own pages.
- **Published Story:** once a Story is published, its link's page is removed, so the old address is the site's 404. A redirect from the old address to the published page would need an entry in the edge's key-value redirect store per link, which the reconcile would report as drift and which something would have to remove again at expiry, so it is not simple on a static host and was not built. A signed-in link shows the plain "not available" page.
- A site whose own page code reads something private into a page (a custom item decorator or an include listing unpublished things) shows what that code adds. The share page adds nothing of its own, and never reads Messages, review requests, editorial notes, votes or stars (a test asserts it).

## What a site needs to deploy

- A release of Papyrus with this feature and a backend deploy: one new table (`StoryShare`, its one index created with it, so no existing table gets a new index), four new operations (`createStoryShare`, `listStoryShares`, `revokeStoryShare`, `renderStoryShare`, none callable by a guest), and the content-actions function.
- **Two small IAM/event additions, both inside the site's own backend stack:** `s3:GetObject` on the media store's `media/*` for the function (to copy a Story's pictures; read-only), and an EventBridge rule running the sweep every 5 minutes. Both are added only on sites with an s3-projection publication. No guest access, DNS, CloudFront or Cognito change.
- The next console release synced in (`papyrus-app sync`): the route `/newsroom/share/[token]`, its `/sign-in` page, the dialog.
- `PAPYRUS_SITE_PUBLIC_URL` or `site.productionUrl`, which projection sites already set. Without it a link is refused when it is made, with the reason.
- No schema or function change is needed for a site to keep working if it does not deploy this release.

## The CLI

```bash
papyrus stories share --story <lineage> [--version N] [--signed-in] [--expires 7|30|90] [--dry-run] [--json]
papyrus stories shares --story <lineage> [--show-urls] [--json]
papyrus stories share-revoke --story <lineage> --share <share id> [--dry-run] [--json]
```

They write by default; `--dry-run` previews and asks nothing. They ask the newsroom as the signed-in person (`papyrus login <site>`): there is no local fallback, because a page is written to the site by the site's function, never from a laptop. `share` prints the address; `shares` prints addresses only with `--show-urls`.

## Recorded on the Story

The current version's metadata has `shareEvents`: `created` (who, who can view, what it shows, when it expires), `revoked`, `ended` (published, spiked or expired), and, for signed-in links only, `opened` (the day, once per link per day, nothing about the viewer). The list is kept to the last 200 events, which keeps the Story's record far inside DynamoDB's 400 KB limit.

## Specs and tests

`features_backend/story-share-links.feature`, `features/story-share-links.feature`, and `procedures/newsroom/tests/test_story_shares.py`, `test_content_actions_story_share.py`, `test_story_share_commands.py` and `scripts/test-story-share.ts`, plus `test_guest_surface.py`, which again pins that no custom operation is open to guests. They cover: a draft is never an orphan of a reconcile, no output of the projector mentions a draft, writes only inside a draft's own folder, pictures copied, revoke, expiry by the sweep, publish and spike, redraw and its failure, wrong, malformed and path-trick tokens, a signed-in link with no sign-in, and a non-editor. `npm run test:story-share` runs them.

## For p.apyr.us

A docs task for the product site: a page called "Share a draft" with the choices above in the same words, the DRAFT label, the expiry options, what "anyone with the link" means (a copy on the website, gone within minutes of expiry or revoke), the CLI, and what is lost for a static page (no visit counts). Every Papyrus feature epic ends with a p.apyr.us docs task.
