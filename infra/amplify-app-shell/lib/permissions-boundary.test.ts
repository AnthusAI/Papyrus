// Executes infra/amplify-app-shell/features/permissions-boundary.feature for the app shell, the private chat stack and site.json.
// Run by scripts/test-permissions-boundary.ts, which starts it inside the infrastructure package (one copy of aws-cdk-lib).
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { App } from "aws-cdk-lib";
import { AmplifyAppShellStack } from "./amplify-app-shell";
import { PapyrusChatStack } from "./chat-stack";
import { PERMISSIONS_BOUNDARY_ENV, POLICY_NAME_PATTERN } from "./permissions-boundary";
import { parseSiteConfig, resolveStackName } from "./site-config";

// The backend's copy lives outside this package's rootDir, so it is read at run time.
const backend = require("../../../amplify/permissions-boundary") as { PERMISSIONS_BOUNDARY_ENV: string; POLICY_NAME_PATTERN: RegExp };

const examples = path.resolve(__dirname, "../examples");
const NAME = "acme-news-boundary";
const env = { account: "111122223333", region: "us-east-1" };
const siteNames = fs.readdirSync(examples).filter((name) => name.endsWith(".site.json")).map((name) => name.replace(/\.site\.json$/, ""));
const lambdaDirectory = fs.mkdtempSync(path.join(os.tmpdir(), "papyrus-boundary-test-"));
for (const file of ["run-worker.js", "probe-worker.js"]) fs.writeFileSync(path.join(lambdaDirectory, file), "exports.handler = async () => ({});\n");

const example = (name: string, change: (config: any) => void = () => {}): any => {
  const config = JSON.parse(fs.readFileSync(path.join(examples, `${name}.site.json`), "utf8"));
  change(config);
  return config;
};
const withBoundary = (name: string, boundary: string | null = NAME): any =>
  example(name, (config) => {
    if (boundary !== null) config.aws = { ...(config.aws ?? {}), permissionsBoundaryName: boundary };
  });
const shellTemplate = (raw: unknown): any => {
  const config = parseSiteConfig(raw);
  const app = new App();
  const stack = new AmplifyAppShellStack(app, "Shell", config, { env, stackName: resolveStackName(config) });
  return JSON.parse(JSON.stringify(app.synth().getStackByName(stack.stackName).template));
};
const chatTemplate = (raw: unknown): any => {
  const app = new App();
  const stack = new PapyrusChatStack(app, { config: parseSiteConfig(raw), env, lambdaAssetDirectory: lambdaDirectory });
  return JSON.parse(JSON.stringify(app.synth().getStackByName(stack.stackName).template));
};
const roles = (template: any): any[] => Object.values<any>(template.Resources).filter((resource) => resource.Type === "AWS::IAM::Role");
const boundaryArn = { "Fn::Join": ["", ["arn:", { Ref: "AWS::Partition" }, ":iam::", { Ref: "AWS::AccountId" }, `:policy/${NAME}`]] };

test("every role of the app shell and of the chat stack carries the boundary, in every example site", () => {
  let checked = 0;
  for (const site of siteNames) {
    const raw = withBoundary(site);
    const templates = [["shell", shellTemplate(raw)], ...(raw.chat?.enabled ? [["chat", chatTemplate(raw)]] : [])] as [string, any][];
    for (const [part, template] of templates) {
      const found = roles(template);
      assert.ok(found.length > 0, `${site} ${part} has roles`);
      for (const role of found) {
        assert.deepEqual(role.Properties.PermissionsBoundary, boundaryArn, `${site} ${part} ${JSON.stringify(role.Properties.RoleName ?? role.Properties.Description ?? "")}`);
        checked += 1;
      }
    }
  }
  assert.ok(checked > 20, `checked ${checked} roles`);
});

