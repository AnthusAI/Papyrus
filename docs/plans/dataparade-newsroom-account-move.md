# The DataParade newsroom moves to DataParade's main AWS account

Status: plan, not started. Nothing in this document has been run against an AWS account. Decided by Ryan on 2026-11-30; his answers to the open decisions (hostnames, write hold, narrowed bootstrap policy, private repository with no GitHub Actions minutes, defaults) are folded in, revision 2 of the same day. Epic: see the board (title "DataParade newsroom moves to DataParade's main AWS account").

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

No hand-made cloud resources (everything from a pipeline or IaC; the person-only steps are listed at the end). No new AWS accounts. No account ids, resource ids or emails in Git or on the board. No workarounds or fallbacks: a missing Papyrus capability becomes a Papyrus story with Gherkin. Papyrus CLI before the raw AWS CLI. Agents read AWS and never change it. Deploy the current Papyrus release, not 5.92. No GitHub Actions minutes are paid for this repository (Ryan, 2026-11-30): checks run locally and Amplify builds on Amplify compute.

## 1. Target architecture in `<DP_ACCOUNT>` (us-east-1)

```
readers -> dataparade.io (landing CloudFront, unchanged) --/articles*, /posts*--> articles origin host
                                                                                  (new Papyrus-made CloudFront + site bucket)
editors -> newsroom host (Amplify app custom domain) -> Cognito (Google) -> AppSync/DynamoDB/S3/Lambdas
```

