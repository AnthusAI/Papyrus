# Story public ids and their claims

A site whose Stories are addressed by id serves a Story at `/<type base>/<public id>/<slug>/`. The public id is eight lowercase hex characters: the first eight of the SHA-256 of the Story's language group (the primary Story's lineage id), or the value an editor pins in `metadata.publicId`. Every version and every translation of a Story shares it. Code: `src/papyrus_content/story_public_id.py` (the id), `src/papyrus_content/public_id_claims.py` (the claims).

## One claim per id

No two Stories may hold one public id. Publishing keeps that true with a **claim row**, not a scan of the published Stories:

- The model is `PublicIdClaim` (`amplify/data/schema.ts` and `resource.ts`): `id` is `<tenant>#<public id>` (the bare id on a dedicated stack), `publicId`, `languageGroupId` (the owner), `itemLineageId`, `claimedAt`, `tenantId`. One index, `listPublicIdClaimsByTenant`. Catalog fields only: no text.
- Every publish creates the claim of the Story's public id, computed or pinned, with a conditional create (`create_record_if_absent`): it succeeds only when no row has the id. When the row exists and its `languageGroupId` is the Story's own group, the publish carries on (republishing, or a translation, owns the same claim). When another group owns it the publish is refused with `public-id-taken`. A malformed pinned id is refused with `public-id-invalid`.
- A Story that changes its pinned id gives up the old claim in the same publish (only if it owns it).
- Unpublishing keeps the claim: the address stays reserved for its Story, because a translation of the group may still be published.
- A failed publish after the claim leaves the claim with its Story, so publishing again succeeds.

## Release order

1. Deploy the schema (a new `PublicIdClaim` table with its `listPublicIdClaimsByTenant` index; 74 models and 233 indexes in `docs/tenant-key-inventory.md`, one table and one index more than before).
2. On each site run `papyrus system content backfill-public-id-claims` (writes unless `--dry-run`). It reads the published Stories once (a named sweep) and claims each id; a clash, two published Stories with one id, is reported and never overwritten, and the command exits 1. Fix a clash by pinning a different `metadata.publicId` on one of the Stories and publishing it, then run the command again.
3. Only after the backfill has run on a site does the publish refusal cover the Stories published before the claims existed. A publish before then claims ids as it goes, so a Story not yet claimed can be taken by a newcomer until the backfill reaches it.
