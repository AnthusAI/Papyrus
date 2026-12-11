# Pilobolus CMS Bootstrap

Pilobolus ships as **two Amplify apps**: a static Markus reader on
[pilobol.us](https://pilobol.us) and a Papyrus **WEB_COMPUTE** CMS for
`/newsroom`. This runbook covers the CMS app only. The reader is documented in
[AnthusAI/Pilobol.us](https://github.com/AnthusAI/Pilobol.us).

## Architecture

```text
pilobol.us (WEB, d1od6t7lzbwanr)     newsroom.pilobol.us (WEB_COMPUTE, pilobol-us-cms)
├── AnthusAI/Pilobol.us              ├── AnthusAI/Papyrus
├── Markus static HTML               ├── Next.js + Amplify Gen 2 backend
└── No /newsroom                     └── /newsroom + own AppSync + S3 bucket
```

Do **not** point Pilobolus corpus import at the shared p.apyr.us backend
(`dbsyytcm9drqa`). That stack holds unrelated AI/ML publication data.

## Configuration files

| File | Purpose |
| --- | --- |
| `corpora/pilobol-us-steering.yml` | Corpus keys, S3 prefixes, classifiers |
| `corpora/pilobol-us-newsroom-sections.yml` | Desk definitions (Field Notes, Strangler Control, …) |
| `corpora/pilobol-us-analysis-profiles.yml` | Biblicus re-index profiles for Pilobolus |
| `publications/pilobol_us/brand.ts` | `PAPYRUS_SITE_BRAND=pilobol-us` runtime config |

After the CMS app deploys, replace `<pilobol-us-cms-media-bucket>` in
`pilobol-us-steering.yml` with the bucket from that app's `amplify_outputs.json`
(`storage.bucket_name`). For sandbox rehearsal, generate a run-local steering
file instead:

```bash
PYTHONPATH=src python -m papyrus.cli ops categories sandbox-steering-config \
  --config corpora/pilobol-us-steering.yml \
  --output .papyrus-runs/pilobol-us-cms/sandbox-steering.yml
```

## 1. Create the CMS Amplify app

Create a **new** Amplify app (console or authenticated CLI):

- **Name:** `pilobol-us-cms`
- **Repository:** `https://github.com/AnthusAI/Papyrus`
- **Platform:** `WEB_COMPUTE`
- **Build spec:** root `amplify.yml` (same as p.apyr.us / Threat Intelligence)
- **Branch:** `main` (or your deploy branch)
- **IAM role:** reuse an existing SSR logging role (e.g. Threat Intelligence app)

### Branch environment variables

Set on the CMS branch (mirror Threat Intelligence `d12wnrx15qbcc2` / `main`):

```bash
PAPYRUS_SITE_BRAND=pilobol-us
NEXT_PUBLIC_PAPYRUS_SITE_BRAND=pilobol-us
PAPYRUS_CONTENT_SOURCE=graphql
PAPYRUS_EDITION_SLUG=current
PAPYRUS_ENABLE_CONSOLE_RESPONDER=false
PAPYRUS_ENABLE_SLACK=false
```

Trigger the first deploy. Note the new `appId`, AppSync endpoint, media bucket,
and the authoring role ARN from `amplify_outputs.json` / CloudFormation outputs.

Record them here after first deploy:

```text
appId:           d11eu9hbs2mipk
defaultDomain:   d11eu9hbs2mipk.amplifyapp.com
GraphQL:         https://q2c7ulf45rh2nesbg6p3yki4si.appsync-api.us-east-1.amazonaws.com/graphql
Media bucket:    amplify-d11eu9hbs2mipk-ma-papyrusmediabucket0dab24-nictgfucsrga
Authoring role:  arn:aws:iam::335163751677:role/<siteId>-papyrus-authoring
```

The app shell is provisioned by `@anthusai/papyrus/infra` (CDK) from the
publication's `infra/site.json` (see
[`infra/amplify-app-shell/README.md`](../../../infra/amplify-app-shell/README.md)):
no GitHub token is stored. After the one-time GitHub App connection per app
([`docs/site-hosting.md`](../../../docs/site-hosting.md#one-time-github-app-connection-per-app)),
the backend deploys via `ampx pipeline-deploy` on the first Amplify CI build of
`main`, pinned to the `papyrusVersion` in `site.json` (no floating `main` of
`AnthusAI/Papyrus`). The `Repository` line above describes the legacy app
`d11eu9hbs2mipk` until the Phase 3 migration.

## 2. DNS

Hosted zone: `pilobol.us` (`Z09961547QX1VHIXOBD7`). Apex + `www` belong to the
**static reader** (`d1od6t7lzbwanr`). Attach the CMS on a subdomain:

1. Verify the CMS on `https://<appId>.amplifyapp.com/newsroom` first.
2. In Amplify → Domain management → add `newsroom.pilobol.us`.
3. Let Amplify create the alias record in Route 53.

## 3. Operator environment

```bash
PAPYRUS_SITE_BRAND=pilobol-us
NEXT_PUBLIC_PAPYRUS_SITE_BRAND=pilobol-us
PAPYRUS_GRAPHQL_ENDPOINT=<from amplify_outputs.json>
```

Run the CLI with AWS credentials for the authoring role (no token to mint):

```bash
AWS_PROFILE=<profile> PYTHONPATH=src python -m papyrus.cli system config check-access
```

## 4. Materialize newsroom config

```bash
STEERING=.papyrus-runs/pilobol-us-cms/sandbox-steering.yml  # or updated pilobol-us-steering.yml

PYTHONPATH=src python -m papyrus.cli knowledge sections import-from-file \
  --config corpora/pilobol-us-newsroom-sections.yml
PYTHONPATH=src python -m papyrus.cli ops categories import-config --config "$STEERING"
```

## 5. Corpus accession and reference registration

Canonical layout:

```text
corpora/pilobol-us/
  metadata/
    config.json
    catalog.json
  imports/
```

Sync accession to the CMS bucket:

```bash
PYTHONPATH=src python -m papyrus.cli system corpora sync-to-cloud \
  --config "$STEERING" \
  --corpus-key pilobol-us
```

Register accepted references (ingestion rationale stays on `Reference.metadata` by default):

```bash
PYTHONPATH=src python -m papyrus.cli references prepare-catalog \
  --config "$STEERING" \
  --corpus-key pilobol-us \
  --catalog corpora/pilobol-us/metadata/catalog.json \
  --output .papyrus-runs/pilobol-us-cms/prepared-catalog.json

PYTHONPATH=src python -m papyrus.cli references create-from-catalog \
  --config "$STEERING" \
  --corpus-key pilobol-us \
  --catalog .papyrus-runs/pilobol-us-cms/prepared-catalog.json \
  --status accepted
```

## 6. Google sign-in

Google is the standard sign-in. The site's `infra/site.json` sets
`cms.cognitoDomainPrefix`; the Amplify backend secrets `GOOGLE_CLIENT_ID` and
`GOOGLE_CLIENT_SECRET` come from a Google OAuth client (an existing client can
be reused by adding the new Cognito origin and redirect URI to it).

Follow [`docs/google-oauth-setup.md`](../../../docs/google-oauth-setup.md) for the
full Google Cloud Console walkthrough. Pilobolus uses:

- Cognito domain prefix: `papyrus-pilobol-us`
- Google redirect URI:
  `https://papyrus-pilobol-us.auth.us-east-1.amazoncognito.com/oauth2/idpresponse`
- App callback URLs (Papyrus only, not Google):
  `https://newsroom.pilobol.us/`, `http://localhost:3001/`, …

## 7. Verify

- `https://newsroom.pilobol.us/newsroom` loads Pilobolus theme (`pilobol-us` pack).
- GraphQL shows Pilobolus corpora only (not p.apyr.us AI/ML data).
- Reference list matches the accepted catalog count.
- `https://pilobol.us/newsroom` still 404s on the static reader (expected until
  you deliberately add a redirect or link out to the desk URL).

## Newsroom sections

| id | title |
| --- | --- |
| `field-notes` | Field Notes |
| `strangler-control` | Strangler Control |
| `mycelial-signals` | Mycelial Signals |
| `source-intake` | Source Intake |

## Local development

Point `.env` at the Pilobolus CMS sandbox or deployed backend, not p.apyr.us
production, unless you intentionally share a stack:

```bash
PAPYRUS_SITE_BRAND=pilobol-us
npm run dev
# http://localhost:3010/newsroom
```

Demo mode without a backend: `/newsroom?demo=1` (fake GraphQL profile in
`lib/newsroom-demo-profile.ts`).

See also: [`docs/google-oauth-setup.md`](../../../docs/google-oauth-setup.md),
[`docs/new-publication-from-corpus.md`](../../../docs/new-publication-from-corpus.md),
[`docs/site-hosting.md`](../../../docs/site-hosting.md),
[`.agents/skills/publication-bootstrap/SKILL.md`](../../../.agents/skills/publication-bootstrap/SKILL.md).
