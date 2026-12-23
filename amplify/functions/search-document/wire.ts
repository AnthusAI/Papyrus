import { Duration, Stack } from "aws-cdk-lib";
import { Effect, PolicyStatement } from "aws-cdk-lib/aws-iam";
import { Architecture, CfnEventSourceMapping, type Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import type { IBucket } from "aws-cdk-lib/aws-s3";
import { execFileSync } from "node:child_process";
import { MAX_STREAM_READERS } from "../../agents/stream-readers";
import { connectToSiteApi } from "../../site-api-access";
import { assertLiteralResourceName, sanitizeAwsName } from "../../site-backend-names";
import { pythonLambdaCode } from "../shared/python-bundle";

/**
 * The per-site search document (PPY-388a28; src/papyrus_content/search_document, docs/search-document.md): the derived `search/v1/` objects in the site's storage
 * bucket that `stories list`, `stories search`, `references list` and `references search` read, and the function that keeps them current from the Item and
 * Reference streams. The data is rebuilt by `papyrus system search-document rebuild`, so nothing here needs a backup.
 *
 * The Item stream has two readers with this one (the Item change feed is the other). The Reference stream gets none: this function sits behind the word index's
 * consumer, which hands it the batch (`allowSearchDocumentRelay`, src/papyrus_content/change_feed_relay.py `relay_to`).
 *
 * A shared stack (PPY-a1861c) keeps one document per tenant under `search/v1/<tenant>/` (src/papyrus_content/search_document `document_prefix`): the consumer
 * writes each record to its own tenant's document, and the tools function reads the caller's tenant's. The grants name `search/v1/*`, which covers every
 * tenant's prefix; the code keeps the boundary, as the tenant-prefixed keys do for the rows.
 */
export const SEARCH_DOCUMENT_BUCKET_ENV = "PAPYRUS_SEARCH_DOCUMENT_BUCKET";
export const SEARCH_DOCUMENT_FUNCTION_ENV = "PAPYRUS_SEARCH_DOCUMENT_FUNCTION";
export const SEARCH_DOCUMENT_RELAY_STREAMS_ENV = "PAPYRUS_SEARCH_DOCUMENT_RELAY_STREAMS";
export const SEARCH_DOCUMENT_PREFIX = "search/v1/";
export const SEARCH_DOCUMENT_NAME_SUFFIX = "-search-document";
/**
 * The Item stream's readers. A site that runs the always-on feeds has the Item change feed and the search document; any other site has the Story activity reader
 * (site-backend.ts, the private source models) and the search document. A DynamoDB stream should have at most two.
 */
export const ITEM_STREAM_READERS = ["item-change-feed", "search-document"] as const;
export const ITEM_STREAM_READERS_WITHOUT_FEEDS = ["story-activity", "search-document"] as const;
for (const readers of [ITEM_STREAM_READERS, ITEM_STREAM_READERS_WITHOUT_FEEDS]) {
  if (readers.length > MAX_STREAM_READERS) throw new Error(`The Item stream has ${readers.length} readers; the most is ${MAX_STREAM_READERS}.`);
}

/**
 * Which of the Item stream's two consumers a site gets (PPY-27f8fb, PPY-a1861c). The search document is a core editor read, so every site has it whatever its tenancy,
 * agents flag and tenant id: a shared stack keeps one document per tenant. Only the always-on feeds also need the agents flag and a tenant id, and a dedicated stack: a
 * shared stack's rows carry tenants the feeds do not act for. The first deploy (bootstrap stage) leaves both out for its resource budget, and the next deploy adds them.
 */
export function itemStreamPlan(site: { agentsEnabled: boolean; tenancyMode: string; tenantId: string; bootstrapStage: boolean }): { feedsRun: boolean; searchDocument: boolean; itemStream: boolean } {
  const afterFirstDeploy = !site.bootstrapStage;
  const feedsRun = site.agentsEnabled && afterFirstDeploy && site.tenancyMode !== "shared" && site.tenantId !== "";
  return { feedsRun, searchDocument: afterFirstDeploy, itemStream: afterFirstDeploy };
}
/** Reads a Reference's curation card and finds its captured text, through the site's own API as the function's role. */
export const SEARCH_DOCUMENT_API_FIELDS = ["Query/fields/getReferenceAttachment", "Query/fields/listModelAttachmentsByOwnerRoleAndSortKey"];
/** Where a Reference's captured text lives (ModelAttachment bodies, src/papyrus_content/model_attachments.py). */
export const MODEL_ATTACHMENT_PREFIX = "newsroom/payloads/";
/** Item types that are not Stories (src/papyrus_content/content_item_lifecycle.py SYSTEM_ITEM_TYPES): never start the function. */
export const SYSTEM_ITEM_TYPES = ["wiki_page", "doctrine", "page", "sub-task", "image-round", "image-candidate", "image-request", "image-spend", "image-file"];
const STREAM_READ_ACTIONS = ["dynamodb:DescribeStream", "dynamodb:GetRecords", "dynamodb:GetShardIterator", "dynamodb:ListStreams"];
const SITE_ID_LENGTH = 40;

/** The function's name: literal, from the site's brand id, so the word index's consumer names it without a reference into this stack. */
export function searchDocumentFunctionName(brandId: string): string {
  const siteId = sanitizeAwsName(brandId, SITE_ID_LENGTH);
  if (siteId === "") throw new Error(`The search document is named after the site's brand id, which must contain a letter or digit (got ${JSON.stringify(brandId)}).`);
  return assertLiteralResourceName("Search document function name", `papyrus-${siteId}${SEARCH_DOCUMENT_NAME_SUFFIX}`);
}

/** The Item mapping's two filters: a Story's change (INSERT or MODIFY, by the new image) and a Story's deletion (REMOVE, by the old image). */
export const ITEM_MAPPING_FILTERS = [
  { eventName: ["INSERT", "MODIFY"], dynamodb: { NewImage: { type: { S: [{ "anything-but": SYSTEM_ITEM_TYPES }] } } } },
  { eventName: ["REMOVE"], dynamodb: { OldImage: { type: { S: [{ "anything-but": SYSTEM_ITEM_TYPES }] } } } },
];

function installPyYaml(outputDir: string): void {
  execFileSync(
    "python3",
    ["-m", "pip", "install", "pyyaml", "-t", outputDir, "--no-cache-dir", "--platform", "manylinux2014_aarch64", "--implementation", "cp", "--python-version", "3.12",
      "--only-binary=:all:", "--ignore-requires-python"],
    { stdio: "inherit" },
  );
}

export type SearchDocumentSource = {
  brandId: string;
  tenantId: string;
  bucketName: string;
  bucketArn: string;
  itemStreamArn: string;
  apiId: string;
  graphqlUrl: string;
  /** Ready-made code, for a test that must not bundle (it would run pip). */
  bundledCode?: Code;
};

export type SearchDocument = { fn: LambdaFunction; functionName: string };

export function wireSearchDocument(backend: { createStack(name: string): Stack }, source: SearchDocumentSource): SearchDocument {
  const stack = backend.createStack("search-document");
  const functionName = searchDocumentFunctionName(source.brandId);
  const fn = new LambdaFunction(stack, "SearchDocumentConsumer", {
    functionName,
    runtime: Runtime.PYTHON_3_12,
    architecture: Architecture.ARM_64,
    handler: "handler.handler",
    timeout: Duration.seconds(60),
    memorySize: 512,
    description: "Keeps the per-site search document (search/v1/ in the storage bucket) current from the Item and Reference streams (PPY-388a28).",
    environment: { PAPYRUS_TENANT_ID: source.tenantId, [SEARCH_DOCUMENT_BUCKET_ENV]: source.bucketName },
    code: source.bundledCode ?? pythonLambdaCode(
      { functionDir: "search-document", modules: ["papyrus_content", "papyrus_knowledge_query"], requirements: ["pyyaml"], noDeps: true, checkoutExtras: installPyYaml },
      [
        "bash",
        "-c",
        [
          "set -euo pipefail",
          "mkdir -p /asset-output/papyrus_content /asset-output/papyrus_knowledge_query",
          "cp amplify/functions/search-document/handler.py /asset-output/handler.py",
          "cp -R src/papyrus_content/. /asset-output/papyrus_content/",
          "cp -R src/papyrus_knowledge_query/. /asset-output/papyrus_knowledge_query/",
          // item_front_matter reads a Story's front matter with PyYAML; nothing else is installed.
          "python3 -m pip install pyyaml -t /asset-output --no-cache-dir",
        ].join(" && "),
      ],
    ),
  });
  connectToSiteApi(fn, source.graphqlUrl);
  fn.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:GetObject", "s3:PutObject"], resources: [`${source.bucketArn}/${SEARCH_DOCUMENT_PREFIX}*`] }));
  fn.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: ["s3:ListBucket"],
      resources: [source.bucketArn],
      // Without list access a missing shard answers 403 instead of 404.
      conditions: { StringLike: { "s3:prefix": [`${SEARCH_DOCUMENT_PREFIX}*`] } },
    }),
  );
  fn.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:GetObject"], resources: [`${source.bucketArn}/${MODEL_ATTACHMENT_PREFIX}*`] }));
  fn.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: ["appsync:GraphQL"],
      resources: SEARCH_DOCUMENT_API_FIELDS.map((field) => `arn:${stack.partition}:appsync:${stack.region}:${stack.account}:apis/${source.apiId}/types/${field}`),
    }),
  );
  fn.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: STREAM_READ_ACTIONS, resources: [source.itemStreamArn] }));
  new CfnEventSourceMapping(stack, "ItemStreamMapping", {
    eventSourceArn: source.itemStreamArn,
    functionName: fn.functionArn,
    startingPosition: "LATEST",
    batchSize: 100,
    maximumBatchingWindowInSeconds: 5,
    maximumRetryAttempts: 5,
    functionResponseTypes: ["ReportBatchItemFailures"],
    filterCriteria: { filters: ITEM_MAPPING_FILTERS.map((pattern) => ({ pattern: JSON.stringify(pattern) })) },
  });
  return { fn, functionName };
}

