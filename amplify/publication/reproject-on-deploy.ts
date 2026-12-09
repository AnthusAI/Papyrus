import { CustomResource, Duration, Stack } from "aws-cdk-lib";
import * as cloudwatch from "aws-cdk-lib/aws-cloudwatch";
import { PolicyStatement } from "aws-cdk-lib/aws-iam";
import * as lambda from "aws-cdk-lib/aws-lambda";
import { Provider } from "aws-cdk-lib/custom-resources";
import type { IConstruct } from "constructs";

export const REPROJECT_ON_DEPLOY_TIMEOUT_SECONDS = 900;
export const DEPLOY_RENDER_METRIC_NAMESPACE = "Papyrus/Projection";
export const DEPLOY_RENDER_DRIFT_METRIC_NAME = "DeployRenderDrift";
export const DEPLOY_RENDER_TASK = "deploy-render";
const FAILURE_MESSAGE_LIMIT = 600;
const RESULT_SUMMARY_LIMIT = 900;

/**
 * The deploy token of the post-deploy render. It is the fingerprint of everything the render reads (`renderFingerprint`), so CloudFormation sees identical
 * properties, and skips the resource, on a deploy that cannot change a page. With no fingerprint to give (a caller that has none) it is the old
 * per-build token: `job-<build id>`, else `time-<now>`.
 */
export function reprojectDeployToken(
  environment: Record<string, string | undefined>,
  fingerprint?: string,
  now: () => number = Date.now,
): string {
  if (fingerprint !== undefined && fingerprint !== "") return fingerprint;
  const buildJobId = (environment.AWS_JOB_ID ?? "").trim();
  return buildJobId !== "" ? `job-${buildJobId}` : `time-${now()}`;
}

/**
 * Runs inside the deploy: invokes the content-actions Lambda synchronously, so a render that cannot finish fails the
 * stack update (and with it the Amplify build) with the failure in the build log. The Lambda's result, which
 * includes the drift check and the Stories it could not render, is written to its log and returned as the resource's data.
 *
 * What fails the deploy and what does not:
 * - A Story whose own content cannot be rendered does not. The function skips it, renders the others and reports it
 *   (unrenderable in the result, and in the DeployRenderDrift count the alarm watches). One Story's markup must not
 *   hold a site's backend deploys hostage.
 * - A failure of the platform (the function crashes, storage fails, the projector is broken) does, as before: that is a
 *   bad deploy and the point of the resource is to catch it.
 * - A rollback never does. CloudFormation rolls back by running an Update with the previous properties; that Update renders
 *   nothing and succeeds, because a rollback that fails leaves the stack in UPDATE_ROLLBACK_FAILED and blocks every later deploy.
 *   A fingerprint is not ordered, so a rollback is recognised by the state of the stack that is running it: while it rolls
 *   back, its status is UPDATE_ROLLBACK_IN_PROGRESS (read with DescribeStacks). The old ordered tokens (`job-<n>`, `time-<ms>`)
 *   are still compared, which covers a rollback onto one of them (the first deploy after the fingerprint was introduced) when
 *   the status cannot be read. A change from `job-<n>` to a fingerprint is never a rollback by token.
 * - Delete never does.
 */
