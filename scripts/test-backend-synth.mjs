/**
 * papyrus-infra backend-synth synthesizes a site's Amplify backend offline, as backend-deploy's ampx pipeline-deploy does, and fails on any
 * synth error (infra/amplify-app-shell/features/backend-synth.feature). No AWS: the passes are fakes, and the worker runs a small
 * site of its own whose backend is a plain CDK app.
 * PAPYRUS_TEST_NODE_MODULES points the fake site at another node_modules (this repository's own is the default).
 */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { amplifyBuildEnvironment, resolveTemplateValue, runBackendSynthCommand, SYNTH_WAVES, synthEnvironment } from "../packages/papyrus/src/backend-synth.mjs";

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

// Scenario: both deploy passes are synthesized, the release first and then every cost tag wave.
assert.deepEqual(SYNTH_WAVES, [null, "all"]);
{
  const seen = [];
  const passes = runBackendSynthCommand({ siteEnvironment: {}, environment: {}, log: () => {}, run: (wave, env) => { seen.push([wave, env.PAPYRUS_COST_TAG_WAVE]); return 0; } });
  assert.deepEqual(passes, [null, "all"]);
  assert.deepEqual(seen, [[null, undefined], ["all", "all"]]);
}

// Scenario: a pass that fails fails the command, and the message names the wave.
{
  const run = (wave) => (wave === "all" ? 1 : 0);
  assert.throws(() => runBackendSynthCommand({ siteEnvironment: {}, environment: {}, log: () => {}, run }), /did not synthesize \(cost tag wave all\)/);
  assert.throws(() => runBackendSynthCommand({ siteEnvironment: {}, environment: {}, log: () => {}, run: () => 1 }), /wave none, all/);
}

// Scenario: a wave left in the environment does not leak into the release pass; an app id and branch are placeholders, a real one is kept.
{
  assert.equal(synthEnvironment(null, { PAPYRUS_COST_TAG_WAVE: "3" }).PAPYRUS_COST_TAG_WAVE, undefined);
  assert.equal(synthEnvironment("all", {}).PAPYRUS_COST_TAG_WAVE, "all");
  assert.deepEqual([synthEnvironment(null, {}).AWS_APP_ID, synthEnvironment(null, {}).AWS_BRANCH], ["synth-check", "synth-check"]);
  assert.equal(synthEnvironment(null, { AWS_APP_ID: "d123", AWS_BRANCH: "main" }).AWS_APP_ID, "d123");
}

// Scenario: the backend gets the environment the Amplify build would give it, from the app shell's own template.
{
  const template = {
    Resources: {
      App: { Type: "AWS::Amplify::App", Properties: { EnvironmentVariables: [{ Name: "_BUILD_TIMEOUT", Value: "120" }] } },
      Branch: {
        Type: "AWS::Amplify::Branch",
        Properties: {
          EnvironmentVariables: [
            { Name: "PAPYRUS_ENABLE_MCP", Value: "true" },
            { Name: "PAPYRUS_AMPLIFY_APP_ID", Value: { "Fn::GetAtt": ["App", "AppId"] } },
            { Name: "PAPYRUS_MCP_INVOKER_ROLE_ARN", Value: { "Fn::GetAtt": ["Role", "Arn"] } },
            { Name: "PAPYRUS_EMAIL_IDENTITY_ARN", Value: { "Fn::Join": ["", ["arn:", { Ref: "AWS::Partition" }, ":ses:us-east-1:1:identity/a.example"]] } },
          ],
        },
      },
      Other: { Type: "AWS::S3::Bucket", Properties: { EnvironmentVariables: [{ Name: "NOT_MINE", Value: "x" }] } },
    },
  };
  const environment = amplifyBuildEnvironment(template, "d123");
  assert.deepEqual(environment, {
    _BUILD_TIMEOUT: "120",
    PAPYRUS_ENABLE_MCP: "true",
    PAPYRUS_AMPLIFY_APP_ID: "d123",
    PAPYRUS_MCP_INVOKER_ROLE_ARN: "arn:aws:iam::111122223333:role/synth-check",
    PAPYRUS_EMAIL_IDENTITY_ARN: "arn:aws:ses:us-east-1:1:identity/a.example",
  });
  assert.equal(resolveTemplateValue({ Ref: "Bucket" }), "synth-check");
  // What is already in the environment wins over what the site sets.
  const seen = [];
  runBackendSynthCommand({ siteEnvironment: { PAPYRUS_ENABLE_MCP: "true", A: "site" }, environment: { A: "caller" }, log: () => {}, run: (_wave, env) => { seen.push([env.PAPYRUS_ENABLE_MCP, env.A]); return 0; } });
  assert.deepEqual(seen[0], ["true", "caller"]);
}

// Scenario: a backend that cannot be turned into JSON fails the synth; one that can, passes. The worker runs the real CDK toolkit.
{
  const nodeModules = process.env.PAPYRUS_TEST_NODE_MODULES ?? path.join(repo, "node_modules");
  const synth = (output) => {
    const site = fs.mkdtempSync(path.join(os.tmpdir(), "papyrus-synth-site-"));
    try {
      fs.writeFileSync(path.join(site, "package.json"), JSON.stringify({ name: "fake-site", type: "module" }));
      fs.symlinkSync(nodeModules, path.join(site, "node_modules"));
      fs.mkdirSync(path.join(site, "amplify"));
      fs.writeFileSync(path.join(site, "amplify", "backend.ts"), [
        'import { App, CfnOutput, Stack } from "aws-cdk-lib";',
        'const app = new App({ outdir: process.cwd() + "/.amplify/artifacts/cdk.out" });',
        'const stack = new Stack(app, "Backend");',
        "const construct: Record<string, unknown> = { id: 1 };",
        "construct.self = construct;",
        `new CfnOutput(stack, "Custom", { value: JSON.stringify(${output}) });`,
        'process.on("message", (message) => { if (message === "amplifySynth") app.synth(); });',
        "",
      ].join("\n"));
      const worker = fileURLToPath(new URL("../packages/papyrus/src/backend-synth-worker.mjs", import.meta.url));
      return spawnSync(process.execPath, [worker], { cwd: site, encoding: "utf8", env: { ...process.env, AWS_APP_ID: "synth-check", AWS_BRANCH: "synth-check" } });
    } finally {
      fs.rmSync(site, { recursive: true, force: true });
    }
  };
  const circular = synth("construct");
  assert.notEqual(circular.status, 0, "a construct written into the outputs must fail the synth");
  assert.match(circular.stderr, /circular structure/i);
  const plain = synth('{ functionArn: "arn:aws:lambda:us-east-1:1:function:x" }');
  assert.equal(plain.status, 0, plain.stderr);
  assert.match(plain.stdout, /synthesized 1 stacks/);
}

console.log("backend-synth tests passed");