/**
 * The reader that stays on the Reference stream hands this function its batches: it may invoke the one function, and the function and the streams it hands over are its
 * settings. Adds no resource, and no reader to the stream.
 *
 * `functionName` is the function's literal name on a dedicated stack (`searchDocumentFunctionName`), so the carrier names it without a reference into the other stack.
 * A shared stack renames every function with its own prefix (amplify/shared-stack/isolation.ts), so there it is the function's own name (`fn.functionName`).
 */
export function allowSearchDocumentRelay(carrier: LambdaFunction, functionName: string, streamArns: readonly string[]): void {
  const stack = Stack.of(carrier);
  const name = functionName;
  carrier.addEnvironment(SEARCH_DOCUMENT_FUNCTION_ENV, name);
  carrier.addEnvironment(SEARCH_DOCUMENT_RELAY_STREAMS_ENV, stack.toJsonString([...streamArns]));
  carrier.addToRolePolicy(
    new PolicyStatement({ effect: Effect.ALLOW, actions: ["lambda:InvokeFunction"], resources: [`arn:${stack.partition}:lambda:${stack.region}:${stack.account}:function:${name}`] }),
  );
}

/** The day's story leads (PPY-92e946, src/papyrus_content/ideas/lead_file.py): the one object the router writes under `ideas/leads/` in the site's storage bucket. */
export const STORY_LEADS_PREFIX = "ideas/leads/";

