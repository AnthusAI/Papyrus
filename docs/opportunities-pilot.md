# Papyrus Opportunities: on-demand pilot

Given a publication's approved References, look for public X conversations where an editor could add a specific, sourced point. This pilot suggests places to review. It cannot post, reply, like, message, schedule anything, or modify a Reference.

## Prepare a Reference shortlist

Make a JSON array with one record per useful Reference. Each record needs its `title`, original public source `url`, an X Recent Search `query`, distinctive `keywords` to match, and the `contribution` the editor can actually support. Optionally include an exact `evidence` passage and a verified public Papyrus `public_note_url`. An internal newsroom link is not a public note. Start with a few narrow queries, not a broad topic dump. Use only source material suitable for public discussion. See [example input](../features_backend/fixtures/opportunities/references.json).

## Run without X access

From the Papyrus checkout:

```sh
PYTHONPATH=src python3 -m papyrus_content.opportunities \
  --references features_backend/fixtures/opportunities/references.json \
  --posts features_backend/fixtures/opportunities/recorded-search.json \
  --max-reads 10
```

The sample returns two synthetic opportunities, not live places to reply. Matching keeps the exact target separate from the thread root and checks for a verbatim duplicate contribution in the captured conversation. When someone already linked the source, the matcher flags that without assuming they made the same point. Supporting evidence takes precedence over keyword count. Even when the root is in the capture, the reply coverage is partial and the target has not been rechecked. For an existing capture, `--posts` expects the same JSON shape: exact query strings as keys, each containing the search response object (`data` and optional `meta`). Offline read counts count rows in the capture, not network reads or charges.

## Rank and review in the newsroom

On a dedicated site with the inbox deployed, search for an accepted Reference in
**Administration → Announcements → Opportunities search**. Start with
**Show recent 4–5 star References** for accepted sources filed in the last
14 days, highest rated first and newest within each rating. This reads at
most one page per rated corpus partition and never contacts X. Use topic
search for a broader time range. Choose a Reference and add
up to eight matching phrases, a short supporting passage, and a contribution.
Then run one bounded X query. The highest-ranked match appears first. It is
only a suggestion from the captured page; verify the live post, the thread and
the source before using it. Raw capture remains an optional fallback.

Edit the suggested reply, save it for later, or dismiss the conversation. A
site keeps its first decision for a conversation; it does not overwrite that
decision when the thread appears again. **Open opportunity decisions** reads
the private records without an X request. You still post manually on X.

Inbox review uses the existing signed-in read and write APIs. It adds no
GraphQL field, database table, index, or migration. The existing shared monitoring
table keeps search receipts for 30 days; a ranked receipt carries only the
Reference, target, and conversation IDs needed to verify a decision. Decisions
live in their own site-scoped partition and are retained across runs; this
version has no automatic expiry or reset. Only an edited saved draft and an
optional note are kept with the decision. Captured posts and profiles are not
stored, no References are created or modified, and a save or dismissal does
not post anything or contact X.

## Capture with the site's existing X connection

This option requires the site frontend and data stack that include the Opportunities search change. The current pilot supports only a dedicated Papyrus site with a fixed tenant ID, the shared-monitoring spend ledger wiring, a person-only console client configured and a connected X account whose grant includes `tweet.read` and `users.read`. If this is not in the site's build, the capture action is not ready. Do not regenerate a bearer token, replace the app secret or reconnect a working account for this feature.

