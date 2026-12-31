/**
 * Every always-on agent resource lives in one nested `agents` stack that a new site's first deploy leaves out
 * (amplify/agents/stack.ts). This checks the rule with a fixture piece (so it holds before any real piece lands) and
 * prints what each real piece costs, so the cost of every later slice is known before it merges.
 */
import { Table } from "aws-cdk-lib/aws-dynamodb";
import assert from "node:assert/strict";
import { App, CfnResource, Stack } from "aws-cdk-lib";
import { PolicyStatement } from "aws-cdk-lib/aws-iam";
import { Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import { CfnQueue } from "aws-cdk-lib/aws-sqs";
import { Construct } from "constructs";
import { readFileSync } from "node:fs";
import path from "node:path";
import { Template } from "aws-cdk-lib/assertions";
import { MODEL_KEY_PARAMETER_ENV } from "../amplify/agents/model-key";
import { AGENT_RUNTIME_OUTPUT, agentRuntimeOutput } from "../amplify/agents/runtime-output";
import { SITE_ORIGIN_ENV, siteUrlsFile } from "../amplify/agents/site-origin";
import { agentPieces } from "../amplify/agents/pieces";
import { ITEM_FEED_API_FIELDS, ITEM_STREAM_VIEW, type ItemChangeFeedSource } from "../amplify/agents/item-change-feed";
import {
  CHANGE_FEED_API_FIELDS,
  STORY_SOURCE_TABLES,
  CHANGE_FEED_FILTERS,
  CHANGE_FEED_FUNCTION_ENV,
  CHANGE_FEED_RELAY_STREAMS_ENV,
  CHANGE_FEED_STREAMS_ENV,
  allowChangeFeedRelay,
  changeFeedFunctionName,
  type ChangeFeedsSource,
} from "../amplify/agents/change-feeds";
import {
  FEED_TABLES,
  MAX_STREAM_READERS,
  RELAY_CARRIERS,
  STREAM_READER_TABLES,
  planFeed,
  planFeeds,
  readerCounts,
  type FeedTable,
  type StreamReaderId,
} from "../amplify/agents/stream-readers";
import { AGENTS_STACK_NAME, addAgentsStack, countPieceResources, type AgentPiece } from "../amplify/agents/stack";
import { FOLLOW_UP_ENTRY_PREFIX, SCHEDULE_GROUP_NAME_SUFFIX, SCHEDULER_ROLE_NAME_SUFFIX, allowFollowUpTimers, scheduleNames } from "../amplify/agents/schedule-group";
import {
  RUNNER_RECORDING_MARGIN_SECONDS,
  RUNNER_TIMEOUT_SECONDS,
  WAKE_DEAD_LETTER_QUEUE_NAME_SUFFIX,
  WAKE_MAXIMUM_RECEIVES,
  WAKE_QUEUE_NAME_PATTERN,
  WAKE_VISIBILITY_TIMEOUT_SECONDS,
  wakeQueueNames,
} from "../amplify/agents/wake-queue";
import { BOOTSTRAP_BUDGET, measureBootstrapStage } from "./bootstrap-stage-measure";
import { resolveSiteBackendFeatureFlags } from "../amplify/site-backend-names";

function stackFactory(): { createStack: (name: string) => Stack; created: Stack[] } {
  const app = new App();
  const created: Stack[] = [];
  return {
    created,
    createStack: (name) => {
      const stack = new Stack(app, name);
      created.push(stack);
      return stack;
    },
  };
}

/** A stand-in for a queue, its dead-letter queue and a third resource: three resources. */
const fixturePiece: AgentPiece = {
  id: "fixture",
  add(scope: Construct) {
    new CfnQueue(scope, "Queue");
    new CfnQueue(scope, "DeadLetters");
    new CfnQueue(scope, "Other");
  },
};

function resourceCount(stack: Stack): number {
  return stack.node.findAll().filter((node) => node instanceof CfnResource).length;
}

// The second deploy (no bootstrap variable) adds one stack named agents, holding each piece under its own construct.
const second = stackFactory();
const stack = addAgentsStack(second.createStack, [fixturePiece], false);
assert.ok(stack, "the agents stack exists outside the bootstrap stage when a piece exists");
assert.equal(stack.node.id, AGENTS_STACK_NAME);
assert.equal(second.created.length, 1, "one stack, not one per piece");
const fixtureConstruct = stack.node.findChild("fixture") as Construct;
assert.equal(countPieceResources(fixtureConstruct), 3);
assert.equal(resourceCount(stack), 3);
console.log(`fixture piece: ${countPieceResources(fixtureConstruct)} resources`);

// The first deploy (PAPYRUS_BOOTSTRAP_STAGE=1) creates nothing: no stack, and no piece runs.
const first = stackFactory();
let ran = false;
const probe: AgentPiece = { id: "probe", add: () => { ran = true; } };
assert.equal(addAgentsStack(first.createStack, [fixturePiece, probe], true), undefined);
assert.equal(first.created.length, 0, "the bootstrap stage creates no agents stack");
assert.equal(ran, false, "the bootstrap stage adds no agent resource anywhere");

// CloudFormation accepts no empty stack, so with no pieces there is no stack at all.
const none = stackFactory();
assert.equal(addAgentsStack(none.createStack, [], false), undefined);
assert.equal(none.created.length, 0);

// Two pieces may not share an id: the per-piece count would be wrong.
assert.throws(() => addAgentsStack(stackFactory().createStack, [fixturePiece, fixturePiece], false), /distinct ids/);

// The real pieces, each priced in a scratch stack.
const SAMPLE_BRAND = "sample-site";
const feedSource: ItemChangeFeedSource = {
  streamArn: "arn:aws:dynamodb:us-east-1:123456789012:table/Item-sample/stream/2026-01-01T00:00:00.000",
  graphqlUrl: "https://example123456789012345678.appsync-api.us-east-1.amazonaws.com/graphql",
  apiId: "exampleapiid",
  tenantId: "sample-tenant",
  bucketName: "sample-bucket",
  bucketArn: "arn:aws:s3:::sample-bucket",
};
const feedStreamArns = Object.fromEntries(FEED_TABLES.map((table) => [table, `arn:aws:dynamodb:us-east-1:123456789012:table/${table}-sample/stream/2026-01-01T00:00:00.000`])) as Record<FeedTable, string>;
const changeFeedsSource: ChangeFeedsSource = {
  streams: feedStreamArns,
  storySources: {
    table: Table.fromTableArn(new Stack(new App(), "history-fixture"), "History", "arn:aws:dynamodb:us-east-1:123456789012:table/StoryActivity"),
    streams: Object.fromEntries(STORY_SOURCE_TABLES.map((table) => [table, `arn:aws:dynamodb:us-east-1:123456789012:table/${table}/stream/2026-12-08`])),
  },
  placements: planFeeds(["reference-word-index", "localization-dispatch"]),
  graphqlUrl: feedSource.graphqlUrl,
  apiId: feedSource.apiId,
  tenantId: feedSource.tenantId,
  bucketName: feedSource.bucketName,
  bucketArn: feedSource.bucketArn,
};
const pieces = agentPieces(SAMPLE_BRAND, { itemChangeFeed: feedSource, changeFeeds: changeFeedsSource, health: { graphqlUrl: feedSource.graphqlUrl, apiId: feedSource.apiId } });
assert.deepEqual(agentPieces(SAMPLE_BRAND).map((piece) => piece.id), ["wake-queue", "schedule-group"], "a backend that gives no Item stream (shared, or the bootstrap stage) has no feed piece");
const prices = pieces.map((piece) => {
  const scratch = new Stack(new App(), "scratch");
  const construct = new Construct(scratch, piece.id);
  piece.add(construct);
  return { id: piece.id, resources: countPieceResources(construct) };
});
const total = prices.reduce((sum, price) => sum + price.resources, 0);
console.log(`agent pieces: ${prices.map((price) => `${price.id} ${price.resources}`).join(", ")}`);
console.log(`agents stack total: ${total} resources (deferred: not in the first deploy)`);

// The wake queue piece: what it creates, and the numbers it takes from the runner.
const wakeScratch = new Stack(new App(), "wake-scratch");
const wakePiece = pieces.find((piece) => piece.id === "wake-queue");
assert.ok(wakePiece, "the wake queue is an agent piece");
wakePiece.add(new Construct(wakeScratch, wakePiece.id));
const wakeTemplate = Template.fromStack(wakeScratch);
const names = wakeQueueNames(SAMPLE_BRAND);
assert.deepEqual(names, { queue: "papyrus-sample-site-agent-wakes.fifo", deadLetterQueue: "papyrus-sample-site-agent-wakes-dead-letters.fifo" });
wakeTemplate.resourceCountIs("AWS::SQS::Queue", 2);
wakeTemplate.resourceCountIs("AWS::Lambda::EventSourceMapping", 1);
wakeTemplate.resourceCountIs("AWS::CloudWatch::Alarm", 1);
wakeTemplate.hasResourceProperties("AWS::SQS::Queue", {
  QueueName: names.queue,
  FifoQueue: true,
  ContentBasedDeduplication: true,
  VisibilityTimeout: WAKE_VISIBILITY_TIMEOUT_SECONDS,
  MessageRetentionPeriod: 14 * 24 * 60 * 60,
  RedrivePolicy: { maxReceiveCount: WAKE_MAXIMUM_RECEIVES },
});
wakeTemplate.hasResourceProperties("AWS::SQS::Queue", { QueueName: names.deadLetterQueue, FifoQueue: true });
wakeTemplate.hasResourceProperties("AWS::Lambda::EventSourceMapping", { FunctionName: "papyrus-procedure-runner", BatchSize: 1, Enabled: true });
assert.equal(
  Object.values(wakeTemplate.findResources("AWS::Lambda::EventSourceMapping"))[0].Properties.ScalingConfig,
  undefined,
  "no maximum concurrency is invented here; it is the model provider's limit (slice B4)",
);
wakeTemplate.hasResourceProperties("AWS::CloudWatch::Alarm", { Threshold: 1, ComparisonOperator: "GreaterThanOrEqualToThreshold", Namespace: "AWS/SQS" });
assert.deepEqual(Object.keys(wakeTemplate.findResources("AWS::IAM::Role")), [], "the piece creates no role and no permission");
assert.deepEqual(Object.keys(wakeTemplate.findResources("AWS::IAM::Policy")), [], "the piece creates no IAM policy");
assert.equal(WAKE_VISIBILITY_TIMEOUT_SECONDS, RUNNER_TIMEOUT_SECONDS + RUNNER_RECORDING_MARGIN_SECONDS);

// The queue's numbers are the runner's own, read from where the runner states them.
const root = path.resolve(import.meta.dirname, "..");
const runnerTemplate = readFileSync(path.join(root, "infra/procedures/papyrus-procedure-runner.yaml"), "utf8");
assert.equal(Number(/^ {6}Timeout: (\d+)$/m.exec(runnerTemplate)?.[1]), RUNNER_TIMEOUT_SECONDS, "RUNNER_TIMEOUT_SECONDS is the runner template's Timeout");
const runnerSource = readFileSync(path.join(root, "src/papyrus_content/procedure_runner.py"), "utf8");
assert.equal(Number(/^SECONDS_KEPT_FOR_RECORDING = (\d+)/m.exec(runnerSource)?.[1]), RUNNER_RECORDING_MARGIN_SECONDS, "RUNNER_RECORDING_MARGIN_SECONDS is the runner's recording margin");
assert.equal(Number(/^MAX_TIMEOUT_SECONDS = (\d+)/m.exec(runnerSource)?.[1]) + RUNNER_RECORDING_MARGIN_SECONDS, RUNNER_TIMEOUT_SECONDS, "the runner's longest procedure plus its recording margin is the Lambda's limit");

// The runner's role reads every site's wake queue by the name pattern, one statement, and cannot read a dead-letter queue.
const statement = /- Sid: ReadWakeQueues\n([\s\S]*?)\n {14}- Sid: /.exec(runnerTemplate)?.[1] ?? "";
assert.match(statement, /Action: \[sqs:ReceiveMessage, sqs:DeleteMessage, sqs:GetQueueAttributes\]/);
assert.ok(statement.includes(`:${WAKE_QUEUE_NAME_PATTERN}"`), "the runner's statement names the queue pattern the stack uses");
// The runner alone may start a site's knowledge run, and read and stop the runs its jobs started: one action and one name pattern each, and nothing else of Step Functions.
const statesStatements = [...runnerTemplate.matchAll(/- Sid: (\w+)\n {16}Effect: Allow\n {16}Action: (states:\w+)\n {16}Resource: !Sub "([^"]+)"\n/g)].map((match) => match.slice(1));
const statesArn = "arn:${AWS::Partition}:states:${AWS::Region}:${AWS::AccountId}:";
assert.deepEqual(statesStatements, [
  ["StartKnowledgeRuns", "states:StartExecution", `${statesArn}stateMachine:papyrus-*-knowledge-run`],
  ["ReadKnowledgeRunsOfJobs", "states:DescribeExecution", `${statesArn}execution:papyrus-*-knowledge-run:job-*`],
  ["StopKnowledgeRunsOfJobs", "states:StopExecution", `${statesArn}execution:papyrus-*-knowledge-run:job-*`],
]);
assert.equal(runnerTemplate.match(/\bstates:[A-Z*]/g)?.length, 3, "the runner has no other right on Step Functions");
const patternMatches = (name: string) => new RegExp(`^${WAKE_QUEUE_NAME_PATTERN.replace(/[.]/g, "\\.").replace(/\*/g, "[a-z0-9-]*")}$`).test(name);
assert.ok(patternMatches(names.queue), "a site's wake queue matches the pattern");
assert.ok(!patternMatches(names.deadLetterQueue), "a site's dead-letter queue does not match the pattern");
assert.ok(names.deadLetterQueue.endsWith(WAKE_DEAD_LETTER_QUEUE_NAME_SUFFIX));
// The same names the Python senders build (src/papyrus_content/agent_wakes_test.py asserts these three).
assert.equal(wakeQueueNames("Machines.On Machines").queue, "papyrus-machines-on-machines-agent-wakes.fifo");
assert.equal(wakeQueueNames("x".repeat(80)).queue, `papyrus-${"x".repeat(40)}-agent-wakes.fifo`);
assert.ok(wakeQueueNames("x".repeat(80)).deadLetterQueue.length <= 80, "the longest queue name fits the FIFO limit of 80 characters");
assert.throws(() => wakeQueueNames("---"), /brand id/);

// The schedule group piece (slice C1): the group, the role the scheduler assumes and the alarm on a dropped tick. Nothing else, and no entry: the deploy step makes those.
const scheduleScratch = new Stack(new App(), "schedule-scratch", { env: { account: "123456789012", region: "us-east-1" } });
const schedulePiece = pieces.find((piece) => piece.id === "schedule-group");
assert.ok(schedulePiece, "the schedule group is an agent piece");
schedulePiece.add(new Construct(scheduleScratch, schedulePiece.id));
const scheduleTemplate = Template.fromStack(scheduleScratch);
const scheduleSiteNames = scheduleNames(SAMPLE_BRAND);
assert.deepEqual(scheduleSiteNames, { group: "papyrus-sample-site-agent-schedules", role: "papyrus-sample-site-agent-scheduler" });
scheduleTemplate.resourceCountIs("AWS::Scheduler::ScheduleGroup", 1);
scheduleTemplate.resourceCountIs("AWS::Scheduler::Schedule", 0);
scheduleTemplate.resourceCountIs("AWS::IAM::Role", 1);
scheduleTemplate.resourceCountIs("AWS::IAM::Policy", 0);
scheduleTemplate.resourceCountIs("AWS::CloudWatch::Alarm", 1);
scheduleTemplate.hasResourceProperties("AWS::Scheduler::ScheduleGroup", { Name: scheduleSiteNames.group });
scheduleTemplate.hasResourceProperties("AWS::IAM::Role", {
  RoleName: scheduleSiteNames.role,
  AssumeRolePolicyDocument: {
    Statement: [{ Action: "sts:AssumeRole", Effect: "Allow", Principal: { Service: "scheduler.amazonaws.com" }, Condition: { StringEquals: { "aws:SourceAccount": "123456789012" } } }],
  },
});
// The role's one permission: send to this site's wake queue. Read the policy back from the template, so the test names every statement the role has.
const schedulerRole = Object.values(scheduleTemplate.findResources("AWS::IAM::Role"))[0];
const inlinePolicies = schedulerRole.Properties.Policies as { PolicyName: string; PolicyDocument: { Statement: unknown[] } }[];
assert.equal(inlinePolicies.length, 1, "the scheduler role has exactly one inline policy");
assert.deepEqual(inlinePolicies[0].PolicyDocument.Statement, [
  { Action: "sqs:SendMessage", Effect: "Allow", Resource: { "Fn::Join": ["", ["arn:", { Ref: "AWS::Partition" }, `:sqs:us-east-1:123456789012:${names.queue}`]] } },
]);
assert.equal(schedulerRole.Properties.ManagedPolicyArns, undefined, "no managed policy is attached to the scheduler role");
scheduleTemplate.hasResourceProperties("AWS::CloudWatch::Alarm", { Namespace: "AWS/Scheduler", MetricName: "InvocationDroppedCount", Threshold: 1, Dimensions: [{ Name: "ScheduleGroup", Value: scheduleSiteNames.group }] });
// The names the Python reconciler builds (src/papyrus_content/agent_definitions/schedules.py) and these are the same text.
const schedulesSource = readFileSync(path.join(root, "src/papyrus_content/agent_definitions/schedules.py"), "utf8");
assert.ok(schedulesSource.includes(`GROUP_PREFIX, GROUP_SUFFIX = "papyrus-", "${SCHEDULE_GROUP_NAME_SUFFIX}"`), "the reconciler names the group as the stack does");
assert.ok(schedulesSource.includes(`ROLE_SUFFIX = "${SCHEDULER_ROLE_NAME_SUFFIX}"`), "the reconciler names the role as the stack does");
assert.equal(scheduleNames("Machines.On Machines").group, "papyrus-machines-on-machines-agent-schedules");
assert.ok(scheduleNames("x".repeat(80)).group.length <= 64 && scheduleNames("x".repeat(80)).role.length <= 64, "the longest group and role names fit the 64-character limit");
assert.throws(() => scheduleNames("---"), /brand id/);


// The Item change feed piece (slice B2): the function, its role and policy, the stream mapping and the feed-lag alarm (slice J1). No queue, no table.
const feedScratch = new Stack(new App(), "feed-scratch", { env: { account: "123456789012", region: "us-east-1" } });
const feedPiece = pieces.find((piece) => piece.id === "item-change-feed");
assert.ok(feedPiece, "the Item change feed is an agent piece");
const feedConstruct = new Construct(feedScratch, feedPiece.id);
feedPiece.add(feedConstruct);
assert.equal(countPieceResources(feedConstruct), 5, "the feed is a function, its role and policy, one stream mapping and the feed-lag alarm");
console.log(`item change feed piece: ${countPieceResources(feedConstruct)} resources (function, role, policy, stream mapping, feed-lag alarm)`);
const feedTemplate = Template.fromStack(feedScratch);
feedTemplate.resourceCountIs("AWS::Lambda::Function", 1);
feedTemplate.resourceCountIs("AWS::Lambda::EventSourceMapping", 1);
feedTemplate.resourceCountIs("AWS::SQS::Queue", 0);
feedTemplate.resourceCountIs("AWS::CloudWatch::Alarm", 1);   // FeedLagAlarm: asserted in scripts/test-agent-alarms.ts
feedTemplate.resourceCountIs("AWS::DynamoDB::Table", 0);
feedTemplate.hasResourceProperties("AWS::Lambda::EventSourceMapping", {
  EventSourceArn: feedSource.streamArn,
  StartingPosition: "LATEST",
  FunctionResponseTypes: ["ReportBatchItemFailures"],
  FilterCriteria: { Filters: [{ Pattern: JSON.stringify({ eventName: ["INSERT", "MODIFY", "REMOVE"] }) }] },
});
feedTemplate.hasResourceProperties("AWS::Lambda::Function", {
  Environment: { Variables: { PAPYRUS_AGENT_PUBLICATION_ID: SAMPLE_BRAND, PAPYRUS_TENANT_ID: "sample-tenant", PAPYRUS_SITE_BUCKET: "sample-bucket", PAPYRUS_GRAPHQL_AUTH: "iam", PAPYRUS_GRAPHQL_ENDPOINT: feedSource.graphqlUrl } },
});
assert.equal(ITEM_STREAM_VIEW, "NEW_AND_OLD_IMAGES", "the feed compares the old and new image to tell a board move from any other update");
const feedPolicy = JSON.stringify(Object.values(feedTemplate.findResources("AWS::IAM::Policy")));
for (const field of ITEM_FEED_API_FIELDS) assert.ok(feedPolicy.includes(`types/${field}`), `it may call ${field}`);
assert.ok(feedPolicy.includes("sample-bucket/tenants/sample-tenant/site/listeners/*"), "it reads the listener index's objects of its own tenant and nothing else in the bucket");
assert.ok(feedPolicy.includes(names.queue) && feedPolicy.includes("sqs:SendMessage") && feedPolicy.includes("sqs:GetQueueUrl"), "it puts wakes on its own site's queue");
for (const forbidden of ["dynamodb:Scan", "dynamodb:Query", "dynamodb:GetItem", "dynamodb:PutItem", "sqs:ReceiveMessage", "sqs:DeleteMessage", "lambda:Invoke", "Mutation/fields/*", "Mutation/fields/deleteItem", "Mutation/fields/createItem", "Query/fields/listReferences", "Query/fields/*", "s3:PutObject", "s3:ListBucket", "scheduler:GetSchedule", "scheduler:ListSchedules"]) {
  assert.ok(!feedPolicy.includes(forbidden), `the feed must not hold ${forbidden}`);
}
// The wake gate (PPY-67e3cd, PPY-4e7e8b): the agent policy's objects, and follow-up timers in the site's own schedule group (`follow-up-*` entries) with the scheduler's role and nothing else.
assert.ok(feedPolicy.includes("sample-bucket/tenants/sample-tenant/site/agents/*"), "it reads the agent policy's objects of its own tenant");
for (const action of ["scheduler:CreateSchedule", "scheduler:UpdateSchedule", "scheduler:DeleteSchedule"]) assert.ok(feedPolicy.includes(action), `it may ${action} for follow-up timers`);
assert.ok(feedPolicy.includes(`schedule/${scheduleNames(SAMPLE_BRAND).group}/follow-up-*`), "its timers are `follow-up-*` entries in its own site's schedule group");
// The names the Python feed reads are the ones the piece sets.
const feedSourceText = readFileSync(path.join(root, "src/papyrus_content/item_change_feed.py"), "utf8");
for (const variable of ["PAPYRUS_AGENT_PUBLICATION_ID", "PAPYRUS_TENANT_ID", "PAPYRUS_SITE_BUCKET", "PAPYRUS_GRAPHQL_ENDPOINT"]) assert.ok(feedSourceText.includes(`"${variable}"`), `the feed reads ${variable}`);
assert.ok(readFileSync(path.join(root, "src/papyrus_content/agent_listeners.py"), "utf8").includes('KIND = "listeners"'), "the index kind the policy reads (tenants/<tenant>/site/listeners/) is the kind the deploy writes");

// Draft previews (PPY-afcd94): on a site that serves them the feed may invoke the content-actions function, and that one function only, to ask for a changed
// Story's draft page; the name it calls is the one the handler reads. Without the setting it may invoke nothing (checked above: no lambda:Invoke).
const draftScratch = new Stack(new App(), "draft-feed-scratch", { env: { account: "123456789012", region: "us-east-1" } });
const contentActionsArn = "arn:aws:lambda:us-east-1:123456789012:function:sample-content-actions";
agentPieces(SAMPLE_BRAND, { itemChangeFeed: { ...feedSource, draftPreviewFunction: { name: "sample-content-actions", arn: contentActionsArn } } })
  .find((piece) => piece.id === "item-change-feed")!.add(new Construct(draftScratch, "item-change-feed"));
const draftTemplate = Template.fromStack(draftScratch);
const draftPolicy = JSON.stringify(Object.values(draftTemplate.findResources("AWS::IAM::Policy")));
assert.ok(draftPolicy.includes("lambda:InvokeFunction") && draftPolicy.includes(contentActionsArn), "it may invoke content-actions");
assert.ok(!draftPolicy.includes("function:*"), "and no other function");
assert.equal(Object.values(draftTemplate.findResources("AWS::Lambda::Function"))[0].Properties.Environment.Variables.PAPYRUS_DRAFT_PREVIEW_FUNCTION, "sample-content-actions");
assert.ok(readFileSync(path.join(root, "amplify/functions/item-change-feed/handler.py"), "utf8").includes('"PAPYRUS_DRAFT_PREVIEW_FUNCTION"'), "the handler reads the name the piece sets");

// The change feeds piece (slice B3, PPY-9b9e64): one function with its role and policy, and one mapping for each stream the feed reads itself.
const feedsScratch = new Stack(new App(), "feeds-scratch", { env: { account: "123456789012", region: "us-east-1" } });
const feedsPiece = pieces.find((piece) => piece.id === "change-feeds");
assert.ok(feedsPiece, "the change feeds are an agent piece");
const feedsConstruct = new Construct(feedsScratch, feedsPiece.id);
feedsPiece.add(feedsConstruct);
const ownTables = FEED_TABLES.filter((table) => changeFeedsSource.placements[table].mode === "own");
assert.deepEqual(ownTables, [...FEED_TABLES], "with one reader on Reference and one on LocalizationRequest, every feed reads its own stream");
assert.equal(countPieceResources(feedsConstruct), 4 + ownTables.length + STORY_SOURCE_TABLES.length, "the feeds are one function, its role and policy, the feed-lag alarm, and one mapping for each stream the feed reads itself");
console.log(`change feeds piece: ${countPieceResources(feedsConstruct)} resources (function, role, policy, feed-lag alarm, ${ownTables.length + STORY_SOURCE_TABLES.length} stream mappings)`);
const feedsTemplate = Template.fromStack(feedsScratch);
feedsTemplate.resourceCountIs("AWS::Lambda::Function", 1);
feedsTemplate.resourceCountIs("AWS::Lambda::EventSourceMapping", ownTables.length + STORY_SOURCE_TABLES.length);
feedsTemplate.resourceCountIs("AWS::SQS::Queue", 0);
feedsTemplate.resourceCountIs("AWS::CloudWatch::Alarm", 1);   // FeedLagAlarm
feedsTemplate.resourceCountIs("AWS::DynamoDB::Table", 0);
assert.equal(changeFeedFunctionName(SAMPLE_BRAND), "papyrus-sample-site-change-feed");
assert.ok(changeFeedFunctionName("x".repeat(80)).length <= 64, "the longest feed function name fits the 64-character limit");
assert.throws(() => changeFeedFunctionName("---"), /brand id/);
feedsTemplate.hasResourceProperties("AWS::Lambda::Function", {
  FunctionName: changeFeedFunctionName(SAMPLE_BRAND),
  Environment: { Variables: { PAPYRUS_AGENT_PUBLICATION_ID: SAMPLE_BRAND, PAPYRUS_TENANT_ID: "sample-tenant", PAPYRUS_SITE_BUCKET: "sample-bucket", PAPYRUS_GRAPHQL_ENDPOINT: feedSource.graphqlUrl } },
});
for (const table of FEED_TABLES) {
  feedsTemplate.hasResourceProperties("AWS::Lambda::EventSourceMapping", {
    EventSourceArn: feedStreamArns[table],
    StartingPosition: "LATEST",
    FunctionResponseTypes: ["ReportBatchItemFailures"],
    FilterCriteria: { Filters: [{ Pattern: JSON.stringify(CHANGE_FEED_FILTERS[table]) }] },
  });
}
// The feed reads which stream is which table from its setting, as a list of stream and table: the same list the Python feed reads.
const feedFunction = Object.values(feedsTemplate.findResources("AWS::Lambda::Function"))[0];
assert.ok(JSON.stringify(feedFunction.Properties.Environment.Variables[CHANGE_FEED_STREAMS_ENV]).includes("Reference"), "the feed's streams are named in its settings");
const feedsPolicy = JSON.stringify(Object.values(feedsTemplate.findResources("AWS::IAM::Policy")));
for (const field of CHANGE_FEED_API_FIELDS) assert.ok(feedsPolicy.includes(`types/${field}`), `the change feed may call ${field}`);
assert.ok(feedsPolicy.includes("sample-bucket/tenants/sample-tenant/site/listeners/*"), "it reads the listener index's objects of its own tenant and nothing else in the bucket");
assert.ok(feedsPolicy.includes(names.queue) && feedsPolicy.includes("sqs:SendMessage") && feedsPolicy.includes("sqs:GetQueueUrl"), "it puts wakes on its own site's queue");
assert.ok(feedsPolicy.includes("dynamodb:PutItem") && feedsPolicy.includes("/StoryActivity"), "the feed appends committed changes to StoryActivity");
for (const table of STORY_SOURCE_TABLES) feedsTemplate.hasResourceProperties("AWS::Lambda::EventSourceMapping", {
  EventSourceArn: changeFeedsSource.storySources!.streams[table], FunctionResponseTypes: ["ReportBatchItemFailures"],
});
for (const table of FEED_TABLES) assert.ok(feedsPolicy.includes(feedStreamArns[table]), `it reads the ${table} stream it owns`);
for (const forbidden of ["dynamodb:Scan", "sqs:ReceiveMessage", "sqs:DeleteMessage", "lambda:Invoke", "Mutation/fields", 'Query/fields/listItems"', "Query/fields/listMessages", "Query/fields/listReviewRequests", "Query/fields/*", "s3:PutObject", "s3:ListBucket"]) {
  assert.ok(!feedsPolicy.includes(forbidden), `the change feed must not hold ${forbidden}`);
}
assert.ok(feedsPolicy.includes("dynamodb:LeadingKeys") && feedsPolicy.includes("version-owner#*"), "child reconciliation is confined to private version-owner receipts");
const feedsPython = readFileSync(path.join(root, "src/papyrus_content/change_feeds.py"), "utf8");
assert.ok(feedsPython.includes(`STREAMS_ENVIRONMENT = "${CHANGE_FEED_STREAMS_ENV}"`), "the Python feed reads the streams setting the piece sets");
const relayPython = readFileSync(path.join(root, "src/papyrus_content/change_feed_relay.py"), "utf8");
assert.ok(relayPython.includes(`FUNCTION_ENVIRONMENT = "${CHANGE_FEED_FUNCTION_ENV}"`) && relayPython.includes(`STREAMS_ENVIRONMENT = "${CHANGE_FEED_RELAY_STREAMS_ENV}"`), "the relay reads the settings the stack sets");
// The filters never hide a change the Python feed acts on: a table's filter names fields and values the normalizer's own changes carry.
assert.deepEqual(CHANGE_FEED_FILTERS.ReviewRequest, { eventName: ["INSERT", "MODIFY"], dynamodb: { NewImage: { state: { S: ["open", "answered"] } } } }, "open and answered requests reach story history");
assert.deepEqual(CHANGE_FEED_FILTERS.Message, { eventName: ["INSERT"], dynamodb: { NewImage: { messageKind: { S: ["comment", "note", "research_packet", "reporting_context_packet", "draft_note", "editor_note"] } } } }, "posted comments and private story notes start the feed");

// A reader that carries a feed: it may invoke the one function and nothing more, and gains settings and no resource.
const carrierStack = new Stack(new App(), "carrier-scratch", { env: { account: "123456789012", region: "us-east-1" } });
const carrier = new LambdaFunction(carrierStack, "Carrier", { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: Code.fromInline("def handler(event, context): return {}") });
carrier.addToRolePolicy(new PolicyStatement({ actions: ["logs:PutLogEvents"], resources: ["*"] }));
const carrierBefore = resourceCount(carrierStack);
allowChangeFeedRelay(carrier, SAMPLE_BRAND, [feedStreamArns.Message]);
assert.equal(resourceCount(carrierStack), carrierBefore, "passing a batch to the feed adds no resource");
const carrierTemplate = Template.fromStack(carrierStack);
carrierTemplate.hasResourceProperties("AWS::Lambda::Function", {
  Environment: { Variables: { [CHANGE_FEED_FUNCTION_ENV]: changeFeedFunctionName(SAMPLE_BRAND), [CHANGE_FEED_RELAY_STREAMS_ENV]: JSON.stringify([feedStreamArns.Message]) } },
});
const carrierStatements = Object.values(carrierTemplate.findResources("AWS::IAM::Policy"))[0].Properties.PolicyDocument.Statement as { Action: string | string[]; Resource: unknown }[];
const invoke = carrierStatements.find((statement) => [statement.Action].flat().includes("lambda:InvokeFunction"));
assert.deepEqual(invoke!.Resource, { "Fn::Join": ["", ["arn:", { Ref: "AWS::Partition" }, `:lambda:us-east-1:123456789012:function:${changeFeedFunctionName(SAMPLE_BRAND)}`]] });

// No table has more than two stream readers. Every combination of the readers that can be switched on is placed by the rule, and a table that has two readers
// already is never given a third: its feed sits behind one of them, which can carry it.
const everyReader = Object.keys(STREAM_READER_TABLES) as StreamReaderId[];
let combinations = 0;
const alreadyOverTwo = new Set<string>();
for (let mask = 0; mask < 1 << everyReader.length; mask += 1) {
  const active = everyReader.filter((_, position) => (mask >> position) & 1);
  const placements = planFeeds(active);
  const counts = readerCounts(active, placements);
  combinations += 1;
  for (const table of FEED_TABLES) {
    const existing = active.filter((reader) => STREAM_READER_TABLES[reader] === table);
    const placement = placements[table];
    if (existing.length >= MAX_STREAM_READERS) {
      assert.equal(placement.mode, "behind", `${table} has ${existing.length} readers: the feed is put behind one, never added`);
      assert.ok(placement.mode === "behind" && existing.includes(placement.reader) && (RELAY_CARRIERS[table] ?? []).includes(placement.reader), `${table}'s feed sits behind a reader that is on the stream and can carry it`);
      assert.equal(counts[table], existing.length, `${table} gains no reader`);
      if (existing.length > MAX_STREAM_READERS) alreadyOverTwo.add(`${table}: ${existing.join(" + ")}`);
    } else {
      assert.equal(placement.mode, "own");
      assert.ok(counts[table] <= MAX_STREAM_READERS, `${table} has ${counts[table]} readers in ${active.join(", ")}`);
    }
  }
  for (const [table, count] of Object.entries(counts)) {
    assert.ok(count <= MAX_STREAM_READERS || alreadyOverTwo.has([...alreadyOverTwo].find((entry) => entry.startsWith(`${table}:`)) ?? ""), `${table} has ${count} stream readers in ${active.join(", ")}`);
  }
}
assert.equal(planFeed("ReviewRequest", everyReader).mode, "own", "ReviewRequest and Delivery have no other reader: the feed is their one");
assert.deepEqual(planFeed("Reference", ["reference-word-index", "home-page-references"]), { mode: "behind", reader: "reference-word-index" });
assert.deepEqual(planFeed("Message", ["console-responder", "home-page-threads"]), { mode: "behind", reader: "home-page-threads" });
assert.deepEqual(planFeed("Message", ["console-responder", "slack-delivery", "home-page-threads"]), { mode: "behind", reader: "slack-delivery" });
assert.deepEqual(planFeed("Message", ["console-responder"]), { mode: "own" });
assert.throws(() => planFeed("Message", ["console-responder", "console-responder"]), /none of them can carry/);
console.log(`stream readers: ${combinations} combinations of the readers placed; no table is given a third reader. Already over two before any feed: ${[...alreadyOverTwo].join("; ") || "none"}`);

// The follow-up timers' permission (slice C2): a function that sets due times may create, update and delete `follow-up-*` entries in this site's group, and pass the
// scheduler role to the scheduler service. It adds no resource (two statements on the function's own role) and never reaches the reconciler's `agent-*` entries,
// another site's group or the default group (scheduled publishing's).
assert.equal(FOLLOW_UP_ENTRY_PREFIX, "follow-up-");
assert.ok(schedulesSource.includes("ENTRY_PREFIX = \"agent-\""), "the reconciler's entries are agent-*");
assert.ok(readFileSync(path.join(root, "src/papyrus_content/follow_up_timers.py"), "utf8").includes(`ENTRY_PREFIX = "${FOLLOW_UP_ENTRY_PREFIX}"`), "the Python helper names its entries as the policy says");
const followUpStack = new Stack(new App(), "follow-up-scratch", { env: { account: "123456789012", region: "us-east-1" } });
const followUpFunction = new LambdaFunction(followUpStack, "Setter", { runtime: Runtime.NODEJS_20_X, handler: "index.handler", code: Code.fromInline("exports.handler = async () => {}") });
// A site function already has its default policy (it logs, it reads its table); the scratch one gets one statement so the count shows only what the permission adds.
followUpFunction.addToRolePolicy(new PolicyStatement({ actions: ["logs:PutLogEvents"], resources: ["*"] }));
const resourcesBefore = resourceCount(followUpStack);
allowFollowUpTimers(followUpFunction, SAMPLE_BRAND);
assert.equal(resourceCount(followUpStack), resourcesBefore, "the permission adds no resource");
const followUpTemplate = Template.fromStack(followUpStack);
const followUpStatements = (Object.values(followUpTemplate.findResources("AWS::IAM::Policy"))[0].Properties.PolicyDocument.Statement as { Action: string | string[]; Resource: unknown; Condition?: unknown }[]);
const manageEntries = followUpStatements.find((statement) => [statement.Action].flat().includes("scheduler:CreateSchedule"));
assert.deepEqual([manageEntries!.Action].flat().sort(), ["scheduler:CreateSchedule", "scheduler:DeleteSchedule", "scheduler:UpdateSchedule"]);
assert.deepEqual(manageEntries!.Resource, { "Fn::Join": ["", ["arn:", { Ref: "AWS::Partition" }, `:scheduler:us-east-1:123456789012:schedule/${scheduleSiteNames.group}/follow-up-*`]] });
const passRole = followUpStatements.find((statement) => [statement.Action].flat().includes("iam:PassRole"));
assert.deepEqual(passRole!.Resource, { "Fn::Join": ["", ["arn:", { Ref: "AWS::Partition" }, `:iam::123456789012:role/${scheduleSiteNames.role}`]] });
assert.deepEqual(passRole!.Condition, { StringEquals: { "iam:PassedToService": "scheduler.amazonaws.com" } });
assert.ok(!followUpStatements.some((statement) => JSON.stringify(statement).includes("scheduler:Get") || JSON.stringify(statement).includes("scheduler:List")), "the function reads no entry");
console.log("follow-up timers permission: 2 statements, 0 resources");


// The model key's parameter name (PPY-8a374e, note on PPY-6af46b): a site setting that names the SSM parameter, put on each feed function as PAPYRUS_OPENAI_KEY_PARAMETER.
// A name is not a secret. The feeds hold no right to the key: the runner that starts the run reads it. Nothing is added to the resource count.
// The feeds' wakes no longer carry the name: the runner reads it from the site's own record (site_runtime_record.py), so the variable on a feed function is left over and read by nothing in the feed.
const KEY_PARAMETER = "/papyrus/shipped/openai-api-key";
const feedVariables = (template: Template): Record<string, unknown> => Object.values(template.findResources("AWS::Lambda::Function"))[0].Properties.Environment.Variables;
assert.equal(MODEL_KEY_PARAMETER_ENV, "PAPYRUS_OPENAI_KEY_PARAMETER");
assert.ok(!(MODEL_KEY_PARAMETER_ENV in feedVariables(feedTemplate)), "with no name set, the Item change feed's wakes carry no key parameter");
assert.ok(!(MODEL_KEY_PARAMETER_ENV in feedVariables(feedsTemplate)), "with no name set, the change feed's wakes carry no key parameter");
const keyedPieces = agentPieces(SAMPLE_BRAND, {
  itemChangeFeed: { ...feedSource, openAiKeyParameter: KEY_PARAMETER },
  changeFeeds: { ...changeFeedsSource, openAiKeyParameter: KEY_PARAMETER },
});
for (const id of ["item-change-feed", "change-feeds"]) {
  const keyedScratch = new Stack(new App(), `keyed-${id}`, { env: { account: "123456789012", region: "us-east-1" } });
  const keyedConstruct = new Construct(keyedScratch, id);
  keyedPieces.find((piece) => piece.id === id)!.add(keyedConstruct);
  const unkeyed = pieces.find((piece) => piece.id === id)!;
  const unkeyedScratch = new Stack(new App(), `unkeyed-${id}`, { env: { account: "123456789012", region: "us-east-1" } });
  const unkeyedConstruct = new Construct(unkeyedScratch, id);
  unkeyed.add(unkeyedConstruct);
  assert.equal(countPieceResources(keyedConstruct), countPieceResources(unkeyedConstruct), `${id}: naming the key's parameter adds no resource`);
  const keyedTemplate = Template.fromStack(keyedScratch);
  assert.equal(feedVariables(keyedTemplate)[MODEL_KEY_PARAMETER_ENV], KEY_PARAMETER, `${id}: the feed function still carries the key's parameter name, which its wakes do not send`);
  const keyedPolicy = JSON.stringify(Object.values(keyedTemplate.findResources("AWS::IAM::Policy")));
  assert.ok(!keyedPolicy.includes("ssm:") && !keyedPolicy.includes("kms:"), `${id}: the feed holds no right to the key: it only names the parameter`);
}
// The backend tells the site's deploy step which site it is and its key parameters' names, for the record the procedure runner reads (src/papyrus_content/site_runtime_record.py).
assert.equal(AGENT_RUNTIME_OUTPUT, "agentRuntime");
assert.deepEqual(agentRuntimeOutput(SAMPLE_BRAND, KEY_PARAMETER, { openai: "/amplify/shared/app/OPENAI_API_KEY" }), { site: SAMPLE_BRAND, openaiKeyParameter: KEY_PARAMETER, providerKeyParameters: { openai: "/amplify/shared/app/OPENAI_API_KEY" } });
assert.ok(!("openaiKeyParameter" in agentRuntimeOutput(SAMPLE_BRAND, undefined, {})), "a site that names no model key says none");

// The site's public address (the announce agent verifies a post's link against it; the assembler links each blurb with it): the one name PAPYRUS_SITE_ORIGIN, which the deploy
// already sets from the site's configuration, goes on both feeds. A feed without it sends wakes whose run stops with "Set SITE_ORIGIN".
assert.equal(SITE_ORIGIN_ENV, "PAPYRUS_SITE_ORIGIN");
assert.ok(!(SITE_ORIGIN_ENV in feedVariables(feedTemplate)) && !(SITE_ORIGIN_ENV in feedVariables(feedsTemplate)), "with no origin named, neither feed sets one");
const originBefore = process.env[SITE_ORIGIN_ENV];
process.env[SITE_ORIGIN_ENV] = "https://machines.example";
try {
  for (const id of ["item-change-feed", "change-feeds"]) {
    const originScratch = new Stack(new App(), `origin-${id}`, { env: { account: "123456789012", region: "us-east-1" } });
    const originConstruct = new Construct(originScratch, id);
    pieces.find((piece) => piece.id === id)!.add(originConstruct);
    assert.equal(feedVariables(Template.fromStack(originScratch))[SITE_ORIGIN_ENV], "https://machines.example", `${id}: the feed's wakes carry the site's public address`);
  }
} finally {
  if (originBefore === undefined) delete process.env[SITE_ORIGIN_ENV];
  else process.env[SITE_ORIGIN_ENV] = originBefore;
}
// The site's URL settings travel in the feeds' bundles (papyrus_environment.json; Lambda caps the environment at 4 KB), never in their environment, and the wake carries them to the run.
assert.equal(siteUrlsFile(undefined), undefined, "a site with no URL settings bundles none");
assert.deepEqual(siteUrlsFile({ style: "directory" }), [{ content: `${JSON.stringify({ SITE_URLS_JSON: '{"style":"directory"}' }, null, 2)}\n`, to: "papyrus_environment.json" }]);
for (const id of ["item-change-feed", "change-feeds"]) {
  const urlsScratch = new Stack(new App(), `urls-${id}`, { env: { account: "123456789012", region: "us-east-1" } });
  const urlsSource = id === "item-change-feed" ? { ...feedSource, siteUrls: { style: "directory" } } : { ...changeFeedsSource, siteUrls: { style: "directory" } };
  agentPieces(SAMPLE_BRAND, id === "item-change-feed" ? { itemChangeFeed: urlsSource as ItemChangeFeedSource } : { changeFeeds: urlsSource as typeof changeFeedsSource }).find((piece) => piece.id === id)!.add(new Construct(urlsScratch, id));
  assert.ok(!("SITE_URLS_JSON" in feedVariables(Template.fromStack(urlsScratch))), `${id}: the URL settings are not in the function's environment`);
}
// The Python feed sends no key name in its wakes: the runner takes it from the site's record.
assert.ok(!feedSourceText.includes(`"${MODEL_KEY_PARAMETER_ENV}"`) && !feedSourceText.includes("openaiKeyParameter"), "the feed sends no model key parameter name");
// The runner's role may read the parameter, and no other under /papyrus/, with GetParameter alone.
const runnerYaml = readFileSync(path.join(root, "infra/procedures/papyrus-procedure-runner.yaml"), "utf8");
const keyStatement = /- Sid: AgentModelKeyParameters\n([\s\S]*?)(?=\n {14}- Sid: )/.exec(runnerYaml)?.[1] ?? "";
assert.ok(keyStatement.length > 0, "the runner has a statement for the agents' model key parameters");
assert.deepEqual([...keyStatement.matchAll(/^ {16}Action: (.+)$/gm)].map((match) => match[1]), ["ssm:GetParameter"], "the runner may only get the parameter: no decrypt, no list, no put");
// The decision model's key (TYPESAFE_API_KEY) is the one shared key every routed site's section agent decides with (PPY-fa51b5), named beside the agents' key.
const DECISION_MODEL_KEY_PARAMETER = "/papyrus/shared/typesafe-api-key";
assert.deepEqual([...keyStatement.matchAll(/parameter(\/[^"]+)"/g)].map((match) => match[1]), [KEY_PARAMETER, DECISION_MODEL_KEY_PARAMETER], "the runner may read the two named parameters and nothing else");
console.log(`model key parameter: named on ${keyedPieces.length - 2} feed pieces, no resource added, no right on the feeds, one GetParameter on the runner`);

// The first stage is measured with a tenant id set (the feed's source), so it proves the feed and the Item stream are left out when they could be there.
const { resources: firstStage, templates } = measureBootstrapStage(true, { PAPYRUS_TENANT_ID: "sample-tenant" });
assert.ok(!templates.some((name) => name.toLowerCase().includes(AGENTS_STACK_NAME)), "the first stage must not include the agents stack");
assert.ok(!templates.some((name) => name.toLowerCase().includes("item-change-feed")), "the first stage must not include the Item change feed");
// The second deploy (the whole backend, no bootstrap variable) holds the agents stack with every piece, as the real backend builds it.
// A site with a tenant id (the feed's source) as the real backend builds it: the Item stream is on and the feed is in the stack.
const later = measureBootstrapStage(false, { PAPYRUS_TENANT_ID: "sample-tenant" });
const agentTemplates = later.templates.filter((name) => name.toLowerCase().includes(AGENTS_STACK_NAME));
assert.equal(agentTemplates.length, 1, `the second deploy has exactly one agents stack; found ${agentTemplates.join(", ") || "none"}`);
assert.equal(later.resourcesByTemplate[agentTemplates[0]], total, "the agents stack holds exactly the pieces' resources and nothing else");
console.log(`second deploy: agents stack ${later.resourcesByTemplate[agentTemplates[0]]} resources of ${later.resources} in all (an ordinary update; the 2,500 limit is for a first deploy)`);
console.log(`first-deploy headroom: ${BOOTSTRAP_BUDGET - firstStage} of ${BOOTSTRAP_BUDGET} resources (first stage ${firstStage}); the agent resources do not use it`);
// A site in an account without the shared procedure runner turns agents off (features.agents false, or PAPYRUS_ENABLE_AGENTS=false): no agents stack, and so no
// wake-queue mapping to a function the account does not have. On by default, because every existing site has the stack.
{
  const identity = { amplifyAppId: "app", amplifyBranch: "main", brandId: "x", productionAppId: "" } as Parameters<typeof resolveSiteBackendFeatureFlags>[2];
  assert.equal(resolveSiteBackendFeatureFlags(undefined, {}, identity).agents, true, "agents are on unless a site turns them off");
  assert.equal(resolveSiteBackendFeatureFlags({ agents: false }, {}, identity).agents, false, "features.agents false turns them off");
  assert.equal(resolveSiteBackendFeatureFlags(undefined, { PAPYRUS_ENABLE_AGENTS: "false" }, identity).agents, false, "PAPYRUS_ENABLE_AGENTS=false turns them off");
  assert.equal(resolveSiteBackendFeatureFlags({ agents: true }, { PAPYRUS_ENABLE_AGENTS: "false" }, identity).agents, true, "the site's config wins over the variable");
  const off = measureBootstrapStage(false, { PAPYRUS_ENABLE_AGENTS: "false" });
  assert.ok(!off.templates.some((name) => name.toLowerCase().includes(AGENTS_STACK_NAME)), "a site with agents off has no agents stack in its second deploy");
  console.log(`agents off: no agents stack (${off.resources} resources in all)`);
}
console.log("agents stack tests passed");
