// Computes the deploy token of the post-deploy render for a described site, and the properties the render's custom resource gets with it.
// Usage: tsx scripts/render-fingerprint-probe.ts '<json: {code, files: {path: text}, publication, plugins, environment, sharedTier?, buildId?}>'
// Prints {token, properties}. The files are written into a fresh directory and bundled as the site's files, as the site backend does.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { App, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import * as lambda from "aws-cdk-lib/aws-lambda";
import { renderFingerprint } from "../amplify/publication/render-fingerprint";
import { addReprojectOnDeploy, reprojectDeployToken } from "../amplify/publication/reproject-on-deploy";

const input = JSON.parse(process.argv[2] ?? "{}");
const directory = fs.mkdtempSync(path.join(os.tmpdir(), "render-fingerprint-"));
try {
  for (const [relative, text] of Object.entries(input.files ?? {})) {
    fs.mkdirSync(path.dirname(path.join(directory, relative)), { recursive: true });
    fs.writeFileSync(path.join(directory, relative), String(text));
  }
  const fingerprint = renderFingerprint({
    code: input.code ?? "code",
    siteFiles: [{ from: directory, to: "site_static" }],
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
