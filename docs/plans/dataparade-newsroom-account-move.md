# The DataParade newsroom moves to DataParade's main AWS account

Status: plan, not started. Nothing in this document has been run against an AWS account. Decided by Ryan on 2026-11-30. Epic: see the board (title "DataParade newsroom moves to DataParade's main AWS account").

Placeholders used below, because no account id, app id, pool id or distribution id goes in Git: `<ANTHUS_ACCOUNT>` is the account the newsroom runs in today (profile `papyrus-production`), `<DP_ACCOUNT>` is DataParade's main account (profile `dataparade-prod`, SSO session `dataparade`), `<OLD_APP>` is today's Amplify app (`dataparade-cms`), `<NEW_APP>` is the app that replaces it.

## Where this plan lives, and why

This document lives in Papyrus (`docs/plans/`) because most of the work is Papyrus work: four capability gaps are filed as Papyrus stories, the board is Papyrus's, and the plan is read by three repositories (Papyrus, `AnthusAI/DataParade-newsroom`, `DataParade-io/dataparade`). The site repository changes are small and are listed per milestone; once the move is done the site repository's `infra/README.md` and `AGENTS.md` take over as the living description (a task on the board).

## What exists today (read 2026-11-30)

Read from the repositories and, read-only, from the Anthus account. Counts from DynamoDB `ItemCount` are approximate (refreshed about every six hours).

