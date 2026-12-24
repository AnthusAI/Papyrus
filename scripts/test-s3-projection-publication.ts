import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import vm from "node:vm";
import { App, Stack } from "aws-cdk-lib";
import * as lambda from "aws-cdk-lib/aws-lambda";
import { Annotations, Match, Template } from "aws-cdk-lib/assertions";
import { addProjectionRetries, addS3ProjectionPublication, missingEdgeDistributionWarning, type S3ProjectionPublicationProps, type S3ProjectionPublicOrigin } from "../amplify/publication/s3-projection";
import { readSiteProductionUrl } from "../amplify/publication/site-urls";
import { mcpToolsOutput } from "../amplify/mcp-tools/resource";
import {
  contentActionsPublicationWiring,
  planS3ProjectionBackend,
  s3ProjectionEnvironment,
  s3ProjectionPolicyStatements,
} from "../amplify/publication/s3-projection-settings";
import { validatePublicationConfig } from "../amplify/site-backend-config";
import { DEFAULT_MARKUS_PUBLICATION, resolveSitePublication } from "../amplify/publication/default-publication";
import { DEPLOY_RENDER_HANDLER_SOURCE, addReprojectOnDeploy, reprojectDeployToken } from "../amplify/publication/reproject-on-deploy";
import { bundleCodeFingerprint } from "../amplify/functions/shared/python-bundle";
import { CONTENT_ACTIONS_RENDER_INPUTS, renderCodeHash, renderCodeHashDocument, renderCodeHashPath } from "../amplify/functions/shared/render-code-hash.mjs";
import { renderFingerprint, type RenderFingerprintInputs } from "../amplify/publication/render-fingerprint";
import { copySiteFiles, siteFilesContentHash } from "../amplify/functions/shared/python-bundle";

const edgeArn = "arn:aws:cloudfront::123456789012:distribution/E3UMOOJRMY7FK7";
const certificateArn = "arn:aws:acm:us-east-1:123456789012:certificate/abc-123";

function problemsOf(publication: unknown): string {
  return validatePublicationConfig(publication).join("|");
}

assert.deepEqual(validatePublicationConfig({ kind: "s3-projection" }), []);
assert.deepEqual(
  validatePublicationConfig({
    kind: "s3-projection",
    projector: "web/projector.py",
    staticDir: "web/static",
    edgeDistributionArn: edgeArn,
  }),
  [],
);
assert.match(problemsOf({ kind: "amplify-reader" }), /kind must be "s3-projection"/);
assert.match(problemsOf({ kind: "s3-projection", edgeDistributionArn: "arn:aws:s3:::bucket" }), /CloudFront distribution ARN/);
assert.match(problemsOf({ kind: "s3-projection", edgeDistributionArn: edgeArn, distribution: { create: true } }), /mutually exclusive/);
assert.deepEqual(validatePublicationConfig({ kind: "s3-projection", edgeDistributionArn: edgeArn, distribution: { create: false } }), []);
assert.match(problemsOf({ kind: "s3-projection", distribution: { create: true, aliases: ["a.example.org"] } }), /certificateArn or acm/);
assert.deepEqual(
  validatePublicationConfig({ kind: "s3-projection", distribution: { create: true, aliases: ["a.example.org"], certificateArn } }),
  [],
);
assert.deepEqual(validatePublicationConfig({ kind: "s3-projection", cache: { htmlSMaxAgeSeconds: 120, invalidation: "targeted" } }), []);
assert.deepEqual(validatePublicationConfig({ kind: "s3-projection", cache: { invalidation: "off" } }), []);
for (const htmlSMaxAgeSeconds of [-1, 1.5, 86401]) {
  assert.match(problemsOf({ kind: "s3-projection", cache: { htmlSMaxAgeSeconds } }), /htmlSMaxAgeSeconds/, String(htmlSMaxAgeSeconds));
}
assert.deepEqual(validatePublicationConfig({ kind: "s3-projection", cache: { livePrefixes: ["conversations/", "tools/conversations/"], liveSMaxAgeSeconds: 5 } }), []);
assert.deepEqual(validatePublicationConfig({ kind: "s3-projection", cache: { livePrefixes: ["conversations/"] } }), []);
for (const livePrefixes of [[], ["conversations"], ["/conversations/"], ["a/../b/"], ["a,b/"], [""], ["/"], [7]]) {
  assert.match(problemsOf({ kind: "s3-projection", cache: { livePrefixes: livePrefixes as string[] } }), /livePrefixes/, JSON.stringify(livePrefixes));
}
for (const liveSMaxAgeSeconds of [-1, 1.5, 61]) {
  assert.match(problemsOf({ kind: "s3-projection", cache: { livePrefixes: ["conversations/"], liveSMaxAgeSeconds } }), /liveSMaxAgeSeconds/, String(liveSMaxAgeSeconds));
}
assert.match(problemsOf({ kind: "s3-projection", cache: { liveSMaxAgeSeconds: 5 } }), /needs publication.cache.livePrefixes/);
assert.match(problemsOf({ kind: "s3-projection", cache: { invalidation: "wildcard" } }), /invalidation must be/);
for (const projector of ["../x.py", "/abs/x.py", "web/projector.js", "web/../../x.py", ""]) {
  assert.match(problemsOf({ kind: "s3-projection", projector }), /projector/, projector);
}
for (const staticDir of ["../static", "/abs/static", "a/../../static"]) {
  assert.match(problemsOf({ kind: "s3-projection", staticDir }), /staticDir/, staticDir);
}

