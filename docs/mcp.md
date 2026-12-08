# Site MCP service

MCP is off by default. A site may opt in with `backend.features.mcp: true` or `PAPYRUS_ENABLE_MCP=true` in its backend build. This provisions a private grant store and tools Lambda for that site. It does not change a shared stack. Enable a site only after its backend and CMS runtime have all the configuration below; do not use a deployment to test the feature.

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

Optional `"apps": true` sets `PAPYRUS_MCP_APPS`, `"referenceSingleTenant": true` sets `PAPYRUS_MCP_REFERENCE_SINGLE_TENANT` and `"unifiedTools": true` sets `PAPYRUS_MCP_UNIFIED_TOOLS` (see below; leave all three off unless needed). The app-shell stack then sets these on the production branch:

- `PAPYRUS_ENABLE_MCP=true`
- `PAPYRUS_MCP_INVOKER_ROLE_ARN`: this app's own compute role, resolved by the stack, exactly like the CLI invoker. Nobody types an ARN or an account ID, and none is stored in Git.
- `PAPYRUS_MCP_OAUTH_CLIENTS`: the JSON of `oauthClients`.
- `PAPYRUS_MCP_APPS`, `PAPYRUS_MCP_REFERENCE_SINGLE_TENANT` and `PAPYRUS_MCP_UNIFIED_TOOLS`, only when their flags are true.

These keys are managed by the template, so they cannot also be set in `cms.environment`. Validation refuses: an empty client ID, a client with no redirect, a redirect that is not an exact HTTPS URL (or HTTP on `127.0.0.1`, `[::1]` or `localhost`), any wildcard, credentials or fragment in a redirect, and `enabled: true` with no console origin. MCP is served from `<console origin>/api/mcp`, so the site must set `cms.consoleOrigin` (a console on its own host, which also needs `cms.siteOrigin`), or, when the console is served from the site host, `cms.siteOrigin` or `cms.domainName`. The session sealing secret (`PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER`) is already set by the stack for sites with Prospectus accounts.

To apply it, deploy the app-shell stack, then release the site's backend: the backend build reads `PAPYRUS_ENABLE_MCP`, the invoker ARN and the console origin from the branch environment, and the CMS runtime receives the same `PAPYRUS_*` variables from the build. A site without the block, or with `enabled: false`, is unchanged.

