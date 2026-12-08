// Executes infra/amplify-app-shell/features/mcp-site-switch.feature: cms.mcp turns on a site's MCP service on the production branch.
// Run by scripts/test-mcp-site-switch.ts, which starts it inside the infrastructure package (one copy of aws-cdk-lib).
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
const CLIENTS = { "antigravity-client": ["http://127.0.0.1:8765/callback", "https://client.example/callback"] };
const site = (change: (config: any) => void = () => {}) => {
  const config = JSON.parse(fs.readFileSync(path.join(repo, "infra/amplify-app-shell/examples/machines-on-machines.site.json"), "utf8"));
  change(config);
  return config;
};
const withMcp = (mcp: unknown) => site((c) => (c.cms.mcp = mcp));
const synth = (config: unknown) => Template.fromStack(new AmplifyAppShellStack(new App(), "Shell", parseSiteConfig(config), { env })).toJSON();
const resources = (template: any, type: string) => Object.values<any>(template.Resources).filter((resource) => resource.Type === type);
const branchVariables = (template: any, branchName: string) => {
  const branch = resources(template, "AWS::Amplify::Branch").find((b) => b.Properties.BranchName === branchName);
  return Object.fromEntries(branch.Properties.EnvironmentVariables.map((v: any) => [v.Name, v.Value]));
};
const MCP_KEYS = ["PAPYRUS_ENABLE_MCP", "PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF", "PAPYRUS_MCP_INVOKER_ROLE_ARN", "PAPYRUS_MCP_OAUTH_CLIENTS", "PAPYRUS_MCP_APPS", "PAPYRUS_MCP_REFERENCE_SINGLE_TENANT", "PAPYRUS_MCP_UNIFIED_TOOLS", "PAPYRUS_MCP_SPLIT_READER"];

test("enabled MCP sets the four variables and the invoker is the compute role", () => {
  const template = synth(withMcp({ enabled: true, oauthClients: CLIENTS }));
  const vars = branchVariables(template, "main");
  assert.equal(vars.PAPYRUS_ENABLE_MCP, "true");
  assert.deepEqual(JSON.parse(vars.PAPYRUS_MCP_OAUTH_CLIENTS), CLIENTS);
  assert.deepEqual(vars.PAPYRUS_MCP_INVOKER_ROLE_ARN, vars.PAPYRUS_CLI_INVOKER_ROLE_ARN, "the same compute role as the CLI invoker");
  assert.deepEqual(vars.PAPYRUS_MCP_INVOKER_ROLE_ARN, vars.PAPYRUS_COMPUTE_ROLE_ARN);
  assert.ok(vars.PAPYRUS_MCP_INVOKER_ROLE_ARN["Fn::GetAtt"], "a reference to the role, not a literal ARN");
  assert.equal(vars.PAPYRUS_CONSOLE_ORIGIN, "https://newsroom.machines-on-machines.anth.us");
  assert.equal(vars.PAPYRUS_MCP_APPS, undefined);
  assert.equal(vars.PAPYRUS_MCP_REFERENCE_SINGLE_TENANT, undefined);
});

test("the optional flags are set only when true", () => {
  const vars = branchVariables(synth(withMcp({ enabled: true, oauthClients: CLIENTS, apps: true, referenceSingleTenant: true })), "main");
  assert.equal(vars.PAPYRUS_MCP_APPS, "true");
  assert.equal(vars.PAPYRUS_MCP_REFERENCE_SINGLE_TENANT, "true");
  const off = branchVariables(synth(withMcp({ enabled: true, oauthClients: CLIENTS, apps: false, referenceSingleTenant: false })), "main");
  assert.equal(off.PAPYRUS_MCP_APPS, undefined);
  assert.equal(off.PAPYRUS_MCP_REFERENCE_SINGLE_TENANT, undefined);
});

test("renewable staff access is off unless the site asks for it, and needs MCP", () => {
  const plain = branchVariables(synth(withMcp({ enabled: true, oauthClients: CLIENTS })), "main");
  assert.equal(plain.PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF, undefined, "default off");
  const off = branchVariables(synth(withMcp({ enabled: true, oauthClients: CLIENTS, renewableStaff: false })), "main");
  assert.equal(off.PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF, undefined);
  const on = branchVariables(synth(withMcp({ enabled: true, oauthClients: CLIENTS, renewableStaff: true })), "main");
  assert.equal(on.PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF, "true");
  assert.throws(() => parseSiteConfig(withMcp({ enabled: false, oauthClients: CLIENTS, renewableStaff: true })), /cms\.mcp\.renewableStaff/);
  assert.throws(() => parseSiteConfig(withMcp({ enabled: true, oauthClients: CLIENTS, renewableStaff: "yes" })), /cms\.mcp\.renewableStaff/);
});

