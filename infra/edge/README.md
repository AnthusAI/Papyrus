# Edge distributions

CloudFormation templates of the hand-run `papyrus-edge-<site>` stacks that front a site. They were kept outside git until PPY-84cce3; these are the deployed versions.

| Template | Stack | Origin |
| --- | --- | --- |
| `pilobol-us.yaml` | `papyrus-edge-pilobol-us` | Pilobol.us S3 projection bucket (OAC), with the directory-index and pattern-redirect function |
| `anth-us-s3.yaml` | `papyrus-edge-anth-us` | Anth.us S3 projection bucket (OAC), pattern-redirect, index and header functions |
| `threat-intelligence.yaml` | `papyrus-edge-threat-intelligence` | The Threat Intelligence Amplify app (main and staging distributions). The deployed version (refreshed from the live stack 2026-10-31, PPY-f40298), kept as a rollback reference. It already takes the site bucket as a parameter and serves the default behavior from the S3 projection; the media and reader-cache proposals below are older and still describe the Amplify-default shape |
| `threat-intelligence-media.yaml` | `papyrus-edge-threat-intelligence` (proposed) | Same stack plus a `/api/media/media/*` behavior that serves the media bucket through an origin access control. Not deployed. See `docs/video-loading.md` |
| `threat-intelligence-reader-cache.yaml` | `papyrus-edge-threat-intelligence` (proposed) | The deployed template plus a `ReaderPagesCachePolicy` on the main distribution's default behavior (honours the origin `s-maxage` and `stale-while-revalidate`, keys on the Next RSC headers, ignores cookies and query strings). `/newsroom*`, `/api/*` and `/_next/image*` keep CachingDisabled. The staging distribution is unchanged because staging serves drafts. Not deployed (PPY-79e668) |
| `p-apyr-us-reader-cache.yaml` | `papyrus-edge-p-apyr-us` (proposed) | The same change for the p.apyr.us production distribution. Not deployed (PPY-79e668) |
| `../../docs/hosting/p-apyr-us-edge.yaml` | `papyrus-edge-p-apyr-us` (proposed) | The full intended p.apyr.us edge: the stack's own production and staging distributions, plus the two live distributions that sit outside the stack today (`E17ZRAI87DN065` marketing, `E2EM0JLBC2W9WW` reader) and the `papyrus-reader-edge` function. The reader function only redirects `/newsroom` to the CMS host and forwards the host header; the legacy `/information` redirect function is gone and the marketing default behavior uses the stack's forward-host function for the apex redirect. Not deployed |
| `s3-projection-cms.yaml` | `papyrus-edge-<site>` (reference) | An S3 projection bucket (OAC) on the default behavior and the site's CMS Amplify app on `/newsroom*`, `/_next/*`, `/api/*`, `/cli/*`, `/.well-known/papyrus-cli.json`, and the MCP OAuth routes `/.well-known/oauth-*` and `/mcp/*` (docs/mcp-oauth.md), on one host. The shape of the Shipped, Distinctive Mark, DataParade and Threat Intelligence edges. Carries the 404 handling described below |
| `shipped-console.yaml` | `papyrus-edge-shipped-console` | The Shipped newsroom console host: own ACM certificate, one CloudFront distribution to the CMS Amplify app, alias records. Not deployed |
| `anth-us.yaml` | `papyrus-edge-anth-us` (rollback) | The retired Anth.us Amplify reader. Updating the stack with this template moves the origin back, and only works while the Amplify reader app exists |

Update a stack with a change set, never in place, and read the change set before executing it.

## Cost tags

Every costed resource (each distribution) carries the Prospectus cost tags (Prospectus `docs/COST_ACCOUNTING.md`): `anthus:account` = `owner`, `anthus:app` = `papyrus`, `anthus:deployment` = the site ID and `anthus:cost-key` = `owner/papyrus/<site>`. Prospectus charges whichever Account holds the `papyrus-<site>` entitlement. The site ID is the `CostDeployment` parameter, defaulting to the site in the Pilobol.us, p.apyr.us and Shipped templates; `s3-projection-cms.yaml` and the Threat Intelligence templates have no default, so pass `ParameterKey=CostDeployment,ParameterValue=<site>`. Adding the tags updates the distributions in place. `scripts/test-cost-tags.ts` fails CI on an untagged costed resource. The Anth.us templates are left unchanged.

## Refreshing a template from the live stack

When a stack has been changed outside git, refresh the file from the deployed template (read-only; the template parameters, such as certificate and bucket values, are never written into the file):

```bash
AWS_PROFILE=papyrus-production aws cloudformation get-template --stack-name papyrus-edge-threat-intelligence --template-stage Original --query TemplateBody --output text > infra/edge/threat-intelligence.yaml
AWS_PROFILE=papyrus-production aws cloudformation validate-template --template-body file://infra/edge/threat-intelligence.yaml
```

## The 404 page and the CMS behaviors

