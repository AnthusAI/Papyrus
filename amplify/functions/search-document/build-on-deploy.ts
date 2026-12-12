import { CustomResource, Duration, Stack } from "aws-cdk-lib";
import { Effect, Policy, PolicyStatement } from "aws-cdk-lib/aws-iam";
import { CfnFunction, Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import type { IBucket } from "aws-cdk-lib/aws-s3";
import { Provider } from "aws-cdk-lib/custom-resources";
import { SEARCH_DOCUMENT_PREFIX } from "./wire";

/** The content-actions task that asks whether the document is built and starts the build when it is not (src/papyrus_content/search_document/ensure.py). */
export const SEARCH_DOCUMENT_ENSURE_TASK = "search-document-ensure";
/** A rebuild of a site's Stories and References reads far more than one request's time; the build task runs in the background with the function's longest timeout. */
export const SEARCH_DOCUMENT_BUILD_TIMEOUT_SECONDS = 900;
const RESULT_SUMMARY_LIMIT = 900;

/**
 * Runs inside the deploy, once for the document (the resource's properties never change, so CloudFormation creates it at the deploy that wires the document and leaves it
 * alone after): asks content-actions whether `search/v1/built.json` exists and, when it does not, starts the same rebuild as `papyrus system search-document rebuild --write`
 * in the background. The document is derived data, so this never fails the deploy: a failure is logged with the command that does the same by hand.
 */
export const SEARCH_DOCUMENT_ENSURE_HANDLER_SOURCE = `
const { LambdaClient, InvokeCommand } = require("@aws-sdk/client-lambda");

exports.handler = async (event) => {
  const properties = event.ResourceProperties || {};
  const physicalId = "search-document-" + properties.Token;
  if (event.RequestType === "Delete") return { PhysicalResourceId: event.PhysicalResourceId || physicalId };
  let result;
  try {
    const client = new LambdaClient({ maxAttempts: 1 });
    const response = await client.send(new InvokeCommand({
      FunctionName: properties.FunctionName,
      InvocationType: "RequestResponse",
      Payload: JSON.stringify({ projectionTask: { task: properties.Task } }),
    }));
    result = Buffer.from(response.Payload || []).toString("utf8");
    if (response.FunctionError) result = "the check failed (" + response.FunctionError + "): " + result;
  } catch (error) {
    result = "the check could not run (" + (error && error.message) + ")";
  }
  console.log("search document: " + result + ". If the document stays unbuilt, run: papyrus --auth iam system search-document rebuild --write");
  return { PhysicalResourceId: physicalId, Data: { Result: String(result).slice(0, ${RESULT_SUMMARY_LIMIT}) } };
};
`;

/**
 * What the post-deploy step needs on the content-actions function: the right to read and write `search/v1/` (and to list that prefix only, so a missing marker answers
 * 404), the right to start the build as an asynchronous invocation of itself, and a timeout long enough to build. No variable: the document lives in the site's storage
 * bucket, whose name content-actions already holds (`PAPYRUS_MEDIA_BUCKET_NAME`), and a second copy of that name pushed Shipped's environment over its budget on 6.7.2.
 */
export function allowSearchDocumentBuild(contentActions: LambdaFunction, bucket: Pick<IBucket, "bucketArn">): void {
  contentActions.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:GetObject", "s3:PutObject"], resources: [`${bucket.bucketArn}/${SEARCH_DOCUMENT_PREFIX}*`] }));
  contentActions.addToRolePolicy(
    new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:ListBucket"], resources: [bucket.bucketArn], conditions: { StringLike: { "s3:prefix": [`${SEARCH_DOCUMENT_PREFIX}*`] } } }),
  );
  // A policy of its own, as the projection retries have: the function's role names the function's ARN, which a statement on the role itself would make a cycle.
  new Policy(Stack.of(contentActions), "ContentActionsSearchDocumentSelfInvoke", {
    statements: [new PolicyStatement({ actions: ["lambda:InvokeFunction"], resources: [contentActions.functionArn] })],
    roles: [contentActions.role!],
  });
  (contentActions.node.defaultChild as CfnFunction).timeout = SEARCH_DOCUMENT_BUILD_TIMEOUT_SECONDS;
}

export function addSearchDocumentOnDeploy(stack: Stack, contentActions: LambdaFunction, options: { bundledCode?: Code } = {}): CustomResource {
  const handler = new LambdaFunction(stack, "SearchDocumentEnsureHandler", {
    runtime: Runtime.NODEJS_20_X,
    handler: "index.handler",
    code: options.bundledCode ?? Code.fromInline(SEARCH_DOCUMENT_ENSURE_HANDLER_SOURCE),
    timeout: Duration.seconds(60),
    description: "After a deploy, builds the site's search document in the background if it was never built.",
  });
  handler.addToRolePolicy(new PolicyStatement({ actions: ["lambda:InvokeFunction"], resources: [contentActions.functionArn] }));
  const provider = new Provider(stack, "SearchDocumentEnsureProvider", { onEventHandler: handler });
  return new CustomResource(stack, "SearchDocumentOnDeploy", {
    serviceToken: provider.serviceToken,
    properties: { FunctionName: contentActions.functionName, Task: SEARCH_DOCUMENT_ENSURE_TASK, Token: SEARCH_DOCUMENT_PREFIX },
  });
}