const settingsInput = {
  bucketName: "site-bucket",
  bucketArn: "arn:aws:s3:::site-bucket",
  deadLetterQueueUrl: "https://sqs.us-east-1.amazonaws.com/123456789012/dlq",
  deadLetterQueueArn: "arn:aws:sqs:us-east-1:123456789012:dlq",
};
assert.deepEqual(s3ProjectionEnvironment(settingsInput), {
  PAPYRUS_PUBLICATION_KIND: "s3-projection",
  PAPYRUS_SITE_BUCKET: "site-bucket",
  PAPYRUS_PROJECTION_DLQ_URL: settingsInput.deadLetterQueueUrl,
});
const cachedEnvironment = s3ProjectionEnvironment({
  ...settingsInput,
  distributionArn: edgeArn,
  cache: { htmlSMaxAgeSeconds: 120, invalidation: "off" },
});
assert.equal(cachedEnvironment.PAPYRUS_HTML_S_MAXAGE_SECONDS, "120");
assert.equal(cachedEnvironment.PAPYRUS_EDGE_INVALIDATION, "off");
const liveEnvironment = s3ProjectionEnvironment({ ...settingsInput, cache: { livePrefixes: ["conversations/", "tools/conversations/"], liveSMaxAgeSeconds: 3 } });
// The list travels in the content-actions bundle (papyrus_settings.json), not the environment (amplify/lambda-environment-budget.ts).
assert.equal(liveEnvironment.PAPYRUS_HTML_LIVE_PREFIXES, undefined, "live prefixes are never an environment variable");
assert.equal(liveEnvironment.PAPYRUS_HTML_LIVE_S_MAXAGE_SECONDS, "3");
assert.equal(s3ProjectionEnvironment({ ...settingsInput, cache: { livePrefixes: ["conversations/"] } }).PAPYRUS_HTML_LIVE_S_MAXAGE_SECONDS, undefined, "the Python side owns the default");
// "off" stops a Save purging, but an editor's explicit page refresh (PPY-105508) still needs the permission.
assert.equal(
  s3ProjectionPolicyStatements({ ...settingsInput, bucketName: "b", distributionArn: edgeArn, cache: { invalidation: "off" } }).some((statement) =>
    statement.actions.includes("cloudfront:CreateInvalidation")),
  true,
);
assert.equal(s3ProjectionEnvironment({ ...settingsInput, distributionArn: edgeArn }).PAPYRUS_EDGE_INVALIDATION, undefined);
// "targeted" is the default (PPY-2745c1) and sets nothing; "all" is the explicit, billable legacy mode; the per-call cap travels either way.
const targetedEnvironment = s3ProjectionEnvironment({ ...settingsInput, distributionArn: edgeArn, cache: { invalidation: "targeted", maxInvalidationPaths: 12 } });
assert.equal(targetedEnvironment.PAPYRUS_EDGE_INVALIDATION, undefined);
assert.equal(s3ProjectionEnvironment({ ...settingsInput, distributionArn: edgeArn, cache: { invalidation: "all" } }).PAPYRUS_EDGE_INVALIDATION, "all");
assert.equal(targetedEnvironment.PAPYRUS_INVALIDATION_MAX_PATHS, "12");
assert.deepEqual(
  s3ProjectionEnvironment({
    ...settingsInput,
    distributionArn: edgeArn,
    projector: "web/projector.py",
    staticDir: "web/static",
  }),
  {
    PAPYRUS_PUBLICATION_KIND: "s3-projection",
    PAPYRUS_SITE_BUCKET: "site-bucket",
    PAPYRUS_EDGE_DISTRIBUTION_ID: "E3UMOOJRMY7FK7",
      PAPYRUS_PROJECTION_DLQ_URL: settingsInput.deadLetterQueueUrl,
    PAPYRUS_SITE_PROJECTOR: "site_projector",
    PAPYRUS_SITE_STATIC_DIR: "/var/task/site_static",
  },
);
assert.equal(
  s3ProjectionEnvironment({ ...settingsInput, distributionId: "EABC", distributionArn: edgeArn, publicHostName: "news.example.org" })
    .PAPYRUS_SITE_PUBLIC_URL,
  "https://news.example.org",
);

const statementsWithoutDistribution = s3ProjectionPolicyStatements(settingsInput);
assert.equal(statementsWithoutDistribution.some((statement) => statement.actions.includes("cloudfront:CreateInvalidation")), false);
const statementsWithDistribution = s3ProjectionPolicyStatements({ ...settingsInput, distributionArn: edgeArn });
assert.deepEqual(statementsWithDistribution, [
  { actions: ["s3:PutObject", "s3:DeleteObject", "s3:GetObject"], resources: ["arn:aws:s3:::site-bucket/*"] },
  { actions: ["s3:ListBucket"], resources: ["arn:aws:s3:::site-bucket"] },
  { actions: ["cloudfront:CreateInvalidation", "cloudfront:GetInvalidation"], resources: [edgeArn] },
  { actions: ["sqs:SendMessage"], resources: [settingsInput.deadLetterQueueArn] },
]);

assert.deepEqual(planS3ProjectionBackend(undefined), { enabled: false, siteFiles: [], contentActionsMemorySize: undefined });
assert.deepEqual(contentActionsPublicationWiring(undefined), { environment: {}, policyStatements: [] });
assert.deepEqual(planS3ProjectionBackend({ projector: "web/projector.py", staticDir: "web/static" }), {
  enabled: true,
  siteFiles: [
    { from: "web/projector.py", to: "site_projector.py" },
    { from: "web/static", to: "site_static" },
  ],
  contentActionsMemorySize: 2048,
});
assert.deepEqual(planS3ProjectionBackend({}).siteFiles, []);

const siteRoot = fs.mkdtempSync(path.join(os.tmpdir(), "papyrus-site-files-"));
const originalCwd = process.cwd();
try {
  fs.mkdirSync(path.join(siteRoot, "web/static/css"), { recursive: true });
  fs.mkdirSync(path.join(siteRoot, "web/static/__pycache__"), { recursive: true });
  fs.writeFileSync(path.join(siteRoot, "web/projector.py"), "PROJECTOR = 1\n");
  fs.writeFileSync(path.join(siteRoot, "web/static/css/site.css"), "body{}\n");
  fs.writeFileSync(path.join(siteRoot, "web/static/__pycache__/x.pyc"), "bytecode");
  process.chdir(siteRoot);
  const siteFiles = planS3ProjectionBackend({ projector: "web/projector.py", staticDir: "web/static" }).siteFiles;
  const bundleDir = path.join(siteRoot, "bundle");
  fs.mkdirSync(bundleDir);
  copySiteFiles(bundleDir, siteFiles);
  assert.equal(fs.readFileSync(path.join(bundleDir, "site_projector.py"), "utf8"), "PROJECTOR = 1\n");
  assert.equal(fs.readFileSync(path.join(bundleDir, "site_static/css/site.css"), "utf8"), "body{}\n");
  assert.equal(fs.existsSync(path.join(bundleDir, "site_static/__pycache__")), false);
  const hashBefore = siteFilesContentHash(siteFiles);
  fs.writeFileSync(path.join(siteRoot, "web/projector.py"), "PROJECTOR = 2\n");
  assert.notEqual(siteFilesContentHash(siteFiles), hashBefore);
  assert.throws(() => copySiteFiles(bundleDir, [{ from: "missing.py", to: "x.py" }]), /does not exist/);
} finally {
  process.chdir(originalCwd);
  fs.rmSync(siteRoot, { recursive: true, force: true });
}