1. A person signed in as an admin opens **Administration → Announcements → Opportunities search**. Leave it off by default. To opt in, enter a distinct search allowance, the existing X billing cycle day and the current [X post and user read prices](https://docs.x.com/x-api/getting-started/pricing). Save search settings. If the X account lacks [Recent Search](https://docs.x.com/x-api/posts/search-recent-posts), the provider can still refuse the first attempt.
2. A person signed in as an editor or admin enters an exact query from the shortlist and clicks **Search X**. The button shows the worst-case reservation. Each click requests one page of ten posts, without fetching a second page or retrying. Download the resulting JSON capture. Use that file with the matching Reference record or records (the query strings in the records must match; combine captures by exact query to match several in one run).

```sh
PYTHONPATH=src python3 -m papyrus_content.opportunities \
  --references my-approved-references.json --posts ~/Downloads/x-opportunities-capture.json --max-reads 10
```

The site's existing connection authorizes one server-side GET. The server never returns credentials; it drops posts whose author is protected, withheld or not confirmed public. It requests only author expansions needed to establish visibility and does not return the profiles or follow the provider cursor. The server reserves the page's maximum estimated cost in a separate tenant-and-account-scoped allowance before any provider call. This reservation is deliberately not refunded after a call, including a timeout or ambiguous result; the receipt separates reserved allowance, provider resource counts and estimated cost. X remains the source of actual charges; set the correct tariff and use X's own account/project controls for charges outside this feature. The existing announcement sender and its separate allowance are unchanged. An admin can turn search off without disconnecting X.

A standalone direct search with a separately provisioned application token is not necessary for the connected-site workflow. The independent command's `PAPYRUS_X_BEARER_TOKEN` input is for a separate read-only app if already authorized and securely provisioned, not a reason to export, replace, or generate a token for a working site connection.

Open the target and thread links in X and check that the thread is still active, the proposed point adds something new, and the source supports it. Candidates are deterministic phrase matches, not a semantic or full-thread assessment. Threads dedupe within a run, an already cited source in the candidate post is skipped when recognized, and at most five candidates are shown by default. No matches is a valid result. A person decides whether to post, and posts manually outside this tool. See [X's automation policy](https://help.x.com/en/rules-and-policies/x-automation).

## Search from a signed-in session (PPY-676294)

The same search runs from `papyrus announcements opportunities search --query TEXT [--reference ID]`, on the command line and on the hosted MCP tools, so an editor's agent can find the public X posts without sending the search back to a person. It is one row of the operation table, so the command line, the guide and the command reference come from one definition.

- **Site-bound, narrow, no extra grant.** Any signed-in editor or admin of this site runs it, and so does an agent working in that session (the command line or the hosted tools). There is no separate permission step to switch on: an admin turning on X search and its allowance in **Administration → Announcements → Opportunities search** is the only opt-in. A reader, an IAM role and another site's editor are refused. Only a person in the newsroom changes the search settings.
- **Any query, the same for every caller.** The command line and the hosted tools run the same searches as the newsroom console, with the same limits, settings and budget: one page of ten posts for the query. `--reference ID` is an optional convenience that seeds the search from an accepted Reference; if given, the Reference must be accepted and rated 4 or 5 stars (no age limit), or it is refused before a request id is used or money is reserved.
- **Idempotent.** Every search from every caller (the console too, which makes one for each click) carries a UUID request id (the command makes one, or `--request-id`); a search without one is refused. The function writes a `REQUEST#<id>` row beside the run receipts, in the same table and partition, before it reserves anything; a repeat is refused with the first run's id and reaches neither the ledger nor X. The marker row sorts before the receipts, so the history list never shows it, and it lives as long as a receipt (30 days).
- **What comes back.** The public posts only (the same filter as the newsroom: protected, withheld and unconfirmed authors are dropped), each with its exact `https://x.com/i/web/status/ID` link, its conversation, time and the links in the post, plus the receipt (posts and users X returned, reserved and estimated dollars). No credential, provider cursor, user profile or X error body is returned; a provider refusal is a plain code (`search_provider_rate_limited`, `search_provider_billing`, `search_permission`, `search_provider_query`) and is not retried.
- **No new storage.** The existing connection, search API, spend ledger and run receipts are used; there is no new table, index or setting.

Verifying the live path (one real narrow search and a manual handoff of the text) needs Ryan's permission and a site build that carries this change; the fake-provider path is in `features_backend/announcements/opportunities-connected.feature`.
