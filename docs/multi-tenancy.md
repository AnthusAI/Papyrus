# Multi-tenancy

Specifications: [the tenancy chapter](../features_backend/tenancy/README.md) lists the features that prove what this page describes, in reading order.

One backend can serve several publications. A tenant is one publication's account; its id is lowercase letters, digits and hyphens. Set it with `--tenant <id>` on a command, or `PAPYRUS_TENANT_ID` for the whole shell (a signed-in CLI otherwise uses the tenant its site publishes, below). A command with no tenant behaves exactly as a single-tenant backend always has and writes nothing tenant-shaped.

A signed-in editor does not set the tenant by hand: the site publishes its own tenant id in `/.well-known/papyrus-site.json` (its `PAPYRUS_TENANT_ID` build variable; the sign-in file `papyrus-cli.json` is strict and never carries it), and the CLI uses it for the signed-in site that owns the endpoint. The order is `--tenant`, then `PAPYRUS_TENANT_ID`, then the site's. This is scoping, not authorization: the backend still decides what the session may do. It applies to the signed-in lane, and to an operator on `PAPYRUS_GRAPHQL_AUTH=iam` who names the site (`papyrus --auth iam --site SITE ...`: naming the site chooses its identity too); an operator who names no site sets the tenant as before, and `content adopt-tenant-data`, which must read every row, ignores it. Details: [CLI login](cli-login.md#the-site-file-tenant-and-version).

The key helpers live in `papyrus_content.tenancy`; `PapyrusGraphQLAuthoringClient(tenant_id=...)` applies them at the client boundary so callers never build tenant keys themselves.

## Tenancy mode

A backend is either `dedicated` (one stack per site, the default and what every site is today) or `shared` (one stack serving several tenants). Set it in the site backend config: `tenancy: { mode: "shared" }`. A site with no `tenancy` setting synthesises exactly the template it always did: `dedicated` adds nothing to any function, and an unset `PAPYRUS_TENANCY_MODE` means dedicated.

On `shared`, `amplify/site-backend.ts` sets `PAPYRUS_TENANCY_MODE=shared` on every function. Code never reads the variable itself; it asks `papyrus_content.tenancy.is_shared_stack()` in Python or `isSharedStack()` in `lib/tenant-keys.ts`. `scripts/test-tenancy-mode.ts` fails if any other file names the variable. `rulesForTenancyMode` in `amplify/data/schema.ts` is the helper the shared stack will use to vary access rules by mode; nothing uses it yet. Tests: `npm run test:tenancy-mode`.

## Tenant context in functions

A function builds the tenant it acts for once, with `build_tenant_context(identity, explicit_tenant=None)` in `papyrus_content.tenant_context` or `buildTenantContext(identity, { explicitTenant })` in `amplify/functions/shared/tenant-context.ts`, from the AppSync event's `identity`. It returns `{tenantId, roles, mode, operator, singlePublication}`; `singlePublication` is true only on a dedicated stack that carries a tenant and declares `PAPYRUS_SINGLE_PUBLICATION_BACKEND=true` (exactly), and a handler reads it from the context, never from the environment. A signed-in caller's roles are the ones whose claim (`papyrus_tenant_admin`, `_editor`, `_curator`, `_member`) holds the tenant; claims naming two tenants are refused. An IAM caller (`operator` true) names its tenant explicitly. On a shared stack a call that cannot name exactly one tenant is refused before anything is read; on a dedicated stack the tenant is the fixed `PAPYRUS_TENANT_ID` (none when unset, as today) and a claim or explicit tenant that differs is refused. Every refusal is one typed error (`TenantContextRefusal`) with a `reason` code. The tenant never comes from the request body. Both builders read `features_backend/fixtures/tenant-context/vectors.json`. Five functions use it so far: `content-actions`, `category-action`, `assignment-action`, `newsroom-summary` and `editorial-checks` (PPY-7dc463). The rest are named on the pending list in `features_backend/fixtures/function-tenant-context/handlers.json`, each with the board sub-task that moves it; a function directory is on that list or in "moved", and `scripts/test-function-tenant-context.ts` fails otherwise.

