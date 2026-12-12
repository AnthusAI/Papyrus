# Story addresses: public ids, slugs and claims

## How it works and why

A Story's public address is `/<type>/<id>/<slug>/`, for example `/articles/0a1b2c3d/ai-labs-lost-control/`. The id selects the Story and the slug is decoration: nothing ever matches on it.

**Why.** Slugs change while a Story is developed, and a published slug used to be locked forever because changing it broke links. Fixing that with redirects would mean a redirect store, old-to-new maps and a lookup on every request. This design removes the problem instead of solving it (Ryan: "it's better to eliminate a problem than to solve it"): because the slug is never read, changing it breaks nothing, so there is no slug lock, no redirect store and no map from old addresses to new ones.

- **One page, many addresses, one canonical.** The page is stored once, under the id (`<type>/<id>/index.html` and its Markdown twin `index.md`). Every slug variant serves that same page, and its `<link rel="canonical">` names the current slug, so search engines settle on the current address without a redirect.
- **The edge rewrites, never redirects.** The site's existing CloudFront viewer function rewrites any `/<type>/<id>/<anything>/` to the page stored at the id, and looks nothing up.
- **What agents and code must do.** Build a Story's link from its current id and slug, never by hand: `story_public_path` (`src/papyrus_content/story_public_path.py`), which asks the site's projector (`UrlPolicy.item_url` in `projection/standard/urls.py`). Never parse a slug out of an address or rely on it; read the id (`id_of_path`). Feed guids are the id URL (`/<type>/<id>/`), so they never change with the slug.
- **Retired Stories answer 404.** An unpublished or retired Story's id page is gone, so every slug of it is not found. Old slug-only addresses answer not found too, except the frozen pre-switch pages below; nothing redirects.
- **Pre-switch pages (Ryan, 2026-12-11).** Every Story published before its site switched keeps a real page at its old slug-only address `/<type>/<slug>/`: the same page as its id address, whose canonical link names the id address. It is a page, not a redirect, so links already handed out (shared, in search results, in posted X announcements, which cannot be edited) keep working. The set is recorded once at the switch (`papyrus system content record-pre-switch-addresses`, see [Pre-switch pages](#pre-switch-pages)) and never grows: a later slug edit adds no old-style page, and a Story first published after the switch has none. Sitemaps, feeds and `llms.txt` name only the id address.
- **Opt-in per site.** Set `urls.storyAddress: "id"` in `web/projection.json`, after the claim backfill has run on that site ([release order](#release-order-for-the-claims)).

## The setting

A site chooses how its Stories are addressed in `web/projection.json`:

```json
{ "urls": { "storyAddress": "id" } }
```

`"slug"` is the default and `"id"` the only other value (anything else is refused when the settings load, `projection/standard/config.py`). Only Stories under a section base are addressed by id; pages that are not Stories keep their slug addresses.

## The address

With `"id"`, a Story is named `/<type base>/<id>/<slug>/` (for example `/articles/0a1b2c3d/ai-labs-lost-control/`) and stored once, as the page `<type base>/<id>/index.html` with its Markdown twin `index.md`, however many slugs it has had. The id selects the Story and the slug is decoration: nothing matches on it. A language edition repeats the shape under its own prefix and type segment (`/es/articulos/<id>/<slug>/`) with the same id. Code: `projection/standard/urls.py`, `src/papyrus_content/story_public_path.py`.

Every place that puts a Story in front of a reader names it with its current slug: the canonical link, the sitemap, feeds (the feed id of an entry is its id URL), `llms.txt`, Markdown twins, share links, newsletter roundups, announcement posts and Concept pages, so after a slug change they all name the new one. A site without the setting is answered exactly as before.

## The id

The public id is eight lowercase hex characters: the first eight of the SHA-256 of the Story's language group (the primary Story's lineage id), or the value an editor pins in `metadata.publicId` (exactly eight lowercase hex characters, otherwise `public-id-invalid`). Every version and every translation of a Story shares it. A Story read from a folder of Markdown files (`papyrus system pages project --from-dir`, the fixtures a site tests with) has no lineage, so its id is the hash of its item id, `file:<path>`: renaming the file gives it a new id. Code: `src/papyrus_content/story_public_id.py` (the id), `src/papyrus_content/public_id_claims.py` (the claims), `lib/story-public-id.ts` (the same id in TypeScript).

## The slug

- A slug is lowercase letters, digits and single hyphens (`my-story-title`); anything else is refused (`invalid-slug`). A slug already used by another Story in the same section is refused (`slug-taken`). A placeholder slug such as `draft-security-47ecad5db5f6b10b` is refused at publish (`placeholder-slug`) until `stories update --slug` gives the Story a real one.
- On a site addressed by id a published Story's slug can change at any time. Nothing is locked, and no flag, alias or redirect is needed: `papyrus stories update LINEAGE --version-id <version-id> --revision <revision> --slug new-slug` saves a new draft, and publishing it puts the new slug in the address and the canonical link.
- On a site addressed by slug the address ends in the slug, so changing a published Story's slug moves its address when the new version is published, and the old address stops working. The slug is a language's own: a translation has the slug it was given.

## Pre-switch pages

Why: links to a site's Stories were handed out before the switch, and Ryan's rule is no redirects; a second copy of the page at the old address satisfies both.

- **The record.** `papyrus system content record-pre-switch-addresses [--dry-run] [--json]` (operator lane; writes unless `--dry-run`) runs once per site, after the release that has it and **before** `urls.storyAddress` becomes `"id"`. It reads the published Stories once (a named sweep), asks the site's own projector where each one's page is stored with `storyAddress: "slug"` (`StandardMarkusProjector.pre_switch_page_key`, never a path written by hand), and writes the keys on the Story's claim (`PublicIdClaim.legacyPaths`, `{language tag: page key}`, for example `{"en": "articles/the-sound/index.html", "es-419": "es/articles/el-sonido/index.html"}`) and on each published row's `metadata.legacyPaths`. It is refused once any claim carries `legacyPaths` (the set is frozen), and when a published Story has no claim (run `backfill-public-id-claims` first). A URL style that stores a Story at a different depth than its id page is refused: only the `directory` style is supported.
- **The page.** On an id site the projector writes the Story's page, and its Markdown twin, at its id key and again at its frozen key, byte for byte (`item_pages`, `_pre_switch_keys`); the canonical link already names the id address. The frozen keys are part of the Story's page keys, so unpublishing or retiring the Story removes them, a reconcile keeps them, and the switch's re-projection does not delete them. Every other old page is deleted at the switch and answers not found.
- **Every publish keeps it current.** Publishing copies the claim's `legacyPaths` (read with the claim the publish already makes, no extra request) onto the published row, and the projection reads it from the row it already reads (`ItemSummary.legacy_key`). A pre-switch Story whose slug changes later keeps serving at its frozen old slug, rewritten on every publish, so it never goes stale.
- **The edge** needs no change: `/<base>/<slug>/` is a plain path the index document answers from `<base>/<slug>/index.html` (golden case in `features_backend/fixtures/edge-routes-golden.json`).
- Specs: `features_backend/site/story-id-addresses.feature` (the switch, a later slug edit, a Story first published after, taking a Story down, recording once), `features_backend/site/verify-addresses.feature`.

## No redirects, ever

Papyrus implements no redirect mechanism (Ryan, 2026-12-09; PPY-461dbb). There is no redirect store; a moved, renamed or retired page's old address answers not found. On an id site this is not a gap: any slug after the id is the same Story, because the id route rewrites `/<type base>/<id>/<anything>/` to `/<type base>/<id>/` (a rewrite, not a redirect). The rewrite is plain routing in `src/papyrus_content/edge_routes.py` (golden cases in `features_backend/fixtures/edge-routes-golden.json`; spec `features_backend/site/edge-id-routes.feature`), and a retired Story's id answers not found. Sites drop `redirects.exact` from their settings before they move to a release that has no redirect store.

Where that routing runs on a deployed site: in the viewer-request CloudFront Function (`amplify/publication/redirect-and-index.js`), before the pattern rules and the index document, when the site's `web/projection.json` says `urls.storyAddress: "id"` (the flag is compiled in at deploy by `amplify/publication/redirect-rules.ts`; `papyrus-infra compile-edge-function` does the same for an edge stack of its own). Ryan, 2026-12-10: keep the existing viewer function and make it correct; no Lambda@Edge. `/<base>/<id>/<slug>/` and its `index.html` form are rewritten to `/<base>/<id>/index.html`, and `index.md` and `<slug>.md` to `/<base>/<id>/index.md`; it looks nothing up and never redirects. The function stays under the CloudFront Functions limit of 10 KB with every feature on (`scripts/test-redirect-rules.ts`, `features_backend/site/edge-id-routes.feature`). The function a site runs is its backend's `RedirectAndIndexFunction`, so the id route reaches a site with the backend deploy that carries the setting; Machines on Machines' edge stack uses that function (`SiteViewerRequestFunctionArn`).

A purge is matched against the address a reader asked for, so a publish purges the current slug's forms with the id forms (`/<base>/<id>/`, `/<base>/<id>/index.html`, `/<base>/<id>/<slug>/`, `/<base>/<id>/<slug>/index.html`, and the twins `/<base>/<id>/index.md` and `/<base>/<id>/<slug>/index.md`; `paths_for_page_keys` with the projector's `canonical_path`). `llms.txt` and the View as Markdown action name a twin by its current slug too (`/<base>/<id>/<slug>/index.md`).

## Draft previews

Ryan, 2026-12-11 (PPY-afcd94): "I don't care, I just want it to work. It doesn't need to be a secure secret, a draft is already semi-public since we show the revision history going back before the publication date anyway."

- **What a reader sees.** On an id site, a Story that has no published version is served at its own id address, `/<type base>/<id>/<slug>/`, drawn as it would publish, with a large transparent **DRAFT** written across the page (fixed over the content, takes no clicks, drawn for light and dark, said once to a screen reader). The page carries `<meta name="robots" content="noindex, nofollow">` and no `<link rel="canonical">`, has no Markdown twin, and is in no sitemap, feed, `llms.txt`, listing or announcement. The id is not a secret: anyone with the address can read the draft.
- **The setting.** On by default on a site with `urls.storyAddress: "id"`; `"draftPreviews": false` in `urls` of `web/projection.json` turns it off (anything but `true` or `false` is refused, `projection/standard/config.py`, `amplify/publication/redirect-rules.ts`). Off, no draft page is written, the next full render (the deploy that carries the setting) takes every draft page down, and the address answers not found. It means nothing on a slug site.
- **No per-request compute.** The page is written when the Story changes. Every save (console, command line, agent) changes an Item row, and the Item table's stream asks for a `draft-preview` task (`projection/draft_trigger.py`): content-actions reads that stream on a site without agent feeds (`spime_publication_feed.request_draft_preview`), the Item change feed on a site with them (it invokes content-actions, the one function it may invoke). The task makes one point read and, only when the Story has no published version, runs the same `item` build a publish runs (lease, queue, purge). The viewer function routes the address like any id address; nothing at the edge knows about drafts.
- **Where it is stored.** At the key the published page would use, `<base>/<id>/index.html`, written with the inputs `draft-preview:<lineage>` and a `papyrus-draft-preview` marker in its head, plus a small record `state/draft-previews/<lineage>` naming the key. Publishing writes the published page over it; spiking, retiring or deleting the Story, or turning previews off, takes it down. A page at that key that is not a draft (a published page) is never deleted by this. A reconcile keeps draft pages while previews are on and removes them as orphans when they are off.
- **A live Story's next version is not previewed.** A Story that is published keeps showing its published version at its address; a newer unpublished version of it gets no public preview (the newsroom shows it). A Story that is taken down gets its draft preview back.
- **Not yet.** Pictures of a draft that are not yet published may not show on the preview, since the page uses the site's published picture addresses.

Code: `projection/source.py` (`draft_item`), `projection/engine.py` (`_sync_draft_page`, `remove_draft_pages`), `projection/standard/projector.py` (`draft_item_pages`), `projection/standard/draft_marking.py`; spec `features_backend/site/draft-previews.feature`.

## One claim per id

No two Stories may hold one public id. Publishing keeps that true with a **claim row**, not a scan of the published Stories:

- The model is `PublicIdClaim` (`amplify/data/schema.ts` and `resource.ts`): `id` is `<tenant>#<public id>` (the bare id on a dedicated stack), `publicId`, `languageGroupId` (the owner), `itemLineageId`, `claimedAt`, `tenantId`. One index, `listPublicIdClaimsByTenant`. Catalog fields only: no text.
- Every publish creates the claim of the Story's public id, computed or pinned, with a conditional create (`create_record_if_absent`): it succeeds only when no row has the id. When the row exists and its `languageGroupId` is the Story's own group, the publish carries on (republishing, or a translation, owns the same claim). When another group owns it the publish is refused with `public-id-taken`. A malformed pinned id is refused with `public-id-invalid`.
- A Story that changes its pinned id gives up the old claim in the same publish (only if it owns it).
- Unpublishing keeps the claim: the address stays reserved for its Story, because a translation of the group may still be published.
- A failed publish after the claim leaves the claim with its Story, so publishing again succeeds.

## Release order for the claims

1. Deploy the schema (a new `PublicIdClaim` table with its `listPublicIdClaimsByTenant` index; 74 models and 233 indexes in `docs/tenant-key-inventory.md`, one table and one index more than before).
2. On each site run `papyrus system content backfill-public-id-claims` (writes unless `--dry-run`). It reads the published Stories once (a named sweep) and claims each id; a clash, two published Stories with one id, is reported and never overwritten, and the command exits 1. Fix a clash by pinning a different `metadata.publicId` on one of the Stories and publishing it, then run the command again.
3. Only after the backfill has run on a site does the publish refusal cover the Stories published before the claims existed. A publish before then claims ids as it goes, so a Story not yet claimed can be taken by a newcomer until the backfill reaches it.
4. Record the pre-switch pages, once, while the site is still addressed by slug: `papyrus system content record-pre-switch-addresses --dry-run`, then without it, with `PAPYRUS_SITE_STATIC_DIR` set to the site's `web/` folder (see [Pre-switch pages](#pre-switch-pages)). Keep its `--json` output for the check in step 6.
5. Switch the site last: set `urls.storyAddress` to `"id"` in `web/projection.json`, drop `redirects.exact`, and re-project (`papyrus system pages project --all`, [re-project safely](../AGENTS.md#re-project-safely)). The id route ships in the same backend deploy, because the viewer function is compiled from the same `projection.json` (see [No redirects, ever](#no-redirects-ever)).
6. Check the switch: `papyrus system pages verify-addresses --site-url https://<site>` reads the sitemap and, for every Story at an id address, fetches that address, the bare id address and the id with a slug no Story has. Each must answer 200 itself (a redirect fails), carry one `papyrus-source-version` marker and name the sitemap's address as canonical; it exits 1 otherwise. It reads only and needs no sign-in, so it runs the same against a local preview first (`--site-url http://localhost:5492`). Each frozen pre-switch address must also answer 200 itself, carry the id page's marker and name the id address as canonical; the list comes from `--pre-switch-file` (the JSON of step 4) or, signed in, from the published rows, and without either the check prints that it skipped them. Any other old slug-only address answers not found by design. Which version a page should show is `papyrus system pages inspect`'s job. Code: `src/papyrus_content/verify_addresses.py`; spec `features_backend/site/verify-addresses.feature`.