function synthesize(props: S3ProjectionPublicationProps, publicOrigin?: S3ProjectionPublicOrigin) {
  const app = new App();
  const stack = new Stack(app, "ProjectionHarness", { env: { account: "123456789012", region: "us-east-1" } });
  const publication = addS3ProjectionPublication(stack, props, undefined, publicOrigin);
  return { template: Template.fromStack(stack), publication };
}

function warningsOf(props: S3ProjectionPublicationProps, publicOrigin?: S3ProjectionPublicOrigin): string[] {
  const app = new App();
  const stack = new Stack(app, "WarningHarness", { env: { account: "123456789012", region: "us-east-1" } });
  addS3ProjectionPublication(stack, props, undefined, publicOrigin);
  return Annotations.fromStack(stack).findWarning("*", Match.anyValue()).map((annotation) => String(annotation.entry.data));
}

{
  const warningAddress = "https://machines-on-machines.anth.us";
  const missing = warningsOf({ kind: "s3-projection" }, { sharedEdgeOrigin: warningAddress });
  assert.deepEqual(missing, [missingEdgeDistributionWarning(warningAddress)], "a production address with no distribution and no ARN warns");
  assert.match(missing[0], /PAPYRUS_EDGE_DISTRIBUTION_ARN/, "and names the variable to set");
  assert.deepEqual(warningsOf({ kind: "s3-projection", edgeDistributionArn: "arn:aws:cloudfront::123456789012:distribution/E1PTZ8B9ZF9GCU" }, { sharedEdgeOrigin: warningAddress }), [], "an ARN silences it");
  assert.deepEqual(warningsOf({ kind: "s3-projection" }), [], "a site with no production address has nothing to warn about");
}

function assertSiteBucketIsPrivateAndVersioned(template: Template) {
  template.resourceCountIs("AWS::S3::Bucket", 1);
  template.hasResourceProperties("AWS::S3::Bucket", {
    VersioningConfiguration: { Status: "Enabled" },
    PublicAccessBlockConfiguration: {
      BlockPublicAcls: true,
      BlockPublicPolicy: true,
      IgnorePublicAcls: true,
      RestrictPublicBuckets: true,
    },
    BucketEncryption: {
      ServerSideEncryptionConfiguration: [{ ServerSideEncryptionByDefault: { SSEAlgorithm: "AES256" } }],
    },
    LifecycleConfiguration: {
      Rules: [Match.objectLike({ NoncurrentVersionExpiration: { NoncurrentDays: 90 }, Status: "Enabled" })],
    },
  });
  template.hasResource("AWS::S3::Bucket", { DeletionPolicy: "Retain", UpdateReplacePolicy: "Retain" });
  template.hasResourceProperties("AWS::S3::BucketPolicy", {
    PolicyDocument: {
      Statement: Match.arrayWith([
        Match.objectLike({
          Effect: "Deny",
          Action: "s3:*",
          Condition: { Bool: { "aws:SecureTransport": "false" } },
        }),
      ]),
    },
  });
  const policies = Object.values(template.findResources("AWS::S3::BucketPolicy"));
  for (const policy of policies) {
    for (const statement of policy.Properties.PolicyDocument.Statement) {
      if (statement.Effect === "Allow") {
        assert.deepEqual(statement.Principal, { Service: "cloudfront.amazonaws.com" });
        assert.deepEqual(statement.Action, "s3:GetObject");
        assert.ok(statement.Condition?.StringEquals?.["AWS:SourceArn"] ?? statement.Condition?.StringEquals?.["aws:SourceArn"]);
      }
    }
  }
}

function assertSharedParts(template: Template) {
  assertSiteBucketIsPrivateAndVersioned(template);
  // No redirect store: no KeyValueStore resource, no association, and a function source that never touches one.
  template.resourceCountIs("AWS::CloudFront::KeyValueStore", 0);
  template.hasResourceProperties("AWS::CloudFront::Function", {
    FunctionConfig: { Runtime: "cloudfront-js-2.0", KeyValueStoreAssociations: Match.absent() },
    AutoPublish: true,
    FunctionCode: Match.not(Match.stringLikeRegexp("kvs|KeyValueStore|cloudfront")),
  });
  template.hasResourceProperties("AWS::SQS::Queue", { SqsManagedSseEnabled: true, MessageRetentionPeriod: 14 * 24 * 60 * 60 });
}

function oacStatements(template: Template) {
  return Object.values(template.findResources("AWS::S3::BucketPolicy")).flatMap((policy) =>
    policy.Properties.PolicyDocument.Statement.filter((statement: { Effect: string }) => statement.Effect === "Allow"),
  );
}

{
  const { template, publication } = synthesize({ kind: "s3-projection", edgeDistributionArn: edgeArn, projector: "web/projector.py" });
  assertSharedParts(template);
  template.resourceCountIs("AWS::CloudFront::Distribution", 0);
  template.resourceCountIs("AWS::CloudFront::Function", 1);   // the redirect function only: the edge stack's own template carries the Markdown content-type function
  assert.equal(publication.markdownContentTypeFunction, undefined);
  const allowed = oacStatements(template);
  assert.equal(allowed.length, 1);
  assert.deepEqual(allowed[0].Condition, { StringEquals: { "aws:SourceArn": edgeArn } });
  assert.equal(publication.distribution, undefined);
  assert.equal(publication.environment.PAPYRUS_EDGE_DISTRIBUTION_ID, "E3UMOOJRMY7FK7");
  assert.equal(publication.environment.PAPYRUS_SITE_PUBLIC_URL, undefined);
  assert.equal(publication.environment.PAPYRUS_SITE_PROJECTOR, "site_projector");
  assert.equal(publication.environment.PAPYRUS_SITE_STATIC_DIR, undefined);
  const stack = Stack.of(publication.bucket);
  const rendered = JSON.stringify(publication.policyStatements.map((statement) => stack.resolve(statement.toStatementJson())));
  assert.ok(rendered.includes("cloudfront:CreateInvalidation"));
  assert.ok(rendered.includes(edgeArn));
  assert.ok(!rendered.includes("keyvaluestore"));
  assert.ok(rendered.includes("sqs:SendMessage"));
  assert.equal(publication.policyStatements.length, 4);
  template.resourceCountIs("AWS::CloudWatch::Alarm", 1);
  template.hasResourceProperties("AWS::CloudWatch::Alarm", {
    Namespace: "Papyrus/Edge",
    MetricName: "InvalidatedPaths",
    Dimensions: [{ Name: "DistributionId", Value: "E3UMOOJRMY7FK7" }],
    Statistic: "Sum",
    Period: 604800,
    EvaluationPeriods: 1,
    Threshold: 230,
    TreatMissingData: "notBreaching",
  });
}