A moved handler calls one builder for the event, `build_event_tenant_context(event)` (Python) or `buildEventTenantContext(event)` (TypeScript), and runs the call inside `acting_for(context)` or `actingFor(context, ...)`. Everything below reads the tenant from `current_tenant_context()` / `currentTenantContext()`, never from `PAPYRUS_TENANT_ID`. An IAM caller names its tenant as the `tenantId` argument, or for a function whose argument is one JSON `input`, as that input's `tenantId`; a signed-in caller's body is never read for it. A call that arrives with no AppSync event (a task the platform invokes, such as a projection task) builds its context with `build_invocation_tenant_context(task tenantId)`, and a task a function schedules carries the tenant of the call that scheduled it. Reads and writes go through the tenant client: `create_authoring_client(context.tenant_id)` in Python (on a shared stack a row of another tenant is "not found" for the models in both tenant lists, not only the five tenant models), and `tenantScopedClient(client, context)` in TypeScript (`amplify/functions/shared/tenant-scoped-client.ts`), which on a shared stack answers a `get` of another tenant's id with nothing, drops foreign rows from a list or index query, stamps `tenantId` on a create and refuses an update or delete of a row that is not the caller's. A record id that every tenant would share, such as the Newsroom summary snapshot, carries the tenant on a shared stack (`newsroomSummaryPayloadId`). On a dedicated stack nothing changes: the context is the fixed tenant and the clients are returned as they were. A lint test fails if a moved function reads the tenant from the environment. The adversarial case table has a second case per function ("an IAM call without a tenant is refused before any read"). Spec: `features_backend/tenancy/function-tenant-context.feature`. Tests: `npm run test:tenant-context`.

## The projection lease on a shared stack

