# Site MCP service

MCP is off by default. A site may opt in with `backend.features.mcp: true` or `PAPYRUS_ENABLE_MCP=true` in its backend build. This provisions a private grant store and tools Lambda for that site. It does not change a shared stack. Enable a site only after its backend and CMS runtime have all the configuration below; do not use a deployment to test the feature.

## Identify the calling client

Every call declares who is doing the work, by the `X-Papyrus-Provenance` request header or the `provenance` tool argument. The declaration, its fields and examples are written once, in [`src/papyrus_content/data/guides/provenance.md`](../src/papyrus_content/data/guides/provenance.md) (run `papyrus guide provenance`). Setup help and tool discovery work before the declaration is supplied.

## Turn it on for a site

A site on the app shell turns MCP on in the `cms` block of its `site.json`, the same way `cms.cliRemoteLogin` turns on CLI remote login:

```json
"cms": {
  "consoleOrigin": "https://newsroom.example.test",
  "mcp": {
    "enabled": true,
    "oauthClients": { "<client-id>": ["<exact redirect URI>"] }
  }
}
```

Optional `"apps": true` sets `PAPYRUS_MCP_APPS` and `"referenceSingleTenant": true` sets `PAPYRUS_MCP_REFERENCE_SINGLE_TENANT` (leave both off unless needed). There is no switch for the tools themselves: whenever MCP is enabled a staff identity gets `papyrus` and `papyrus_write` (see [The papyrus and papyrus_write tools](#the-papyrus-and-papyrus_write-tools)). The app-shell stack then sets these on the production branch:

- `PAPYRUS_ENABLE_MCP=true`
- `PAPYRUS_MCP_INVOKER_ROLE_ARN`: this app's own compute role, resolved by the stack, exactly like the CLI invoker. Nobody types an ARN or an account ID, and none is stored in Git.
- `PAPYRUS_MCP_OAUTH_CLIENTS`: the JSON of `oauthClients`.
- `PAPYRUS_MCP_APPS` and `PAPYRUS_MCP_REFERENCE_SINGLE_TENANT`, only when their flags are true.

These keys are managed by the template, so they cannot also be set in `cms.environment`. Validation refuses: an empty client ID, a client with no redirect, a redirect that is not an exact HTTPS URL (or HTTP on `127.0.0.1`, `[::1]` or `localhost`), any wildcard, credentials or fragment in a redirect, and `enabled: true` with no console origin. MCP is served from `<console origin>/api/mcp`, so the site must set `cms.consoleOrigin` (a console on its own host, which also needs `cms.siteOrigin`), or, when the console is served from the site host, `cms.siteOrigin` or `cms.domainName`. The consent sealing secret (`PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER`, the generated SecureString `/papyrus/<site>/prospectus-session-sealing`) is created by the stack whenever MCP is on, with or without Prospectus reader accounts (`cms.prospectusAccountsApiStageArn`); a site with both keeps the one secret it has. Staff MCP sign-in never depends on reader accounts: without them the consent page offers staff sign-in only. `papyrus-infra synth` refuses `enabled: true` when the production branch would lack the enable flag, the invoker role, the OAuth clients, the sealing secret or a console origin, and the backend build refuses MCP without the sealing secret, so a site whose app shell predates this must redeploy it (a reviewed change set) before its next release.

To apply it, deploy the app-shell stack, then release the site's backend: the backend build reads `PAPYRUS_ENABLE_MCP`, the invoker ARN and the console origin from the branch environment, and the CMS runtime receives the same `PAPYRUS_*` variables from the build. A site without the block, or with `enabled: false`, is unchanged.

Tenant-scoped sites (`PAPYRUS_TENANT_ID` set in `cms.environment`) get a narrower command list: the only Reference commands are `references show`, `references search` and `references list` (offered when the backend declares that it serves one publication) and `references approve`, `references reject` and `references set-rating` (offered when `referenceSingleTenant` is also true; see [Reference decisions](#reference-decisions)); assignments, reviews, evidence and Concept commands are not offered, and `stories request-publish` is not offered at all, because ReviewRequest has no tenant ownership key.

## Connect a site's MCP server

Each site has its own MCP server and its own connector; there is no shared connector across sites. The server is `<console origin>/api/mcp`, over Streamable HTTP, with OAuth (authorization code and PKCE). Papyrus has no dynamic client registration, so a client connects with a public client ID that the site lists in `cms.mcp.oauthClients`, and no client secret. The sites list these four:

| Client | Client ID | Registered callback |
| --- | --- | --- |
| Google Antigravity | `antigravity` | `https://antigravity.google/oauth-callback` and `https://antigravity.google.com/oauth/callback` (remote agents) |
| Claude (claude.ai, Claude Desktop, mobile) | `claude` | `https://claude.ai/api/mcp/auth_callback` |
| Claude Code | `claude-code` | `http://localhost:8977/callback` |
| Codex | `codex` | `http://127.0.0.1:8978/callback` |

Replace `<site>` and the URL with the site's own:

- **Antigravity**: add the server to `~/.gemini/config/mcp_config.json` (or a workspace's `.agents/mcp_config.json`), then sign in when Antigravity asks:

  ```json
  { "mcpServers": { "papyrus-<site>": { "serverUrl": "https://<console origin>/api/mcp", "oauth": { "clientId": "antigravity" } } } }
  ```

- **Claude** (claude.ai, Claude Desktop): Settings, Connectors, Add custom connector. Enter the name and the server URL; under Advanced settings set OAuth Client ID to `claude` and leave the secret empty. Then Connect.
- **Claude Code**: `claude mcp add --transport http --client-id claude-code --callback-port 8977 papyrus-<site> https://<console origin>/api/mcp`, then `/mcp` to sign in. Leave the client secret empty if asked.
- **Codex**: add to `~/.codex/config.toml`, then run `codex mcp login papyrus-<site>`:

  ```toml
  [mcp_servers.papyrus-<site>]
  url = "https://<console origin>/api/mcp"

  [mcp_servers.papyrus-<site>.oauth]
  client_id = "codex"
  callback_url = "http://127.0.0.1:8978/callback"
  callback_port = 8978
  ```

Sign-in opens the site's consent page: sign in to the newsroom with Google, check the client and callback it names, and Allow. A staff identity then lists exactly `papyrus` and `papyrus_write`; run `help` on `papyrus` first. A client ID or callback the site does not list gets "Invalid authorization request". A site whose console shares the public host forwards `/.well-known/oauth-*` and `/mcp/*` to the CMS at its edge ([infra/edge](../infra/edge/README.md)).

## Configuration

Set these site-specific values in the appropriate backend build and CMS runtime configuration:

- `PAPYRUS_CONSOLE_ORIGIN`: the exact HTTPS origin serving the CMS and `/api/mcp`, without a path or trailing slash. `PAPYRUS_SITE_ORIGIN` is the fallback when the console origin is not set. The origin is configured, never inferred from an incoming Host header.
- `PAPYRUS_SITE_ORIGIN`: the exact HTTPS public site origin. When reader steering is enabled, its host identifies the publication sent to reader actions. A missing or invalid public origin leaves reader tools unavailable. This origin can differ from the console origin.
- `PAPYRUS_MCP_INVOKER_ROLE_ARN`: the IAM role ARN of this site's CMS compute role. Only that role is granted permission to invoke the private grant and tools functions. The tools function can invoke the reader-actions function only when the reader-steering plugin and a public origin are configured.
- `PAPYRUS_MCP_OAUTH_CLIENTS`: a JSON object mapping registered public client IDs to arrays of exact redirect URIs, for example `{"client-id":["https://client.example/callback"]}`. Set it in the CMS runtime as well as any build environment that exports runtime variables. Unconfigured or invalid clients leave MCP unavailable. Client secrets and dynamic registration are not supported.
- `PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER`: the SSM SecureString parameter containing the site's sealing secret (the app shell creates it whenever MCP or Prospectus reader accounts are on); the runtime must be able to read it. Never put the value in configuration files or a repository.
- Optional `PAPYRUS_MCP_APPS=true` exposes the one Papyrus card resource (`ui://papyrus/card`, attached to `papyrus`). It defaults to false; ordinary text and structured tool results remain available.
- Optional `PAPYRUS_MCP_ALLOWED_ORIGINS` is a comma-separated list of exact HTTPS browser origins, for example `https://client.example,https://another.example`. There are no browser origins by default; wildcards, paths and HTTP are rejected. Native clients without an Origin header do not need this list.
- Optional `PAPYRUS_TENANT_ID` scopes the user-pool client to the site's tenant. The Reference commands are hidden for tenant-scoped sites that do not declare one publication. `PAPYRUS_MCP_REFERENCE_SINGLE_TENANT=true` enables Reference decisions; see [Reference decisions](#reference-decisions) for what a tenant-scoped backend also needs. Leave it off otherwise.

The site backend provisions the conditional Story draft mutation and its transaction grant together with the tools function, so it enables `stories save-revision` when that backend is released. A saved draft reports its editorial check separately; drafts containing images are refused until media carry-forward is atomic.

The protected resource is `<console-origin>/api/mcp`. Its challenge points to `/api/mcp/oauth/resource`. Authorization server metadata is at `/.well-known/oauth-authorization-server`, the browser consent page is at `/mcp/authorize` (with `/mcp/callback` for the opt-in renewable staff provider and `/mcp/sign-in` for same-tab newsroom sign-in), and the authorization, token and revocation endpoints are under `/api/mcp/oauth/`. A CMS behind an edge distribution must forward all these routes and preserve authorization headers and OAuth query parameters. See [MCP OAuth](mcp-oauth.md).

OAuth clients use authorization code with PKCE S256 and registered redirects. Access tokens last at most 15 minutes. Refresh stops at the upstream browser session expiry, when the user must authorize again. Staff use Google/Cognito. Readers use a valid Prospectus site subject. They can authorize when the CMS and public site share the same canonical origin, or, on a site that opts in with `cms.mcp.splitReader`, when the console is on its own origin (see below). Reader writes follow the existing Reader Steering production switch and policy.

For a reproducible, not-yet-run ChatGPT host trial and registered public-client manifest example, see [MCP host trial](mcp-host-trial.md).

## Reader sign-in when the console has its own origin

Off by default and a separate opt-in on top of MCP: `"splitReader": true` in `cms.mcp` (site.json) sets `PAPYRUS_MCP_SPLIT_READER` on the production branch. It needs `cms.mcp.enabled` and a `cms.consoleOrigin` different from `cms.siteOrigin`. Without it a split-origin site keeps reader authorization unavailable, exactly as before; a site that opts in with unusable origins logs `reader_handoff_config` and also offers no reader sign-in, and never falls back to the same-origin path. The public site's edge must forward `/mcp/reader-handoff` to the CMS, in addition to the Prospectus sign-in routes it already forwards. Editorial (staff) sign-in is unchanged. The design, the sealed values and what each side checks are in [MCP OAuth](mcp-oauth.md#reader-sign-in-across-origins).

## Renewable staff access

Off by default and a separate opt-in on top of MCP: `"renewableStaff": true` in `cms.mcp` (site.json) sets `PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF`, or `features.mcpRenewableStaff: true` in the site's backend settings. It needs `mcp`, Google sign-in and the console origin. A site without it synthesizes exactly as before, and its grants keep the shorter deadline described in [MCP OAuth](mcp-oauth.md).

When on, the site's existing publication user pool gets one more app client, `papyrus-mcp-staff`, used only by the private grant service. It is public and Google-only, takes the authorization code grant with one exact callback, `<console origin>/mcp/callback`, enables token revocation and refresh-token rotation with no retry grace, and signs 15 minute access and ID tokens with a seven day refresh token. Password, SRP, custom, implicit, client-credentials and legacy refresh-token flows are off. The identity pool does not trust it, so its tokens never become AWS credentials. PKCE S256 is applied by the grant service on each authorization request; Cognito has no stack setting that forces it on a public client. The grant service's `issue_staff` operation and server-side renewal for this client are described in [MCP OAuth](mcp-oauth.md#renewable-staff-connections); the CMS callback route that calls it is a separate slice, so until it ships nothing signs in on this client.

The backend also tells the curation Lambda the client's ID (`CURATION_MCP_CLIENT_ID`) next to the web and CLI client IDs, so a connected agent decides as the verified person but can never approve, create, list, deny or revoke a delegation (see [story reporting](story-reporting.md)). The build refuses an agent client that equals the web or CLI client, or a missing client ID. The grant function receives the pool, region, client, exact callback and token endpoint as its own environment (`MCP_STAFF_*`); `staff_provider.py` there verifies tokens against exactly those: signature, issuer, token use, app client, expiry, matching subject, username and authentication time, the initial nonce and a staff group.

Do not turn it on for a production site as part of the review of the client itself. Whether Cognito managed login returns a fresh, signed authentication time after the previous deadline must be proven on the isolated HTTPS pilot before a site relies on renewal; a site that cannot prove it stays on the shorter grant.

## Verification and limits

Run `npm run test:mcp-integration` locally for seeded staff and reader protocol, access, disabled-state, App and infrastructure checks. Run the other MCP transport, OAuth and domain checks in CI; these use fakes and make no AWS calls. To check a configured site after its normal release, use a registered client to discover the protected resource, complete consent, list tools and read a permitted record. Verify an unauthenticated call is challenged and a reader cannot call a staff tool. Do not include bearer tokens or private identity claims in logs or reports.

## Story commands

- `stories search` finds Stories by the words in their title, headline, dek, subtitle, blurb, address and text, best first, from the site's [search document](search-document.md) (no table scan, no time budget). Every word must appear and each hit says whether it matched in the `title` fields or the `text`. By default star ratings and freshness count together (`sort`: `quality`, `recent` or `stars`); filters are `stage`, `status`, `type`, `section`, `minStars`, `since` (a date or a span such as `7d`), `includeArchived` (spiked and retired Stories are left out otherwise) and `language` (translations are left out unless a code such as `es-419`, or `all`, is given). `limit` is 1 to 100 and `nextToken` continues; the answer carries `total`, `asOf`, `filters` and `documentUpdatedAt`. `references search` is the same for References (`status`, `section`, `minStars`, `minPrediction`, `since`; `sort` also takes `prediction`). `stories list` and `references list` are not the same without words: they read the site's table indexes by partition and sort key, newest first, and never the search document, so they work on a site that has none. `stories list` takes `stage`, or `type` with `status`, and `since`; `references list` takes `status`, `since` and `sort` (`recent`, or `prediction` for the pending References the Cyclotron rates likeliest first, without `since`). A filter or sort no existing index serves is refused with a pointer to `search`; ranked or multi-field discovery is `search`. The two searches need the site's search document, and one that has not built it answers `unavailable` with the rebuild instruction. The caller must be in the `editor` or `admin` group (read from the verified ID token).
- `stories show` returns the card with its slug, section, address (`urlPath`, without the site's URL-style suffix), dek, subtitle, blurb, authors, publication time and front matter, and, where References are readable (not a backend shared between publications), the linked References and Concepts. `--version` reads one saved version's text.
- `stories versions list` lists metadata only: who saved each version, when, why, its stage and rating. Read a version's text with `stories show` and `--version`.
- `stories procedure show` is brief: the stage, the next step and a state for every step. A step names the grammar command that does it, or none when only a person or the Papyrus command line can; every `command` and every `suggest` line is one this server runs, and no local file path is given. `--verbose` adds each step's role and status.
- A failure carries a code and a message written for the agent: `not_found` (names the record), `invalid_argument` (names the field), `stale_revision`, `forbidden`. Text from libraries or the site API is never echoed; an unclassified rejection is `invalid_request` with a generic message.

The implementation is stateless Streamable HTTP: POST requests and notifications are supported; a server event stream and session resumption are not. The tool list is capability-based and is narrower than the full domain vocabulary. Staff capabilities include Story reads and versions, evidence and conditional stars; Reference reads and conditional decisions where configured; and ordinary review reads and answers. Conditional text-only Story draft saves are available only when the site has enabled the capability and its deployed mutation and transaction permissions are present. `stories request-publish`, when available on a non-tenant backend, runs the existing publish validation and requests or reuses a human approval bound to the Story version and content. It returns pending or rejected when approval is needed; an ungated or approved Story receives a staff-console handoff, with approval reported when applicable. It never publishes. See [MCP publication requests](mcp-publish-requests.md). Reference stars are available only where Reference decisions are (see below). Direct publishing is not exposed; publish-gate decisions remain for a person, and publish requests are unavailable on tenant backends because ReviewRequest has no tenant ownership key. Reader capabilities are submit and comment when available. Run `help` on `papyrus` for the commands the signed-in identity can use. App cards are optional and clients without App support use the text and structured results. No production integration or live host interoperability test is implied by the seeded checks.

## Reference decisions

`references approve` and `references reject` accept or reject the Reference shown on a card, and `references set-rating` rates it 1 to 5 stars (a star on a pending or archived Reference, or on one a machine rejected, accepts it as an agent decision, through the same guarded decision; an acceptance already made is left as it was, and a rejection a person made stays rejected: the agent's rating is saved and the Reference is not accepted, because a person's rejection wins over an agent's star, Ryan, 2026-12-09. A person's own star, in the newsroom or signed in on the command line, accepts a rejected Reference). Both are conditioned on the version and revision the card names, scoped, and guarded identically; the rating runs as `agentSetReferenceStars`, beside the Story agent stars. It runs as the signed-in editor's own session: the data API's `agentReviewReferenceCuration` is open to the same `editor` and `admin` groups as the other agent decisions (`agentSetItemStars` for Stories), the deployment's own switch (`referenceSingleTenant`) turns it on, and no secret, token or key goes through a card or the chat. The vote is recorded as an agent decision.

**Tenant-scoped backends.** Reference rows carry no tenant authorization, so a backend with `PAPYRUS_TENANT_ID` decides References only when it also declares that it serves one publication, with the declaration Reference intake already uses ([multi-tenancy](multi-tenancy.md)):

```json
"cms": {
  "environment": { "PAPYRUS_TENANT_ID": "<tenant>", "PAPYRUS_SINGLE_PUBLICATION_BACKEND": "true" },
  "mcp": { "enabled": true, "referenceSingleTenant": true }
}
```

With both, the site backend passes the switch and the declaration to the tools function, and the switch plus the declaration to the category-action function, which takes the tenant and the one-publication fact from the request's tenant context (`currentTenantContext().singlePublication`, built from the declaration by the shared tenant-context builder, true only on a dedicated stack that carries a tenant); the tools function then offers `references show`, `references search`, `references list`, `references approve`, `references reject` and `references set-rating` (and no other Reference command, apart from the writes that follow the switch; a backend that declares one publication but has no switch offers only the two reads) and the function scopes each decision to the backend's tenant: a Reference stamped for another tenant is refused, the write is conditioned on the backend's tenant, and a row written before rows were stamped is the one publication's own. `references show` and `references search` return, for each Reference, `lineageId`, `id` (the `--version-id` of the write commands), `updatedAt` (also `revision`: the `--revision`), `starRating`, `curationStatus`, `sourceUri`, `title` and the Cyclotron's prediction (`predictedAcceptProbability`, `predictionDecidedAt`). `references search` matches the phrase in any letter case in the title and the source address, reads pages until `limit` matches are found (an empty page does not end it), leaves out rows stamped for another tenant, and, like `stories search`, returns `partial: true` with a `nextToken` when its 10-second budget runs out. Without the declaration the site backend stops the build (`MCP Reference decisions on a backend with PAPYRUS_TENANT_ID need PAPYRUS_SINGLE_PUBLICATION_BACKEND=true`) and the tools function offers no Reference command. A shared stack is refused. Whoever adds a second publication to the backend removes both the declaration and the switch first.

**Lineage guard.** A Reference version is made by writing the next version's row (`<lineage>-v<n+1>`, current) and then marking the old row superseded, so for a moment the old row still reads current. The decision therefore commits as one DynamoDB transaction: the conditional update of the row the card showed (current, same lineage, same revision, the backend's tenant) together with a check that the next version's row does not exist. A creator that wrote the next version first makes the decision fail as `stale_revision`; the function's role may use only `UpdateItem` and `ConditionCheckItem` on the Reference table, and only inside `TransactWriteItems`. A creator that writes the next version after the decision leaves the old row superseded; the read-back after the write finds the decided row is no longer the lineage's one current version and reports `stale_revision`, so the agent re-reads and decides again from the new card. A function with no Reference table configured refuses the decision; there is no unguarded path. Code: `amplify/functions/category-action/reference-lineage-guard.ts`; tests: `scripts/test-reference-review-api.ts`.

## The papyrus and papyrus_write tools

These are the only staff tools, whenever MCP is enabled and with no switch: staff get `papyrus` and `papyrus_write`, readers get `reader_comment` and `reader_submit`. Both staff tools speak one command grammar, `<group> [<sub-noun>] <verb> [<id>] [--flag value]`: `papyrus` runs the commands that read and `papyrus_write` runs the commands that change something. The CLI speaks the same grammar. A reader is a different audience (a site subject verified through Reader Steering, served by a separate function with its own policy), so it keeps its two small tools and none of the grammar; if reader parity is wanted later, that is its own story.

Input, on both tools: `command` (one line, split with shell quoting rules but never run by a shell, at most 4000 characters) or `argv` (a list of words), never both; `body` for Markdown, which fills the command's text argument (`stories save-revision` takes it); and an optional `site`, equal to `--site`. With no `command` or `argv` the tool answers `help`.

Every answer is an envelope. Success is `{ok: true, result}`. Failure is `{ok: false, error: {code, message, usage}}` with `isError` set, where `usage` is the exact line to correct the call. Codes: `invalid_command`, `unknown_command`, `unknown_flag`, `missing_argument`, `invalid_argument`, `unknown_topic`, `unavailable`, `wrong_tool`, `unknown_site`, `invalid_request` and `forbidden`, plus `not_found` and `stale_revision`.

- A command that reads, sent to `papyrus_write`, or the reverse, is refused with `wrong_tool` naming the right tool. `papyrus_write` is listed only if some write command is available.
- A command runs the same handler, with the same arguments, as on the CLI. A command is offered where the site's available commands include its words (`src/papyrus_content/hosted_commands.py`): tenant gating and the story and Reference switches apply, and help hides what the site does not offer. A hidden command answers `unavailable`. A new grammar command is offered by default; it is removed only by being named in a gating set, and a test checks that every word in those sets is a grammar verb.
- `help`, `<group> --help` and `<group> <verb> --help` give three layers of help; `guide --list` and `guide <topic>` serve the workflow guides in `src/papyrus_content/data/guides`. Both work on either tool.
- `--site` may name the site's host (`PAPYRUS_SITE_HOST`) or its id (`PAPYRUS_SITE_ID`); the deployment sets both. Any other value is refused with `unknown_site`.
- A word the grammar does not have, including a command's old name, is an unknown command like any other: the answer is the group's usage, built from the current commands.
- Reader identities do not get these tools; they keep `reader_comment` and `reader_submit`. A staff call to any other name, including the old `<group>_<command>` tool names, is refused with `forbidden` and names the two tools.

The companion skill, [`src/papyrus_content/data/skills/papyrus/SKILL.md`](../src/papyrus_content/data/skills/papyrus/SKILL.md), tells an agent how to use them.

### Sites

`sites list` and `today` are words of the grammar on `papyrus`. Both stay offered on every backend, including a tenant-scoped one.

- `sites list` answers from what the server already holds and reads nothing from the site. A server is bound to one site, so the list holds that one site: `id` (the tenant, else the site's host, else its site id), `name` (the publication name, else the host), `domain`, the caller's `role` (the highest of admin, editor, curator and member, read from the verified token's tenant claims or Cognito groups; it describes access and never grants it), and `default: true`. Another `--site` is `unknown_site`. A shared server, once it serves a grant per site, will list the grant's one site the same way; one connection across many sites is a later milestone.
- `today` runs the site's `todayOverview` with the caller's own token, so only editors and admins get it. `--day`, `--time-zone` and `--runs` are the arguments; the runs of each responsibility are left out unless `--runs` is given. Needs attention can hold hundreds of items, so `attention` carries the first 10, `attentionCount` the total and `attentionNextToken` (present while more remain) the offset of the next page; `--attention-limit N` (1 to 200) and `--attention-next-token` read the rest. The server answers `forbidden` for a caller who is not on staff and `unavailable` when Today cannot be read.

### References and knowledge

`references` and `knowledge` are words of the grammar on `papyrus` and `papyrus_write`. They run through the editor's own session, so every decision is recorded as that editor's, and every write is conditional on a revision the caller read.

- `references text show`, `add`, `set-section`, `clear-rating`, `link-concept` and `unlink-concept`, with `references approve`, `reject` and `set-rating` that already existed. `references create <url> --title T --rationale W [--stars 1-5] [--section S]` registers the address, approves it at once (a source added by hand never waits in the pending queue), and rates and files it when asked; the answer says `source: manual`. The site's `intakePendingReferences` no longer reads the source page: a large PDF took 65 seconds there, past the 30 second API Gateway limit, and left the Reference pending and unrated (PPY-6e7950). It records the Reference and queues its capture, preview and prediction, which the router completes later; `references create` returns as soon as the approval, stars and section are recorded, with an `intake` object (`capture`, `prediction`, `continues`), and `references show` prints the same `intake` and the Reference's `section` (`{id, title}`). A section name the site does not know is refused before anything is added. `--rating` was renamed `--stars`, the word `set-rating` and `stories set-rating` already use. An address already pending is approved, and one a person rejected stays rejected and says so. `clear-rating` and `set-rating` go through `agentSetReferenceStars`; `set-section` sends the revision to `setReferenceSection`, which refuses a stale one; `references reject --reason-code` is the standard reason (`agentReviewReferenceCuration` reads `reasonCode`).
- `knowledge proposals list|show|approve|reject` review Concepts, topic clusters and relations by `concept:<node key>`, `relation:<id>` and `cluster:<id>`. A write sends `expectedUpdatedAt` with the patch of the row that was read, and `applyKnowledgeReview` (which now also accepts the review of a topic-cluster `SteeringProposal`, and keeps a decision's `reason` on its actor) refuses it as `stale_revision` when the row moved. An agent's decision is recorded as `ai`. `knowledge concepts search|show|related|adopt`, `knowledge sections list|show|create` (a new section starts hidden) and `knowledge relations list` (a Concept is required over MCP) are the other commands.
- `knowledge concepts merge` moves rows the review mutation cannot, so it is a command-line operator command (`papyrus --auth iam knowledge concepts merge`) and is never offered here.
- On a tenant-scoped backend the commands that read or write rows with no tenant key are withheld unless the backend declares one publication (`PAPYRUS_SINGLE_PUBLICATION_BACKEND=true`, docs/multi-tenancy.md), because only that declaration says the rows are the backend's own. `stories request-publish` also needs the publish-request switch, and `assignments create` is never offered on a tenant backend. `papyrus help` and `papyrus guide --list` list only what the site runs: a guide is listed where the site runs at least one command it teaches. The Reference writes follow the same switch as the Reference decisions (`referenceSingleTenant`). What each mode withholds:

<!-- generated:commands:hosted -->
<!-- Generated by scripts/generate_command_docs.py from the command registry. Edit the registry, then run the script. -->

The hosted tools offer 162 staff commands at most. With every optional switch on, each mode offers these and withholds the rest:

- A backend with no tenant key: 144 offered; withheld: `announcements preview`, `figures directive show`, `figures render`, `figures variants create`, `figures variants save-revision`, `guidelines checks run`, `guidelines files check`, `guidelines files diff`, `guidelines files export`, `guidelines files save-revision`, `guidelines rewrites suggest`, `images apply`, `images generate`, `images pictures create`, `knowledge concepts merge`, `procedures pauses list`, `system costs show`, `system deployments show`.
- A tenant-scoped backend that declares one publication (`PAPYRUS_SINGLE_PUBLICATION_BACKEND=true`): 143 offered; withheld: `announcements preview`, `assignments create`, `figures directive show`, `figures render`, `figures variants create`, `figures variants save-revision`, `guidelines checks run`, `guidelines files check`, `guidelines files diff`, `guidelines files export`, `guidelines files save-revision`, `guidelines rewrites suggest`, `images apply`, `images generate`, `images pictures create`, `knowledge concepts merge`, `procedures pauses list`, `system costs show`, `system deployments show`.
- A tenant-scoped backend that does not: 83 offered; withheld: `announcements preview`, `assignments create`, `assignments list`, `assignments show`, `figures check`, `figures design show`, `figures directive show`, `figures primitives show`, `figures render`, `figures rules show`, `figures variants create`, `figures variants save-revision`, `guidelines checks run`, `guidelines context show`, `guidelines drafts check`, `guidelines files check`, `guidelines files diff`, `guidelines files export`, `guidelines files save-revision`, `guidelines languages list`, `guidelines resolve`, `guidelines rewrites suggest`, `guidelines save-revision`, `guidelines set-languages`, `guidelines show`, `guidelines versions check`, `guidelines versions diff`, `guidelines versions list`, `images apply`, `images candidates discard`, `images candidates list`, `images candidates select`, `images candidates show`, `images capabilities show`, `images examples create`, `images examples delete`, `images generate`, `images pictures create`, `images prompt preview`, `images style create`, `images style resolve`, `knowledge concepts adopt`, `knowledge concepts merge`, `knowledge concepts search`, `knowledge concepts show`, `knowledge proposals approve`, `knowledge proposals list`, `knowledge proposals reject`, `knowledge proposals show`, `knowledge related list`, `knowledge relations list`, `knowledge sections create`, `knowledge sections list`, `knowledge sections show`, `procedures pauses list`, `references approve`, `references clear-rating`, `references concepts link`, `references concepts unlink`, `references create`, `references list`, `references reject`, `references related link`, `references search`, `references set-rating`, `references set-section`, `references show`, `references text show`, `reviews answer`, `reviews list`, `reviews show`, `stories concepts link`, `stories concepts unlink`, `stories evidence list`, `stories references link`, `stories references unlink`, `stories request-publish`, `system costs show`, `system deployments show`.
<!-- /generated:commands:hosted -->
- A `knowledge proposals list` of Concepts or clusters reads the whole table, as the old command did; `--import-run` narrows it to one run.

### Automation and distribution

`assignments`, `procedures`, `monitors`, `announcements` and `reviews` are words of the grammar too. Each runs one handler of `mcp_automation_commands.py`, or, for a command that runs a row of the operation table (`announcements`, and the agent controls under `procedures`), `run_operation`, which hands the row to the same `execute` the newsroom console reaches, so the gates are the console's. Run on the hosted tools, the caller is an agent: a command that only a person may run (`procedures wake`, `redirect`, `wake-overdue`, `pause`, `resume`, `undo-run`, and `announcements set-budget`, `update-settings`, `resume`, `retry`) answers `human_required` or `blocked` with the reason.

- `procedures list`, `show`, `list-runs`, `show-run` and `run` ask the site's own `automationOverview` and `runAutomation` with the caller's token. `procedures run` starts a run now and spends the site's AI budget, so it is a `papyrus_write` command. `procedures pauses list` reads S3 through the signed-in identity pool, which the tools function does not hold, so this server does not offer it.
- `monitors list` (feeds, or `--section runs|router-runs|items|email-submissions|classifier-status`) and `monitors show` read what the console's Monitoring page reads. They have no command that turns a monitor on or off.
- `announcements scheduled list` lists the Deliveries waiting for a time, soonest first, with their Stories and words, which the console does not show. `announcements preview` makes a model call and needs the site's origin, so it is not offered; `preview-delivery` shows a Delivery's words as the channel will show them.
- `assignments create <story> --kind research|reporting|handoff` creates the work on a Story; the direction goes in `body`. It is not offered on a tenant-scoped site, where an Assignment has no ownership key.
- `reviews list --kind flag|soft-review|hard-gate|publish-approval|handoff` narrows the list; `publish-approval` lists the requests that wait for a person and needs no subject, and `handoff` lists the Story's handoffs in place of reviews. `reviews answer` records a person as that person and an agent as `agent:<name>`.

The commands that only exist on a machine with AWS credentials (running a worker, the deploy's definition steps, the research and reporting runs) are operator commands of the CLI: they pass the words after them to the function they always ran, and are never offered on these tools.

### Images, figures and guidelines

`images`, `figures` and `guidelines` are words of the grammar on both tools. Each runs with the person's own token, so the site applies that person's rights: only an admin saves guidelines, and adding, changing or removing a binding rule needs a person (an agent is refused with `forbidden` and nothing is saved). Reading and saving go to the same operations the image door and the CLI use.

- `images candidates list`, `show-candidate` (a short-lived preview address, never the private file path), `select` (records the pick; it changes no Story and is not approval), `discard`, `resolve-style`, `draft-style`, `add-style-example` and `remove-style-example` run on the tools. The style profile itself is `guidelines show|diff|save-version|list-versions --kind image`.
- Not offered over the tools, and hidden from help, because they spend with the image provider's key, write the media bucket, or need a browser or a folder on the person's machine: `images generate`, `apply` and `upload-picture`; `figures render`, `show-directive`, `localize` and `save-variant`; and `guidelines files check`, `diff-files`, `save-files` and `export-files`; and `guidelines checks run` and `suggest-rewrite`, which may call models (the tools function holds no model credentials and times out at 25 seconds). The CLI runs them. `figures check`, `show-rules` and `show-primitives`, and `guidelines drafts check`, run on the tools: the text goes in the `body` (and `--metadata` for a figure).
- On a tenant backend that does not declare one publication, none of these commands is offered: guideline and picture records need a one-publication backend.
- `guidelines set-languages` writes only against the `--revision` that `list-languages` printed (the settings row's `updatedAt`, or `none`); a settings row that changed since is refused with `stale_revision`.

### System

`system` reads how the site is built, deployed and paid for. Four commands are reads, on `papyrus` only: `system deployments show` (recent Amplify jobs of the CMS, reader and staging builds), `system costs show` (the AI spend ledger by cycle, and any halt), `system corpora show` (corpora, and each catalog file's presence and item count against the records) and `system config show` (the deployed configuration snapshot, the editorial settings and the publish approval).

- They are for the site's admin group. The hosted tools read the `admin` group from the staff ID token, which the CMS has already verified before it invokes this function (the function decodes it and verifies nothing again; only the site compute role may invoke it). A token whose tenant claims name another tenant is never this site's admin. Anyone else who runs one gets `forbidden` naming the admin group, and the `system` group is left out of their help and the tool description.
- A read is offered only where its source is configured: `config` and `corpora` always, `deployments` when an Amplify app is set, `costs` with a tenant and the monitoring table parameter.
- The tools function gets narrow read grants for this on every MCP site (`amplify/mcp-tools/system-read-access.ts`): `amplify:ListJobs` on the site's own branches, one `ssm:GetParameter`, `dynamodb:GetItem` on the monitoring table limited by leading keys to this tenant's AI spend and the halt rows, and `s3:GetObject` on `metadata/catalog.json` files in the site bucket. The configuration snapshot is a small JSON environment variable (at most 2 KB, no secrets) and needs no grant.
- Every other `system` command (rebuilds, projecting pages, backfills, copies, `corpora check-local`) is an operator command: it exists only on the command line, needs `papyrus --auth iam`, passes its flags through to the command it replaced, and answers `unavailable` over the tools.

## One command registry for the CLI and the MCP server

Every command is defined once in `src/papyrus_content/command_registry.py`. A command is reached by its grammar words, `papyrus <group> <verb>`, on the `papyrus` and `papyrus_write` tools and on the CLI; no tool name equals a route, and no MCP tool exists for a single command. The CLI flag `--lineage-id` is the argument `lineageId`. Help, descriptions and input schemas are generated from the registry, and the CLI and the hosted tools run the same `StaffReads` handlers through `command_runner.run_command`. `command_registry_test.py` fails when the two surfaces drift apart. Reader commands (`reader_comment`, `reader_submit`) are MCP-only by design, and `references show` stays on the operator pod-backend transport; these three are the named exceptions in the test. A handler that serves both surfaces branches on the principal: the operator CLI principal (`is_operator`) gets wider filters and richer data, while an external MCP principal keeps its story-scoped, tenant-checked reach and is refused the operator-only options. The CLI only renders the handler's data as tab rows, or prints it as JSON. The test also fails for any new MCP tool table defined outside the registry; the few modules on its shrink-only list are not served by the hosted MCP.

## The stories group (PPY-617c64, PPY-802c06)

`papyrus` and `papyrus_write` run the whole `stories` group: `show`, `list-versions`, `list-evidence`, `list-localizations`, `next-steps` and `search` read; `create`, `save-revision`, `update`, `set-rating`, `clear-rating`, `move-stage`, `complete-step`, `localize`, `link-` and `unlink-` reference, concept and story, `schedule-publish`, `cancel-schedule`, `request-publish`, `publish`, `unpublish`, `refresh-page`, `spike`, `retire` and `delete` write. Every write that changes a current version quotes the `--version-id` and `--revision` that `show` printed, and the site checks them in one conditional write. `save-revision-from-files` uploads pictures and runs only on the command line with AWS credentials.

Most writes run in the site's content-actions function through the `storyCommand` mutation, because the editor's token cannot reach storage, the scheduler or the append-only relation updates. The function decides who is acting from the token's sign-in client: the Newsroom's own session is a person and may approve a publish; a CLI or MCP session may be driven by an agent, so `publish` from either answers `approval-required` and names `stories request-publish`. `delete` writes a record of who deleted the Story and why to the media bucket (`audit/story-deletions/`) before it removes anything. A backend that holds more than one publication does not offer the commands that link References and Concepts.

## App cards

With `PAPYRUS_MCP_APPS=true` there is one App resource, `ui://papyrus/card`, attached to the `papyrus` tool (a tool points to one resource only). It draws a Story card or a Reference card when a `papyrus` result holds a `story` or a `reference`, and nothing for any other result, so help text and lists show no card. The card reads through `papyrus` and changes records through `papyrus_write`, both with `argv` (user text goes in the `--flag=value` form), for example `references approve <id> --version-id=... --revision=...` or `reviews answer <id> --revision=... --decision=...`. It only offers the commands the site runs: the tools function returns their words in `_meta.papyrus.availableCommands` on a successful `stories show` or `references show`, and the CMS removes that key when Apps are off, so the tool result is then unchanged. Code: `lib/mcp/cards.ts` (`cardCommands`), `mcp_tools.CARD_COMMANDS`.

## Upgrading from named tools

The per-command staff tools are gone and there are no aliases. Hosts cache the tool list: refresh or reconnect the server (Antigravity), refresh the custom connector (ChatGPT), or start a new session (Claude), and a stale call to a removed name fails. Prompts and skills that name an old tool must use the grammar words on `papyrus` or `papyrus_write` instead (`help` lists them). A site's `site.json` must drop `cms.mcp.unifiedTools` (and any hand-set `PAPYRUS_MCP_UNIFIED_TOOLS` in `cms.environment`): the app shell refuses a config that still has it, with the reason. Grants and consent are not per tool, so nobody re-consents. On a site that did not have the old flag, the tools function now carries the narrow system-read grants, which is a reviewed infrastructure change.

## Developing the MCP server locally

You do not need a deploy to change the MCP routes, the OAuth flow or the tools. `npm run mcp:dev` runs the site's own Next routes under `next dev` on `https://localhost:3001` and answers the three AWS calls they make from one local Python process:

| What the routes call | Locally |
| --- | --- |
| the grant function (`amplify/functions/mcp-oauth/handler.py`) | the same handler and the same `Grants` code, with an in-memory store in place of DynamoDB and KMS |
| the tools function (`amplify/functions/mcp-tools/handler.py`) | the same handler, so `papyrus` and `papyrus_write` run the CLI grammar from `src/papyrus_content` |
| the consent-sealing secret in SSM | a fixed local secret |

The AWS SDK sends those calls to the stand-ins through `AWS_ENDPOINT_URL_LAMBDA` and `AWS_ENDPOINT_URL_SSM`, and the dev server is given dummy AWS credentials, so nothing in AWS is read, created or changed and no route code is swapped out. The code is `scripts/mcp-dev.mjs` (the launcher) and `scripts/mcp_local_lambdas.py` (the stand-ins). The origin is HTTPS because the MCP origin must be and the consent cookie is `Secure`: the launcher makes a self-signed certificate for `localhost` in `.mcp-dev/` (git-ignored); accept it once in a browser.

```bash
# the shared Python environment that has the project's dependencies (any Python 3.12 with them installed will do)
export PAPYRUS_PYTHON=$(poetry env info --executable)

npm run mcp:dev:check   # starts everything, checks it, stops it: about 6 seconds once Next has compiled the routes
npm run mcp:dev         # starts it and leaves it running; edit lib/mcp/*, app/api/mcp/*, src/papyrus_content/mcp_tools.py, src/papyrus_content/command_runner.py and call again
npx tsx scripts/mcp-local-check.ts   # the same check against the running server
```

The check (`scripts/mcp-local-check.ts`) fetches both discovery documents, shows that a call with no token is sent to sign in, starts an authorization (the grant stand-in records it and the consent page asks to sign in), then mints an agent's access token without a browser (`POST http://127.0.0.1:4599/dev/token`, a real grant issued and exchanged through the deployed `Grants` code) and runs `initialize`, `tools/list` (exactly `papyrus` and `papyrus_write`) and `papyrus help` over the real `/api/mcp` route. Python edits are picked up when `mcp:dev` is restarted (Next reloads on its own); the stand-ins forget every connection when they stop.

Ports are `PAPYRUS_MCP_DEV_PORT` (3001) and `PAPYRUS_MCP_DEV_STANDIN_PORT` (4599). `PAPYRUS_MCP_OAUTH_CLIENTS` defaults to a `mcp-dev` client with `http://127.0.0.1:8976/callback`.

### Against a real site's data

By default the tools function has no site API, so commands that read or write records fail with a site error and `help`, guides and the tool list work. To run them as you against a real site, sign in with the CLI and name the site:

```bash
papyrus login machinesonmachines.example        # your own site; the CLI keeps the session
PAPYRUS_MCP_DEV_SITE=machinesonmachines.example npm run mcp:dev:check
```

The stand-ins then use that site's GraphQL endpoint and your current ID token from the CLI session (`PAPYRUS_MCP_DEV_ID_TOKEN` supplies a token directly). A tenant-scoped backend also needs `PAPYRUS_TENANT_ID`, and `PAPYRUS_SITE_HOST` / `PAPYRUS_SITE_ID` give `--site` its names, exactly as on the deployed function. Writes go to that real site as you.

The launcher also reads your `amplify_outputs.json` (or `PAPYRUS_MCP_DEV_BASE_OUTPUTS`) and only overwrites `custom.mcpOAuth` and `custom.mcpTools`, in a copy under `.mcp-dev/`.

### What does not run locally

- **The renewable staff sign-in through the Cognito hosted UI.** The `papyrus-mcp-staff` app client has exactly one callback URL, the site's deployed `/mcp/callback` (`amplify/auth/mcp-staff-client.ts`), and `renewableStaffProvider` refuses any other redirect URI. A redirect to `https://localhost:3001/mcp/callback` is therefore rejected by Cognito, and the local outputs carry no `custom.mcpOAuth.staff`. Adding a localhost callback to that client is an infrastructure change to the deployed pool, so it is not done here. The grant side of renewal (`issue_staff`, `refresh`, rotation and revocation) is covered by the unit tests with a fake Cognito (`amplify/functions/mcp-oauth/test_staff_renewal.py`), not by this loop.
- **The newsroom's ordinary browser sign-in at the consent step.** It needs your Amplify outputs' user pool and a session cookie for `https://localhost:3001`; the Newsroom web client registers `http://localhost:3001/`, so a Cognito round trip to the HTTPS local origin is not expected to match. The consent page's own behaviour (cookie, CSRF, Allow and Deny, the redirect back to the client) is checked by `scripts/test-mcp-oauth-http.ts` and `scripts/test-mcp-oauth-browser.ts` with an injected identity.
- **DynamoDB and KMS behaviour** (conditional writes, envelope encryption, the owner index): covered by `test_store.py` and `test_store_transactions.py` with fakes. The in-memory store keeps the same compare-and-swap rules but is not those services.
- **IAM**: that only the site's compute role may invoke the two functions is checked by `scripts/test-mcp-tools-infra.ts` against the synthesized template, not here.
