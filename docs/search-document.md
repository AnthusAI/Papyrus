# The search document

Specifications: [the search chapter](../features_backend/search/README.md) lists the features that prove what this page describes, in reading order.

`papyrus stories search` and `references search` (on the hosted `papyrus` tool as well) answer from one
derived document per site, kept in the site's storage bucket. Every site has it, whatever its agents flag and tenant id (PPY-27f8fb); a shared stack keeps one per
tenant ([below](#one-document-per-tenant-on-a-shared-stack), PPY-a1861c). They do not scan a table, and they have no time budget to run out of. This page describes the
document, how it is ranked, how fresh it is, how to build it, and who may read and write it (PPY-388a28, step c of PPY-6326a5).

## What it holds

The prefix `search/v1/` of the site's storage bucket (the bucket that also holds `media/` and `newsroom/`). It is derived data: delete it and rebuild it and nothing is
lost.

| Object | Holds |
|---|---|
| `search/v1/stories/NN.json.gz` (`NN` is `00` to `15`) | One entry for each Story: its head version. |
| `search/v1/references/NN.json.gz` (`NN` is `00` to `63`) | One entry for each current Reference that is in a feed (accepted, pending or rejected; not archived). |
| `search/v1/built.json` | `{"schema": 1, "builtAt": ..., "counts": {...}, "by": "rebuild"}`, written by the rebuild (`"by": "stream"` on a shared stack, below). Until it exists the four commands answer that search is not built. |

A shard is gzipped JSON: `{"schema": 1, "kind": "stories", "shard": 3, "entries": {"<lineageId>": {...}}}`. A lineage lives in shard
`int(sha1(lineageId)[:8], 16) % shards`, so one change rewrites one shard. A shard may be at most 8 MiB uncompressed (about 5,000 References at 1.5 KB each is 7 MB;
at 50,000 References each of the 64 shards is about 1.2 MB); a write over the limit is refused and the stream record fails visibly. A missing shard is empty.

An entry carries what a list row shows (title, dek, section, type, stage, status, stars, the Cyclotron's prediction, dates, language) and two word lists, `fieldTokens`
(title-like fields, at most 120 words) and `textTokens` (the body, or for a Reference its summary and captured text, at most 400 and 250 words). The words are
lower-cased, accent-folded and distinct; stop words, one-letter words and long digit strings are left out. A word matches whole, and a typed word of three or more
letters also matches the start of a longer word (the same rule as the References word index). There is no inverted index and no build step when a reader loads
the document: filtering 30,000 entries takes about 30 ms.

Rows the commands return never carry text. `matchedIn` says whether each search matched in the `title` fields or the `text`.

## One document per tenant on a shared stack

A shared stack serves several publications from one set of tables; what keeps them apart is each row's `tenantId` and the tenant-prefixed keys
([multi-tenancy](multi-tenancy.md)). The search document is a derived copy of rows, so it keeps the same boundary: one document per tenant, under
`search/v1/<tenant>/` (`search/v1/<tenant>/stories/NN.json.gz`, `.../references/NN.json.gz`, `.../built.json`), never one document filtered at read time, where a
filter bug would show one publication another's unpublished Stories. `search_document.document_prefix(tenant)` is the one place the key is made:

- A **dedicated** stack keeps `search/v1/` exactly, whatever its tenant id, so no live site's keys change and nothing rebuilds.
- A **shared** stack puts the tenant in the key, and a read or write that names no tenant raises `SearchDocumentTenantRequired`. There is no default tenant.

Where the tenant comes from, never the request body or the environment:

- **Stream consumer.** It serves every tenant. Each record goes to its own tenant's document: a Story by its row's `tenantId`, a Reference by the tenant its
  corpus-prefixed feed key names (`<tenant>.knowledge-corpus-...#rated`, `tenant_knowledge_keys.tenant_of_corpus_key`), taken from the image the change is about. A
  record that names no tenant, a Story whose old and new rows name different tenants, or a Reference whose `tenantId` disagrees with its feed key is logged and skipped;
  it is never written to another tenant's document. A Reference's text is read with a site client for the record's tenant.
- **Hosted tools function.** The tenant is the session's tenant claim (`build_tenant_context` over the verified ID token's claims); a session with no tenant claim, or
  claims naming two tenants, is refused before anything is read. The call runs inside `acting_for`, so the reader (`reader_from_environment`, one per tenant the
  container has served) and a deleted Story's removal both use `current_tenant_context()`. The caller's roles are its tenant claims (a shared stack gives Cognito groups
  nothing), and `stories search` and `references search` are offered wherever the bucket is wired (`hosted_commands.TENANT_DOCUMENT_SEARCH`): the References in the
  document were routed by their tenant-prefixed feed keys, so they are the caller's own.
- **Rebuild.** `papyrus --auth iam system search-document rebuild --tenant <id> [--write]` rebuilds one tenant's document, reading through a tenant client and only that
  tenant's `<tenant>.knowledge-corpus-...` corpora. Without a tenant (`--tenant`, `PAPYRUS_TENANT_ID` or the named site's) it refuses before reading anything; there is no
  rebuild of every tenant at once. On a dedicated stack `--tenant` may name only the stack's fixed tenant (`PAPYRUS_TENANT_ID`); any other is refused, as an explicit
  tenant is everywhere ([multi-tenancy](multi-tenancy.md#tenant-context-in-functions)).

**How a tenant's document becomes built.** A shared stack has no post-deploy build (it would need a setting on content-actions, whose environment is at its budget, and
one build per tenant). It needs none: the stack's Item stream and consumer are wired before it holds any tenant's rows, so every row passes through the stream, and there
is nothing earlier to backfill. The first write the stream makes to a tenant's document also writes that tenant's `built.json` (`"by": "stream"`), once per tenant per
container. A tenant with no Story or Reference yet has no document, and search says it is not built, naming the rebuild with `--tenant`.

## Keeping it current

A stream consumer, `papyrus-<site>-search-document` (`amplify/functions/search-document`, `src/papyrus_content/search_document/stream.py`), updates one entry for each
change:

- **Stories.** It reads the Item stream (a second reader there, with the Item change feed). A new image that carries `headStageKey` is the Story's head: it replaces the
  entry. A row that loses `headStageKey` (a newer version took over) or is deleted removes the entry only while the entry still names that row, so an old row's event
  arriving late never removes a newer head.
- **References.** It reads the Reference stream through the word index's consumer, which hands it each batch (`change_feed_relay.relay_to`), so the stream gets no
  third reader. A Reference that is current and in a feed is upserted; one that leaves its feed or is deleted is removed. The captured text is read (from the
  Reference's curation card and its attachment, with the function's own role) only when the Reference is new to the document or its capture state, content hash or
  version changed. A text that cannot be read is logged and the entry says `textIndexed: false`.
- Every write is conditional (`IfMatch` the ETag it read; `IfNoneMatch: *` for a new shard). A conflict is read again and merged, up to 8 times. An older
  `(versionNumber, updatedAt)` never replaces a newer entry, and a batch that is replayed changes nothing. A shard that cannot be written reports each of its records
  for a retry.

The tools function and the command line read the shards and keep them for 20 seconds, asking S3 again with `If-None-Match`, so a shard that did not change costs a
304 and no download. A change therefore shows in a list about the stream lag (seconds) plus 20 seconds after it is saved. A text edit that leaves a Reference's capture
state and content hash alone is not re-tokenized until the next rebuild.

## Ranking

The default order, `--sort quality`, multiplies what people and the Cyclotron think of an item by how fresh it is:

```
score = quality x (0.35 + 0.65 x 0.5 ** (age_days / 7))
```

- `quality` is 1.0, 0.8, 0.6, 0.2, 0.1 for 5, 4, 3, 2, 1 stars, and 0.4 for an unrated item. An unrated Reference takes `0.15 + 0.5 x p` where `p` is the Cyclotron's
  predicted accept probability (0.15 to 0.65; 0.5 is the same as unrated).
- Age counts from when the item arrived or was published (a Story's publication, else its version's creation; a Reference's arrival in the feed, else its source's
  publication), never from a rating, so rating an item does not make it look newer.
- A fresh unrated Story scores 0.40, a 14-day-old 5-star one 0.51 and a 28-day-old 5-star one 0.39.
- Items rated 1 or 2 stars come after every item that is unrated or rated higher, whatever their score.
- In a search the score is multiplied by 1.5 when every word is in the title-like fields.

Other orders: `--sort recent` (newest first), `--sort stars` (5 down to 1, unrated last, then newest), and for References `--sort prediction` (highest first, no
prediction last). Every order breaks a tie by newest, then by lineage id, so a page is the same each time.

## Filters and paging

Stories: `--stage`, `--status`, `--type`, `--section`, `--min-stars`, `--since`, `--include-archived`, `--language`. Spiked and retired Stories are left out unless
`--include-archived` (or `--stage` names one). Translations are left out unless `--language` names a language (or is `all`). References: `--status`
(`pending|accepted|rejected`), `--section`, `--min-stars`, `--min-prediction`, `--since`. `--since` takes a date (`2026-12-01`) or a span (`7d`, `36h`, `2w`).

The whole result is ranked in memory and sliced. `nextToken` holds the offset, the time the first page was ranked at (`asOf`, so later pages score recency the same
way) and a hash of the question; it is returned only when more rows remain, and a token from another list is refused. Entries that change between pages can still move.

## Building it

```sh
papyrus --auth iam system search-document rebuild                    # preview: what would be written
papyrus --auth iam system search-document rebuild --write            # build it
papyrus --auth iam system search-document rebuild --kind stories --write
```

It reads Stories through the head stage index (one partition for each stage, then by id) and References through the curation status index of each corpus (all of the
site's corpora unless `--corpus-key KEY[,KEY]`), never by scan. Entries pass through the same version guard as the stream, so a rebuild that overlaps the stream never
replaces a newer entry; the built marker is written last; a second run writes nothing. `--no-text` leaves out captured text. A deploy that wires the document builds it
by itself: the post-deploy step (`amplify/functions/search-document/build-on-deploy.ts`, `src/papyrus_content/search_document/ensure.py`) asks the content-actions function
whether `built.json` exists (one read) and, when it does not, starts this same rebuild there as a background task (15 minutes, the function's longest run). The marker is
written last, so a build that fails part-way leaves none and is a failure in that function's log and dead letter queue, not a failed deploy; run the command above to build it
by hand. Once the marker exists nothing runs again for the document except the stream consumer, one entry per change. Until it exists the four commands (on the CLI and on
the hosted tool) answer `unavailable` with the instruction to run the rebuild.

## Access

- **Stream consumer:** `s3:GetObject` and `PutObject` on `search/v1/*`, `ListBucket` for that prefix only, `GetObject` on the ModelAttachment bodies
  (`newsroom/payloads/*`), the site API fields `getReferenceAttachment` and `listModelAttachmentsByOwnerRoleAndSortKey`, and the Item stream.
- **Tools function:** `GetObject` on `search/v1/*` and `ListBucket` for that prefix (without it a missing shard answers 403, not 404), and `PutObject` on
  `search/v1/stories/*` only (`search/v1/*/stories/*` on a shared stack: every tenant's Stories' shards), so a deleted Story leaves the document at once
  (`search_document.remove_story`). The grants name `search/v1/*`, which covers every tenant's prefix on a shared stack; the code keeps the tenant boundary, as the
  tenant-prefixed keys do for the rows. 1024 MB of memory holds the entries. The function
  reads the caller's groups from the verified ID token (on a shared stack, its tenant claims) and refuses a caller who is neither `editor` nor `admin`.
- **Signed-in command line:** the storage rule `search/*` lets editors and admins read, with their identity-pool credentials. The command line has no write access;
  where the Item stream's REMOVE event will take a deleted Story out within seconds, it says so.
- Every site gets the consumer and the grants from its second deploy on (`itemStreamPlan` in `amplify/functions/search-document/wire.ts`); the first deploy (bootstrap
  stage) leaves them out, so a shared stack's first create stays inside CloudFormation's per-operation resource limit. On a shared stack the consumer's name is the
  shared tier's own (`amplify/shared-stack/isolation.ts` renames every function), so the word index's consumer names it by the function's deployed name, not the literal
  `papyrus-<site>-search-document` a dedicated site uses. A shared stack adds no setting to content-actions and no post-deploy build.