CloudFront `CustomErrorResponses` are distribution-wide: they cannot be scoped to one cache behavior. A distribution that maps 403 and 404 to `/404.html` (the S3 projection answers a missing key with 403) therefore also replaces every 403 and 404 that the CMS origin sends on `/api/*`, `/newsroom*` and `/_next/*` with the site's 404 page. The visible damage: a same-origin rejection from `/api/newsletter/subscribe` (403 JSON) showed the 404 page, and `/api/reader/*` and `/api/auth/prospectus/*` had the same exposure.

A distribution with CMS behaviors must have **no** `CustomErrorResponses`. `s3-projection-cms.yaml` serves the 404 page from the default behavior instead, with a Lambda@Edge `origin-response` function associated with the default behavior only:

- The function runs when the S3 origin answers 403 or 404 (an origin response that CloudFront has not cached). Any other status passes through untouched.
- It fetches `/404.html` from the distribution's own domain and rewrites the S3 response in place: status 404, that body, `Content-Type: text/html`. It keeps the other response headers, because CloudFront answers 502 (`LambdaValidationError`) when a function drops a read-only header such as `Transfer-Encoding`, which a freshly built response does. If that fetch fails, or `/404.html` itself is missing, it returns a plain `Not found` with status 404, so a miss never loops.
- CloudFront caches the generated 404 under the default error-caching TTL (10 seconds) for that URL, as the error responses did. The page is fetched through the distribution, so it passes through the default behavior's viewer-response function, if the stack has one, like any other page.
- The CMS behaviors have no origin-response function, so their statuses and bodies reach the client as the origin sent them.

Why Lambda@Edge, not a CloudFront Function: a CloudFront Function cannot read or fetch the response body, and the styled 404 page is an object in the bucket. The function is cheap: it runs only on a cache miss that S3 answers with 403 or 404.

Changing the function code needs a new immutable version: edit the `Description` of `NotFoundPageVersion` along with the code. The version resources are `Retain`, because Lambda cannot delete a replicated version for some hours after it is detached. Apply to an existing stack with a change set: the diff must show the removal of `CustomErrorResponses` and the addition of the role, function, version and the default behavior's `LambdaFunctionAssociations`, and nothing else.

A pure S3 distribution without CMS behaviors (`anth-us-s3.yaml`, `pilobol-us.yaml`, the distribution the site backend creates) has nothing to mask, and keeps its error responses.

## The console on its own host

A site can serve its newsroom console from a separate host (`newsroom.<site host>`). That host gets its own small distribution: one default behavior to the site's CMS Amplify app, uncached, all methods, the `x-forwarded-host` viewer-request function, no S3 origin and no `CustomErrorResponses`. The stack creates its own ACM certificate (DNS validation in the Route 53 zone) and the alias records, so no Amplify domain association is needed, which matters where `create-domain-association` is throttled. The Shipped template is `shipped-console.yaml` here (stack `papyrus-edge-shipped-console`; parameters `HostedZoneId`, `CmsAppId`, `ConsoleHost`). The site's app-shell `site.json` names the host as `cms.consoleOrigin`.

## New sites

A new Markus site does not need one of these. Set `backend.publication.distribution` in `papyrus.config.ts` and the site backend creates the distribution:

```ts
publication: {
  kind: "s3-projection",
  distribution: { create: true, aliases: ["example.org"], acm: { hostedZoneId: "Z...", hostedZoneName: "example.org" } },
}
```

