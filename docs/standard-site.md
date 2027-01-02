# The standard Papyrus site

Specifications: [the site chapter](../features_backend/site/README.md) lists the features that prove what this page describes, in reading order.

Status: **Approved design (2026-10-05); packaging spike done (PPY-82be6c, verdict:
works with changes, section 5).** Phase 3 migration issues reference this doc.
The package skeletons (PR #100) began as a spike and are now published: `@anthusai/papyrus` on npm and `papyrus-newsroom` on PyPI (both 5.32.0 at the time of writing), released by semantic-release on promotion to `main` (`docs/releasing.md`). The spike narrative below is kept as the historical record. Kanbus: PPY-a0fb61 under epic PPY-1f1489. Facts were
verified against `origin/develop` (7cb1b7e), `AnthusAI/Anth.us-web@main`,
`AnthusAI/Pilobol.us@main` and `AnthusAI/Threat-Intelligence@main` on
2026-10-05. Existing docs are linked, not repeated:
[site-hosting.md](site-hosting.md), [pluggable-publishers.md](pluggable-publishers.md),
[site-workspace.md](site-workspace.md), [markus-content-markup.md](markus-content-markup.md),
[`infra/amplify-app-shell`](../infra/amplify-app-shell/README.md).

## 0. Decisions this design is bound by

Ryan, 2026-10-05 (epic PPY-1f1489 comments):

1. The staff CMS UI for every site is the Shadcn **newsroom app** (`/newsroom`).
   Public frontends are **pluggable per publication** (Pretext, Markus static, later others).
2. **Same Papyrus software, a separate backend deployment per site**, all
   infrastructure as code. No shared multi-tenant backend.
3. Each publication is **its own repo that depends on a versioned Papyrus**
   (never a fork). Threat Intelligence is de-forked. The p.apyr.us publication
   gets its own repo too, disentangled from the Papyrus repo.
4. p.apyr.us becomes the product site; the information-systems blog moves to
   `p.apyr.us/information`; `papyrus.anth.us` redirects to p.apyr.us.
5. **The model is Pilobol.us's shape** (separate staff CMS app with its own
   backend, plus a public site), **with its gaps fixed** (the reader reads the
   CMS; Papyrus is a versioned dependency; the brand lives in the publication
   repo).
6. **Every site has a staging site from day one**: draft articles shown as if
   published, behind access control.
7. **No long-lived access tokens anywhere**: Amplify GitHub App per repo, GitHub
   OIDC for CI, trusted publishing for packages.
8. CMS article bodies are stored as **Anthus Markus** (the directive format),
   not plain Markdown.
