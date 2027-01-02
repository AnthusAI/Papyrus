/**
 * The synth-time Lambda environment budget (amplify/lambda-environment-budget.ts) and the content-actions bundled settings that keep
 * structured settings out of the environment (amplify/functions/content-actions/resource.ts). Scenarios:
 * features/lambda-environment-budget.feature. Prints "lambda environment budget: ok" when every check passes.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { App, Fn, Stack } from "aws-cdk-lib";
import { Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import { contentActionsBundledSettings, CONTENT_ACTIONS_SETTINGS_FILE } from "../amplify/functions/content-actions/resource";
import { copySiteFiles, siteFilesContentHash } from "../amplify/functions/shared/python-bundle";
import {
  addLambdaEnvironmentBudgetCheck,
  DEPLOY_VALUE_ESTIMATE_BYTES,
  environmentSize,
  LAMBDA_ENVIRONMENT_BUDGET_BYTES,
  lambdaEnvironmentBudgetErrors,
} from "../amplify/lambda-environment-budget";
import { resolveReaderSteeringConfig } from "../amplify/plugins/reader-steering/config";
import { readerSnapshotSettings, readerSteeringPlugin } from "../amplify/plugins/reader-steering/papyrus.plugin";

// Sizes: every name plus value, exact for text, estimated for what CloudFormation fills in.
assert.deepEqual(environmentSize({ A: "12345", BB: "é" }), {
  total: 1 + 5 + 2 + 2,
  entries: [{ name: "A", bytes: 6, estimated: false }, { name: "BB", bytes: 4, estimated: false }],
});
assert.equal(environmentSize({ T: { Ref: "referencetoStackDeadLetterQueue89630E61Ref" } }).total, 1 + DEPLOY_VALUE_ESTIMATE_BYTES.url, "a queue's Ref is its URL");
assert.equal(environmentSize({ T: { "Fn::GetAtt": ["Nested", "Outputs.ItemTableArn"] } }).total, 1 + DEPLOY_VALUE_ESTIMATE_BYTES.arn);
assert.equal(environmentSize({ T: { Ref: "SomeBucketCB96CD22" } }).total, 1 + DEPLOY_VALUE_ESTIMATE_BYTES.name);
assert.equal(environmentSize({ T: { "Fn::Select": [1, { "Fn::Split": ["/", "x"] }] } }).total, 1 + DEPLOY_VALUE_ESTIMATE_BYTES.modelTableName);
assert.equal(environmentSize({ T: { "Fn::Join": ["", ["https://cognito-idp.", { Ref: "AWS::Region" }, ".amazonaws.com/"]] } }).total, 1 + 20 + 9 + 15);

function stackWith(variables: Record<string, string>): { app: App; stack: Stack; fn: LambdaFunction } {
  const app = new App();
  const stack = new Stack(app, "Site", { env: { account: "123456789012", region: "us-east-1" } });
  const fn = new LambdaFunction(stack, "ContentActions", { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: Code.fromInline("def handler(e, c): pass"), environment: variables });
  return { app, stack, fn };
}

// Under the budget: no error, and the app synthesizes.
const small = stackWith({ PAPYRUS_SITE_BUCKET: "site-bucket", PAPYRUS_TABLE: "Item-abc-NONE" });
addLambdaEnvironmentBudgetCheck(small.stack);
assert.deepEqual(lambdaEnvironmentBudgetErrors(small.app), []);
small.app.synth();

// Over the budget: the synth fails and names the function and every variable, largest first.
const blob = JSON.stringify({ dimensions: Array.from({ length: 400 }, (_, index) => `dimension-${index}`) });
const large = stackWith({ PAPYRUS_SMALL: "x", PAPYRUS_SETTINGS_BLOB: blob });
large.fn.addEnvironment("PAPYRUS_TABLE_ARN", Fn.getAtt("Table", "Arn").toString());
addLambdaEnvironmentBudgetCheck(large.stack);
const [error, ...more] = lambdaEnvironmentBudgetErrors(large.app);
assert.equal(more.length, 0, "one function, one error");
assert.match(error, /Site\/ContentActions\/Resource/, "the error names the function");
assert.match(error, new RegExp(`over the ${LAMBDA_ENVIRONMENT_BUDGET_BYTES}-byte budget`));
assert.match(error, new RegExp(`PAPYRUS_SETTINGS_BLOB ${"PAPYRUS_SETTINGS_BLOB".length + blob.length}, PAPYRUS_TABLE_ARN \\d+ \\(estimated\\), PAPYRUS_SMALL 14\\.`), "largest first, estimates marked");
assert.throws(() => large.app.synth(), /PAPYRUS_SETTINGS_BLOB/, "the synth fails before anything is deployed");

// Variables a property override sets (Amplify's provided functions do) are counted too.
const overridden = stackWith({ PAPYRUS_SMALL: "x" });
(overridden.fn.node.defaultChild as unknown as { addPropertyOverride: (path: string, value: unknown) => void })
  .addPropertyOverride("Environment.Variables", { PAPYRUS_SMALL: "x", AMPLIFY_SSM_ENV_CONFIG: "y".repeat(LAMBDA_ENVIRONMENT_BUDGET_BYTES) });
assert.match(lambdaEnvironmentBudgetErrors(overridden.app)[0] ?? "", /AMPLIFY_SSM_ENV_CONFIG/, "an override's variables count");

// The bundled settings: plugin settings and the live prefixes go in papyrus_settings.json, nothing when there is nothing.
assert.equal(contentActionsBundledSettings([]), undefined, "no plugin settings and no list settings: no file");
const reader = resolveReaderSteeringConfig({ name: "reader-steering", dimensions: ["real", "useful"], computeRoleArn: "arn:aws:iam::123456789012:role/compute" });
const file = contentActionsBundledSettings([{ plugin: readerSteeringPlugin, config: reader }], { livePrefixes: ["conversations/"] });
assert.ok(file && "content" in file);
assert.equal(file.to, CONTENT_ACTIONS_SETTINGS_FILE);
assert.deepEqual(JSON.parse(file.content), { plugins: { "reader-steering": readerSnapshotSettings(reader) }, publication: { livePrefixes: ["conversations/"] } });

// A generated file is written into the bundle as it is, and its content moves the bundle hash.
const bundle = fs.mkdtempSync(path.join(os.tmpdir(), "papyrus-settings-bundle-"));
try {
  copySiteFiles(bundle, [file]);
  assert.equal(fs.readFileSync(path.join(bundle, CONTENT_ACTIONS_SETTINGS_FILE), "utf8"), file.content);
  assert.notEqual(siteFilesContentHash([file]), siteFilesContentHash([{ ...file, content: "{}\n" }]), "new settings, new bundle");
} finally {
  fs.rmSync(bundle, { recursive: true, force: true });
}

console.log("lambda environment budget: ok");