- `acm` creates a DNS-validated certificate in us-east-1 and writes the validation CNAME records itself. That works only when the hosted zone is in the same AWS account as the backend.
- When the zone lives in another account, create the certificate by hand in us-east-1 (ACM, DNS validation), add the CNAME records ACM shows (`_<token>.<name>` pointing at `_<token>.acm-validations.aws.`) in the account that owns the zone, wait for the status `Issued`, and pass `certificateArn` instead of `acm`.
- After the first deploy, add an alias record (A and AAAA, alias to the distribution's `*.cloudfront.net` name) for each alias name in the zone. Papyrus never writes DNS records outside the account it deploys to.
- Without `aliases` the distribution answers on its `*.cloudfront.net` name, which is enough for a first look.

## Proposed change sets (unexecuted, need approval)

Reader page caching needs Papyrus `1.0.0-next.52` or later on the site (origin sends `s-maxage=60, stale-while-revalidate=60` on prebuilt reader pages). Create, read, then execute (account 712236451410, `AWS_PROFILE=papyrus-production`):

```bash
aws cloudformation create-change-set --stack-name papyrus-edge-threat-intelligence --change-set-name reader-cache --template-body file://infra/edge/threat-intelligence-reader-cache.yaml --parameters ParameterKey=CertificateArn,UsePreviousValue=true --capabilities CAPABILITY_IAM --region us-east-1
aws cloudformation describe-change-set --stack-name papyrus-edge-threat-intelligence --change-set-name reader-cache --region us-east-1

aws cloudformation create-change-set --stack-name papyrus-edge-p-apyr-us --change-set-name reader-cache --template-body file://infra/edge/p-apyr-us-reader-cache.yaml --parameters ParameterKey=CertificateArn,UsePreviousValue=true ParameterKey=AmplifyAppId,UsePreviousValue=true ParameterKey=ProductionHost,UsePreviousValue=true ParameterKey=StagingHost,UsePreviousValue=true ParameterKey=ApexHost,UsePreviousValue=true --capabilities CAPABILITY_IAM --region us-east-1
aws cloudformation describe-change-set --stack-name papyrus-edge-p-apyr-us --change-set-name reader-cache --region us-east-1
```

Expected change set: one added `AWS::CloudFront::CachePolicy`, and a modify of the main (production) distribution only. Roll back by updating the stack with `threat-intelligence.yaml` or the previously deployed p.apyr.us template. Media: `threat-intelligence-media.yaml` follows `docs/video-loading.md`; it ships after the Papyrus backend deploy that adds the CloudFront statement to the media bucket policy.

## p.apyr.us edge: adopting the two live distributions

`docs/hosting/p-apyr-us-edge.yaml` expects an IMPORT change set first, because `E17ZRAI87DN065`, `E2EM0JLBC2W9WW` and `papyrus-reader-edge` already exist. The import carries the live (legacy) definitions; the update that follows moves them to the template's definitions. Both steps are read-before-execute, in account 712236451410:

1. Import: resources `MarketingDistribution` (`E17ZRAI87DN065`), `ReaderDistribution` (`E2EM0JLBC2W9WW`) and `ReaderEdgeFunction` (`papyrus-reader-edge`). An import change set can contain no other change, so the template given to it holds these three resources exactly as live (legacy function code, legacy function association on the marketing distribution).
2. Update with `docs/hosting/p-apyr-us-edge.yaml`: replaces the reader function code, swaps the marketing distribution's `papyrus-legacy-reader-redirect` association for `ForwardHostFunction`, and leaves everything else unchanged. Afterwards delete the `papyrus-legacy-reader-redirect` function, which nothing references.

Expected diff in step 2: `ReaderEdgeFunction` code, one `FunctionAssociations` entry on `MarketingDistribution`'s default behavior. Nothing is replaced.

The p.apyr.us site runs this adoption from its own Amplify build with `papyrus-infra deploy-edge`. A template parameter the live stack does not have yet takes its template default, so adding a parameter never blocks the change set.

## Consent region function (reference, not deployed)

`consent-region-function.js` is a CloudFront Function (runtime `cloudfront-js-2.0`, viewer-request) that answers the consent address (`/_papyrus/consent`) from the edge with `{"country":"DE","notice":true}` and `cache-control: private, no-store`. With no usable `cloudfront-viewer-country` header it answers `{"country":"","notice":true}`. It is not associated with any distribution and no template here references it. The design, the fail-closed rules and the open questions are in [region-aware consent](../../docs/region-aware-consent.md).

The country list inside it is generated, never hand-edited: `PYTHONPATH=src python infra/edge/generate_consent_region_function.py --write` (add `--settings web/projection.json` for a site's own overrides). A CloudFormation template would inline the file with `Fn::Sub` or `Fn::Join` into `AWS::CloudFront::Function.FunctionCode`. Test: `node --test scripts/test-consent-region-function.mjs`.

## The Anth.us edge uses the standard function (Ryan, 2026-12-14)

Ryan, 2026-12-14: "The Anth.us site should use the standard Papyrus edge function." The viewer-request function of `papyrus-edge-anth-us` is `amplify/publication/redirect-and-index.js`, the one every site-backend distribution runs, with the site's data (pattern rules from `redirects.patterns`, Markdown negotiation, directory twins from `urls.style`, the id route from `urls.storyAddress`) spliced in by `papyrus-infra compile-edge-function --static-dir web`. The deployable template is the Anth.us site repository's `infra/edge/anth-us-s3.template.yaml`, rendered by its `bin/render_edge_template.py`; `anth-us-s3.yaml` in this folder is an older reference copy with its own inline function, which has no id route. Do not deploy it and do not hand-copy the function into it: a second copy is how the id route went missing (anth.us answered 404 on every `/<base>/<id>/<slug>/` after the id switch until the stack was updated from the rendered template).

The viewer-response function is the standard one too (Ryan, 2026-12-14, asked whether to switch it: "Yes."): `amplify/publication/markdown-content-type.js`, rendered into the template from the pinned package by the site repository's `bin/render_edge_template.py`, with a test that holds the rendered template to that source. The previous host's header overrides (charset stripped, `application/xml` served as `text/xml`, fixed `cache-control`) are gone, because the projection stores the content type and cache-control on every object (HTML `text/html; charset=utf-8` and `s-maxage=3600`, sitemaps and feeds `application/xml`, images `max-age=31536000, immutable`). The one visible change is that HTML is cached at the edge for the stored 3600 seconds instead of the overridden 60; a publish purges the page.