// A site behind the shared edge has no distribution here to name its host: the origin the site declares (`site.productionUrl`) is its public address (PPY-47f808).
{
  const { publication } = synthesize({ kind: "s3-projection", edgeDistributionArn: edgeArn }, { sharedEdgeOrigin: "https://machines-on-machines.anth.us" });
  assert.equal(publication.environment.PAPYRUS_SITE_PUBLIC_URL, "https://machines-on-machines.anth.us", "the content-actions function gets the declared origin");
  assert.equal(publication.environment.PAPYRUS_EDGE_DISTRIBUTION_ID, "E3UMOOJRMY7FK7");
  const wiring = contentActionsPublicationWiring(publication);
  assert.equal(wiring.environment.PAPYRUS_SITE_PUBLIC_URL, "https://machines-on-machines.anth.us", "the wiring hands it to the function");
  // The MCP app's draft preview may load from that origin (site-backend.ts builds previewDomains from this variable).
  const previewDomains = [publication.environment.PAPYRUS_SITE_PUBLIC_URL];
  assert.deepEqual(mcpToolsOutput({ functionArn: "arn" }, {}, undefined, previewDomains).previewDomains, ["https://machines-on-machines.anth.us"]);
  // No declared origin: nothing is set, as before.
  assert.equal(synthesize({ kind: "s3-projection", edgeDistributionArn: edgeArn }, {}).publication.environment.PAPYRUS_SITE_PUBLIC_URL, undefined);
  // A site with no edge distribution at all ignores the origin: the variable names an address only where the backend knows the edge.
  assert.equal(synthesize({ kind: "s3-projection" }, { sharedEdgeOrigin: "https://example.org" }).publication.environment.PAPYRUS_SITE_PUBLIC_URL, undefined);
  // A distribution of its own still names the host (first alias), not the declared origin.
  assert.equal(
    synthesize({ kind: "s3-projection", distribution: { create: true, aliases: ["news.example.org"], certificateArn } }, { sharedEdgeOrigin: "https://example.org" }).publication.environment.PAPYRUS_SITE_PUBLIC_URL,
    "https://news.example.org",
  );
  // An origin that is not a plain https origin is refused, never repaired.
  for (const wrong of ["http://example.org", "https://example.org/path", "example.org", "https://"]) {
    assert.throws(() => synthesize({ kind: "s3-projection", edgeDistributionArn: edgeArn }, { sharedEdgeOrigin: wrong }), /must be an https origin/, wrong);
  }
}

// The origin comes from the site's web/projection.json (`site.productionUrl`), without a trailing slash.
{
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "production-url-"));
  try {
    assert.equal(readSiteProductionUrl(undefined, root), undefined, "no static directory");
    assert.equal(readSiteProductionUrl("web", root), undefined, "no projection.json");
    fs.mkdirSync(path.join(root, "web"));
    fs.writeFileSync(path.join(root, "web", "projection.json"), JSON.stringify({ site: { name: "X" } }));
    assert.equal(readSiteProductionUrl("web", root), undefined, "no productionUrl");
    fs.writeFileSync(path.join(root, "web", "projection.json"), JSON.stringify({ site: { productionUrl: "https://machines-on-machines.anth.us/" } }));
    assert.equal(readSiteProductionUrl("web", root), "https://machines-on-machines.anth.us");
    fs.writeFileSync(path.join(root, "web", "projection.json"), JSON.stringify({ site: { productionUrl: 7 } }));
    assert.throws(() => readSiteProductionUrl("web", root), /must be a string/);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}
// The backend passes it to the publication.
assert.match(fs.readFileSync(path.join(path.dirname(new URL(import.meta.url).pathname), "../amplify/site-backend.ts"), "utf8"), /sharedEdgeOrigin: readSiteProductionUrl\(publication\.staticDir\)/);

{
  const { template, publication } = synthesize({ kind: "s3-projection", edgeDistributionArn: edgeArn, cache: { invalidation: "off", htmlSMaxAgeSeconds: 60 } });
  template.resourceCountIs("AWS::CloudWatch::Alarm", 1);
  assert.equal(publication.environment.PAPYRUS_EDGE_INVALIDATION, "off");
  assert.equal(publication.environment.PAPYRUS_HTML_S_MAXAGE_SECONDS, "60");
  const stack = Stack.of(publication.bucket);
  const rendered = JSON.stringify(publication.policyStatements.map((statement) => stack.resolve(statement.toStatementJson())));
  assert.ok(rendered.includes("cloudfront:CreateInvalidation"));   // explicit page refreshes (PPY-105508)
}