A projection takes one lease at a time per site bucket ([site hosting](site-hosting.md#projection-lease-one-projection-at-a-time)). The key follows the tenancy mode, not merely whether a tenant id is set: a dedicated stack keeps the bucket name (live sites that already run with a tenant id keep their key), and a shared stack uses `<bucket>#<tenant>`, so two tenants project at once. A shared-stack projection that names no tenant is refused with `ProjectionTenantRequired`; no key is guessed. The lock table schema is unchanged. Spec: `features_backend/tenancy/tenant-fair-projection.feature`.

## The search document on a shared stack

The search document (`stories search`, `references search`; [search document](search-document.md#one-document-per-tenant-on-a-shared-stack)) is a derived copy of rows,
so it keeps the rows' boundary: a dedicated stack keeps its one document at `search/v1/` (its keys never change, whatever its tenant id), and a shared stack keeps one per
tenant at `search/v1/<tenant>/`, never one document filtered at read time. `search_document.document_prefix` makes the key, and a shared-stack key with no tenant raises.
The stream consumer writes each record to its own tenant's document (a Story by `tenantId`, a Reference by the tenant its corpus-prefixed feed key names) and skips, with
a log line, a record that names no single tenant. The hosted tools read the document of the session's tenant claim, and `system search-document rebuild` takes
`--tenant` on a shared stack and refuses without one. A shared stack's first rows arrive after its stream is wired, so there is no backfill: the stream's first write to a
tenant's document marks it built. Spec: `features_backend/search/tenant-search-document.feature`.

## What the tenant models carry

Item, PublishedItem, MediaAsset, PublishedMediaAsset and NewsroomSection rows get a `tenantId`. The index values that would be global (`typeStatus`, `sectionStatus`, slug lookups) are prefixed with `<tenant>#`, media rows are listed, read, updated and deleted by their own tenant only (see [story pictures](#story-pictures-and-the-one-key-rule) for the key), and a tenant client lists, reads, updates and deletes only its own rows.

The generated [tenant key inventory](tenant-key-inventory.md) lists every model's indexes, whether each partition value is tenant-prefixed, corpus-prefixed, a record id or global, and which tables have no index that can list one tenant's rows; CI fails when it is stale or a new index is unclassified.

## Listing one tenant's rows

Export, deletion and usage need every row one tenant owns without reading a whole table (PPY-1ce06f). Every table that carries `tenantId` has a way to do it:

- An index whose partition is a status, a kind or a constant lists a tenant once that value carries the tenant prefix (the key-prefix step of the plan).
- References, and the other rows with a required `corpusId`, are listed corpus by corpus: a tenant's corpora are its own KnowledgeCorpus rows, and corpus ids are unique to a tenant. Reference gets no index of its own for this.
- The 30 tables where no index reaches every row have one sparse index partitioned on `tenantId` and sorted by `id`, named `list<Models>ByTenant` (for example `listReaderVotesByTenant`). Item and PublishedItem are among them: their tenant-prefixed indexes sort on `publishedAt` and so leave unpublished rows out, and `headStageKey` is on head rows only.

`PapyrusGraphQLAuthoringClient.list_tenant_rows(model, fields)` reads a tenant's rows of one of those tables through its `tenantId` index: one Query, followed page by page, never a Scan. The index query fields are declared once in `papyrus_content.tenancy.TENANT_LISTING_QUERIES`, and a test checks that map against the schemas. A sparse index holds only rows that carry a `tenantId`, so a tenant's list is complete only after the tenantId backfill (PPY-8f9462) has stamped every row ([below](#stamping-tenantid-on-rows-written-without-one)).

The 30 indexes ship in one release, one per table (the GSI ledger, `features_backend/platform/gsi-ledger.feature`, refuses a second new index on a table, and reads every plugin's and function's schema as well as the core one). A dedicated site creates them on its existing tables when it takes that release. Spec: `features_backend/tenancy/tenant-listing-index.feature`.

## Stamping tenantId on rows written without one

A client that has a tenant stamps `tenantId` on every create and update of a tenant-owned model, always: there is no setting a deploy must turn on first (the `PAPYRUS_TENANT_FIELD` flag that used to gate it was set by no deploy, so on a live site no Python write stamped anything, and the sparse `tenantId` indexes held none of those rows: `agents apply` found the `rate` automation of Machines on Machines "missing" and Today listed no automations). A site gains the field with its deploy; a writer is never told about it. Spec: `features_backend/tenancy/tenant-field-everywhere.feature`, `features_backend/tenancy/automation-tenant-id.feature`.

Rows written before that carry none. `papyrus system content backfill-tenant-id --tenant <id> [--models A,B] [--apply] [--json]` stamps them once (PPY-8f9462):

- It is a dry run unless `--apply`, and it refuses to run without `--tenant` or with `PAPYRUS_TENANT_ID` set, because it reads every row (as `content adopt-tenant-data` does, which covers the five models that also carry tenant-prefixed keys).
- It reads `id`, `tenantId` and `updatedAt` of every row of each model it covers (and the other fields of any composite index sort key that holds `updatedAt`: Assignment's `status`), in one named sweep, and changes `tenantId` and nothing else. The site's update resolver gives a write the time of the write unless the write names `updatedAt`, and refuses a write that sets one part of a composite sort key without the others, so each write sends the row's own `updatedAt` and those partners back as they were: no other field, timestamp or index position changes (PPY-b1edf1). Only a model that declares `updatedAt` in the data schema accepts it in an update, so every model the backfill and the adoption write declares it (ProcedureRun, KnowledgeImportRun, AssignmentEvent, ReferenceAttachment, PublishedItem and the rest gained the declaration in PPY-b1edf1); `tenant_field_backfill_test.py` fails for one that does not. The map of composite partners is held against every data schema by `tenant_field_backfill_test.py`. A row that already names the tenant is left; a row that names another tenant is never touched and is listed.
- It covers the tenant-owned models the authoring client can list and update. The others (the reader models and the editorial check records, written by the backend's own functions, which this client cannot list) are named in its report as not reached, so the gap is never silent; they need their own backfill. `--models Automation` stamps one model alone, which is all `agents apply` needs.
- A second run writes nothing, so its dry run is the check that every row has the tenant.

Run it per site, dry run first, after the release that carries it and before `agents apply` runs on a site whose automations were written earlier.

## Tenant, membership and domain records

Six models hold the tenants themselves: three for the tenants (PPY-31c45c), one for each person's selected site (PPY-0bb0fd, `TenantSelection`, below) and two for each tenant's site documents (PPY-c020ce). They are new tables, each created with all its indexes in one deploy, and they sit in the optional model group `tenancy` (`OPTIONAL_MODEL_GROUPS`), so a dedicated site can leave them out of a first deploy with `excludeModelGroups: ["tenancy"]`. Nothing reads or writes them yet.

| Model | Id | Fields | Indexes |
| --- | --- | --- | --- |
| `Tenant` | the site id (`validate_tenant_id`) | `accountId` (the Prospectus Account), `displayName`, `state` (`active`, `past_due`, `suspended`, `deleted_pending`, `deleted`), `stateKey` (`state#<state>`), `plan`, `entitlements`, `createdAt`, `stateChangedAt` | `accountId`, `stateKey` |
| `TenantMembership` | `<tenant>#<userSub>` | `tenantId`, `userSub`, `userProfileId` (the stable person key; one person can have two subs), `role` (`admin`, `editor`, `curator`, `member`), `status`, `grantedBy`, `grantedAt` | `userSub` (the token Lambda), `tenantId` |
| `TenantSelection` | the person's Cognito sub | `selectedTenantId`, `selectedAt` | none (read by id) |
| `TenantDomain` | the lowercase hostname | `tenantId`, `kind` (`subdomain`, `custom`), `status` (`pending_dns`, `pending_certificate`, `active`, `failed`, `removed`), `verification`, `certificateRef` | `tenantId` |
| `SiteDocument` | `<tenant>#<kind>` (`kind`: `site`, `brand`, `nav`, `agents`) | `tenantId`, `kind`, `currentVersion`, `s3Key`, `sha256`, `schemaVersion`, `updatedBy`, `updatedAt` | none |
| `SiteDocumentVersion` | `<tenant>#<kind>#<version>` | `tenantId`, `documentId`, `version`, `s3Key`, `sha256`, `createdBy`, `createdAt`, `note` | `documentId` sorted by `version` |

Site documents (PPY-c020ce): these rows are the catalogue only; the document itself is a JSON object in S3 at `tenants/<tenant>/site/<kind>/<version>.json`, never text in DynamoDB. `papyrus_content.site_store` holds the key shapes and the save: it writes the version object first, then the `SiteDocumentVersion` row, then moves `SiteDocument.currentVersion` with a conditional update on the version the save started from, so a save that stops half way is never live (an object or version row left behind is harmless, and the next save numbers after the highest version row). Restoring version N is a new save that carries N's content; history is not rewritten. Only the agent policy calls the store so far (`papyrus_content.agent_policy`, PPY-51ea61: kind `agents`, admin-only changes, each with a reason; see `docs/design/always-on-agents-architecture.md` section 5.2); the site store and the projection will follow, and no storage rule covers `tenants/<tenant>/site/` yet.

Because a domain's id is its hostname, a hostname can belong to one tenant only: a second create fails on the key. `papyrus_content.tenant_records` holds the key shapes and the two lookups callers must share (`list_memberships_for_user` is one query on the `userSub` index, never a scan; `claim_domain` refuses a hostname already held).

Access: the `admin` group (the platform operator) has full access, except to the two site document models, which it may only read (PPY-1ea28b: the agent policy is one of their kinds, an agent in a person's session holds that person's token, and the data API's rules cannot tell one kind of row from another, so the agent-policy function's role writes the policy and the deploy's role writes the listener index); a tenant's admin may read its own rows through the `papyrus_tenant_admin` claim (`ownerDefinedIn("id")` on Tenant, `ownerDefinedIn("tenantId")` on the others, including the two site document models; `SiteDocumentVersion` carries `tenantId` for this reason). The claim is issued by the token trigger below, but no rule outside these read rules reads it yet. The claim rule is read-only, so it needs no field lock on `tenantId`. Tenant-admin writes to site documents wait for the claim to be issued; until then the IAM roles that save them (the agent-policy function, the deploy) write them, and the operator group does not. The tenant-claims and provisioning functions use IAM grants, which their own tasks add. The `userSub` index partition is a person, not a tenant: only the token Lambda (IAM) queries it.

## Session claims: one tenant per signed-in session

Shipped dark (PPY-0bb0fd): the claims are in the tokens and no authorization rule reads them yet (that is PPY-06ae68). A signed-in session acts for exactly one tenant (one site). Cognito's pre-token-generation trigger, `amplify/functions/tenant-claims`, adds one claim for each role the person holds on that tenant, `papyrus_tenant_admin`, `papyrus_tenant_editor`, `papyrus_tenant_curator` or `papyrus_tenant_member`, each holding the tenant id, to both the access token and the ID token. It never touches the Cognito groups, which stay as they are. `buildTenantContext` reads these claims.

- **Shared stack.** The tenant is the person's stored selection: a `TenantSelection` row whose id is their Cognito sub and whose `selectedTenantId` is the site. The Google sign-in flow gives the trigger no way to carry the chosen site (spike PPY-f4d892), so the choice is written first and the trigger reads it. The trigger then does one GetItem on `TenantMembership` (`<tenant>#<sub>`). An `active` membership with a known role gives that role's claim; anything else (no selection, a selection that is not a tenant id, no row, a row that is not `active`, a row whose tenant or sub differs from its key) gives no tenant claim. Cognito groups give nothing on a shared stack. A person writes only their own selection (the owner is the id itself), and a selection without a membership grants nothing.
- **Dedicated stack.** The stack's fixed tenant (`PAPYRUS_TENANT_ID`) is the tenant, whatever was selected: one claim for each of `admin`, `editor` and `curator` that the person's Cognito groups hold, plus the role of an active membership of that tenant when the tenancy models are deployed. A dedicated stack with no tenant emits no claims.
- **Only local reads.** The trigger reads those two rows through the stack's own data API with its IAM role and never calls Prospectus, so sign-in never waits on anyone. The schema grants it `query` only (`functionGrants`). The mode comes from `isSharedStack`, never the variable. A failed read fails the token request rather than guessing.
- **Event version 2 and the Cognito plan.** Access-token claims need the trigger at event version 2, which Amplify's `triggers.preTokenGeneration` does not select (it wires version 1, ID token only), so `amplify/auth/tenant-session-claims.ts` moves the trigger to `PreTokenGenerationConfig` at `V2_0` and removes the version 1 entry. Version 2 needs the pool on the Cognito Essentials feature plan, so the same function sets `UserPoolTier: ESSENTIALS`. That is a plan and per-user price change on every site that deploys this release; check the Cognito pricing page before deploying it to a site with many users.
- **The first deploy.** A bootstrap deploy leaves the `tenancy` group out (`PAPYRUS_BOOTSTRAP_STAGE=1`), so `TenantMembership` and `TenantSelection` do not exist yet. The trigger is still wired (sign-in needs a trigger that exists); the site backend tells it the models are deployed (`PAPYRUS_TENANT_RECORDS_DEPLOYED=true`) only when they are, and without that it reads nothing and emits only a dedicated stack's group claims.
- **Switching site** writes the person's `TenantSelection` (`papyrus_content.tenant_records.tenant_selection_record` builds the row) and then asks Cognito for new tokens, because claims are fixed when a token is issued. The newsroom site switcher and the CLI's site choice are not built yet; they are the follow-up to this change.
- **Removal.** Claims are fixed when a token is issued, so a removed member's access token keeps its claims until it expires (up to one hour). Every refresh runs the trigger again and drops the claim once the membership is gone, so the lag is bounded by that hour. To end it sooner, removing a member must do three things: mark their `TenantMembership` row `revoked` (or delete it), delete their `TenantSelection` row when it names that site, and call Cognito `AdminUserGlobalSignOut` for their user, which revokes their refresh tokens so the session cannot mint a new token at all. No removal path exists in code yet (the Prospectus membership-removed consumer is a later task), so nothing here calls it; whoever builds that consumer must include the sign-out.
- **Tests.** `npm run test:tenant-claims` (unit tests of the claim builder and handler with stubbed version 2 events, Behave `features_backend/tenancy/tenant-session-claims.feature`). There is no sandbox account (decision D9), so nothing here has run against a real pool; the live proof is PPY-d4fe2a on the staging stack.

## NewsroomSection ids

A Section row's primary `id` used to be the bare Section key (`mission`), so two tenants with the same key collided on one row. With a tenant the **stored** id is `<tenant>#<section key>` (for example `alpha#mission`). `#` is the separator already used in index keys; a Section row id is never used inside an index key (Assignments and References carry the bare key in their own `section` fields), so it is safe here.

The scoping happens in the client and callers keep working with bare keys:

- `get_record`, `get_records_by_id`, `upsert`, `update_record`, `create_record` and `delete_record` take the bare key and scope it.
- `list_records` and `get_record` return the row with `id` set to the bare key and the stored id in `storedId`, so `Reference.section`, `Assignment.sectionId` and edition planning see `mission`, not `alpha#mission`.
- `storedId` is dropped when a row is written back.
- Without a tenant, ids are untouched.

Copying a single-tenant backend with `--stamp-tenant` scopes the copied Section ids the same way.

## Markus import

`content import-markus --tenant <id>` builds a tenant client and makes everything it writes the tenant's own:

- Item ids become `<tenant>.item-<section>-<slug>` (`.` cannot appear in a tenant id, so the form is unambiguous and URL safe), and media row ids follow from them, so two tenants importing the same slug never share a row.
- Slugs are stamped into `tenantSlug`, and the slug and media lookups the importer uses are the tenant's.
- Uploaded image objects go under `media/<tenant>/...` in the bucket. (This is the one writer that still does; see [story pictures](#story-pictures-and-the-one-key-rule). A site that makes renditions from these objects needs the repair below.)
- "Not in source" and edited-in-the-CMS checks only see the tenant's rows.

`newsroom import-sections --tenant <id>` seeds a tenant's Sections from the Section yml.

## Site cyclotron

`references decide-site-sections` and `references prove-site-sections` take `--tenant <id>`. With a tenant the Section list is that tenant's NewsroomSection rows (the yml seed stays the source without a tenant), and the cyclotron is the tenant's own: id `<cyclotronId>-<tenant>`, local store `<localPath>-<tenant>`, S3 prefix `<s3Prefix>-<tenant>`, and so the `cyclotron.site` Assignment, the `site_decision_is` classifier keys and the usage and agreement records are all tenant-scoped. The steering config (decision model, optimizer, review program, `approvedProofPath`) stays shared. See [cyclotron-priming.md](cyclotron-priming.md).

## Story pictures and the one-key rule

A story picture has one address, its `srcPath` (`assets/<slug>/<file>`). The saved text says it, the `MediaAsset` row records it, and the site's renditions are made and looked up under it. Its object is therefore always `media/<srcPath>`, for every tenant: the newsroom editor writes it, `stories save-revision-from-files --images` writes it, `images apply` writes it (from the site's image function, which holds the one `PutObject` on `media/assets/*`: the person's own credentials never write the media bucket for it and the hosted tools function holds no storage write at all), the renditions function (which takes the source from the key by dropping `media/`) reads it, and the projector asks for the renditions of that source. `papyrus_content.renditions.media_key_for_source` is the single function that makes the key.

Why there is no tenant folder in the key: the folder was added so that two tenants importing files of the same relative name (`import-markus`, `copy-backend --stamp-tenant`) could not overwrite each other in a shared bucket, and it was never an access boundary. The storage rules (`amplify/storage/resource.ts`) give the `editor` and `admin` groups read and write on all of `media/*` and guests read, and nothing in them mentions a tenant; the identity pool cannot tell one tenant's folder from another's. What keeps tenants apart is the row (`tenantId` and the tenant-scoped indexes, enforced by the tenant client) and, in the standard site, the backend itself: one backend, one site bucket and one renditions function per site, so there is one `srcPath` namespace per bucket. The renditions are read by `srcPath` alone, so a folder in the key cannot be reflected in the renditions without a second mapping. The `srcPath` of a saved story picture already carries the story's slug, which is unique within a tenant, so two tenants in one bucket collide only if they have the same slug and file name. That residual risk exists only for a backend that serves several publications from one bucket, which the standard site does not; this rule removes no access protection (there was none by key) and no row isolation.

Before this rule `stories save-revision-from-files --images` stored tenant pictures at `media/<tenant>/assets/...` (PPY-a96347). Their renditions were made under the tenant folder, the projector looked for none, and a publish failed with missing renditions; the command the error suggested pointed at an object that did not exist. Existing objects are not moved by a deploy. `papyrus stories repair-image-paths --story <lineage> [--write]` copies a story's pictures to `media/<srcPath>` inside the bucket (no new upload) and points its rows at them; see [story-reporting.md](story-reporting.md#saving-a-draft-with-its-pictures). `papyrus system pages create-renditions --source <srcPath>` signed in asks the site's image function to make renditions again, and names the old tenant key if that is where the object is.

The write path used to undo that rule for the rows: the tenant stamp rewrote every `MediaAsset` and `PublishedMediaAsset` `storagePath` to `media/<tenant>/<srcPath>` while the object sat at `media/<srcPath>`, so the console preview signed a key with no object (PPY-5978b4). The stamp no longer touches `storagePath`. `stories repair-image-paths` also re-points rows (media and published media) whose object is already at `media/<srcPath>`, copying and deleting nothing; the dry run lists each row.

`content import-markus --tenant` and `content copy-backend --stamp-tenant` still place objects under `media/<tenant>/...` and keep their `storagePath` rows to match; a site that makes renditions from those objects needs the same repair per story (the command works from the rows, not from how they were saved).

## Adopting data written before tenant scoping

Rows written before tenants existed carry no `tenantId`, and Section rows sit under bare ids. A tenant client cannot see or write them, so they must be adopted once into the tenant that owns them (for the production publication, `p-apyr-us`).

`content adopt-tenant-data --tenant <id> [--models A,B] [--apply] [--json]` does it. It is a dry run unless `--apply` is given, and it refuses to run when `--tenant` is missing or `PAPYRUS_TENANT_ID` is set, because it must read every row. `--models` adopts only those of the five models; a backend that holds other rows meant to stay without a tenant adopts just what it needs.

A Story version's MediaAsset rows take the version's own tenant when they are written, even from a client with no tenant scope (the new version copies its tenant from the one it follows; PPY-716252). Before that fix such a client wrote picture rows with no tenant on a tenant's Story, and the story history, which reads only a version's own tenant's rows, showed the picture as "Historical picture unavailable." Those rows are adopted with `--models MediaAsset`, dry run first.

Run it from an operator machine that has AWS credentials for the backend (a person, not CI), dry run first:

    papyrus system content adopt-tenant-data --tenant p-apyr-us

The dry run prints, for Section, Item, PublishedItem, MediaAsset and PublishedMediaAsset, how many rows it would adopt, re-id, find already adopted, leave because they belong to another tenant, or leave because of a conflict, with a few sample ids. Read the other-tenant and conflict lines before applying; those rows are never written. Then run the same command with `--apply`. Running it again changes nothing.

What it does:

- Stamps `tenantId` and the tenant-prefixed `typeStatus`, `sectionStatus` and `tenantSlug` on Item, PublishedItem, MediaAsset and PublishedMediaAsset rows that have none. Each write sends the row's own `updatedAt` back, so adopting does not make every Story look freshly edited (PPY-b1edf1; the resolver otherwise gives a write the time of the write).
- For each bare NewsroomSection row, whether or not it had a `tenantId`, creates `<tenant>#<key>` with the same fields and then deletes the bare row.

What it will not do:

- It does not change Item, PublishedItem or media record ids, since other records reference them.
- It does not change any `storagePath` and moves no S3 objects. Adopted media keep their old paths until a `content import-markus --tenant` run re-uploads them under `media/<tenant>/`.
- It does not touch rows that belong to a different tenant, and it leaves a bare Section alone when `<tenant>#<key>` already exists (a conflict to settle by hand).
- It does not rebuild the reader; trigger a rebuild afterwards if needed.

`content import-markus --tenant <id>` also adopts on its own: when `<tenant>.item-<section>-<slug>` is absent but the legacy `item-<section>-<slug>` exists and either belongs to the tenant or has no tenantId and the same slug, the import reuses the legacy id (media ids follow from it) and stamps that item, its media and its published rows as the tenant's, so no duplicate item or slug collision appears.


## Machines on Machines and other backends copied with a tenant

A backend copied from a tenant site keeps the tenant on its sections and stories, and the editorial check refuses a record whose tenant is not the client's. Two settings make the backend consistent with its data: the router publication's `tenantId` (see [monitoring in the cloud](monitoring-cloud.md)) and, for the backend's own Lambdas (create a story from a Reference, edit a story, the assignment and category actions, and the editorial-checks function, which refuses an editorial context whose tenant differs from its own), the build variable `PAPYRUS_TENANT_ID` on the site, which `amplify/site-backend.ts` passes to those Lambdas and to the automation-view function (Today, the Automation page, Run now, Wake now and acknowledging a run; `amplify/functions/automation-view/wire.ts`), which lists the site's agents through the Automation `tenantId` index and so needs the tenant, and to the image function (`amplify/functions/image-service/wire.ts`: applying a picture, a picture from a web address, the visual style and guideline documents), which finds a Story or candidate by slug through the tenant's own slug index. Rows that carry no tenant (for example the doctrine Items) are invisible to a tenant client until `content adopt-tenant-data --tenant <id>` has adopted them (dry run first).

### Single-publication backends

The wiki commands (`knowledge wiki sync`, `knowledge wiki publish`) and the cloud knowledge run write under the publication's tenant like every other command. The cloud run takes it from `PAPYRUS_TENANT_ID` in the site's `knowledgeRun` `environment` (`infra/site.json`). A command with no tenant refuses to write when the backend's Items already belong to a tenant (rows written without the stamp are invisible to the tenant's renders), and names the tenant to pass.

Some rows carry no tenant key: References and their knowledge keys, Concepts and the links between them, Assignments, ReviewRequests and evidence. On a backend that carries a tenant, nothing can tell whose they are, so by default every command that reads or writes them is refused there: Reference intake, the Reference, knowledge, assignment and review commands, Story links to Concepts and References, and `stories request-publish` (the hosted MCP tools and the CLI alike; `src/papyrus_content/hosted_commands.py` decides it in one place).

**The declaration.** A **dedicated** backend copied from a tenant site that holds exactly one publication does not share those rows with anyone: they are that publication's own. It declares so, and the commands above are then offered (`assignments create` excepted, which stays withheld on every tenant backend). add `"PAPYRUS_SINGLE_PUBLICATION_BACKEND": "true"` to `cms.environment` in the site's `infra/site.json`. `amplify/site-backend.ts` passes it on only when `PAPYRUS_TENANT_ID` is also set and the value is exactly `true`; functions read it as `singlePublication` from the tenant context, never from the environment. A shared stack never honours it. The site also publishes the declaration in its public site file (`/.well-known/papyrus-site.json`, `single_publication`, only beside a tenant and never on a shared stack), and the signed-in `papyrus` CLI reads it from there, so the Reference commands work from the CLI on such a backend; it is never a flag or the caller's environment, and a kept older copy of the file is refreshed once. A token that carries a tenant is refused regardless. **If a second publication is ever added to that backend, remove the declaration first** (in the same change), or the second publication's editors could write into the first one's corpus. Details: [user-session intake](reference-intake/user-session-intake.md#publication-and-actor-boundary).


## Knowledge keys and the tenancy mode

The knowledge models (References, corpora, categories, concepts and relations) build their tenant-dependent keys in one place per language, `src/papyrus_content/tenant_knowledge_keys.py` and `lib/tenant-knowledge-keys.ts`. Writers and readers both call it; no caller builds one of these keys by hand. The vectors both implementations pass are in `scripts/fixtures/reference-feed-key-vectors.json` (`tenant` cases); spec `features_backend/tenancy/tenant-knowledge-keys.feature`.

- **Dedicated stack** (the default): every key stays exactly as it is, even when the stack has a fixed `PAPYRUS_TENANT_ID` (several live sites do).
- **Shared stack** (`PAPYRUS_TENANCY_MODE=shared`): a global feed key gets the tenant in front (`alpha#references`, `alpha#references#reviewed`, `alpha#semanticNodes`, `alpha#semanticRelations`, `alpha#reference-links`), a corpus id is `<tenant>.<corpus id>` (`alpha.knowledge-corpus-demo`), and a concept's lineage id is `<tenant>.semantic-node-<key>`. Every key that starts with a corpus id (`feedStateKey`, `starFeedKey`, `mediumFeedKey`, `contentNeededKey`, `publicFeedKey`, `curationStatusKey`, the corpus indexes) belongs to one tenant from there with no change. A key built with no tenant raises an error; there is no default tenant and no fallback to the unprefixed key. The tenant is the call's tenant context, else `PAPYRUS_TENANT_ID` or the signed-in site's tenant (the CLI).
- There is no dual read and no backfill: the shared stack has no rows yet and dedicated stacks do not change.
- Not prefixed: values that are also read as an enum or shown as a name (`status`, `versionState`, `curationStatus`, `role`, `scope`, the relation and steering domains, `nodeKey`, `normalizedKeyword`, `relationTypeKey`). Prefixing the stored value would break every comparison with it; a shared stack lists those partitions through the tenant listing index (PPY-1ce06f) or needs a separate key attribute, which is a separate decision.
