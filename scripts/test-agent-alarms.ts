import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { App, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import * as lambda from "aws-cdk-lib/aws-lambda";
import { Construct } from "constructs";
import { Table } from "aws-cdk-lib/aws-dynamodb";
import { STORY_SOURCE_TABLES, changeFeedsPiece, type ChangeFeedsSource } from "../amplify/agents/change-feeds";
import { itemChangeFeedPiece, type ItemChangeFeedSource } from "../amplify/agents/item-change-feed";
import { FEED_TABLES, planFeeds, type FeedTable } from "../amplify/agents/stream-readers";
import {
  AGENT_HEALTH_API_FIELDS,
  AGENT_METRIC_NAMESPACE,
  BUDGET_REACHED_METRIC,
  MODEL_CREDIT_ALARMS,
  MODEL_KEY_AGE_DAYS_METRIC,
  MODEL_KEY_REFUSED_METRIC,
  MODEL_KEY_WARNING_AGE_DAYS,
  FEED_LAG_THRESHOLD_SECONDS,
  SITE_DIMENSION,
  UNKNOWN_RUN_MINUTES_METRIC,
  UNKNOWN_RUN_THRESHOLD_MINUTES,
  addFeedLagAlarm,
  agentHealthPiece,
} from "../amplify/agents/alarms";
import { RUNNER_TIMEOUT_SECONDS, wakeQueuePiece } from "../amplify/agents/wake-queue";
import { scheduleGroupPiece } from "../amplify/agents/schedule-group";

// PPY-45ef76 (slice J1): one alarm each for a dead-lettered wake, an unknown run that stays unknown, a change feed that falls behind, the budget reached and a dropped tick.
// This synthesises the real pieces and holds them against the runbook lines in src/papyrus_content/agent_alarms.py (the alarm catalog is held against the same list by
// features_backend/agents/agent-alarms.feature).
const root = path.resolve(import.meta.dirname, "..");
const SITE = "sample-site";
const alarmsSource = readFileSync(path.join(root, "src/papyrus_content/agent_alarms.py"), "utf8");
const python = (name: string): string => {
  const found = new RegExp(`^${name} = (.+?)(?: #.*)?$`, "m").exec(alarmsSource);
  assert.ok(found, `agent_alarms.py defines ${name}`);
  return found[1];
};

// The numbers the template holds are the ones the runbook names.
assert.equal(String(UNKNOWN_RUN_THRESHOLD_MINUTES), "32");
assert.match(alarmsSource, /^UNKNOWN_RUN_THRESHOLD_MINUTES = WAKE_SETTLES_AFTER_SECONDS \/\/ 60$/m, "the Python threshold is the queue's own limits");
assert.equal((RUNNER_TIMEOUT_SECONDS + 60) * 2 / 60, UNKNOWN_RUN_THRESHOLD_MINUTES, "32 minutes is the runner's whole run, plus its recording margin, delivered twice");
assert.equal(python("FEED_LAG_THRESHOLD_SECONDS"), String(FEED_LAG_THRESHOLD_SECONDS));
assert.equal(FEED_LAG_THRESHOLD_SECONDS, RUNNER_TIMEOUT_SECONDS, "a feed is late once it is behind by more than the longest a wake may run");
assert.equal(python("NAMESPACE"), JSON.stringify(AGENT_METRIC_NAMESPACE));
assert.equal(python("SITE_DIMENSION"), JSON.stringify(SITE_DIMENSION));
assert.ok(alarmsSource.includes(`UNKNOWN_RUN_MINUTES, BUDGET_REACHED = "${UNKNOWN_RUN_MINUTES_METRIC}", "${BUDGET_REACHED_METRIC}"`), "the metric names the Python lines print are the alarms' metrics");

function template(add: (scope: Construct) => void): Template {
  const stack = new Stack(new App(), "scratch", { env: { account: "123456789012", region: "us-east-1" } });
  add(new Construct(stack, "piece"));
  return Template.fromStack(stack);
}
const alarmsOf = (t: Template) => Object.entries(t.findResources("AWS::CloudWatch::Alarm"));

// The health piece: a function, its role and policy, a schedule and its permission, and two alarms.
const health = template((scope) => agentHealthPiece(SITE, { graphqlUrl: "https://example123456789012345678.appsync-api.us-east-1.amazonaws.com/graphql", apiId: "exampleapiid" }).add(scope));
health.resourceCountIs("AWS::Lambda::Function", 1);
health.resourceCountIs("AWS::Events::Rule", 1);
health.resourceCountIs("AWS::CloudWatch::Alarm", 4 + MODEL_CREDIT_ALARMS.length);
health.hasResourceProperties("AWS::Events::Rule", { ScheduleExpression: "rate(15 minutes)" });
health.hasResourceProperties("AWS::Lambda::Function", { Environment: { Variables: { PAPYRUS_AGENT_PUBLICATION_ID: SITE, PAPYRUS_GRAPHQL_AUTH: "iam" } } });
const policy = JSON.stringify(Object.values(health.findResources("AWS::IAM::Policy")));
for (const field of AGENT_HEALTH_API_FIELDS) assert.ok(policy.includes(`types/${field}`), `the check may read ${field}`);
for (const forbidden of ["dynamodb:", "sqs:", "Mutation/fields", "s3:", "lambda:Invoke"]) assert.ok(!policy.includes(forbidden), `the health check must not hold ${forbidden}`);
const healthAlarms = alarmsOf(health);
const alarmOfConstruct = (construct: string) => {
  const found = healthAlarms.find(([id]) => id.includes(construct));
  assert.ok(found, `${construct} is in the health piece`);
  return found;
};
const [unknownId, unknown] = alarmOfConstruct("UnknownRunAlarm");
const [budgetId, budget] = alarmOfConstruct("BudgetReachedAlarm");
assert.match(unknownId, /UnknownRunAlarm/);
assert.equal(unknown.Properties.Namespace, AGENT_METRIC_NAMESPACE);
assert.equal(unknown.Properties.MetricName, UNKNOWN_RUN_MINUTES_METRIC);
assert.equal(unknown.Properties.Threshold, UNKNOWN_RUN_THRESHOLD_MINUTES);
assert.equal(unknown.Properties.Statistic, "Maximum");
assert.equal(unknown.Properties.Period, 900);
assert.deepEqual(unknown.Properties.Dimensions, [{ Name: SITE_DIMENSION, Value: SITE }]);
assert.match(budgetId, /BudgetReachedAlarm/);
assert.equal(budget.Properties.MetricName, BUDGET_REACHED_METRIC);
assert.equal(budget.Properties.Statistic, "Sum");
assert.equal(budget.Properties.Threshold, 1);
assert.equal(budget.Properties.Period, 3600);
assert.deepEqual(budget.Properties.Dimensions, [{ Name: SITE_DIMENSION, Value: SITE }]);
const modelCreditAlarmIds = MODEL_CREDIT_ALARMS.map((modelCreditAlarm) => {
  const [modelCreditAlarmId, synthesisedAlarm] = alarmOfConstruct(modelCreditAlarm.construct);
  assert.equal(synthesisedAlarm.Properties.Namespace, AGENT_METRIC_NAMESPACE);
  assert.equal(synthesisedAlarm.Properties.MetricName, modelCreditAlarm.metricName);
  assert.equal(synthesisedAlarm.Properties.Statistic, "Sum");
  assert.equal(synthesisedAlarm.Properties.Threshold, 1);
  assert.equal(synthesisedAlarm.Properties.Period, 3600);
  assert.deepEqual(synthesisedAlarm.Properties.Dimensions, [{ Name: SITE_DIMENSION, Value: SITE }]);
  assert.ok(alarmsSource.includes(`"${modelCreditAlarm.metricName}"`), `the runner prints ${modelCreditAlarm.metricName}`);
  return modelCreditAlarmId;
});
const [modelKeyAgingAlarmId, modelKeyAgingAlarm] = alarmOfConstruct("ModelKeyAgingAlarm");
assert.equal(modelKeyAgingAlarm.Properties.MetricName, MODEL_KEY_AGE_DAYS_METRIC);
assert.equal(modelKeyAgingAlarm.Properties.Statistic, "Maximum");
assert.equal(modelKeyAgingAlarm.Properties.Threshold, MODEL_KEY_WARNING_AGE_DAYS);
assert.deepEqual(modelKeyAgingAlarm.Properties.Dimensions, [{ Name: SITE_DIMENSION, Value: SITE }]);
assert.ok(alarmsSource.includes(`"${MODEL_KEY_AGE_DAYS_METRIC}"`), "the runner prints the key-age metric");
assert.ok(alarmsSource.includes(`= 30, ${MODEL_KEY_WARNING_AGE_DAYS}`), "the warning age is the same on both sides");
const [modelKeyRefusedAlarmId, modelKeyRefusedAlarm] = alarmOfConstruct("ModelKeyRefusedAlarm");
assert.equal(modelKeyRefusedAlarm.Properties.Namespace, AGENT_METRIC_NAMESPACE);
assert.equal(modelKeyRefusedAlarm.Properties.MetricName, MODEL_KEY_REFUSED_METRIC);
assert.equal(modelKeyRefusedAlarm.Properties.Statistic, "Sum");
assert.equal(modelKeyRefusedAlarm.Properties.Threshold, 1);
assert.deepEqual(modelKeyRefusedAlarm.Properties.Dimensions, [{ Name: SITE_DIMENSION, Value: SITE }]);
assert.ok(alarmsSource.includes(`"${MODEL_KEY_REFUSED_METRIC}"`), "the runner prints the key-refused metric");

// The feed-lag alarm: the function's own iterator age, in milliseconds.
const feedStack = new Stack(new App(), "feed", { env: { account: "123456789012", region: "us-east-1" } });
const feed = new lambda.Function(feedStack, "Feed", { runtime: lambda.Runtime.PYTHON_3_12, handler: "handler.handler", code: lambda.Code.fromInline("def handler(e, c): return {}") });
addFeedLagAlarm(feedStack, feed, SITE);
const lag = Object.values(Template.fromStack(feedStack).findResources("AWS::CloudWatch::Alarm"))[0];
assert.equal(lag.Properties.Namespace, "AWS/Lambda");
assert.equal(lag.Properties.MetricName, "IteratorAge");
assert.equal(lag.Properties.Statistic, "Maximum");
assert.equal(lag.Properties.Threshold, FEED_LAG_THRESHOLD_SECONDS * 1000);
assert.equal(lag.Properties.Period, 300);
assert.equal(lag.Properties.TreatMissingData, "notBreaching");

// Both feed pieces carry the feed-lag alarm of their own function: the Item feed's function has no literal name, so the alarm is built where the function is.
const feedSource: ItemChangeFeedSource = {
  streamArn: "arn:aws:dynamodb:us-east-1:123456789012:table/Item-sample/stream/2026-01-01T00:00:00.000",
  graphqlUrl: "https://example123456789012345678.appsync-api.us-east-1.amazonaws.com/graphql",
  apiId: "exampleapiid",
  tenantId: "sample-tenant",
  bucketName: "sample-bucket",
  bucketArn: "arn:aws:s3:::sample-bucket",
};
const feedsSource: ChangeFeedsSource = {
  streams: Object.fromEntries(FEED_TABLES.map((table) => [table, `arn:aws:dynamodb:us-east-1:123456789012:table/${table}-sample/stream/2026-01-01T00:00:00.000`])) as Record<FeedTable, string>,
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
const itemFeed = template((scope) => itemChangeFeedPiece(SITE, feedSource).add(scope));
const changeFeeds = template((scope) => changeFeedsPiece(SITE, feedsSource).add(scope));
for (const [name, t] of [["item feed", itemFeed], ["change feeds", changeFeeds]] as const) {
  const [[id, alarm]] = alarmsOf(t);
  assert.match(id, /FeedLagAlarm/, name);
  assert.equal(alarm.Properties.MetricName, "IteratorAge", name);
  assert.equal(alarm.Properties.Threshold, FEED_LAG_THRESHOLD_SECONDS * 1000, name);
}

// The dead-letter and dropped-tick alarms were built with their pieces.
const wake = template((scope) => wakeQueuePiece(SITE).add(scope));
const [[deadId]] = alarmsOf(wake);
assert.match(deadId, /WakeDeadLetterAlarm/);
const schedule = template((scope) => scheduleGroupPiece(SITE).add(scope));
const [[droppedId]] = alarmsOf(schedule);
assert.match(droppedId, /DroppedTickAlarm/);

// Every alarm of the stack names its construct in the runbook list, and the list holds no alarm the stack does not have. None has an action: the operator listener hears them all.
const built = [deadId, unknownId, budgetId, ...modelCreditAlarmIds, modelKeyAgingAlarmId, modelKeyRefusedAlarmId, droppedId, ...alarmsOf(Template.fromStack(feedStack)).map(([id]) => id)];
const listed = [...alarmsSource.matchAll(/AgentAlarm\(\s*"([A-Za-z]+)"/g)].map((match) => match[1]);
assert.deepEqual([...listed].sort(), ["BudgetReachedAlarm", "DroppedTickAlarm", "FeedLagAlarm", "ModelKeyAgingAlarm", "ModelKeyRefusedAlarm", "OpenAiCreditAlarm", "OtherModelCreditAlarm", "TypeSafeCreditAlarm", "UnknownRunAlarm", "WakeDeadLetterAlarm"]);
for (const construct of listed) assert.ok(built.some((id) => id.includes(construct)), `${construct} is in a template`);
for (const id of built) assert.ok(listed.some((construct) => id.includes(construct)), `${id} has a runbook line`);
for (const t of [health, wake, schedule, Template.fromStack(feedStack)]) {
  for (const [, alarm] of alarmsOf(t)) {
    assert.equal(alarm.Properties.AlarmActions, undefined);
    assert.equal(alarm.Properties.OKActions, undefined);
  }
}

// The handler reads the one variable the piece sets, and nothing lists a table.
const handler = readFileSync(path.join(root, "amplify/functions/agent-health/handler.py"), "utf8");
assert.ok(handler.includes('"PAPYRUS_AGENT_PUBLICATION_ID"'), "the handler reads the variable the piece sets");
// One line for the spec that holds the catalog against these templates (features_backend/agents/agent-alarms.feature).
const summary = [
  ...[health, wake, schedule, itemFeed, changeFeeds].flatMap((t) => alarmsOf(t)),
].map(([id, alarm]) => ({
  construct: listed.find((name) => id.includes(name)),
  namespace: alarm.Properties.Namespace,
  metric: alarm.Properties.MetricName,
  statistic: alarm.Properties.Statistic,
  period: alarm.Properties.Period,
  threshold: alarm.Properties.Threshold,
  actions: alarm.Properties.AlarmActions !== undefined || alarm.Properties.OKActions !== undefined,
}));
console.log(`agent-alarms ${JSON.stringify(summary)}`);
console.log("agent alarms ok");