{
  const { template, publication } = synthesize({ kind: "s3-projection", distribution: { create: true }, staticDir: "web/static" });
  assertSharedParts(template);
  template.resourceCountIs("AWS::CloudFront::OriginAccessControl", 1);
  template.resourceCountIs("AWS::CloudFront::Distribution", 1);
  template.hasResourceProperties("AWS::CloudFront::Distribution", {
    DistributionConfig: Match.objectLike({
      DefaultRootObject: "index.html",
      HttpVersion: "http2and3",
      Enabled: true,
      DefaultCacheBehavior: Match.objectLike({
        ViewerProtocolPolicy: "redirect-to-https",
        Compress: true,
        FunctionAssociations: [Match.objectLike({ EventType: "viewer-request" }), Match.objectLike({ EventType: "viewer-response" })],
      }),
      CustomErrorResponses: Match.arrayWith([
        Match.objectLike({ ErrorCode: 404, ResponseCode: 404, ResponsePagePath: "/404.html" }),
      ]),
      Origins: [Match.objectLike({ OriginAccessControlId: Match.anyValue(), S3OriginConfig: { OriginAccessIdentity: "" } })],
    }),
  });
  // PPY-40f96a: a browser is shown a Markdown twin as text/plain by a viewer-response function; it adds no Content-Disposition.
  template.resourceCountIs("AWS::CloudFront::Function", 2);
  template.hasResourceProperties("AWS::CloudFront::Function", {
    AutoPublish: true,
    FunctionCode: Match.stringLikeRegexp("text/plain; charset=utf-8"),
  });
  assert.ok(!JSON.stringify(template.toJSON()).toLowerCase().includes("content-disposition"));
  assert.ok(publication.markdownContentTypeFunction !== undefined);
  const distributionConfig = Object.values(template.findResources("AWS::CloudFront::Distribution"))[0].Properties.DistributionConfig;
  assert.equal(distributionConfig.Logging, undefined);
  assert.equal(distributionConfig.Aliases, undefined);
  const allowed = oacStatements(template);
  assert.equal(allowed.length, 1);
  assert.ok(allowed[0].Condition.StringEquals["AWS:SourceArn"]["Fn::Join"] || allowed[0].Condition.StringEquals["AWS:SourceArn"]["Fn::Sub"]);
  assert.ok(JSON.stringify(allowed[0].Condition).includes("SiteDistribution"));
  assert.ok(publication.distribution !== undefined);
  assert.ok(publication.environment.PAPYRUS_EDGE_DISTRIBUTION_ID !== undefined);
  assert.ok(publication.environment.PAPYRUS_SITE_PUBLIC_URL.startsWith("https://"));
  assert.equal(publication.environment.PAPYRUS_SITE_STATIC_DIR, "/var/task/site_static");
  assert.equal(publication.environment.PAPYRUS_SITE_PROJECTOR, undefined);
  const stack = Stack.of(publication.bucket);
  const invalidation = publication.policyStatements
    .map((statement) => stack.resolve(statement.toStatementJson()))
    .find((statement) => JSON.stringify(statement).includes("CreateInvalidation"));
  assert.ok(JSON.stringify(invalidation).includes("SiteDistribution"));
}

{
  const { template, publication } = synthesize({
    kind: "s3-projection",
    distribution: { create: true, aliases: ["news.example.org", "www.example.org"], certificateArn },
  });
  assertSharedParts(template);
  template.hasResourceProperties("AWS::CloudFront::Distribution", {
    DistributionConfig: Match.objectLike({
      Aliases: ["news.example.org", "www.example.org"],
      ViewerCertificate: Match.objectLike({ AcmCertificateArn: certificateArn }),
    }),
  });
  assert.equal(publication.environment.PAPYRUS_SITE_PUBLIC_URL, "https://news.example.org");
}

{
  const { template, publication } = synthesize({
    kind: "s3-projection",
    distribution: {
      create: true,
      aliases: ["news.example.org"],
      acm: { hostedZoneId: "Z123456789", hostedZoneName: "example.org" },
    },
  });
  assertSharedParts(template);
  template.resourceCountIs("AWS::CloudFormation::CustomResource", 1);
  template.hasResourceProperties("AWS::CloudFormation::CustomResource", {
    DomainName: "news.example.org",
    Region: "us-east-1",
    HostedZoneId: "Z123456789",
  });
  template.hasResourceProperties("AWS::CloudFront::Distribution", {
    DistributionConfig: Match.objectLike({ Aliases: ["news.example.org"], ViewerCertificate: Match.objectLike({ AcmCertificateArn: Match.anyValue() }) }),
  });
  assert.equal(publication.environment.PAPYRUS_SITE_PUBLIC_URL, "https://news.example.org");
}

{
  const { template } = synthesize({
    kind: "s3-projection",
    distribution: {
      create: true,
      aliases: ["example.org", "www.example.org"],
      acm: { hostedZoneId: "Z123456789", hostedZoneName: "example.org" },
      dnsRecords: true,
      wwwRedirect: true,
    },
  });
  template.resourceCountIs("AWS::Route53::RecordSet", 4);
  template.hasResourceProperties("AWS::Route53::RecordSet", { Name: "www.example.org.", Type: "AAAA", HostedZoneId: "Z123456789" });
  template.hasResourceProperties("AWS::Route53::RecordSet", { Name: "example.org.", Type: "A", AliasTarget: Match.objectLike({ DNSName: Match.anyValue() }) });
}

{
  const { template } = synthesize({ kind: "s3-projection", distribution: { create: true, aliases: ["example.org"], acm: { hostedZoneId: "Z123456789", hostedZoneName: "example.org" } } });
  template.resourceCountIs("AWS::Route53::RecordSet", 0);
}

{
  // A distribution that is the origin behind a host site's CDN names the host's origin, not its own alias.
  const { template, publication } = synthesize({
    kind: "s3-projection",
    distribution: { create: true, aliases: ["articles.example.org"], acm: { hostedZoneId: "Z123456789", hostedZoneName: "example.org" }, publicOrigin: "https://example.org" },
  });
  template.hasResourceProperties("AWS::CloudFront::Distribution", { DistributionConfig: Match.objectLike({ Aliases: ["articles.example.org"] }) });
  assert.equal(publication.environment.PAPYRUS_SITE_PUBLIC_URL, "https://example.org");
}
assert.match(problemsOf({ kind: "s3-projection", distribution: { create: true, aliases: ["a.example.org"], certificateArn, publicOrigin: "https://example.org/articles" } }), /publicOrigin must be an https origin/);
assert.match(problemsOf({ kind: "s3-projection", distribution: { create: true, aliases: ["a.example.org"], certificateArn, publicOrigin: "http://example.org" } }), /publicOrigin must be an https origin/);
assert.match(problemsOf({ kind: "s3-projection", distribution: { create: false, publicOrigin: "https://example.org" } }), /publicOrigin requires distribution.create/);
assert.equal(problemsOf({ kind: "s3-projection", distribution: { create: true, aliases: ["a.example.org"], certificateArn, publicOrigin: "https://example.org" } }), "");

