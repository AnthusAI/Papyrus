/**
 * Prints, as JSON, what the two functions that touch Story pictures may do in the storage bucket (PPY-c0f89e): the hosted tools function (which must hold no write) and the image
 * function (which holds PutObject on `media/assets/*`). It builds both from the real wiring in an empty stack, so the answer is what the deploy would grant. Used by
 * features_backend/stories/image-apply-signed-in.feature and asserted by test-mcp-tools-infra.ts and test-image-service-backend.ts.
 */
import { App, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { Bucket } from "aws-cdk-lib/aws-s3";
import { Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import { addMcpTools } from "../amplify/mcp-tools/resource";
import { wireImageService } from "../amplify/functions/image-service/wire";

type Statement = { actions: string[]; resources: string[] };

function storageStatements(template: Template): Statement[] {
  const statements = Object.values(template.findResources("AWS::IAM::Policy")).flatMap((policy: any) => policy.Properties.PolicyDocument.Statement as any[]);
  return statements
    .map((statement) => ({ actions: [statement.Action].flat().map(String), resources: [statement.Resource].flat().map((resource) => JSON.stringify(resource)) }))
    .filter((statement) => statement.actions.some((action) => action.startsWith("s3:")));
}

export function toolsFunctionStorage(): Statement[] {
  const stack = new Stack(new App(), "Tools", { env: { account: "123456789012", region: "us-east-1" } });
  addMcpTools(stack, { origin: "https://cms.example", invokerRoleArn: "arn:aws:iam::123456789012:role/site-compute" },
    { endpoint: "https://graphql.example/graphql", tenant: "news", publication: "", systemReads: {
      cmsAppId: "cms1", cmsBranch: "main", stagingEnabled: false, tenant: "news", siteBucketName: "site-bucket", siteBucketArn: "arn:aws:s3:::site-bucket",
      siteConfig: { publication: "news.example", tenant: "news", tenancyMode: "dedicated", cmsAppId: "cms1", branch: "main", papyrusVersion: "1.0.0", mcp: { referenceDecisions: false, storyDrafts: true, storyPublishRequests: false } } } },
    Code.fromInline("def handler(event, context): pass"));
  return storageStatements(Template.fromStack(stack));
}

export function imageFunctionStorage(): Statement[] {
  const stack = new Stack(new App(), "Image", { env: { account: "123456789012", region: "us-east-1" } });
  const lambda = new LambdaFunction(stack, "ImageService", { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: Code.fromInline("def handler(event, context): pass") });
  const bucket = new Bucket(stack, "Storage", { bucketName: "storage-bucket" });
  wireImageService({ imageService: { resources: { lambda } }, data: { resources: { cfnResources: { cfnGraphqlApi: { attrGraphQlUrl: "https://graphql.example/graphql" } } } }, storage: { resources: { bucket } } });
  return storageStatements(Template.fromStack(stack)).filter((statement) => statement.resources.some((resource) => resource.includes("storage-bucket") || resource.includes("Storage")));
}

if (process.argv[1]?.endsWith("picture-storage-grants.ts")) console.log(JSON.stringify({ tools: toolsFunctionStorage(), image: imageFunctionStorage() }));
