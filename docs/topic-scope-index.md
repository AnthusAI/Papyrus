# The topic scope index

A topic analysis (PPY-2bb2a9) reads the ready References of one Section, or of the whole publication, inside a period on the source publication date. The Reference table had no index on the Section or the source date, so reading a scope meant reading the whole table. `Reference.topicScopeKey` and its index fix that (PPY-bbb4d0, approved by Ryan 2026-12-12).

**The index.** `listReferencesByTopicScopeAndSourcePublishedAt`: partition `topicScopeKey`, sort key `sourcePublishedAt`, projection `lineageId`, `versionNumber` and `contentHash` (plus the keys and the row id). It is the table's sixteenth index (four slots are left) and the only one in its deploy.

**The key.** `<corpusId>#<sectionId>`, or `<corpusId>#none` for a Reference with no Section. It is set only on a Reference that is current, accepted and not archived and whose `sourcePublishedAt` begins with an ISO day (`YYYY-MM-DD`, then nothing, or `T` or a space and the time). Any other source date (prose, a bare year, an impossible day) leaves the Reference out of every period, because only an ISO day sorts correctly as text. A pending, rejected, archived or superseded Reference has no key; a Reference with no source date has none either. The attribute is sparse: it is absent, not null, on a row that has none.

**Reading.** `papyrus_content/topic_scope.py` (`read_scope`): a Section and a period is one range query (`between` the first day and the last day, the last day's whole time of day included); the whole publication is one query per Section plus one for `none`, merged. A scope read asks only for the projected fields, so it reads index pages in proportion to the scope and never lists the Reference table. A Reference whose Section was deleted is not part of a publication read: the Section list is the set of partitions.

**Who keeps it right.** The writers that keep the other feed keys: the vote (`category-action` `reviewReferenceCuration` and the quality vote, `reference_actions.review`, `auto_accept`, `auto_reject`), the Section change (`setReferenceSection`, which moves the Reference to the new Section's partition), the archive and supersede paths (`records.py`, `reference_citation_stubs`, `category-action` move), and every creation path through `feed_keys`. The rule is `topic_scope_key` in `src/papyrus_content/reference_feed_keys.py` and `referenceTopicScopeKey` in `lib/reference-feed-keys.ts`; `scripts/fixtures/reference-feed-key-vectors.json` (`topicScope`) holds the vectors both test. A new version carries the key to its own id.

**The backfill.** Existing rows get the key from `papyrus references backfill-feed-keys --site KEY` (`--dry-run` first: it reports `topicScopeKeysChanged` and writes nothing). A second run writes nothing. It is a write to production References, so Ryan approves each site's run, after the backend with the index is deployed.

**Tenants.** `topicScopeKey` is corpus-prefixed like `feedStateKey`, so a shared stack's tenants never share a partition (`scripts/lib/tenant-key-classes.ts`, `docs/tenant-key-inventory.md`).

Spec: `features_backend/references/topic-scope-index.feature`.