assert.match(problemsOf({ kind: "s3-projection", distribution: { create: true, dnsRecords: true } }), /dnsRecords requires acm/);
assert.match(
  problemsOf({ kind: "s3-projection", distribution: { create: true, aliases: ["example.org"], certificateArn, wwwRedirect: true } }),
  /wwwRedirect requires aliases/,
);

{
  const { template } = synthesize({ kind: "s3-projection", edgeDistributionArn: edgeArn, retainBucketOnDelete: false });
  template.hasResource("AWS::S3::Bucket", { DeletionPolicy: "Delete", UpdateReplacePolicy: "Delete" });
  template.hasResourceProperties("Custom::S3AutoDeleteObjects", Match.anyValue());
}

{
  const { template } = synthesize({ kind: "s3-projection" });
  assertSiteBucketIsPrivateAndVersioned(template);
  assert.equal(oacStatements(template).length, 0);
}

assert.throws(() => synthesize({ kind: "s3-projection", edgeDistributionArn: edgeArn, distribution: { create: true } }), /mutually exclusive/);

{
  const app = new App();
  const publicationStack = new Stack(app, "ProjectionQueueStack", { env: { account: "123456789012", region: "us-east-1" } });
  const functionStack = new Stack(app, "ContentActionsStack", { env: { account: "123456789012", region: "us-east-1" } });
  const publication = addS3ProjectionPublication(publicationStack, { kind: "s3-projection" });
  const contentActions = new lambda.Function(functionStack, "ContentActions", {
    runtime: lambda.Runtime.PYTHON_3_12,
    handler: "handler.handler",
    code: lambda.Code.fromInline("def handler(event, context):\n    return {}\n"),
  });
  addProjectionRetries(contentActions, publication.deadLetterQueue);
  const template = Template.fromStack(functionStack);
  template.hasResourceProperties("AWS::Lambda::EventInvokeConfig", {
    MaximumRetryAttempts: 1,
    MaximumEventAgeInSeconds: 3600,
    DestinationConfig: { OnFailure: { Destination: Match.anyValue() } },
  });
  template.hasResourceProperties("AWS::IAM::Policy", {
    PolicyDocument: {
      Statement: [Match.objectLike({ Action: "lambda:InvokeFunction", Effect: "Allow" })],
    },
  });
  const rendered = JSON.stringify(template.toJSON());
  assert.ok(rendered.includes("sqs:SendMessage"), "the function may send failed events to the dead letter queue");
}

assert.deepEqual(resolveSitePublication({}, "markus"), DEFAULT_MARKUS_PUBLICATION, "a Markus site gets s3-projection by default");
assert.deepEqual(validatePublicationConfig(DEFAULT_MARKUS_PUBLICATION), []);
assert.equal(resolveSitePublication({}, "pretext"), undefined, "a Pretext site gets no publication");
assert.equal(resolveSitePublication({}, undefined), undefined, "a site without a known renderer gets no publication");
assert.equal(resolveSitePublication({ publication: false }, "markus"), undefined, "publication: false opts a Markus site out");
assert.equal(resolveSitePublication({ reader: { amplifyAppId: "d123" } }, "markus"), undefined, "a Markus site with an Amplify reader keeps it");
const explicitPublication = { kind: "s3-projection" as const, projector: "web/projector.py" };
assert.equal(resolveSitePublication({ publication: explicitPublication }, "markus"), explicitPublication, "an explicit publication is used as written");
assert.equal(resolveSitePublication({ publication: explicitPublication }, "pretext"), explicitPublication);
assert.equal(explicitPublication.projector, "web/projector.py");
// PAPYRUS_EDGE_DISTRIBUTION_ARN (an Amplify branch variable) supplies or replaces edgeDistributionArn, so the ARN need not be in Git.
const exampleEdgeArn = "arn:aws:cloudfront::111122223333:distribution/EEXAMPLE12345";
const fromEnvironment = resolveSitePublication({ publication: explicitPublication }, "markus", { PAPYRUS_EDGE_DISTRIBUTION_ARN: exampleEdgeArn });
assert.equal(fromEnvironment?.edgeDistributionArn, exampleEdgeArn, "the variable supplies the ARN");
assert.equal(fromEnvironment?.projector, "web/projector.py", "the rest of the publication is kept");
assert.equal("edgeDistributionArn" in explicitPublication, false, "the configured object is not mutated");
assert.equal(resolveSitePublication({ publication: { ...explicitPublication, edgeDistributionArn: edgeArn } }, "markus", { PAPYRUS_EDGE_DISTRIBUTION_ARN: exampleEdgeArn })?.edgeDistributionArn, exampleEdgeArn, "the variable wins over the literal");
assert.equal(resolveSitePublication({ publication: { ...explicitPublication, edgeDistributionArn: edgeArn } }, "markus", {})?.edgeDistributionArn, edgeArn, "the literal still works");
assert.equal(resolveSitePublication({ publication: { ...explicitPublication, edgeDistributionArn: edgeArn } }, "markus", { PAPYRUS_EDGE_DISTRIBUTION_ARN: "  " })?.edgeDistributionArn, edgeArn, "a blank variable is ignored");
assert.equal(resolveSitePublication({ publication: false }, "markus", { PAPYRUS_EDGE_DISTRIBUTION_ARN: exampleEdgeArn }), undefined, "publication: false stays off");
assert.match(problemsOf({ kind: "s3-projection", edgeDistributionArn: "arn:aws:s3:::bucket" }), /CloudFront distribution ARN/, "a wrong value is still rejected");
assert.match(problemsOf({ kind: "s3-projection", reprojectOnDeploy: "yes" }), /reprojectOnDeploy must be a boolean/);
assert.equal(reprojectDeployToken({ AWS_JOB_ID: "17" }), "job-17");
assert.equal(reprojectDeployToken({}, undefined, () => 5), "time-5");
assert.equal(reprojectDeployToken({ AWS_JOB_ID: "17" }, "fp-abc"), "fp-abc", "a fingerprint replaces the build id");

