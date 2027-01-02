import assert from "node:assert/strict";
import { App, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as sqs from "aws-cdk-lib/aws-sqs";
import {
  addProjectionDeadLetterGrowthAlarm,
  addPublishedPagesFreshness,
  FRESHNESS_TASK,
  UNBUILT_MINUTES_THRESHOLD,
} from "../amplify/publication/freshness-alarms";

// PPY-2d24fe: per-site freshness alarms. Two stacks, as in the site backend: the function in one, the schedule and alarm in another.
const app = new App();
const functionStack = new Stack(app, "Data", { env: { account: "123456789012", region: "us-east-1" } });
const contentActions = new lambda.Function(functionStack, "ContentActions", {
  runtime: lambda.Runtime.PYTHON_3_12,
  handler: "handler.handler",
  code: lambda.Code.fromInline("def handler(event, context): return {}"),
});
const projectionStack = new Stack(app, "Projection", { env: { account: "123456789012", region: "us-east-1" } });
const deadLetterQueue = new sqs.Queue(projectionStack, "ProjectionDeadLetterQueue");
addProjectionDeadLetterGrowthAlarm(projectionStack, deadLetterQueue, "machines-on-machines");
const freshnessStack = new Stack(app, "Freshness", { env: { account: "123456789012", region: "us-east-1" } });
addPublishedPagesFreshness(freshnessStack, contentActions, "machines-on-machines");

const freshness = Template.fromStack(freshnessStack);
const projection = Template.fromStack(projectionStack);
const alarms = (template: Template) => Object.entries(template.findResources("AWS::CloudWatch::Alarm"));

// The schedule asks content-actions for the freshness check every 15 minutes.
const rules = Object.values(freshness.findResources("AWS::Events::Rule"));
assert.equal(rules.length, 1);
assert.equal(rules[0].Properties.ScheduleExpression, "rate(15 minutes)");
const target = rules[0].Properties.Targets[0];
assert.deepEqual(JSON.parse(target.Input), { projectionTask: { task: FRESHNESS_TASK } });
assert.equal(FRESHNESS_TASK, "freshness-check");

// The freshness alarm: the oldest unfinished build's wait, an hour or more, on the function's own metric.
const freshnessAlarms = alarms(freshness);
assert.equal(freshnessAlarms.length, 2);
const [behindId, behind] = freshnessAlarms.find(([id]) => id.startsWith("PublishedPagesBehindAlarm"))!;
assert.match(behindId, /^PublishedPagesBehindAlarm/);
assert.equal(behind.Properties.Namespace, "Papyrus/Projection");
assert.equal(behind.Properties.MetricName, "UnbuiltStoryMinutes");
assert.equal(behind.Properties.Statistic, "Maximum");
assert.equal(behind.Properties.Period, 900);
assert.equal(behind.Properties.Threshold, UNBUILT_MINUTES_THRESHOLD);
assert.equal(UNBUILT_MINUTES_THRESHOLD, 60);
assert.equal(behind.Properties.ComparisonOperator, "GreaterThanOrEqualToThreshold");
assert.equal(behind.Properties.TreatMissingData, "notBreaching");
assert.equal(behind.Properties.Dimensions[0].Name, "FunctionName");
assert.match(behind.Properties.AlarmDescription, /^machines-on-machines: /);

// The redraw of every page has its own alarm, in hours.
const [passId, pass] = freshnessAlarms.find(([id]) => id.startsWith("ItemPagesPassBehindAlarm"))!;
assert.match(passId, /^ItemPagesPassBehindAlarm/);
assert.equal(pass.Properties.MetricName, "ItemPagesPassMinutes");
assert.equal(pass.Properties.Threshold, 360);
assert.equal(pass.Properties.Period, 900);
assert.equal(pass.Properties.TreatMissingData, "notBreaching");

// The dead-letter alarm watches messages arriving in the last hour, not the depth.
const [[growthId, growth]] = alarms(projection);
assert.match(growthId, /^ProjectionDeadLetterGrowthAlarm/);
assert.equal(growth.Properties.Namespace, "AWS/SQS");
assert.equal(growth.Properties.MetricName, "NumberOfMessagesSent");
assert.equal(growth.Properties.Statistic, "Sum");
assert.equal(growth.Properties.Period, 3600);
assert.equal(growth.Properties.Threshold, 1);
assert.equal(growth.Properties.TreatMissingData, "notBreaching");

// No alarm has an action: the operator listener hears every alarm, and the SNS topic keeps only its own alarms.
for (const [, alarm] of [...alarms(freshness), ...alarms(projection)]) {
  assert.equal(alarm.Properties.AlarmActions, undefined);
  assert.equal(alarm.Properties.OKActions, undefined);
}

// Events may invoke the function; nothing else is granted.
const permissions = Object.values(Template.fromStack(functionStack).findResources("AWS::Lambda::Permission"))
  .concat(Object.values(freshness.findResources("AWS::Lambda::Permission")));
assert.equal(permissions.length, 1);
assert.equal(permissions[0].Properties.Principal, "events.amazonaws.com");
assert.equal(Object.keys(freshness.findResources("AWS::IAM::Policy")).length, 0);

console.log("freshness alarms ok");
