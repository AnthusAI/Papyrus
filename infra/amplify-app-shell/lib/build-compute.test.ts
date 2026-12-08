// Executes infra/amplify-app-shell/features/build-compute.feature: the app shell sets the Amplify app's build instance from cms.buildComputeType.
// Run by scripts/test-build-compute.ts, which starts it inside the infrastructure package (one copy of aws-cdk-lib).
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { App } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { AmplifyAppShellStack } from "./amplify-app-shell";
import { BUILD_COMPUTE_TYPES, parseSiteConfig } from "./site-config";

const repo = path.resolve(__dirname, "../../..");
const env = { account: "111122223333", region: "us-east-1" };
const example = (change: (config: any) => void = () => {}) => {
  const config = JSON.parse(fs.readFileSync(path.join(repo, "infra/amplify-app-shell/examples/shipped.site.json"), "utf8"));
  change(config);
  return config;
};
const cmsJobConfig = (config: unknown) => {
  const template = Template.fromStack(new AmplifyAppShellStack(new App(), "Shell", parseSiteConfig(config), { env })).toJSON();
  const apps = Object.values<any>(template.Resources).filter((resource) => resource.Type === "AWS::Amplify::App" && resource.Properties.Platform === "WEB_COMPUTE");
  assert.equal(apps.length, 1);
  return apps[0].Properties.JobConfig;
};

test("the app shell builds on the instance the site names", () => {
  for (const type of ["STANDARD_8GB", "LARGE_16GB", "XLARGE_72GB"]) {
    assert.deepEqual(cmsJobConfig(example((c) => (c.cms.buildComputeType = type))), { BuildComputeType: type }, type);
  }
});

test("a name Amplify does not offer is refused, listing the ones it does", () => {
  assert.throws(() => parseSiteConfig(example((c) => (c.cms.buildComputeType = "HUGE"))), (error: Error) =>
    /cms\.buildComputeType must be one of/.test(error.message) && BUILD_COMPUTE_TYPES.every((type) => error.message.includes(`"${type}"`)));
});