test("custom resource provider roles are covered, and the ARN holds no account id", () => {
  // The shipped example has the secure-string parameter provider: a raw provider role and the provider framework's own role.
  const template = shellTemplate(withBoundary("shipped"));
  const providers = Object.entries<any>(template.Resources).filter(([id, resource]) => resource.Type === "AWS::IAM::Role" && id.startsWith("SecureStringParameterProvider"));
  assert.ok(providers.length >= 2, `the shell has custom resource provider roles (${providers.map(([id]) => id)})`);
  for (const [id, role] of providers) assert.deepEqual(role.Properties.PermissionsBoundary, boundaryArn, id);
  // The deployment's account is already literal in some other ARNs (the stack has an env); the boundary adds none.
  const count = (value: unknown) => JSON.stringify(value).split(env.account).length - 1;
  assert.equal(count(template), count(shellTemplate(withBoundary("shipped", null))), "the boundary's ARN adds no account id");
  assert.ok(!/arn:aws:iam::\d{12}:policy/.test(JSON.stringify(template)));
});

test("the Amplify app carries the boundary name for the backend build, and a site cannot set it by hand", () => {
  const cmsApps = (template: any) => Object.values<any>(template.Resources).filter((resource) => resource.Type === "AWS::Amplify::App" && resource.Properties.Platform === "WEB_COMPUTE");
  const [app] = cmsApps(shellTemplate(withBoundary("shipped")));
  assert.deepEqual(
    app.Properties.EnvironmentVariables.find((variable: any) => variable.Name === PERMISSIONS_BOUNDARY_ENV),
    { Name: PERMISSIONS_BOUNDARY_ENV, Value: NAME },
  );
  assert.throws(
    () => parseSiteConfig(example("shipped", (config) => (config.cms.environment[PERMISSIONS_BOUNDARY_ENV] = "other-boundary"))),
    new RegExp(PERMISSIONS_BOUNDARY_ENV),
  );
});

test("the app shell and the backend agree on the variable and on what a policy name is", () => {
  assert.equal(PERMISSIONS_BOUNDARY_ENV, backend.PERMISSIONS_BOUNDARY_ENV);
  assert.equal(POLICY_NAME_PATTERN.source, backend.POLICY_NAME_PATTERN.source);
});

test("without a name nothing changes: no boundary anywhere and the same templates as the site without the field", () => {
  for (const site of siteNames) {
    const raw = withBoundary(site, null);
    const shell = shellTemplate(raw);
    assert.ok(!JSON.stringify(shell).includes("PermissionsBoundary"), `${site} shell`);
    assert.ok(!JSON.stringify(shell).includes(PERMISSIONS_BOUNDARY_ENV), `${site} shell variable`);
    if (raw.chat?.enabled) assert.ok(!JSON.stringify(chatTemplate(raw)).includes("PermissionsBoundary"), `${site} chat`);
  }
});

test("turning it on changes the templates only by the boundary on roles and the app's variable", () => {
  for (const site of siteNames) {
    const on = shellTemplate(withBoundary(site));
    const off = shellTemplate(withBoundary(site, null));
    for (const role of roles(on)) delete role.Properties.PermissionsBoundary;
    for (const resource of Object.values<any>(on.Resources)) {
      if (resource.Type !== "AWS::Amplify::App") continue;
      if (!resource.Properties.EnvironmentVariables) continue;
      resource.Properties.EnvironmentVariables = resource.Properties.EnvironmentVariables.filter((variable: any) => variable.Name !== PERMISSIONS_BOUNDARY_ENV);
    }
    assert.deepEqual(on, off, site);
  }
});

test("a name that is empty, has a path or has a character IAM refuses fails validation and says so", () => {
  for (const bad of ["", "   ", "acme/boundary", "acme boundary", "arn:aws:iam::123456789012:policy/acme-news-boundary", "x".repeat(129), 7, null]) {
    const raw = example("shipped", (config) => (config.aws = { ...(config.aws ?? {}), permissionsBoundaryName: bad }));
    assert.throws(() => parseSiteConfig(raw), /aws\.permissionsBoundaryName/, JSON.stringify(bad));
  }
  assert.throws(() => parseSiteConfig(example("shipped", (config) => (config.aws = { ...config.aws, permissionsBoundaryName: undefined, permissionsBoundryName: NAME }))), /unknown|permissionsBoundryName/i);
  for (const good of [NAME, "a", "Acme_News+boundary=1,2.3@x"]) {
    assert.equal(parseSiteConfig(withBoundary("shipped", good)).aws?.permissionsBoundaryName, good);
  }
});
