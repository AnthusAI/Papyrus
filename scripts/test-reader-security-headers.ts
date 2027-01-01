import assert from "node:assert/strict";
import { App, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { addS3ProjectionPublication } from "../amplify/publication/s3-projection";
import { validatePublicationConfig } from "../amplify/site-backend-config";

// Every reader page and machine file carries the security headers. The same scenarios are written in features/reader-security-headers.feature.
function synth(headers?: Record<string, unknown>) {
  const stack = new Stack(new App(), "HeadersStack", { env: { account: "123456789012", region: "us-east-1" } });
  addS3ProjectionPublication(stack, { kind: "s3-projection", distribution: { create: true }, ...(headers ? { headers } : {}) } as never);
  const template = Template.fromStack(stack);
  const policies = Object.entries(template.findResources("AWS::CloudFront::ResponseHeadersPolicy")) as [string, any][];
  const config = Object.values(template.findResources("AWS::CloudFront::Distribution"))[0].Properties.DistributionConfig;
  const byId = (ref: { Ref: string } | undefined) => policies.find(([id]) => id === ref?.Ref)![1].Properties.ResponseHeadersPolicyConfig;
  return { config, byId };
}
const custom = (policy: any, name: string): string | undefined => (policy.CustomHeadersConfig?.Items ?? []).find((h: any) => h.Header === name)?.Value;

const newsroom = "https://newsroom.example.org";
const { config, byId } = synth({ frameAncestors: [newsroom], contentPolicySources: ["https://cdn.example.org"] });
const policiesOf = [byId(config.DefaultCacheBehavior.ResponseHeadersPolicyId), ...config.CacheBehaviors.map((b: any) => byId(b.ResponseHeadersPolicyId))];
assert.equal(policiesOf.length, 6); // the default behavior and five machine-file behaviors
for (const policy of policiesOf) {
  const security = policy.SecurityHeadersConfig;
  assert.deepEqual(security.StrictTransportSecurity, { AccessControlMaxAgeSec: 31536000, IncludeSubdomains: false, Override: true, Preload: false });
  assert.deepEqual(security.ContentTypeOptions, { Override: true });
  assert.deepEqual(security.ReferrerPolicy, { Override: true, ReferrerPolicy: "strict-origin-when-cross-origin" });
  assert.equal(security.FrameOptions, undefined); // the newsroom draws reader pages in a frame, so there is no X-Frame-Options
  assert.equal(security.ContentSecurityPolicy.ContentSecurityPolicy, `frame-ancestors 'self' ${newsroom}`);
  assert.equal(security.ContentSecurityPolicy.Override, true);
  assert.equal(custom(policy, "Permissions-Policy"), "camera=(), microphone=(), geolocation=(), payment=()");
  // the content policy only reports
  const reportOnly = custom(policy, "Content-Security-Policy-Report-Only")!;
  assert.match(reportOnly, /^default-src 'self' https:\/\/cdn\.example\.org; /);
  assert.ok(reportOnly.includes("https://platform.twitter.com") && reportOnly.includes("https://www.youtube-nocookie.com"));
  assert.ok(!reportOnly.includes("frame-ancestors"));
}
// machine files keep their cross-origin policy, with the headers added to it
for (const behavior of config.CacheBehaviors) assert.deepEqual(byId(behavior.ResponseHeadersPolicyId).CorsConfig.AccessControlAllowOrigins.Items, ["*"]);
assert.equal(byId(config.DefaultCacheBehavior.ResponseHeadersPolicyId).CorsConfig, undefined);

// no settings: the frame policy names only the site, and the content policy reports
const plain = synth();
const defaults = plain.byId(plain.config.DefaultCacheBehavior.ResponseHeadersPolicyId);
assert.equal(defaults.SecurityHeadersConfig.ContentSecurityPolicy.ContentSecurityPolicy, "frame-ancestors 'self'");
assert.ok(custom(defaults, "Content-Security-Policy-Report-Only"));

// enforce: one enforced policy, no report-only header
const enforced = synth({ contentPolicy: "enforce", frameAncestors: [newsroom] });
const enforcedPolicy = enforced.byId(enforced.config.DefaultCacheBehavior.ResponseHeadersPolicyId);
assert.match(enforcedPolicy.SecurityHeadersConfig.ContentSecurityPolicy.ContentSecurityPolicy, new RegExp(`^default-src 'self'; .*; frame-ancestors 'self' ${newsroom.replace(/\./g, "\\.")}$`));
assert.equal(custom(enforcedPolicy, "Content-Security-Policy-Report-Only"), undefined);

// the settings are checked
assert.deepEqual(validatePublicationConfig({ kind: "s3-projection", headers: { frameAncestors: [newsroom], contentPolicy: "report-only" } }), []);
assert.equal(validatePublicationConfig({ kind: "s3-projection", headers: { frameAncestors: ["newsroom.example.org/x"] } }).length, 1);
assert.equal(validatePublicationConfig({ kind: "s3-projection", headers: { contentPolicy: "block" } }).length, 1);
assert.equal(validatePublicationConfig({ kind: "s3-projection", headers: { contentPolicySources: ["https://cdn.example.org; script-src *"] } }).length, 1);

console.log("reader security headers ok");
