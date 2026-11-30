# Papyrus Opportunities inbox (PPY-927e52)

## Decision

An Opportunity is a private editorial record linking one concrete public conversation to an existing Papyrus Reference. It is neither a Reference intake item nor an Announcement. The editor sees one best candidate first, with a usable contribution even without a link. Zero candidates is a good answer. A person decides what to post and posts directly on X; this feature never sends a reply, DM, like, or post.

## Delivery and acceptance

1. **Search receipts.** Keep the current person-only, opted-in search and existing spend caps. Persist the site, caller subject, query, run state, result counts, and reserved and estimated costs. A refusal before reservation and a failure after reservation are distinguishable. A crash can leave a running record; before exposing history in the inbox, show timed-out records as interrupted rather than silently retrying. Retain no provider response, post text, profiles, opaque cursor, or credentials. Expire run receipts after 30 days using the monitoring table’s existing TTL. Add paginated latest-first reads and filter expired rows before exposing the records. Actual provider billing continues to come from X.
2. **Candidate inbox.** Select a small shortlist of accepted References; rank for evidence and contribution rather than keyword overlap alone. Start with Flock/ALPR. Save the exact target and conversation IDs, Reference identity, explanation, draft contribution, run link, and editor choice. Deduplicate by site, platform and conversation across runs, retaining dismissals. Recheck that the post remains public and current replies do not already make the point. Show actionable failure states. Prefer a primary-source link unless the public Papyrus Reference page adds context. Do not expose internal References or raw provider content. Keep cross-publication overlap for later and design any coordination without exposing private records across sites.
3. **Shared entry point.** Console, signed-in CLI and MCP call the same search and inbox service, not separate X integrations. Add explicit, site-scoped agent delegation for bounded discovery, without ability to change settings or post. Scope authority from verified actor and tenant claims, never a caller-supplied tenant. Add idempotency at search admission before enabling agent retries. No credential export, rotation or scheduled searches. Check a second site can enable the same feature without a code change.
4. **Public documentation.** Publish an operator guide on p.apyr.us alongside rollout, not as a promise of live availability. Verify every screenshot and command against the released feature. Cover setup, budgeting and errors, what is retained, roles, human posting, and X content handling. Link the guide from product navigation and the newsroom.
5. **Acceptance.** Exercise the UI, CLI and MCP against a fake provider first: one useful result, empty, failure, wrong site, depleted cap, replay, dismissed duplicate, deleted target, and zero outbound writes. With live budget approval, run a narrow MoM search and verify a real contribution, persistent read-back and cost receipt. No live search is required for the first code review.

## Copy for the public guide

**Find a conversation where you have something to add.** Opportunities uses your publication’s approved References to suggest public X threads where an editor could contribute a sourced point. Each suggestion shows the exact conversation, the supporting Reference, and why a reply might help. Edit or dismiss the suggestion in your private newsroom. If you decide to reply, open X and post it yourself.

An administrator enables discovery separately from Announcements and sets a search allowance. A search can return no suggestions. Your newsroom shows whether it found nothing or could not run, and separates reserved allowance from estimated provider cost. Papyrus does not keep a copy of the search feed. X charges for provider reads under your account’s plan. No credential has to be copied into the CLI.

This text is a draft for the planned inbox, not a statement about what has shipped.

## Follow-up acceptance cases

- Fail the first reservation receipt update after the ledger accepted the reservation. The provider receives zero requests; a recovery write records the amount held and why the run stopped. If both writes fail, the editor still gets the known allowance amount and confirmation that this search did not contact X. A crash or indefinite outage between writes can still leave an incomplete receipt. Before agent retries, make admission and reservation reconcile against an idempotent request ID and test that replay cannot reserve a second time.
- Include a recent reply whose root is older than the search window, an earlier reply that already makes the proposed point, and a target that becomes unavailable. Record the age and scope of the check; label one-page or time-window coverage as partial, and link to the live conversation rather than claiming no one has made the point.