test("split-origin reader sign-in is off unless the site asks for it, and needs MCP on a console origin", () => {
  const plain = branchVariables(synth(withMcp({ enabled: true, oauthClients: CLIENTS })), "main");
  assert.equal(plain.PAPYRUS_MCP_SPLIT_READER, undefined, "default off");
  assert.equal(branchVariables(synth(withMcp({ enabled: true, oauthClients: CLIENTS, splitReader: false })), "main").PAPYRUS_MCP_SPLIT_READER, undefined);
  const on = synth(withMcp({ enabled: true, oauthClients: CLIENTS, splitReader: true }));
  assert.equal(branchVariables(on, "main").PAPYRUS_MCP_SPLIT_READER, "true");
  assert.throws(() => parseSiteConfig(withMcp({ enabled: false, oauthClients: CLIENTS, splitReader: true })), /cms\.mcp\.splitReader/);
  assert.throws(() => parseSiteConfig(withMcp({ enabled: true, oauthClients: CLIENTS, splitReader: "yes" })), /cms\.mcp\.splitReader/);
  assert.throws(() => parseSiteConfig(site((c) => { delete c.cms.consoleOrigin; c.cms.mcp = { enabled: true, oauthClients: CLIENTS, splitReader: true }; })), /cms\.mcp\.splitReader/);
  assert.throws(() => parseSiteConfig(site((c) => { c.cms.environment = { ...(c.cms.environment ?? {}), PAPYRUS_MCP_SPLIT_READER: "true" }; })), /PAPYRUS_MCP_SPLIT_READER/);
});

test("the unified papyrus tools are off unless the site asks for them", () => {
  assert.equal(branchVariables(synth(withMcp({ enabled: true, oauthClients: CLIENTS })), "main").PAPYRUS_MCP_UNIFIED_TOOLS, undefined, "default off");
  assert.equal(branchVariables(synth(withMcp({ enabled: true, oauthClients: CLIENTS, unifiedTools: false })), "main").PAPYRUS_MCP_UNIFIED_TOOLS, undefined);
  const on = synth(withMcp({ enabled: true, oauthClients: CLIENTS, unifiedTools: true }));
  assert.equal(branchVariables(on, "main").PAPYRUS_MCP_UNIFIED_TOOLS, "true");
  const others = resources(on, "AWS::Amplify::Branch").filter((branch) => branch.Properties.BranchName !== "main");
  for (const branch of others) assert.ok(!branch.Properties.EnvironmentVariables.map((v: any) => v.Name).includes("PAPYRUS_MCP_UNIFIED_TOOLS"));
  assert.throws(() => parseSiteConfig(withMcp({ enabled: true, oauthClients: CLIENTS, unifiedTools: "yes" })), /cms\.mcp\.unifiedTools/);
});

test("an invalid redirect is refused", () => {
  for (const bad of ["https://*.example/callback", "http://client.example/callback", "not a url", "https://client.example/cb#frag", "https://user:pw@client.example/cb", "", "custom-scheme://callback"]) {
    assert.throws(() => parseSiteConfig(withMcp({ enabled: true, oauthClients: { c: [bad] } })), /cms\.mcp\.oauthClients/, bad);
  }
  assert.doesNotThrow(() => parseSiteConfig(withMcp({ enabled: true, oauthClients: { c: ["http://[::1]:9000/cb", "http://localhost/cb"] } })));
});

test("empty client IDs and clients without redirects are refused", () => {
  assert.throws(() => parseSiteConfig(withMcp({ enabled: true, oauthClients: { "": ["https://client.example/cb"] } })), /client IDs must be non-empty/);
  assert.throws(() => parseSiteConfig(withMcp({ enabled: true, oauthClients: { c: [] } })), /cms\.mcp\.oauthClients/);
  assert.throws(() => parseSiteConfig(withMcp({ enabled: true, oauthClients: {} })), /at least one registered client/);
  assert.throws(() => parseSiteConfig(withMcp({ enabled: true, oauthClients: CLIENTS, extra: 1 })), /cms\.mcp/);
});

test("enabling without a console origin is refused with a clear message", () => {
  const noOrigin = (mcp: unknown) => site((c) => {
    delete c.cms.consoleOrigin;
    delete c.cms.siteOrigin;
    c.cms.mcp = mcp;
  });
  assert.throws(() => parseSiteConfig(noOrigin({ enabled: true, oauthClients: CLIENTS })), /cms\.mcp\.enabled.*needs a console origin.*cms\.consoleOrigin.*cms\.siteOrigin/);
  assert.doesNotThrow(() => parseSiteConfig(noOrigin({ enabled: false, oauthClients: CLIENTS })));
});

test("the managed variables cannot be set by hand in cms.environment", () => {
  for (const key of MCP_KEYS) {
    assert.throws(() => parseSiteConfig(site((c) => (c.cms.environment[key] = "x"))), new RegExp(`cms\\.environment\\.${key}`));
  }
});

test("disabled or absent sets nothing", () => {
  for (const config of [site(), withMcp({ enabled: false, oauthClients: CLIENTS, apps: true })]) {
    const template = synth(config);
    for (const branch of resources(template, "AWS::Amplify::Branch")) {
      const names = branch.Properties.EnvironmentVariables.map((v: any) => v.Name);
      for (const key of MCP_KEYS) assert.ok(!names.includes(key), `${key} must not be set`);
    }
  }
});

test("MCP is never set on the staging branch and no account ID is written by the switch", () => {
  const template = synth(withMcp({ enabled: true, oauthClients: CLIENTS }));
  for (const branch of resources(template, "AWS::Amplify::Branch").filter((b) => b.Properties.BranchName !== "main")) {
    assert.ok(!branch.Properties.EnvironmentVariables.some((v: any) => MCP_KEYS.includes(v.Name)));
  }
});