- **One deployment, as Humorus does it.** The site backend (`backend.publication` with `distribution.create`) makes the public CloudFront and the site bucket and writes the certificate and alias record in the zone. The newsroom console is the Amplify app on its own host. This replaces today's hand-applied `papyrus-edge-dataparade`, which served both on one host. Because `dataparade.io` stays on the landing CloudFront, the apex-alias move that cost Humorus about 16 minutes does not occur here.
- **Hosts (decided):** console `newsroom.dataparade.io` (`cms.domainName` `dataparade.io`, `cms.domainPrefix` `newsroom`); articles origin `articles.dataparade.io` (the CloudFront alias); sending identity `news.dataparade.io`. Readers keep `dataparade.io/articles`. `articles.dataparade.io` is a public host that serves the same pages with `https://dataparade.io` canonicals, as `dataparade.anth.us` does today; its `/` redirects to `/articles/`.
- **The cutover is one parameter.** The landing CloudFront's `ArticlesOriginDomainName` changes from `dataparade.anth.us` to the new articles host. No DNS record of dataparade.io changes, caching on those behaviours is already disabled, and the old origin stays up for rollback.
- **Account stacks as code, applied from a local checkout** (the account pipeline's templates and deployer, epic PPY-9bd776, `docs/account-pipeline.md`, run by an operator command instead of GitHub Actions, section 3), prefix `dataparade-news`, config in the site repo's `infra/stacks.json`: the baseline stack (roles trusted to the operator's SSO role, not to GitHub OIDC, see section 3 and gap G5), budget (alert address typed at apply time as a NoEcho parameter, never Git), a CloudTrail trail only if the account has no organisation trail, and a SES stack for the **new** sending identity `news.dataparade.io` (`mail.dataparade.io` already has an MX to SES feedback and belongs to the product, so it is not reused). The Route 53 zone is **not** imported into our stacks: it belongs to the landing/product. We pass its id as a parameter, and only write the records our stacks own.
- **App shell** `dataparade-news-app-shell` deployed by the same local operator command: Amplify app, Cognito pool with new domain prefix `papyrus-dataparade-newsroom` (the prefix is region-global and `papyrus-dataparade-cms` stays held by the old pool until it is deleted), compute role, branch variables. The site is `dataparade`; the new app gets a new app id, so the site repo carries no app id (`PAPYRUS_AMPLIFY_APP_ID` branch variable).
- **Dropped settings:** `aws.accountId` (use `PAPYRUS_AWS_ACCOUNT_ID`); **every Prospectus link** (decided by Ryan, 2026-11-30): the accounts API stage ARN and endpoint, the session secret, the `papyrus-dataparade` product variable, the usage queues and the cost import. The moved newsroom runs standalone in its own account, like Humorus, with Google sign-in through its own Cognito. `siteOrigin` of the old host; the hand-run edge template (`infra/edge/dataparade.yaml` is deleted after decommissioning; it stays until then as the rollback reference). There is no entitlement or cost-tag migration step. Whether DataParade holds a Papyrus subscription is a separate commercial question, not part of this move.
- **Cost tags:** none are needed for Prospectus (its cost import and entitlement are not used here). Any tags the app shell applies by default are harmless and are left as they are.

## 2. Papyrus version

Deploy the **newest stable release at the time of the first build** (5.156.2 today), on a brand-new account, not the old pin plus bumps. Nothing in the target exists yet, so the DynamoDB rule "one new index per table per update" does not constrain it: a fresh create makes every table with all its indexes (the first build still runs twice, `PAPYRUS_BOOTSTRAP_STAGE=1` then not, by `first-build-watch.yml`). Pin all four places together: `package.json`, `infra/package.json`, `infra/site.json` `papyrusVersion`, `requirements-publication.txt`. Before the move PR, read the release notes from 5.92.0 to the chosen release for anything the site must change (`gh release view vX.Y.Z --repo AnthusAI/Papyrus`; start with the `docs/site-hosting.md` sections on features defaulting off, `PAPYRUS_EDGE_DISTRIBUTION_ARN`, `distribution.*`, and `cms.domainPrefix`). The **old stack is never bumped**: it stays at 5.92.0 until deleted, so rollback is a known-good system.

**Guard against the old app rebuilding.** The old app's `main` branch auto-builds, and both apps will track the same repository and branch. The first merge to `main` with the new configuration would otherwise run `ampx pipeline-deploy` for the new code against the old backend. So: `amplify.yml` gets the owning-app guard (`test "$AWS_APP_ID" = "${PAPYRUS_AMPLIFY_APP_ID:?...}"`), and M0 checks that the old branch has no `PAPYRUS_AMPLIFY_APP_ID` (so its build fails closed at the guard). Failed builds on the old app are noise, not damage. This is verified on a throwaway change before the real merge. The same builds also read the local-CI receipt (section 3), so a commit nobody checked locally builds in neither app.

## 3. Account bootstrap and CI without GitHub Actions minutes

Decided by Ryan on 2026-11-30: `AnthusAI/DataParade-newsroom` stays private and no GitHub Actions minutes are paid. So nothing here runs in GitHub Actions: checks run on an operator's machine, the app builds on Amplify's own compute, and account infrastructure is applied from a local checkout. This replaces the Humorus shape (`infrastructure.yml`, `app-shell-deploy.yml`, GitHub OIDC roles with no stored keys). It follows `docs/account-pipeline.md` for the templates and the deployer, and the Humorus runbook for the order.

**Where each job runs**

| Job | Runs | How it is kept honest |
| --- | --- | --- |
| Tests, LeftBlock and secret scan, board validation | The operator's machine, one documented command (`npm run ci`, which runs `npm test`, `leftblock ci` and `kbs validate`) and a pre-push hook that runs it | The receipt, below |
| App build and deploy (`ampx pipeline-deploy`, Next build, reprojection) | Amplify's own build on Amplify compute, started by a push to `main` (auto-build on for the production branch; the site sets `"autoDeploy": false` and the private-site `ci` gate in `infra/site.json`) | The build stops at the owning-app guard and at the receipt gate before `npm ci`, so an unchecked commit costs under a minute |
| Account and app-shell stacks | An operator command from a local checkout: it creates the CloudFormation change set, prints it, refuses any Remove or Replace not on `allowed-changes.json`, and executes only after the operator types the change set name back (gap G5) | Everything is still code in the repo and every change set is read before it runs; nothing is hand-made |
| First build of a new Amplify app (two passes) | The same operator command family (`first-build`), replacing the 15-minute scheduled GitHub watcher, which would also use minutes | Idempotent and resumable, as `amplify_first_build.py` already is |

**The merge receipt (the simplest honest mechanism).** Papyrus's private-site route already exists (`docs/site-hosting.md`, "Private sites: the LeftBlock receipt gate"): `leftblock ci` runs the repository's checks on the exact commit and posts the commit status `leftblock/ci` through the GitHub API (a status is free, it is not an Actions run), and the Amplify production build reads that status for `$AWS_COMMIT_ID` using a read-only token in SSM SecureString and exits 1 without a `success`. So the evidence that the local run happened is a status on the exact commit, set by the local runner and checked by the build that deploys. Rules: merge to `main` locally (a fast-forward or merge commit made on the machine that ran `leftblock ci`), never with the GitHub merge button, because that makes a commit with no receipt. Branch protection is not available on private repositories of this plan, so the build gate is the enforcement point. The commit status token (fine-grained, statuses only) is a person-only SSM value.

**Steps**

1. **Read-only inspection of `<DP_ACCOUNT>`** once Ryan signs in (checklist below).
2. **Site repo gets the local pipeline files:** `infra/stacks.json`, `infra/allowed-changes.json`, `infra/site.json` with `"autoDeploy": false` and `"ci": {"gate": "leftblock-receipt", "statusContext": "leftblock/ci"}`, `package.json` script `ci`, a documented pre-push hook installed by `leftblock install --local`, and the operator command's config. No `.github/workflows` directory.
3. **The first apply by a person**, from a local checkout with `AWS_PROFILE=dataparade-prod` and `PAPYRUS_AWS_ACCOUNT_ID` in the shell (never Git): the baseline with `--no-execute-changeset`, read, then execute. In this design the baseline holds the roles CloudFormation uses (the service roles for DNS, budget, certificate and SES stacks) and the Amplify build and compute roles, and it has no GitHub OIDC provider and no `pipeline-roles` environment; the operator command runs under the operator's SSO role (`AdministratorAccess` of the person, as in Humorus's one manual apply). Nothing needs `AWS_ACCOUNT_ID` as a repository variable.
4. **CDK bootstrap with a narrowed execution policy** (Ryan's decision, 2026-11-30): see "The bootstrap policy" below. Account stacks and the app shell apply through that policy, never through administrator.
5. **Person-only after that** (console or secret steps, not resources): connect the GitHub App to `<NEW_APP>` once in the Amplify console (and then restore the build spec and the branch variables the wizard overwrites: Humorus HUM-4bca14, `docs/site-hosting.md` "Cross-account domains"); store the Google client with `papyrus site google-secrets set` (asserts the account first); SSM SecureStrings for the OpenAI and TypeSafe keys and the commit-status token; the budget alert address, typed silently at apply time (no SSM parameter is made by hand).

**The bootstrap policy.** The account hosts DataParade's product. CDK's default execution role is `AdministratorAccess`, and the account-pipeline doc says a push to `main` can then run any CloudFormation change in the account. Decided: bootstrap this account with `CloudFormationExecutionPolicies` set to a managed policy that allows only what a Papyrus newsroom deployment creates, so the Amplify backend deploy and the app shell cannot touch the product's resources. The policy is made from code (a Papyrus template, applied first by the operator, then named at `cdk bootstrap`). Shape: an allow-list of services the synthesized newsroom needs (AppSync, DynamoDB, Lambda, Cognito, S3, CloudFront, Amplify, SSM, SES, Events, Step Functions, Logs, KMS where used, IAM for roles under a name prefix with a permissions boundary), resource-scoped by the name prefixes and tags Papyrus uses (`dataparade-news-*`, `amplify-*` of the new app, and the tag `anthus:deployment`), and an explicit deny on resources that are not ours (the product's tables, buckets, functions, the landing CloudFront and its zone beyond the records our stacks own), whose names and tags M0 reads. **How it stays current:** a Papyrus release test synthesizes a reference newsroom, lists every CloudFormation resource type and action it needs and fails when the policy template does not cover them; the release notes say "execution policy changed" when a release adds a service; the site's operator applies the new policy version (a change set, read) before it bumps the Papyrus pin, and the build refuses to run when the deployed policy version is older than the pin requires. Filed as gap G6.

**What in the account pipeline assumes GitHub Actions** (checked in `docs/account-pipeline.md`, `infra/pipeline/stack_deploy.py`, and the reusable workflows): the baseline trusts GitHub OIDC and the `pipeline-roles` environment; `account-stacks.yml`, `app-shell-deploy.yml`, `amplify-deploy.yml`, `first-build-watch.yml` and `first-build.yml` are reusable workflows; `scope` selects stacks from a git diff and writes `$GITHUB_OUTPUT`; `deploy` creates and executes its change set unattended after the Remove/Replace check, with no step where a person reads it. `stack_deploy.py` (plan, deploy, delegation) and `amplify_first_build.py` are plain Python over the AWS CLI, so most of the logic is reusable; what is missing is a local-operator mode: roles trusted to the operator, a `review` step that prints the change set and waits for confirmation, a local scope (changed stacks from the checkout), and `first-build` run by hand. Filed as gap G5.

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

**What Papyrus is missing** (filed as stories with Gherkin; G1 to G4 as first planned, G5 and G6 from Ryan's decisions on 2026-11-30):

- **G1 A write hold on a source newsroom.** There is no way to say "this newsroom is being moved: reads work, writes are refused with a plain message". Without it the freeze is an announcement and a promise, which is a workaround. The hold must apply to the console, the CLI, Lambdas and the projection, be reversible, and be visible in the console. Ryan decided on 2026-11-30 that G1 is built before the cutover and that no agreement-not-to-write shortcut is used for this move. The final dry run showing zero differences is the check that it held.
- **G2 Row timestamps survive a copy.** `createdAt` of every row becomes the copy time, which re-orders anything sorted by it (References listed by added time, message order, the ordering in version history views). The copy must keep `createdAt` (and `updatedAt` where a model does not declare it), or Papyrus must state per model that no behaviour depends on it. To be decided from the first rehearsal's diff, then built properly.
- **G3 Operator commands for newsroom people, in the CLI.** Today the first admin of a new newsroom is added with `aws cognito-idp admin-add-user-to-group` (the site's `AGENTS.md`), and there is no way to read the source's people and roles to carry them over. Needed: list people and roles of a site (names and roles on screen, never written to Git or the board), and grant or pre-grant a role by Google sign-in identity so a person is not locked out after signing in once. This replaces raw AWS CLI, and applies to every future move.
- **G4 Authorship and actor identity in copied rows.** Rows record people by Cognito `sub` (`versionCreatedBy`, `actorSub`, owners). A new pool issues new subs and `UserProfile` rows are not copied, so history would show unknown people. The copy needs an explicit, reviewable actor mapping (old person to new person, applied once the person has signed in on the target) or the history must show display names that survive the move. First step is to read how today's rows render when the profile is missing.
- **G5 The account pipeline has a local-operator mode.** Everything in PPY-9bd776 assumes GitHub Actions: GitHub OIDC roles, reusable workflows, `$GITHUB_OUTPUT` scoping from a git diff, a scheduled first-build watcher, and a deployer that executes its change set unattended. A private repository with no paid minutes needs the same templates and safety checks run from a local checkout: roles trusted to the operator, a `review` step that always shows the change set and requires typing its name back before executing, local scope, the Remove/Replace refusal unchanged, a `first-build` command, and a refusal to run on a checkout behind `origin`.
- **G6 A narrowed CDK execution policy for a Papyrus newsroom, kept current by test.** Today a bootstrapped account's execution role is administrator, so a Papyrus deploy can change any resource in the account. Papyrus needs a policy template covering exactly what a newsroom deployment creates, scoped by names and tags, with an explicit deny on resources that are not Papyrus's, a release test that fails when a new service is not covered, and release notes that say when it changed.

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
- **The rollback window** is two weeks after the cutover (default, Ryan 2026-11-30) and at least one clean week of editing on the new side; then decommission. Extending it is Ryan's call.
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

Only after the rollback window, with Ryan's explicit go (deleting the old data is irreversible), and only by the operator command or CloudFormation delete, never in the console. Take the last copy-backend manifests and a Markus export of all published articles first and keep them with the board record (no secrets, no ids). In order: the landing parameter no longer names the old host (done at cutover); the `dataparade.anth.us` DNS record becomes the 301, then goes; stack `papyrus-edge-dataparade` (hand-applied) is deleted by change set and its template removed from `infra/edge/`; the app-shell stack `amplify-app-shell-dataparade-cms` and its Amplify backend stack (tables, buckets, Cognito pool, AppSync: **this deletes the data, irreversibly**; confirm the retained-resource settings first, and that the stack's removal policy does not leave orphans); SES identity `mail.dataparade.anth.us` and its DKIM records in the anth.us zone; the Google client's old redirect URIs; SSM parameters under `/amplify/<OLD_APP>/` and the shared keys that nothing else reads; the HN router's grant and endpoint for Data Parade in the `papyrus-monitoring` stack (replaced by the new endpoint and a cross-account grant, or removed until the Cyclotron classifier is live, whichever PPY-cad5f6 decides); the Amplify GitHub App connection of the old app. Mention in the Papyrus docs that the site moved (`docs/site-hosting.md` "Which account hosts a site").

## 10. Milestones, in order

| | Milestone | Done when |
| --- | --- | --- |
| M0 | Read both accounts and settle the open facts | The checklist below is answered on the board; the 181 versus 1,320 References question has an answer; Ryan has decided the names and costs. |
| M1 | Account stands in `<DP_ACCOUNT>` as code, applied locally | Baseline applied by a person once; the operator command plans and applies stacks, showing and requiring a read of every change set; the narrowed bootstrap policy is in place; budget and SES (`news.dataparade.io`) stacks deployed; nothing created by hand. |
| M2 | An empty newsroom on the current Papyrus release | App shell, backend, Cognito, public distribution and console domain run in `<DP_ACCOUNT>` on 5.156.x; Ryan signs in; the old app's builds fail closed; `npm run ci`, the pre-push hook and the receipt gate work. |
| M3 | The six Papyrus gaps (G1 to G6) | Each story's Gherkin passes in a Papyrus release. G1 (write hold) gates the cutover with no exception; G4 gates it; G5 gates M1; G6 gates M1's bootstrap; G3 gates users; G2 is decided by the rehearsal. |
| M4 | Rehearsal copy and verification | A complete copy, re-projection and crawl-compare on the target with the old site live; second run plans zero; migrations run; timings recorded. |
| M5 | Cutover | Freeze, final copy, edge change set, verification, editors on the new console. |
| M6 | People, agents and the rest | Ryan and agent sessions signed in on the new host; repos and docs point at the new hosts; HN router, mail and the knowledge-base import path point at the new backend. |
| M7 | Soak and decommission | Rollback window passed; Anthus-account stacks removed with Ryan's go; old host retired. |
| M8 | Close-out | Site repo docs rewritten, Papyrus hosting docs updated, board closed. |

## M0 findings (read-only, 2026-11-30)

Ryan signed in to the `dataparade` SSO session; `dataparade-prod`, `dataparade-dev`, `dataparade-papyrus-production`, `dataparade-management` and (Anthus side) `papyrus-production` were read with describe, list and get calls only. Nothing was created, changed or tagged; no change set was made. Board record: PPY-815ed7.

**The checks, answered**

1. **Account identity.** `dataparade-prod` is the account that holds the landing CloudFront (the distribution's ARN account equals the profile's). It sits in the DataParade organisation with six accounts (management, prod, two personal, one suspended, and the Humorus account).
2. **Stacks.** `dataparade-domain-edge-sam` (live parameters match the repo: `ArticlesOriginDomainName` is `dataparade.anth.us`; the live behaviours `/articles`, `/articles/*`, `/posts`, `/posts/*` equal the repo's, with CachingDisabled and the all-viewer-except-Host origin request policy; no function associations, no WAF). Product stacks: `dataparade-backend-sam`, `-landing-sam`, `-frontend-sam`, `-docs-edge-sam`, `-realtime`, `dataparade-prod-auth`, `dataparade-prod-github-oidc`, `-iam-deployer`, and SAM's managed stack. `dataparade-dev` has the matching `dataparade-dev-*` stacks.
3. **CDK bootstrap: not done in `dataparade-prod` or `dataparade-dev`** (no `CDKToolkit` stack, no `/cdk-bootstrap/<qualifier>/version` parameter, no `cdk-*` roles). There is no existing administrator execution role to replace: the first bootstrap can be the narrowed one (G6).
4. **Route 53.** The public `dataparade.io` zone is in `dataparade-prod` (23 records), plus a private `realtime.dataparade.io` zone. `articles` and `newsroom` do not exist and there is no wildcard. Existing mail records: SES DKIM, SendGrid-style `s1`/`s2`/`em*` records, `mail` MX and TXT, apex MX and an SPF that includes Google, DMARC. The apex A alias points at the landing distribution. So the zone is same-account: the backend's `distribution.acm` and `dnsRecords` work without cross-account steps, and risk 3 is resolved.
5. **CloudFront.** Three distributions in `dataparade-prod`: landing (apex and www), app, and docs/frontend. Landing's origins are two Lambda function URLs, the landing media bucket and `ArticlesOrigin`.
6. **ACM (us-east-1).** Certificates exist for `dataparade.io` (apex, app, www) and `mcp.dataparade.io`; none covers `articles.dataparade.io`, so the backend makes its own (DNS-validated in the same zone). Amplify makes the console certificate.
7. **SES.** The domain identity `dataparade.io` exists; **production access is already enabled** (50,000 per day, 14 per second, sending on); one configuration set, `dataparade-auth-prod`, and one SNS topic for auth mail events. `mail.dataparade.io` carries an MX and TXT in the zone (the product's MAIL FROM), so `news.dataparade.io` must use its own MAIL FROM subdomain (the SES stack's `mail.news.dataparade.io` does not clash). The SES production-access request is not needed.
8. **Budgets, trail, guard services, quotas.** **No budget** and **no CloudTrail trail** in `dataparade-prod` (and no organisation trail), no GuardDuty, no Config recorder. So M1 creates the budget and the CloudTrail stack. Lambda concurrency is 1,000 (the Humorus increase is not needed). CloudFront distribution quota 500. AppSync API rate 10,000 request tokens; the account has no AppSync API yet, so the "AppSync 429 on new accounts" wave behaviour should be expected on the first deploy.
9. **Amplify and GitHub.** No Amplify app in `dataparade-prod`, so the GitHub App connection for the private repository is made for the first time in this account (person step). Product resources, for G6, are listed below.
10. **Identity.** The account has the `AdministratorAccess` permission set assigned to two principals. The product's own pipeline roles are `dataparade-prod-cfn-deploy`, `-github-deploy`, `-iam-deploy` and the stack `dataparade-prod-github-oidc`, which owns the GitHub OIDC provider; with local mode the newsroom needs no provider.
11. **Clashes.** None: one Cognito pool (`dataparade-users-prod`), no AppSync API, one DynamoDB table (`dataparade-prod-magic-link`), no `Item-` tables, no Amplify app, no Lambda@Edge, no KMS aliases, no SSM parameters, one Secrets Manager secret path.
12. **Anthus side.** `PAPYRUS_AMPLIFY_APP_ID` is absent from the old branch (a build of the new `amplify.yml` fails closed at the guard). The old pool has one user. Tables and the pool have deletion protection off; point-in-time recovery is on for the Item table. The HN router entry for `data-parade` holds the old AppSync endpoint, corpus id, `criteriaSince`, the media bucket name, the **S3 Vectors index ARN** and an OpenAI key parameter under the old app's shared path, so it also reads the old storage and vector index (M6b). Other consumers of the old host: the landing repo's `landing/next.config.ts` (a Next rewrite of `/articles/*` to `dataparade.anth.us`), Papyrus `config/newsletter-sending-identities.json` (sending domain `mail.dataparade.anth.us`), Papyrus `infra/monitoring/router-config/hn.json`, `infra/amplify-app-shell/examples/dataparade.site.json`, `docs/site-hosting.md`, `docs/knowledge-runs-rollout.md`, and the site repo's own files. Nothing in `DataParade-io/knowledge-base` or `dataparade-cli` names the old host.

**The References question: answered.** 1,320 Reference rows, 1,320 lineages, every row is version 1 and `current`, all in the `data-parade` corpus, all text/html. No duplicates, no old versions. By creator: **181** from `Papyrus content CLI` on 2026-10-21 (180 from the knowledge-base catalog import run plus one more; 1 accepted, 180 pending) are the 181 Ryan means; **1,096** from `papyrus-monitoring-worker` (the Hacker News monitor), imported 2026-10-26 to 2026-11-07 across about 1,090 monitor runs (8 accepted, 1,088 pending); **43** created by an agent through the reference intake on 2026-10-30 (all pending). So the extra rows are legitimate and the copy must carry all 1,320. **Surprise:** the site's `AGENTS.md` says the router delivers no items yet (PPY-cad5f6), but 1,096 monitor deliveries exist, so the HN router has been writing into this backend. The write hold (G1) and the cutover must cover that writer too: the router for `data-parade` is held (its `holdDecisions` or removal from the publications list, an Anthus-pipeline change) for the freeze, and repointed afterwards (M6b).

**Prospectus entitlement and cost tags: answered technically; DECIDED by Ryan on 2026-11-30: drop the Prospectus link entirely.** Prospectus's daily cost import reads Cost Explorer in the **Anthus** organisation's management account and attributes costs by tag to the Account holding the `papyrus-dataparade` entitlement. DataParade's account is in a different AWS organisation, so after the move its AWS costs are invisible to that import and DataParade is billed by AWS directly; keeping the `anthus:*` tags changes nothing for Prospectus and is optional (they help DataParade's own Cost Explorer views). Usage reports (model tokens) go to SQS queues in the Anthus account and the CLI login and Account selection use the Prospectus accounts API (`prospectusAccountsApiStageArn`, a session secret, `papyrus-dataparade` product); the Humorus site, also in the DataParade organisation, sets none of that and signs in with Google through its own Cognito. Decision: the Prospectus coupling is not carried across (no entitlement, usage queues or cost import); a Papyrus subscription for DataParade is a separate commercial question outside this move.

**For G6 (the narrowed execution policy): what the product owns in `dataparade-prod`.** The product's resources are **untagged** (no stack carries tags), so the deny cannot be by tag; it is by name and by service. Name prefixes: `dataparade-backend-sam-*`, `dataparade-backend-dev-*` (functions), `dataparade-landing-*`, `dataparade-frontend-*`, `dataparade-docs-edge-sam-*`, `dataparade-realtime*`, `dataparade-prod-*` (auth functions, the `dataparade-prod-magic-link` table, deploy roles), `dataparade-lambda-role`, `rds-monitoring-role`, the buckets `dataparade-code-uploads-*`, `dataparade-scan-results-*`, `dataparade-landing-media-*`, `dataparade-backend-dev-serverlessdeploymentbucket-*`, `dataparade-docs-edge-sam-docsbucket-*` and the SAM managed source bucket, nine ECR repositories (`dataparade-frontend`, `dataparade-realtime`, and SAM-generated `dataparade*sam*` ones), the SES identity `dataparade.io` and its configuration set `dataparade-auth-prod`, the SNS topic `dataparade-auth-prod-ses-events`, the Aurora PostgreSQL cluster `database-1` and instance, the EC2 instance `dataparade-realtime` and VPC `dataparade-vpc`, two private/public Route 53 zones, three CloudFront distributions and the CloudFront functions `dataparade-docs-edge-sam-docs-rewrite`, the Cognito pool `dataparade-users-prod`. Consequences for the policy: the newsroom's own names must be exactly `dataparade-news-*` (never `dataparade-*`); Amplify's generated names (`amplify-<app id>-*`, `Item-<api id>-NONE` and so on) are not prefix-controllable, so the allow rule for the Amplify backend is by the app's id (set after the app exists, a policy parameter) and by the CloudFormation stack tag; the Route 53 permission must be limited to creating the listed records in the zone, never to the zone or the product's records; no permission on RDS, EC2, ECR or the existing buckets, functions, tables, pool or distributions is granted at all (an allow-list needs no explicit deny for services it omits; the explicit deny is for the shared services it does allow, such as Lambda, S3, DynamoDB, CloudFront and SES).

**Plan changes from these findings**

- Section 1: SES needs no production-access request (already on); `news.dataparade.io` gets a new identity with its own MAIL FROM.
- Section 3: the bootstrap is a first bootstrap (no administrator role to remove), so the narrowed policy goes in before anything else; the account needs a budget and a CloudTrail trail from M1; the Amplify GitHub App connection is the first in this account.
- Section 5 and 6: the HN router writer is held during the freeze and repointed after; the landing repo's `landing/next.config.ts` rewrite is a second change in the DataParade-io repo (a dev-time rewrite; change with the cutover change set's pull request).
- Risks: risk 3 (zone location) and risk 6 (Reference count) are resolved by these findings; a new risk is the HN router and vector index writing into the old backend.
- M6b: the router entry holds a vector index and a media bucket name, so the new backend needs its own S3 Vectors index (derived data, rebuilt) and the router needs a cross-account AppSync grant, set in the Anthus account's pipeline.

## Risks and unknowns

1. **The old app rebuilds on every push to `main`** (auto-build is on and `amplify.yml` has no guard): a normal merge could deploy the new code into the old backend. The guard and a throwaway test are in M2.
2. **Blast radius in the product's production account:** narrowed by the bootstrap policy (gap G6), but the policy's allow-list is only as good as M0's reading of the product's resource names and tags, and a gap in it either blocks a deploy (loud) or leaves a hole (silent). The policy test and the explicit deny on non-Papyrus resources are the controls.
3. **Resolved by M0:** the `dataparade.io` zone and the landing CloudFront are both in `<DP_ACCOUNT>`, so certificates and alias records are same-account.
4. **Amplify's domain association under a root domain whose apex is held elsewhere.** The Humorus lessons (the console wizard wiped branch variables, the apex was contested, a cross-account association hung 30 minutes in `PENDING_VERIFICATION`). Test with a throwaway prefix first.
5. **Timestamps and authorship in copied history** (G2, G4): the history is intact in content, but "when added" and "who" would be wrong without the fixes.
6. **Resolved by M0:** the 1,320 rows are 181 knowledge-base imports, 1,096 monitor deliveries and 43 agent intakes; all legitimate, and the copy carries all of them. The live risk is the HN router still writing into the old backend until it is held and repointed.
7. **A stale writer on the old side during the freeze** (an agent, a scheduled run, someone with a tab open): only G1 closes it; none are registered on this backend today, and the zero-difference second run is the proof.
8. **Local CI is only as strong as the operator's discipline and machine.** A skipped local run is caught only by the receipt gate in the build (a commit with no `leftblock/ci` status does not build); a stale checkout can run checks and apply stacks on old code (the operator command compares the checkout with `origin` before it plans, and stops if behind); and there is one operator machine, so a lost laptop, an expired SSO session or Ryan being away stops deploys, which is accepted and written in the runbook (a second operator profile is a later option). The LeftBlock rules still apply: no account ids in Git, so every id is a variable.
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
9. Amplify: any app already connected to the GitHub organisation, the GitHub App installation for `AnthusAI/DataParade-newsroom` (private repo); the names and tags of the product's own resources, to write the narrowed bootstrap policy and its explicit deny, existing Amplify apps and domain associations.
10. IAM Identity Center: who has `AdministratorAccess`, and whether the pipeline roles' trust could clash with the product's own `dataparade-prod-*` deploy roles.
11. Existing Cognito pools, AppSync APIs, S3 buckets, DynamoDB tables with `Item-` names (no clash with a Papyrus backend), and the account's CloudFront and Lambda@Edge quotas (Lambda@Edge is deployed from us-east-1).
12. For the source (Anthus account, already readable now): `PAPYRUS_AMPLIFY_APP_ID` absent on the old branch, the exact outputs of `amplify-app-shell-dataparade-cms`, whether the old backend stack has retained-resource settings, the HN router's Data Parade config, who else has the old Cognito pool's users (recount), any other consumer of the old host (`grep` across the DataParade repos and agent environments).

## Needs Ryan

- **Logins:** `aws sso login --sso-session dataparade` (for the M0 reads and every later step); `aws sso login` for the Endymion session for the Anthus side; a GitHub login with rights to the Amplify GitHub App for `AnthusAI/DataParade-newsroom`.
- **Console-only steps** (each once): the baseline apply (one documented command, from a local checkout), CDK bootstrap with the narrowed policy, connecting the repository to the new Amplify app, the Google client (new redirect URIs or a new client), SSM SecureString values (OpenAI and TypeSafe keys, the commit-status token, typed at apply time: the budget alert address), your own first sign-in on the new console.
- **Decisions made (2026-11-30):** hostnames `newsroom.dataparade.io`, `articles.dataparade.io`, sending identity `news.dataparade.io`; the write hold (G1) is built before the cutover with no 'agree not to write' shortcut; the CDK execution policy is narrowed; the repository stays private with no Actions minutes and CI runs locally; rollback window two weeks, old host 301 for 30 days; deleting the old data is irreversible and needs his explicit go at M7. The Prospectus link is dropped (standalone, like Humorus). **Still open:** the editors' downtime window and date (set at the rehearsal).
- **Asks of the DataParade-io team:** the reviewed change set on `dataparade-domain-edge-sam` for the origin parameter, and (afterwards) putting that stack under a pipeline.

## Built so far (2026-11-30)

G5 (local-operator account pipeline, PPY-f19db3) is merged as PR 1959 and G6 (narrowed execution policy, PPY-5d24eb) as PR 1966; neither has run against an account. Follow-ups they found: the Papyrus CDK apps do not yet put the permissions boundary on the roles they create in a dedicated newsroom, and the narrowed policy denies role creation without it, so the first deploy would stop at the first role (a Papyrus story, filed on the board). The CDK app-shell deploy is not wrapped by the typed-confirmation command; whether it needs the same gate is open. The policy's `Prefix` must equal the site id (`dataparade-news`), and the product name prefixes, distribution ids and user-pool ids are parameters read fresh at apply time.

## M1 apply runbook (final, Papyrus 5.159.0; nothing applied)

Everything below uses **Papyrus 5.159.0** (PyPI `papyrus-newsroom`, npm `@anthusai/papyrus`; it contains local operator mode, the narrowed execution policy, the permissions boundary, the app-shell typed confirmation, the shared-account baseline and the typed-at-apply-time budget address). Read-only checks of `dataparade-prod` on 2026-12-01 found no `dataparade-news` stack or policy and no `CDKToolkit`. `plan --local` with the 5.159.0 deployer on the site PR (AnthusAI/DataParade-newsroom#66, head `d6a3e91`, local CI passed) reports every stack as "would create": roles 2 resources, budget 1, CloudTrail 3, SES 11; the budget plan notes that the alert address is not typed yet, and nothing of the product or the `dataparade.io` zone is touched. Ryan applies each step himself and types each change set name himself. No account id, zone id, distribution id or email is written anywhere: they are read into shell variables at run time.

### The commands, in apply order

**0. Setup, once per shell.** Signs in, finds the two checkouts and reads the account, zone and the product's current CloudFront distributions and Cognito pools into variables (read-only).

```bash
export AWS_PROFILE=dataparade-prod AWS_REGION=us-east-1 AWS_PAGER= && aws sso login --sso-session dataparade
export PAPYRUS=<dir> && git -C <your Papyrus clone> worktree add --detach "$PAPYRUS" v5.159.0     # a clean checkout of tag v5.159.0
export SITE=<your DataParade-newsroom checkout on branch feat/m1-account-as-code, pushed and clean>
export PAPYRUS_AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export DATAPARADE_ZONE_ID=$(aws route53 list-hosted-zones-by-name --dns-name dataparade.io --max-items 1 --query 'HostedZones[0].Id' --output text | sed 's#/hostedzone/##')
export PROD_DISTS=$(aws cloudfront list-distributions --query 'DistributionList.Items[].Id' --output text | tr '\t' ',')
export PROD_POOLS=$(aws cognito-idp list-user-pools --max-results 20 --query 'UserPools[].Id' --output text | tr '\t' ',')
export PRODUCT_NAMES='dataparade-backend-sam-*,dataparade-backend-dev-*,dataparade-landing-*,dataparade-frontend-*,dataparade-docs-edge-sam-*,dataparade-realtime*,dataparade-prod-*,dataparade-lambda-role*,dataparade-code-uploads-*,dataparade-scan-results-*,aws-sam-cli-managed-default*,rds-monitoring-role*'
export NEWS_RECORDS='articles.dataparade.io,*.articles.dataparade.io,newsroom.dataparade.io,*.newsroom.dataparade.io,news.dataparade.io,*.news.dataparade.io'
```

**1. Create the execution-policy change set, nothing runs.** Makes a change set for four IAM managed policies (two allow-lists for a Papyrus newsroom's own resources, one explicit deny of the product, one permissions boundary) and no role or user.

```bash
aws cloudformation deploy --stack-name dataparade-news-execution-policy --template-file $PAPYRUS/infra/account/execution-policy.yaml --capabilities CAPABILITY_NAMED_IAM --no-execute-changeset --parameter-overrides Prefix=dataparade-news BrandId=data-parade ZoneId=$DATAPARADE_ZONE_ID RecordNamePatterns="$NEWS_RECORDS" SesIdentityDomain=news.dataparade.io ProductNamePrefixes="$PRODUCT_NAMES" ProductDistributionIds="$PROD_DISTS" ProductUserPoolIds="$PROD_POOLS"
```

**2. Read that change set.** Lists what step 3 would create (expect exactly four `AWS::IAM::ManagedPolicy` additions).

```bash
aws cloudformation describe-change-set --stack-name dataparade-news-execution-policy --change-set-name "$(aws cloudformation list-change-sets --stack-name dataparade-news-execution-policy --query 'Summaries[0].ChangeSetName' --output text)" --query 'Changes[].ResourceChange.[Action,LogicalResourceId,ResourceType]' --output table
```

**3. Apply the execution policy.** Creates the four policies (the same command without `--no-execute-changeset`).

```bash
aws cloudformation deploy --stack-name dataparade-news-execution-policy --template-file $PAPYRUS/infra/account/execution-policy.yaml --capabilities CAPABILITY_NAMED_IAM --parameter-overrides Prefix=dataparade-news BrandId=data-parade ZoneId=$DATAPARADE_ZONE_ID RecordNamePatterns="$NEWS_RECORDS" SesIdentityDomain=news.dataparade.io ProductNamePrefixes="$PRODUCT_NAMES" ProductDistributionIds="$PROD_DISTS" ProductUserPoolIds="$PROD_POOLS"
```

**4. Create the pipeline-roles change set, nothing runs.** Makes a change set for two IAM roles that CloudFormation uses for the account stacks, limited to the one zone, the `news.dataparade.io` record names and that SES domain, with no CloudFront and no GitHub trust.

```bash
aws cloudformation deploy --stack-name dataparade-news-account-roles --template-file $PAPYRUS/infra/account/baseline-local.yaml --capabilities CAPABILITY_NAMED_IAM --no-execute-changeset --parameter-overrides Prefix=dataparade-news ZoneId=$DATAPARADE_ZONE_ID RecordNamePatterns='news.dataparade.io,*.news.dataparade.io' AllowPlaceholderSite=false SesIdentityDomains=news.dataparade.io
```

**5. Read that change set.** Lists what step 6 would create (expect exactly two `AWS::IAM::Role` additions).

```bash
aws cloudformation describe-change-set --stack-name dataparade-news-account-roles --change-set-name "$(aws cloudformation list-change-sets --stack-name dataparade-news-account-roles --query 'Summaries[0].ChangeSetName' --output text)" --query 'Changes[].ResourceChange.[Action,LogicalResourceId,ResourceType]' --output table
```

**6. Apply the pipeline roles.** Creates the two service roles.

```bash
aws cloudformation deploy --stack-name dataparade-news-account-roles --template-file $PAPYRUS/infra/account/baseline-local.yaml --capabilities CAPABILITY_NAMED_IAM --parameter-overrides Prefix=dataparade-news ZoneId=$DATAPARADE_ZONE_ID RecordNamePatterns='news.dataparade.io,*.news.dataparade.io' AllowPlaceholderSite=false SesIdentityDomains=news.dataparade.io
```

**7. Read CDK's own bootstrap template.** Checks that the version-pinned CDK 2.1146.0 prints its template (read-only; it creates a staging bucket, an image repository and five `cdk-hnb659fds-*` roles when applied).

```bash
npx --yes aws-cdk@2.1146.0 bootstrap --show-template > /dev/null && echo "bootstrap template ok"
```

**8. Bootstrap CDK with the narrowed policies.** Makes the CDK toolkit stack, with CloudFormation's execution role limited to the three policies from step 3 instead of administrator.

```bash
npx --yes aws-cdk@2.1146.0 bootstrap aws://$PAPYRUS_AWS_ACCOUNT_ID/us-east-1 --cloudformation-execution-policies "$(aws cloudformation describe-stacks --stack-name dataparade-news-execution-policy --query "Stacks[0].Outputs[?OutputKey=='ExecutionPolicyArns'].OutputValue" --output text)"
```

**9. Check the plan again.** Read-only; the roles stack should now report no changes and the three account stacks "would create".

```bash
cd $SITE && python3 $PAPYRUS/infra/pipeline/stack_deploy.py plan --config infra/stacks.json --local
```

**10. Type the budget alert address.** Silent prompt; the address goes into an environment variable only, never a file, Git or the board, and CloudFormation masks it.

```bash
read -rs DATAPARADE_BUDGET_ALERT_EMAIL && export DATAPARADE_BUDGET_ALERT_EMAIL
```

**11. Apply the budget.** One monthly cost budget (200 USD) with alerts to that address at 50% and 80% of spend and at a 100% forecast; shows the change set and waits for you to type its name.

```bash
cd $SITE && python3 $PAPYRUS/infra/pipeline/stack_deploy.py local-apply --config infra/stacks.json --stack dataparade-news-budget
```

**12. Apply CloudTrail.** One multi-region management-events trail with log validation, and its private log bucket; shows the change set and waits.

```bash
cd $SITE && python3 $PAPYRUS/infra/pipeline/stack_deploy.py local-apply --config infra/stacks.json --stack dataparade-news-cloudtrail
```

**13. Apply SES.** The sending identity `news.dataparade.io` with its own MAIL FROM at `mail.news.dataparade.io`, a configuration set, an event topic and six new DNS records (3 DKIM, MAIL FROM MX and SPF, DMARC) under `news.dataparade.io`; shows the change set and waits.

```bash
cd $SITE && python3 $PAPYRUS/infra/pipeline/stack_deploy.py local-apply --config infra/stacks.json --stack dataparade-news-ses
```

**What none of this touches:** the product's resources, the existing records of the `dataparade.io` zone (only the six new names under `news.dataparade.io` are written), the landing CloudFront, the existing SES identity and the existing Cognito pool.

**Unverified until it runs:** IAM's `ChangeResourceRecordSetsNormalizedRecordNames` condition with these patterns (a Route 53 denial in step 13 is fixed in Papyrus, not by widening); the deny and boundary statements; the SES identity stays `PENDING` until its DKIM records propagate. Later applies of the budget stack keep the stored address (`keepPrevious`) and ask for nothing.