export const DEPLOY_RENDER_HANDLER_SOURCE = `
const { LambdaClient, InvokeCommand } = require("@aws-sdk/client-lambda");
const { CloudFormationClient, DescribeStacksCommand } = require("@aws-sdk/client-cloudformation");

// Only the ordered tokens of earlier releases are numbers; a fingerprint ("fp-" and hex) is never parsed as one.
function tokenParts(token) {
  const match = /^(job|time)-(\\d+)$/.exec(String(token || ""));
  return match ? { kind: match[1], number: Number(match[2]) } : null;
}

function isOrderedRollback(event) {
  if (event.RequestType !== "Update") return false;
  const now = tokenParts((event.ResourceProperties || {}).DeployToken);
  const before = tokenParts((event.OldResourceProperties || {}).DeployToken);
  return now !== null && before !== null && now.kind === before.kind && now.number < before.number;
}

function isRollbackStatus(status) {
  return /ROLLBACK/.test(String(status || "")) && /IN_PROGRESS$/.test(String(status || ""));
}

async function stackIsRollingBack(event) {
  try {
    const client = new CloudFormationClient({ maxAttempts: 3 });
    const response = await client.send(new DescribeStacksCommand({ StackName: event.StackId }));
    const status = ((response.Stacks || [])[0] || {}).StackStatus;
    console.log("deploy render: the stack status is " + status);
    return isRollbackStatus(status);
  } catch (error) {
    console.log("deploy render: the stack status could not be read (" + (error && error.message) + "); going by the tokens");
    return false;
  }
}

async function isRollback(event) {
  if (event.RequestType !== "Update") return false;
  if (isOrderedRollback(event)) return true;
  return stackIsRollingBack(event);
}

exports.isOrderedRollback = isOrderedRollback;
exports.isRollbackStatus = isRollbackStatus;
exports.isRollback = isRollback;
exports.handler = async (event) => {
  if (event.RequestType === "Delete") return { PhysicalResourceId: event.PhysicalResourceId };
  const properties = event.ResourceProperties;
  const physicalId = "reproject-" + properties.DeployToken;
  if (await isRollback(event)) {
    console.log("deploy render skipped: this update is a rollback to " + properties.DeployToken);
    return { PhysicalResourceId: physicalId, Data: { Result: "skipped: rollback" } };
  }
  const client = new LambdaClient({ maxAttempts: 1 });
  const response = await client.send(new InvokeCommand({
    FunctionName: properties.FunctionName,
    InvocationType: "RequestResponse",
    Payload: JSON.stringify({ projectionTask: { task: properties.Task, deployToken: properties.DeployToken } }),
  }));
  const text = Buffer.from(response.Payload || []).toString("utf8");
  console.log("deploy render result: " + text);
  if (response.FunctionError) {
    throw new Error("The post-deploy render failed (" + response.FunctionError + "): " + text.slice(0, ${FAILURE_MESSAGE_LIMIT}));
  }
  return { PhysicalResourceId: physicalId, Data: { Result: text.slice(0, ${RESULT_SUMMARY_LIMIT}) } };
};
`;

/**
 * Renders every published page after a backend deploy that could change a page, and checks the site store for drift (a dry run: nothing is
 * deleted, except the pages the render proves nothing writes any more). The token is a property, a fingerprint of the render's inputs, so CloudFormation
 * runs the resource again exactly when one of them changed. No property may change on a deploy that changes none of them.
 */
export function addReprojectOnDeploy(
  stack: Stack,
  contentActions: lambda.IFunction,
  deployToken: string,
  options: { after?: IConstruct[] } = {},
): CustomResource {
  const handler = new lambda.Function(stack, "DeployRenderHandler", {
    runtime: lambda.Runtime.NODEJS_20_X,
    handler: "index.handler",
    code: lambda.Code.fromInline(DEPLOY_RENDER_HANDLER_SOURCE),
    timeout: Duration.seconds(REPROJECT_ON_DEPLOY_TIMEOUT_SECONDS),
    description: "Starts the post-deploy render of the site and fails the deploy if it cannot finish.",
  });
  handler.addToRolePolicy(new PolicyStatement({ actions: ["lambda:InvokeFunction"], resources: [contentActions.functionArn] }));
  // Read-only: the handler asks its own stack whether it is rolling back (a fingerprint has no order to tell).
  handler.addToRolePolicy(new PolicyStatement({ actions: ["cloudformation:DescribeStacks"], resources: [stack.stackId] }));
  const provider = new Provider(stack, "DeployRenderProvider", { onEventHandler: handler });
  new cloudwatch.Alarm(stack, "DeployRenderDriftAlarm", {
    metric: new cloudwatch.Metric({
      namespace: DEPLOY_RENDER_METRIC_NAMESPACE,
      metricName: DEPLOY_RENDER_DRIFT_METRIC_NAME,
      dimensionsMap: { FunctionName: contentActions.functionName },
      statistic: "Maximum",
      period: Duration.days(1),
    }),
    evaluationPeriods: 1,
    threshold: 1,
    comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
    treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    alarmDescription:
      "The last post-deploy render found drift between the published content and the site store (stale pages, orphan pages or redirects). Nothing was deleted; run papyrus system pages project --reconcile to repair.",
  });
  const render = new CustomResource(stack, "ReprojectOnDeploy", {
    serviceToken: provider.serviceToken,
    properties: { FunctionName: contentActions.functionName, Task: DEPLOY_RENDER_TASK, DeployToken: deployToken },
  });
  // New redirects and pages never go live before the edge function that serves them (an id address needs the new function).
  for (const construct of options.after ?? []) {
    render.node.addDependency(construct);
  }
  return render;
}