/** What the tools function needs to answer `ideas leads list` and `ideas leads show`: read access to that object (and list access with that prefix, so no file answers 404). The router writes it. */
export function allowStoryLeadsRead(fn: LambdaFunction, bucket: Pick<IBucket, "bucketName" | "bucketArn">): void {
  fn.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:GetObject"], resources: [`${bucket.bucketArn}/${STORY_LEADS_PREFIX}*`] }));
  fn.addToRolePolicy(
    new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:ListBucket"], resources: [bucket.bucketArn], conditions: { StringLike: { "s3:prefix": [`${STORY_LEADS_PREFIX}*`] } } }),
  );
}

/** Topic analyses (PPY-db5dfc, src/papyrus_content/topic_runs.py): a run, its saved sample and its analysis are objects under `topics/` in the site's storage bucket. */
export const TOPIC_RUNS_PREFIX = "topics/";

/**
 * What the tools function needs for `papyrus topics model | list | show | members`: read, list and write on `topics/*` (it records a run and reads the stored analysis; the fit, run by an
 * operator, writes the analysis). It reads nothing else here.
 */
export function allowTopicRunsAccess(fn: LambdaFunction, bucket: Pick<IBucket, "bucketName" | "bucketArn">): void {
  fn.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:GetObject", "s3:PutObject"], resources: [`${bucket.bucketArn}/${TOPIC_RUNS_PREFIX}*`] }));
  fn.addToRolePolicy(
    new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:ListBucket"], resources: [bucket.bucketArn], conditions: { StringLike: { "s3:prefix": [`${TOPIC_RUNS_PREFIX}*`] } } }),
  );
}

/**
 * What the tools function needs to answer `stories search` and friends: the document's bucket, read access to the `search/v1/` objects (and list access with that
 * prefix, so a missing shard answers 404), and, to take a deleted Story out of the document at once, the right to write the Stories' shards: `search/v1/stories/*` on a
 * dedicated stack, every tenant's `search/v1/<tenant>/stories/*` on a shared one (`tenantDocuments`).
 */
export function allowSearchDocumentRead(fn: LambdaFunction, bucket: Pick<IBucket, "bucketName" | "bucketArn">, options: { removeStories: boolean; tenantDocuments?: boolean }): void {
  fn.addEnvironment(SEARCH_DOCUMENT_BUCKET_ENV, bucket.bucketName);
  fn.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:GetObject"], resources: [`${bucket.bucketArn}/${SEARCH_DOCUMENT_PREFIX}*`] }));
  fn.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: ["s3:ListBucket"],
      resources: [bucket.bucketArn],
      conditions: { StringLike: { "s3:prefix": [`${SEARCH_DOCUMENT_PREFIX}*`] } },
    }),
  );
  if (options.removeStories) {
    const stories = options.tenantDocuments ? `${SEARCH_DOCUMENT_PREFIX}*/stories/*` : `${SEARCH_DOCUMENT_PREFIX}stories/*`;
    fn.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:PutObject"], resources: [`${bucket.bucketArn}/${stories}`] }));
  }
}
