# Story addresses: public ids, slugs and claims

A site chooses how its Stories are addressed in `web/projection.json`:

```json
{ "urls": { "storyAddress": "id" } }
```

`"slug"` is the default and `"id"` the only other value (anything else is refused when the settings load, `projection/standard/config.py`). Only Stories under a section base are addressed by id; pages that are not Stories keep their slug addresses.

## The address

With `"id"`, a Story is named `/<type base>/<id>/<slug>/` (for example `/articles/0a1b2c3d/ai-labs-lost-control/`) and stored once, as the page `<type base>/<id>/index.html` with its Markdown twin `index.md`, however many slugs it has had. The id selects the Story and the slug is decoration: nothing matches on it. A language edition repeats the shape under its own prefix and type segment (`/es/articulos/<id>/<slug>/`) with the same id. Code: `projection/standard/urls.py`, `src/papyrus_content/story_public_path.py`.

Every place that puts a Story in front of a reader names it with its current slug: the canonical link, the sitemap, feeds (the feed id of an entry is its id URL), `llms.txt`, Markdown twins, share links, newsletter roundups, announcement posts and Concept pages, so after a slug change they all name the new one. A site without the setting is answered exactly as before.

## The id

The public id is eight lowercase hex characters: the first eight of the SHA-256 of the Story's language group (the primary Story's lineage id), or the value an editor pins in `metadata.publicId` (exactly eight lowercase hex characters, otherwise `public-id-invalid`). Every version and every translation of a Story shares it. Code: `src/papyrus_content/story_public_id.py` (the id), `src/papyrus_content/public_id_claims.py` (the claims), `lib/story-public-id.ts` (the same id in TypeScript).

## The slug

- A slug is lowercase letters, digits and single hyphens (`my-story-title`); anything else is refused (`invalid-slug`). A slug already used by another Story in the same section is refused (`slug-taken`). A placeholder slug such as `draft-security-47ecad5db5f6b10b` is refused at publish (`placeholder-slug`) until `stories update --slug` gives the Story a real one.
- On a site addressed by id a published Story's slug can change at any time. Nothing is locked, and no flag, alias or redirect is needed: `papyrus stories update LINEAGE --version-id <version-id> --revision <revision> --slug new-slug` saves a new draft, and publishing it puts the new slug in the address and the canonical link.
- On a site addressed by slug the address ends in the slug, so changing a published Story's slug moves its address when the new version is published, and the old address stops working. The slug is a language's own: a translation has the slug it was given.

## No redirects, ever

Papyrus implements no redirect mechanism (Ryan, 2026-12-09; PPY-461dbb). There is no redirect store; a moved, renamed or retired page's old address answers not found. On an id site this is not a gap: any slug after the id is the same Story, because the id route rewrites `/<type base>/<id>/<anything>/` to `/<type base>/<id>/` (a rewrite, not a redirect). The rewrite is plain routing in `src/papyrus_content/edge_routes.py` (golden cases in `features_backend/fixtures/edge-routes-golden.json`; spec `features_backend/site/edge-id-routes.feature`), and a retired Story's id answers not found. Sites drop `redirects.exact` from their settings before they move to a release that has no redirect store.

Where that routing runs on a deployed site: the per-request viewer function (`amplify/publication/redirect-and-index.js`) does not do it (#2360 added it there and #2367 took it out again with the redirect store). It is meant to run as an origin-request function that runs on cache misses only (board task PPY-65889a, "URL 3b"); that function is not built, so until it is a deployed site serves only the bare `/<type base>/<id>/` page, and the slug form is answered by the local preview alone. Do not turn `storyAddress: "id"` on for a deployed site before that task is merged and released.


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
4. Switch the site last: set `urls.storyAddress` to `"id"` in `web/projection.json`, drop `redirects.exact`, and re-project (`papyrus system pages project --all`, [re-project safely](../AGENTS.md#re-project-safely)). Do it only once the id route is deployed (see [No redirects, ever](#no-redirects-ever)).
