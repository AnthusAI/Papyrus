// Computes the deploy token of the post-deploy render for a described site, and the properties the render's custom resource gets with it.
// Usage: tsx scripts/render-fingerprint-probe.ts '<json: {code | release, files: {path: text}, publication, plugins, environment, sharedTier?, buildId?}>'
// `release` ({version, code, shipHash?}) stands for a published Papyrus package a consumer site builds in package mode: a checkout whose deploy render runs `code`,
// packaged at `version` with the render-code hash shipped in it (unless shipHash is false), and the code part of the fingerprint is read from that package.
// Prints {token, properties}. The files are written into a fresh directory and bundled as the site's files, as the site backend does.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { App, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import * as lambda from "aws-cdk-lib/aws-lambda";
import { bundleCodeFingerprint } from "../amplify/functions/shared/python-bundle";
import { CONTENT_ACTIONS_RENDER_INPUTS, renderCodeHashDocument, renderCodeHashPath } from "../amplify/functions/shared/render-code-hash.mjs";
import { renderFingerprint } from "../amplify/publication/render-fingerprint";
import { addReprojectOnDeploy, reprojectDeployToken } from "../amplify/publication/reproject-on-deploy";

const input = JSON.parse(process.argv[2] ?? "{}");
const directory = fs.mkdtempSync(path.join(os.tmpdir(), "render-fingerprint-"));
try {
  for (const [relative, text] of Object.entries(input.files ?? {})) {
    fs.mkdirSync(path.dirname(path.join(directory, "site", relative)), { recursive: true });
    fs.writeFileSync(path.join(directory, "site", relative), String(text));
  }
  let code: string = input.code ?? "code";
  if (input.release !== undefined) {
    const checkout = path.join(directory, "checkout");
    const pkg = path.join(directory, "package");
    // A small Papyrus checkout: the handler's deploy render calls the render entry module, which imports `render`; `commands` is a module the render never imports.
    // `release.code` is a line of the deploy render's own function in the handler; `release.files` ({path under src: text}) adds or replaces modules.
    for (const [relative, text] of Object.entries({
      "amplify/functions/content-actions/handler.py": `from papyrus_content.projection.deploy_render import deploy_render\nfrom papyrus_content.commands import run_command\n\n\ndef run_deploy_render(client):\n    ${input.release.code}\n    return deploy_render(client)\n\n\ndef run_other_task(client):\n    return run_command(client)\n`,
      "amplify/functions/content-actions/requirements.txt": "PyYAML\n",
      "src/papyrus_content/__init__.py": "",
      "src/papyrus_content/projection/__init__.py": "",
      "src/papyrus_content/projection/deploy_render.py": "from ..render import render\n\n\ndef deploy_render(client):\n    return render(client)\n",
      "src/papyrus_content/render.py": "def render(client):\n    return 1\n",
      "src/papyrus_content/commands.py": "def run_command(client):\n    return 1\n",
      "src/papyrus_knowledge_query/__init__.py": "",
      ...Object.fromEntries(Object.entries((input.release.files ?? {}) as Record<string, string>).map(([name, text]) => [`src/${name}`, text])),
    })) {
      fs.mkdirSync(path.dirname(path.join(checkout, relative)), { recursive: true });
      fs.writeFileSync(path.join(checkout, relative), String(text));
    }
    fs.mkdirSync(pkg, { recursive: true });
    fs.writeFileSync(path.join(pkg, "package.json"), JSON.stringify({ version: input.release.version }));
    if (input.release.shipHash !== false) {
      fs.mkdirSync(path.dirname(renderCodeHashPath(pkg)), { recursive: true });
      fs.writeFileSync(renderCodeHashPath(pkg), renderCodeHashDocument(checkout));
    }
    code = bundleCodeFingerprint({ ...CONTENT_ACTIONS_RENDER_INPUTS, requirements: ["PyYAML"] }, { root: pkg, packageMode: true, ...(input.release.shipHash === false ? { pipSpec: `papyrus-newsroom==${input.release.version}` } : {}) });
  }
  const fingerprint = renderFingerprint({
    code,
    siteFiles: [{ from: path.join(directory, "site"), to: "site_static" }],
    publication: input.publication ?? { kind: "s3-projection" },
    plugins: input.plugins ?? [],
    sharedTier: input.sharedTier === true,
    environment: input.environment ?? {},
  });
  // Each build has its own id; the token must not depend on it.
  const token = reprojectDeployToken({ AWS_JOB_ID: String(input.buildId ?? "1") }, fingerprint);
  const app = new App();
  const env = { account: "123456789012", region: "us-east-1" };
  const owner = new Stack(app, "Owner", { env });
  const stack = new Stack(app, "Render", { env });
  const contentActions = new lambda.Function(owner, "ContentActions", {
    runtime: lambda.Runtime.PYTHON_3_12,
    handler: "handler.handler",
    code: lambda.Code.fromInline("def handler(event, context):\n    return {}\n"),
  });
  addReprojectOnDeploy(stack, contentActions, token);
  const resources = Object.values(Template.fromStack(stack).findResources("AWS::CloudFormation::CustomResource")) as Array<{ Properties: Record<string, unknown> }>;
  const { ServiceToken, ...properties } = resources[0].Properties;
  console.log(JSON.stringify({ token, properties }));
} finally {
  fs.rmSync(directory, { recursive: true, force: true });
}
