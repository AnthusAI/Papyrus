// Executes infra/amplify-app-shell/features/staging-site-origin.feature: cms.stagingSiteOrigin names the staging host of a site served by its own edge.
// Run by scripts/test-staging-site-origin.ts, which starts it inside the infrastructure package (one copy of aws-cdk-lib).
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { App } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { AmplifyAppShellStack } from "./amplify-app-shell";
import { parseSiteConfig } from "./site-config";

const repo = path.resolve(__dirname, "../../..");
const env = { account: "111122223333", region: "us-east-1" };
const STAGING = "https://staging.shipped.anth.us";
const site = (change: (config: any) => void = () => {}) => {
  const config = JSON.parse(fs.readFileSync(path.join(repo, "infra/amplify-app-shell/examples/shipped.site.json"), "utf8"));
  delete config.cms.staging;
  change(config);
  return config;
};
const withStaging = (change: (config: any) => void = () => {}) => site((c) => { c.cms.stagingSiteOrigin = STAGING; change(c); });
const synth = (config: unknown) => Template.fromStack(new AmplifyAppShellStack(new App(), "Shell", parseSiteConfig(config), { env })).toJSON();
const resources = (template: any, type: string) => Object.values<any>(template.Resources).filter((resource) => resource.Type === type);
const branchVariables = (template: any, branchName: string) => {
  const branch = resources(template, "AWS::Amplify::Branch").find((b) => b.Properties.BranchName === branchName);
  return Object.fromEntries(branch.Properties.EnvironmentVariables.map((v: any) => [v.Name, v.Value]));
};
const isStagingDefaultDomain = (value: unknown) => /"https:\/\/staging\.",\{"Fn::GetAtt":\["App","DefaultDomain"\]\}/.test(JSON.stringify(value));

test("the staging branch, the OAuth list and the StagingOrigin output use cms.stagingSiteOrigin", () => {
  const template = synth(withStaging());
  const staging = branchVariables(template, "staging");
  const main = branchVariables(template, "main");
  assert.equal(staging.PAPYRUS_SITE_ORIGIN, STAGING);
  assert.equal(staging.NEXT_PUBLIC_PAPYRUS_STAGING_URL, STAGING);
  assert.equal(main.PAPYRUS_SITE_ORIGIN, "https://shipped.anth.us", "production keeps the site origin");
  for (const vars of [main, staging]) {
    const redirects = JSON.stringify(vars.PAPYRUS_OAUTH_REDIRECT_URLS);
    assert.ok(redirects.includes(`"${STAGING}/"`), "the staging host joins the OAuth redirect list");
    assert.ok(isStagingDefaultDomain(vars.PAPYRUS_OAUTH_REDIRECT_URLS), "the staging Amplify default domain stays in the list");
  }
  assert.equal(template.Outputs.StagingOrigin.Value, `${STAGING}/`);
  assert.equal(resources(template, "AWS::Amplify::Domain").length, 0, "no Amplify domain association");
});

test("without the setting the staging origin is the Amplify default domain, as before", () => {
  const template = synth(site());
  const staging = branchVariables(template, "staging");
  assert.ok(isStagingDefaultDomain(staging.PAPYRUS_SITE_ORIGIN));
  assert.ok(isStagingDefaultDomain(staging.NEXT_PUBLIC_PAPYRUS_STAGING_URL));
  assert.ok(isStagingDefaultDomain(template.Outputs.StagingOrigin.Value));
  assert.ok(!JSON.stringify(template).includes("staging.shipped.anth.us"));
});

test("the setting is an https origin for a separate staging host on a site served by its own edge", () => {
  for (const bad of ["http://staging.shipped.anth.us", "https://staging.shipped.anth.us/", "https://staging.shipped.anth.us/newsroom", "staging.shipped.anth.us", 7]) {
    assert.throws(() => parseSiteConfig(withStaging((c) => (c.cms.stagingSiteOrigin = bad))), /cms\.stagingSiteOrigin/);
  }
  assert.throws(() => parseSiteConfig(withStaging((c) => delete c.cms.siteOrigin)), /cms\.stagingSiteOrigin.*requires cms\.siteOrigin/);
  assert.throws(() => parseSiteConfig(withStaging((c) => (c.cms.staging = false))), /cms\.stagingSiteOrigin.*cms\.staging is false/);
  assert.throws(() => parseSiteConfig(withStaging((c) => (c.cms.stagingSiteOrigin = "https://shipped.anth.us"))), /cms\.stagingSiteOrigin.*must differ/);
  assert.throws(() => parseSiteConfig(withStaging((c) => (c.cms.consoleOrigin = STAGING))), /cms\.stagingSiteOrigin.*must differ/);
  assert.equal(parseSiteConfig(withStaging()).cms?.stagingSiteOrigin, STAGING);
});