9. Papyrus has a **standard VideoML video pipeline** (TI's moves into Papyrus).
10. Papyrus is **published as packages** (PyPI and npm), released with Semantic
    Release; publication repos depend on it normally. Replaces the earlier
    `papyrus.pin` checkout idea.
11. **Public registries:** public npm and PyPI, npm scope `@anthusai`, PyPI name
    `papyrus-newsroom`. **Check name availability before anything is published.**
    (2026-10-05 read-only check: `@anthusai/papyrus`
    returns 404 on npm and `papyrus-newsroom` is not on PyPI, so the names look
    free; scope ownership is not verifiable that way and must be confirmed at
    first publish.)
12. **`anthus-markus` goes to PyPI first** as a prerequisite, and the `tactus
    file:///` dependency is replaced by the PyPI release. (Spike-verified:
    `anthus-markus` 0.5.1 on PyPI is byte-identical to the `v0.5.1` tag, all 15
    `.py` files; Papyrus can depend on `>=0.5.1`.)
13. **GitHub App handshake:** the one-time Amplify GitHub App console step per
    repo is accepted; Ryan does it, and each site's runbook records it.
14. **Staging previews are limited to `editor` and `admin`** for now. A read-only
    `reviewer` group is a later add-on, not part of this design.
15. **Staging reads the production backend**; there is no second persistent
    backend per site. Backend changes are tried in `ampx sandbox` and the `next`
    prerelease.

> **Update (2026-10, static projection initiative PPY-23a743).** Markus sites no
> longer have a separate Amplify reader app that rebuilds on publish. Their pages
> are projected into an S3 site bucket by the publish mutation and served by the
> site's own CloudFront. Where this document says "reader app", "rebuild on
> publish" or "Markus static `WEB` reader", read the S3 projection in
> [site-hosting.md](site-hosting.md#s3-projection-publication-markus-sites). Pretext
> is unchanged. The sections on staging, packaging and the per-site backend still apply.

## 1. The standard site

A site that serves several languages is projected as one edition per public language: see [multilingual-serving.md](multilingual-serving.md).

### 1.1 Parts

```text
  author (human in /newsroom, or agent via CLI)
        |
        v
  +------------------- per-site backend (exactly one per site) ---------------+
  |  Amplify Gen 2: AppSync + Cognito + S3 + Lambdas   Item -> Published*      |
  +-----------+-----------------------------------------+---------------------+
              | drafts + published (editor/admin)       | published (guest read)
              v                                         v
   STAGING frontend (Cognito-gated)              PRODUCTION frontend (public)
   Pretext SSR  or  Markus build of drafts       Pretext SSR  or  Markus static
```

| Part | Responsibility | Lives in |
| --- | --- | --- |
| Papyrus packages | Generic core: newsroom app, backend definition, CLI, renderers, VideoML, app-shell CDK | Papyrus repo, published to npm and PyPI |
| Publication repo | Brand, theme, content, doctrine, procedures, site infra config, frontend glue, package versions | One repo per site |
| Backend | Data, auth, media, agents for exactly one site | Provisioned from the repo at the Papyrus version it depends on |
| CMS app | Staff UI (`/newsroom`) | Next app built in the publication repo |
| Production / staging frontend | Turns content into pages | Pretext or Markus |

**Pilobol.us is the template, with its gaps fixed.** It already has the right
shape (CDK-provisioned CMS app with its own AppSync/S3, a separate public site,
Markus). The standard changes four things: the reader reads the CMS instead of
Git; Papyrus is a versioned package dependency instead of a floating `main`
checkout (CMS) or a SHA in `amplify.yml` (reader); the brand and publication
identity live in the Pilobol.us repo instead of `publications/pilobol_us` in
Papyrus; and it gains a staging site and deploy-on-push for everything.

### 1.2 Publication repo layout

```text
<publication-repo>/
  package.json  pyproject.toml     # depend on @anthusai/papyrus and papyrus-newsroom (1.3)
  papyrus.config.ts                # defineSite({ brand, frontend, ... }): brand registration (1.9)
  publication/                     # theme.css, brand assets, pictograms, video theme
  app/                             # site-owned routes only (marketing pages, overrides); Papyrus routes are generated (1.4)
  amplify/backend.ts data/resource.ts   # one-line re-exports from @anthusai/papyrus/backend
  corpora/  doctrine/  skills/  procedures/   # steering YAML, editorial identity, site procedures
  reader/                          # static frontends only: Markus build entrypoint, site chrome and CSS
  content/                         # Git Markus ONLY until imported into the CMS (Phase 3), then deleted
  infra/                           # own small app: package.json adds aws-cdk-lib + constructs, uses @anthusai/papyrus/infra; site.json
  renovate.json  .github/workflows/
  project/                         # the site's own Kanbus board
```

Moves **out of the Papyrus repo** into publication repos: `publications/threat_intelligence/`
(except the generic VideoML pipeline, 1.11), `publications/pilobol_us/`,
`publications/pilobolus/`, `publications/anth_us/`, `publications/anthus/`.
Papyrus keeps only the `papyrus` reference brand in core (its theme CSS is
`app/papyrus-theme.css`) and, until Phase 3, registers the TI, Pilobol.us and
Anth.us brands in the repo-root `papyrus.config.ts` only. The package contains
no `publications/*` files: `stage.mjs` fails if staging pulls one in, and
`scripts/test-package-contents.mjs` asserts it. See conflict C1.

### 1.3 Packaging Papyrus (replaces the pin)

Papyrus has two halves, so it ships as **two packages on two registries, built
from one repository** (this one) and **released in lockstep** (one version
number, one Semantic Release run):

| Package | Registry | Contents | Replaces |
| --- | --- | --- | --- |
| `papyrus-newsroom` | PyPI | `papyrus`, `papyrus_content` (CLI, newsroom tooling, Markus renderer, export/import, VideoML), `papyrus_newsroom`, `papyrus_knowledge_query`, `papyrus_web`; Lambda handler code | `PAPYRUS_ROOT` + `sys.path` hacks, SHA clones |
| `@anthusai/papyrus` | npm | Newsroom app routes and components, renderers (Pretext), `lib/`, theme packs, the Amplify backend definition and Lambda handlers (`/backend`), `next` config wrapper, `papyrus-app` bin | Fork / checkout of the Next app |

One npm package with subpath exports, not many: splitting UI, backend, infra and
renderers is not needed by any of the four sites (YAGNI); split later if a
consumer wants a slice.

**Infra lives inside `@anthusai/papyrus`** as the subpath export
`@anthusai/papyrus/infra` (the app-shell CDK constructs, replacing
`infra/amplify-app-shell` as a checkout) plus a `papyrus-infra` bin. npm has no
pip-style extras, so the same effect comes from **optional peer dependencies**:
`aws-cdk-lib` and `constructs` are declared in `peerDependencies` with
`peerDependenciesMeta: { "aws-cdk-lib": { optional: true }, constructs: { optional: true } }`.
The newsroom app install stays light and never pulls CDK. The infra entry
checks for CDK on import and fails with a clear message ("`@anthusai/papyrus/infra`
needs `aws-cdk-lib` and `constructs`: run `npm install aws-cdk-lib constructs`")
instead of a raw module-not-found. The site's `infra/` folder is its own small
app with its own `package.json` that depends on `@anthusai/papyrus` and adds
the CDK packages. Maintenance cost: the peer version ranges
(`aws-cdk-lib`, `constructs`) are a compatibility contract; widen or bump them
deliberately in the Papyrus release that changes the CDK code, and the
release's CI builds the infra entry against the lowest and highest supported
CDK versions. Spike-verified: without the CDK the infra entry fails with the
clear message, and a separate `infra/` app synthesizes the app-shell template.

**Install size (known, accepted for now).** The app install is still heavy:
`node_modules` is 814 MB without the CDK (next 158, `@next/swc` 127, mermaid 90,
lucide 46) and 1.8 GB with the Amplify backend dev dependencies (aws-cdk-lib
151, `@aws-amplify` 575). The `infra/` app is about 990 MB, because every
runtime dependency is a regular dependency of `@anthusai/papyrus`. YAGNI
position: accept it; Amplify builds cache `node_modules`. Slim later (an
infra-only entry or moving heavy dependencies to optional peers) if install time
or cost becomes a real problem.

**Python extras.** Base install = PyYAML, citeproc-py, `humanus`. `humanus` is a
**base** dependency because the `papyrus` CLI imports it at import time
(`papyrus guidelines`, `papyrus_content/editorial_checks.py`), and the core editorial-checks function bundles it.
The `markus` extra is `anthus-markus`, Pillow and boto3 (the static Markus reader
build needs base + `markus`; boto3 serves guest S3 media and the guest Cognito
identity lane of `export-published --auth guest`). The `newsroom` extra is boto3, markitdown, tiktoken, tactus.
Reader builds stay light; `pip install "papyrus-newsroom[newsroom]"` is for
operators, agents and Lambda bundling. Dev installs need `poetry install
--all-extras`.

**Python version.** `papyrus-newsroom` requires Python >=3.12, but Amplify's
build image defaults to 3.10 (per AWS docs; not yet verified on a real build).
Any reader build that pip-installs it must provision 3.12 first. Lambda
bundling is unaffected: it installs with `--python-version 3.12
--ignore-requires-python` for the Lambda platform.

**Removing a local `tactus @ file:///...` checkout path (done in PR #100).**
`tactus >=0.52,<1` from PyPI (0.52.0) replaces it; the wheel metadata has no
`file:` or `git+` requirement. `humanus` is pinned to one minor release (`humanus >=0.43.0,<0.44`): Humanus is
below 1.0, so a minor release may change its contracts; move the pin deliberately.
Local Tactus development uses a dev-only override
(`[tool.uv.sources]` or a local `pip install -e`), never the published
metadata. PyPI rejects direct-URL dependencies, so **`anthus-markus` must come from
PyPI** (builds install it from `git+https://github.com/AnthusAI/Markus@v0.5.1`
today; `pluggable-publishers.md` records PyPI publication as unverified, but
0.5.1 is listed and verified). Prerequisite per decision 12. `{ include =
"publications" }` and `package-mode = false` were removed from the Python
package in #100; publication code no longer ships in the wheel.

**Public registries.** Assumed public (Papyrus is MIT, tier one is "Fork it"):
public npm and PyPI, GitHub provenance attestations (decision 11).

### 1.4 Building the newsroom app and backend from an npm dependency

The hard part: Next route files and `amplify/backend.ts` are not libraries.

**Newsroom app: options**

| Option | How | For | Against |
| --- | --- | --- | --- |
| **A. Thin Next shell + generated route shims (recommended)** | Publication repo is a normal Next app. `withPapyrus(nextConfig)` sets `transpilePackages`, aliases `papyrus-site` -> `./papyrus.config.ts` and `papyrus-site-theme` -> `./publication/theme.css` (a shipped empty stylesheet when that file is absent), and the Tailwind source globs. `papyrus-app sync` (run by `predev` and `prebuild`, output gitignored) writes one-line shims for Papyrus's routes (`export { default } from "@anthusai/papyrus/app/newsroom/page"`, with the route-segment exports `dynamic`/`revalidate` copied literally) and `middleware.ts`. Site-owned files at the same path win | Repo root is an ordinary Next app (Amplify detection, editors, Renovate); brand is a normal import; upgrading Papyrus is a version bump, with no generated code in git to drift | Route-segment config must be literal (generator handles it); Tailwind/shadcn must scan package files; needs a spike |
| B. Assemble from the package at build | `papyrus-app assemble` unpacks an app template from the package into a build dir and builds there | No shims | Build in a non-root dir (Amplify SSR detection risk); site code is overlaid onto a copy; harder local dev |
| C. Prebuilt app image | Papyrus ships a built app; site supplies runtime config | Nothing to build | Brand and `NEXT_PUBLIC_*` are compile-time; Amplify Hosting builds from source; staging and routes cannot be customized |

**Output file tracing (PPY-43aaa0).** `withPapyrus` merges `outputFileTracingIncludes["/**"]` with `./corpora/**/*` and `./amplify_outputs.json`, the files the reader reads via `fs` at runtime, so SSR on Amplify compute finds them. A publication scaffold no longer needs its own `outputFileTracingIncludes`; entries a publication sets are kept and merged without duplicates.

**Theme CSS alias (decided in PPY-672ea6).** Papyrus's `app/layout.tsx` imports `papyrus-site-theme` next to `./globals.css`, so the package carries no publication CSS. Verified in a scratch consumer (tarball + `withPapyrus`, own `papyrus.config.ts` registering brand `scratch`): the alias resolves under webpack (`next dev`, `next build`) and turbopack (`next dev --turbopack`), both with `publication/theme.css` present and with it absent (the empty stylesheet). No site-owned `app/layout.tsx` fallback is needed. For the turbopack alias the empty stylesheet must be given as a project-relative file path, not a package specifier. A consumer's `tsconfig.json` maps `papyrus-site`, `papyrus-amplify-outputs` and `papyrus-site-theme` in `paths`, and declares `declare module "*.css";`.

**Backend: options**

| Option | How | Verdict |
| --- | --- | --- |
| **A. `amplify/backend.ts` is `export default defineSiteBackend(site)` imported from `@anthusai/papyrus/backend` (recommended)** | `ampx pipeline-deploy` bundles the repo's `amplify/` with esbuild; imports from `node_modules` resolve, **but the backend entry must ship as compiled JS**: Node refuses to type-strip `.ts` under `node_modules` (`ERR_UNSUPPORTED_NODE_MODULES_TYPE_STRIPPING`) and ampx's tsx does not rescue it. The package build compiles `amplify/**` (not the handlers; esbuild bundles those) and `define-site` to ESM `.js` beside the TS. The data schema, auth, storage and function definitions are Papyrus's; the site passes its config (brand id, Cognito prefix, OAuth redirects, feature flags) as an argument, not by env sniffing at synth time | Recommended |
| B. Copy backend source into the repo | Drift and forks by another name | Rejected |

**Python Lambdas.** Today their `resource.ts` copies `src/...` from the repo
(`projectRoot`). As a package, `resource.ts` bundles by `pip install
papyrus-newsroom==<this exact version> -t <asset>` and copies `handler.py` from
`@anthusai/papyrus/backend/handlers`. The backend asserts that its own npm
version equals the installed Python version (lockstep makes this trivial). The
console-chat-responder container image (`PAPYRUS_CONSOLE_RESPONDER_IMAGE_URI`,
`scripts/build-console-responder-image.sh`) is published at release to a public
registry (GHCR) and referenced by version tag; sites no longer build it locally.

**Lockfiles.** A lockfile updated incrementally (swapping the Papyrus tarball)
failed `npm ci` ("Missing: @opentelemetry/core@2.0.0 from lock file");
regenerating from scratch fixed it. CI runs `npm ci --dry-run` in publication
repos (and in Papyrus), and the Renovate guidance is to regenerate rather than
patch the lock when a Papyrus bump breaks `npm ci`.

### 1.5 Releases and updates

- **Semantic Release** in the Papyrus repo (conventional commits are already in
  use, per `AGENTS.md`). One root `release.config.js`: `commit-analyzer` and
  `release-notes-generator` with the `conventionalcommits` preset;
  `@semantic-release/exec` (`prepareCmd` stamps the version into
  `package.json`s and `pyproject.toml` in the build workspace; versions are
  **not committed back**, so no bot pushes to protected branches); publish
  `@anthusai/papyrus` (npm, trusted publishing with
  provenance) and `papyrus-newsroom` (PyPI Trusted Publishing, via
  `pypa/gh-action-pypi-publish`); `@semantic-release/github` for the release.
- **GitFlow fit:** `branches: ["main", { name: "develop", prerelease: "next" }]`.
  `main` cuts stable versions; `develop` cuts `X.Y.Z-next.N` that sites can
  try (the Pilobol.us spike uses it) before promotion to `main`.
- **Auth for release:** GitHub Actions OIDC to npm and PyPI plus the job's
  ephemeral `GITHUB_TOKEN`. No `NPM_TOKEN`, no `PYPI_TOKEN`.
- **Site updates:** Renovate (GitHub App) in every publication repo with one
  `packageRules` entry grouping `@anthusai/papyrus` (in the app and in
  `infra/`'s own `package.json`) and `papyrus-newsroom` into a single PR (lockstep versions must move
  together; Dependabot cannot group across ecosystems). Merge to `staging` to
  preview, then promote to `main`. Backend-affecting releases (schema, function
  changes) deploy the site's backend, so release notes flag them and the
  promotion PR is the checkpoint.

### 1.6 The per-site backend, repo connection and CI auth

A new AWS account first needs the one-time pipeline approver setup, run by a person (`infra/pipeline/bootstrap.sh --approver-only`; later role changes go through the `role-stack-deploy` workflow and its automatic check, [why and when](../infra/pipeline/README.md#changing-the-pipeline-roles-merge-and-the-automatic-check-applies)).

`@anthusai/papyrus/infra` (the CDK constructs, run from the site's own `infra/` app) provisions the container; `ampx pipeline-deploy`
(run by the Amplify build) creates the backend inside it. Today the shell
knows one site, hardcoded (C4). Standard:

- Site config is `infra/site.json` in the publication repo; the CDK code comes
  from the package. Adding a site never edits Papyrus.
- Per site it creates: the **CMS app** (`WEB_COMPUTE`) with branches `main`
  (production, owns the backend) and `staging` (frontend only, 1.10); for static
  frontends a **reader app** (`WEB`) with `main` and a build webhook (for
  rebuild-on-publish); domains and Route 53 records; Amplify service and
  compute IAM roles; read access for the staging build to the backend's
  drafts and preview S3 prefix (1.10); the GitHub OIDC role (below).
- Naming: `<site-id>-cms`, `<site-id>-reader`; stack `amplify-app-shell-<site-id>`;
  `newsroom.<domain>` (CMS), `staging.<domain>` (staging), apex (reader). A site
  under a root domain shared with another app sets `cms.domainName` (root),
  `cms.domainPrefix` and `cms.stagingDomainPrefix` instead (one association,
  explicit staging host). `cms.redirects` (`{source, status}`, 301 or 302)
  redirects the root apex or another host under the root to the primary host
  (`examples/p-apyr-us.site.json`: `apyr.us` to `p.apyr.us`, staging `p-staging`).
  Account `335163751677`, us-east-1.
- Account-global resources (S3 Vectors index, SES rule sets, backup vault) are
  namespaced by brand by rule, replacing the `dbsyytcm9drqa` special cases (C5).
- The CDK generates the Amplify build specs from templates in the package, so
  one repo can feed two apps with different specs and no `amplify.yml` is
  needed. Each calls a repo-local entrypoint.

**No long-lived tokens.**

| Need | Mechanism |
| --- | --- |
| Amplify to pull from the repo | **Amplify GitHub App**, installed per publication repo. The connection handshake is a one-time console step (Amplify offers no API for it; Anth.us-web documents this). The runbook records it per site. The CDK shell no longer takes an access token or a Secrets Manager PAT |
| CI to call AWS (infra deploy on `infra/` changes, `aws amplify start-job`, content CLI jobs) | **GitHub OIDC**: one account-level `AWS::IAM::OidcProvider`, plus per repo a role whose trust is `repo:AnthusAI/<repo>:ref:refs/heads/<branch>`, least privilege (no AdministratorAccess), created by the shell |
| Amplify builds to reach AWS | The Amplify service role (no keys) |
| Staging build to read drafts | The Amplify build role's credentials sign AppSync requests with SigV4 (IAM). No token, no secret |
| Local CLI and automation to write content | SigV4 with the standard AWS credential chain: an SSO profile that assumes the site's `<siteId>-papyrus-authoring` role, or an OIDC role. No token, no JWT authorizer |
| Publishing Papyrus | npm and PyPI trusted publishing |

Environment variables are per branch; secrets (`OPENAI_API_KEY`,
`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`) live in SSM/Amplify secrets per site and
are never shared across sites. **Google is the standard CMS sign-in**: every
site gets the Google provider and a Cognito hosted-UI domain (predictable
when `cms.applyCognitoDomainPrefix` is `true` with `cms.cognitoDomainPrefix` in
`infra/site.json`, set on the branches by the app shell; otherwise generated by Amplify); the two Google secrets are Amplify backend secrets set once in the
console ([`google-oauth-setup.md`](google-oauth-setup.md)). Site variables: `PAPYRUS_SITE_BRAND` (validated
against `papyrus.config.ts`), `PAPYRUS_CONTENT_SOURCE` (`published` or `drafts`),
`PAPYRUS_EDITIONS_ENABLED` (`true` turns on dated editions; off when unset, the single switch read by the reader and the Python CLI), `PAPYRUS_EDITION_SLUG` (only when editions are on), `PAPYRUS_REVALIDATE_SECRET_PARAMETER` (Pretext only, set by the template: the SSM parameter *name* of the revalidation secret, never its value; see [`site-hosting.md`](site-hosting.md#revalidation-secret-pretext-sites)), `PAPYRUS_CURATION_UPSTREAM_URL` (an origin with no path, `https`; unset hides the References import option, so it fails closed; expected `https://o01d28uizl.execute-api.us-east-1.amazonaws.com` for the shared Cyclotron lab, not yet set) and `PAPYRUS_CURATION_PUBLICATION_ID` (defaults to the brand id), both described in [`newsroom-curation-integration.md`](newsroom-curation-integration.md#site-environment-variables), `PAPYRUS_ENABLE_*` flags,
`PAPYRUS_COGNITO_DOMAIN_PREFIX` (from `cms.cognitoDomainPrefix`), `PAPYRUS_OAUTH_REDIRECT_URLS`, `SITE_ENV`. `PAPYRUS_DISABLE_GOOGLE_OAUTH` is for personal sandboxes only and is rejected in `site.json`.

`PAPYRUS_OAUTH_REDIRECT_URLS` is a list of origins (a trailing `/` or `/newsroom` is accepted). `defineSiteAuth` expands every origin to `<origin>/newsroom` then `<origin>/` for both callback and logout URLs (only `<origin>/` when the active brand has `newsroomBasePath: ""`), and `components/amplify-client-provider.tsx` signs in with the current origin's newsroom entry first, so sign-in lands on the newsroom (PPY-8b0477). Pure tests: `npm run test:oauth-redirect-urls`.

### 1.7 CMS app and public site topology

The CMS app is always its own Amplify app; the public site is co-hosted in it
only when Pretext (SSR needs the same Next app and AppSync). Static frontends
get their own `WEB` reader app. This is the Pilobol.us split
([site-hosting.md](site-hosting.md#split-reader--cms-pilobolus-legacy)).

| Frontend | Apps | Why |
| --- | --- | --- |
| Pretext | 1 `WEB_COMPUTE` (public routes + `/newsroom`) | Reads the backend at request time |
| Markus, S3 projection | 1 CMS `WEB_COMPUTE`; the public site is an S3 bucket behind the site's own CloudFront (`papyrus-edge-<site>`) | A static host cannot run `/newsroom`; a CMS outage never takes the public site down, and a save is live in seconds with no build |
| Markus, Amplify reader (legacy, being retired) | CMS `WEB_COMPUTE` + reader `WEB` | The earlier shape; Pilobol.us and Anth.us have moved off it |

p.apyr.us is its own publication repo with one `WEB_COMPUTE` app: marketing and
pricing as site-owned Next routes (like chattic.us), `/information` in the
Pretext blog layout, `/newsroom` from the package.

#### Mounting the reader under a base path

A publication that owns `/` (marketing pages) sets `readerBasePath` in its brand
in `papyrus.config.ts`, as a string literal:

```ts
brand: { /* ... */ readerBasePath: "/information" }
```

`papyrus-app sync` reads that literal and writes the reader route shims (home,
`/[year]/[month]/[day]` and its page/section/article routes, `/articles/[slug]`,
`/archive`, `/settings`; marked `reader: true` in `routes.manifest.json`) under
`app/information/...` instead of the root. `/newsroom`, `/api`, `/_preview`,
`robots.txt` and `middleware.ts` stay where they are, and a site-owned
`app/page.tsx` is kept as usual. With no `readerBasePath`, sync output is
byte-identical to before. `newsroom`, `api` and `_preview` are rejected as base paths.

- Staging gate: with a base path only the reader (`/information` and below) is
  gated; `/` and other site-owned pages are public, `/newsroom`, `/api` and
  `/robots.txt` stay public as before. Anonymous staging visitors to the reader
  redirect once to `/newsroom`.
- Root route: when a base path is set the reader home at the base path ignores
  `rootRoute` (the publication owns `/`); without one, `rootRoute` behaves as before.
- `papyrus://site/home|archive|settings` carry the prefix; `papyrus://site/path/...`
  stays unprefixed because it holds the literal public path (including `/newsroom`).
- robots: `/robots.txt` is site-wide and unchanged (the package ships `app/robots.ts`, and `papyrus-app sync` writes its shim like any route; a site-owned `app/robots.ts` wins); Papyrus ships no sitemap and
  no canonical link tags, so there is nothing to prefix (date-route canonical
  redirects already carry the prefix).
- OAuth return: the callback lands on `/newsroom` and is unaffected.

### 1.8 One published-content contract

Both frontends consume the **`Published*` projection** (`PublishedItem`,
`PublishedMediaAsset`, `PublishedEdition`, `PublishedEditionItem`, categories),
guest-readable. Pretext SSR reads it live through `ContentRepository`
(exists). Markus static reads a build-time **snapshot** of it:
`papyrus system content export-published --out <dir>` writes the published items as Markus files; the design adds `manifest.json`
(contract version `papyrus-published/v1`, site, generated-at, index),
`items/<slug>.json`, and a media manifest with final URLs.

Because `body` is `string[]` of flattened paragraphs today, the model needs
(Phase 2 schema change, on both `Item` and `PublishedItem`):

| Field | Why |
| --- | --- |
| `bodyMarkus` (Anthus Markus source: `::image{}`, `[@key]`, `::citations{}`, directives) | The stored article body and source of truth, per [markus-content-markup.md](markus-content-markup.md). Never plain Markdown |
| `bodyIr` (derived Markus document IR, schema-versioned) | Written by Papyrus's save/validate step (the editor needs Markus validation on save anyway), never by hand. Lets the Node/SSR side avoid running Python |
| `aliases` (legacy URL paths) | Kept as data. Superseded 2026-12-09 (PPY-461dbb): Papyrus keeps no redirect store, so `aliases` produce no redirects. |
| `metadata` JSON (front matter, CSL-JSON citations, image options) | Round-trips what the importer reads |

**How Pretext consumes it:** `lib/markus-projection.ts` /
`lib/markus-to-article.ts` already turn a Markus IR into `body[]`, `pullQuotes[]`
and images, with the rule that directives Pretext cannot express recurse into
their children (nothing dropped). Pretext applies that projection to `bodyIr`
at read time. Authors write one Markus body; the legacy `body[]` field is removed
after a one-time conversion of existing p.apyr.us items (no compatibility shim,
per `AGENTS.md`).

### 1.9 Brand registration

Today `SiteBrandId` is a closed union (`"papyrus" | "threat-intelligence" |
"pilobol-us" | "anth-us"`), `SITE_BRANDS` imports each `publications/*/brand.ts`,
`ThemePackId` is a second closed union, and `normalizeSiteBrandId` has a
hand-written alias table. Every new site is a Papyrus PR.

Standard: `SiteBrandId` and `ThemePackId` become `string` (tokens already
travel on the brand). The publication's `papyrus.config.ts` default-exports
`defineSite({ brand, frontend })`; `withPapyrus()` aliases it as `papyrus-site`,
and `lib/site-brand.ts` imports that. The alias table, `SITE_BRANDS` and the
`?brand=` cookie override (a demo feature incompatible with one compiled-in
brand) are removed. `defineSiteBackend(site)` takes the same object, so
`ampx` never needs the brand graph.

### 1.10 Environments: production + staging, standard from day one

Each site has **production** and **staging**. Staging renders **draft** content
as if published, so editors preview real pages before publishing. One backend
per site stays true: **drafts are authored in the production backend, so the
staging frontend reads the production backend** (a separate staging backend
would not contain the drafts). It is a second *frontend* deployment, built
without a `backend:` phase, from the production backend's `amplify_outputs.json`
(`ampx generate outputs`). Risky backend changes are tried in a developer
`ampx sandbox` and the `next` prerelease, not in a second persistent backend.
(Risk to prove in the spike: Amplify branch deployments against another branch's
backend.)

**Access control: the site's own Cognito.** Groups `editor` and `admin`
already exist and are the only groups that can read `Item`
(`amplify/data/resource.ts`, `contentWriteGroups`). Staging requires a
Cognito session in one of them; no shared passwords. Authorization is enforced
by AppSync, not only by the page gate, so a bypassed gate still reads nothing.
A read-only `reviewer` group is out of scope (decision 14).

**Content source for drafts.** A `previewContentRepository` implements
`ContentRepository` over `Item`/`Edition` (latest version, any status) and runs
the same Item-to-published projection function the publish step uses
(`projectItemToPublished`), so frontends receive the identical contract.
Selected by `PAPYRUS_CONTENT_SOURCE=drafts`.

**Auth lanes for SSR (spike-verified).** A signed-in non-editor cannot read
`PublishedItem` over `userPool`: the rules are guest/`identityPool` plus
editor/admin only. So SSR reads published content with `identityPool` (guest)
always, and uses `userPool` only for drafts (editor/admin).

| | Pretext SSR | Markus static |
| --- | --- | --- |
| Where | `staging` branch of the CMS app, `staging.<domain>` | `staging` branch of the CMS app, `staging.<domain>` |
| Drafts | SSR reads Items live with the editor's own Cognito token | `papyrus system content export-published --drafts` at build (build-role SigV4, 1.6), then the site's `reader/` Markus build |
| Gate | Next middleware: Cognito session in `editor`/`admin` else hosted-UI login | Same middleware in front of a catch-all route that serves the built site |
| Freshness | Immediate | Rebuild: "Preview" in `/newsroom` starts the staging job (webhook); minutes, not instant |
| Guards | `SITE_ENV=staging`: noindex meta, `Disallow: /`, staging banner, no analytics | Same, via the shared `SITE_ENV` helper |

**Simplest workable gate for static staging.** Not an Amplify WEB app:
the staging build writes its output to a `preview/` prefix in the site's S3
bucket (build role has write on that prefix only; output can be hundreds of MB,
too big to bundle into a compute function), and a Next catch-all route behind
the Cognito middleware streams objects from that prefix with the compute role.
Alternatives rejected: Amplify branch access control (one shared password,
which Ryan ruled out); CloudFront + Lambda@Edge Cognito gate (new moving parts
outside Amplify); WAF IP allowlists (not per-person).

**`SITE_ENV` and production.** Adopt the Anth.us-web `web/site_env.py`
pattern as a Papyrus-provided helper (build prints the mode first; guarded
unless `SITE_ENV=production` **and** branch `main`; the build fails if any page
contradicts the mode). `customHttp.yml` stays app-wide and never carries
`X-Robots-Tag`.

**Deploy on release.** Merging into `develop` builds nothing; a release (`develop` merged into `main`) deploys production, and `staging` deploys
staging, for every app. No manual zips. CI (GitHub Actions) validates: brand
config, `markus validate` on content, `check-guards` for staging and production.

### Videos on a public page

A site shows its accepted videos with the references include it already has for the home page ([home page](home-page.md#the-references-include)), filtered by medium:

```
::include{kind="references" select="recent" medium="video" count="12" heading="Videos" empty="No videos yet."}
```

Place it on any authored page (a `videos` page, a home page band, a section front). `medium` takes `video` (anything else is a build error that names the page); `select="recent"` is the accepted ones, newest accepted first; `count`, `heading`, `empty`, `more`, `card="tile|row"`, `section` and the page ledger work as for any references include. Each card shows the video's own thumbnail: a copy in the site's own storage that `papyrus references capture-thumbnails` made, published as `image` in the snapshot at `/assets/reference-thumbnails/<name>` (below `urls.basePath` when there is one), never an address on the video platform, so a reader's browser does not contact it. The site needs `"media": { "originals": true }` in `projection.json` so the renditions function publishes the copy at that path, and a video with no copy yet shows no image ([the curation pipeline](reference-curation-pipeline.md#4e-video-thumbnails-2026-11-04)), the title as a link out to the source, the host, the dates, and no per-card "Video" label (every card in the block is one; a block that mixes media keeps the label, a small word with a Lucide `video` icon, never colour alone); flat tones, rounded corners, no borders. **Nothing is embedded and no third-party script is loaded**: the link goes to the platform. An editor's stars may order cards (`select="confident"`) but are never printed or published: only `rank` is in the snapshot. A Reference with no preview image shows no image.

**Off by default, per site.** Nothing appears until a site adds the include to a page; a site without `homePage` fails the build naming the page, exactly as any references include does. To turn it on for a site: 1. have `homePage` in its `projection.json` (and `references.fields` either `"all"` or a list that includes `medium`, which is a public field now: the snapshot gains it, so the first snapshot after the engine ships rewrites every page that places a references include, once); 2. the engine release that carries the medium (the snapshot reads `medium` from the Reference, or from its address when the Reference has none stored yet, so **the block works before the backfill**); 3. add the include to a page, and a nav or section entry if it should be linked; 4. (optional) run `papyrus references backfill-medium` so the newsroom card shows the label and the medium index is filled. The home-page trigger watches `medium`, so a backfill reaches the pages through the usual debounce. No data API deploy is needed for the public block; it is needed for the stored fields and the index.

Tests: `features_backend/references/reference-medium.feature` (the page lists only accepted videos, newest first; the stars never appear in any file; no embeds or scripts; unknown medium is a build error) and `src/papyrus_content/projection/standard` card markup in `procedures/newsroom/tests/test_home_page_references.py`.

### Video embeds (`embeds`)

`::video{...}` in a Story ([the markup](markus-content-markup.md#videos)) is the provider's standard iframe embed: the provider draws its own thumbnail and play button, and we ship no poster, placeholder or script. Which providers play is one setting in `projection.json`:

```json
"embeds": { "providers": ["youtube", "vimeo", "instagram"] }
```

`providers` names any of the registry's providers (`youtube`, `vimeo`, `instagram`); it is empty by default. **With no `embeds`, or an empty list, nothing about the
site changes**: core does not read `::video`, the site publishes the same files, and the site's own hooks keep the line. With providers listed, the site also publishes
`_config/content-security-policy.txt`, a one-line fragment such as
`frame-src https://www.youtube-nocookie.com https://www.youtube.com https://player.vimeo.com`, with the frame origins of each listed provider and nothing else, for the site's edge (`customHttp.yml` or the
CloudFront response-headers policy) to include. A known provider that is not listed shows as a plain linked credit line.

**Privacy.** The iframe loads with the page (YouTube through `youtube-nocookie.com`, Vimeo with `dnt=1`), so the provider is contacted when a reader opens the page, not when they press play. A site that wants no such contact leaves `embeds.providers` empty.

**Migrating a site that embeds with its own hooks (Pilobolus).** Pilobolus lifts `::video{src="https://www.instagram.com/..." title="..."}` lines in its `hooks.py`
(`source`, then `item_decorator`) and draws Instagram's `blockquote` embed, which loads Instagram's own script on every page view. Nothing changes until the site opts in, so it can move one step at a time:
(1) for each Instagram line add `credit="..."` (required),
(2) delete the Instagram handling from `hooks.py` and the loading of Instagram's script, (3) add `"embeds": {"providers": ["instagram"]}` to `projection.json`, (4) add the published
`_config/content-security-policy.txt` fragment (`frame-src https://www.instagram.com`) to the site's headers and drop Instagram's script and the `script-src` entries it needed,
(5) check the Stories with `papyrus stories check-lenses` (P16 and P18). Steps 1 to 3 go in one deploy, because a line without a credit is refused at save once Instagram is listed.

Tests: `features_backend/site/video-embed.feature`.

### Story prominence on index pages (`listings.prominence`)

Ranking only sorts; the editors' star ratings set how prominently an index page shows a Story and for how long, like a department-store display window (Ryan, 2026-12-09; epic PPY-3c4b68). The pure rule is `src/papyrus_content/projection/standard/prominence.py`, the setting is `prominence_config.py`, and the scenarios are `features_backend/site/story-prominence.feature`. The stars stay private: the rule reads them at projection time and no plan, card or file carries one.

| Rating | Slot | Shown as that slot only while |
| --- | --- | --- |
| 5 stars | lead (the largest) | `age_days <= dwellDays["5"]` (21) |
| 4 stars | feature (the middle) | `age_days <= dwellDays["4"]` (7) |
| 3 stars, no rating, 2 stars, 1 star | minimum card | always. A missing rating is never a number. |

`age_days` is the whole UTC days from the entry's publish date to the day of the projection. Lead slots take the in-dwell five-star Stories, newest first; feature slots take the five-star Stories that found no lead slot, then the in-dwell four-star Stories; a four-star Story never takes a lead slot; whatever finds no slot is a minimum card. Ties go to the newest date, the newest update, the slug and the item id. The stream is every other Story in the existing ranking order (`quality_ranking.rank_in_buckets`) with the featured Stories removed, so nothing shows twice.

`plan_rows` packs a block into rows of at most three across: a lead spans two columns and two rows with the next two stream cards stacked in the third column; a feature spans two columns with one stream card beside it, mirrored on every second feature row; a featured Story with no stream card left to fill beside it is a solo anchor; the stream is whole rows of three, trimmed to a multiple of six where it can be (four cards are two and two, five are three and two). `RowPlan.entries` is the reading order and `RowPlan.unplaced` the stream cards the plan did not place.

```json
"listings": {"prominence": {
  "mode": "signals",
  "dwellDays": {"5": 21, "4": 7},
  "slots": {"home": {"lead": 1, "feature": 2, "briefs": 12},
            "group": {"lead": 1, "feature": 1, "streamRows": 1, "briefs": 15},
            "sectionFront": {"lead": 1, "feature": 2, "streamRows": 3, "briefs": 8},
            "listing": {"lead": 1, "feature": 2, "streamRows": 4, "briefs": 8}},
  "maxColumns": 3}}
```

`briefs` is how many minimum Stories a block of that kind sends to the side column of its newspaper front, best first (below). A paged listing keeps it small (8) because briefs that do not fit page 1's side column do not come back on page 2. An include's `briefs="N"` overrides it; an include that sets `streamRows` keeps its rows cap instead, and an include may not give both.

Every key is optional and a missing key takes the value shown. `mode: "position"` keeps the layout a site had before this setting (nothing is featured). `dwellDays`, the slot counts, `streamRows` and `briefs` are whole numbers of 0 or more; `dwellDays["5"]` must be at least `dwellDays["4"]`; `maxColumns` is 2 or 3; an unknown key, block kind or mode is refused, and the error names the key (`listings.prominence.dwellDays.5`). A site whose Stories are all unrated features nothing, so `choose_featured` returns the ranked list unchanged and the page is the one it always was. ### Where the projector uses it (PPY-3c4b68 tasks 5 to 9)

| Page | Block kind | What it does |
| --- | --- | --- |
| A listing include with `prominence="..."`, and each group of a `sections="N"` include | the attribute | Features the selection's Stories in a newspaper front; `lead`, `feature`, `briefs` and `streamRows` override the slots. See [home-page-groups.md](home-page-groups.md). |
| The flat home page | `home` | The lead and features of all listed Stories, then `homeCount` minus those in the stream. |
| The home of sections (`homePage.layout: "sections"`) | `group` | Each section block features its own section's Stories; the block still shows `perSection` cards. |
| A section's front page (`urls.sections.<name>.index`) | `sectionFront` | The front replaces the lead Story and the grid. |
| A section's listing page, a collection (`sort: "date"`) and a tag | `listing` | The front on page 1 only. |
| A hook that builds its own page | the argument | `page.prominent(entries, block=...)`. |

Featured Stories are chosen from every Story of the block and removed from the stream before it is paged, so a Story is on one page of a listing, never two, and page 2 and later are the plain grid. On a paged block (`sectionFront`, `listing`) page 1 holds the page size or the block kind's `briefs`, whichever is smaller, and page 2 starts with the next Story, so none is skipped; `streamRows` does not apply; on `home` and `group` blocks `perSection`, `homeCount` and `per` set the size. A section with `sort: "order"` or `groupBy`, and a collection that is not date-sorted, are not planned. Where a page draws a front the old featured slot (`listings.featuredCount`, `markus-featured`) and the section's `index.lead` give way to the lead and features the stars chose.

#### Concept page index

A Concept page lists the Stories tagged with its Concept with the `knowledge-concept-index` block (`::include{kind="block" name="knowledge-concept-index" key=<entityKey>}`, on a wiki page only; [public wiki](public-wiki.md#the-index-of-a-concept-page)). The Stories use the block kind `listing`, so `listings.prominence.slots.listing` sets the lead and feature counts, but with **every Story as a brief candidate** (no `briefs` cap and no stream rows: the browser shows as many whole briefs as fit beside the main column). The ranking is the news index's, the card is the site's `card` hook (told its `tier`), and the layout rules ride once with the first block on the page that draws a front.

#### The newspaper front (Ryan, 2026-12-10)

A block that features a Story is drawn as a newspaper front (`prominence_blocks.front_html`; `features_backend/site/standard-newspaper-fronts.feature`). The lead and the features go in a main column two thirds wide; every minimum Story is a brief (a small picture, the headline, the date and the blurb) in a side column beside it, in the ranked order. Nothing is set below the main column: small items under large ones read as part of them. Copy lengths vary, so the server does not decide how many briefs fit: it sends `briefs` candidates, the side column is exactly as tall as the main column (`contain: size`, stretched to the row, `flex-wrap: wrap`, `overflow: hidden`) and shows as many whole briefs as fit, hiding the rest whole. A brief's blurb shows three lines at most; a small script (`assets/papyrus-front.js`) shows a shown brief's blurb whole where every shown brief still fits, so the room left is filled with words, not space. A block with no lead and no feature on a rated site is a grid of briefs. On a phone everything is one column, featured cards first, and the side column shows its first six briefs. Blurbs are one colour at every size (19.5px on the lead, 18px on a feature, 16.5px on a brief), and no text is set below 14px.

```html
<div class="papyrus-rows papyrus-front" data-block="group">
  <div class="papyrus-front-top">
    <div class="papyrus-front-main"><div class="papyrus-slot" data-tier="lead">…</div><div class="papyrus-slot" data-tier="feature">…</div></div>
    <div class="papyrus-front-rail"><div class="papyrus-slot" data-tier="minimum">…</div>…</div>
  </div>
</div>
<!-- nothing featured -->
<div class="papyrus-rows papyrus-front" data-block="group"><div class="papyrus-front-grid"><div class="papyrus-slot" data-tier="minimum">…</div>…</div></div>
```

The default card of a `minimum` slot is a brief: `<article class="markus-card markus-card--minimum markus-brief" data-tier="minimum">` holding `<span class="markus-brief-media">` (the picture, when the Story has one) and `<div class="markus-brief-text">` with the `markus-card-title` heading, a `markus-byline` with the date only, and the blurb `<p class="markus-card-summary papyrus-brief-blurb">`. A site's `card` hook that takes `tier` draws its own card for every slot, briefs included; to get the three-line clamp and the fill script on its own brief, it gives the blurb the class `papyrus-brief-blurb`. Theme the front with `--papyrus-rows-gap` and `--papyrus-front-panel` (the panel a feature sits on in the main column).

**A site with no ratings, `mode: "position"` or `prominence="none"` renders exactly as it did.** On a site whose Stories are rated, a listing or group include that asks for prominence is always drawn in the front, even when no Story is inside its dwell window: then every Story is a minimum card, so a three-star Story is never drawn larger than the stars allow (`features_backend/site/story-prominence-pages.feature`).  The page has no front markup, no tier, no layout rules, no script and the same digest, so no page is rewritten when the feature is released. The layout rules are not in `markus-components.css` or `papyrus-section-fronts.css` (that would change the stylesheet version every page links); they are `assets/papyrus-prominence.css` and `assets/papyrus-front.js`, carried in a `<style data-papyrus="prominence">` and a `<script data-papyrus="prominence">` element, once, by the pages that draw a front. A hook that calls `page.prominent` still gets the plan's rows (`Placement`: tier, row pattern, row, slot, columns, mirrored).

#### Prominence tier cards (Ryan, 2026-12-21)

A site gets the Machines on Machines home and index layout, in its own theme, from `home.md` alone: no `card` hook, no CSS. The include chooses the tier (five-star Stories in their dwell window lead, four-star ones are features, the rest are minimum; a five-star Story stays on the page longer and larger than a three-star one), and the standard front end draws it (`components.card`, `assets/papyrus-prominence.css`; scenarios in `features_backend/site/standard-tier-cards.feature`):

```
::include{kind="listing" type="article" count="1" card="lead" layout="bare" unique="true"}

::include{kind="listing" type="post" count="12" bucket="none" card="cover" layout="bare" tag="div"}

::include{kind="listing" type="article" sections="10" per="17" prominence="group" streamRows="4" card="large" heading="true" unique="true"}
```

| Tier | The card |
| --- | --- |
| lead | The largest headline, over a picture that loads eagerly (`loading="eager" fetchpriority="high"`; only the first lead of a block). |
| feature | A large card with its picture beside its words on a panel (from 56rem; one column on a phone). |
| minimum | A brief: a small square picture, the headline, the date and the blurb, like a newspaper's short items. |

`card` names the built-in cards a site with no hook can use: `lead`, `large` (a group's card: the first is larger, a card alone sits beside its picture) and `small` for Stories; `post`, `cover`, `featured`, `brief` and `line` for posts, which have no blurb. In a prominence block the tier decides the size, and a post is drawn as a cover (lead), a featured card (feature) or a line (minimum). A Story with no picture draws no picture box, and a feature with no picture takes the whole panel. The rules use the theme's tokens (`--papyrus-radius-md`, `--papyrus-radius-xl`, `--papyrus-front-panel`, the fonts and colours the cards inherit), so each site's theme applies. The markup carries layout names only: no star value and no "accepted automatically" label reaches a public page. A site's `card` hook still takes over every card (it is called exactly as before, told its `tier` if it takes one), so a site keeps its own branding (halftone, stickers) in its hook and theme; an unknown `card` name with no hook is refused at projection and the error lists the built-in names.

#### The front layout (Ryan, 2026-12-21)

The tier cards above are the cards of the Machines on Machines index pages. The front layout is the page around them, factored out of that site's own code, so any site gets the whole composition from its page files and its theme (`front_layout.py`, `assets/papyrus-front-layout.css`; scenarios in `features_backend/site/standard-front-layout.feature`). A home page is two includes:

```
::include{kind="top" type="article" fallback="post" heading="Top articles" more="/articles/" moreLabel="All articles" side="about" posts="post" postsMore="/posts/" depends="*"}

::include{kind="listing" type="article" sections="10" per="17" prominence="group" briefs="15" card="large" layout="front" heading="true" more="More {section}" unique="true"}
```

**The top** (`kind="top"`) is the head of the page:

| Part | What it is | Attributes |
| --- | --- | --- |
| Lead | The best Story in the ranking, on two thirds of the width: a large picture loaded at once, a label, the largest headline, the date and the blurb. It always shows, whatever the Story's age and rating; a dwell window decides what a section features, never whether the page has a lead. | `type` (required), `fallback`, `section`, `by`, `tags`, `notTags`, `bucket`; `heading`, `more`, `moreLabel` for the line over it |
| Side column | The site's own blocks beside the lead, top to bottom, by the names its `block` hook draws. The last one takes the height the lead leaves, so the column ends level with it. | `side="about,links"`, and `depends` for what the blocks read |
| Latest posts | A panel under both: small 16:9 pictures beside headlines, newest first, in whole rows (three on a phone, four, six, eight). | `posts` (the type), `postsCount` (8), `postsHeading`, `postsMore`, `postsMoreLabel` |

The top claims its Stories in the page ledger, so a later listing with `unique="true"` does not repeat them. A part with nothing to show is not drawn: with no side block the lead takes the width with its picture beside its words, and with no posts there is no panel. `data-shape` names what is left (`lead-side`, `lead`, `side`).

**The sections** (`layout="front"` on a listing with `prominence`) are drawn as newspaper fronts under large headings: the section's name linked to its page, the lead and features beside the briefs, then the `more` link. Sections come in the order of their best recent Story. A front listing always draws the front, so a section whose Stories are all old, and every section of a site that has rated nothing, is a grid of briefs with pictures. Nothing leaves a hole: a front with no briefs takes the width, one or two briefs share it and draw larger pictures, and one or two briefs beside a tall lead grow to fill the column. Each group has the id `section-<name>`, for a table of contents in the side column. Without `sections="N"` the listing is one front with no heading, for a section's own page.

`by="field:<name>"` reads a Story's section from a front matter field, for a site that stores its editorial Stories in one section and names the beat each is about in a field. It applies to `sections="N"` and to `section="<value>"`.

The other index pages use the same includes: point `urls.types.<type>.index.source` or `urls.sections.<name>.index.source` at a page file.

**A site's own picture, label and date.** A Story's stored cover is the card's picture. For a Story with none, the `card_picture(entry, page)` hook returns the site's own drawing (inline SVG, say), framed like a stored picture and hidden from assistive technology. `card_kicker(entry, page)` returns the label over the lead (the section's label without the hook). The date follows `site.dateFormat`. A `card` hook that returns `None` leaves that entry to the standard card, so a site can draw one kind of entry itself.

**Theming.** Set these on `:root` or any ancestor of the content; every one has a default from the site's tokens:

| Property | What it sets |
| --- | --- |
| `--papyrus-text-body-size`, `--papyrus-text-body-line` | Body text: an article's paragraphs and every blurb on the home, section and list pages, in every tier. A site with its own article type sets this pair to that type, so index pages and articles match (18px on a 1.6 line when nothing sets it) |
| `--papyrus-layout-gap`, `--papyrus-layout-section-gap` | The space between columns, and above each section |
| `--papyrus-layout-heading-font`, `-heading-size`, `-heading-weight`, `--papyrus-layout-panel-heading-size` | Section headings (the font also draws the top's headline) and the posts panel's heading |
| `--papyrus-layout-top-size`, `-lead-size`, `-feature-size`, `-brief-size` | The headline of the top, and of each tier in a section |
| `--papyrus-layout-picture-ratio`, `-picture-radius`, `--papyrus-layout-brief-picture`, `-brief-ratio` | The shape of pictures, and the width and shape of a brief's |
| `--papyrus-layout-quiet`, `--papyrus-layout-kicker`, `--papyrus-front-panel` | The colour of dates, of the label, and of the panels |

The rules ride in one `<style data-papyrus="front-layout">` element on the pages that use the layout, after the prominence rules. A page that does not use it carries nothing and renders byte for byte as before. The markup names layouts only: no star value, dwell or review label.

#### Moving a site that drew its own front

A site that arranged the rows into a front in its own `page_finish` hook (Machines on Machines' `_newspaper_fronts`, MoM PR 488) keeps working on this release: core no longer emits `papyrus-row` rows, so the hook finds none to rearrange and leaves core's front as it is. To finish the move, on this release:

1. Delete the site's own `_newspaper_fronts` and its helpers (`PROMINENCE_ROWS_START`, `_parse_prominence_rows`, `_front_columns`, `_front_slot`, `_newspaper_front`) and its call in `page_finish`.
2. Rename the site's CSS selectors: `.mom-front` to `.papyrus-front`, `.mom-front-top` to `.papyrus-front-top`, `.mom-front-main` to `.papyrus-front-main`, `.mom-front-rail` to `.papyrus-front-rail`, and `.mom-front-more` (the grid of briefs) to `.papyrus-front-grid`. Keep only the site's own type and colour rules; core now carries the side column's fitting rules (`contain: size`, wrap, clip), the clamp and the feature panel.
3. Delete the site's own `fillFrontRails` script, and give the blurb of the site's own brief the class `papyrus-brief-blurb` (for example `<span class="rh-brief-blurb papyrus-brief-blurb">`), so core's script fills it and core's clamp applies.
4. Keep the `card` hook that takes `tier`: it still draws every card, its own brief for `minimum` included. Slots carry no `data-place` attribute; the column a slot is in says where it is.
5. Move the candidate counts into settings: an include's `per` and `streamRows="4"` still work as before; `briefs="15"` (or `listings.prominence.slots.group.briefs`, 15 by default) says the same thing directly.

**Re-rendering.** A page's digest carries the featured Stories (item ids, no stars) when it has any, next to its Stories in order. The `story-stars` task and the stale-listings pass compare digests, so a rating that moves a Story into or out of a slot rewrites the listing pages that show the Story even when the order did not move, and a dwell window that ends overnight is corrected by the next stale pass (a second pass rewrites nothing). Story pages are never rewritten for either. A page whose hook calls `page.prominent` is rendered again when the set of Stories inside a window (item id and tier) changes.

**Privacy.** The stars are read at projection time and appear in no output. HTML pages name layouts only (`papyrus-front-main`, `data-tier="feature"`); the Markdown twins, `llms.txt`, feeds, the sitemap and every public data file list the same Stories as before and carry no tier, rating or window (`features_backend/site/story-prominence-pages.feature`, `standard-story-star-ranking.feature`).

### Reference prominence (the same newspaper front for References)

References get the Stories' rule (epic PPY-fb6150, successor of PPY-3c4b68): ranking only sorts, and the editors' stars set how large a Reference is drawn and for how long. The pure rule is `src/papyrus_content/projection/standard/reference_prominence.py`; the scenarios are `features_backend/site/reference-prominence.feature`.

| Reference | Slot | While |
| --- | --- | --- |
| accepted, 5 stars | lead | `age_days <= dwellDays["5"]` (21) |
| accepted, 4 stars | feature | `age_days <= dwellDays["4"]` (7) |
| every other (3 stars, unrated, 1 or 2 stars, and every pending Reference, whatever its stars) | brief | always |

`age_days` counts from the Reference's `acceptedAt`, the moment it was accepted and so reached the public lists. A Reference's own date (`sourceDate`) is the source's, and most References have none: on Machines on Machines (2026-12-10) 9 of 448 five-star and 24 of 553 four-star References carried one, and none fell inside a window. A person's star on a pending Reference, or on one a machine accepted, accepts it as theirs, so `acceptedAt` is then the day a person vouched for it. The slots, windows and mode are the site's `listings.prominence`, with the Stories' block kinds (`home`, `group`, `sectionFront`, `listing`): one setting for both.

**An include.** `::include{kind="references" select="recent" count="12" prominence="listing"}` draws the References the include selects as a newspaper front: the lead and the features in the main column, every other one as a brief (`<article class="home-page-brief" data-tier="minimum">`: a small picture, the host, the linked headline, the dates and the summary as a `papyrus-brief-blurb`) in the side column, in the include's order. `lead="N"` and `feature="N"` override the block kind's slots. The include selects exactly what it would without `prominence` (its `count`, the page ledger), so its Markdown twin and the page's data are unchanged; `count` is the number of brief candidates. A paged include, `card="row"`, an explainer and `counts` cannot ask for prominence. A site none of whose accepted References is rated, `mode: "position"` and `prominence="none"` draw the include as before; on a rated site a block with nothing in a window is a grid of briefs.

**A hook.** `page.prominent_references(references, block="group", *, lead=None, feature=None, briefs=None)` takes Reference keys, source addresses (the link a stock tile carries, so a hook that redraws stock tiles can name them) or snapshot records, in the block's ranked order, and returns `Placement` records (as `page.prominent` does for Stories), whose `entry` is the Reference's public snapshot record; one the snapshot does not hold is left out and one named twice is placed once. Stock tiles are unchanged (no new attribute), so a site that does not use prominence is byte for byte what it was. When something is featured, `briefs` (else the block kind's `briefs`) caps the minimum References that follow; with nothing featured every Reference comes back as `minimum`. A page whose include asks for prominence, or whose hooks see the site, carries the in-window References it shows (key and tier) in its digest, so the day a window ends redraws it.

**Privacy.** The front adds layout names only: no star value and no window is in its markup. (No Reference card prints its stars, `home-page-reference-stars.feature`, and `references.json` carries none: prominence reads the private rating the projection puts back on each record in memory.)

### Images and citations

Every site has `::image{...}` (responsive pictures from renditions), `[@key]` and `::citations` without declaring anything in
`web/projection.json`. A site opts out with `"images": false` or `"citations": false`, sets `"citations": {"links": "external" | "internal" | "none"}` to change how
the bibliography links a source (default `external`; see [markus-content-markup.md](markus-content-markup.md#how-the-bibliography-links-a-source)), shows every marker as a superscript number under a References heading and ends every outside link with the external-link icon, with no setting (see [markus-content-markup.md](markus-content-markup.md#how-a-marker-reads-in-the-text) and [the icon](markus-content-markup.md#the-external-link-icon); the settings `citations.inline` and `citations.externalIcon` were removed), and configures pictures by declaring
`"images": { ... }` (`widths`, `formats`, `quality`, `layouts`, `gatsby_parity`, `listing_max_width`; Anth.us declares
`gatsby_parity`, `placeholder` and `listing_max_width` only to match its earlier Gatsby site). With nothing declared the
renditions are the pipeline defaults: widths 480, 768, 1024, 1366 and 1920, WebP, a 1024 px fallback, lazy loading, no
`listing_max_width`; renditions are made at upload by the renditions function and stored under `assets/responsive/` (under
`urls.basePath` when the site has one).

What a body may contain is one value, `BodyFeatures` (`markus_renderer/body_features.py`), taken from the site projector
(`body_features()`): images on or off, citations on or off, and whether the site has a media store. `derive_body` validates a
body with it at save, the content-actions function installs it for every save and publish, the CLI asks the site for it
(`deriveMarkus` answers with `features`), and the projector renders with the same settings and the same directive registry.
A site with no media bucket (`PAPYRUS_SITE_BUCKET`) refuses `::image` at save ("no media store"). A publish also renders the
page's body first (`render_preflight`), so a body that only the site's store can reject (renditions never made) is refused
before published data is written.

A page that uses neither feature is rendered exactly as before. Plain Markdown images are only upgraded when `images` is
declared as an object.

### 1.11 Capabilities Papyrus provides to every site

Beyond the above, the package ships **VideoML video pipeline** as a standard
capability (decision 9): `papyrus videos ...` commands, the script DSL, browser
preview bundle, `article-video` playback component, and the `video-mode` helpers,
moved from TI's pipeline (`publications/threat_intelligence/videoml/*`,
`components/article-video.tsx`, `lib/video-*.ts`, `scripts/videoml/*`).
Brand-specific parts (title-slide and quote-card components, rhythm tokens,
pictogram art) are supplied by the publication through `brand.video`.

## 2. Content flow, end to end

```text
 author in /newsroom (or agent/CLI)
   -> Item (bodyMarkus; bodyIr derived on save)          model EXISTS; bodyMarkus/bodyIr and editing UI MISSING
   -> staging: drafts-as-published, Cognito-gated        MISSING (preview repository, gate, export --drafts)
   -> publish: validate, slug/aliases, projectItemToPublished -> Published*   MISSING (only `content seed-edition`)
   -> Published* (guest-readable)                        EXISTS
   -> production frontend:
        Pretext: SSR + /api/revalidate                   EXISTS
        Markus : publish mutation projects the affected pages into S3 (CloudFront serves)   EXISTS (s3-projection)
   -> rebuild-on-publish (Amplify webhook, static)       REPLACED by projection; legacy reader only
```

| Piece | State | Phase |
| --- | --- | --- |
| Item/Edition model, media, Published* | exists | - |
| **Published packages + Semantic Release** (1.3, 1.5); skeletons and PyPI deps exist (#100), nothing published | partly | 2 (first: everything else consumes it) |
| `@anthusai/papyrus/infra` subpath + optional CDK peers (exists, spike-proven), GitHub OIDC roles, GitHub App runbook | partly | 2 |
| `defineSite`/`withPapyrus`/`papyrus-app`, `defineSiteBackend`; remove built-in `publications/*` brands from the tarball (C1) | spike versions exist | 2 |
| Schema additions (1.8), one-time `body[]` conversion | do not exist | 2 |
| Generic **publish step**, **Markus importer**, **exporter** (published and drafts) | do not exist | 2 |
| **Preview repository**, staging gate, staging branch/export job | do not exist | 2 |
| **Article editing UI** in the newsroom app (Markus editor + validation + preview) | does not exist | 2 |
| **Rebuild-on-publish** webhook | does not exist | 2 |
| VideoML as a Papyrus capability | exists only inside TI's fork | 2 |
| Pretext ISR revalidation | exists | - |

The importer treats the Markus directive and citation vocabulary as lossless
interchange. `ImagePipeline` renditions run at export/build time.

## 3. Per-site gap list

Checklist: (a) depends on versioned Papyrus packages; (b) brand in its own repo;
(c) own backend by IaC; (d) CMS app = newsroom app; (e) frontend consumes the
contract; (f) deploy on push, GitHub App, no stored tokens; (g) staging with
drafts behind Cognito.

| | p.apyr.us | Threat Intelligence | Pilobol.us | Anth.us |
| --- | --- | --- | --- | --- |
| Repo today | the Papyrus repo (`main`) | fork, 81 ahead / 210 behind develop | `Pilobol.us` (reader) + Papyrus `main` (CMS) | `Anth.us-web` (reader), no CMS |
| (a) packages | n/a: is the product repo | no: fork | reader: SHA clone; CMS: floats on `main` | reader: SHA clone; no CMS |
| (b) brand | in Papyrus | in fork | in Papyrus | in Papyrus |
| (c) backend IaC | hand-made app | hand-made app | **yes** (CDK) | none |
| (e) frontend | Pretext, live | Pretext blog, live | Markus; reads Git, not CMS | Markus; reads Git submodule |
| (f) deploy | push (token-based connection) | last build 2026-08-29 | push; CMS connected by shell PAT | **manual zip; repo not connected** |
| (g) staging | no | no | no | branch exists (`SITE_ENV`), no drafts, public |

### 3.1 p.apyr.us (Phase 4)

1. New repo `AnthusAI/p.apyr.us` on the standard (decision 3); Papyrus repo stops
   deploying anything (its CI becomes tests + release). Reconnect Amplify app
   `dbsyytcm9drqa` to the new repo through the GitHub App without recreating
   the backend (the data stays in AppSync/S3): pause the production branch,
   reconnect, verify, resume.
2. Frontend: one `WEB_COMPUTE` app. Marketing and four-tier pricing as site-owned
   routes; `/information` in the Pretext blog layout; AI/ML blog items convert
   `body[]` to `bodyMarkus`; 301s from today's article paths.
3. `papyrus.anth.us` -> Amplify 301 to `https://p.apyr.us/<path>`, then
   decommission after verification.
4. Replace the `dbsyytcm9drqa` special cases (C5) first; they protect
   production S3 Vectors, backups and SES.

Risks: reconnect must not rebuild the backend; old paths are not kept alive (Papyrus keeps no redirects, PPY-461dbb); the product-site rewrite is a content/design task, separate from the
pattern.

### 3.2 Threat Intelligence: de-fork plan

Target: `AnthusAI/Threat-Intelligence` keeps brand, content, procedures; depends
on the packages; Amplify app `d3on1y5vlrxmam` reconnected via the GitHub App.
Classification of the fork's diff against merge-base `95df656` (126 files,
+35k/-19k; 52 are core edits outside `publications/` and `src/stories`):

| Diff | Class | Action |
| --- | --- | --- |
| `publications/threat_intelligence/**`: brand, theme, seed, pictogram art, blog-defense, skills, tests (note: Papyrus `develop` still has an older copy) | **Brand/content: stays in TI** | Becomes `publication/`, `procedures/`, `skills/`. Delete the `develop` copy once TI is on the packages |
| `publications/.../videoml/*` pipeline (`video_pipeline.py`, `videos_commands.py`, `videos_dsl.py`, `preview-bundle`, `browser-bundle`, `seed-video-catalog`), `components/article-video.tsx`, `lib/video-mode.ts`, `lib/video-script.ts`, `scripts/videoml/**`, `public/videoml/**` | **Upstream: standard VideoML capability** (decision 9) | Rework against develop as `papyrus videos` + npm module |
| `ti-title-slide`, `ti-quote-card`, `ti-video-rhythm`, `pictograms/art.tsx` | Brand | Stay; registered through `brand.video` |
| `pictograms/system.tsx`, `registry.ts` | Upstream if generic | Decide per file; default: system upstream, art stays |
| `lib/site-brand.ts`, `lib/ti-body-fonts.ts` | Brand config | Into TI `papyrus.config.ts` (fonts are brand tokens) |
| `amplify/auth/publication-redirects.ts`, `config/auth-redirect-urls.json`, `lib/site-brand-auth.ts`, `amplify/auth/resource.ts`, `amplify/backend.ts` | **Upstream** | Becomes the `defineSiteBackend(site)` auth config (1.6); rework against develop, no cherry-pick |
| `lib/graphql-content-repository.ts`, `cached-content-repository.ts`, `content-repository.ts`, `content-types.ts`, `amplify-server-runtime.ts`, `amplify-client-provider.tsx` | **Upstream, check first** | Develop already reads with guest IAM (`authMode: identityPool`); port only what is missing |
| `lib/blog-feature-solver.ts`, `blog-rhythm.ts`, `components/presentation-header.tsx`, `presentation-shell.tsx`, `article-page.tsx`, `archive-shell.tsx`, `presentation-rhythm-hrule.tsx`, `use-rhythm-overlay.ts`, `lib/newspaper-layout.ts`, `pretext-layout.ts`, `edition-sections.ts`, `app/**` | **Upstream: Pretext `blog` layout** | Largest and riskiest. Generic engine into `renderers/pretext/`; TI header art and obstacles to the brand. Component by component |
| `.storybook/**`, `src/stories/**` | Drop | Scaffold |
| `components/topic-steering-workspace.tsx`, `corpora/example-newsroom-sections.yml`, `src/papyrus_content/{cli,papyrus_config,seed_edition}.py`, `procedures/**`, `features/**`, `scripts/ensure-sandbox-amplify-outputs.mjs`, `package.json` | Mixed | Review individually; most are stale versions of files develop reworked |
| `AGENTS.md`, `README.md`, `.env.example`, `.gitignore` | Rewrite | Standard skeleton |

Method: no 210-commit rebase. Fresh publication-repo history from the standard
skeleton (keep the old repo for continuity), port brand/content, and open one
Papyrus PR per upstream row against current code. Verify by comparing a build on
the packages against live `threat-intelligence.anth.us`.

Risks: the blog-layout upstream is a visual-regression risk (carry TI's
pixel-level tests); the TI backend must keep its data when its repo changes;
the video pipeline move is the second-largest piece after the layout; TI's
board is the separate `TI` Kanbus board.

### 3.3 Pilobol.us (Phase 3; first to migrate, and the spike's site)

1. Move `publications/pilobol_us/` and `publications/pilobolus/` into the repo
   as `papyrus.config.ts`/`publication/`/`corpora/`; the repo depends on the
   packages. CMS app `d11eu9hbs2mipk` builds from the Pilobol.us repo (today it
   floats on Papyrus `main`).
2. `infra/site.json`; GitHub App connection for the CMS and reader apps; drop
   the PAT.
3. Importer loads the 10 articles in `web/content/articles/` and
   `web/content/a-fungus-among-us.md`; preserve slugs, `::image{}` assets under
   `web/content/assets/`, citations, `og-cover` images.
4. Reader reads the exported snapshot; delete `content/` after a rendered-HTML
   diff (Git vs CMS) is identical or explained.
5. Add the `staging` branch with drafts export and the Cognito gate;
   rebuild-on-publish webhook.

Estimate (spike): 4-6 working days for the CMS app, backend and staging gate,
once the Phase 2 pieces exist (excluding the importer/exporter and reader snapshot):
release pipeline and extras fixes 1-1.5, brand/config move 0.5, repo scaffold +
`infra/site.json` + GitHub App + replacing the PAT 1-1.5, CMS app with backend
pipeline verified against production data 1-1.5, staging branch + gate +
`SITE_ENV` guards 1. Biggest risk: attaching the live CMS app `d11eu9hbs2mipk`
to the new repo without rebuilding its backend.

Risks: the build contract changes under a live site (verify the HTML diff
first); a CMS outage at build time must fail the build, not publish an empty
site; narration/effects scripts in `web/build_via_papyrus.py` are reader-only
and stay in `reader/`.

### 3.4 Anth.us (Phase 3)

`anth.us` is **live on the Markus reader as of 2026-10-04** (app
`d2hbn1ig6nqyhy`, branch `main` = production, `staging` = guarded copy). What
remains is making it standard; there is no cutover decision left. Note that its
`AGENTS.md` still says "STAGING, not production" and "no custom domain"; that
text is stale and gets rewritten in this phase.

1. Provision CMS app + backend (`infra/site.json`, `papyrus.config.ts` with brand
   `anth-us`, `newsroom.anth.us`).
2. Connect the repo to the reader app with the GitHub App and retire manual zip
   deploys (also fixes the caveat that `customHttp.yml` does not apply to zip
   deploys). Remove the app-level `X-Robots-Tag` header flagged in its
   `AGENTS.md`.
3. Importer must preserve: ~232 `::image{}` and 197 citation entries (25
   bibliographies); the content-branch dependency (`content/markus-native-markup`
   of `anthus-site-content`); and **URLs**: the 403 redirect entries in
   `web/custom-rules.json`, generated today by `anthus_urls.py`, are not carried over
   (superseded 2026-12-09, PPY-461dbb: Papyrus keeps no redirect store), with `_assert_no_shadowed_pages` kept.
4. Page-generation modules (`anthus_pages`, `anthus_page_html`, home/listings/
   tags) stay in `reader/`: they are the frontend, not content.
5. Staging: the existing guarded `staging` branch becomes the Cognito-gated
   drafts site (1.10); today it is public with noindex.

Risks: live SEO (keep `bin/check-guards.py` and `bin/simulate-redirects.py` as
CI gates); Git content stays source of truth until the CMS import is proven
identical, never edited in parallel; `anth.us` is production now, so every step
is verified on staging first.

## 4. Conflicts between current code and the decisions

- **C1. Brands live in Papyrus.** `publications/{threat_intelligence,pilobol_us,anth_us}` and the closed `SiteBrandId`/`ThemePackId` unions contradict "brand in its own repo" and "register without editing Papyrus". Core imports TI-only modules ([pluggable-publishers.md](pluggable-publishers.md) 2.6).
- **C2. The Pilobol.us CMS is Papyrus `main`**, not a repo depending on a versioned Papyrus. `docs/site-hosting.md` and `publications/pilobol_us/docs/bootstrap.md` document that as the pattern; they must be rewritten.
- **C3.** `pluggable-publishers.md` says brands are added by "editing the `SITE_BRANDS` map"; replaced by 1.9. Its no-runtime-plugin-loader rule stays valid.
- **C4. The app shell supports one site**: `bin/app-shell.ts` imports `sites/pilobol-us.ts`, repo hardcoded to Papyrus, single `main` branch, no reader app, a hand-copied build spec, and a **GitHub PAT from Secrets Manager** (`amplify/github-app-token`, `githubTokenSecretName`), which decision 7 forbids.
- **C5. Site logic keyed to the p.apyr.us app id** in `amplify/backend.ts` (lines 41, 69, 179, 299), `amplify/auth/resource.ts`, `functions/console-chat-responder`.
- **C6. The Markus readers do not read the CMS** (Pilobol.us, Anth.us).
- **C7. Anth.us deploys by manual zip.**
- **C8. Packaging blockers** (`tactus @ file:///...`, `package-mode = false`, `private: true` package.json, Lambda bundling copying `src/`): resolved by the spike skeletons in #100 (1.3, 1.4); publishing is still to do.
- **C9. `Item.body` is `string[]`** with no Markus source; reader and staging cannot represent directives, citations or aliases.
- **C10. VideoML lives in TI's fork** (and an older copy in Papyrus's `publications/threat_intelligence`), not as a Papyrus capability.

## 5. The spike (done: PPY-82be6c, PR #100)

**Verdict (2026-10-05): the packaging approach works with changes.** Route-shim
option A (app) and `defineSiteBackend` option A (backend) both hold; the
option B fallback (assemble the app at build) is not needed. Proven on a
scratch copy of the Pilobol.us setup with local packs only (`npm pack` tarball
`0.1.0-next.6`, local wheel `0.1.0.dev6`; nothing published, no production app
touched; scratch AWS resources and repo deleted). The changes it forced are
folded into sections 1.3, 1.4, 1.10 and 4.

Also measured: a sandbox backend deploy takes about 9.5 minutes. PR #101
repaired the inbound-email CI job (it had been red on every run since June) by
installing the `newsroom` extra and typescript; the same PR made `humanus` a
base dependency.

### Acceptance checklist

Prerequisites
- [ ] Name availability re-checked immediately before first publish (`@anthusai/papyrus`, `papyrus-newsroom`); npm scope ownership confirmed. (Needs Ryan.)
- [x] `anthus-markus` on PyPI matches the `v0.5.1` tag; `tactus` and `humanus` resolve from PyPI; no `file://` or `git+` dependency remains in the wheel metadata.

Packages
- [ ] Papyrus `develop` release workflow publishes `X.Y.Z-next.N` of both packages via Semantic Release with OIDC trusted publishing (no `NPM_TOKEN`/`PYPI_TOKEN`). Not done: spike used local packs.
- [ ] Versions are identical across the two packages; the backend's version assertion passes. (Lockstep mapping to PEP 440 used in the spike; assertion untested against real releases.)
- [x] `pip install "papyrus-newsroom[markus]"` in a clean venv builds a static Markus reader (12 Pilobol.us pages; no checkout, no `PAPYRUS_ROOT`). Python 3.12 caveat on Amplify (1.3).

CMS app and backend
- [x] Scratch publication repo has `papyrus.config.ts`, Next shell, and `amplify/backend.ts` using `defineSiteBackend`; `next build` passes. Brand renders without a Papyrus edit.
- [ ] Amplify builds the CMS app from the repo via the GitHub App and `ampx pipeline-deploy` creates the backend. **Not testable without the Amplify GitHub App handshake** (Ryan). Locally simulated and passing: `npm ci`, `ampx generate outputs`, `npm run build` from a clean copy.
- [x] A Python Lambda is bundled by `pip install papyrus-newsroom==<same version>` and invokes (HTTP 200) in a sandbox backend (`ampx sandbox`, not pipeline-deploy). Not done in the spike: console-responder container image, SES/Slack/backup features. Since PPY-e186e5 the SES receipt rule set, SES identity handling and the backup vault are site-scoped and synth-tested (offline) so a second site can deploy beside the old p.apyr.us backend; the console responder image stays off and needs separate work, Slack is off by default; real SES delivery and Backup runs remain unproven until a real deploy (P5-07, P5-11). Names and human steps: `docs/site-hosting.md`, "Backend features and account-global names".
- [~] `/newsroom` renders with the brand (HTML only; with `newsroomBasePath: ""` it redirects to `/`). PPY-f08e59 audited the root mount: middleware rewrites `/x` to `/newsroom/x`, `/newsroom/*` redirects to `/*` with the query string (OAuth `code`/`state`) intact, staging never gates a CMS-only host (so anonymous requests cannot loop to `/`), and path parsing, history URLs and links go through `lib/newsroom-base-path.ts`. Unit checks: `npm run test:newsroom-root-paths`. **Manual check still required after the first deploy:** sign in with Google from `https://<cms-host>/` and confirm the return lands on `/` (not `/newsroom`), then open `/references` and reload. Sites that own `/` (Threat Intelligence, p.apyr.us) keep the default `/newsroom` base path.

Staging
- [ ] A `staging` branch builds frontend-only against the production backend's outputs. **Not testable without the GitHub App/Amplify** (branch deployment against another branch's backend); the frontend-only pattern passes locally.
- [x] Guest reads `PublishedItem` through `ContentRepository` and cannot see a draft (404). [ ] Draft visible on staging via the Pretext path and `papyrus system content export-published --drafts` (the command exists; this check was not run).
- [x] Authorization enforced by AppSync (12/12 checks): editor reads draft `Item`; guest and signed-in non-editor get Unauthorized; staging route redirects anonymous, 403s non-editors, shows the draft with a STAGING banner to editors.
- [ ] noindex, `Disallow: /` and banner guards (`SITE_ENV`) and Markus drafts export: not tested.

CI and updates
- [ ] A GitHub Actions job assumes an AWS role through GitHub OIDC and performs/denies actions as specified.
- [ ] Renovate opens one grouped PR bumping the two Papyrus packages. (Add `npm ci --dry-run` to CI, 1.4.)

Result
- [x] `infra/` app deploys via `@anthusai/papyrus/infra`: synth only (app-shell template: Amplify App/Branch/Domain, 2 roles), nothing deployed; without the CDK the import fails with the clear message and the plain app install pulls no CDK packages (`npm ls aws-cdk-lib constructs` empty).
- [x] Written result on PPY-82be6c and in the body of PR #100: pass/fail per item, option A for both app and backend.