| Thing | State |
| --- | --- |
| Site repo | `AnthusAI/DataParade-newsroom`, private, `main` at Papyrus 5.92.0 (last deploy 2026-11-07). No GitHub workflows. The local checkout was stale; everything here is from `origin/main`. |
| Amplify app `<OLD_APP>` | Repository connected (clone method TOKEN). App-level auto-build off, but **the `main` branch has auto-build ON**. `amplify.yml` has no owning-app guard. Branch variables hold the Anthus account's SES identity, the Prospectus accounts API endpoint, `PAPYRUS_SITE_ORIGIN=https://dataparade.anth.us`, the Cognito prefix `papyrus-dataparade-cms`. |
| Edge | Stack `papyrus-edge-dataparade` (hand-applied change sets, template `infra/edge/dataparade.yaml`): host `dataparade.anth.us`, default behaviour on the site bucket, `/newsroom*`, `/_next/*`, `/api/*` to the Amplify app. |
| dataparade.io | Served by the landing CloudFront (stack `dataparade-domain-edge-sam`, in DataParade's account, Route 53 zone with AWS name servers). Its `/articles`, `/articles/*`, `/posts`, `/posts/*` behaviours forward to the origin named by the stack parameter `ArticlesOriginDomainName` (default `dataparade.anth.us`), caching disabled, viewer Host not forwarded, Accept forwarded. The CloudFront is changed by hand by reviewed change set (the landing repo's `AGENTS.md`: its deploy roles have no CloudFront rights). |
| Data | About 32 Item rows (every saved version is an Item row: `lineageId`, `versionNumber`; 7 PublishedItem rows), 1,320 Reference rows (Ryan's brief says 181 imported References: the difference must be explained in M0), about 3,800 ReferenceAttachment and 3,800 SemanticRelation rows, 2,567 ModelAttachment, 1,146 KnowledgeImportRun, 112 Message, 30 EditorialPolicy, 20 MediaAsset, 16 EditorialCheckRun, 5 ReviewRequest, 2 NewsroomSection (the mission and policy doctrine), 1 KnowledgeCorpus, 1 EditorialCheckSettings. Point-in-time recovery is enabled on the tables. |
| Files | Media bucket: about 2,600 objects, 25 MB, prefixes `media/` and `newsroom/`. Site bucket: 279 objects, 30 MB, written by the projection (regenerated, never copied). |
| Users | One Cognito user (Google sign-in). `admin` 1 member, `editor` 1, `curator` 0. |
| Mail | Managed SES identity `mail.dataparade.anth.us` (Anthus account), sends review requests and notifications. Inbound email off. |
| Features off | console responder, inbound email, Slack, storage backups, plugins, procedures, automations. |
| Outside the stack | HN monitoring router (`papyrus-monitoring`, Anthus account) holds Data Parade's AppSync endpoint and grant; its Cyclotron classifier is pending, so no items flow yet (board PPY-cad5f6, blocked). The local pod `DataParade-io/knowledge-base` (Kanbus `DPKB`) was imported into this newsroom once. |

## Constraints this plan obeys

No hand-made cloud resources (everything from a pipeline or IaC; the person-only steps are listed at the end). No new AWS accounts. No account ids, resource ids or emails in Git or on the board. No workarounds or fallbacks: a missing Papyrus capability becomes a Papyrus story with Gherkin. Papyrus CLI before the raw AWS CLI. Agents read AWS and never change it. Deploy the current Papyrus release, not 5.92.

## 1. Target architecture in `<DP_ACCOUNT>` (us-east-1)

```
readers -> dataparade.io (landing CloudFront, unchanged) --/articles*, /posts*--> articles origin host
                                                                                  (new Papyrus-made CloudFront + site bucket)
editors -> newsroom host (Amplify app custom domain) -> Cognito (Google) -> AppSync/DynamoDB/S3/Lambdas
```

- **One deployment, as Humorus does it.** The site backend (`backend.publication` with `distribution.create`) makes the public CloudFront and the site bucket and writes the certificate and alias record in the zone. The newsroom console is the Amplify app on its own host. This replaces today's hand-applied `papyrus-edge-dataparade`, which served both on one host. Because `dataparade.io` stays on the landing CloudFront, the apex-alias move that cost Humorus about 16 minutes does not occur here.
- **Hosts** (names are a proposal, Ryan decides): console `newsroom.dataparade.io` (`cms.domainName` `dataparade.io`, `cms.domainPrefix` `newsroom`); articles origin `articles.dataparade.io` (the CloudFront alias). `articles.dataparade.io` is a public host that serves the same pages with `https://dataparade.io` canonicals, as `dataparade.anth.us` does today; its `/` redirects to `/articles/`.
- **The cutover is one parameter.** The landing CloudFront's `ArticlesOriginDomainName` changes from `dataparade.anth.us` to the new articles host. No DNS record of dataparade.io changes, caching on those behaviours is already disabled, and the old origin stays up for rollback.
- **Account stacks by the account pipeline** (epic PPY-9bd776, `docs/account-pipeline.md`), prefix `dataparade-news`, config in the site repo's `infra/stacks.json`: baseline `dataparade-news-github-deploy` (GitHub OIDC provider unless the landing repo's roles stack already made it, then `CreateOidcProvider=false`; five roles trusted only for `main`), budget (alert address in an SSM parameter, never Git), a CloudTrail trail only if the account has no organisation trail, and a SES stack for a **new** sending identity (suggest `news.dataparade.io`; `mail.dataparade.io` already has an MX to SES feedback and belongs to the product, so it is not reused). The Route 53 zone is **not** imported into our stacks: it belongs to the landing/product. We pass its id as a pipeline parameter, and only write the records our stacks own.
- **App shell** `dataparade-news-app-shell` by `app-shell-deploy.yml`: Amplify app, Cognito pool with new domain prefix `papyrus-dataparade-newsroom` (the prefix is region-global and `papyrus-dataparade-cms` stays held by the old pool until it is deleted), compute role, `<siteId>-github-deploy` role, branch variables. The site is `dataparade`; the new app gets a new app id, so the site repo carries no app id (`PAPYRUS_AMPLIFY_APP_ID` branch variable and the repository variable `AMPLIFY_APP_ID`).
- **Dropped settings:** `aws.accountId` (use `PAPYRUS_AWS_ACCOUNT_ID`), the Prospectus accounts API stage ARN (it points into the Anthus account; this site has no reader features. M0 confirms nothing else depends on it, and whether DataParade's Prospectus entitlement `papyrus-dataparade` continues is Ryan's decision), `siteOrigin` of the old host, the hand-run edge template (`infra/edge/dataparade.yaml` is deleted after decommissioning; it stays until then as the rollback reference).
- **Cost tags** follow `infra/edge/README.md` (Prospectus cost tags). Whether DataParade's bill and Prospectus charging change is a decision, see the last section.

