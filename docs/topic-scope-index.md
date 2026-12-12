# The topic scope index

A topic analysis (PPY-2bb2a9) reads the ready References of one Section, or of the whole publication, inside a period on the source publication date. The Reference table had no index on the Section or the source date, so reading a scope meant reading the whole table. `Reference.topicScopeKey` and its index fix that (PPY-bbb4d0, approved by Ryan 2026-12-12).

**The index.** `listReferencesByTopicScopeAndSourcePublishedAt`: partition `topicScopeKey`, sort key `sourcePublishedAt`, projection `lineageId`, `versionNumber` and `contentHash` (plus the keys and the row id). It is the table's sixteenth index (four slots are left) and the only one in its deploy.

**The key.** `<corpusId>#<sectionId>`, or `<corpusId>#none` for a Reference with no Section. It is set only on a Reference that is current, accepted and not archived and whose `sourcePublishedAt` begins with an ISO day (`YYYY-MM-DD`, then nothing, or `T` or a space and the time). Any other source date (prose, a bare year, an impossible day) leaves the Reference out of every period, because only an ISO day sorts correctly as text. A pending, rejected, archived or superseded Reference has no key; a Reference with no source date has none either. The attribute is sparse: it is absent, not null, on a row that has none.

**Reading.** `papyrus_content/topic_scope.py` (`read_scope`): a Section and a period is one range query (`between` the first day and the last day, the last day's whole time of day included); the whole publication is one query per Section plus one for `none`, merged. A scope read asks only for the projected fields, so it reads index pages in proportion to the scope and never lists the Reference table. A Reference whose Section was deleted is not part of a publication read: the Section list is the set of partitions.

**Who keeps it right.** The writers that keep the other feed keys: the vote (`category-action` `reviewReferenceCuration` and the quality vote, `reference_actions.review`, `auto_accept`, `auto_reject`), the Section change (`setReferenceSection`, which moves the Reference to the new Section's partition), the archive and supersede paths (`records.py`, `reference_citation_stubs`, `category-action` move), and every creation path through `feed_keys`. The rule is `topic_scope_key` in `src/papyrus_content/reference_feed_keys.py` and `referenceTopicScopeKey` in `lib/reference-feed-keys.ts`; `scripts/fixtures/reference-feed-key-vectors.json` (`topicScope`) holds the vectors both test. A new version carries the key to its own id.

**The backfill.** Existing rows get the key from `papyrus references backfill-feed-keys --site KEY` (`--dry-run` first: it reports `topicScopeKeysChanged` and writes nothing). A second run writes nothing. It is a write to production References, so Ryan approves each site's run, after the backend with the index is deployed.

**Tenants.** `topicScopeKey` is corpus-prefixed like `feedStateKey`, so a shared stack's tenants never share a partition (`scripts/lib/tenant-key-classes.ts`, `docs/tenant-key-inventory.md`).

Spec: `features_backend/references/topic-scope-index.feature`.

## `topics model --dry-run` (PPY-5e07e7)

`papyrus topics model [--section S] [--period week|month|quarter|year | --from DATE --to DATE] [--sample N] [--seed TEXT] --dry-run` says exactly what an analysis would read, with no fit and no model call. CLI and MCP run the same handler (`mcp_topics.py`, `topic_dry_run.py`).

- **Scope and period.** A Section or (with no `--section`) the whole publication, on the source publication date. A preset ends today in the site's time zone: a week is the last 7 days counting today, a month the days after the same date a month ago, a quarter 3 months, a year 12 months. `--from` and `--to` are inclusive days (`YYYY-MM-DD`).
- **What it reads.** The scope index (index pages only) and, in batches of 100 keys, the metadata of each Reference's summary vector. It reads no Reference text and lists no table.
- **Where the CLI finds the vector index and the tenant.** `env.vector_index_arn()` is the one resolution: the function's `PAPYRUS_S3_VECTOR_INDEX_ARN` (hosted), else the outputs file of the site in use, else the `vector_index_arn` the site publishes in `/.well-known/papyrus-site.json` (a site serves it after it is redeployed on a release with this field). The one-publication declaration comes from the same file on both CLI lanes: the signed-in site, or on `--auth iam` the site the operator named with `--site`.
- **Ready.** In the scope index and holding a summary vector that names its summary (`summary_text`, the same test the fit uses; a `referenceSummaryMessageId` is not required, because curation and preview summaries have none); the left-out list says `no vector` or `no text`. Ryan decided (PPY-5e07e7, option A) that staleness and missing text are checked when the fit reads the sampled summaries, which drops those and records the counts and reasons on the run; that record is the authority, and the dry run's answer says so. If the measured drop rate is high, a stored summary hash on the Reference is the way out.
- **The sample.** Default 2,000. At or under the sample, every ready Reference is taken (fraction 1). Over it, every day keeps the same fraction (`total * sample / ready`, whole numbers by largest remainder so the days add up to the sample), and within a day the References kept are those with the lowest hash of the lineage id and the seed. Stars, predictions and recency play no part. The seed defaults to a hash of the request, so the same request on an unchanged scope draws the same References. `topic_sample.py` holds the rule and `sample_document`, the saved sample (scope, period, seed, fraction, per-day totals and every sampled version id) that a run keeps in S3 and replays.
- **No ceiling yet.** The only ceiling is what the job's memory and time allow; PPY-db5dfc measures 500, 2,000 and 5,000 and sets it.
- **Grants.** The site's tools function gets `PAPYRUS_S3_VECTOR_INDEX_ARN` and `s3vectors:GetVectors` on the index (`amplify/site-backend.ts`).

Spec: `features_backend/references/topic-scope-dry-run.feature`.
