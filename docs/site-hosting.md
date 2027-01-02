# Site hosting options

Specifications: [the site chapter](../features_backend/site/README.md) lists the features that prove what this page describes, in reading order.

Status: **Config types live on `SiteBrand`** (`renderer`, `hosting`, `themePack`,
`opsChrome` in `lib/site-brand.ts`). This file is the hosting runbook for both
publication kinds: Markus sites projected into S3 behind CloudFront
(`s3-projection`) and Pretext sites on Amplify SSR.

Kanbus: PPY-17fcfc (original hosting design), PPY-23a743 (static projection).
Live examples: [Pilobol.us](https://github.com/AnthusAI/Pilobol.us) on
**pilobol.us** and [Anth.us-web](https://github.com/AnthusAI/Anth.us-web) on
**anth.us**, both served from an S3 projection. The picture of how the parts
fit is in the [README](../README.md#how-a-papyrus-publication-fits-together);
editors read [How a publish flows](how-a-publish-flows.md).

## Publication kinds at a glance

| | Markus, `s3-projection` | Markus, Amplify reader (legacy) | Pretext, Amplify SSR |
| --- | --- | --- | --- |
| Where pages live | Static files in a versioned S3 site bucket | Static build output on an Amplify `WEB` app | Rendered on request by a Next.js server (`WEB_COMPUTE`) |
| What serves them | Our own CloudFront stack (`papyrus-edge-<site>`) with edge functions | Amplify's CDN | Amplify's CDN in front of the compute |
| What a Save does | The `content-actions` Lambda renders only the affected pages and invalidates their paths | Starts an Amplify build of the whole site | Calls the reader's `/api/revalidate` |
| Save to visible | Seconds (see [Publish to visible](#publish-to-visible)) | Minutes (a full build) | Up to about two minutes |
| Apps per site | One (the CMS) | Two (CMS and reader) | One |
| Status | Kind for new Markus sites | Being retired (see [Migrating](#migrating-from-the-amplify-reader)) | Unchanged |

## Configuration axes (do not collapse them)

A Papyrus publication is configured along **independent** axes:

| Axis | Values (today) | Notes |
| --- | --- | --- |
| **Theme pack** | `papyrus` \| `threat-intelligence` \| `pilobol-us` | Ops / Shadcn colors. See [site-theme-packs.md](site-theme-packs.md) |
| **Ops chrome** | `app` \| `newsprint` | Newsroom shell. Independent of renderer |
| **Renderer** | `pretext` \| `markus` | Publication / reader output only |
| **Layout** | `newsprint` \| `blog` \| `magazine` | Pretext-internal only |
| **Publication** | title / property | e.g. P.apyr.us, Threat Intelligence, Pilobolus |
| **Hosting** | see `HostingConfig` below | Where built artifacts are served |

Do not fold hosting into renderer choice, theme pack into renderer, or ops
chrome into the reader stack. Do not invent a per-publication Papyrus GitHub
fork (the Threat Intelligence shape: separate product repo + dedicated
`WEB_COMPUTE` app baked into one checkout).

## `HostingConfig` (documented shape)

PPY-eca592 will add this as a sibling of `RendererConfig` on `SiteBrand`. Until
then, treat this file and the templates under `docs/hosting/` as the contract.

```typescript
type HostingConfig =
  | { kind: "amplify-ssr" }      // Amplify WEB_COMPUTE. Next.js. GraphQL at request time.
  | { kind: "amplify-static" }   // Amplify WEB. Build emits HTML/CSS/assets. New copy = new build.
  // Union left open: github-pages, s3-cloudfront, …
```

Do not add a required-but-ignored hosting field on Markus sites before eca592
lands.

A Markus brand that still runs the Shadcn CMS on Amplify SSR (for example the Pilobol.us CMS app) builds with `next build`, but its reader routes (`/articles/[slug]`, `/[year]/[month]/[day]`) are not served by Next.js. Their `generateStaticParams` return `[]` and the pages respond `notFound()`, even when the backend holds published articles; the reader is built separately by `markus-build`.

## Amplify platform mapping

| `HostingConfig.kind` | Amplify platform | Build output | Content at runtime |
| --- | --- | --- | --- |
| `amplify-ssr` | `WEB_COMPUTE` | `.next/` (Next.js SSR/ISR) | AppSync GraphQL, signed Storage URLs |
| `amplify-static` | `WEB` | `web/dist/` (or equivalent) | Static files only; no server |

### Intended pairings

| Hosting | Renderer | Example |
| --- | --- | --- |
| `amplify-ssr` | `pretext` | p.apyr.us, Threat Intelligence |
| `amplify-static` | `markus` | **pilobol.us**, future Markus publications |

These are common pairings, not locks. Ops theme pack and `opsChrome` are chosen
separately — a Markus reader may still use Shadcn `/newsroom`. Full mix table:
[site-stacks.md](site-stacks.md).

Invalid combos can exist in theory (`pretext` + static is a poor fit today).
Document pairings; do not ship a fake static Pretext pipeline.

## Split reader + CMS (Pilobolus, legacy)

This section describes the **Amplify reader** shape that Pilobol.us and Anth.us
ran before they moved to the S3 projection (see
[Migrating from the Amplify reader](#migrating-from-the-amplify-reader)). A site
that still has a reader app, or a new site that opts out of `s3-projection`,
uses it.

Some publications ship **two** Amplify apps:

| App | Repo | Platform | Domain | Serves |
| --- | --- | --- | --- | --- |
| Reader | `AnthusAI/Pilobol.us` | `WEB` | `pilobol.us` | Markus static HTML |
| CMS | `AnthusAI/Papyrus` + `PAPYRUS_SITE_BRAND=pilobol-us` | `WEB_COMPUTE` | `newsroom.pilobol.us` | `/newsroom`, AppSync, corpus S3 |

Threat Intelligence uses one repo + one `WEB_COMPUTE` app for both reader and
CMS. Pilobolus uses the split pattern so the Markus reader can iterate on its
own build while the Papyrus backend evolves independently.

Runbook: [`publications/pilobol_us/docs/bootstrap.md`](../publications/pilobol_us/docs/bootstrap.md).

**Anti-pattern:** importing Pilobolus corpus data into the p.apyr.us app
(`dbsyytcm9drqa`) or expecting `/newsroom` on the static reader app
(`d1od6t7lzbwanr`).

## How a new publication opts in

1. **Choose axes** — theme pack, ops chrome, renderer, layout (if Pretext), publication identity, hosting kind.
2. **Publication repo** — pod/content repo (e.g. `AnthusAI/Pilobol.us`), not a second
   Papyrus product fork.
3. **Build spec** — copy the template for your hosting kind:
   - Static Markus: [`docs/hosting/amplify-static.yml.example`](hosting/amplify-static.yml.example)
   - SSR Pretext: [`docs/hosting/amplify-ssr.yml.example`](hosting/amplify-ssr.yml.example)
     (Papyrus root `amplify.yml` is the live reference).
4. **New Amplify app** — one app per publication; platform `WEB` or `WEB_COMPUTE`
   matching the template. Do not reuse the Papyrus production app (`dbsyytcm9drqa` /
   p.apyr.us) for a Markus pod.
5. **DNS** — Route 53 public hosted zone for the publication domain; comment NS
   records for the registrar; attach the apex in Amplify domain management.
6. **CI invariants** — repo-committed Markdown; `markus convert` **without**
   `--allow-html` for static Markus builds.

Example domain: **pilobol.us** (publication **Pilobolus**, git repo
`AnthusAI/Pilobol.us`). The old spelling `pilobil.us` was a typo — do not create
that zone.

## Static Markus path (amplify-static, legacy reader)

Used by sites that still have an Amplify reader app. A site on the S3
projection has no build: pages are written by the projection Lambda and the
rest of this section does not apply to it.

Typical publication repo layout:

```text
amplify.yml              # WEB platform; no backend phase
web/
  build.py               # markus convert --fragment --no-css; wraps HTML shell
  content/               # Markdown sources (committed)
  css/                   # Site theme over vendored Markus CSS
  dist/                  # Build output (gitignored; CI artifact)
```

Markus install for Amplify CI (not on PyPI today):

```yaml
pip install "git+https://github.com/AnthusAI/Markus@v0.7.0"
```

See the static template for the full `amplify.yml`.

### Real 404s for missing pages

(Amplify reader only. On the S3 projection the same result comes from
CloudFront error responses; see [The 404 page and its headers](#the-404-page-and-its-headers).)

Redirects and the not-found page are **Amplify app config** (`customRules`),
not part of `amplify.yml`. Measured on Amplify `WEB` apps (PPY-fdb5e9):

| `customRules` catch-all `/<*>` -> `/404.html` | Missing page |
|---|---|
| none | HTTP 404 with an **empty body** (Amplify does not serve `404.html` by itself) |
| status `404` | **302 -> `/404.html` (200)**: dead URLs look alive to crawlers. Do not use. |
| status `404-200` | **HTTP 404 with the `404.html` body at the requested URL.** Use this. |

Despite the name, `404-200` is the only setting that gives a true 404 with the
custom page. Keep the catch-all **last**, after any 301 rules. The build must
emit `404.html` at the artifact root. A missing path without a trailing slash,
or ending in `.html`, first gets Amplify's own 301 to the directory-style URL,
then the 404. Verify with a random missing path (expect 404 and the custom
body), for example Anth.us-web `bin/check-404.py <base-url>`.

The `amplify-app-shell` template sets this catch-all (`/<*>` -> `/404.html`,
`404-200`) on every generated reader app, so a `markus-static` reader must emit
`404.html` at its artifact root.

### Optional reader settings (`site.json` `reader`)

All are optional; omitting them leaves the generated reader unchanged
(a single apex domain setting, the single `/<*>` 404-200 rule, no custom
headers, the fixed export-then-build spec).

| Field | Effect |
| --- | --- |
| `domainPrefixes` | Domain sub-domain prefixes on the reader branch, for example `["", "www"]`. Default `[""]` (apex only). Requires `domainName`. |
| `redirects` | `[{ source, target, status }]` app-level rules (`status` is `301` by default; also `302`, `200`, `404`, `404-200`). Emitted before the 404 catch-all, which stays last. Reset-proof, unlike rules applied after deploy. |
| `customHeaders` | `[{ pattern, headers }]` written to the app's `customHeaders`, for example `**/*.html` with a `Cache-Control` value. |
| `preBuildCommands` | Extra reader `preBuild` commands, run after Python provisioning and before the content export (for example a submodule checkout). |
| `skipContentExport` | `true` omits `papyrus system content export-published` for a reader that builds from its own repo content. |

## SSR Pretext path (amplify-ssr)

Papyrus itself: Next.js + Amplify Gen 2 backend (`ampx pipeline-deploy`),
artifacts under `.next/`, platform `WEB_COMPUTE`. Reader traffic hits AppSync
at request time. **Do not copy this `amplify.yml` onto a Markus static pod.**

Pretext sites (and the staging app) ship `amplify_outputs.json` into the SSR
bundle: the generated build spec copies it to `.next/amplify_outputs.json` AFTER
`npm run build` (the build recreates `.next/`), and the runtime finds it there
when the checkout-root copy is absent. Do not set `PAPYRUS_AMPLIFY_OUTPUTS` in
`.env.production`: `next build` loads that file and reads the path during page
data collection, before the copy exists, which fails the build.

## One-time GitHub App connection per app

The app shell (`@anthusai/papyrus/infra`, driven by the publication's
`infra/site.json`) creates Amplify apps with no repository and no access token.
Amplify only builds from GitHub after the **Amplify GitHub App** is connected
to each app. This is a console step: there is no API for the handshake. It
replaces the old PAT in Secrets Manager (`amplify/github-app-token`); delete
that secret once every app is connected.

Per app (`<siteId>-cms`, then `<siteId>-reader` for static sites):

1. Record the app's state first: `aws amplify get-app --app-id <id>` and note
   `platform`, `iamServiceRoleArn` and `computeRoleArn`.
2. AWS Console, **AWS Amplify**, **All apps**, choose the app.
3. **Hosting** (or the **Connect repository** banner), **Connect repository**.
4. Choose **GitHub**, **Continue**.
5. In the GitHub pop-up, **Install & authorize** the **AWS Amplify** GitHub App
   for the `AnthusAI` organization, with access to only the site's repository.
6. Back in Amplify pick repository `AnthusAI/<repo>` and branch `main`, **Next**.
7. The wizard asks for a service role and build settings. The template already
   set both, so do **only** the GitHub connection: if it offers to create a new
   service role, choose the existing template role (named like
   `amplify-app-shell-<siteId>-AmplifyServiceRole...`) instead. **Save and deploy**.
8. Run `aws amplify get-app --app-id <id>` again and compare (see below).
9. If the stack has `cms.staging` enabled and the `staging` branch is missing,
   add it under **Hosting**, **Branches**, **Connect branch**.

Record the date in the site's runbook.

### Verify and repair after connecting

Connecting a repository to a repo-less app works and keeps the same app id; the
repository, a service role and a first build are set (proven 2026-10-06, the
build succeeded). Two side effects were observed, so always diff `get-app`
before and after:

- **Platform flip.** The console runs framework auto-detection on the repository
  and changed the CMS app's `platform` from `WEB_COMPUTE` to `WEB` when the repo
  was README-only. A real Next.js repository should detect as `WEB_COMPUTE`, but
  verify. Fix:

  ```bash
  aws amplify update-app --app-id <id> --platform WEB_COMPUTE
  ```

  The reader app stays `WEB`.
- **Service role replaced.** The console created a new role
  (`amplifyconsole-backend-role`, `AdministratorAccess-Amplify`) and attached it
  to the app. The CMS app needs the template's role (`AdministratorAccess`, for
  `ampx pipeline-deploy`) and the reader app its least-privilege role. If
  `iamServiceRoleArn` changed, restore the value you recorded before connecting
  (the template's role is also listed by
  `aws cloudformation describe-stack-resources --stack-name amplify-app-shell-<siteId>`):

  ```bash
  aws amplify update-app --app-id <id> --iam-service-role-arn <template service role arn>
  ```

  Re-deploying the app-shell stack also restores it, but only if CloudFormation
  sees drift, so prefer the explicit command. Delete the stray
  `amplifyconsole-backend-role` once nothing uses it.

- **Branches recreated, environment variables lost.** The console flow deleted the
  stack's `main` and `staging` branches and recreated only `main`, with no
  environment variables (observed 2026-10-06 on the Pilobol.us CMS). Without
  `PAPYRUS_COGNITO_DOMAIN_PREFIX` and `PAPYRUS_OAUTH_REDIRECT_URLS` the backend build
  creates no Cognito domain and the CMS login fails with "oauth param not
  configured". `PAPYRUS_OAUTH_REDIRECT_URLS` may list bare origins: the backend adds the
  `<origin>/newsroom` and `<origin>/` callback and logout variants itself, newsroom
  first (no `/newsroom` on a CMS-only host with `newsroomBasePath: ""`), and the
  template validation accepts an origin with or without a path. Check with
  `aws amplify list-branches --app-id <id> --query 'branches[].[branchName,environmentVariables]'`.
  CloudFormation does not see this as drift. Recreate the `staging` branch first
  (**Hosting**, **Branches**, **Connect branch**), then deploy the stack with a change
  to the branch variables so CloudFormation rewrites them on both branches.

Run these with the profile and region from `AGENTS.local.md`. Domains and the
staging branch are optional in `site.json`, so an app can be stood up and proven
on its default `amplifyapp.com` URL first and given domains later (see
[Custom domains and Route 53](#custom-domains-and-route-53)).

### Build timeout

Amplify stops a build job after 30 minutes unless the app has a `_BUILD_TIMEOUT` environment variable (whole minutes, 5 to 120; AWS Amplify Hosting user guide, "Troubleshooting build issues"). CloudFormation has no other property for it. Because the backend deploy runs in the build, a large schema release can need more than 30 minutes: Machines on Machines job 107 was stopped at 30 minutes with no error in the log while the backend CloudFormation update was still running (the update itself took 54 minutes).

The app shell sets `_BUILD_TIMEOUT` on the Amplify app (`AWS::Amplify::App` `EnvironmentVariables`, so every branch gets it; no branch sets its own, which would override it) from the `cms.buildTimeoutMinutes` setting of `site.json`: a whole number from 5 to 120, default 120. Anything else fails validation and names the range. The pieces that depend on the limit read the same one: `papyrus-infra backend-deploy` leaves 10 minutes of the timeout for the rest of the build and never plans past the 50 minute credential ceiling (`deployMinutes` = min(timeout, 50) less 10; cost-tag waves start only if they fit in the rest), `.github/workflows/amplify-deploy.yml` has a job limit of 135 minutes by default (the 120 minute maximum plus 5 for the job to start plus 10 for the steps around the wait) and ends its wait 10 minutes before that limit (GitHub expressions have no arithmetic, so the one input is the job limit), and the GSI ledger check limits how many index creations one release may hold (docs/releasing.md, "The release budget"). A site that lowers the setting must pass a `timeout-minutes` and use a budget to match.

**The timeout is not the real ceiling.** The build's AWS credentials last one hour (the build role's MaxSessionDuration is 3600, and CDK's deploy role is assumed from them, a role chain AWS caps at 1 hour), so no deploy may run past 50 minutes whatever the build timeout. Shipped's Amplify job 135 (2026-12-03) ran CloudFormation for 78 minutes under a 120 minute `_BUILD_TIMEOUT`; at 60 minutes the build failed with `ExpiredToken` and the front end was never deployed. Raising `cms.buildTimeoutMinutes` therefore does not make big backend releases finish; the GSI ledger check and `backend-deploy` split them to fit 50 minutes instead.

Rolling it out: the value is applied by the pipeline-run app-shell deploy, nothing by hand. On an existing site the app-shell stack update is a CloudFormation Modify of the `AWS::Amplify::App` (its `EnvironmentVariables` gain `_BUILD_TIMEOUT`; the app has none today), not a replacement: the app id, domain, branches and compute role stay. The first build after it can run beyond 30 minutes. Amplify's documentation does not say which job phases the timeout covers; job 107 ended at exactly 30 minutes of wall time from the job start, so treat it as the whole job. Two old aws-amplify GitHub issues report builds that still timed out with the variable set to 120 or more; check the first long backend release on a site after the change.

Rules and examples: `infra/amplify-app-shell/features/build-timeout.feature`.

### Python 3.12 in Amplify builds

The Amplify AL2023 build image defaults to Python 3.10 (per AWS docs; not yet
verified on a real build), and `papyrus-newsroom` needs 3.12. Generated build
specs that run Python install `uv`, then `uv python install 3.12`,
`uv venv --python 3.12 .venv` and
`uv pip install --python .venv "papyrus-newsroom[markus]==<papyrusVersion>"`.
The uv cache is kept under `.uv-cache/` and listed in the spec's cache paths.

## CI access without keys

GitHub Actions in a publication repo reaches AWS with GitHub OIDC: no AWS
access keys or tokens are stored anywhere. Two pieces:

0. **Shared-stack pipeline roles, once per AWS account** (a person runs the one-time setup, `infra/pipeline/bootstrap.sh --approver-only`, which can also create the account's GitHub OIDC provider with `--create-oidc-provider`; later changes to the roles are merged, planned, checked automatically and applied in GitHub by the `role-stack-deploy` workflow, never run by hand). Required before any shared stack deploys: [infra/pipeline/README.md](../infra/pipeline/README.md#changing-the-pipeline-roles-merge-and-the-automatic-check-applies). If you use that, the provider below is already handled for the account.
1. **Account-level provider, once per AWS account** (`GithubOidcProviderStack`
   in `@anthusai/papyrus/infra`). Run `aws iam list-open-id-connect-providers`
   first. If `token.actions.githubusercontent.com` is listed (account
   `335163751677` already has it), do **not** deploy the stack: a second
   provider for the same URL fails, and site roles only reference the provider
   by ARN. If it is missing, a human deploys it once:
   `npx papyrus-infra synth --account-stack github-oidc` then
   `cdk deploy -a cdk.out GithubOidcProviderStack` with `AWS_PROFILE=legacy`.
2. **Per-site role** `<siteId>-github-ci`, created by the app-shell stack when
   `infra/site.json` has a `github` block:
   `{ "owner": "AnthusAI", "repo": "<repo>", "branches": ["main", "staging"], "ciCanDeployInfra": false }`
   (`branches` defaults to `main` and `staging`; no wildcards are accepted).
   The trust policy allows only `repo:<owner>/<repo>:ref:refs/heads/<branch>`
   for those branches with audience `sts.amazonaws.com`, session limit 1 hour.
   Permissions: the same authoring statements as the `<siteId>-papyrus-authoring`
   role (see "Authoring role and the CLI" below: `appsync:GraphQL` on Query and
   Mutation fields, `media/*` and `preview/*` object access in the site's
   storage bucket, `amplify:StartJob/ListJobs/GetJob/ListBranches` on the site's
   apps), `sts:GetCallerIdentity`, and `cloudformation:*` on the
   `amplify-app-shell-<siteId>` stack only when `ciCanDeployInfra` is true.
   There is no SSM or secret access. The role ARN is the `GithubCiRoleArn`
   stack output.

Do not use GitHub environments in these workflows: environment-scoped jobs
emit `repo:<owner>/<repo>:environment:<name>` as the subject, which the role
does not trust.

```yaml
permissions: { id-token: write, contents: read }
steps:
  - uses: aws-actions/configure-aws-credentials@7474bc4690e29a8392af63c5b98e7449536d5c3a # v4.3.1
    with: { role-to-assume: arn:aws:iam::335163751677:role/<siteId>-github-ci, aws-region: us-east-1 }
  - run: aws amplify start-job --app-id <id> --branch-name main --job-type RELEASE
```

Prove a role with `scripts/verify-oidc-role.sh <role-arn> <app-id>` from a
throwaway workflow on a listed branch (allowed: `amplify list-jobs`; denied:
`iam list-users`), and confirm a run from an unlisted branch fails at the
assume-role step.

## Which account hosts a site

A site whose product has a dedicated AWS account is hosted in that account, not in `papyrus-production`
(`712236451410`): Apricity in `apricity-production` (873363353715), Auritus in `auritus-production`
(961068435042), Kanbus in `kanbus-production` (494166748521), Cyclotron and Prospectus in
`cyclotron-production`, Chattic.us in `chatticus-production`. Publication bucket, CloudFront, certificate,
pipeline and CodeConnections connection all live there; only DNS validation and alias records may be written
cross-account into the zone's own account. Sites that belong to the Papyrus platform itself (Shipped,
Distinctive, Pilobol.us, Anth.us, Threat Intelligence, p.apyr.us) are the ones hosted in `papyrus-production`. A site names its account in the deploy environment (`PAPYRUS_AWS_ACCOUNT_ID`, see [AWS identifiers outside Git](#aws-identifiers-outside-git)) or, for sites not yet migrated, in `infra/site.json` under `aws.accountId`; the app-shell stack deploys there and nowhere else.
A new CodeConnections connection is created PENDING and needs a one-time console approval by a human
(Developer Tools, Settings, Connections, Update pending connection) before its pipeline can run.

## Deploying the app-shell stack from a checkout

`infra/amplify-app-shell` is the CDK app behind `papyrus-infra`'s stack. An infra change is always shown and confirmed on purpose: there is no unattended or `--yes` deploy from a checkout. From the site's repository, after `npm ci`:

```
export PAPYRUS_AWS_ACCOUNT_ID=<12-digit account id>
python $PAPYRUS/infra/pipeline/stack_deploy.py app-shell-local --site infra/site.json --stack-name <stack name> --profile <profile>
```

`$PAPYRUS` is a clean checkout of Papyrus at the release tag you pin. The command checks the account and that the checkout is current and pushed, synthesizes, refuses anything but the one expected stack, has the CDK create the change set without executing it, prints it as a table, refuses a Remove or Replace that `allowed-changes.json` does not list, and then executes it with no prompt. The steps, the operator's rights and the order in a first deployment are in [docs/account-pipeline.md](account-pipeline.md#the-app-shell-by-hand). To only look at the diff, from `infra/amplify-app-shell`: `SITE=infra/site.json AWS_PROFILE=<profile> npm run diff` (read-only); `npm run deploy` there refuses and points at the command above.

`SITE` is the path to the site's own `infra/site.json`. The stack deploys to the account named by `PAPYRUS_AWS_ACCOUNT_ID` (a 12-digit id in the environment, not in a file) and the region in the file's `aws` block:

```
export PAPYRUS_AWS_ACCOUNT_ID=111122223333
```

```json
"aws": { "profile": "papyrus-production", "region": "us-east-1" }
```

`aws.permissionsBoundaryName` is optional: the name of the permissions boundary managed policy that the account's narrowed execution policy creates (`<prefix>-boundary`, [docs/account-pipeline.md](account-pipeline.md#narrowed-execution-policy)). When it is set, every IAM role of the app shell and of the private chat stack carries it, and the stack sets `PAPYRUS_PERMISSIONS_BOUNDARY_NAME` on the CMS Amplify app so the backend build puts the same boundary on every role it creates. Absent, nothing changes. It is a policy name, not an ARN (no account id in Git); an empty or invalid value fails validation.

An `aws.accountId` still in `site.json` is a fallback and works as before; when `PAPYRUS_AWS_ACCOUNT_ID` is set it wins. There is no default account and no `CDK_DEFAULT_ACCOUNT` or `CDK_DEFAULT_ENV` override: with neither, the deploy fails with `does not say where it deploys` and names `PAPYRUS_AWS_ACCOUNT_ID`. Point `AWS_PROFILE` at credentials for that account; CDK refuses to deploy if they belong to another one. `TS_NODE_TRANSPILE_ONLY` is not needed: `npm run build` type-checks the app and CI runs it.

## AWS identifiers outside Git

LeftBlock blocks AWS account ids and resource ids in commits (`leftblock-aws-account-id`, `leftblock-aws-resource-id`). A site repository therefore holds none of them. Every place that used to read a literal now reads a value from somewhere that is not Git, and keeps the literal as a fallback so an unmigrated site behaves exactly as before. **A value from the environment always wins over a literal; with neither, the command fails and names the variable.**

One pattern:

| Where it runs | Where the value lives | Names |
| --- | --- | --- |
| GitHub Actions workflows | repository **variables** (Settings, Secrets and variables, Actions, Variables). Variables, not secrets: they only need to stay out of Git | `AWS_ACCOUNT_ID`, `AMPLIFY_APP_ID` |
| Amplify builds and backend synthesis (`amplify.yml`, `postinstall`, `papyrus.config.ts`, `ampx`) | Amplify **branch environment variables** | `PAPYRUS_AMPLIFY_APP_ID`, `PAPYRUS_COMPUTE_ROLE_ARN` (both set by the app-shell stack) |
| Operator tooling and the app-shell CDK app (`cdk synth -c site=`, `papyrus-infra`, `papyrus system site set-google-secrets`, the knowledge-run stack) | the shell or CI environment | `PAPYRUS_AWS_ACCOUNT_ID`, `PAPYRUS_PROSPECTUS_ACCOUNTS_API_STAGE_ARN` |

None of these reaches a browser bundle: they are read at deploy, build and synth time only, and none is `NEXT_PUBLIC_`.

| Variable | Read by | Replaces |
| --- | --- | --- |
| `PAPYRUS_AWS_ACCOUNT_ID` | `resolveDeployEnvironment` (`bin/app-shell.ts`, the knowledge-run app), `papyrus-infra synth` and `deploy` (verified against the credentials before `deploy` starts: a mismatch deploys nothing), `papyrus system site set-google-secrets` (asserted with STS before any read or write; `--account` still wins) | `aws.accountId` in `infra/site.json`, and `--account` in a `postinstall` |
| `PAPYRUS_PROSPECTUS_ACCOUNTS_API_STAGE_ARN` | `parseSiteConfig` | `cms.prospectusAccountsApiStageArn` |
| `PAPYRUS_AMPLIFY_APP_ID` | the `deploy` and `deploy-edge` guards of `papyrus-infra`; an `amplify.yml` guard such as `test "$AWS_APP_ID" = "${PAPYRUS_AMPLIFY_APP_ID:?...}"` | the literal after `--only-app-id`, and the literal in an `amplify.yml` guard. The app-shell stack sets it on its own production and staging branches, so it needs no manual step on a site that redeploys the stack |
| `PAPYRUS_COMPUTE_ROLE_ARN` | the `reader-steering` and `newsletter` plugins | `computeRoleArn` in `papyrus.config.ts`. Set by the app-shell stack on its branches |
| `PAPYRUS_EDGE_DISTRIBUTION_ARN` | `publication` resolution in the site backend | `publication.edgeDistributionArn` in `papyrus.config.ts`. Not derivable (the edge stack is separate). Every site today writes `edgeDistributionArn` in its own `papyrus.config.ts` and sets no branch variable; the variable is an optional override that wins when set, for a site that wants the ARN out of Git. If you do set it, note that a stack deploy rewrites a branch's whole variable list, so the stack carries it through only from the environment it deploys in (the branch's own variable in the Amplify build; export it yourself for a deploy from a checkout) |
| `vars.AWS_ACCOUNT_ID`, `vars.AMPLIFY_APP_ID` | the deploy workflow caller | the role ARN and `app-id` literals in `.github/workflows/deploy.yml` |

Account ids that can be derived are not configured at all: the stack uses `${AWS::AccountId}` and its own outputs for everything it creates, which is why the two stack-set variables above need no manual setting.

### The owning-app guard fails closed

`papyrus-infra deploy` and `deploy-edge` run in every Amplify build of the repository and deploy only from the app and branch that own the stack. The owning app is `PAPYRUS_AMPLIFY_APP_ID` when set, otherwise the value after `--only-app-id`. A site that passes `--only-app-id` has opted in to the guard; if the value is empty (`--only-app-id "$PAPYRUS_AMPLIFY_APP_ID"` with the variable unset) the build **fails** and deploys nothing, rather than lifting the guard. Outside an Amplify build nothing is evaluated, so a local `npm install` still works. A `postinstall` with neither the flag nor the variable has no guard, as before.

For the same reason, an Amplify app that builds this repository but does not own the stack (a second app, for example a reader app) must also have `PAPYRUS_AMPLIFY_APP_ID` set, to the owning app's id; otherwise its build fails at the guard. The same holds for an `amplify.yml` guard written with `${PAPYRUS_AMPLIFY_APP_ID:?...}`.

### Migration recipe

Every step is additive until the last one, so the build never breaks: **set the variables first, change the code that reads them second, delete the literal last**, one site at a time, a release after the Papyrus version that has this feature (the feature is in the version that contains this section; bump `@anthusai/papyrus` and `papyrusVersion` first, as in [Deploy on merge to main](#deploy-on-merge-to-main), in the same change as step 2 below, because an older pin ignores the variables).

1. **Variables (no code change).**
   - GitHub repository variables `AWS_ACCOUNT_ID` and `AMPLIFY_APP_ID` (`CmsAppId` output).
   - Amplify branch variables on the owning app's production branch (and on any other app that builds the repository): `PAPYRUS_AMPLIFY_APP_ID`. Redeploying the app-shell stack sets this and `PAPYRUS_COMPUTE_ROLE_ARN` on its own branches, and replaces the branch's variables with the stack's, so do it in the one deploy that carries the version bump. A site that keeps the edge distribution ARN in `papyrus.config.ts` (every site today) needs nothing here; one that moves it to the `PAPYRUS_EDGE_DISTRIBUTION_ARN` branch variable must also export it in the shell when it deploys the stack from a checkout.
   - Your shell or CI: `PAPYRUS_AWS_ACCOUNT_ID` (and `PAPYRUS_PROSPECTUS_ACCOUNTS_API_STAGE_ARN` for a site with reader features) wherever you run `cdk`, `papyrus-infra` or `papyrus system site set-google-secrets`.
2. **Code that reads them** (one pull request per site, with the version bump):
   - `.github/workflows/deploy.yml`: replace `app-id: <literal>` and `role-to-assume: <literal arn>` with `app-id: ${{ vars.AMPLIFY_APP_ID }}`, `aws-account-id: ${{ vars.AWS_ACCOUNT_ID }}` and `role-name: <siteId>-github-deploy`.
   - `amplify.yml`: replace `test "$AWS_APP_ID" = "<literal>"` with `test "$AWS_APP_ID" = "${PAPYRUS_AMPLIFY_APP_ID:?set PAPYRUS_AMPLIFY_APP_ID on this Amplify branch}"`.
   - `package.json` `postinstall`: replace `--only-app-id <literal>` with `--only-app-id "$PAPYRUS_AMPLIFY_APP_ID"` and delete `--account <literal>`.
   - `papyrus.config.ts`: delete `computeRoleArn` (plugins read `PAPYRUS_COMPUTE_ROLE_ARN`) once the branch variable exists; keep `edgeDistributionArn` here unless the site has chosen the `PAPYRUS_EDGE_DISTRIBUTION_ARN` branch variable. If `computeRoleArn` is the only setting a plugin still needs, keep the plugin entry as the plain name.
   - `infra/site.json`: delete `aws.accountId` and, for Shipped, `cms.prospectusAccountsApiStageArn`. Keep `aws.region`, `aws.profile`.
3. **Verify**, then delete literals you kept as insurance (GitHub variables are visible in the workflow run; Amplify shows the branch variables in the console). Check the next merge: the workflow started a job, the build ran the guard (`papyrus-infra deploy: ... does not own the stack, skipping` in a non-owning app, a deploy in the owner), and `papyrus system site check-google-secrets` still asserts the account.
4. **Roll back** by putting the literal back; it wins only when the variable is unset.

Per site:

| Site | GitHub variables | Amplify branch variables | Environment for operators | Literals to delete |
| --- | --- | --- | --- | --- |
| Pilobolus | `AWS_ACCOUNT_ID`, `AMPLIFY_APP_ID` | `PAPYRUS_AMPLIFY_APP_ID` on every app that builds the repository | `PAPYRUS_AWS_ACCOUNT_ID` | `--only-app-id` and `--account` values in `package.json` `postinstall`; `aws.accountId`; the role ARN and app id in `deploy.yml` |
| Shipped | `AWS_ACCOUNT_ID`, `AMPLIFY_APP_ID` | `PAPYRUS_AMPLIFY_APP_ID`, `PAPYRUS_COMPUTE_ROLE_ARN` | `PAPYRUS_AWS_ACCOUNT_ID`, `PAPYRUS_PROSPECTUS_ACCOUNTS_API_STAGE_ARN` | `computeRoleArn` (two places) in `papyrus.config.ts`; `aws.accountId` and `cms.prospectusAccountsApiStageArn` in `site.json`; the role ARN and app id in `deploy.yml`; the app id in the OAuth redirect list is a hostname, handled separately (below) |
| Anth.us | `AWS_ACCOUNT_ID`, `AMPLIFY_APP_ID` | `PAPYRUS_AMPLIFY_APP_ID` | `PAPYRUS_AWS_ACCOUNT_ID` | the `test "$AWS_APP_ID" = ...` literal in `amplify.yml`; `aws.accountId`; the role ARN and app id in `deploy.yml` |

Anth.us is the live site: do its steps in the order above, with variables set and verified on the branch before the pull request that removes literals, and without a second deploy. A literal that is part of a URL (an `https://main.<appId>.amplifyapp.com/` entry in `PAPYRUS_OAUTH_REDIRECT_URLS`, or `PAPYRUS_SITE_PUBLIC_URL` built from `$AWS_APP_ID`) is not read by this feature: build it from `$AWS_APP_ID` in the build command, or leave it for the separate clean-up.

## Response headers of a reader distribution

A distribution the site backend creates (`publication.distribution.create`) sends the same response headers on every page and machine file: `Strict-Transport-Security: max-age=31536000` (no subdomains, no preload), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, a `Permissions-Policy`, and `Content-Security-Policy: frame-ancestors 'self' <origins>`. There is no `X-Frame-Options`, because the newsroom draws reader pages in a frame for previews; name the newsroom's origin in `publication.headers.frameAncestors`; a site that lists none takes the https origins of its sign-in return addresses (the newsroom among them), and a site with neither sends no `frame-ancestors` at all and the build warns. The content policy is sent as `Content-Security-Policy-Report-Only` until a site sets `publication.headers.contentPolicy` to `enforce`; `publication.headers.contentPolicySources` adds hosts to it. A site behind an edge distribution of its own (`edgeDistributionArn`, or a hand-run template under `infra/edge`) gets these headers from that edge, not from this setting.

## Automated Papyrus bumps

A public Papyrus site gets "chore: bump Papyrus to X" pull requests from one reusable workflow, `.github/workflows/bump-consumer.yml`, run by [`infra/pipeline/bump_consumer.py`](../infra/pipeline/bump_consumer.py). The site calls it from a short scheduled workflow:

```yaml
name: Bump Papyrus
on:
  schedule: [{ cron: "17 6 * * *" }]
  workflow_dispatch:
permissions: { contents: write, pull-requests: write, actions: write }
jobs:
  bump:
    uses: AnthusAI/Papyrus/.github/workflows/bump-consumer.yml@main
    with:
      base: develop          # the site's integration branch (`main` for a site with no develop)
      ci-workflow: deploy.yml # the site's CI workflow, which must list `workflow_dispatch:` under `on:`
```

* **Target.** The newest version published on both PyPI and npm. Nothing is opened when the site is current or a bump pull request for that version is already open; older open bump pull requests are closed as superseded.
* **Pins.** The current pin is `papyrusVersion` in `infra/site.json`. Every tracked line that names Papyrus and that exact version is rewritten (package files, requirements, README, docs, tests); other versions on such lines are history and stay. Both lockfiles are refreshed with `npm install --package-lock-only`. When the site's `amplify.yml` is exactly what `papyrus-infra print-buildspec --site infra/site.json --app APP` prints at the current pin (`cms-production`, `cms-staging` or `reader`), it is regenerated with the new version's `papyrus-infra` (through `npx --package @anthusai/papyrus@X`), because a release can change the spec beyond the pin; a hand-written spec is only re-pinned. npm can take a few minutes to serve a version it has just published, so before regenerating the bump waits until `npm view @anthusai/papyrus@X version` returns it (up to 5 minutes, checking every 10 seconds; any npm error other than not-found stops it at once). If the new `papyrus-infra` still cannot print the spec, the bump fails with that command's own error output.
* **Staged bumps.** A deploy can add only one DynamoDB index to a table. The script compares the model indexes in `amplify/` at the two release tags; when any existing table would gain or lose more than one, the pull request is a draft whose body names the tables. Bump release by release in that case.
* **Checks.** Pull requests and pushes made with `GITHUB_TOKEN` start no workflows, so the job dispatches the site's `ci-workflow` on the bump branch; the checks attach to the pull request head. No secret is involved. The repository setting "Allow GitHub Actions to create and approve pull requests" must be on.
* **Merges itself once green.** A bump pull request that is not a draft gets auto-merge (`gh pr merge --auto --squash`) as it is opened, so it merges when the checks the integration branch requires pass. It needs the repository setting "Allow auto-merge" and at least one required status check on the integration branch (a ruleset or branch protection); GitHub's auto-merge waits for required checks only, so with none the script leaves the pull request for a person and says so. A draft (a staged bump) is never set to merge. Merging into `develop` builds nothing; the release to `main`, which deploys, has its own workflow in the site (see the site's `release-pr.yml`). The schedule only runs from the repository's default branch.

## Backend synth check in a site's CI

`npx papyrus-infra backend-synth` synthesizes the site's Amplify backend the way `papyrus-infra backend-deploy` does in the build, without deploying and without AWS credentials, and exits non-zero on any synth or assembly error. A site runs it on pull requests so a backend that cannot synthesize (for example a CDK construct written into the Amplify outputs, which fails with "Converting circular structure to JSON") fails the pull request, not the Amplify build.

* **What it runs.** `amplify/backend.ts` is loaded with the site's own `tsx`, `@aws-cdk/toolkit-lib` and `@aws-amplify/platform-core`, with the CDK context ampx sets, and the toolkit validates the assembly. It runs twice, each in its own process: once for the release (no cost tag wave) and once with `PAPYRUS_COST_TAG_WAVE=all`, the two kinds of pass `backend-deploy` makes. The app id and branch are placeholders (`AWS_APP_ID` and `AWS_BRANCH` win when set).
* **The environment.** The backend reads its features from the build's environment (MCP, the always-on feeds, email). The command synthesizes the site's app shell from `infra/site.json` offline and sets the variables it puts on the Amplify app and branch; a value CloudFormation would assign becomes a placeholder (a well formed one for an ARN). A variable already in the environment wins.
* **Python bundling.** The backend bundles its Python functions with pip, which needs network access but not Docker. Set `PAPYRUS_BUNDLE_CACHE_DIR` to a directory the CI cache keeps, keyed by the Papyrus pin, and a run installs nothing it installed before.
* **When to run it.** Only when a change can matter: the pin, `infra/`, `amplify/`, the package files and the site config, and every release pull request. A workflow that always triggers and decides in a first job (a skipped job counts as passed for a required check) can be a required check; a `paths:` filter on the workflow cannot, because a pull request that matches no path never reports it. [Machines on Machines' `backend-synth.yml`](https://github.com/AnthusAI/Machines-on-Machines/blob/develop/.github/workflows/backend-synth.yml) is the pattern.

## Deploy on merge to main

(Anchor kept for old links; the deploy is the **release**.) Merging a pull request into a site's `develop` builds nothing in Amplify; develop and verify on the local dev server. A release, which is `develop` merged into `main`, always deploys, with no manual step. Release once or twice a day; an extra release needs Ryan's say-so. How depends on whether the site's
repository is public, because GitHub Actions minutes are free for public repositories and not
for private ones.

| Repository | CI | CD (the deploy) |
| --- | --- | --- |
| Public | GitHub Actions runs the repo's tests and build | A green push to `main` makes the same workflow start the Amplify job through GitHub OIDC and wait for it. No keys are stored anywhere. Amplify's own auto-build is **off** on the production branches |
| Private | None in Actions (zero minutes) | All in AWS: Amplify's own repository-connected auto-build, or CodePipeline/CodeBuild fed by CodeConnections |

Public sites get everything from the app shell, so a new site needs no extra infrastructure:

1. **The role.** Unless `site.json` sets `"autoDeploy": false`, the stack creates
   `<siteId>-github-deploy` (output `GithubDeployRoleArn`). Its trust policy is the GitHub OIDC
   provider, audience `sts.amazonaws.com`, subject exactly
   `repo:<owner>/<repo>:ref:refs/heads/main` (the repository comes from `github` or, without
   it, from `repository`; a renamed repository must be updated in `site.json`, because the
   OIDC subject carries the repository's current name). Most of our repositories use GitHub's
   **immutable subject**, `repo:<owner>@<ownerId>/<repo>@<repoId>:ref:refs/heads/main`: check
   with `gh api repos/<owner>/<repo>/actions/oidc/customization/sub`
   (`use_immutable_subject`). Set `github.ownerId` and `github.repoId` (the numeric ids from
   `gh api repos/<owner>/<repo> -q .id` and `.owner.id`) in `site.json` and the roles trust both
   forms; without the ids an immutable-subject repository fails at the assume-role step. Its only permissions are
   `amplify:StartJob` and `amplify:GetJob` on `apps/<appId>/branches/main/jobs/*` of the site's
   app (and the reader app of a `markus-static` site). It is separate from the broader
   `<siteId>-github-ci` role, which stays optional.
2. **Auto-build off.** The same stack sets `enableAutoBuild: false` on the production branches
   so nothing builds twice. Staging branches keep their own setting.
3. **The workflow.** Copy
   [`infra/amplify-app-shell/examples/deploy-on-merge.workflow.yml`](../infra/amplify-app-shell/examples/deploy-on-merge.workflow.yml)
   to `.github/workflows/deploy.yml`, replace its CI steps with the repository's own checks and
   pass the app id and account from the repository variables `AMPLIFY_APP_ID` and `AWS_ACCOUNT_ID` (see [AWS identifiers outside Git](#aws-identifiers-outside-git)); no id goes in the file. Its `deploy` job calls the reusable
   workflow `AnthusAI/Papyrus/.github/workflows/amplify-deploy.yml`, which assumes the role,
   runs `aws amplify start-job --job-type RELEASE --commit-id <the merged sha>` and polls
   `get-job` until it succeeds or fails. The Amplify job therefore records the real commit id,
   and a failed build fails the workflow. Do not put the job in a GitHub environment: the role
   trusts the branch subject only.
4. **The OIDC provider** is account-global. `aws iam list-open-id-connect-providers` must list
   `token.actions.githubusercontent.com` (see [CI access without keys](#ci-access-without-keys));
   create it once with `GithubOidcProviderStack` only when the account lacks it.

Rolling out to an existing site: bump `@anthusai/papyrus` and `papyrusVersion` to the release
that has this feature **in the same change** as the workflow. The production build runs
`papyrus-infra deploy`, so a build on an older pin would redeploy the old template and remove
the role. After the stack has the role, the first release to `main` is the proof: the workflow
run shows the job id, and `aws amplify list-jobs` shows the merged commit id.

Private sites set `"autoDeploy": false` (no role, Amplify auto-build stays on), or use
CodePipeline. A private site's app-shell stack that was deployed before this setting existed
(for example `prospectus-web-cms`) must get `autoDeploy: false` before its next deploy, or its
auto-build stays off and nothing builds. If a repository-connected Amplify app answers the push webhook but starts no
job, check that the branch has `enableAutoBuild` true, that exactly one Amplify app is
connected to the repository branch, and CloudTrail for the `amplify.amazonaws.com` webhook
events before replacing it with a pipeline.

### A check of the live site after each deploy

A deploy that finishes is not yet a site that works for readers. `AnthusAI/Papyrus/.github/workflows/live-site-check.yml` is a reusable workflow a site calls as the last job of its deploy: it reads the pages the site names from their public addresses and fails the run when one does not answer 200 with HTML, when a Story page does not end with the marker of the version it was rendered from, or when a response header the site requires is missing. It only reads: every request is a GET with no credentials, and the job holds no cloud role and no secret. The pages, Story pages and required headers are the site's own settings (inputs `origin`, `pages`, `story-pages`, `required-headers`); the workflow's header shows a caller. The same check runs from a checkout with `python infra/pipeline/check_live_site.py --origin https://news.example --story-page /articles/...`.

### Actions are pinned to commits

Every action a Papyrus workflow runs from outside this repository is named by a full commit, with its version in a trailing comment, never by a tag or a branch its owner can move (`src/papyrus_content/workflow_action_pins_test.py` refuses anything else). To raise one, take the commit of the new version's tag from the action's own repository and change the commit and the comment together.

### Private sites: the LeftBlock receipt gate

Branch protection is not available on our private repositories, so the enforcement point is the
deploy. A private site opts in with a `ci` section in `site.json`:

```json
"autoDeploy": false,
"ci": { "gate": "leftblock-receipt", "statusContext": "leftblock/ci" }
```

The production build then starts with a small shell gate (before `npm ci`) that reads the
`statusContext` commit status for `$AWS_COMMIT_ID` from the GitHub API and exits 1 with
`No LeftBlock CI receipt for <sha>: run `leftblock ci` and push again` unless it is `success`. A
rejected commit costs under a minute of build time. `leftblock ci` (the receipt) posts the status
for the exact commit it tested; merge locally, never with the GitHub merge button, which creates a
commit without a receipt.

- `ci.gate` must be `leftblock-receipt` when `autoDeploy` is false and `actions` when it is true
  (public sites, whose Actions workflow is the gate and whose build spec is unchanged).
- A site without `ci` is unchanged. `requireSignature: true` is not supported yet.
- The stack creates the SecureString `/papyrus/<siteId>/github-status-token` and lets the Amplify
  build service role `ssm:GetParameter` that one parameter. CloudFormation cannot know a GitHub
  token, so after the first deploy replace the generated placeholder once with a fine-grained,
  read-only (commit statuses) token: `aws ssm put-parameter --name /papyrus/<siteId>/github-status-token --type SecureString --overwrite --value ...`.
  The stack adopts it as it is and never overwrites it.

#### The token-free receipt: `ci.receipt: "aws-ssm"`

A site that wants no long-lived key anywhere sets one more key:

```json
"autoDeploy": false,
"ci": { "gate": "leftblock-receipt", "receipt": "aws-ssm" }
```

`ci.receipt` is `github-status` (the default, everything above) or `aws-ssm`, and is only valid with
`gate: leftblock-receipt`. With `aws-ssm`, `leftblock ci` (with `ci.receipt_store: aws-ssm:/papyrus/<siteId>/ci-receipts`
in `.leftblock.yml`) publishes the receipt of the commit it tested as the SSM String parameter
`/papyrus/<siteId>/ci-receipts/<sha>`, a compact JSON with `sha`, `tree`, `result` (`success` or
`failure`) and `finished_at`. It writes it with the operator's own short-lived SSO credentials, so the
operator needs `ssm:PutParameter` on `parameter/papyrus/<siteId>/ci-receipts/*` (an administrator already has it).

- The stack creates **no** `github-status-token` parameter and no generated-secret custom resource for
  the gate (the provider Lambda exists only when another generated secret of the site needs it). It
  grants the Amplify build service role `ssm:GetParameter` on `parameter/papyrus/<siteId>/ci-receipts/*`
  only (statement `ReadCiReceipts`, in the stack's own partition, region and account).
- The first build commands (before `npm ci`) run `aws ssm get-parameter --name /papyrus/<siteId>/ci-receipts/$AWS_COMMIT_ID`
  and pass only when the JSON's `result` is `success` and its `sha` equals `$AWS_COMMIT_ID` (checked with
  `python3`, which the Amplify image has). Otherwise, and when the parameter is missing, the build exits 1
  with the same `No LeftBlock CI receipt for <sha>: run `leftblock ci` and push again`.
- `ci.statusContext` belongs to the GitHub status and is rejected with `aws-ssm`.
- The account execution policy needs no change: the grant is one more IAM statement on the build role,
  created the same way as today's `ReadGithubStatusToken`, and CloudFormation never calls SSM for it.
- The site's committed `amplify.yml` changes (the gate lines), so regenerate it in the site repository
  (`papyrus-infra print-buildspec`, or `python3 scripts/render_amplify_yml.py` where the site has one;
  `--check` must then pass).

**Switching an existing site from `github-status` to `aws-ssm`.** The app-shell change set then
**Removes** the token parameter's custom resource and, when nothing else in the stack generates a secret,
the provider behind it, and Modifies the build role's policy and the Amplify app's build spec. The
deployer (`app-shell-local`) stops on any Remove that is not listed, so the site adds one reviewed file,
`infra/allowed-changes.json`, and passes it with `--allowed infra/allowed-changes.json`:

```json
{
  "allowed": [
    { "stack": "<the stack name>", "logicalId": "GithubStatusTokenParameter3D2F98F8", "change": "Remove",
      "reason": "ci.receipt moved to aws-ssm; the retained SecureString is deleted by hand afterwards." }
  ]
}
```

one entry for each Removed logical id in the change set table (`SecureStringParameterProviderRoleFB100A12`,
`SecureStringParameterProviderRoleDefaultPolicy3BB3D910`, `SecureStringParameterProviderOnEvent2BC7F475`,
`SecureStringParameterProviderframeworkonEventServiceRole84EEBB92`,
`SecureStringParameterProviderframeworkonEventServiceRoleDefaultPolicyF82B71AA` and
`SecureStringParameterProviderframeworkonEvent04786684` for a site with no other generated secret; read the
real table first, a site that keeps another generated secret keeps the provider and lists only the first). The deploy
deletes the Lambda and its roles, not the parameter: the custom resource retains it. Delete the old token
by hand afterwards (`aws ssm delete-parameter --name /papyrus/<siteId>/github-status-token`) and revoke the
GitHub token. Remove the file's entries in the site's next pull request.

## Which releases need a site bump

Every site bump is merged to `develop` and ships in that site's release, which is a push to `main` and therefore a build of about ten minutes, so seven sites cost about 84 minutes per Papyrus release. Two rules keep that bounded without a numeric cap.

1. **Classify.** The release workflow appends one line to every release's notes, `Affects sites: yes` or `Affects sites: no`, from `procedures/release/classify_release.py classify`. A release affects sites when it changes a path that ships in the npm package or the standard projector: `app/`, `components/`, `lib/`, `renderers/`, `amplify/` (not tests, fixtures or seeds), `packages/`, `infra/amplify-app-shell/`, `scripts/videoml/`, `src/papyrus_content/` and `middleware.ts`. A release that changes only the Python CLI, newsroom libraries, docs or board does not. A release with no marker is treated as affecting sites.
2. **Batch.** A site bumps at most once per planned bump, straight to the newest release, and only when at least one release since its pin affects sites. Save `gh release list -R AnthusAI/Papyrus --json tagName,body,isPrerelease` as JSON (rename `isPrerelease` to `prerelease`), then run `python3 procedures/release/classify_release.py plan-bump --current <pinned version> --releases-json <file>`. It prints `bump_needed`, the `target` version and the site-affecting releases.

Spec: `features_backend/platform/release-classification.feature`.

## Authoring role and the CLI

Every app-shell stack creates the role `<siteId>-papyrus-authoring`
(`PapyrusAuthoringRoleArn` output). The Papyrus CLI never uses a token: each
AppSync request is signed with SigV4 from the standard AWS credential chain, so
automation and humans use whatever credentials they already have (SSO profile,
OIDC role, Amplify build role, any role in the account).

Authorization is IAM only. The data API enables AppSync IAM authorization
(`enableIamAuthorizationMode`), under which access for IAM principals is
decided by IAM policy, not by schema rules. A principal may call the API only if
its own identity policy allows `appsync:GraphQL`. The authoring role carries
that permission, scoped to `Query` and `Mutation` fields of AppSync APIs in the
account and region (not `Subscription`; the API ID does not exist when the stack
is created, so it cannot be named). It also carries `s3:GetObject/PutObject/DeleteObject`
on `media/*` and the preview prefix of the site's `amplify-<cmsAppId>-*`
bucket, `s3:ListBucket` limited to those prefixes, and
`amplify:StartJob/ListJobs/GetJob/ListBranches` on the site's apps. The trust
policy is the account root: a principal can assume it only if its own policy
allows `sts:AssumeRole` on the role (an SSO administrator permission set does).
The GitHub CI role carries the same statements directly, so OIDC jobs need no
second hop.

### Running the CLI locally

Add a profile that assumes the authoring role from your SSO profile in
`~/.aws/config` (the role ARN is the stack output):

```ini
[profile legacy-authoring]
role_arn = arn:aws:iam::335163751677:role/<siteId>-papyrus-authoring
source_profile = legacy
region = us-east-1
```

Then sign in and run any authoring command with that profile:

```bash
aws sso login --profile legacy
export PAPYRUS_GRAPHQL_ENDPOINT=https://<api-id>.appsync-api.us-east-1.amazonaws.com/graphql
AWS_PROFILE=legacy-authoring papyrus system config check-access
AWS_PROFILE=legacy-authoring papyrus system content import-markus --content-dir content ...
```

`AWS_PROFILE=legacy papyrus system content ...` (your SSO administrator profile)
works as well, because administrators already hold `appsync:GraphQL`. `content
inspect` prints the caller identity so you can confirm which role signed.

### Per-site runbook checklist

Copy into the site's runbook and fill in:

- [ ] Amplify GitHub App connected for `<siteId>-cms` (date: ____)
- [ ] Amplify GitHub App connected for `<siteId>-reader`, static sites only (date: ____)
- [ ] OIDC role ARN: `arn:aws:iam::<account>:role/<siteId>-github-ci`
- [ ] Merge-to-main deploy (public repo): `<siteId>-github-deploy` exists, `.github/workflows/deploy.yml` calls the reusable workflow, an empty commit merged to `main` produced an Amplify job with its commit id (date: ____)
- [ ] Secrets live in SSM only (nothing in GitHub secrets or Amplify variables)
- [ ] Old PAT secret (`amplify/github-app-token`) deleted

## Google sign-in

Google is the standard CMS sign-in. `cms.cognitoDomainPrefix` in `infra/site.json`
with `cms.applyCognitoDomainPrefix: true` makes the Cognito hosted-UI domain
predictable; without it Amplify generates the domain (see
[`google-oauth-setup.md`](google-oauth-setup.md)). The template never sets
`PAPYRUS_DISABLE_GOOGLE_OAUTH`. After the first stack deploy, per app:

1. In Google Cloud Console, on the OAuth client, add the origin
   `https://<prefix>.auth.us-east-1.amazoncognito.com` and the redirect URI
   `https://<prefix>.auth.us-east-1.amazoncognito.com/oauth2/idpresponse`. The same
   client can serve several sites.
2. From the site repository, store the client id and secret as the CMS app's Amplify secrets:

   ```bash
   papyrus system site set-google-secrets      # prompts: client id (visible), secret (hidden)
   ```

   It reads `infra/site.json`, asserts the AWS account with STS before writing, and prints the exact origin and redirect URI for step 1. For automation: `--client-id <id> --secret-stdin` and pipe the secret in (there is no `--secret` argument, so it cannot reach shell history). Which account, profile and region to use comes from the optional `aws` block of `infra/site.json` (`{"profile": "...", "accountId": "...", "region": "us-east-1"}`) or `--profile`, `--account`, `--region`.
3. Redeploy the CMS `main` branch so the Cognito Google provider picks up the values, then run `papyrus system site check-google-secrets`: it reports whether both parameters exist (name, last modified, fingerprint) and whether the deployed Cognito provider uses the same client id. Details: [`google-oauth-setup.md`](google-oauth-setup.md).

The command never enables or disables Google OAuth. If the CMS branch sets `PAPYRUS_DISABLE_GOOGLE_OAUTH=1`, the backend ignores the secrets and builds no Google provider; `check` reports the variable's state.

- [ ] Google secrets set on the CMS app (date: ____)

### Per-site Google projects

Give each site its own Google Cloud project and OAuth client rather than sharing one. A shared client works (add every site's Cognito origin and `idpresponse` URI to it), but one consent screen, one set of secrets and one blast radius then cover every newsroom. Per site:

1. Create the project and the OAuth client ([`google-oauth-setup.md`](google-oauth-setup.md) Part A).
2. Choose the **consent screen user type** by who will sign in: **Internal** only when every editor's Google account belongs to the Google Cloud project's own organization. When the editor's Google account is **not** in that organization (a personal Gmail, or another company's Workspace), the consent screen must be **External**; with Internal, Google refuses the sign-in with an `org_internal` error. An External app in Testing needs each editor listed as a test user until the app is published.
3. Pick a distinct `cms.cognitoDomainPrefix` per site; the Cognito hosted-UI domain, `https://<prefix>.auth.us-east-1.amazoncognito.com`, is region-global and the prefix is what you register in Google.
4. Put the client id and secret in the Amplify backend secrets of that site's CMS app only (`papyrus system site set-google-secrets`; never in `site.json`, Git, or a branch variable).

### Roles are Cognito groups

The newsroom roles are the Cognito groups `admin`, `editor` and `curator`. Signing in with Google creates the user with no group, and a user with no group cannot use the newsroom or read drafts. After the person's first Google sign-in, add them to a group (the `manage-user-role` flow, or the Cognito console, **User pools**, **Groups**). The person then reloads the page, which refreshes the session so the new role is picked up; no sign-out is needed. Guests and signed-in users with no group can read only the published models.

## Revalidation secret (Pretext sites)

A Pretext publish refreshes the live pages immediately: `content-actions` calls
the reader's `POST /api/revalidate` with a shared secret. The secret is an SSM
SecureString that the stack generates (see [Generated secrets](#generated-secrets-ssm-securestring))
and that is never in `site.json`, Git or an Amplify variable (those are wiped by
stack updates or are visible in `get-app`). The template derives the parameter name
`/papyrus/<siteId>/revalidate-secret`, creates it, sets its *name* (not the value) as
branch variable `PAPYRUS_REVALIDATE_SECRET_PARAMETER` on `main`, and grants
`ssm:GetParameter` on exactly that parameter to the app's
SSR compute role. The backend (`amplify/site-backend.ts`, when `revalidateBaseUrl`
is set) passes the same name to `content-actions` and grants it the same read
(`ssm:GetParameter` and `ssm:GetParameters`, because the Lambda reads through boto3
`get_parameters`). Both sides read the parameter at runtime (the route caches it for five
minutes, so rotation takes effect without a redeploy); a missing or unreadable
parameter makes the route answer 401 and the trigger report an error, never
a bypass.

### Reader cache lifetime and edge purge (Pretext sites)

Next sends `s-maxage` equal to a route's `export const revalidate`, and the Amplify CDN in front of the SSR compute honours it. The reader routes used to say 3600, so a page that was unpublished or edited stayed up for up to an hour at the Amplify CDN layer, which only the passage of time can clear (no API purges it). They now say 60 (`lib/reader-cache-lifetime.ts`; `npm run test:reader-cache-lifetime` keeps every route equal to it), and `withPapyrus` sets `expireTime: 120` (Next's `stale-while-revalidate` is `expireTime` minus `revalidate`, a year by default, which lets a shared cache serve a page long past `s-maxage` while it refreshes), so the headers are `s-maxage=60, stale-while-revalidate=60`. That bounds the Amplify CDN layer to about two minutes. Existing sites get this only when they bump their `@anthusai/papyrus` pin.

A site that also puts its own CloudFront distribution in front of the reader names it in `papyrus.config.ts`:

```ts
backend: {
  revalidateBaseUrl: "https://p.example.org",
  revalidateDistributionIds: ["E2QW8WOFWQT0H4"],   // same account as the backend; ids, not ARNs
}
```

After a publish refreshes the reader, `content-actions` invalidates the paths the reader reported as revalidated on each listed distribution (`PAPYRUS_REVALIDATE_DISTRIBUTION_IDS`, `cloudfront:CreateInvalidation` on those distribution ARNs, the same one-call, back-off, wildcard-collapse rule (the reader itself may never send a wildcard) and weekly path-count alarm as the S3 projection). The response gains `edgeInvalidated`; a failure is reported there and never fails the publish.

| Secret | Where it lives | Set by |
| --- | --- | --- |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Amplify backend secrets (SSM) | human, `papyrus system site set-google-secrets` |
| Revalidate secret | SSM SecureString `/papyrus/<siteId>/revalidate-secret` | the app-shell stack, generated |
| Prospectus session sealing secret | SSM SecureString `/papyrus/<siteId>/prospectus-session-sealing` | the app-shell stack, generated |
| Reader poll secret (public-reader sites that set `cms.readerRetirementPoll`) | SSM SecureString `/papyrus/<siteId>/reader-poll-secret` | the app-shell stack, generated |

Sites not on the template must set `PAPYRUS_REVALIDATE_SECRET_PARAMETER` on the
branch and grant their compute role and `content-actions` role the read themselves.

### Generated secrets (SSM SecureString)

Per-site secrets that the stack can generate live in SSM Parameter Store as standard
SecureStrings (free, AWS-managed `aws/ssm` key), never in Secrets Manager ($0.40 per
secret per month, which would grow with every site). Use Secrets Manager only where
a service needs it, such as a value CloudFormation must resolve.

CloudFormation cannot create a SecureString, so the `SecureStringParameter` construct
(`infra/amplify-app-shell/lib/secure-string-parameter.ts`) uses a custom resource
Lambda that puts one. The Lambda generates a random 64-character value, never returns
or logs it (it is in no template, output or stack event), creates only (an update
never regenerates it and never overwrites a parameter that already exists, so a
hand-made `revalidate-secret` is adopted as it is), and delete retains it. One Lambda
serves every parameter in a stack, and its role can `ssm:PutParameter` only on the
parameters the stack declares. Readers get `ssm:GetParameter` on that one parameter
ARN and read with decryption; the AWS-managed key needs no KMS grant.

The Prospectus accounts sign-in (`cms.prospectusAccountsApiStageArn`) seals its
cookies with `/papyrus/<siteId>/prospectus-session-sealing`, passed to the runtime as
`PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER` (`lib/prospectus-session.ts` reads it
with decryption and caches it per container for five minutes). Rotating or replacing
it signs everyone out.

A public-reader site that polls Prospectus for retired reader subjects sets `cms.readerRetirementPoll: true` (it needs
`cms.prospectusAccountsApiStageArn`). The stack then also generates `/papyrus/<siteId>/reader-poll-secret`, gives the
compute role `ssm:GetParameter` on it and passes its name as `PAPYRUS_READER_POLL_SECRET_PARAMETER`. The CMS route
`GET /api/reader/retired` answers only a caller that sends that secret in `x-papyrus-reader-poll-secret` (see
[reader-steering.md](reader-steering.md#schedule-and-the-prospectus-retirement-poll)); it answers 503 when the parameter is
not configured. Rotate either secret without echoing it:

```bash
aws ssm put-parameter --region us-east-1 --name "/papyrus/<siteId>/revalidate-secret" \
  --type SecureString --overwrite --value "$(openssl rand -hex 32)"
```

`PAPYRUS_SITE_ORIGIN` (an https origin with no path, such as `https://p.apyr.us`) is the
site's public origin for the Prospectus sign-in `redirect_uri`, redirects, and Origin checks
(`lib/site-origin.ts`). It is needed because `request.nextUrl.origin` is the compute adapter's
internal `https://localhost:3000` on Amplify. The app shell sets it from the site's host; a
hand-written `amplify.yml` must export it (`-e '^PAPYRUS_SITE_ORIGIN='`, as the root
`amplify.yml` and `docs/hosting/amplify-ssr.yml.example` do). It never comes from request
headers. Unset, the routes answer `503 site_origin_not_configured`, except under `next dev`
(SITE_ENV development, NODE_ENV not production) on a loopback host, which uses the request origin.

Sites behind their own edge (an own CloudFront distribution, no Amplify domain association) set `cms.siteOrigin` in `site.json` so the app shell exports their public origin, for example `https://shipped.anth.us`; it is rejected together with `cms.domainName`. A staging host on that edge is `cms.stagingSiteOrigin` (for example `https://staging.p.apyr.us`): the staging branch's `PAPYRUS_SITE_ORIGIN`, `NEXT_PUBLIC_PAPYRUS_STAGING_URL` and the `StagingOrigin` output use it, and it joins the OAuth redirect list. Without it, staging is the Amplify default domain. The edge stack owns that host's certificate, alias and DNS records; a staging rebuild after the next production backend deploy picks up the new sign-in callback (PPY-a70cae).

Moving a site off the old Secrets Manager sealing secret (`ProspectusSessionSealingSecret`,
variable `PAPYRUS_PROSPECTUS_SESSION_SECRET_ARN`) is a one-time sign-out: there is no
dual-read. Deploy the stack with the old secret set to `RemovalPolicy.RETAIN` first, then
the stack without it, then delete the retained secret by hand once sign-in works.

## Paths the CMS edge reserves

On a site whose public host serves an S3 projection with the CMS app behind the same CloudFront distribution (`infra/edge/s3-projection-cms.yaml`: Shipped, Distinctive Mark, Data Parade, Threat Intelligence, and p.apyr.us's marketing distribution), these paths go to the CMS app, not the bucket:

| Path | Why |
| --- | --- |
| `/newsroom*` | the newsroom console |
| `/_next/*` | the console's Next.js assets |
| `/api/*` | the console's API routes |
| `/cli/*` | remote CLI sign-in approval pages (`papyrus login --remote`) |
| `/.well-known/papyrus-cli.json` | the CLI sign-in details |

A projected page, a section base or a `homePage` segment that starts with one of these is shadowed by the CMS on those hosts, so pick another segment there. Anth.us is the exception: `anth.us` is pure S3 (the console is a separate host, `newsroom.anth.us`), so its public section can live at `anth.us/newsroom/` with no edge change.

## Custom domains and Route 53

1. Create a **public** hosted zone for the publication domain (e.g. `pilobol.us`).
2. Give the registrar the zone NS records (Kanbus comment for the operator).
3. Create the Amplify app and verify on the default `*.amplifyapp.com` URL first
   (a new stack that must coexist with an older stack for the same `siteId` sets
   `stackName`; leave every `domainName` out of `site.json`; set
   `cms.staging: false` to skip the staging branch too).
4. Add custom domains: add the `domainName` fields to
   `site.json` (no zone id: Amplify finds the zone of a domain by name, and a zone id is an AWS
   resource id that stays out of Git), add the domain origins to `PAPYRUS_OAUTH_REDIRECT_URLS`, and
   re-deploy the stack (or add them in the Amplify console); let Amplify create alias records in the hosted zone.
   A host under a root domain that another Amplify app also holds (for example
   `threat-intelligence.anth.us` beside the Anth.us app) uses `cms.domainName` =
   the root, `cms.domainPrefix` and an explicit `cms.stagingDomainPrefix`; the
   stack emits one domain association for the root with both prefixes. The
   staging host is never derived there. See the app-shell README.
   To redirect the root domain apex to the primary host (for example `apyr.us`
   to `https://p.apyr.us`), add `cms.redirects: [{ "source": "apyr.us", "status": 301 }]`
   (see `examples/p-apyr-us.site.json`): the stack emits an Amplify app rule
   ahead of the 404-200 catch-all and associates the apex with the app. Another
   app that holds the same hosts (the old app) must release them first, and
   the template never writes Route 53 records, so MX stays untouched.
5. Wait for ACM validation and registrar NS propagation before accepting
   `https://<domain>` as done.

## Scoping the Amplify build role

Every site's production build has run as `AdministratorAccess` (`infra/amplify-app-shell/lib/amplify-app-shell.ts`). The site setting `cms.buildRole` in `infra/site.json` chooses: `"administrator"` (the default; nothing changes for a site that does not set it) or `"scoped"`. A scoped build role is AWS's `AmplifyBackendDeployFullAccess`, plus the grants this site's build commands use (its own `/papyrus/<siteId>/*` parameters, its wake queue, schedule group and scheduler role, its authoring statements, and what the agents, schedules, listeners and Alexa sync steps call: the monitoring table's name parameter and `GetItem`/`Query` on the monitoring stack's table, the site store's `lists` and `listeners` objects in its media bucket, and the Alexa sync's parameters, skill function permission and account-linking client read) and an explicit deny on every IAM action and `sts:AssumeRole` for `papyrus-pipeline-*`, `papyrus-stack-*` and `papyrus-shared-*` roles and every CloudFormation action on the `papyrus-stack-pipeline` and `papyrus-pipeline-approver` stacks. Moving back is changing the value to `"administrator"` and letting the next build deploy the app shell.

**Every build step is covered (checked against the code, 2026-12-06).** The generated production build runs, in order: `papyrus-infra backend-deploy` (CloudFormation reads and the CDK bootstrap roles, from `AmplifyBackendDeployFullAccess`), `papyrus procedures seed-required` and `papyrus procedures apply-definitions` (AppSync only, signed as the build role), `papyrus procedures sync-schedules` (AppSync; the monitoring table's name parameter `ssm:GetParameter /papyrus/monitoring/table-name` and `dynamodb:GetItem`/`Query` on `papyrus-monitoring-MonitoringTable-*`, the monitoring stack's unnamed table, whose id is not known at synth; the site store's `lists` document in the media bucket; `sqs:GetQueueUrl`; the scheduler group's entries; `iam:PassRole` of the scheduler role to the scheduler), `papyrus procedures write-listeners` (AppSync; `s3:GetObject` and `PutObject` on `tenants/*/site/listeners/*` in the media bucket), `papyrus-app alexa-sync` (the four shared `/papyrus/alexa/*` developer parameters, `ssm:PutParameter` on this site's `/papyrus/<siteId>/alexa/*`, `lambda:GetPolicy`, `AddPermission` and `RemovePermission` on this app's `papyrusalexaskill` function, and `cognito-idp:DescribeUserPoolClient`; a site without the plugin skips before any call) and `papyrus-app sync` plus the frontend build (no AWS call). A new build step that calls AWS adds its grant to `lib/build-role.ts` in the same change as the step (`infra/amplify-app-shell/features/build-role-scope.feature`).

**What scoping does not do.** The backend deploy (`ampx pipeline-deploy`) and `papyrus-infra deploy` go through the account's CDK bootstrap roles (`cdk-hnb659fds-*`), whose CloudFormation execution role decides what a deployed template may create. If that role is `AdministratorAccess`, a build can still reach administrator-sized effects through it. Scoping the build role removes the direct reach (another site's tables and secrets, the pipeline roles); narrowing the execution role is the next, separate step.

**Rollout, one site at a time, Machines on Machines first.** The site's own repository sets `cms.buildRole` to `"scoped"` on its `develop`, and the next release deploys the app shell, which swaps the role's policies. Watch the first build after it with `papyrus-infra amplify job-log --app-id <id> --latest-failed`; an `AccessDenied` names the missing action. Add the action to `scopedBuildRoleStatements` in `lib/build-role.ts` (named by the site's resources, never `*` over identity services), release, and rebuild. Only after Machines on Machines has built green on both `main` and `staging` does the next site move.

## Which account `papyrus-infra` targets

`papyrus-infra synth`, `papyrus-infra deploy` and `stack_deploy.py app-shell-local` never default to a fixed AWS account (`app-shell-local` takes it from `PAPYRUS_AWS_ACCOUNT_ID` or `AWS_ACCOUNT_ID` and asserts it with STS before anything else). The account is the first of:

1. `--account <id>`
2. `PAPYRUS_AWS_ACCOUNT_ID`, which `deploy` then checks against the credentials (a mismatch deploys nothing)
3. `CDK_DEFAULT_ACCOUNT`
4. the account returned by `aws sts get-caller-identity` for the current credentials (the aws CLI must be on `PATH`)

If none of these yields a 12-digit account id, the command exits with `cannot determine the AWS account` and the reason. The region is `--region`, then `AWS_REGION`, `AWS_DEFAULT_REGION`, `CDK_DEFAULT_REGION`, and finally `us-east-1`. Amplify builds set none of the `CDK_DEFAULT_*` variables, so a deploy from a build uses the build role's own account; passing `--account` in the postinstall hook is still allowed and wins.

Before Papyrus 1.19.x the account silently fell back to the legacy account, which made `papyrus-infra deploy` try to assume the legacy CDK deploy role from other accounts.

## Cross-account domains

Lessons from the failed p.apyr.us cutover (the Route 53 zone stayed in the legacy account while the new app lives in the production account):

- An Amplify hostname can belong to only one app across accounts. Creating the association in the new account is refused ("already associated with another Amplify app") while another account's app holds `p.apyr.us` or `apyr.us`.
- Deleting an association deletes its CloudFront distribution and the Amplify-managed records. Re-creating it yields a NEW distribution and a NEW certificate, so the old site is down until the new association is AVAILABLE, and rolling back is a re-creation, not an undo.
- A cross-account association waited 30 minutes in `PENDING_VERIFICATION`, although its validation CNAME was identical to the record already in the zone. The cause is unresolved. Do not retry the delete-first cutover without a diagnostic on a hostname nobody holds, for example a throwaway prefix.
- Connecting a repository in the Amplify console overwrites the app `buildSpec` and branch environment variables. Restore the build spec with `aws amplify update-app --build-spec` and re-apply the branch variables from the stack.
- Plan domain moves so the Route 53 zone lives in the same account as the app whenever possible; that avoids manual validation records and the cross-account refusal.

## AppSync 429 on new accounts (resolver waves)

In a brand-new AWS account the first backend deploy can fail with AppSync
`CreateResolver` 429 (Too Many Requests) while CloudFormation creates every
data model nested stack in parallel. `defineSiteBackend` therefore chains the
model nested stacks in waves: each wave of `backend.resolverWaveSize` stacks
(default 12) waits for the previous wave. It only adds `DependsOn` ordering
between nested stacks; no resource, schema or API changes. Set
`backend: { resolverWaveSize: 0 }` in `papyrus.config.ts` to turn it off.

## Start a new Papyrus site: the two-deploy first backend

CloudFormation creates at most 2,500 resources in one stack operation, nested stacks included, and the limit cannot be
raised. The full Papyrus backend is about 2,700 resources for a minimal site and more with plugins (the Shipped site's
is 3,100), so the first `ampx pipeline-deploy` of a brand-new site fails with "Limit on the number of resources in a
single stack operation exceeded" and rolls back. Existing sites passed it one release at a time; an update only counts
the resources it creates or changes. `resolverWaveSize` does not help: every wave runs inside the same root operation.

A new site therefore deploys its backend twice:

1. **First deploy, bootstrap stage.** Set the Amplify branch variable `PAPYRUS_BOOTSTRAP_STAGE=1`. The data API then
   leaves out the optional model groups in `OPTIONAL_MODEL_GROUPS` (`amplify/data/schema.ts`): editions, knowledge,
   semantic, review, procedures, editorial checks, steering, story variations, tenancy, localization, announcements, public id claims, and the two server doors (`staffOperation`, `adminOperation`) with their functions. Nothing else depends on those models, so the schema
   stays valid. A minimal site synthesizes to about 1,700 resources (a site with the `home-page` plugin: 1,678), well
   under the limit. `scripts/test-bootstrap-stage.ts` holds the figure under 2,025 (it was 2,000 until the monitors data API took its last four resources). Plugins add their own models (reader-steering plus signup: 2,030), so a site with many plugins has less headroom; check it with `npx tsx scripts/synth-site-backend.mts <dir> '<backend json>'` under `PAPYRUS_BOOTSTRAP_STAGE=1`.
   The production build spec's registration steps (procedures, agent definitions, schedules, listener index) need the
   procedure models, so in this stage each one logs that the second deploy runs it and is skipped; the backend deploy itself
   still has to succeed.
2. **Second deploy, normal.** Remove the variable and deploy again. This is an ordinary update that adds the deferred
   models (about 1,000 resources, created in the one update).

The staff and admin doors (`staffOperation`, `adminOperation`, the connector's server-side actions) arrive with the second
deploy. The first deploy prints "First deploy: the staff and admin doors (the connector's server-side actions) arrive with
the next deploy." in its build log. Until the second deploy, a hosted command that needs a door answers that it is
unavailable; run the second deploy before using such commands.

```bash
# Before the first build (the site's Amplify app id and branch):
aws amplify update-branch --app-id <appId> --branch-name main \
  --environment-variables "$(aws amplify get-branch --app-id <appId> --branch-name main \
      --query 'branch.environmentVariables' --output json | jq -c '. + {PAPYRUS_BOOTSTRAP_STAGE:"1"}')"
# Run the build (a release to main, or aws amplify start-job). When the backend deploy succeeds, remove the variable:
aws amplify update-branch --app-id <appId> --branch-name main \
  --environment-variables "$(aws amplify get-branch --app-id <appId> --branch-name main \
      --query 'branch.environmentVariables' --output json | jq -c 'del(.PAPYRUS_BOOTSTRAP_STAGE)')"
# Run the build again.
```

`update-branch --environment-variables` replaces the whole map, so merge into the existing variables as above.

With the variable unset the synthesized templates are byte-for-byte what they were before the switch existed (apart from
asset hashes, deploy tokens and the API key expiry that change on every synth), so it cannot affect a live site. Between
the two deploys the newsroom lacks the deferred models; do not point users at it yet. A failed first create can leave the
root stack `amplify-<appId>-<branch>-branch-<hash>` in `ROLLBACK_COMPLETE`; CloudFormation cannot update such a stack,
so delete it (`aws cloudformation delete-stack`) before the first bootstrap build. Sites that cannot set a branch
variable can set `backend.excludeModelGroups: [...]` in `papyrus.config.ts` instead, then remove it for the second deploy.
Known groups: `OPTIONAL_MODEL_GROUPS`; an unknown name fails the build.

## Data API Lambda resolvers and the 500-resource stack limit

CloudFormation fails a stack of more than 500 resources. Amplify puts every Lambda-backed query and mutation of the data
API into one nested stack, `FunctionDirectiveStack`. A field handled with `a.handler.function(fn)` gets its own AppSync
data source, IAM role, IAM policy and two function configurations, so it costs six resources there; Papyrus 5.33.0 had 85
such fields and the build failed with `TooManyResourcesInStack ... FunctionDirectiveStack: 505`.

Handle schema fields with `functionHandler("name", fn)` from `amplify/data/function-handler.ts`, never with
`a.handler.function(fn)`. Every field that calls the same Lambda then shares one data source, role, policy and function
configuration, and a new field costs one resolver. The Lambda receives the same event as before (`typeName`, `fieldName`,
`arguments`, `identity`). `defineSiteData` passes the registered functions to `defineData({ functions })`. The stack is
378 resources with every plugin on (334 with no plugins) on 2026-12-14, and the biggest stack in the backend.

### Guard: every template stays under 450

`scripts/test-function-directive-stack.ts` synthesizes the real backend with the plugins `newsletter`, `reader-steering`
and `signup` on and counts the resources of **every** template in it: the root stack and each nested stack (the data API,
`FunctionDirectiveStack`, one stack per model, one per function, auth, storage, agents). It fails when any template
reaches 450 and names the stack and its count; 450 leaves 50 resources to split or consolidate before CloudFormation's
500. `scripts/backend-stack-sizes.ts` holds the counting and the budget. `npx tsx scripts/report-backend-stack-sizes.ts '<backend json>'`
prints the full table (resources, headroom, resource types) for any backend config in about a minute; Amplify allows one
backend per process, so run one config per command. In a git worktree whose `node_modules` is a symlink, run it as
`NODE_PRESERVE_SYMLINKS=1 node node_modules/tsx/dist/cli.mjs scripts/report-backend-stack-sizes.ts ...`, because Amplify checks that its
entry paths sit under the project root.

Largest templates on 2026-12-14 (resources; the limit is 500):

| Stack | No plugins | Shipped | MoM | Guard config |
| --- | ---: | ---: | ---: | ---: |
| `data/PapyrusCmsApi/FunctionDirectiveStack` | 334 | 372 | 334 | 378 |
| `data` (68 to 77 nested-stack entries, roles, policies) | 184 | 206 | 191 | 208 |
| `data/PapyrusCmsApi/Reference` (largest model) | 110 | 110 | 110 | 110 |
| `data/PapyrusCmsApi/Message` | 94 | 94 | 94 | 94 |
| every other template | 85 or fewer | 85 or fewer | 85 or fewer | 85 or fewer |

What one addition costs:

- A custom operation that reuses a Lambda's data source (`functionHandler`): about 2.1 resources in `FunctionDirectiveStack`
  (a resolver, plus 1.13 function configurations per resolver).
- A new Lambda behind data fields: 3 more in `FunctionDirectiveStack` (data source, role, policy), about 4 in its own stack,
  and 1 nested-stack entry in the root stack.
- A model: its own nested stack of 40 to 110 resources (about 40 plus 10 to 13 per query, mutation or index; `Reference` is
  the 110), and 2 to 3 resources in the `data` stack.
- A scheduled agent: none. Agent definitions and their schedules are registered by the build, not by CloudFormation; the
  agents stack is 9 resources whatever the agent count.

The board epic `PPY-837780` ("Stay under CloudFormation's 500-resource per-stack limit") holds the growth forecast and the
options for when a stack reaches the budget.

Sites need nothing beyond the version bump. The first deploy replaces each per-field data source with the shared one
inside the same nested stack (CloudFormation creates the new ones, repoints the resolvers, then deletes the old ones); the
GraphQL schema and clients are unchanged.

## Backend features and account-global names

`defineSiteBackend(site)` creates four optional features, each behind a flag
(`features` in `papyrus.config.ts` wins over the `PAPYRUS_ENABLE_*` branch
variable): `consoleResponder` (`PAPYRUS_ENABLE_CONSOLE_RESPONDER`), `inboundEmail`
(`PAPYRUS_ENABLE_INBOUND_EMAIL`), `slack` (`PAPYRUS_ENABLE_SLACK`) and
`storageBackups` (`PAPYRUS_ENABLE_STORAGE_BACKUPS`). **All four are off unless a site
turns them on**, for every site (the original p.apyr.us pipeline included); a flag that
is off creates none of that feature's resources. Set all four explicitly in `site.json`
anyway, so a site's choice is readable (see
`examples/p-apyr-us.site.json`).

`agents` (`PAPYRUS_ENABLE_AGENTS`) is the one switch that is **on unless a site turns it off**: every existing site
has the always-on agents stack (wake queue, schedule group, change feeds; `amplify/agents/stack.ts`), and turning it
off removes it. The wake queue's mapping targets the shared `papyrus-procedure-runner` function, so a site in an
account that does not run that function (DataParade's own account) sets `features: { agents: false }`. Its agent
definitions still apply in the build; with no wake queue none of them can run.

A feature that is on must carry what it needs, and the build and `papyrus-infra synth`
both fail, naming the flag and each missing variable, when it does not (nothing is
defaulted or skipped): the console responder needs `PAPYRUS_CONSOLE_RESPONDER_IMAGE_URI`,
a prebuilt ARM64 ECR image, because it runs a container image that this package does not
build (building it locally is an explicit developer choice,
`PAPYRUS_CONSOLE_RESPONDER_ALLOW_LOCAL_BUILD=true`, and no pipeline sets it for you);
inbound email needs `PAPYRUS_INBOUND_EMAIL_DOMAIN`, `PAPYRUS_INBOUND_EMAIL_CORPUS_KEY` and
`PAPYRUS_PUBLIC_SITE_BASE_URL`, the site's own, plus its hosted zone
(`PAPYRUS_ROUTE53_HOSTED_ZONE_ID`, `PAPYRUS_ROUTE53_HOSTED_ZONE_NAME`) when the stack verifies the domain. Slack and storage backups need nothing
more at synth (Slack's secrets are Amplify secrets). A flag value in `cms.environment` must be
exactly `"true"` or `"false"`. Code: `assertFeaturePrerequisites` in
`amplify/site-backend-names.ts`, `assertOptionalFeatures` in
`infra/amplify-app-shell/lib/site-config.ts`.

**Before bumping to the release that flips these defaults, set the features your site uses in
its `papyrus.config.ts`.** Until then a site that never wrote `features` got the console
responder (always), and on the original Papyrus pipeline (the app named by `productionAppId`,
branch `main`) also inbound email and storage backups. After the bump none of them is built
unless the site says so, and a deploy that drops one removes its resources: the console
responder function and its stream trigger, the inbound email receipt rule, functions and
EventBridge rules, and the backup plan and selection. Nothing in a table or the storage bucket
is deleted, and the backup vault itself is retained with every recovery point, but mail sent to
a removed inbound address bounces and the bucket stops being backed up. To keep a feature, write
it down before the bump:

```ts
backend: {
  features: { consoleResponder: false, inboundEmail: false, slack: false, storageBackups: true },
}
```

Write all four, `false` included: `features` wins over the branch variables, and an explicit
`false` is a decision that a person can read.

Papyrus's own legacy backend (`amplify/backend.ts`, the old p.apyr.us Amplify app in the legacy
account) is the one backend that relies on the old defaults. It does not build on its own
(auto-build is off for its branches), so nothing changes until someone starts a build of it by hand.
Before anyone does, set `features: { consoleResponder: true, inboundEmail: true, slack: false,
storageBackups: true }` in `amplify/backend.ts`, or that deploy removes the console responder, the
inbound email receipt rule and the storage backups.

A site that already sets all four in
`papyrus.config.ts`, or in `cms.environment` of `infra/site.json`, changes nothing.

Names that are account-global or region-global are derived in
`amplify/site-backend-names.ts`. Only the app named by `productionAppId` (the
original p.apyr.us app) keeps the historical names; every other site is scoped by
brand id (`defaultBrand`) or by a hash of its stack name:

| Feature | Resource | Scope | Name for a new site |
| --- | --- | --- | --- |
| always | S3 Vectors index | region | `papyrus-knowledge-<brand>` (legacy: `papyrus-knowledge`) |
| inboundEmail | SES receipt rule set | account + region, one ACTIVE per account | `papyrus-site-inbound-<brand>`, created and never activated by CloudFormation |
| inboundEmail | SES receipt rule | inside the rule set | `<brand>-inbound-submissions` |
| inboundEmail | SES domain identity and `_amazonses` TXT | account | not created (verify once by hand); `inboundEmailSes.manageDomainIdentity: true` opts in |
| inboundEmail | SES rule set that another stack owns | account | `inboundEmailSes.existingReceiptRuleSetName` adds only this site's rule to it |
| inboundEmail | EventBridge rules, Lambdas, S3 bucket, IAM roles | stack | generated by CloudFormation (stack-scoped, no fixed names) |
| storageBackups | Backup vault | account | `papyrus-<brand>-<8 hex of sha256(brandId|appId|branch)>-media-vault` (legacy: `papyrus-<appId>-main-media-backup-vault`) |
| storageBackups | Backup plan, rule names, selection | vault or plan | plan-scoped, no collision |
| slack | Secrets (`PAPYRUS_SLACK_*`) | per app | read from `/amplify/<appId>/...`, per-app by construction |
| consoleResponder | Lambda, event source mapping | stack | generated names |

Receipt rules are created only for the `main` branch of a deployed app, never in
a sandbox or on a `staging` branch.

### Coexisting with a live SES rule set (human steps)

SES allows one active receipt rule set per account and region. That limit does not
span accounts: SES can process matching rules in multiple accounts for the same
domain. SES identities are also account-owned, so a verified identity in one account
does not verify it in another. The receiving identity and active set must belong to
the same account as the receiver resources. Nothing here is run by the deploy.

The site's entry in the monitoring router config (its AppSync endpoint, vector index, bucket, and `openaiKeyParameter` for automations and translate on publish) is data in the monitoring table (the `hn` monitor's `CONFIG#router`), changed with `papyrus monitors update`; nothing in AWS is edited by hand
([router config in the table](monitoring-cloud.md#router-config-in-the-table), [automations](automations.md#where-the-router-config-lives)).

For p.apyr.us, the current site and Monitoring router are in account
`712236451410` (`papyrus-production`). The old active rule set
`papyrus-inbound-p-apyr-us`, its identity and its Amplify media bucket are in
account `335163751677` (`legacy`), under the retired app's storage stack. The old
identity currently reports `Failed`; the production account has no `p.apyr.us`
identity or receipt rule set. Do not treat the old identity or rule set as a
production resource. A new receiver belongs in `papyrus-production`.

Create one retained, inactive set in the receiving account and region with
`infra/email/papyrus-email-receiving-set.yaml`, then add scoped rules through
`papyrus-email-submissions.yaml`. The receiver's `Enabled` and `RouterEnabled`
parameters stay false until configuration and grants have been reviewed. At an
approved cutover, enable the production route and disable the old matching rule;
otherwise the two AWS accounts can both store/process the same message. Keep the
legacy bucket and messages for rollback. Do not delete the legacy stack as part of
the first cutover because its custom resource can alter its own account's active
receipt rule set on deletion.

For domains that have not been verified in the receiving account, publish that
account's SES verification TXT record at `_amazonses.<domain>` after confirming the
publicly authoritative DNS zone. The domain name `apyr.us` has two Route 53 hosted
zones with different assigned name-server sets; the public delegation is not yet
confirmed. Both zones currently contain the SES MX record for us-east-1. Preserve
it unless the receiving region changes. See the account-specific p.apyr.us status
and cutover steps in [email infrastructure](../infra/email/README.md).

Within one account and rule set, receipt rule names must be unique and exact
recipient addresses must not overlap. Reuse an existing set only when it is owned
by that account and the rule order is reviewed.

## S3 projection publication (Markus sites)

A Markus site publishes its pages as static files in an S3 bucket from inside the publish mutation: no build job, no reader app. Set `backend.publication` in `papyrus.config.ts` (the fields are below); a site that does not set it has no projection resources and synthesizes exactly as before.

```ts
backend: {
  publication: {
    kind: "s3-projection",
    projector: "web/projector.py",                 // optional, relative .py path in the site repo
    staticDir: "web/static",                       // optional, relative directory in the site repo
    edgeDistributionArn: "arn:aws:cloudfront::111122223333:distribution/EEXAMPLE12345", // optional; a site may instead set PAPYRUS_EDGE_DISTRIBUTION_ARN on the Amplify branch and leave this out
    distribution: { create: false },               // or { create: true, aliases, certificateArn | acm, dnsRecords, wwwRedirect }
    cache: { htmlSMaxAgeSeconds: 300, invalidation: "targeted", livePrefixes: ["conversations/"] }, // optional; "targeted" is the default (also "off", and "all": billable, discouraged); 300 s, or 60 s with "off"; livePrefixes: see "Live pages" below
    retainBucketOnDelete: true,                    // default; false destroys the bucket with the stack
  },
}
```

`distribution.dnsRecords: true` (needs `acm` and aliases) also writes an A and an AAAA alias record for every alias in the `acm` hosted zone, so no hand-made DNS is needed; a host that an Amplify domain association still holds makes the deploy fail, so release it first. `distribution.wwwRedirect: true` (aliases must list both `<host>` and `www.<host>`) makes the edge answer `www.<host>` with a 301 to `https://<host>`, keeping path and query. Both are off unless set. Scenarios: `features/distribution-dns-and-www.feature`.

`edgeDistributionArn` (an existing distribution) and `distribution.create: true` are mutually exclusive. Aliases need `certificateArn` or `acm: { hostedZoneName }` (a DNS-validated certificate in us-east-1, validated in that Route 53 zone). The zone's id is not written in Git: the synth reads it from `PAPYRUS_ROUTE53_HOSTED_ZONE_ID`, which the app shell sets on the Amplify branches from the environment of the deploy that makes the stack (`PAPYRUS_ROUTE53_HOSTED_ZONE_ID=<zone id> papyrus-infra deploy ...`; find the id with `aws route53 list-hosted-zones-by-name --dns-name <domain>`). A synth that needs the zone and has no id stops and names the variable; no zone is searched for or assumed. A site that still writes `hostedZoneId` inside `acm` (and in `infra/site.json`) keeps working unchanged. `projector` and `staticDir` must be relative and contain no `..`; they are bundled into the content-actions zip as `site_projector.py` and `site_static/`, resolved from the directory the backend is synthesized in (the site repo root).

When set, the backend creates a `s3-projection` stack with a versioned, private, SSL-only, SSE-S3 site bucket (noncurrent versions expire after 90 days), a CloudFront Function (cloudfront-js-2.0, viewer-request: the www redirect, the configured pattern rules, then `/x/` and `/x` to `index.html`, and the Markdown twin and negotiation; and, for `urls.storyAddress` `"id"`, the id route that rewrites `/<base>/<id>/<slug>/` to the id's page before the index document; no store lookup and no redirect of its own; see [story addresses](story-public-ids.md#no-redirects-ever); `amplify/publication/redirect-and-index.js`), an SQS dead-letter queue, a bucket policy that lets only `cloudfront.amazonaws.com` read objects for the distribution ARN (OAC), and, with `distribution.create`, the distribution itself. The content-actions Lambda gets 2048 MB of memory and least-privilege IAM for the bucket, invalidations and the queue. Papyrus keeps no redirect store: a renamed, moved or retired page's old address answers not found. On an id site an unpublished Story's id address serves its draft preview from the same bucket (always, no setting; [draft previews](story-public-ids.md#draft-previews)); the viewer function routes it like any id address, and the page is written when the Story changes, never on a request.

The environment contract with the Python side:

| Variable | Set when |
| --- | --- |
| `PAPYRUS_PUBLICATION_KIND=s3-projection` | always |
| `PAPYRUS_SITE_BUCKET` | always |
| `PAPYRUS_PROJECTION_DLQ_URL` | always |
| `PAPYRUS_EDGE_DISTRIBUTION_ID` | a distribution is created or `edgeDistributionArn` is given |
| `PAPYRUS_HTML_S_MAXAGE_SECONDS` | `cache.htmlSMaxAgeSeconds` is set |
| `PAPYRUS_HTML_LIVE_S_MAXAGE_SECONDS` | `cache.liveSMaxAgeSeconds` is set (the writers default to 5) |
| `PAPYRUS_EDGE_INVALIDATION=off` | `cache.invalidation` is `"off"` |
| `PAPYRUS_EDGE_INVALIDATION=all` | `cache.invalidation` is `"all"` (the old collapse-to-`/*` purge; billable, discouraged) |
| (unset) | `cache.invalidation` is unset or `"targeted"`: the default, below |
| `PAPYRUS_INVALIDATION_MAX_PATHS` | `cache.maxInvalidationPaths` is set (the per-call cap, default 25) |
| `PAPYRUS_SITE_PUBLIC_URL` | a distribution is created (`distribution.publicOrigin`, else the first alias, else its domain name), or the site is behind `edgeDistributionArn` and its `web/projection.json` declares `site.productionUrl` (that origin; an origin that is not a plain https origin stops the synth) |
| `PAPYRUS_SITE_PROJECTOR=site_projector` | `projector` is set |
| `PAPYRUS_SITE_STATIC_DIR=/var/task/site_static` | `staticDir` is set |

`cache.livePrefixes` is not an environment variable: it is a list of any length, so the backend writes it into the content-actions bundle as `papyrus_settings.json` (`publication.livePrefixes`), beside each plugin's run-time settings (`plugins.<name>`). Lambda caps a function's whole environment at 4 KB, so structured settings never go there, and the synth fails when any function's environment is over a 3,800-byte budget (`amplify/lambda-environment-budget.ts`).

Existing sites are unaffected: with `publication` unset no stack, resource, environment variable, policy statement, memory change or bundled file is added.

### Upload-time image renditions

When `<staticDir>/projection.json` has an `images` section, the `s3-projection` stack also creates a `renditions` Lambda (Python 3.12, arm64, 3008 MB, 5 minutes) with an EventBridge rule on `Object Created` under `media/` in the CMS media bucket (the template switches S3 to EventBridge notifications on for that bucket). Uploading `media/<srcPath>` writes, to the site bucket, the same files the full build writes: `assets/responsive/<dir>/<stem>-<width>.<avif|webp|jpg|png>`, `assets/responsive/<dir>/<stem>.meta.json` (written last) and, with `listing_max_width`, a downscaled listing copy at `assets/content/<srcPath>`. A page render reads the `meta.json`; it never opens or encodes an image, and a missing `meta.json` fails the projection with the command that fixes it. The upload's renditions arrive some seconds after the save, and a draft's preview page is drawn when the Story is saved, so the render makes any rendition it finds missing itself, from the stored original at `media/<srcPath>` (the function that renders names the bucket in `PAPYRUS_MEDIA_BUCKET_NAME`): saving a draft with a new figure gives a working preview with no second step (PPY-1e6e62). A picture with no stored original still fails the page with the command that fixes it.

`images` takes the `ImagePipeline` data fields (`gatsby_parity`, `quality`, `formats`, `max_width`, `widths`, `placeholder`, `eager_first`, ...) plus `listing_max_width`. Existing media are back-filled with `papyrus system pages create-renditions --backfill` (add `--dry-run` first; it skips images that already have a `meta.json`), and one image is requested again with `papyrus system pages create-renditions --source <srcPath>`. Both read `PAPYRUS_MEDIA_BUCKET_NAME` and `PAPYRUS_RENDITIONS_FUNCTION_NAME` (also settable with `--media-bucket` and `--function-name`).

A site that serves media as they were uploaded (no image pipeline, pages that reference `assets/...` directly) sets `"media": { "originals": true }` in `projection.json` instead of, or besides, `images`. The same function then writes every object created under `media/` to the site bucket at its key without the `media/` prefix (`media/assets/a/b.jpg` becomes `assets/a/b.jpg`), with its content type, whatever its type. Existing media are back-filled with `papyrus system pages create-renditions --backfill --originals`, which lists every object, not only images, and skips those already in the site bucket.

### Edge caching and invalidation

- **Cache-Control per object.** HTML and every other file a projection can rewrite (`sitemap`, `robots.txt`, unhashed CSS and JS, JSON) get `public, max-age=0, s-maxage=300, stale-while-revalidate=60`: the browser always revalidates, the edge keeps a page for at most five minutes even if a purge is lost. Renditions under `assets/responsive/` (except `.meta.json`), `_next/static/` and file names that end in an eight-or-more-digit hex content hash get `public, max-age=31536000, immutable`.
- **Live pages (`cache.livePrefixes`).** A forum cannot work behind an edge that keeps a page for five minutes. A site that sets `cache: { livePrefixes: ["conversations/"] }` has every page and Markdown twin whose site key starts with a prefix (`conversations/index.html`, `conversations/<key>/index.html`, `conversations/<key>/index.md`) stored with `public, max-age=0, s-maxage=5` and **no** `stale-while-revalidate` (with it the edge would show the expired page once more while it refetches). `liveSMaxAgeSeconds` changes the 5 (an integer from 0 to 60; it needs `livePrefixes`). A prefix ends in `/`, has no leading `/`, no `..` and no comma; a site under `urls.basePath` writes the prefix with the base path (`posts/conversations/`). Hashed and rendition files keep `immutable`. Nothing needs to be purged for a live page, so it works with `invalidation: "off"`. The setting applies to a page the next time the projection writes it: a page that has not changed keeps the header it was stored with until then, and the edge keeps that copy for at most its old lifetime. The lifetime is only half of how fast a post is visible; the other half is how soon the pages are rewritten, see `homePage.freshness.threadDebounceSeconds` in [home page](home-page.md#freshness). CloudFront must honour the origin header: a cache policy whose minimum TTL is above the live lifetime would keep pages longer (the managed `CachingOptimized` policy has a minimum of 1 second and is fine).
- **`cache.invalidation: "all"` (legacy, billable, discouraged).** After the writes, the projection makes one invalidation call (each `index.html` page in its `/x/index.html` and `/x/` forms), with exponential back-off when CloudFront throttles. Up to 10 distinct paths are listed exactly. More than 10, which is every full render and every site-wide follow-up, becomes a single `/*`: CloudFront bills a wildcard as one path, while listing a few hundred pages cost about $65 in 20 days. Callers still cannot pass a wildcard themselves; only this size rule chooses it. The first 1,000 paths a month are free, then $0.005 per path. A site gets this only by setting `"all"`.
- **`cache.invalidation: "targeted"` (the default, PPY-2745c1).** A site that leaves `cache.invalidation` unset, or sets `"targeted"`, purges on a single-story publish or save exactly the pages that publish wrote: the Story's page and Markdown twin first, then the home, list and section pages that list it, each under both URL forms (`/dir/` and `/dir/index.html`; with `urls.style: clean` also `/x`), from the same path code as the [page refresh](#refreshing-pages-on-demand) (`invalidation_paths_for`, `page_refresh/paths.py`). CloudFront bills a wildcard as one path, so two or more of those paths in one directory below the root are sent as that directory's wildcard (`/articles/a/`, `/articles/a/index.html` and `/articles/a/index.md` become `/articles/a/*`; `/articles/` with its forms becomes `/articles/*`, which also covers every page under it), with `edge_invalidation.collapse_under_prefixes` (PPY-a5b91c). A wildcard covers every page it replaces, so nothing is left stale; it may purge more pages than changed, which only means the edge fetches them again from the bucket. A publish on Machines on Machines that listed 18 paths on 2026-12-09 lists 7. Paths in the site root stay exact and it **never collapses to `/*`**. It is **capped** at `publication.cache.maxInvalidationPaths` (default 25) paths per call: over the cap the deepest wildcards widen to their parent directory, up to first-level sections such as `/articles/*`, and only when the root paths and first-level sections alone are over the cap are the rest returned as `invalidationCapped` (with `edgePurged: false`), not retried and not a failed write. A **deploy never purges**, and neither do the whole-site render (`all`) and the follow-up render of other pages (`item-pages`): pages age out with the HTML lifetime (300 s), or use a [page refresh](#refreshing-pages-on-demand). A typical publish sends under 10 paths. `"off"` purges nothing on a Save (60 s HTML lifetime); `"all"` restores the old behaviour above.
- **Failure.** A failed purge does not make the item not live; the response says `edgePurged: false` and the function schedules an asynchronous `invalidate` task for the unpurged keys. If that keeps failing, Lambda sends it to the dead letter queue.
- **Fallback.** `cache: { invalidation: "off" }` stops a Save from invalidating and shortens the HTML lifetime to 60 seconds (or `htmlSMaxAgeSeconds`). The `cloudfront:CreateInvalidation` statement and the path alarm stay, because an editor's explicit [page refresh](#refreshing-pages-on-demand) always invalidates when asked.
- **Alarm.** Each invalidation call writes a CloudWatch embedded metric (`Papyrus/Edge` `InvalidatedPaths`, dimension `DistributionId`). The stack alarms when a week sums to 230 paths or more, which is the pace of the 1,000 free paths a month (CloudWatch cannot alarm across more than seven days).

### Serving a projection under a host site's path

A publication whose main website is a separate app (its own build, its own account) can serve the projected articles under a path of that website, for example `https://dataparade.io/posts/`, without the host app being rebuilt for a publish. Papyrus epic PPY-116551; first user Data Parade (PPY-d74fb4).

1. **Base path.** Set `urls.basePath` in `web/projection.json` (`"/posts"`). Every key the projection writes and every URL it generates move under it: pages, listings, tags, feeds, the sitemap, `_data/*.json`, the `.md` twins, `llms.txt`, page actions, the files of the static directory, and with `images` the responsive renditions and listing copies (`posts/assets/responsive/<srcPath dir>/...`, `posts/assets/content/<srcPath>`) and with `media.originals` the original media objects (`posts/<srcPath>`). The renditions function (upload time) and the local command write there, and the pages address images as `/posts/assets/responsive/...`, so `og:image` and the structured data carry `https://<host>/posts/assets/...`. The image `src` in a story stays its content path (`assets/draft-unsectioned-<hash>/chart.png`: the media key `media/assets/...` without `media/`); nothing about stories changes. A site that already has renditions at the bucket root must make them again after setting a base path (`papyrus system pages create-renditions --backfill`), or its pages fail naming the missing `posts/assets/responsive/...` description. `papyrus system pages project --all --from-dir DIR --static-dir web --out OUT` makes the renditions of the images in DIR (and copies them with `media.originals`) into OUT under the base path before it renders. `404.html` and `robots.txt` stay at the bucket root (the distribution's error response and crawlers read them there). Paths you write (nav links, icons, `seo.defaultImage`, links in articles) are used as written: write `/posts/assets/logo.png`, not `/assets/logo.png`. Add `"redirects": {"patterns": [{"pattern": "^/$", "to": "/posts/"}]}` so the root of the Papyrus host lands on the articles.
2. **Moving an existing site.** The projector owns only keys under the base path, so a full projection (`papyrus system pages project --all`) leaves the old root pages in the bucket, still served. List them with `aws s3 ls s3://<site bucket>/` and remove everything outside `posts/`, `_papyrus/`, `404.html` and `robots.txt` once the new pages are verified; the old addresses stop working (Papyrus keeps no redirect store).
3. **Host CDN.** On the host's CloudFront distribution add the Papyrus edge host (the `ApexHost` of `papyrus-edge-<site>`, for example `dataparade.anth.us`) as a custom origin (`https-only`), and one cache behavior `/posts/*` (and `/posts` if the host has no redirect for it) to that origin with the managed `CachingDisabled` cache policy and the `AllViewerExceptHostHeader` origin request policy. The inner distribution keeps doing the work: index rewrites, the configured pattern rules, Markdown negotiation, caching and the targeted purges, so a publish is visible on the host as soon as it is on the Papyrus host. Nothing crosses accounts except HTTPS between the two distributions; no bucket policy changes.
4. **Canonical host.** Set `site.productionUrl` to the host origin (`https://dataparade.io`) once the route works, so canonical links, Open Graph URLs, feeds, the sitemap and `llms.txt` name the host. Until then the pages name the Papyrus host. This holds for a backend whose edge is its own stack (`edgeDistributionArn`, as Data Parade has): the projection then takes its origin from `productionUrl`. A backend that creates its distribution sets `PAPYRUS_SITE_PUBLIC_URL` to that distribution's first alias, so a different `productionUrl` keeps its pages guarded (`noindex`); when that distribution is the origin behind the host's CDN, set `publication.distribution.publicOrigin` to the host origin (`"https://dataparade.io"`), and the projection names the host and is production when it equals `productionUrl`.
5. **Recent posts on the host.** With `publicData` on, the host reads `/posts/_data/latest.json` (title, url, summary, tags, date of the newest items) from the same origin in the browser; no CORS and no host rebuild.
6. **Look.** The `hooks` module supplies the host's header and footer (`masthead`, `footer`) and anything the head needs (`head_extra`, for example a script that follows the host's light/dark switch), and `web/css/site-theme.css` carries the host's tokens.

### Incremental projection, concurrency and repair

Publishing, saving a live item and unpublishing rewrite only the pages that depend on the item.

- **Dependency rule.** A projector declares, for every page that is not an item page, a digest of what the page renders from (`listing_inputs`). The engine compares the digests for the site before the change (the item as last projected, kept in `_papyrus/items/<item>.json` in the bucket) and after it, and renders only the pages whose digest moved. Membership, order, pagination boundaries and every field a card shows are covered because the digest is of the generated page content, not of a hand-kept table. `shared_inputs` is the same for what every item page depends on (navigation, the site's URL map for rewritten links): when it moves, the other item pages are re-rendered as a follow-up that writes only pages whose bytes differ (an asynchronous invocation of the function itself).
- **Write order.** New or edited item: its page, the listing pages that changed (sitemap last), pages that went away (a trailing pagination page), then the item state. Unpublished item: the listing pages and sitemap first, then the item's pages are deleted. A renamed item (unpublish, change the slug, publish) leaves nothing at its old address: the old address answers not found.
- **Concurrency.** Pages are always rendered from the stored data, never from the request. After writing, the projection reads the published `(id, versionNumber)` set again; if another publish moved it, the pages that depend on the difference (and the item itself, if it was edited again) are rendered again, up to three rounds. The item state is written before that re-read, so the last state written belongs to the last pages written. Two editors saving the same item are still rejected by `expectedContentHash`.
- **Failure.** A failed projection never fails the save: the response has `live: false`, and the function invokes itself once more asynchronously (`retryAttempts: 1`, on-failure destination: the dead letter queue). Every step is idempotent: the item state is written last, so a half-finished projection is redone from the old state.
- **Reconcile.** `papyrus system pages project --reconcile [--dry-run] [--json]` compares the published data with the bucket: an item page whose `papyrus-version` is not the published `versionNumber` (or that is missing), the page and state of an item that is no longer published, a listing page whose `papyrus-inputs` is not what the data now yields, a page the projector owns that nothing expects (stale cleanup), and nothing else (there are no redirects to compare). It repairs them (or, with `--dry-run`, only reports and exits 1 on drift); a large drift is repaired by `--all`. Theme and code changes are not drift; run `papyrus system pages project --all` after a backend deploy. `--item-pages` re-renders the item pages only. `--only <site-relative prefix>` limits the orphans it considers to that prefix. A reconcile never deletes a plugin's pages unless the plugin is known to be disabled, and a non-dry-run reconcile refuses when the plugin list (from `amplify_outputs.json` `custom.papyrusPlugins`, or `PAPYRUS_PLUGINS`) is unknown or differs from the deployed one; see "Reconcile and plugin pages" in [building-a-papyrus-static-site.md](building-a-papyrus-static-site.md).
- **Deletion guard.** `project --all` and `--reconcile` (and `papyrus knowledge snapshot write --reproject`) refuse, before writing any page, to delete the pages of an item that stays published, or more than a tenth of the stored pages (and more than 20). This is what a site configuration that no longer places a section, such as an out-of-date `--static-dir` checkout, looks like. The error lists the pages per top-level path, the published items and the first 50 keys, and exits 2. Fix the configuration, or pass `--allow-deletions` when the deletions are intended. With `--static-dir` in a git checkout that has an upstream, the command warns on stderr when the checkout is behind. The backend's own publish and deploy-render paths have no guard, and `--dry-run` only reports.

### Publish to visible

What an editor can expect from a Save of a live item, as measured on the production sites (PPY-409932, PPY-65d13a, PPY-f1df00):

| Step | Typical time |
| --- | --- |
| The mutation returns `live: true` | about 2 s warm; 8 to 14 s on a cold Lambda start (production Anth.us and Pilobol.us publishes) |
| Targeted invalidation call | 0.1 to 0.25 s |
| Edit start to new page visible at the edge (throwaway test, targeted invalidation) | 1.9 to 3.1 s; twelve edits one second apart converged within about 9 s |
| A new image, upload to visible | about 2 to 4 s (the renditions Lambda) |
| If the purge is lost or `invalidation` is `"off"` | the page lifetime: 300 s by default, 60 s with `cache.invalidation: "off"` |
| Pretext site, publish to visible | up to about two minutes (see [Hosting Pretext, for contrast](#hosting-pretext-for-contrast)) |

Say "seconds", not "instant". Browsers always revalidate HTML (`max-age=0`).

### Published and updated dates

A Story has two public times, both stored on the Item and copied to its PublishedItem (PPY-271940, epic PPY-156614, plan `docs/plans/revision-history-and-published-dates.md`):

| Field | Meaning | Changes when |
| --- | --- | --- |
| `publishedAt` | The moment the Story was first published. Every list orders by it (the `typeStatus` and `sectionStatus` indexes on `publishedAt`). | Never after the first publish. `save_story_version` carries it to every later version; a takedown and a republish keep it. |
| `versionPublishedAt`, `versionPublishedBy` | When, and by whom, the version now served went live. The public "Updated" time. | Publishing writes a PublishedItem (a new version, or changed content). Notes, section moves, links, ratings and re-renders never change it. A saved draft has neither field until it is published. |
| `versionCreatedAt`, `versionCreatedBy`, `changeReason` | The version's own record: who saved it, when, and the editor's "What changed" text. | Only when the version is saved. Publishing and unpublishing no longer overwrite them. |

A value that is absent is absent: nothing substitutes a default. `updatedAt` stays the last write of any kind and belongs to the newsroom work queues; nothing public reads it.

`papyrus stories backfill-published-dates` moves Stories published before this change to the meaning above, using only what their versions recorded (the earliest version whose `changeReason` is `publish`; an imported Story's earlier front matter date is kept). It is a dry run unless `--apply`, writes only rows that differ with each row's own `updatedAt`, and lists as `unclear` the Stories whose first publication cannot be derived, for a person to decide. See the agent CLI guide.

A publish at a scheduled time is a normal publish (PPY-085d0b, `docs/scheduled-publishing.md`): `publishedAt` stays the first publication, and `versionPublishedAt` is the moment it actually went live (not the scheduled moment), with `versionPublishedBy` reading `scheduled by <person>`.

`publication.timeZone` (an IANA name such as `America/New_York`) in the site's publication settings turns scheduled publishing on and is the zone editors pick times in; the deploy wires the EventBridge Scheduler role, a dead letter queue and its alarm for it. It needs the S3 projection publication. See `docs/scheduled-publishing.md`.

### What `content publish` reports, and its exit codes

`papyrus stories publish --id ID [--verify] [--verify-seconds N] [--json]` reports four stages on their own (PPY-f3b296). A purge or a check that fails never looks like a failed write.

| Stage | Statuses | What it means |
| --- | --- | --- |
| `saved` | `ok` | The data is published (version number). Failing here means nothing is live. |
| `projected` | `ok`, `scheduled`, `still-running`, `timed-out`, `failed`, `skipped`, `not-applicable` | The page is built. `pages` lists the page keys written. `still-running` is not a failure: the client stopped waiting while the page-building function was still working. `scheduled` is the operator (IAM) lane, which hands the work to the function and cannot see the result. |
| `invalidated` | `ok`, `skipped`, `capped`, `failed`, `unknown` | The edge cache was told to drop the old page. `paths` were purged, `skippedPaths` were not (targeted mode over its cap). `skipped` is the site's own setting. |
| `verified` | `current`, `stale`, `not-checked` | The public URL was fetched and its `papyrus-source-version` marker compared with the published version, with the same check `update-live` uses. Without `--verify` it is one fetch, and `stale` is only information (a site that lets pages age out is expected to be stale for a while). With `--verify` the command waits up to `--verify-seconds` (default 60) for the new version and `stale` is a failure. |

`--json` prints the same `stages`, plus `ok`, `exitCode`, `failedStage`, `verdict` (the words `update-live` uses, chosen from the stages in `publish_stages.verdict_for`) and, on a failure, `dataPublished`, `pagePublished` and `retry`.

The verdict follows the stages. `NOT LIVE` is a page that was not built, `STILL BUILDING` a page the function is still writing, `NOT PROJECTED` a publish that built no page (`--no-trigger`). A failed or capped purge is `PROJECTED BUT NOT PURGED`. A purge that was made (`invalidated: ok`) gives `LIVE` when the public page shows the published version, `PURGED BUT THE EDGE IS STILL STALE` when it does not, and `PURGED, NOT VERIFIED` when it was not checked. A purge that was not made (`invalidated: skipped`, `unknown` or `not-applicable`) never gives a `PURGED` verdict: it gives `LIVE` when the page is current, `NOT PURGED, THE PAGE IS STALE` when it is not, and `PROJECTED, NOT PURGED, NOT VERIFIED` when it was not checked.

| Exit code | Meaning |
| --- | --- |
| 0 | Every stage that ran worked |
| 1 | The data could not be saved or published (any `PublishError` other than the checklist) |
| 2 | The request could not run (bad flags, unknown story) |
| 3 | `checklist-open`: a required checklist step is open. `--json` lists them as `openSteps: [{"key", "label"}]`; the text output prints one `open step:` line each |
| 4 | The page could not be built (`failed`, or the function's own `timed-out`; running the command again is safe) |
| 5 | The page is still being built and was not confirmed (not a failure; run it again, or add `--verify`, which changes nothing already done) |
| 6 | The edge cache was not (fully) purged: refused, failed, or over the cap. The page is written |
| 7 | With `--verify`, the public page still showed an older version when the wait ended |

A script must check the exit code, not look for a marker in the text. The first failed stage, in the order saved, projected, invalidated, verified, decides the code. The call that builds the page now waits up to 120 s by default (`PAPYRUS_PROJECTION_TIMEOUT_SECONDS`) instead of the ordinary 30 s. Re-running a publish is safe: published data is not rewritten when unchanged and the pages are rebuilt from it. There is no job id to poll yet (that needs a backend change); `--verify` polls the public page instead, which needs the page address the signed-in lane reports.

### Refreshing pages on demand

The edge keeps a page for the cache lifetime (one hour, `s-maxage=3600`, on the production sites; `publication.cache`), and that stays the default. For the moments an edit must be visible now, explicit operations exist (PPY-105508). They are one definition (`src/papyrus_content/page_refresh/operations.py`) behind the command line, the MCP tools and the `refreshSitePages` mutation, so the three cannot differ.

**The one command an editor or agent needs:** `papyrus system pages update-live --story LINEAGE`. It re-projects the Story's page and Markdown twin, invalidates exactly those pages and the index and section pages that list it (both URL forms), then fetches the public page and checks it shows the published version (the source-version marker, below). It prints the paths, the count, the cost and a verdict (`LIVE`, `PURGED BUT THE EDGE IS STILL STALE`, `PURGED, NOT VERIFIED`, `NOT LIVE`, and for a skipped purge `NOT PURGED, THE PAGE IS STALE` or `PROJECTED, NOT PURGED, NOT VERIFIED`). A Story touches more than 5 paths, so the first call is a dry run that lists them; repeat it with `--run` to do it.

| MCP tool | Command (`papyrus system content ...`) | What it does |
| --- | --- | --- |
| `site_inspect` | `inspect-page --path /articles/x/` or `--story LINEAGE` [`--fix --run`] | Read only. Says exactly what is wrong with a page, stage by stage: the record (every version with state, stage, author and time, the current version and the published pointer), the stored page (`LastModified`, `papyrus-version`, the version it was rendered from by the marker), and the edge (status, age, last-modified, etag, `x-cache`, `s-maxage`, the marker version) for the `/dir/` and `/dir/index.html` forms and the twin. One verdict: `NOT PUBLISHED`, `PUBLISHED BUT NEVER RE-PROJECTED`, `PROJECTED BUT THE EDGE IS STALE` (with the exact command) or `EVERYTHING CURRENT`. `--fix` makes the smallest repair (update-live, or a purge of that page's three exact paths), subject to the same guard, and inspects again. |
| `site_update_live` | `update-live --story LINEAGE` | The whole loop above. |
| `site_refresh_pages` | `refresh --path /articles/my-story/ [--path ...]` | Purges each page under every URL form it is cached under, and its Markdown twin. |
| `site_refresh_story` | `refresh --story LINEAGE` | Purges the Story's page and twin, and every index page that lists it: the home page, its list page and its section page, and the pages of their paging that show it. |
| `site_refresh_indexes` | `refresh --indexes` | Purges the home page, every list page and every section page, with paging, archives, tag pages and twins. No Story page. |
| `site_rerender_pages` | `rerender --story LINEAGE`, `--indexes [--under /PREFIX/ ...]` or `--all` | Rebuilds pages from the hooks and templates the site has deployed now, without a content change, then purges what it wrote. `--under` (repeatable; `under` in the MCP tool) limits an `--indexes` re-render to the index pages whose URL path starts with a prefix, such as `--indexes --under /posts/`. The match is on the URL path alone (Papyrus knows no site's Story types), `/posts` stops at a path segment, and a prefix that matches no index page is an error that says so. `--all` is never one invocation of the content-actions function (a site of about three thousand pages outlasts the 15 minutes a function may run, and the retry met the first run's lease): it writes the listing pages, then hands every item page to the resumable item-pages pass, which stops at its own deadline and goes on in the next part. The job `--status` reports stays queued or running until that pass ends, and the item pages it writes age out with the HTML lifetime instead of being purged. The command's own invoke is never retried after a read timeout. |

**Guardrails, enforced by the tool and not by anyone's judgment.**

- **Hard cap per call: 25 paths** (`publication.cache.maxInvalidationPaths`, per site). Above it the call is refused before anything is written, and the message names the flag: `--force-paths N` (`forcePaths` in the MCP tools). Nothing implies it: `--indexes`, `--all` and a re-render never raise the cap, so a site with more index pages than the cap refuses `--indexes` until someone forces it by number, after reading the list.
- **Dry run first above 5 paths.** More than 5 paths is a dry run that prints the exact list until a second call adds `--run` (`confirm: true`). `--dry-run` forces a dry run at any size.
- **No wildcard.** Exact paths only; a `*` in a requested path is refused, and a long list is never collapsed to `/*` (only a site set to `"all"` does that above 10 paths; these operations never do). There is no whole-site purge operation. If one is ever added it needs its own, clearly named force flag.
- **Invalidation goes through the `content-actions` function**, not through the caller's AWS credentials. The signed-in command asks the `refreshSitePages` mutation (same editor groups as `publishItem`); the operator command invokes the function directly. Neither lane needs `cloudfront:CreateInvalidation`, and the function is where the cap and the dry-run rule live. A raw `aws cloudfront create-invalidation` bypasses the guard (this is what once purged 625 paths for one stale article): never use it, and agents are told never to.
- An explicit refresh invalidates when asked, whatever `publication.cache.invalidation` is. That setting only decides whether a Save purges.
- Cost: the first 1,000 paths a month are free, then 0.005 USD each. Every result prints the count and the most it can cost. The month's use so far is not tracked.

**Why every form.** CloudFront caches by the address a reader asked for, so `/dir/` and `/dir/index.html` are two cache entries for one page, and a `urls.style: clean` site also answers `/x` for `x.html`. Purging one form left the other stale in the 2026-11-08 sessions (the reverse happened in another). Every page is purged as `/dir/`, `/dir/index.html` and `/dir/index.md`; a page file `x.html` as `/x.html`, `/x` and `/x.md`. A bare path such as `/about` covers both the clean page and the directory page. Which index pages list a Story is read from the site's own projection plan (`index_page_keys` and `listing_keys_of` on the standard projector), so it follows the site's `projection.json` (sections, paging, collections, tags, archives, `urls.basePath`) and is not written for any one site. A projector without a plan (the generic Markus projector) refreshes the pages it generates.

**The source-version marker.** Every item page and Markdown twin the projection writes to the site bucket ends with `<!-- papyrus-source-version: N -->`, N being the published version it was rendered from (the S3 `papyrus-version` metadata says the same, but metadata does not reach the edge). `update-live` reads it from the public URL to say which version the edge serves. Pages written before this change have no marker until they are projected again (a publish of the Story, or `rerender`); a page without one verifies as "not verified", not as current.

**What it reports.** Writes and purges are separate outcomes: `rendered.ok` (re-render only; the pages written) and `invalidation.ok` with `status` (`invalidated`, `failed`, `refused`, `dry-run`, `not-requested`, `scheduled`), the exact `paths`, `count`, `cost`, and for each request the CloudFront invalidation `id` and `status`. `ok` is true only when everything requested worked. The command exits 1 when the write, the invalidation or the verification failed, and 2 when the request could not run at all (an unknown Story, a refused cap, a site that does not project pages). `--json` prints the same result an MCP tool returns.

**A re-render is a job you can ask about (PPY-4611d5).** A story re-render used to run inside one `refreshSitePages` call, which AppSync cuts off at about 30 seconds while the render goes on, so a slow story printed "Execution timed out" for pages that were being written. The CLI now sends `{"async": true}`: the function saves a job record (the same table and mechanism as publish jobs, keyed by scope, lineage, purge and `under`, so a repeat of the same request joins the running job), schedules the render as a task and answers at once with `jobKey` and `job`. The CLI asks `refreshSitePages` with `{"jobStatus": true, "jobKey": ...}` every 3 seconds, up to `PAPYRUS_PROJECTION_TIMEOUT_SECONDS` (120), and ends with one of: done (exit 0, the usual lines), `failed` (exit 1, with the reason), `STILL RUNNING, not failed` (exit 5, with the exact `--status` command to check) or `OUTCOME NOT KNOWN, not failed` (exit 5, when the start request itself got no answer). `rerender --status` takes the same arguments and asks once. A dry run is not a job and answers at once. **The CLI needs a backend that includes this change**: an older backend rejects the `async` input; there is no fallback to waiting inside the call.

**The connector never waits for a re-render (PPY-42436a).** The connector's function is stopped after 25 seconds, so `stories page refresh` starts the job (`async`) and answers at once with its `jobKey`; `stories page status <id> [--job-key KEY]` reads the job record once and says `done`, `failed` with the reason, `running` or `unknown`. A write that re-renders (tagging, linking) answers with a `rerender` block that lists each job key and says the re-render is not confirmed yet, or that it was refused and why. The scheduled task waits for a busy site's projection lease for as long as its invocation may run, less the drain reserve, not the default two minutes: on 2026-12-15 the re-render of the Bitcoin story after its concept tags was scheduled while a whole-site projection held the lease for 15 minutes, gave up after the two-minute wait and Lambda's two retries, and was lost.

**Scheduled re-renders.** A re-render of the index pages or the whole site can outlast one request, so after it passes the guard it is scheduled as an asynchronous task (`page-refresh-rerender`) that re-renders and then purges what it wrote; the answer says `scheduled` and the outcome is in the function's log (a failure goes to the dead letter queue). `rerender --story`, `update-live` and the purges run in the request. Because the work runs after the answer, the answer cannot say how many pages were written: it says how many pages the task was asked to rebuild (`rendered.requested`, printed as "asked to rebuild N pages"). `--dry-run` lists every page it would write (`rendered.wouldWrite`, printed as `would write /path`) and the count, and never says "wrote".

**What needs deploying.** The `refreshSitePages` mutation, the function code, and for a site whose `cache.invalidation` is `off` the kept `cloudfront:CreateInvalidation` statement and path alarm are a backend change: each site's backend deploys with the engine version that carries them. The operator command needs the site's content-actions function name (`PAPYRUS_CONTENT_ACTIONS_FUNCTION`, or `custom.publication.contentActionsFunction` in `amplify_outputs.json`) and `lambda:InvokeFunction` on it, which the publish command already uses. Until the function is deployed, the commands cannot run.

### Operations runbook

Run these with the site's credentials (the authoring role or an SSO profile) and `PAPYRUS_GRAPHQL_ENDPOINT` set, as in [Running the CLI locally](#running-the-cli-locally). Every projection command is idempotent and safe to repeat.

| Task | Command | When |
| --- | --- | --- |
| Re-render every page from the data | `papyrus system pages project --all` | After a backend or theme deploy, after the projector code changes, after a back-fill, to repair large drift |
| Re-render one item | `papyrus system pages project --item <item-id>` (add `--unpublished` for an item that is not live) | After `import-markus`, or to fix one page |
| Re-render all item pages only | `papyrus system pages project --item-pages` | After a change to shared page inputs |
| Re-render listings only | `papyrus system pages project --listings` | Listing code changed |
| Check the bucket against the data | `papyrus system pages project --reconcile --dry-run` | Routine check; exits 1 on drift |
| Repair drift | `papyrus system pages project --reconcile` | After a failed projection, or after the dry run reports drift; add `--allow-deletions` only if it refused and the deletions are intended |
| Render to a local directory instead of S3 | `papyrus system pages project --all --out DIR --static-dir DIR` | Parity checks against another build, local diff before a deploy |
| Make image renditions for existing media | `papyrus system pages create-renditions --backfill --dry-run`, then `--backfill` | After enabling `images` in `projection.json` |
| Copy media originals to the site bucket | `papyrus system pages create-renditions --backfill --originals` | Sites with `"media": { "originals": true }` |
| Redo one image | `papyrus system pages create-renditions --source <srcPath>` | After the pipeline settings change for it, or when a publish says its renditions are missing. Signed in it needs no AWS login (it rewrites the stored picture to wake the site's image function) |

`project --all` also uploads the site's static files (CSS, scripts, robots, 404 page). After a backend deploy that changes the projector or the theme, run `project --all` once; until then pages keep the previous chrome. With `reprojectOnDeploy: true` the deploy does this itself, with no personal credentials (below). A full run of the Anth.us site (230 files) took 77 seconds.

#### The dead-letter queue and reconcile

A projection that fails never fails the save. The response says `live: false`, the function invokes itself once more asynchronously, and if that also fails Lambda puts the event on the SQS dead-letter queue (its URL is `PAPYRUS_PROJECTION_DLQ_URL` on `content-actions`). A message in the queue means a page may be behind its data. Repair, in this order:

1. Run `papyrus system pages project --reconcile --dry-run` to see what is behind.
2. Run `papyrus system pages project --reconcile` to fix it. Stale pages and pages of unpublished items are both handled.
3. Purge the queue only after reconcile reports no drift. The queue is a signal, not a work list: reconcile reads the data, not the queue.

Routine habit: run the dry run after any deploy that touched `content-actions`. Nothing runs it on a schedule yet.

#### Merge is deploy: the post-deploy render

With `publication.reprojectOnDeploy: true` (the default for the publication a Markus site gets when it sets none; a site that spells `publication` out must set it), the backend deploy renders the whole site itself, so the release to `main` is the only step once the CMS Amplify app builds `main` automatically (branch `enableAutoBuild`, which the app-shell template sets and which the CMS app's `main` branch must keep). Nothing in the path needs a person's AWS access.

1. The deploy runs a custom resource in the site backend, only when something the render reads changed: its deploy token is a fingerprint (`fp-` and a content hash, `amplify/publication/render-fingerprint.ts`) of the content-actions render code (the definitions of the handler's deploy-render functions and of the modules the render can name, resolved from the source when the hash is computed (`amplify/functions/shared/render_code_hash.py`), so a release that changes only a command, an agent or a function the render never calls does not render, even in a module the render loads; `node scripts/render-code-closure.mjs` prints what it covers; on a consumer site, the hash of it that the npm package ships as `amplify/functions/content-actions/render-code-hash.json`, written by `packages/papyrus/scripts/stage.mjs` and checked by `packages/verify-packages.mjs`, so a Papyrus version bump that does not touch render code does not render), the site's bundled files (projector, `projection.json`, templates, styles, brand pack), the publication settings, the public origin and the enabled plugins, so a deploy that changes none of them leaves the resource's properties as they were and CloudFormation skips it. A rollback is recognised by the status of the stack running it (`UPDATE_ROLLBACK_IN_PROGRESS`) and renders nothing. The resource invokes the content-actions Lambda **synchronously** with the `deploy-render` projection task and waits (the function timeout is 15 minutes; a full Anth.us render took 77 seconds).
   Before it renders, `deploy-render` asks the live GraphQL API by introspection whether it serves every field the tools select (`papyrus_content/live_schema.py`), and waits up to five minutes while it does not. A deploy that adds attributes to a model updates the schema and the Lambda code together, and CloudFormation calls the schema complete before the API reliably validates queries against it (Machines on Machines, 5.107.2: `Field 'versionPublishedAt' in type 'Item' is undefined`). If the fields never arrive the deploy fails naming each missing `Type.field`. The same rule applies to the command-line tool: a `papyrus` version newer than the deployed backend selects fields the backend does not have yet, so deploy the backend release first.
2. `deploy-render` writes the static files and every listing page (`deploy_render_shell`: the theme, the home page and the section fronts, reading only the site index), queues the item-pages pass and asks for one `drain`, which builds waiting stories first and then every item page in parts that each stop 45 seconds before the function's end (PPY-664fac). Rendering everything in one run, as `project --all` does, passed the function's 15 minutes on Machines on Machines (about 2,000 items) on 2026-12-10 and was stopped with nothing written. Item states and the pages an item no longer renders are not touched by the function's deploy render; the dry run below reports such orphans and `papyrus system pages project --all` or `--reconcile` from the command line (no time limit) handles them. Then it runs `reconcile` as a **dry run**. Orphan pages and stale pages are reported and nothing is deleted, with one exception: an orphan page that the projector proves is the old address of a page written now (an edition's listing pages from before its path segments were translated, `es/articles/` for `es/articulos/`) is removed, and counted in `supersededRemoved`; its address then answers not found. `--all` and the dry run never delete otherwise. Repair stays a deliberate `papyrus system pages project --reconcile`.
   
   **A deploy render that cannot start is queued, never reported done.** When another projection holds the site's lease (a page refresh, a publish), the shell render cannot run inside the lease wait, and a deploy that answered "ok" without rendering would leave the new render fingerprint recorded with no static files written (Machines on Machines, 2026-12-14: no `web/assets`, `web/css` or `v=` hash, and a redeploy of the same commit would not have rendered). The task instead queues the `__deploy-render__` job in the same build queue as the item-pages pass and schedules a `deploy-render-shell` task as the backstop. The lease holder's drain builds it as soon as it is free, **before** waiting stories and the item-pages pass (it is short, and a deploy that has not rendered is not finished); it then queues the item-pages pass behind it. The log line and the custom resource's answer say `queued` (with the lease holder), never `skipped`, the drift metric counts one while it waits, and `jobs` status for `__deploy-render__` shows queued, running, done or failed. Specification: `features_backend/platform/deploy-render-queued.feature`.
3. A render that cannot run fails the deploy: if the function crashes or the platform fails (storage, the projector), the custom resource fails, the stack update fails and the Amplify build goes red with the failure in the build log. That is the point of the resource, and a deploy that cannot render is a bad deploy. **A Story whose own content cannot be rendered does not fail it** (markup the site does not know, a missing rendition, a bad citation): the render skips that Story, leaves its page as it was, renders the rest (the only other place a Story's body is parsed is the introduction of a section listing, an item named `index`: that listing is written without its introduction and the Story is reported the same way; feeds, the sitemap, `llms.txt`, `llms-full.txt` and the search index read front matter and the Story's source text and never parse a body) and lists it as `unrenderable` (item id, slug, error) in the result, the Lambda log and the `DeployRenderDrift` count, so the drift alarm is in ALARM for a day after the deploy. **A rollback never fails**: CloudFormation rolls back by updating the resource with the older properties, so an Update whose deploy token (`job-<n>` or `time-<n>`) is older than the one it replaces renders nothing and succeeds. Where a rollback cannot be recognised with certainty, the content rule above still holds: content never fails the resource on any event. Delete never fails. A render that succeeds returns its summary (pages written and the drift lists, at most 25 keys each) to the Lambda log and the CloudFormation resource data. The run also writes a CloudWatch embedded-metric line, `Papyrus/Projection` `DeployRenderDrift` (dimension `FunctionName`), and the backend creates an alarm that is in ALARM for a day after any run that found drift.

##### Recovery: a stack in UPDATE_ROLLBACK_FAILED

What happened on Machines on Machines (2026-11-04): a Story was published whose page could not be rendered (`Unknown directive 'image'`, the site had no `images` setting). The next deploy's `ReprojectOnDeploy` failed on it, the rollback ran the same render and failed too, and the root stack went to `UPDATE_ROLLBACK_FAILED`. The public site and the newsroom stayed up. This cannot happen from content now (see above), but a stack already in this state is recovered like this.

1. **Symptom.** The root stack is `UPDATE_ROLLBACK_FAILED`, and every later Amplify job fails at once with "being in UPDATE_ROLLBACK_FAILED state".
2. **Read the failed build log first.** It names the resource and the error that failed it.
3. **Continue the rollback on the ROOT stack, skipping the nested resource**, with the nested stack's full **name** (not its logical id; the logical id answers "Stack [...] does not exist" and changes nothing):
   `aws cloudformation continue-update-rollback --stack-name <root stack> --resources-to-skip <full nested stack name>.ReprojectOnDeploy`
4. **Poll the status; do not trust `aws cloudformation wait stack-rollback-complete`.** It can return failure at once because the status has not changed yet. Poll `describe-stacks` until the root stack is `UPDATE_ROLLBACK_COMPLETE`.
5. **Fix the cause** (here, the site setting; with images and citations on by default, an older site needs the release that has them), then run the deploy again.

The 404 page is stored by the writer itself with `Content-Type: text/html` and no `Cache-Control`, because CloudFront serves it through the error-response path where no viewer-response function runs. No follow-up script is needed after a render.

#### The 404 page and its headers

Missing pages must return HTTP 404 with the site's own `404.html` body. On the S3 projection:

- S3 answers a request for a missing key with 403, not 404, when the caller has no list permission (the OAC grant is read only), so a pure S3 distribution maps **both** 403 and 404 to `/404.html` with response code 404 (`CustomErrorResponses`). The projector must emit `404.html` as a static file.
- **Distributions with CMS behaviors must not use `CustomErrorResponses`.** They apply to every cache behavior, so the 403 and 404 of the CMS origin on `/api/*` (a same-origin rejection, `/api/reader/*`, `/api/auth/prospectus/*`) would be replaced by the 404 page. Such a distribution serves the 404 page from the default behavior with a Lambda@Edge `origin-response` function instead (`infra/edge/s3-projection-cms.yaml`, explained in `infra/edge/README.md`). Verify with a cross-origin `POST` to `/api/newsletter/subscribe` (the origin's JSON error, not HTML) and a random missing page (404 with the styled body).
- **Header caveat.** On a pure S3 distribution the error page is served through the distribution's error-response path, so headers set by a response-headers policy or a viewer-response function can differ from those of a normal page, and the error response is cached for the error-caching minimum TTL. Do not assume the 404 carries the same `Cache-Control` or security headers as the pages. After any edge change, request a random missing path and one missing `.html` path and compare status, `content-type` and `cache-control` with the previous host. The Anth.us cutover checked exactly this and the 404 headers were unchanged.
- The viewer-request function redirects `/x.html` to `/x/` for pages (except the listed served files such as `/404.html`), and rewrites `/x/` to `/x/index.html`. These are the configured pattern rules of `projection.json` `redirects.patterns`; there is no per-page redirect store.

#### Own CloudFront in front of the bucket (`papyrus-edge-*`)

Public hosts do not use Amplify custom domains for the static site. Each site has an edge stack `papyrus-edge-<site>` in the production account: a CloudFront distribution with its own ACM certificate and aliases, an S3 origin on the site bucket through an origin access control (OAC) that admits only that distribution, a CloudFront Function for the configured pattern rules and directory indexes, and the 403/404 error responses above (or, with CMS behaviors on the same host, the origin-response 404 function that replaces them). The site backend can create a distribution itself (`distribution: { create: true, aliases, acm }`) or accept an existing one (`edgeDistributionArn`). Existing sites keep their hand-run edge stacks and only swap the origin.

Why: Amplify domain management ties a hostname to one app in one account, deletes and recreates the CloudFront distribution and certificate when an association is deleted, and can sit in `PENDING_VERIFICATION` with a validation record that already matches (see [Cross-account domains](#cross-account-domains)). Owning the distribution removes the reader app from DNS and certificates; a change is a CloudFormation change set with a one-command rollback. Pretext sites stay on Amplify domains.

### Migrating from the Amplify reader

Order of operations that worked for Pilobol.us and Anth.us (each step reversible until the last):

1. **Project into the bucket without touching live.** Deploy the backend with `backend.publication`, run `papyrus system pages create-renditions --backfill`, then `project --all`.
2. **Prove parity.** Compare the bucket tree with the reader build from the same data (a full-tree diff, modulo cache-bust tokens). On a test distribution, compare status, `cache-control`, `content-type` and body for a list of live paths, every configured pattern rule, and the 404 behaviour, against the live site.
3. **Flip the origin** on the existing edge stack with a change set (aliases, certificate and DNS do not move). Poll the hostname every few seconds through the change; the Anth.us flip had zero non-200 in 152 samples.
4. **Stop triggering the reader.** Remove the reader app id from the site config so a publish no longer starts an Amplify build (the build retries were most of the 9.8 s Pilobol.us publish).
5. **Keep the reader app for a quiet week** as the rollback origin, then retire it (the retirement runbook is in the operator's notes; deleting the app is a human step).

Known differences to expect after a flip: the cache-bust token does not cover media, sitemaps are `application/xml`, and content-type may carry a charset.

### Rollback

- **A bad edit.** Restore the previous version of the item in the newsroom and save: that is a normal save and re-projects. S3 versioning keeps earlier copies of each page for 90 days for single-page undelete, but it does not roll back a whole site, and it does not record who changed what.
- **A bad write to newsroom data.** Every Amplify Data table has point-in-time recovery for 35 days. A restore creates a new table that an operator compares and copies back from; S3 attachments are not covered. See [restoring newsroom data](automated-processes.md#restoring-newsroom-data).
- **A bad site-code or theme deploy.** Redeploy the previous code, then run `papyrus system pages project --all`. Pages mix old and new chrome for about the length of that run.
- **A bad edge change.** Update the edge stack with the previous template (or the previous change set's template). Aliases and DNS never moved, so this is the whole rollback.
- **Back to the Amplify reader.** While the reader app still exists and has not been deleted, swap the origin back with the edge stack's previous template and re-enable the reader id in the site config. After the reader app is deleted, this path is gone.

### Hosting Pretext, for contrast

A Pretext site is one Amplify `WEB_COMPUTE` app (Next.js), with no S3 site bucket and no projection. The server reads published models over the guest identity pool at request time and Next caches each page for its `revalidate` lifetime. Publishing calls the reader's `/api/revalidate` ([Revalidation secret](#revalidation-secret-pretext-sites)). Pages are therefore never "behind" in the projection sense, there is nothing to reconcile, and the bound on staleness is the Amplify CDN layer, about two minutes after a publish. The Amplify CDN cannot be purged, so a site that needs faster freshness puts its own CloudFront in front and lists it in `backend.revalidateDistributionIds`. The Amplify console traps below apply to Pretext sites and to every CMS app.

### Amplify console traps

- **Connecting GitHub in the console overwrites app state.** It can replace the `buildSpec` and the branch environment variables, replace the service role, flip `platform` from `WEB_COMPUTE` to `WEB`, and delete and recreate the stack's branches, which removes the `staging` branch and all branch variables. Record `get-app` and `list-branches` before and diff after; the repair steps are in [Verify and repair after connecting](#verify-and-repair-after-connecting) (Papyrus#184 documented the cross-account part).
- **Amplify domain APIs.** One hostname belongs to one Amplify app across accounts. Deleting an association deletes its distribution and certificate, and a new association gets new ones, so a delete-first cutover has real downtime and no undo. Associations can stick in `PENDING_VERIFICATION` for 30 minutes or more even with a correct validation record. Prefer not to use them for static sites at all (the `papyrus-edge-*` pattern above).
- **Redirect and 404 rules are app config.** They reset if the app is recreated; keep them in the template (`reader.redirects`) for Amplify readers, and in the edge stack for the projection.

### Projection lease (one projection at a time)

Every projection that writes a site bucket (`project`, `project_all`, `project_listings`, `project_item_pages`, a non-dry-run `reconcile`, so also `papyrus system pages project`, `knowledge snapshot --reproject`, the deploy-time render and publish-time item projections) takes a lease first and gives it back in a `finally`. Dry-run reconciles, `--out` and `--from-dir` projections write nothing live and take none.

- Table: `papyrus-projection-locks` (one per account, created by the cloud knowledge run stack). Partition key `publication` (string) is the site bucket name (`PAPYRUS_SITE_BUCKET` or `--bucket`). Attributes: `owner`, `acquiredAt` (ISO), `expiresAt` (epoch seconds, also the DynamoDB TTL attribute), `purpose`.
- Discovery: env `PAPYRUS_PROJECTION_LOCK_TABLE`, else the SSM String parameter `/papyrus/projection-lock/table-name`. Neither found means no lease and projection runs as before. A parameter that exists but cannot be read (access denied) fails loudly.
- The key depends on the tenancy mode (`papyrus_content.projection.lease.lease_key`, which asks `is_shared_stack()`). A dedicated stack keys the lease by the bucket name, whether or not a tenant id is set, so a site that already runs with one keeps its key. A shared stack keys it `<bucket>#<tenant>`, so tenants in one bucket project at the same time and queue only behind their own projections; a projection there with no tenant (`PAPYRUS_TENANT_ID`) is refused with `ProjectionTenantRequired` before any lease is taken. The table and its `publication` hash key are unchanged. Spec: `features_backend/tenancy/tenant-fair-projection.feature`.
- Acquire is a conditional put (no item, or `expiresAt` in the past), so a crashed holder blocks nobody for more than the 30 minute TTL. A lease taken in the content-actions function never expires later than 30 seconds after that invocation's end (`ProjectionLease.expires_by`, set from the invocation's remaining time), however often it is renewed: a function stopped by its timeout runs no `finally`, and before this its lease blocked every publish for the rest of the half hour (PPY-664fac). Release and renew only touch an item the caller owns; long writes renew halfway through the TTL.
- A held lease is retried with exponential backoff and jitter (1, 2, 4, 8, then 15 seconds) for `PAPYRUS_PROJECTION_LOCK_WAIT_SECONDS` (default 120; the scheduled cloud run sets a longer wait). Then the projection raises `ProjectionLeaseHeld`. In the content-actions Lambda that becomes a failed projection task (Lambda retry, then the dead letter queue), and a publish-time projection schedules the same retry.
- `PAPYRUS_PROJECTION_LEASE_PURPOSE` labels the holder (for example `cloud-run projection`).

#### Publish builds as jobs (PPY-3acc8d)

AppSync gives a Lambda resolver about 30 seconds, so a `publishItem` that waits for its pages on a large site always looked like a timeout. The CLI's publish (`papyrus stories publish`, signed-in lane) now sends `{"id", "async": true}`: the function saves the data, starts the build as an asynchronous task of itself and answers at once with `projection: {jobId, state, joined}`, the page's `itemPaths` and `url`. The CLI then asks `publishItem` with `{"id", "jobStatus": true}` every 3 seconds, up to `PAPYRUS_PROJECTION_TIMEOUT_SECONDS` (120), and reports `projected`, `failed` or `still-running` (exit 5, not a failure). The console's Publish button still builds inline; its lease wait is now 20 seconds so it answers inside AppSync's limit, and a held lease schedules the build. `papyrus stories unpublish` and `papyrus stories retire` do the same (PPY-f171b4): `unpublishItem` takes `{"id", "async": true}`, saves the data, and answers with a job that the CLI follows through `publishItem` `jobStatus`. Rewriting listings and feeds can outlast AppSync's 30 seconds, so these commands no longer report "Execution timed out" for work that is still going: they end `projected` when the job is done, `still-running` (not a failure) when `PAPYRUS_PROJECTION_TIMEOUT_SECONDS` passes first, and `failed` only when the job fails. A backend that predates this (it builds the pages inside the call) is refused with a message to deploy one that includes PPY-f171b4; there is no fallback to waiting in the call.

- Records live in the lock table, under keys of their own (no new table, index or permission): `<bucket>#publish-job#<item id>` (the item's latest job: `jobId`, `state` queued, running, done or failed, `version`, times, and the `outcome` the CLI reports; expires after a day) and `<bucket>#publish-queue` (string set `items`).
- A request for a story whose job is still queued joins it (that build reads the data when it starts); so does a request for the version a running build is building. A job untouched for 15 minutes is treated as gone.
- A build waits at most 10 seconds for the lease. If it is held, the story stays queued and the task fails, so Lambda retries it once a minute later. Whoever holds the lease (a build, the item-pages follow-up, `project --all`, the deploy render) builds the queue before letting go, or schedules a `drain` task when it finishes; a retry whose job is already done does nothing.
- The item-pages follow-up is one job too (`__item-pages__`): while one is queued, further publishes do not schedule another.
- The item-pages follow-up runs in parts (PPY-664fac). Rendering every item page grew past the function's 15-minute limit on Machines on Machines (about 2,000 items) on 2026-12-09, and a function stopped by its timeout never releases the lease: for the 30-minute TTL every publish failed twice and went to the dead-letter queue, and the next holder re-ran the same pass first and was stopped again. Now a part stops 45 seconds (`DRAIN_RESERVE_SECONDS`) before the invocation's end, sets the job back to `queued` with `resumeAfter` (the last item id it rendered; items go in id order), releases the lease normally and schedules a `drain` that goes on from there. A publish that asks for the pass while it runs or waits part way sets `rerun` instead of starting another, and the pass then runs once more from the start when it ends. The drain builds queued stories before the pass, and starts a story only while the time left is more than the longest build it has seen in that invocation. Spec: `features_backend/stories/item-pages-in-parts.feature`.
- **A busy drain can retry the same paused item-only pass once (PPY-ad356a, narrow slice).** The existing lease wait stays at most 10 seconds for every drain. Only if the durable queue has exactly the same paused item-pages job and checkpoint both before and after the failed acquisition does the scheduled worker fail for Lambda's existing one redelivery (within its one-hour event age). If a Story or deploy-shell task shares the queue, the queue empties, or the checkpoint moves, the worker keeps the ordinary busy result. There is no second scheduled drain here, no replacement job, lease policy change, or longer wait. A holder that lasts past the redelivery can still strand the queued checkpoint; this is not general recovery or a fix for the other task types covered by PPY-ad356a.
- **An interactive page update takes its turn between builds (PPY-bd5987).** On 2026-12-15 `system pages update-live` and `stories page refresh` failed for hours after two deploys (`Projection lease ... held by (lambda projection)`): a drain held the lease for the whole invocation and asked for a fresh drain the moment it let go, so a task polling for a free moment never found one. Now a page refresh a person or agent waits on (`refresh_service` with no `lease_wait`) takes the lease as `interactive`: when it finds the lease held it writes one short-lived waiting marker beside the lease in the lock table (`<lease key>#interactive-waiting`, one item written and read by key, expiring with the task's own wait), and polls every two seconds at most. Everyone else defers to a standing marker before taking the lease; the drain asks for it (one read) after each build and lets go with `yield_to_interactive`, taking the lease back only after the waiting task has had its turn; an item-pages part checks it every two seconds (`INTERACTIVE_CHECK_SECONDS`) and ends early like at its deadline, and the pass goes on in the next part. The task waits up to `INTERACTIVE_LEASE_WAIT_SECONDS` (25, inside the 30 seconds AppSync allows a call); the wait is bounded, and a marker whose task has gone delays nobody past that. If the drain cannot take the lease back within its own 10-second wait, it stops, leaves the rest queued and the hand-on after release asks for a fresh drain. The work costs one read and at most one write per build; nothing scans. Specification: `features_backend/platform/interactive-page-update-during-drain.feature`, `procedures/newsroom/tests/test_drain_fair_turn.py`.
- What one publish costs no longer grows with the site: the bodies that `llms-full.txt`, a section's introduction and the item-pages follow-up need come from `_papyrus/bodies.json.gz` (kept per published version, written under the lease), not from two AppSync reads per Story; the published summaries are read in pages of 1,000. Pages rendered again with the bytes the bucket already holds are not named for the edge purge (and are written again only when their inputs digest changed). Spec: `features_backend/platform/publish-cost.feature`, `features_backend/stories/publish-jobs.feature`.

The error reads: `Projection lease for <bucket> is held by <owner> (<purpose>) until <time>; waited <n>s. Another projection of this publication is running. Retry when it finishes; if its holder crashed, the lease expires by itself. To clear it now: aws dynamodb delete-item --table-name <table> --key '{"publication":{"S":"<bucket>"}}'`. On a shared stack the key is `<bucket>#<tenant>`.

Inspect: `aws dynamodb get-item --table-name papyrus-projection-locks --key '{"publication":{"S":"<bucket>"}}'`. Clear a stuck lease only after confirming the holder is gone: the same command with `delete-item`.

### Holding a newsroom for a move

Before a newsroom is moved to another account, put the old one on hold so nothing can change between the final copy and the cutover. A hold refuses every write and keeps reading and the public pages working. It is reversible and visible in the console.

```bash
papyrus system newsroom hold status --outputs stack:<backend root stack> --profile <profile> --expect-account <account>
papyrus system newsroom hold on     --outputs stack:<backend root stack> --profile <profile> --expect-account <account>
papyrus system newsroom hold off    --outputs stack:<backend root stack> --profile <profile> --expect-account <account>
```

- **How it works.** `on` puts one Deny statement, with the Sid `PapyrusNewsroomHold<UTC yyyymmddThhmmssZ>`, into the resource policy of every DynamoDB table and the policy of every bucket of the backend (denied: `PutItem`, `UpdateItem`, `DeleteItem`, `BatchWriteItem` and the PartiQL writes on a table; `PutObject`, `DeleteObject`, `DeleteObjectVersion`, `PutObjectTagging` in a bucket). Existing statements are kept as they were. The statements are the whole hold: there is no second flag, and `status` and the console banner read them. Policies are the one place every writer passes through (console, signed-in CLI, functions, the monitoring router, the procedure runner, uploads, inbound email), whatever release it runs, and the control-plane calls that edit a policy are not denied, so `off` always works.
- **Finding the targets.** The command lists the tables and buckets in the root stack you name and in every stack nested in it, at run time, so it needs no list of names and works on any release. The projection lock table (`papyrus-projection-locks`) is shared by every site and lives outside the backend's stacks, so it is never held; a held site bucket stops the projection from writing anyway. Only the newsroom's content is held, chosen by name: every data-model table (`Custom::AmplifyDynamoDBTable`), the story activity and reference word index tables, the media bucket and the site bucket. Sign-in and session tables (CLI remote login, MCP grants, rate limits), the Amplify codegen and model-introspection buckets and deployment buckets are never held, so reading, signing in to the CLI and MCP all keep working. `status` prints the count of held tables and buckets, and `--json` lists their names.
- **`on` is safe to repeat.** A second `on` changes nothing and keeps the first start time (the "since" in every message). If a hold reached only some targets, `status` says it is partial, names the targets that differ and says to run `on` again (to finish) or `off` (to lift).
- **`on` refuses while a scheduled publish exists.** A publish that fires during the hold would fail into the dead letter queue and be lost, so the command names the one-off schedules (`papyrus-pub-<site>-...`) and stops without changing anything. Publish or reschedule those Stories first.
- **`off`** removes only the statements whose Sid starts with `PapyrusNewsroomHold` and deletes a policy that has nothing else left.
- **What people see.** On a release that includes the hold, a refused write reads "This newsroom is on hold for a move. Reading works; saving is refused until the hold is lifted." (the command line adds no credential advice, and the console shows the same words), and every console page shows a banner with the start time, asked for once when the page loads (the `newsroomHold` query reads the Item table's policy). **On a release that predates the hold (the old Papyrus 5.92 source), a refused write shows AWS's raw access-denied text and there is no banner.** That is deliberate: the hold needs no redeploy of the source, and the text is not worked around.
- **A monitor delivery** (the Anthus-account router writes References over IAM) is refused like any other write; the router keeps the route, backs off up to six hours and delivers on a later run after the hold is lifted. It logs `{"delivery": "held"}` rather than an error.
- **The copy checks it.** `papyrus system content copy-backend` prints the source's hold state in its header (`held since <time>`, or `not held: writes may land after this copy`; unknown when `--source-outputs` is not a stack) and `--json` carries it as `sourceHold`, so the final copy step can check it.
- A redeploy of the backend's stack can rewrite a bucket policy that CloudFormation manages and so lift the hold on that bucket; `status` shows it as partial. Do not deploy the source during a hold.

Spec: `features_backend/platform/newsroom-hold.feature`.

## Anti-patterns

| Anti-pattern | Why it fails |
| --- | --- |
| Threat Intelligence–style **Papyrus fork** | Second product repo + own `WEB_COMPUTE` app per publication; hosting knowledge lives in folklore |
| **Pod-only README** | Next agent copies Pilobolus by accident; no Papyrus template |
| **Cargo-cult SSR `amplify.yml`** | Markus site runs `npm run build`, `ampx pipeline-deploy`, ships `.next`; build breaks or wrong stack |
| **Shared p.apyr.us Amplify app** | Couples unrelated publications; forbidden for Pilobolus CMS |
| **Expect `/newsroom` on static reader** | Markus `WEB` app has no Next.js server; use the newsroom subdomain on the CMS app |
| **Wrong domain zone** (`pilobil.us`) | Typo domain; certs and links diverge from **pilobol.us** |
| **Commit `web/dist/`** | Stale HTML in git; CI drift |

## Related docs

- Renderer axis: [`docs/pluggable-publishers.md`](pluggable-publishers.md)
- New publication bootstrap: [`docs/new-publication-from-corpus.md`](new-publication-from-corpus.md)
- Agent preflight for AWS: `AGENTS.local.md`, `AGENTS.md` (Site hosting pointer)

## Analytics (Google Analytics 4)

The Markus page shell has one optional site-wide setting for analytics,
`SiteChrome.ga_measurement_id`. Set it in the publication's build code (never
from article content), typically only for production builds:

```python
chrome = SiteChrome(
    site_name="Example",
    ga_measurement_id="G-ABC123DEF4" if os.environ.get("PRODUCTION") else None,
)
```

When set, every page rendered through `render_page` gets Google's standard
gtag.js snippet in `<head>`, after `head_html` and before the stylesheets. The
default `None` emits nothing, so existing publications build byte-identically.
The id is validated against the GA4 pattern (`G-` plus alphanumerics); anything
else raises `ValueError`.

`ga_owner_opt_out=True` additionally emits a tiny script before the snippet:
visit any page with `?notrack=1` once per browser to stop counting that browser
(localStorage flag `<sitename>-no-analytics`, which sets Google's
`ga-disable-<ID>`); `?notrack=0` turns counting back on.

### Consent Mode v2 and the consent banner (opt-in)

`SiteChrome.consent_mode` (requires `ga_measurement_id`; `None` by default, which
leaves pages byte-identical) emits Google Consent Mode v2 defaults before
`gtag('config')`, a first-party banner just before `</body>`, and its stylesheet
in `<head>`. In a projection settings file, give `chrome.consent_mode` a mapping
of `ConsentModeSettings` fields; `{}` takes every default.

```json
{"chrome": {"ga_measurement_id": "G-ABC123DEF4", "consent_mode": {"privacy_policy_url": "/privacy.html"}}}
```

- Visitors in `denied_by_default_regions` (shipped: EEA, GB, CH) start with all four
  signals denied; everywhere else starts with `analytics_storage` granted and the
  three `ad_*` signals denied. Region detection is gtag's, never client-side.
- Accept all grants and Reject all denies all four signals via
  `gtag('consent','update')`. The choice is stored in localStorage under
  `<sitename>-consent` with `policy_version` and `retention_days` (default 183);
  raising `policy_version` re-prompts everyone.
- To let visitors change their choice, place
  `<a href="#" data-papyrus-consent-reopen hidden>Cookie settings</a>` in
  `footer_html` (the script unhides it, so it never shows without JS), or add a footer link whose href is `#cookie-settings` (for the standard front end's `footer.columns`, which cannot carry attributes), or call
  `window.papyrusOpenConsentChoices()`.
- `analytics_only: true` (off by default) keeps `ad_storage`, `ad_user_data` and `ad_personalization` denied after every choice: Accept all grants only `analytics_storage`, and the default banner text says the cookies are not used for advertising. Use it for sites that run no advertising.
- **Region-aware notice (opt-in).** `region_lookup: true` skips the banner for visitors who do not need it; see
  [region-aware consent](region-aware-consent.md). Settings: `region_lookup` (default `false`: the banner shows to everyone
  without a stored choice, exactly as above), `region_lookup_address` (default `/_papyrus/consent`, a site-absolute path),
  `region_lookup_timeout_milliseconds` (default 1500, 100 to 10000), `denied_by_default_regions` (replaces the shipped list)
  and `additional_denied_by_default_regions` (adds to it). Every region must be an ISO 3166 code; with `region_lookup` on it
  must be a two-letter country code, because the edge decides by country. A wrong value fails the projection with a message
  naming the setting.
- Banner wording (`banner_heading`, `banner_message`, `accept_label`,
  `reject_label`, `banner_region_label`, `privacy_policy_url`,
  `privacy_policy_label`) is plain text, HTML-escaped on output. The shipped
  wording is a draft that the site owner must approve.

### Events and address redaction (on whenever a measurement id is set)

With `ga_measurement_id` set, every page also gets two small inline scripts. Nothing changes for a site without an id.

- **Address redaction.** Before `gtag('config')` the page sets `page_location` and `page_referrer` to the address with
  identity-bearing query parameters (`token`, `email`, `ss`, `user_id`, `handle` and similar names), any value that looks
  like an e-mail address, a `ss1_` subject or a long opaque token, and the `#fragment` removed; the same patterns are replaced
  in the path. Campaign parameters such as `utm_source` are kept.
- **`window.papyrusAnalytics.track(name, params)`** sends only these events, with only these parameters, and drops any value
  that looks like an identity. It can never set `user_id`.

  | Event | Parameters | When |
  | --- | --- | --- |
  | `cta_click` | `cta_text`, `cta_location`, `link_url` (host and path only) | automatically, for a link marked `data-cta-location="<place>"` (`[a-z0-9_-]`, up to 40) and for any link to `anth.us/engage` (place = its `cta` query value); text is the link text or `data-cta-text` |
  | `sign_up` | `method` | the newsletter plugin's confirmed page, once per tab session, only with its token |
  | `generate_lead` | `form_id`, `lead_source`, `solution` | a form with `"conversionEvent": "generate_lead"`, only when its endpoint answers 2xx |
  | `view_promotion`, `select_promotion` | `promotion_id`, `promotion_name`, `creative_name`, `location_id` | reserved for sponsor units; the engine fires neither |

  A link inside an element with `data-promotion-id` never reports `cta_click`: a sponsor unit is a promotion, not a call to
  action. Never report a conversion on submit; report it from the success answer. Contact calls to action should point at
  `https://anth.us/engage/?solution=<Product>&cta=<location>`.

### Subscription and notification events

A site that enables the `notifications` plugin and sets `ga_measurement_id` also loads `/_plugins/papyrus-notifications-analytics-v1.js`
on the notifications pages (`/notifications/`, `confirm`, `confirmed`, `preferences`, `unsubscribe`, `unsubscribed`, `expired`), before
the pages script. A site without an id, and a guarded (staging) build, loads no event script. It is a first-party external file, so the
strict CSP still holds, and it sends through the page's own `gtag`: Consent Mode is the only gate. A reader who accepted analytics is
measured; a reader who declined sends only the cookieless pings Consent Mode allows. The script stores nothing (no cookie, no
localStorage, no sessionStorage) and never sets a client id or user id. Events come from the page, never from the server (which has
neither a client id nor the reader's choice). When analytics is blocked the pages work the same and send nothing.

| Event | When |
| --- | --- |
| `subscribe_start` | the subscribe form is focused or submitted, once per form |
| `subscribe_submitted` | the service accepted a subscribe request (it answered that the reader should check their email) |
| `subscribe_confirmed` | the confirmed page is opened with its token |
| `preferences_changed` | the manage page opens after a save |
| `unsubscribe` | the unsubscribed page is opened with its token, or the manage page after "Unsubscribe from everything" |
| `subscribe_error` | a subscribe request fails or is refused, or a page cannot reach the service |

Parameters (only these): `kind`, the id of the list the event is about (several joined by commas, `all` for every list; the offered
state carries no kind, so the list id is the signal); `form`, the signup placement (the component's `form-id`, default
`notifications`, omitted where a page does not know it); `page_type`, one of `subscribe`, `confirm`, `confirmed`, `preferences`,
`unsubscribe`, `unsubscribed`, `expired`, `other`. Every event also sets `page_location` to the page's origin and path, so a confirm or
manage link's token never reaches Google. A value that looks like an address, a token or a subject is dropped, and nothing else can be
set. An event for arriving on a page (`subscribe_confirmed`, `preferences_changed`, `unsubscribe`) is not sent when the page is
reloaded or reached with the back button, so a reload does not count twice. `issue_open` is never sent: an open needs a tracking
pixel, which the email renderer forbids, and Apple Mail privacy makes it meaningless; clicks to the archive are measured by the archive
page's own page view with the UTM on the link. Specs: `features_backend/readers/notifications-analytics.feature`.
- **Documentation sites.** `DocsSiteConfig.ga_measurement_id` (CLI `--ga-measurement-id`) turns all of this on for the docs
  builder with the shipped consent defaults, a "Cookie settings" footer link, and a banner privacy link to
  `privacy_policy_url` (CLI `--privacy-url`, default `https://anth.us/privacy/`).  Point `contact_url` at `https://anth.us/engage/?solution=<Product>&cta=<location>` and the footer's Contact us link reports `cta_click`. Empty keeps analytics off.

## `SITE_ENV` and `PAPYRUS_CONTENT_SOURCE` (staging for Pretext sites)

Two environment variables select what a deployment serves and how it presents
itself. Both are read by `lib/site-env.ts`.

| Deployment | `SITE_ENV` | `PAPYRUS_CONTENT_SOURCE` |
| --- | --- | --- |
| Production | `production` | unset or `published` |
| Pretext staging | `staging` | `drafts` |
| Static staging (Markus) | `staging` | `published` (with `PAPYRUS_STAGING_PREVIEW=static`) |
| Local development | unset (`development`) | unset or `published` |

- `SITE_ENV=production` on an Amplify branch other than `main` (`AWS_BRANCH`)
  resolves to `staging`, so a mis-configured branch stays guarded.
- `drafts` reads the `Item`, `Edition`, `EditionItem` and `MediaAsset` models
  over the signed-in editor's Cognito session (`userPool`, from request
  cookies), uncached. `published` reads the `Published*` models over the
  identity pool (guest). A signed-in user who is not an editor or admin cannot
  read `PublishedItem` over `userPool`, so the two modes use different auth
  modes by design.
- `PAPYRUS_CONTENT_SOURCE=drafts` is refused unless `SITE_ENV=staging`: the
  server fails when `lib/content-repository.ts` loads. **Production never sets
  `drafts`.**
- `/robots.txt` comes from the package's `app/robots.ts` (`lib/robots-policy.ts`):
  `Disallow: /` for staging and development, `Allow: /` for production (no
  sitemap line; Papyrus ships none), and `Disallow: /` always on a CMS-only
  host whose `rootRoute` is `newsroom`, because that host is an editing UI. A
  site-owned `app/robots.ts` overrides it. Consumers need a package version
  whose route manifest lists `app/robots.ts` (releases after next.37) and a
  `papyrus-app sync`.
- Not production means: `Disallow: /` in `robots.txt`, `noindex` meta and
  `X-Robots-Tag`, a "STAGING" banner, and no analytics (`analyticsAllowed()`).
- On a staging deployment the middleware redirects anonymous visitors to
  `/newsroom` (sign-in), returns 403 to signed-in users outside the `editor`
  and `admin` groups, and AppSync enforces the same rule on the data. The
  staging origin must be in `PAPYRUS_OAUTH_REDIRECT_URLS` for hosted-UI
  sign-in.
- Build time: `drafts` reads need the request's cookies, so `next build` cannot
  enumerate editions or articles. `generateStaticParams` returns no routes
  when the content source is `drafts` (`lib/reader-static-params.ts`); the
  edition and article routes render on demand per request. Production
  (`published`) still prerenders every published edition and article.
- Known gap: Pretext index pages list items through editions; a CMS draft that
  is not in an edition is reachable at `/articles/<slug>` only.

Check a running deployment with
`node scripts/check-staging-guards.mjs <base-url> <staging|production>`.

## Static staging (Markus sites)

A Markus-static site previews its DRAFT build on the CMS app's `staging`
branch. The preview is a prebuilt site stored in the private `preview/` prefix
of the media bucket and served by a gated Next route. Design: `docs/standard-site.md`
section 1.10.

Environment on the staging branch (never on `main`):
`SITE_ENV=staging`, `PAPYRUS_STAGING_PREVIEW=static`,
`PAPYRUS_CONTENT_SOURCE=published` (unused in static mode).

How a request is served:

1. `middleware.ts` applies the same Cognito gate as Pretext staging (anonymous
   goes to `/newsroom`, non-editors get 403). In static mode the gate covers
   every path except `/_next`, `/api`, `/newsroom*`, favicon, icons and
   `robots.txt`, including `.html`, `.css` and image paths.
2. The middleware rewrites the path to `/__preview<path>`
   (`/articles/foo.html` reads `preview/articles/foo.html`). The route folder
   is `app/%5F_preview/[[...path]]` because Next treats a folder starting with
   `_` as private; `%5F` yields the literal `/__preview` URL segment.
3. The route tries `preview/<path>`, `preview/<path>.html`,
   `preview/<path>/index.html` and presigns the first existing object with the
   VIEWER's own Cognito credentials (`getUrl` through the server runner, 60
   seconds). AWS enforces access: `amplify/storage/resource.ts` grants
   `preview/*` read to the `editor` and `admin` groups only. The route then
   streams the object with `Cache-Control: private, no-store` and
   `X-Robots-Tag: noindex, nofollow`.
4. The route returns 404 unless the deployment is staging with
   `PAPYRUS_STAGING_PREVIEW=static`. Production never rewrites.
5. A CMS-only host with the newsroom at the root (`newsroomBasePath ""`) owns
   `/` and every path without a `.html` suffix, so only `.html` paths are
   rewritten to the preview and gated; anonymous requests to them go to the
   newsroom sign-in. A storage 403 from the route (a signed-in user outside
   the `editor` and `admin` groups) returns 403, never 500.

Staging build contract (the generated build spec, `PPY-39f928`, implements it):

```bash
PAPYRUS_GRAPHQL_AUTH=iam papyrus system content export-published --drafts --out content-export --clean
python reader/build.py --content content-export --out dist
papyrus system deployments upload-preview --dir dist
```

Then the CMS Next build (frontend-only, no `backend:` phase). The build runs as
the Amplify service role, so the export declares the operator lane
(`PAPYRUS_GRAPHQL_AUTH=iam`; the CLI's default is a signed-in person and it
never picks AWS credentials by itself); the CLI signs AppSync requests with
that role's credentials (SigV4) and the role writes `preview/*`, which the storage rule
grants to no user. No token is minted.

The static reader build is different: it runs
`papyrus system content export-published --auth guest --out content-export --clean`
with no AWS credentials of its own (Cognito guest read).

`papyrus system deployments upload-preview --dir DIR [--bucket B] [--prefix preview/] [--json]`
syncs DIR to the prefix: new or changed files are uploaded (sha256 in object
metadata, content type from the extension, `Cache-Control: no-store`), keys
under the prefix that are not in DIR are deleted, any prefix other than
`preview/` and an empty DIR are refused.

Limits: responses are proxied through compute, so very large objects may hit
the platform response-size limit; measure on a real site before adding a
redirect to the presigned URL.

## Reader media route (`/api/media/*`)

`/api/media/<path>` serves only `media/` objects. Images are proxied through the compute function because the Next.js image optimizer does not follow redirects. Everything else (videos, audio, other files) answers `307` with a short-lived presigned S3 URL, so S3 serves the bytes and honors `Range`. Proxying large files fails with `413` because the SSR compute response size is capped.