## 2. Papyrus version

Deploy the **newest stable release at the time of the first build** (5.156.2 today), on a brand-new account, not the old pin plus bumps. Nothing in the target exists yet, so the DynamoDB rule "one new index per table per update" does not constrain it: a fresh create makes every table with all its indexes (the first build still runs twice, `PAPYRUS_BOOTSTRAP_STAGE=1` then not, by `first-build-watch.yml`). Pin all four places together: `package.json`, `infra/package.json`, `infra/site.json` `papyrusVersion`, `requirements-publication.txt`. Before the move PR, read the release notes from 5.92.0 to the chosen release for anything the site must change (`gh release view vX.Y.Z --repo AnthusAI/Papyrus`; start with the `docs/site-hosting.md` sections on features defaulting off, `PAPYRUS_EDGE_DISTRIBUTION_ARN`, `distribution.*`, and `cms.domainPrefix`). The **old stack is never bumped**: it stays at 5.92.0 until deleted, so rollback is a known-good system.

**Guard against the old app rebuilding.** The old app's `main` branch auto-builds, and both apps will track the same repository and branch. The first merge to `main` with the new configuration would otherwise run `ampx pipeline-deploy` for the new code against the old backend. So: `amplify.yml` gets the owning-app guard (`test "$AWS_APP_ID" = "${PAPYRUS_AMPLIFY_APP_ID:?...}"`), and M0 checks that the old branch has no `PAPYRUS_AMPLIFY_APP_ID` (so its build fails closed at the guard). Failed builds on the old app are noise, not damage. This is verified on a throwaway change before the real merge.

## 3. Account bootstrap through the pipeline

Follows `docs/account-pipeline.md` and the Humorus runbook (`Humorus/infra/README.md`).

