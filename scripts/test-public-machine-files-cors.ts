import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { App, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import YAML from "yaml";
import { addS3ProjectionPublication, PUBLIC_MACHINE_FILE_PATH_PATTERNS } from "../amplify/publication/s3-projection";

// Public machine files (feeds, llms.txt, Markdown twins) are readable cross-origin. The same scenarios are written in
// features/public-machine-files-cors.feature.
const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const patterns = ["/feed.xml", "/atom.xml", "/llms.txt", "/llms-full.txt", "*.md"];
assert.deepEqual([...PUBLIC_MACHINE_FILE_PATH_PATTERNS], patterns);

// the distribution the site backend creates
const stack = new Stack(new App(), "CorsStack", { env: { account: "123456789012", region: "us-east-1" } });
addS3ProjectionPublication(stack, { kind: "s3-projection", distribution: { create: true } });
const template = Template.fromStack(stack);
const policies = Object.entries(template.findResources("AWS::CloudFront::ResponseHeadersPolicy"));
assert.equal(policies.length, 2); // the cross-origin one for machine files, and the reader security headers on the default behavior
const [policyId, policy] = policies.find(([, p]: [string, any]) => p.Properties.ResponseHeadersPolicyConfig.CorsConfig !== undefined)!;
const [readerPolicyId] = policies.find(([, p]: [string, any]) => p.Properties.ResponseHeadersPolicyConfig.CorsConfig === undefined)!;
const cors = policy.Properties.ResponseHeadersPolicyConfig.CorsConfig;
assert.deepEqual(cors.AccessControlAllowOrigins.Items, ["*"]);
assert.deepEqual(cors.AccessControlAllowMethods.Items, ["GET", "HEAD"]);
assert.equal(cors.AccessControlAllowCredentials, false);
assert.equal(cors.OriginOverride, false);
assert.equal(cors.AccessControlMaxAgeSec, 86400);
const config = Object.values(template.findResources("AWS::CloudFront::Distribution"))[0].Properties.DistributionConfig;
assert.deepEqual(config.DefaultCacheBehavior.ResponseHeadersPolicyId, { Ref: readerPolicyId }); // not the cross-origin policy
assert.deepEqual(config.CacheBehaviors.map((b: { PathPattern: string }) => b.PathPattern), patterns);
for (const behavior of config.CacheBehaviors) {
  assert.deepEqual(behavior.ResponseHeadersPolicyId, { Ref: policyId });
  assert.deepEqual(behavior.AllowedMethods, ["GET", "HEAD"]);
  assert.deepEqual(behavior.FunctionAssociations, config.DefaultCacheBehavior.FunctionAssociations);
  assert.equal(behavior.TargetOriginId, config.DefaultCacheBehavior.TargetOriginId);
}

// the hand-run edge templates
const cloudFormationTags = ["!Ref", "!Sub", "!GetAtt", "!If", "!Join", "!Not", "!Equals", "!Select", "!Split", "!FindInMap", "!ImportValue", "!And", "!Or"].flatMap((name) => [
  { identify: (): boolean => false, tag: name, resolve: (value: string) => ({ [name]: value }) },
  { identify: (): boolean => false, tag: name, collection: "seq" as const, resolve: (value: unknown) => ({ [name]: value }) },
  { identify: (): boolean => false, tag: name, collection: "map" as const, resolve: (value: unknown) => ({ [name]: value }) },
]);
for (const file of ["s3-projection-cms.yaml", "pilobol-us.yaml", "threat-intelligence.yaml"]) {
  const parsed = YAML.parse(fs.readFileSync(path.join(root, "infra/edge", file), "utf8"), {
    customTags: cloudFormationTags,
  });
  const resources = parsed.Resources;
  const policyConfig = resources.PublicMachineFilesCorsPolicy.Properties.ResponseHeadersPolicyConfig.CorsConfig;
  assert.deepEqual(policyConfig.AccessControlAllowOrigins.Items, ["*"], file);
  assert.deepEqual(policyConfig.AccessControlAllowMethods.Items, ["GET", "HEAD"], file);
  assert.equal(policyConfig.AccessControlAllowCredentials, false, file);
  assert.equal(policyConfig.OriginOverride, false, file);
  assert.equal(policyConfig.AccessControlMaxAgeSec, 86400, file);
  // the distribution that serves the S3 projection: the one with the policy attached
  const distributions = Object.values(resources).filter(
    (resource: any) => resource.Type === "AWS::CloudFront::Distribution" && JSON.stringify(resource).includes("PublicMachineFilesCorsPolicy"),
  ) as any[];
  assert.equal(distributions.length, 1, file);
  const distribution = distributions[0].Properties.DistributionConfig;
  const behaviors: any[] = distribution.CacheBehaviors;
  const machine = behaviors.filter((b) => b.ResponseHeadersPolicyId !== undefined);
  assert.deepEqual(machine.map((b) => b.PathPattern), patterns, file);
  // no other behavior (CMS, /api, /newsroom, /_next, /cli, .well-known) and not the default behavior carries the policy
  assert.equal(distribution.DefaultCacheBehavior.ResponseHeadersPolicyId, undefined, file);
  for (const behavior of behaviors.filter((b) => !patterns.includes(b.PathPattern))) {
    assert.equal(behavior.ResponseHeadersPolicyId, undefined, `${file} ${behavior.PathPattern}`);
  }
  // machine files come after every CMS behavior, so the CMS paths win the match
  const firstMachine = behaviors.findIndex((b) => patterns.includes(b.PathPattern));
  assert.ok(behaviors.slice(firstMachine).every((b) => patterns.includes(b.PathPattern)), file);
  const base = distribution.DefaultCacheBehavior;
  for (const behavior of machine) {
    assert.deepEqual(behavior.AllowedMethods, ["GET", "HEAD"], file);
    assert.deepEqual(behavior.FunctionAssociations, base.FunctionAssociations, `${file} ${behavior.PathPattern}`);
    assert.deepEqual(behavior.LambdaFunctionAssociations, base.LambdaFunctionAssociations, `${file} ${behavior.PathPattern}`);
    assert.equal(behavior.TargetOriginId, base.TargetOriginId, file);
    assert.equal(behavior.CachePolicyId, base.CachePolicyId, file);
  }
}

console.log("public machine files cors ok");