// The deploy token is a fingerprint of what the render reads: the same inputs give the same token on every build; any input that changes a page changes it.
{
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "fingerprint-test-"));
  try {
    fs.writeFileSync(path.join(directory, "projection.json"), "{}");
    const inputs = (overrides: Partial<RenderFingerprintInputs> = {}): RenderFingerprintInputs => ({
      code: "checkout:1",
      siteFiles: [{ from: directory, to: "site_static" }],
      publication: { kind: "s3-projection", cache: { htmlSMaxAgeSeconds: 300 } },
      plugins: [],
      sharedTier: false,
      environment: { PAPYRUS_SITE_PUBLIC_URL: "https://example.org", AWS_JOB_ID: "1" },
      ...overrides,
    });
    const before = renderFingerprint(inputs());
    assert.match(before, /^fp-[0-9a-f]{20}$/);
    assert.equal(renderFingerprint(inputs({ environment: { PAPYRUS_SITE_PUBLIC_URL: "https://example.org", AWS_JOB_ID: "2" } })), before, "a new build id changes nothing");
    assert.equal(renderFingerprint(inputs({ publication: { cache: { htmlSMaxAgeSeconds: 300 }, kind: "s3-projection" } })), before, "the order of keys changes nothing");
    assert.notEqual(renderFingerprint(inputs({ code: "checkout:2" })), before, "the code");
    assert.notEqual(renderFingerprint(inputs({ publication: { kind: "s3-projection", cache: { htmlSMaxAgeSeconds: 60 } } })), before, "the publication");
    assert.notEqual(renderFingerprint(inputs({ environment: { PAPYRUS_SITE_PUBLIC_URL: "https://example.net" } })), before, "the public origin");
    assert.notEqual(renderFingerprint(inputs({ plugins: [{ name: "newsletter" }] })), before, "the plugins");
    fs.writeFileSync(path.join(directory, "projection.json"), '{"site":{"name":"x"}}');
    assert.notEqual(renderFingerprint(inputs()), before, "a site file");
    // Identical tokens make identical properties, so CloudFormation skips the resource.
    const properties = (token: string) => {
      const app = new App();
      const stack = new Stack(app, "Render", { env: { account: "123456789012", region: "us-east-1" } });
      const owner = new Stack(app, "Owner", { env: { account: "123456789012", region: "us-east-1" } });
      const contentActions = new lambda.Function(owner, "ContentActions", { runtime: lambda.Runtime.PYTHON_3_12, handler: "handler.handler", code: lambda.Code.fromInline("def handler(event, context):\n    return {}\n") });
      addReprojectOnDeploy(stack, contentActions, token);
      return JSON.stringify(Object.values(Template.fromStack(stack).findResources("AWS::CloudFormation::CustomResource")).map((resource: any) => resource.Properties));
    };
    assert.equal(properties(reprojectDeployToken({ AWS_JOB_ID: "41" }, before)), properties(reprojectDeployToken({ AWS_JOB_ID: "42" }, before)), "an unchanged fingerprint gives identical properties");
    assert.notEqual(properties(before), properties(renderFingerprint(inputs())), "a changed fingerprint changes them");
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
}