Tenant-scoped sites (`PAPYRUS_TENANT_ID` set in `cms.environment`) get a narrower tool list: the only Reference tools are `references_show` and `references_search` (offered when the backend declares that it serves one publication) and `references_decide` and `references_set-stars` (offered when `referenceSingleTenant` is also true; see [Reference decisions](#reference-decisions)); assignments, reviews, evidence and Concept tools are not offered, and `stories_request-publish` is not offered at all, because ReviewRequest has no tenant ownership key.

## Configuration

Set these site-specific values in the appropriate backend build and CMS runtime configuration:

- `PAPYRUS_CONSOLE_ORIGIN`: the exact HTTPS origin serving the CMS and `/api/mcp`, without a path or trailing slash. `PAPYRUS_SITE_ORIGIN` is the fallback when the console origin is not set. The origin is configured, never inferred from an incoming Host header.
- `PAPYRUS_SITE_ORIGIN`: the exact HTTPS public site origin. When reader steering is enabled, its host identifies the publication sent to reader actions. A missing or invalid public origin leaves reader tools unavailable. This origin can differ from the console origin.
- `PAPYRUS_MCP_INVOKER_ROLE_ARN`: the IAM role ARN of this site's CMS compute role. Only that role is granted permission to invoke the private grant and tools functions. The tools function can invoke the reader-actions function only when the reader-steering plugin and a public origin are configured.
- `PAPYRUS_MCP_OAUTH_CLIENTS`: a JSON object mapping registered public client IDs to arrays of exact redirect URIs, for example `{"client-id":["https://client.example/callback"]}`. Set it in the CMS runtime as well as any build environment that exports runtime variables. Unconfigured or invalid clients leave MCP unavailable. Client secrets and dynamic registration are not supported.
- `PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER`: the SSM SecureString parameter containing the existing Prospectus session sealing secret; the runtime must be able to read it. Never put the value in configuration files or a repository.
- Optional `PAPYRUS_MCP_APPS=true` exposes the Reference and Story App resources. It defaults to false; ordinary text and structured tool results remain available.
- Optional `PAPYRUS_MCP_ALLOWED_ORIGINS` is a comma-separated list of exact HTTPS browser origins, for example `https://client.example,https://another.example`. There are no browser origins by default; wildcards, paths and HTTP are rejected. Native clients without an Origin header do not need this list.
- Optional `PAPYRUS_TENANT_ID` scopes the user-pool client to the site's tenant. Reference read and search tools are hidden for tenant-scoped sites. `PAPYRUS_MCP_REFERENCE_SINGLE_TENANT=true` enables Reference decisions; see [Reference decisions](#reference-decisions) for what a tenant-scoped backend also needs. Leave it off otherwise.

The site backend provisions the conditional Story draft mutation and its transaction grant together with the tools function, so it enables `stories_save-draft` when that backend is released. A saved draft reports its editorial check separately; drafts containing images are refused until media carry-forward is atomic.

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

## Story tools

- `stories_search` finds Stories by the words in their title, headline, dek, subtitle, blurb, address and text, best first, from the site's [search document](search-document.md) (no table scan, no time budget). Every word must appear and each hit says whether it matched in the `title` fields or the `text`. By default star ratings and freshness count together (`sort`: `quality`, `recent` or `stars`); filters are `stage`, `status`, `type`, `section`, `minStars`, `since` (a date or a span such as `7d`), `includeArchived` (spiked and retired Stories are left out otherwise) and `language` (translations are left out unless a code such as `es-419`, or `all`, is given). `limit` is 1 to 100 and `nextToken` continues; the answer carries `total`, `asOf`, `filters` and `documentUpdatedAt`. `references_search` is the same for References (`status`, `section`, `minStars`, `minPrediction`, `since`; `sort` also takes `prediction`). `stories list` and `references list` are the same without words, reached only through the `papyrus` tool. The four need the site's search document: a site without it offers none of them, and one that has not built it answers `unavailable` with the rebuild instruction. The caller must be in the `editor` or `admin` group (read from the verified ID token).
- `stories_show` returns the card with its slug, section, address (`urlPath`, without the site's URL-style suffix), dek, subtitle, blurb, authors, publication time and front matter, and, where References are readable (not a backend shared between publications), the linked References and Concepts. `version` reads one saved version's text.
- `stories_versions` lists metadata only: who saved each version, when, why, its stage and rating. Read a version's text with `stories_show` and `version`.
- `stories_next` is brief: the stage, the next step and a state for every step. A step names the MCP tool that does it, or none when only a person or the Papyrus command line can; no command line or local file path is given. `verbose` adds each step's role and status.
- A failure carries a code and a message written for the agent: `not_found` (names the record), `invalid_argument` (names the field), `stale_revision`, `forbidden`. Text from libraries or the site API is never echoed; an unclassified rejection is `invalid_request` with a generic message.

The implementation is stateless Streamable HTTP: POST requests and notifications are supported; a server event stream and session resumption are not. The tool list is capability-based and is narrower than the full domain vocabulary. Staff capabilities include Story reads and versions, evidence and conditional stars; Reference reads and conditional decisions where configured; and ordinary review reads and answers. Conditional text-only Story draft saves are available only when the site has enabled the capability and its deployed mutation and transaction permissions are present. `stories_request-publish`, when available on a non-tenant backend, runs the existing publish validation and requests or reuses a human approval bound to the Story version and content. It returns pending or rejected when approval is needed; an ungated or approved Story receives a staff-console handoff, with approval reported when applicable. It never publishes. See [MCP publication requests](mcp-publish-requests.md). Reference stars are available only where Reference decisions are (see below). Direct publishing is not exposed; publish-gate decisions remain for a person, and publish requests are unavailable on tenant backends because ReviewRequest has no tenant ownership key. Reader capabilities are submit and comment when available. Discover the actual list for the signed-in identity. App cards are optional and clients without App support use the text and structured results. No production integration or live host interoperability test is implied by the seeded checks.

## Reference decisions

`references_decide` accepts or rejects the Reference shown on a card, and `references_set-stars` rates it 1 to 5 stars (a star on a pending Reference accepts it, as in the newsroom). Both are conditioned on the version and revision the card names, scoped, and guarded identically; the rating runs as `agentSetReferenceStars`, beside the Story agent stars. It runs as the signed-in editor's own session: the data API's `agentReviewReferenceCuration` is open to the same `editor` and `admin` groups as the other agent decisions (`agentSetItemStars` for Stories), the deployment's own switch (`referenceSingleTenant`) turns it on, and no secret, token or key goes through a card or the chat. The vote is recorded as an agent decision.

**Tenant-scoped backends.** Reference rows carry no tenant authorization, so a backend with `PAPYRUS_TENANT_ID` decides References only when it also declares that it serves one publication, with the declaration Reference intake already uses ([multi-tenancy](multi-tenancy.md)):

```json
"cms": {
  "environment": { "PAPYRUS_TENANT_ID": "<tenant>", "PAPYRUS_SINGLE_PUBLICATION_BACKEND": "true" },
  "mcp": { "enabled": true, "referenceSingleTenant": true }
}
```

With both, the site backend passes the switch and the declaration to the tools function, and the switch plus the declaration to the category-action function, which takes the tenant and the one-publication fact from the request's tenant context (`currentTenantContext().singlePublication`, built from the declaration by the shared tenant-context builder, true only on a dedicated stack that carries a tenant); the tools function then offers `references_show`, `references_search`, `references_decide` and `references_set-stars` (and no other Reference tool; a backend that declares one publication but has no switch offers only the two reads) and the function scopes each decision to the backend's tenant: a Reference stamped for another tenant is refused, the write is conditioned on the backend's tenant, and a row written before rows were stamped is the one publication's own. `references_show` and `references_search` return, for each Reference, `lineageId`, `id` (the `expectedCurrentVersionId` of the write tools), `updatedAt` (also `revision`: the `expectedRevision`), `starRating`, `curationStatus`, `sourceUri`, `title` and the Cyclotron's prediction (`predictedAcceptProbability`, `predictionDecidedAt`). `references_search` matches the phrase in any letter case in the title and the source address, reads pages until `limit` matches are found (an empty page does not end it), leaves out rows stamped for another tenant, and, like `stories_search`, returns `partial: true` with a `nextToken` when its 10-second budget runs out. Without the declaration the site backend stops the build (`MCP Reference decisions on a backend with PAPYRUS_TENANT_ID need PAPYRUS_SINGLE_PUBLICATION_BACKEND=true`) and the tools function offers no Reference tool. A shared stack is refused. Whoever adds a second publication to the backend removes both the declaration and the switch first.

**Lineage guard.** A Reference version is made by writing the next version's row (`<lineage>-v<n+1>`, current) and then marking the old row superseded, so for a moment the old row still reads current. The decision therefore commits as one DynamoDB transaction: the conditional update of the row the card showed (current, same lineage, same revision, the backend's tenant) together with a check that the next version's row does not exist. A creator that wrote the next version first makes the decision fail as `stale_revision`; the function's role may use only `UpdateItem` and `ConditionCheckItem` on the Reference table, and only inside `TransactWriteItems`. A creator that writes the next version after the decision leaves the old row superseded; the read-back after the write finds the decided row is no longer the lineage's one current version and reports `stale_revision`, so the agent re-reads and decides again from the new card. A function with no Reference table configured refuses the decision; there is no unguarded path. Code: `amplify/functions/category-action/reference-lineage-guard.ts`; tests: `scripts/test-reference-review-api.ts`.

## Unified tools (papyrus, papyrus_write)

With `"unifiedTools": true` the tools service lists two more tools beside the named ones. Both speak one command grammar, `<group> [<sub-noun>] <verb> [<id>] [--flag value]`: `papyrus` runs the commands that read and `papyrus_write` runs the commands that change something. The named tools and the CLI are unchanged, and with the flag off the tool list is exactly what it was.

Input, on both tools: `command` (one line, split with shell quoting rules but never run by a shell, at most 4000 characters) or `argv` (a list of words), never both; `body` for Markdown, which fills the command's text argument (`stories save-revision` takes it); and an optional `site`, equal to `--site`. With no `command` or `argv` the tool answers `help`.

Every answer is an envelope. Success is `{ok: true, result}`. Failure is `{ok: false, error: {code, message, usage}}` with `isError` set, where `usage` is the exact line to correct the call. Codes: `invalid_command`, `unknown_command`, `unknown_flag`, `missing_argument`, `invalid_argument`, `unknown_topic`, `unavailable`, `wrong_tool`, `unknown_site`, `invalid_request` and `forbidden`, plus the named tools' `not_found` and `stale_revision`.

- A command that reads, sent to `papyrus_write`, or the reverse, is refused with `wrong_tool` naming the right tool. `papyrus_write` is listed only if some write command is available.
- A command runs the same handler, with the same arguments, as its named tool, so a command is offered only where its named tool is: tenant gating and the story and Reference switches apply unchanged, and help hides what the site does not offer. A hidden command answers `unavailable`.
- `help`, `<group> --help` and `<group> <verb> --help` give three layers of help; `guide --list` and `guide <topic>` serve the workflow guides in `src/papyrus_content/data/guides`. Both work on either tool.
- `--site` may name the site's host (`PAPYRUS_SITE_HOST`) or its id (`PAPYRUS_SITE_ID`); the deployment sets both. Any other value is refused with `unknown_site`.
- A command's old name (`references decide`) is answered with a hint to the new one and is never run.
- Reader identities do not get these tools; they keep `reader_comment` and `reader_submit`.

The companion skill, [`src/papyrus_content/data/skills/papyrus/SKILL.md`](../src/papyrus_content/data/skills/papyrus/SKILL.md), tells an agent how to use them.

### Sites

`sites list` and `today` are words of the grammar on `papyrus`, and neither is a named tool: the commands are registered with `named_tool=False`, so they never appear in the tool list and `call_tool` refuses them by name. Both stay offered on every backend, including a tenant-scoped one.

- `sites list` answers from what the server already holds and reads nothing from the site. A server is bound to one site, so the list holds that one site: `id` (the tenant, else the site's host, else its site id), `name` (the publication name, else the host), `domain`, the caller's `role` (the highest of admin, editor, curator and member, read from the verified token's tenant claims or Cognito groups; it describes access and never grants it), and `default: true`. Another `--site` is `unknown_site`. A shared server, once it serves a grant per site, will list the grant's one site the same way; one connection across many sites is a later milestone.
- `today` runs the site's `todayOverview` with the caller's own token, so only editors and admins get it. `--day`, `--time-zone` and `--runs` are the arguments; the runs of each responsibility are left out unless `--runs` is given. The server answers `forbidden` for a caller who is not on staff and `unavailable` when Today cannot be read.

### References and knowledge

`references` and `knowledge` are words of the grammar on `papyrus` and `papyrus_write`, and none of the new commands is a named tool (`named_tool=False`). They run through the editor's own session, so every decision is recorded as that editor's, and every write is conditional on a revision the caller read.

- `references read-text`, `add`, `set-section`, `clear-rating`, `link-concept` and `unlink-concept`, with `references approve`, `reject` and `set-rating` that already existed. `references add <url> --title T --rationale W` registers the address and approves it at once (a source added by hand never waits in the pending queue); the answer says `source: manual`. An address already pending is approved, and one a person rejected stays rejected and says so. `clear-rating` and `set-rating` go through `agentSetReferenceStars`; `set-section` sends the revision to `setReferenceSection`, which refuses a stale one; `references reject --reason-code` is the standard reason (`agentReviewReferenceCuration` reads `reasonCode`).
- `knowledge proposals list|show|approve|reject` review Concepts, topic clusters and relations by `concept:<node key>`, `relation:<id>` and `cluster:<id>`. A write sends `expectedUpdatedAt` with the patch of the row that was read, and `applyKnowledgeReview` (which now also accepts the review of a topic-cluster `SteeringProposal`, and keeps a decision's `reason` on its actor) refuses it as `stale_revision` when the row moved. An agent's decision is recorded as `ai`. `knowledge concepts search|show|related|adopt`, `knowledge sections list|show|create` (a new section starts hidden) and `knowledge relations list` (a Concept is required over MCP) are the other commands.
- `knowledge concepts merge` moves rows the review mutation cannot, so it is a command-line operator command (`papyrus --auth iam knowledge concepts merge`) and is never offered here.
- On a tenant-scoped backend the knowledge commands and `references read-text` are withheld (knowledge rows carry no tenant key; `read-text` is offered when the backend declares one publication), and the Reference writes (`add`, `clear-rating`, `set-section`, `link-concept`, `unlink-concept`) follow the same switch as `references decide` (`referenceSingleTenant`).
- A `knowledge proposals list` of Concepts or clusters reads the whole table, as the old command did; `--import-run` narrows it to one run.

### Automation and distribution

`assignments`, `procedures`, `monitors`, `announcements` and `reviews` are words of the grammar too, and none of their new commands is a named tool (`named_tool=False`). Each runs one handler of `mcp_automation_commands.py`, or, for a command that runs a row of the operation table (`announcements`, and the agent controls under `procedures`), `run_operation`, which hands the row to the same `execute` the newsroom console reaches, so the gates are the console's. Run on the hosted tools, the caller is an agent: a command that only a person may run (`procedures wake`, `redirect`, `wake-overdue`, `pause`, `resume`, `undo-run`, and `announcements set-budget`, `update-settings`, `resume`, `retry`) answers `human_required` or `blocked` with the reason.

- `procedures list`, `show`, `list-runs`, `show-run` and `run` ask the site's own `automationOverview` and `runAutomation` with the caller's token. `procedures run` starts a run now and spends the site's AI budget, so it is a `papyrus_write` command. `procedures list-pauses` reads S3 through the signed-in identity pool, which the tools function does not hold, so this server does not offer it.
- `monitors list` (feeds, or `--section runs|router-runs|items|email-submissions|classifier-status`) and `monitors show` read what the console's Monitoring page reads. They have no command that turns a monitor on or off.
- `announcements list-scheduled` lists the Deliveries waiting for a time, soonest first, with their Stories and words, which the console does not show. `announcements preview` makes a model call and needs the site's origin, so it is not offered; `preview-delivery` shows a Delivery's words as the channel will show them.
- `assignments create <story> --kind research|reporting|handoff` creates the work on a Story; the direction goes in `body`. It is not offered on a tenant-scoped site, where an Assignment has no ownership key.
- `reviews list --kind flag|soft-review|hard-gate|publish-approval|handoff` narrows the list; `publish-approval` lists the requests that wait for a person and needs no subject, and `handoff` lists the Story's handoffs in place of reviews. `reviews answer` records a person as that person and an agent as `agent:<name>`.

The commands that only exist on a machine with AWS credentials (running a worker, the deploy's definition steps, the research and reporting runs) are operator commands of the CLI: they pass the words after them to the function they always ran, and are never offered on these tools.

## One command registry for the CLI and the MCP server

Every command is defined once in `src/papyrus_content/command_registry.py`. A command is named by its CLI route, `papyrus <group> <command>`, and the MCP tool carries the same name with an underscore between group and command (`stories next` is the tool `stories_next`). The CLI flag `--lineage-id` is the tool argument `lineageId`. The tool list, descriptions and input schemas are generated from the registry, and commands that have no native CLI implementation are run by the CLI through the same `StaffReads` handlers the MCP service calls. `command_registry_test.py` fails when the two surfaces drift apart. Reader commands (`reader_comment`, `reader_submit`) are MCP-only by design, and `references show` stays on the operator pod-backend transport; these three are the named exceptions in the test. A handler that serves both surfaces branches on the principal: the operator CLI principal (`is_operator`) gets wider filters and richer data, while an external MCP principal keeps its story-scoped, tenant-checked reach and is refused the operator-only options. The CLI only renders the handler's data as tab rows, or prints it as JSON. The test also fails for any new MCP tool table defined outside the registry; the few modules on its shrink-only list are not served by the hosted MCP.