1. **Read-only inspection of `<DP_ACCOUNT>`** once Ryan signs in (checklist below).
2. **Site repo gets the pipeline files:** `infra/stacks.json`, `infra/allowed-changes.json`, `infra/expected-nameservers.json` only if we own a zone (we do not), `.github/workflows/infrastructure.yml`, `app-shell.yml`, `first-build-watch.yml`, `first-build.yml`, `deploy.yml`, each pinned to one Papyrus tag.
3. **GitHub:** the repo is private and has no workflows, so Actions minutes apply to the account and app-shell workflows and the Papyrus doc says the reusable workflows are for public repositories. These run rarely (minutes a month), so the recommendation is to keep the repository private and accept that; Ryan decides (alternative: the private-site route, Amplify's own auto-build with the LeftBlock receipt gate, for deploys only). Check `gh api repos/AnthusAI/DataParade-newsroom/actions/oidc/customization/sub` for the immutable-subject prefix and set `GithubSubjectPrefix`. Repository variable `AWS_ACCOUNT_ID` (variable, not Git). Environment `pipeline-roles` with the deployment branch policy `main` only and no required reviewers.
4. **The one apply by a person:** `aws cloudformation deploy` of `infra/account/baseline.yaml` as `dataparade-news-github-deploy`, with `--no-execute-changeset` first and the change set read. `CDKToolkit`: check whether the account is CDK-bootstrapped. If not, `cdk bootstrap` is a second person-only step.
5. **Blast radius.** The account hosts DataParade's product. The CDK bootstrap's execution role is `AdministratorAccess` unless `CloudFormationExecutionPolicies` is narrowed, and the account-pipeline doc states that a push to `main` can then run any CloudFormation change in the account. Mitigations: main-only trust, branch protection where available, the manifest check; recommend a narrowed execution policy for this bootstrap as a follow-up, and listing it as a risk for Ryan (the alternative he already decided against is the separate Humorus-style account).
6. **Person-only after that** (each one is a console or secret step, not a resource): connect the GitHub App to `<NEW_APP>` once in the Amplify console (and then restore the build spec and the branch variables the wizard overwrites: Humorus HUM-4bca14, `docs/site-hosting.md`, "Cross-account domains"); store the Google client with `papyrus site google-secrets set` (asserts the account first); SSM SecureStrings for the OpenAI and TypeSafe keys; the budget alert address parameter.

## 4. Content migration

**What moves, and how.** `papyrus ops content copy-backend` (docs/migrations/copy-backend.md; built for Threat Intelligence, used for p.apyr.us) reads one Papyrus backend and writes another, across accounts (`--source-profile`, `--target-profile`, `--expect-source-account`, `--expect-target-account`), dry run by default, idempotent, never deletes, validates before writing anything, and writes before/after manifests (`--manifest-dir`). It takes models from AppSync introspection, so a source on 5.92.0 and a target on 5.156.x is the case it was built for ("a schema difference is reported, not fatal"); a target that requires a field the source lacks is listed per row and `--apply` then writes nothing, which is exactly what the first dry run is for.

| Content | Carried by | Notes |
| --- | --- | --- |
| Articles with version history | `--models all` (rows `Item`, `PublishedItem`, `MediaAsset`, `PublishedMediaAsset`, `Tag`, `ItemTag`, editions if any) | A version is an Item row; `versionNumber`, `lineageId`, `versionCreatedAt`, `publishedAt` and `updatedAt` on Item are kept. `createdAt` is **not** kept (known limit) and authorship fields keep the old person identifiers: gaps G2 and G4. |
| The References | `Reference`, `ReferenceAttachment`, `KnowledgeCorpus`, `KnowledgeImportRun`, `KnowledgeArtifact`, `KnowledgeRawPayload`, `SemanticNode`, `SemanticRelation`, `ModelAttachment` | About 1,320 rows in `Reference` against Ryan's 181: explain the difference in M0 and make sure the dry-run counts equal the source's, table by table. The S3 Vectors index is **not** copied by the tool and is derived: rebuild it on the target (p.apyr.us precedent), or, if the site does not use it, say so in M0. |
| Doctrine and policies | `NewsroomSection` (mission, policy), `EditorialPolicy` (30), `EditorialCheckSettings`, `EditorialCheckRun`, `EditorialFeedback` | `papyrus editorial policies export --file` on both sides and a diff is the independent check. The decision-model keys live in shared SSM (person-only secret step). |
| Messages, review requests, assignments | `Message`, `MessageThread`, `ReviewRequest`, `Assignment`, `AssignmentEvent` | `Message` sort-key defaults are handled by the tool. |
| Files | `--s3-prefixes media/,newsroom/ --s3-transfer stream` (about 25 MB) | Compare `s3/keys.json` manifests. Run from Ryan's Mac under `caffeinate`, with both SSO sessions signed in. |
| Public pages, redirects, feeds | **Not copied**: regenerated by `papyrus ops content project --all` on the target (`reprojectOnDeploy` also does it). | `--reconcile --dry-run` reports drift. Never `--allow-deletions`. |
| Users and groups | **Not copied** (identity models are refused on purpose) | See section 7. |

**Order of a copy:** dry run, review the plan table and keep the JSON; apply rows, then objects; run again and expect zero create, update and copy; convert bodies and run the data migrations the release notes name between 5.92.0 and the target (candidates to check: body IR conversion, content item stage migration, tenant id backfill and the concept-tag migration runbook, each only if the notes say a dedicated site needs it); re-project; compare manifests and pages.

**Rehearsals are cheap and safe.** The target is not public until the cutover, so the whole copy runs at least once well before the freeze. The final copy is then a delta, and a re-run on a quiet source proves nothing was lost. Rows deleted on the source after a rehearsal stay on the target (the tool never deletes); Papyrus unpublishes and spikes instead of deleting, and the final dry run lists target-only rows for review.

**What Papyrus is missing** (filed as stories with Gherkin):

- **G1 A write hold on a source newsroom.** There is no way to say "this newsroom is being moved: reads work, writes are refused with a plain message". Without it the freeze is an announcement and a promise, which is a workaround. The hold must apply to the console, the CLI, Lambdas and the projection, be reversible, and be visible in the console. The final dry run showing zero differences is the check that it held.
- **G2 Row timestamps survive a copy.** `createdAt` of every row becomes the copy time, which re-orders anything sorted by it (References listed by added time, message order, the ordering in version history views). The copy must keep `createdAt` (and `updatedAt` where a model does not declare it), or Papyrus must state per model that no behaviour depends on it. To be decided from the first rehearsal's diff, then built properly.
- **G3 Operator commands for newsroom people, in the CLI.** Today the first admin of a new newsroom is added with `aws cognito-idp admin-add-user-to-group` (the site's `AGENTS.md`), and there is no way to read the source's people and roles to carry them over. Needed: list people and roles of a site (names and roles on screen, never written to Git or the board), and grant or pre-grant a role by Google sign-in identity so a person is not locked out after signing in once. This replaces raw AWS CLI, and applies to every future move.
- **G4 Authorship and actor identity in copied rows.** Rows record people by Cognito `sub` (`versionCreatedBy`, `actorSub`, owners). A new pool issues new subs and `UserProfile` rows are not copied, so history would show unknown people. The copy needs an explicit, reviewable actor mapping (old person to new person, applied once the person has signed in on the target) or the history must show display names that survive the move. First step is to read how today's rows render when the profile is missing.

## 5. Edge and DNS cutover

Sequence (times are targets to be measured in the rehearsal, none are promises):

1. **Before:** target fully built and copied once; crawl-compare (section 8) clean; the landing team has agreed the change set; DNS TTLs are irrelevant because no record changes.
2. **Freeze** the old newsroom (G1). Editors told by Ryan. Console downtime for editors starts here.
3. **Final copy** (delta) and a second run that plans zero changes; re-project on the target; manifests and crawl-compare clean.
4. **The change set** on `dataparade-domain-edge-sam`: create, read (it must show exactly one modify of the distribution, origin domain of `ArticlesOrigin` only, nothing replaced), execute. This is today's practice for that stack (by hand, reviewed). Because it is a hand-run step in a repo outside this epic, a board task asks the DataParade-io team to bring the stack under a pipeline afterwards; this move does not wait for it and does not widen what is done by hand.
5. **Propagation** of a CloudFront origin change is minutes. During it, edges serve either origin and both hold the same pages.
6. **Verify** (section 8), then open the new console to editors.

**Expected downtime.** Readers: none expected on `/articles` and `/posts` (an origin swap behind a stable host, same content, old origin intact). The landing home page reads `/articles/_data/latest.json` from the same path. Editors: no console from the freeze to the new console being verified, a few hours at most, to be measured by the rehearsal. Publishing in that window waits.

**Old host.** `dataparade.anth.us` keeps working (read-only, held) for the rollback window, then answers a 301 to the articles on `dataparade.io` and the console on the new host for 30 more days, then goes (DNS record in the anth.us zone, Anthus account, removed by that account's pipeline).

## 6. Rollback

- **Before the edge change:** delete nothing, change nothing on the old side except lifting the write hold. Rollback is lifting the hold.
- **After the edge change, within the window:** (a) copy back what was edited on the new side: `copy-backend` in the other direction (the new account as source, the old as target; reads only on the source side, idempotent), then (b) the same change set with `ArticlesOriginDomainName` set back to the old host (propagation minutes), then lift the hold on the old newsroom. If nobody edited on the new side, (a) is skipped. The old backend keeps its own point-in-time recovery.
- **The rollback window** is two weeks after the cutover and at least one clean week of editing on the new side; then decommission. Ryan decides when it ends.
- **Never done during rollback:** no bump of the old stack, no deletion of anything in either account.

## 7. Users

The pool is new and Cognito cannot move passwords; sign-in is Google only, so nobody has a password to lose. Today the pool has **one** user (one `admin` member, one `editor` member, no `curator`). Ryan's own sign-in is the only one to redo (a task for him), and anyone who signed in to the old pool in the meantime (M0 recounts). Steps: Ryan signs in once with Google on the new console, an operator grants `admin` and `editor` (G3; until G3 exists this is the one raw `admin-add-user-to-group` call, which is a person-only step recorded on the board, not scripted), reloads. The Google OAuth client needs the new Cognito domain's `/oauth2/idpresponse` redirect and the new console and landing origins; Ryan does that in Google's console, or creates a client in DataParade's own Google project (`papyrus site google-secrets set` stores it in the new account). **Agents' CLI sessions** that signed in to `dataparade.anth.us` (remote login) sign in again against the new console; `PAPYRUS_SITE_ROOT`, the app id and the host in other repos and agent environments change (a grep task across the DataParade repos and the Papyrus docs).

## 8. Verification

- **Counts:** copy-backend manifests: per-model counts and per-row hashes equal on both sides; `s3/keys.json` equal for `media/` and `newsroom/`.
- **Versions:** for every lineage, version numbers, `versionCreatedAt` and which version is published are equal; the history view of an article on the new console matches the old.
- **Doctrine and policy:** `papyrus editorial policies export` diff is empty; `papyrus sections doctrine` mission and policy text equal; `papyrus editorial check-version --item <id>` gives the same lane statuses on a sample.
- **Pages:** a crawl-compare script (read-only; lives in the site repo `tests/`) over the old sitemap and `/articles/_data/latest.json`, comparing the old origin and the new origin: status, body hash modulo host, `canonical`, `hreflang`, Markdown twins (`.md` and `Accept: text/markdown`), RSS and Atom feeds, sitemap, `robots.txt`, `/posts` redirects, the styled 404 (status 404, not 502), page-action icons, GA4 and CookieYes order. Then the same through `dataparade.io` after the change set.
- **Console:** sign-in with Google, the newsroom page, a save-version dry run on a throwaway, the Notification Center, a review request email from the new SES identity, `papyrus` CLI remote login on the new host.
- **Cutover:** `curl -I https://dataparade.io/articles/` before and after (status, `x-cache`, `cache-control`), the landing home page's latest posts.
- **Negative:** a missing page returns the styled 404; an `/api` path answers on the console host with its own status.

## 9. Decommissioning the Anthus-account stacks

Only after the rollback window, with Ryan's explicit go, and only by pipeline or CloudFormation delete, never in the console. Take the last copy-backend manifests and a Markus export of all published articles first and keep them with the board record (no secrets, no ids). In order: the landing parameter no longer names the old host (done at cutover); the `dataparade.anth.us` DNS record becomes the 301, then goes; stack `papyrus-edge-dataparade` (hand-applied) is deleted by change set and its template removed from `infra/edge/`; the app-shell stack `amplify-app-shell-dataparade-cms` and its Amplify backend stack (tables, buckets, Cognito pool, AppSync: **this deletes the data, irreversibly**; confirm the retained-resource settings first, and that the stack's removal policy does not leave orphans); SES identity `mail.dataparade.anth.us` and its DKIM records in the anth.us zone; the Google client's old redirect URIs; SSM parameters under `/amplify/<OLD_APP>/` and the shared keys that nothing else reads; the HN router's grant and endpoint for Data Parade in the `papyrus-monitoring` stack (replaced by the new endpoint and a cross-account grant, or removed until the Cyclotron classifier is live, whichever PPY-cad5f6 decides); the Amplify GitHub App connection of the old app. Mention in the Papyrus docs that the site moved (`docs/site-hosting.md` "Which account hosts a site").

## 10. Milestones, in order

| | Milestone | Done when |
| --- | --- | --- |
| M0 | Read both accounts and settle the open facts | The checklist below is answered on the board; the 181 versus 1,320 References question has an answer; Ryan has decided the names and costs. |
| M1 | Account pipeline in `<DP_ACCOUNT>` | Baseline applied by a person once; `infrastructure.yml` plans on a pull request and applies on merge; budget and SES stacks deployed; nothing created by hand. |
| M2 | An empty newsroom on the current Papyrus release | App shell, backend, Cognito, public distribution and console domain run in `<DP_ACCOUNT>` on 5.156.x; Ryan signs in; the old app's builds fail closed. |
| M3 | The four Papyrus gaps (G1 to G4) | Each story's Gherkin passes in a Papyrus release; G1 and G4 gate the cutover, G3 gates users, G2 is decided by the rehearsal. |
| M4 | Rehearsal copy and verification | A complete copy, re-projection and crawl-compare on the target with the old site live; second run plans zero; migrations run; timings recorded. |
| M5 | Cutover | Freeze, final copy, edge change set, verification, editors on the new console. |
| M6 | People, agents and the rest | Ryan and agent sessions signed in on the new host; repos and docs point at the new hosts; HN router, mail and the knowledge-base import path point at the new backend. |
| M7 | Soak and decommission | Rollback window passed; Anthus-account stacks removed with Ryan's go; old host retired. |
| M8 | Close-out | Site repo docs rewritten, Papyrus hosting docs updated, board closed. |

## Risks and unknowns

1. **The old app rebuilds on every push to `main`** (auto-build is on and `amplify.yml` has no guard): a normal merge could deploy the new code into the old backend. The guard and a throwaway test are in M2.
2. **Blast radius in the product's production account:** a push to `main` can run any CloudFormation change as the CDK execution role. Needs a narrowed execution policy or Ryan's acceptance.
3. **Where the `dataparade.io` Route 53 zone lives and who owns the certificate and the landing CloudFront.** If the zone is not in `<DP_ACCOUNT>`, the certificate and alias records need the cross-account path (manual validation, a person step), and the Amplify domain association for `newsroom` cannot write its own records.
4. **Amplify's domain association under a root domain whose apex is held elsewhere.** The Humorus lessons (the console wizard wiped branch variables, the apex was contested, a cross-account association hung 30 minutes in `PENDING_VERIFICATION`). Test with a throwaway prefix first.
5. **Timestamps and authorship in copied history** (G2, G4): the history is intact in content, but "when added" and "who" would be wrong without the fixes.
6. **Reference count mismatch** (1,320 rows against 181 imported): either the extra rows are legitimate (other kinds, versions) or the import produced duplicates; the copy must carry them exactly, and duplicates are decided on the board, not silently dropped.
7. **A stale writer on the old side during the freeze** (an agent, a scheduled run, someone with a tab open): only G1 closes it; none are registered on this backend today, and the zero-difference second run is the proof.
8. **Private repository and Actions minutes** for the pipeline workflows, and the LeftBlock rules (no account ids in Git, so every id is a variable).
9. **Google sign-in setup and the new Cognito domain prefix**: the redirect list and the client are console steps, and sign-in fails until both are right.
10. **The hand-run landing CloudFront change set** is outside this repo's control and has no pipeline; a mistaken change set affects the product's marketing site. Read the change set; one-parameter diff only.

## Checks once DataParade SSO works (read-only)

Sign in with `aws sso login --sso-session dataparade`, then, for profile `dataparade-prod` (and `dataparade-dev` where noted):

1. `sts get-caller-identity`: confirm it is the account that holds the landing CloudFront (the landing README names the account) and matches `<DP_ACCOUNT>`.
2. CloudFormation stacks: `dataparade-domain-edge-sam` (read its live template and parameters; the repo template may differ from live) and everything else, including the landing repo's roles stack (does it own the GitHub OIDC provider? `list-open-id-connect-providers`).
3. CDK bootstrap: `CDKToolkit` present, version, qualifier, and its `CloudFormationExecutionPolicies`; the cfn-exec role's policies.
4. Route 53: which account holds the `dataparade.io` zone, the existing records (MX and TXT on `mail`, the ACM validation records, `app`, `realtime`), and whether `articles` and `newsroom` are free.
5. CloudFront: where the landing distribution lives, its aliases and certificate, the `ArticlesOrigin` origin and behaviour list as deployed, cache policy and origin request policy ids; WAF attached or not.
6. ACM certificates in us-east-1: is there one that could cover the new hosts, or is a new one made by the backend.
7. SES: identities, production access (sandbox or not), the configuration sets, suppression list, whether `mail.dataparade.io` is already a MAIL FROM; the account's sending limits.
8. Budgets and cost allocation tags; CloudTrail (own trail or organisation trail); GuardDuty and Config (anything the new stacks would collide with); service quotas (Lambda concurrency, as Humorus needed an increase; AppSync request rate on a new account, "AppSync 429 on new accounts" in `docs/site-hosting.md`).
9. Amplify: any app already connected to the GitHub organisation, the GitHub App installation for `AnthusAI/DataParade-newsroom` (private repo), existing Amplify apps and domain associations.
10. IAM Identity Center: who has `AdministratorAccess`, and whether the pipeline roles' trust could clash with the product's own `dataparade-prod-*` deploy roles.
11. Existing Cognito pools, AppSync APIs, S3 buckets, DynamoDB tables with `Item-` names (no clash with a Papyrus backend), and the account's CloudFront and Lambda@Edge quotas (Lambda@Edge is deployed from us-east-1).
12. For the source (Anthus account, already readable now): `PAPYRUS_AMPLIFY_APP_ID` absent on the old branch, the exact outputs of `amplify-app-shell-dataparade-cms`, whether the old backend stack has retained-resource settings, the HN router's Data Parade config, who else has the old Cognito pool's users (recount), any other consumer of the old host (`grep` across the DataParade repos and agent environments).

## Needs Ryan

- **Logins:** `aws sso login --sso-session dataparade` (for the M0 reads and every later step); `aws sso login` for the Endymion session for the Anthus side; a GitHub login with rights to the Amplify GitHub App for `AnthusAI/DataParade-newsroom`.
- **Console-only steps** (each once): the baseline apply (one documented command), CDK bootstrap if the account lacks it, connecting the repository to the new Amplify app, the Google client (new redirect URIs or a new client), SSM SecureString values (OpenAI and TypeSafe keys, the budget alert address), the SES production-access request if the account is still in the sandbox, your own first sign-in on the new console.
- **Decisions:** hostnames (`newsroom.dataparade.io`, `articles.dataparade.io`, sending identity `news.dataparade.io`); keep the repository private and accept Actions minutes, or go public, or use Amplify's own build with the receipt gate; narrow the CDK execution policy, or accept administrator for this account; whether Prospectus entitlement `papyrus-dataparade` and the cost tags continue as they are; build G1 (a write hold) before the cutover, or accept a one-time agreement not to write during the freeze for this move only; the length of the rollback window (proposed two weeks) and of the old host's 301 (30 days); the date and the hours of the editors' downtime; when the old data is deleted, which is irreversible.
- **Asks of the DataParade-io team:** the reviewed change set on `dataparade-domain-edge-sam` for the origin parameter, and (afterwards) putting that stack under a pipeline.
