/**
 * The search document's infrastructure (PPY-388a28): the stream consumer, its Item mapping and grants, the relay from the word index's consumer, the tools function's
 * read grant and memory, and the storage rule that lets the signed-in command line read the document. Synthesized with a stand-in backend: a dependency cycle between
 * the stacks fails the synth.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import { App, Stack } from "aws-cdk-lib";
import { Match, Template } from "aws-cdk-lib/assertions";
import { Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import * as s3 from "aws-cdk-lib/aws-s3";
import { MAX_STREAM_READERS } from "../amplify/agents/stream-readers";
import { addMcpTools, mcpToolsOutput } from "../amplify/mcp-tools/resource";
import { addSearchDocumentOnDeploy, allowSearchDocumentBuild, SEARCH_DOCUMENT_BUILD_TIMEOUT_SECONDS, SEARCH_DOCUMENT_ENSURE_HANDLER_SOURCE, SEARCH_DOCUMENT_ENSURE_TASK } from "../amplify/functions/search-document/build-on-deploy";
import {
  allowStoryLeadsRead,
  allowSearchDocumentRead,
  allowTopicRunsAccess,
  allowSearchDocumentRelay,
  ITEM_STREAM_READERS,
  ITEM_STREAM_READERS_WITHOUT_FEEDS,
  itemStreamPlan,
  SEARCH_DOCUMENT_API_FIELDS,
  SEARCH_DOCUMENT_BUCKET_ENV,
  SEARCH_DOCUMENT_FUNCTION_ENV,
  SEARCH_DOCUMENT_RELAY_STREAMS_ENV,
  searchDocumentFunctionName,
  SYSTEM_ITEM_TYPES,
  wireSearchDocument,
} from "../amplify/functions/search-document/wire";

const env = { account: "123456789012", region: "us-east-1" };
const app = new App();
const dataStack = new Stack(app, "data", { env });
const storageStack = new Stack(app, "storage", { env });
const bucket = new s3.Bucket(storageStack, "Media");
const inline = Code.fromInline("def handler(event, context): return {}");
const wordIndexConsumer = new LambdaFunction(new Stack(app, "reference-word-stream", { env }), "Consumer", { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: inline });
const referenceStream = "arn:aws:dynamodb:us-east-1:123456789012:table/Reference-abc-NONE/stream/2026-12-07T00:00:00.000";
const itemStream = "arn:aws:dynamodb:us-east-1:123456789012:table/Item-abc-NONE/stream/2026-12-07T00:00:00.000";
const backend = { createStack: (name: string) => new Stack(app, name, { env }) };

// The Item stream: this function and the Item change feed, two readers, the most there should be.
assert.deepEqual([...ITEM_STREAM_READERS], ["item-change-feed", "search-document"]);
assert.ok(ITEM_STREAM_READERS.length <= MAX_STREAM_READERS);
assert.deepEqual([...ITEM_STREAM_READERS_WITHOUT_FEEDS], ["story-activity", "search-document"]);
assert.ok(ITEM_STREAM_READERS_WITHOUT_FEEDS.length <= MAX_STREAM_READERS);

// Every site gets the Item stream and the search document, whatever its tenancy, agents flag and tenant id; only the feeds need both and a dedicated stack; the first deploy
// gets neither (PPY-27f8fb, PPY-a1861c).
const plan = (agentsEnabled: boolean, tenancyMode: string, tenantId: string, bootstrapStage = false) => itemStreamPlan({ agentsEnabled, tenancyMode, tenantId, bootstrapStage });
assert.deepEqual(plan(false, "dedicated", ""), { feedsRun: false, searchDocument: true, itemStream: true }, "a Shipped-like site: agents off, no tenant id");
assert.deepEqual(plan(true, "dedicated", "mom"), { feedsRun: true, searchDocument: true, itemStream: true }, "a MoM-like site");
assert.deepEqual(plan(true, "dedicated", ""), { feedsRun: false, searchDocument: true, itemStream: true });
assert.deepEqual(plan(false, "dedicated", "t"), { feedsRun: false, searchDocument: true, itemStream: true });
assert.deepEqual(plan(true, "dedicated", "mom", true), { feedsRun: false, searchDocument: false, itemStream: false }, "the bootstrap deploy leaves both out; the next deploy adds them");
assert.deepEqual(plan(true, "shared", "t"), { feedsRun: false, searchDocument: true, itemStream: true }, "a shared stack keeps one document per tenant; it runs no feeds");
assert.deepEqual(plan(false, "shared", ""), { feedsRun: false, searchDocument: true, itemStream: true });
assert.deepEqual(plan(true, "shared", "", true), { feedsRun: false, searchDocument: false, itemStream: false }, "the shared bootstrap create stays inside its resource limit");

// The function is named from the brand id, literally, so the word index's consumer names it without a reference into the other stack.
assert.equal(searchDocumentFunctionName("Papyrus Test_Site"), "papyrus-papyrus-test-site-search-document");
assert.throws(() => searchDocumentFunctionName("***"), /brand id/);

const search = wireSearchDocument(backend, {
  brandId: "test-site",
  tenantId: "tenant-one",
  bucketName: bucket.bucketName,
  bucketArn: bucket.bucketArn,
  itemStreamArn: itemStream,
  apiId: "api123",
  graphqlUrl: "https://graphql.example/graphql",
  bundledCode: inline,
});
allowSearchDocumentRelay(wordIndexConsumer, search.functionName, [referenceStream]);
const contentStack = new Stack(app, "content-actions", { env });
const contentActions = new LambdaFunction(contentStack, "ContentActions", { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: inline });
allowSearchDocumentBuild(contentActions, bucket);
const deployStack = new Stack(app, "search-document-build", { env });
addSearchDocumentOnDeploy(deployStack, contentActions);

// A site with no tenant id (Shipped-like, agents off): the consumer, its Item mapping and the tools function's bucket and read grant exist with an empty tenant id.
const noTenantApp = new App();
const noTenantBackend = { createStack: (name: string) => new Stack(noTenantApp, name, { env }) };
const noTenantStorage = new Stack(noTenantApp, "storage", { env });
const noTenantBucket = new s3.Bucket(noTenantStorage, "Media");
wireSearchDocument(noTenantBackend, { brandId: "shipped", tenantId: "", bucketName: noTenantBucket.bucketName, bucketArn: noTenantBucket.bucketArn, itemStreamArn: itemStream, apiId: "api456", graphqlUrl: "https://graphql.example/graphql", bundledCode: inline });
const noTenantToolsStack = new Stack(noTenantApp, "McpTools", { env });
const noTenantTools = addMcpTools(noTenantToolsStack, { origin: "https://cms.example", invokerRoleArn: "arn:aws:iam::123456789012:role/site-compute" }, { endpoint: "https://graphql.example/graphql", tenant: "", publication: "", singlePublication: false }, inline);
allowSearchDocumentRead(noTenantTools.fn, noTenantBucket, { removeStories: true });
allowStoryLeadsRead(noTenantTools.fn, noTenantBucket);
allowTopicRunsAccess(noTenantTools.fn, noTenantBucket);
const noTenantAssembly = noTenantApp.synth();
const noTenantConsumer = Template.fromJSON(noTenantAssembly.getStackByName("search-document").template);
noTenantConsumer.hasResourceProperties("AWS::Lambda::Function", { FunctionName: "papyrus-shipped-search-document", Environment: { Variables: { PAPYRUS_TENANT_ID: "", [SEARCH_DOCUMENT_BUCKET_ENV]: Match.anyValue() } } });
noTenantConsumer.hasResourceProperties("AWS::Lambda::EventSourceMapping", { EventSourceArn: itemStream, BatchSize: 100 });
const noTenantTools_ = Template.fromJSON(noTenantAssembly.getStackByName("McpTools").template);
noTenantTools_.hasResourceProperties("AWS::Lambda::Function", { Handler: "handler.handler", Environment: { Variables: { [SEARCH_DOCUMENT_BUCKET_ENV]: Match.anyValue() } } });
assert.ok(JSON.stringify(noTenantTools_.findResources("AWS::IAM::Policy")).includes("/search/v1/*"), "the tools function reads search/v1/ on a site with no tenant id");
// The day's story leads (PPY-92e946): the tools function reads the one object under ideas/leads/ and can write nothing there.
const packPolicies = JSON.stringify(noTenantTools_.findResources("AWS::IAM::Policy"));
assert.ok(packPolicies.includes("/ideas/leads/*"), "the tools function reads ideas/leads/");
assert.ok(!/"Action":"s3:PutObject"[^}]*ideas\/leads/.test(packPolicies), "and cannot write it");
// Topic analyses (PPY-db5dfc): the tools function reads and writes the objects under topics/ and nothing wider.
const topicPolicies = JSON.stringify(noTenantTools_.findResources("AWS::IAM::Policy"));
assert.ok(topicPolicies.includes("/topics/*"), "the tools function reads and writes topics/");

const toolsStack = new Stack(app, "McpTools", { env });
const tools = addMcpTools(toolsStack, { origin: "https://cms.example", invokerRoleArn: "arn:aws:iam::123456789012:role/site-compute" }, { endpoint: "https://graphql.example/graphql", tenant: "tenant-one", publication: "", singlePublication: true }, inline);
allowSearchDocumentRead(tools.fn, bucket, { removeStories: true });
const assembly = app.synth(); // throws on a dependency cycle between stacks

const stack = (name: string): Template => Template.fromJSON(assembly.getStackByName(name).template);
const consumer = stack("search-document");

// The function: arm64 Python, 60 seconds, 512 MB, named, with the tenant and bucket.
consumer.hasResourceProperties("AWS::Lambda::Function", {
  FunctionName: "papyrus-test-site-search-document",
  MemorySize: 512,
  Timeout: 60,
  Architectures: ["arm64"],
  Environment: { Variables: { PAPYRUS_TENANT_ID: "tenant-one", [SEARCH_DOCUMENT_BUCKET_ENV]: Match.anyValue(), PAPYRUS_GRAPHQL_AUTH: "iam" } },
});
assert.equal(search.functionName, "papyrus-test-site-search-document");

// The Item mapping: batches of 100 with a 5 second window, partial failures reported, and the two filters (a Story's change; a Story's deletion).
consumer.hasResourceProperties("AWS::Lambda::EventSourceMapping", {
  EventSourceArn: itemStream,
  BatchSize: 100,
  MaximumBatchingWindowInSeconds: 5,
  MaximumRetryAttempts: 5,
  FunctionResponseTypes: ["ReportBatchItemFailures"],
  StartingPosition: "LATEST",
});
const mapping = Object.values(consumer.findResources("AWS::Lambda::EventSourceMapping"))[0] as { Properties: { FilterCriteria: { Filters: Array<{ Pattern: string }> } } };
const patterns = mapping.Properties.FilterCriteria.Filters.map((filter) => JSON.parse(filter.Pattern));
assert.equal(patterns.length, 2);
assert.deepEqual(patterns[0].eventName, ["INSERT", "MODIFY"]);
assert.deepEqual(patterns[1].eventName, ["REMOVE"]);
assert.deepEqual(patterns[0].dynamodb.NewImage.type.S, [{ "anything-but": SYSTEM_ITEM_TYPES }]);
assert.deepEqual(patterns[1].dynamodb.OldImage.type.S, [{ "anything-but": SYSTEM_ITEM_TYPES }]);
assert.equal(Object.keys(consumer.findResources("AWS::Lambda::EventSourceMapping")).length, 1, "the Reference stream gets no mapping: its batches arrive through the word index's consumer");

// S3: the consumer reads and writes only `search/v1/*`, lists only that prefix, and reads the captured texts.
const consumerPolicy = JSON.stringify(consumer.findResources("AWS::IAM::Policy"));
const statements = (Object.values(consumer.findResources("AWS::IAM::Policy")) as Array<{ Properties: { PolicyDocument: { Statement: Array<Record<string, unknown>> } } }>)
  .flatMap((policy) => policy.Properties.PolicyDocument.Statement);
const s3Statements = statements.filter((statement) => [statement.Action].flat().some((action) => String(action).startsWith("s3:")));
for (const statement of s3Statements) {
  const text = JSON.stringify(statement.Resource);
  if (statement.Action === "s3:ListBucket") assert.ok(JSON.stringify(statement.Condition).includes("search/v1/*"), "listing is limited to the document's prefix");
  else assert.ok(text.includes("/search/v1/*") || text.includes("/newsroom/payloads/*"), `an S3 grant outside the document and the captured texts: ${text}`);
}
assert.ok(s3Statements.some((statement) => JSON.stringify(statement.Action) === JSON.stringify(["s3:GetObject", "s3:PutObject"])));
for (const forbidden of ["s3:*", "s3:DeleteObject", "dynamodb:Scan", "dynamodb:Query", "dynamodb:PutItem", "dynamodb:*"]) assert.ok(!consumerPolicy.includes(forbidden), `the consumer must not hold ${forbidden}`);
for (const field of SEARCH_DOCUMENT_API_FIELDS) assert.ok(consumerPolicy.includes(`apis/api123/types/${field}`), field);
assert.ok(consumerPolicy.includes("dynamodb:GetRecords"));

// The relay: the word index's consumer is told the function and the Reference stream, and may invoke that one function.
const relay = stack("reference-word-stream");
relay.hasResourceProperties("AWS::Lambda::Function", {
  Environment: { Variables: { [SEARCH_DOCUMENT_FUNCTION_ENV]: "papyrus-test-site-search-document", [SEARCH_DOCUMENT_RELAY_STREAMS_ENV]: JSON.stringify([referenceStream]) } },
});
const relayStatements = (Object.values(relay.findResources("AWS::IAM::Policy")) as Array<{ Properties: { PolicyDocument: { Statement: Array<Record<string, unknown>> } } }>)
  .flatMap((policy) => policy.Properties.PolicyDocument.Statement);
const invokes = relayStatements.filter((statement) => statement.Action === "lambda:InvokeFunction");
assert.equal(invokes.length, 1);
assert.ok(JSON.stringify(invokes[0].Resource).includes("function:papyrus-test-site-search-document"), "the invoke grant names the one function, by its literal name");

// The tools function: 1769 MB (a full CPU for the import checks) for the entries it holds, the bucket in its environment, read on `search/v1/*` and write on the Stories' shards only.
const toolsTemplate = stack("McpTools");
toolsTemplate.hasResourceProperties("AWS::Lambda::Function", { Handler: "handler.handler", MemorySize: 1769, Environment: { Variables: { [SEARCH_DOCUMENT_BUCKET_ENV]: Match.anyValue() } } });
const toolsStatements = (Object.values(toolsTemplate.findResources("AWS::IAM::Policy")) as Array<{ Properties: { PolicyDocument: { Statement: Array<Record<string, unknown>> } } }>)
  .flatMap((policy) => policy.Properties.PolicyDocument.Statement);
const toolsS3 = toolsStatements.filter((statement) => [statement.Action].flat().some((action) => String(action).startsWith("s3:")));
assert.ok(toolsS3.some((statement) => statement.Action === "s3:GetObject" && JSON.stringify(statement.Resource).includes("/search/v1/*")));
assert.ok(toolsS3.some((statement) => statement.Action === "s3:ListBucket" && JSON.stringify(statement.Condition).includes("search/v1/*")), "a missing shard must answer 404, not 403");
const puts = toolsS3.filter((statement) => statement.Action === "s3:PutObject");
assert.equal(puts.length, 1);
assert.ok(JSON.stringify(puts[0].Resource).includes("/search/v1/stories/*") && !JSON.stringify(puts[0].Resource).includes("/search/v1/*\""), "the tools function writes only the Stories' shards");

// The post-deploy step: content-actions gets the document's prefix, the right to start the build as itself and a timeout to build in; one resource asks for it. It gets no
// variable: the document lives in the storage bucket, whose name content-actions already holds (PAPYRUS_MEDIA_BUCKET_NAME), and its environment is near the 4 KB cap.
const contentTemplate = Template.fromStack(contentStack);
contentTemplate.hasResourceProperties("AWS::Lambda::Function", { Handler: "handler.handler", Timeout: SEARCH_DOCUMENT_BUILD_TIMEOUT_SECONDS });
for (const fn of Object.values(contentTemplate.findResources("AWS::Lambda::Function")) as Array<{ Properties: { Environment?: { Variables?: Record<string, unknown> } } }>) {
  assert.ok(!(SEARCH_DOCUMENT_BUCKET_ENV in (fn.Properties.Environment?.Variables ?? {})), "content-actions carries no second copy of the storage bucket's name");
}
const contentStatements = (Object.values(contentTemplate.findResources("AWS::IAM::Policy")) as Array<{ Properties: { PolicyDocument: { Statement: Array<Record<string, unknown>> } } }>)
  .flatMap((policy) => policy.Properties.PolicyDocument.Statement);
assert.ok(contentStatements.some((statement) => JSON.stringify(statement.Action) === JSON.stringify(["s3:GetObject", "s3:PutObject"]) && JSON.stringify(statement.Resource).includes("/search/v1/*")));
assert.ok(contentStatements.some((statement) => statement.Action === "s3:ListBucket" && JSON.stringify(statement.Condition).includes("search/v1/*")));
assert.ok(contentStatements.some((statement) => statement.Action === "lambda:InvokeFunction"), "content-actions starts the build as an asynchronous invocation of itself");
const deployTemplate = Template.fromStack(deployStack);
deployTemplate.resourceCountIs("AWS::CloudFormation::CustomResource", 1);
deployTemplate.hasResourceProperties("AWS::CloudFormation::CustomResource", { Task: SEARCH_DOCUMENT_ENSURE_TASK, Token: "search/v1/" });
// The resource never fails a deploy: whatever the check does, the handler answers, and its log names the command that builds the document by hand.
assert.match(SEARCH_DOCUMENT_ENSURE_HANDLER_SOURCE, /papyrus --auth iam system search-document rebuild --write/);
assert.doesNotMatch(SEARCH_DOCUMENT_ENSURE_HANDLER_SOURCE, /throw /);

// The storage rule: editors and admins read `search/*` with their identity-pool credentials, which is how the signed-in command line reads the document.
const storageSource = fs.readFileSync(new URL("../amplify/storage/resource.ts", import.meta.url), "utf8");
assert.match(storageSource, /"search\/\*": \[\s*allow\.groups\(\["editor", "admin"\]\)\.to\(\["read"\]\),\s*\]/);

// The tools function's entry in amplify_outputs.json holds plain values: the function construct in it made the deploy fail ("Converting circular structure to JSON").
const toolsOutput = mcpToolsOutput(tools, {});
assert.deepEqual(Object.keys(toolsOutput).sort(), ["allowedOrigins", "appsEnabled", "functionArn"]);
assert.doesNotThrow(() => toolsStack.resolve(toolsOutput));
assert.throws(() => toolsStack.resolve({ ...tools }), /circular/i, "the tools return value carries the function construct, so it must never be written out whole");

// A shared stack: the tools function may take a deleted Story out of any tenant's document (`search/v1/<tenant>/stories/*`), never the dedicated Stories' shards; and the
// relay names the function by its own name, because the shared tier renames every function (amplify/shared-stack/isolation.ts).
const sharedApp = new App();
const sharedBackend = { createStack: (name: string) => new Stack(sharedApp, name, { env }) };
const sharedBucket = new s3.Bucket(new Stack(sharedApp, "storage", { env }), "Media");
const sharedSearch = wireSearchDocument(sharedBackend, { brandId: "papyrus-shared-staging", tenantId: "", bucketName: sharedBucket.bucketName, bucketArn: sharedBucket.bucketArn, itemStreamArn: itemStream, apiId: "api789", graphqlUrl: "https://graphql.example/graphql", bundledCode: inline });
const sharedWordIndex = new LambdaFunction(new Stack(sharedApp, "reference-word-stream", { env }), "Consumer", { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: inline });
allowSearchDocumentRelay(sharedWordIndex, sharedSearch.fn.functionName, [referenceStream]);
const sharedTools = addMcpTools(new Stack(sharedApp, "McpTools", { env }), { origin: "https://cms.example", invokerRoleArn: "arn:aws:iam::123456789012:role/site-compute" }, { endpoint: "https://graphql.example/graphql", tenant: "", publication: "", singlePublication: false }, inline);
allowSearchDocumentRead(sharedTools.fn, sharedBucket, { removeStories: true, tenantDocuments: true });
const sharedAssembly = sharedApp.synth();
const sharedConsumer = Template.fromJSON(sharedAssembly.getStackByName("search-document").template);
sharedConsumer.hasResourceProperties("AWS::Lambda::Function", { Environment: { Variables: { PAPYRUS_TENANT_ID: "", [SEARCH_DOCUMENT_BUCKET_ENV]: Match.anyValue() } } });
sharedConsumer.hasResourceProperties("AWS::Lambda::EventSourceMapping", { EventSourceArn: itemStream, FunctionResponseTypes: ["ReportBatchItemFailures"] });
const sharedRelay = Template.fromJSON(sharedAssembly.getStackByName("reference-word-stream").template);
const sharedRelayEnv = JSON.stringify(sharedRelay.findResources("AWS::Lambda::Function"));
assert.ok(!sharedRelayEnv.includes("papyrus-papyrus-shared-staging-search-document"), "a shared stack's relay names the function as deployed, not by the literal dedicated name");
const sharedToolsPuts = (Object.values(Template.fromJSON(sharedAssembly.getStackByName("McpTools").template).findResources("AWS::IAM::Policy")) as Array<{ Properties: { PolicyDocument: { Statement: Array<Record<string, unknown>> } } }>)
  .flatMap((policy) => policy.Properties.PolicyDocument.Statement).filter((statement) => statement.Action === "s3:PutObject");
assert.equal(sharedToolsPuts.length, 1);
assert.ok(JSON.stringify(sharedToolsPuts[0].Resource).includes("/search/v1/*/stories/*") && !JSON.stringify(sharedToolsPuts[0].Resource).includes("/search/v1/stories/*"), "every tenant's Stories' shards, and only those");

console.log("search document infrastructure: ok");