// The code part of the fingerprint is the hash of the render code that the release ships, so a version bump alone changes nothing.
{
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "render-code-test-"));
  try {
    const checkout = (code: string) => {
      const dir = fs.mkdtempSync(path.join(root, "checkout-"));
      for (const [relative, text] of [["amplify/functions/content-actions/handler.py", `def run_deploy_render(client):\n    ${code}\n`], ["amplify/functions/content-actions/requirements.txt", "PyYAML\n"], ["src/papyrus_content/__init__.py", ""], ["src/papyrus_content/projection/__init__.py", ""], ["src/papyrus_content/projection/deploy_render.py", "from .. import a\n"], ["src/papyrus_content/a.py", "A = 1\n"], ["src/papyrus_knowledge_query/q.py", "Q = 1\n"]]) {
        fs.mkdirSync(path.dirname(path.join(dir, relative)), { recursive: true });
        fs.writeFileSync(path.join(dir, relative), text);
      }
      return dir;
    };
    const packaged = (source: string, version: string, ship = true) => {
      const dir = fs.mkdtempSync(path.join(root, "package-"));
      fs.writeFileSync(path.join(dir, "package.json"), JSON.stringify({ version }));
      if (ship) {
        fs.mkdirSync(path.dirname(renderCodeHashPath(dir)), { recursive: true });
        fs.writeFileSync(renderCodeHashPath(dir), renderCodeHashDocument(source));
      }
      return dir;
    };
    const options = { ...CONTENT_ACTIONS_RENDER_INPUTS, requirements: ["PyYAML"] };
    const one = checkout("R = 1");
    const fingerprintOf = (dir: string) => bundleCodeFingerprint(options, { root: dir, packageMode: true });
    assert.equal(fingerprintOf(packaged(one, "5.1.0")), fingerprintOf(packaged(one, "5.2.0")), "a version bump that does not touch render code changes nothing");
    assert.notEqual(fingerprintOf(packaged(one, "5.1.0")), fingerprintOf(packaged(checkout("R = 2"), "5.2.0")), "a change to render code changes it");
    assert.equal(bundleCodeFingerprint(options, { root: one, packageMode: false }), fingerprintOf(packaged(one, "5.1.0")), "a checkout and the package made from it agree");
    fs.writeFileSync(path.join(one, "src/papyrus_content/__pycache__.pyc"), "x");
    assert.equal(renderCodeHash(one), renderCodeHash(one), "stable");
    const quiet = console.warn;
    console.warn = () => undefined;
    try {
      const missing = (version: string) => bundleCodeFingerprint(options, { root: packaged(one, version, false), packageMode: true, pipSpec: `papyrus-newsroom==${version}` });
      assert.notEqual(missing("5.1.0"), missing("5.2.0"), "without the shipped hash every version renders");
    } finally {
      console.warn = quiet;
    }
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

// The handler: a rollback renders nothing and succeeds; a change of fingerprint, and the first deploy after the old per-build tokens, render.
void (async () => {
  const run = async (event: Record<string, unknown>, stackStatus = "UPDATE_IN_PROGRESS", statusError = false) => {
    let invoked = 0;
    class LambdaClient { async send() { invoked += 1; return { Payload: Buffer.from("{}") }; } }
    class CloudFormationClient { async send() { if (statusError) throw new Error("AccessDenied"); return { Stacks: [{ StackStatus: stackStatus }] }; } }
    const exported = { exports: {} as Record<string, any> };
    vm.runInNewContext(DEPLOY_RENDER_HANDLER_SOURCE, {
      module: exported, exports: exported.exports, console: { log() {} }, Buffer,
      require: (name: string) => (name === "@aws-sdk/client-lambda" ? { LambdaClient, InvokeCommand: class {} } : { CloudFormationClient, DescribeStacksCommand: class {} }),
    });
    const result = await exported.exports.handler({ StackId: "stack", ...event });
    return { result, invoked };
  };
  const update = (now: string, before: string) => ({ RequestType: "Update", ResourceProperties: { DeployToken: now, FunctionName: "f", Task: "deploy-render" }, OldResourceProperties: { DeployToken: before } });
  const rolledBack = await run(update("fp-aaaaaaaaaaaaaaaaaaaa", "fp-bbbbbbbbbbbbbbbbbbbb"), "UPDATE_ROLLBACK_IN_PROGRESS");
  assert.equal(rolledBack.invoked, 0, "a rollback renders nothing");
  assert.equal(rolledBack.result.Data.Result, "skipped: rollback");
  assert.equal((await run(update("fp-aaaaaaaaaaaaaaaaaaaa", "fp-bbbbbbbbbbbbbbbbbbbb"))).invoked, 1, "a new fingerprint renders");
  assert.equal((await run(update("fp-aaaaaaaaaaaaaaaaaaaa", "job-120"))).invoked, 1, "the first deploy after the per-build tokens renders");
  assert.equal((await run(update("fp-aaaaaaaaaaaaaaaaaaaa", "job-120"), "UPDATE_IN_PROGRESS", true)).invoked, 1, "and does so when the stack status cannot be read");
  assert.equal((await run(update("fp-11111111111111111111", "fp-99999999999999999999"))).invoked, 1, "a fingerprint of digits is not an order");
  assert.equal((await run(update("job-8", "job-9"), "UPDATE_IN_PROGRESS", true)).invoked, 0, "an old numbered token still orders");
  assert.equal((await run(update("job-10", "job-9"))).invoked, 1, "a newer numbered token renders");
  assert.equal((await run(update("job-9", "fp-aaaaaaaaaaaaaaaaaaaa"), "UPDATE_ROLLBACK_IN_PROGRESS")).invoked, 0, "a rollback onto a numbered token renders nothing");
  console.log("deploy render handler ok");
})().catch((error) => {
  console.error(error);
  process.exit(1);
});

{
  const app = new App();
  const functionStack = new Stack(app, "ContentActionsOwner", { env: { account: "123456789012", region: "us-east-1" } });
  const reprojectStack = new Stack(app, "ReprojectStack", { env: { account: "123456789012", region: "us-east-1" } });
  const contentActions = new lambda.Function(functionStack, "ContentActions", {
    runtime: lambda.Runtime.PYTHON_3_12,
    handler: "handler.handler",
    code: lambda.Code.fromInline("def handler(event, context):\n    return {}\n"),
  });
  addReprojectOnDeploy(reprojectStack, contentActions, "job-17");
  const rendered = JSON.stringify(Template.fromStack(reprojectStack).toJSON());
  Template.fromStack(reprojectStack).resourceCountIs("AWS::CloudFormation::CustomResource", 1);
  assert.ok(rendered.includes("job-17"), "the deploy token is a property, so every deploy runs it");
  assert.ok(rendered.includes("deploy-render"), "the task is the full render with the drift check");
  assert.ok(rendered.includes("RequestResponse"), "the deploy waits for the render, so a failed render fails the deploy");
  assert.ok(rendered.includes("DeployRenderDrift"), "a drift alarm is created");
}

// The zone id is not written in Git: acm names the zone, the id comes from PAPYRUS_ROUTE53_HOSTED_ZONE_ID, and without either the synth stops.
{
  const aliasOnly = { kind: "s3-projection" as const, distribution: { create: true, aliases: ["example.org", "www.example.org"], acm: { hostedZoneName: "example.org" }, dnsRecords: true } };
  assert.deepEqual(validatePublicationConfig(aliasOnly), []);
  assert.match(problemsOf({ ...aliasOnly, distribution: { ...aliasOnly.distribution, acm: { hostedZoneName: "" } } }), /acm requires hostedZoneName/);
  const saved = process.env.PAPYRUS_ROUTE53_HOSTED_ZONE_ID;
  try {
    process.env.PAPYRUS_ROUTE53_HOSTED_ZONE_ID = "ZFROMTHEENVIRONMENT1";
    const { template } = synthesize(aliasOnly);
    template.hasResourceProperties("AWS::CloudFormation::CustomResource", { DomainName: "example.org", HostedZoneId: "ZFROMTHEENVIRONMENT1" });
    template.hasResourceProperties("AWS::Route53::RecordSet", { Name: "www.example.org.", Type: "A", HostedZoneId: "ZFROMTHEENVIRONMENT1" });
    // A literal that a site still writes is honoured, so a site that has not moved keeps deploying as before.
    const literal = synthesize({ ...aliasOnly, distribution: { ...aliasOnly.distribution, acm: { hostedZoneId: "ZLITERAL1", hostedZoneName: "example.org" } } });
    literal.template.hasResourceProperties("AWS::CloudFormation::CustomResource", { HostedZoneId: "ZLITERAL1" });
    for (const unusable of [undefined, "", "   "]) {
      if (unusable === undefined) delete process.env.PAPYRUS_ROUTE53_HOSTED_ZONE_ID;
      else process.env.PAPYRUS_ROUTE53_HOSTED_ZONE_ID = unusable;
      assert.throws(() => synthesize(aliasOnly), /example\.org.*PAPYRUS_ROUTE53_HOSTED_ZONE_ID.*No zone is looked up or assumed/s, JSON.stringify(unusable));
    }
    process.env.PAPYRUS_ROUTE53_HOSTED_ZONE_ID = "example.org";
    assert.throws(() => synthesize(aliasOnly), /not a Route 53 zone id/);
  } finally {
    if (saved === undefined) delete process.env.PAPYRUS_ROUTE53_HOSTED_ZONE_ID;
    else process.env.PAPYRUS_ROUTE53_HOSTED_ZONE_ID = saved;
  }
}

console.log("s3-projection publication ok");
