/**
 * Synthesizes one stack with one function whose environment the caller gives, with the Lambda environment budget check on, and
 * prints what happened as JSON. Used by features_backend/platform/lambda-environment-budget.feature.
 *
 *   tsx scripts/lambda-environment-budget-probe.mts '<spec-json>'
 *   tsx scripts/lambda-environment-budget-probe.mts --templates <cdk-out-dir>
 *
 * With --templates it measures every function in the synthesized templates instead: [{ template, function, total, entries }].
 * spec: { variables: { NAME: value }, override?: { NAME: value } }. A value is text, or `{ "arn": "<logical id>" }` for a deploy-time ARN.
 * `override` sets Environment.Variables as a property override, the way Amplify's provided functions do.
 * Prints { synthesized, errors, size, budget, limit }.
 */
import { App, Fn, Stack } from "aws-cdk-lib";
import { CfnFunction, Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import {
  addLambdaEnvironmentBudgetCheck,
  environmentSize,
  LAMBDA_ENVIRONMENT_BUDGET_BYTES,
  LAMBDA_ENVIRONMENT_LIMIT_BYTES,
  lambdaEnvironmentBudgetErrors,
} from "../amplify/lambda-environment-budget";

if (process.argv[2] === "--templates") {
  const fs = await import("node:fs");
  const path = await import("node:path");
  const directory = process.argv[3] ?? "";
  const measured = fs.readdirSync(directory).filter((name) => name.endsWith(".template.json")).flatMap((name) => {
    const template = JSON.parse(fs.readFileSync(path.join(directory, name), "utf8")) as { Resources?: Record<string, { Type: string; Properties?: { Environment?: { Variables?: Record<string, unknown> } } }> };
    return Object.entries(template.Resources ?? {}).filter(([, resource]) => resource.Type === "AWS::Lambda::Function")
      .map(([logicalId, resource]) => ({ template: name, function: logicalId, ...environmentSize(resource.Properties?.Environment?.Variables ?? {}) }));
  });
  console.log(JSON.stringify(measured));
  process.exit(0);
}

type Value = string | { arn: string };
const spec = JSON.parse(process.argv[2] ?? "{}") as { variables?: Record<string, Value>; override?: Record<string, Value> };
const valueOf = (value: Value): string => (typeof value === "string" ? value : Fn.getAtt(value.arn, "Arn").toString());

const app = new App();
const stack = new Stack(app, "Site", { env: { account: "123456789012", region: "us-east-1" } });
const fn = new LambdaFunction(stack, "ContentActions", { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: Code.fromInline("def handler(e, c): pass") });
for (const [name, value] of Object.entries(spec.variables ?? {})) fn.addEnvironment(name, valueOf(value));
const cfn = fn.node.defaultChild as CfnFunction;
if (spec.override) cfn.addPropertyOverride("Environment.Variables", Object.fromEntries(Object.entries(spec.override).map(([name, value]) => [name, valueOf(value)])));
addLambdaEnvironmentBudgetCheck(stack);

const errors = lambdaEnvironmentBudgetErrors(app);
let synthesized = true;
let synthError = "";
try {
  app.synth();
} catch (error) {
  synthesized = false;
  synthError = error instanceof Error ? error.message : String(error);
}
const rendered = stack.resolve(cfn._toCloudFormation()) as { Resources: Record<string, { Properties: { Environment?: { Variables?: Record<string, unknown> } } }> };
const variables = Object.values(rendered.Resources)[0]?.Properties.Environment?.Variables ?? {};
console.log(JSON.stringify({ synthesized, synthError, errors, size: environmentSize(variables), budget: LAMBDA_ENVIRONMENT_BUDGET_BYTES, limit: LAMBDA_ENVIRONMENT_LIMIT_BYTES }));
