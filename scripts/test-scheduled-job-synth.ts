import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { App, Stack } from "aws-cdk-lib";
import { Match, Template } from "aws-cdk-lib/assertions";
import * as iam from "aws-cdk-lib/aws-iam";
import { wakeQueueNames } from "../amplify/agents/wake-queue";
import { parseSiteConfig } from "../infra/amplify-app-shell/lib/site-config";
import { assertImageTagMeetsContract } from "../infra/scheduled-jobs/lib/image-tag";
import { KNOWLEDGE_COMMAND_LINE_ENVIRONMENT, KnowledgeRunStack, knowledgeEnvironment, knowledgeRunLedgerTableNameParameter, knowledgeRunStackName, knowledgeRunStateMachineName } from "../infra/scheduled-jobs/lib/knowledge-pipeline";
import { KNOWLEDGE_STAGE_NAMES, resolveKnowledgeRunConfig } from "../infra/scheduled-jobs/lib/knowledge-run-config";
import { PROJECTION_LOCK_PARAMETER_NAME, PROJECTION_LOCK_TABLE_NAME, ProjectionLockStack } from "../infra/scheduled-jobs/lib/projection-lock-stack";
import { ScheduledContainerJob } from "../infra/scheduled-jobs/lib/scheduled-container-job";

const here = path.dirname(fileURLToPath(import.meta.url));
const examplePath = path.resolve(here, "../infra/amplify-app-shell/examples/shipped.site.json");
const exampleDirectory = path.dirname(examplePath);
const readExample = (): any => JSON.parse(fs.readFileSync(examplePath, "utf8"));
const env = { account: "712236451410", region: "us-east-1" };

function knowledgeStack(change: (site: any) => void = () => {}, imageTag = "test") {
  const raw = readExample();
  change(raw);
  const config = resolveKnowledgeRunConfig(parseSiteConfig(raw), process.env, exampleDirectory);
  const app = new App();
  const stack = new KnowledgeRunStack(app, "KnowledgeRun", config, { env, imageTag });
  return { stack, template: Template.fromStack(stack), config };
}

/** The state machine definition with CloudFormation references replaced by "<ref>". */
function definitionOf(template: Template): any {
  const [machine] = Object.values(template.findResources("AWS::StepFunctions::StateMachine"));
  const definition = machine.Properties.DefinitionString;
  const text = typeof definition === "string"
    ? definition
    : (definition["Fn::Join"][1] as unknown[]).map((part) => (typeof part === "string" ? part : "<ref>")).join("");
  return JSON.parse(text);
}

function policyStatements(template: Template, roleLogicalIdPrefix: string): any[] {
  return Object.entries(template.findResources("AWS::IAM::Policy"))
    .filter(([id]) => id.startsWith(roleLogicalIdPrefix))
    .flatMap(([, resource]) => resource.Properties.PolicyDocument.Statement);
}

const statementsOf = (built: { template: Template }, sid: string): any =>
  policyStatements(built.template, "JobTaskRoleDefaultPolicy").find((statement) => statement.Sid === sid);

// The example opts in to monitor stories; the base stack here is the template without that optional step (it is tested below and per example).
const { stack, template, config } = knowledgeStack((site) => { delete site.knowledgeRun.monitorStories; });
const everything = JSON.stringify(template.toJSON());
const stages = [...KNOWLEDGE_STAGE_NAMES];

// Networking: public subnets only, no NAT, gateway endpoints, egress-only security group.
assert.equal(Object.keys(template.findResources("AWS::EC2::NatGateway")).length, 0);
assert.equal(Object.keys(template.findResources("AWS::EC2::EIP")).length, 0);
template.resourceCountIs("AWS::EC2::Subnet", 2);
for (const subnet of Object.values(template.findResources("AWS::EC2::Subnet"))) {
  assert.equal(subnet.Properties.MapPublicIpOnLaunch, true);
}
const endpointServices = Object.values(template.findResources("AWS::EC2::VPCEndpoint")).map((endpoint) => JSON.stringify(endpoint.Properties.ServiceName));
assert.equal(endpointServices.length, 2);
assert.ok(endpointServices.some((service) => service.endsWith('.s3"') || service.includes(".s3")), "S3 gateway endpoint");
assert.ok(endpointServices.some((service) => service.includes(".dynamodb")), "DynamoDB gateway endpoint");
for (const endpoint of Object.values(template.findResources("AWS::EC2::VPCEndpoint"))) {
  assert.equal(endpoint.Properties.VpcEndpointType, "Gateway");
}
assert.equal(Object.keys(template.findResources("AWS::EC2::SecurityGroupIngress")).length, 0);
for (const group of Object.values(template.findResources("AWS::EC2::SecurityGroup"))) {
  assert.equal(group.Properties.SecurityGroupIngress, undefined, "the task security group admits nothing");
  assert.equal(group.Properties.SecurityGroupEgress.length, 1);
}

// Stages: strict order, Fargate RunTask.sync, public IP, retries with backoff, timeouts, Fail on failure.
const definition = definitionOf(template);
assert.equal(definition.QueryLanguage, "JSONata");
assert.equal(definition.StartAt, stages[0]);
const taskStateNames = Object.keys(definition.States).filter((name) => definition.States[name].Type === "Task");
assert.deepEqual(taskStateNames, [...stages, "trend-drafts"], "task states exist in stage order, then the optional trend-drafts step");
stages.forEach((name, index) => {
  const state = definition.States[name];
  assert.match(state.Resource, /:states:::ecs:runTask\.sync$/);
  assert.equal(state.Arguments.LaunchType, "FARGATE");
  assert.equal(state.Arguments.NetworkConfiguration.AwsvpcConfiguration.AssignPublicIp, "ENABLED");
  assert.deepEqual(state.Arguments.Overrides.ContainerOverrides[0].Command, ["papyrus", "knowledge", "runs", "run-cloud-stage", "--stage", name]);
  assert.equal(state.Arguments.Overrides.ContainerOverrides[0].Name, "job");
  assert.equal(state.TimeoutSeconds, 7200);
  assert.equal(state.Next, index + 1 < stages.length ? stages[index + 1] : "Run-trend-drafts");
  assert.equal(state.Retry.length, 1);
  assert.deepEqual(
    { ...state.Retry[0], ErrorEquals: undefined },
    { ErrorEquals: undefined, IntervalSeconds: 60, MaxAttempts: 2, BackoffRate: 2, JitterStrategy: "FULL" },
  );
  assert.ok(state.Retry[0].ErrorEquals.includes("States.TaskFailed"));
  assert.deepEqual(state.Catch, [{ ErrorEquals: ["States.ALL"], Next: `Failed-${name}` }]);
  assert.equal(definition.States[`Failed-${name}`].Type, "Fail");
});
assert.equal(stages[stages.length - 1], "projection", "projection is the last stage");
assert.equal(definition.States.Done.Type, "Succeed");
assert.equal(
  Object.entries<any>(definition.States).filter(([, state]) => state.Next === "projection").map(([name]) => name).join(),
  "wiki-sync",
  "only wiki-sync continues into projection",
);
assert.ok(
  stages.every((name) => definition.States[name].Catch[0].Next.startsWith("Failed-")),
  "a failed stage goes to a Fail state, never on to the next stage",
);

// The optional trend-drafts step: off by default, after projection, and a failure never fails the run.
const trendParameters = template.toJSON().Parameters;
assert.equal(trendParameters.TrendDraftsEnabled.Default, "false");
assert.deepEqual(trendParameters.TrendDraftsEnabled.AllowedValues, ["true", "false"]);
assert.equal(trendParameters.TrendDraftsEndpoint.Default, "");
assert.equal(trendParameters.TrendDraftsSnapshotUrl.Default, "");
const trendGate = definition.States["Run-trend-drafts"];
assert.equal(trendGate.Type, "Choice");
assert.equal(definition.States.projection.Next, "Run-trend-drafts", "the step runs only after projection has published the snapshot");
assert.equal(trendGate.Choices.length, 1);
assert.equal(trendGate.Choices[0].Next, "trend-drafts");
assert.equal(trendGate.Default, "Done", "disabled: the run ends as before");
assert.match(trendGate.Choices[0].Condition, /^\{% '.*' = 'true' %\}$/);
const trendState = definition.States["trend-drafts"];
assert.deepEqual(trendState.Arguments.Overrides.ContainerOverrides[0].Command, ["python", "/opt/papyrus-jobs/trend_drafts.py"]);
assert.equal(trendState.Next, "Done");
assert.deepEqual(trendState.Catch, [{ ErrorEquals: ["States.ALL"], Next: "Done" }], "a failure is swallowed, not a Fail state");
assert.equal(trendState.Retry[0].MaxAttempts, 0);
assert.equal(definition.States["Failed-trend-drafts"], undefined);
assert.ok(
  trendState.Arguments.Overrides.ContainerOverrides[0].Environment.some((entry: any) => entry.Name === "TREND_DRAFTS_ENDPOINT"),
  "the endpoint reaches the step",
);
assert.ok(!everything.includes("sk-"), "no key anywhere in the template");

// The optional monitor-stories step: absent unless the site opts in with knowledgeRun.monitorStories, then off by default, after trend-drafts, never failing the run.
assert.equal(definition.States["monitor-stories"], undefined, "no monitorStories block: no step");
assert.equal(definition.States["Run-monitor-stories"], undefined);
assert.equal(trendParameters.MonitorStoriesEnabled, undefined, "no monitorStories block: the template has no extra parameter");
assert.ok(!("MONITOR_STORIES_LIMIT" in Object.fromEntries(
  (Object.values(template.findResources("AWS::ECS::TaskDefinition"))[0] as any).Properties.ContainerDefinitions[0].Environment.map((entry: any) => [entry.Name, entry.Value]),
)));
{
  const withStories = knowledgeStack((site) => { site.knowledgeRun.monitorStories = { limit: 2 }; });
  const storiesDefinition = definitionOf(withStories.template);
  const storiesParameters = withStories.template.toJSON().Parameters;
  assert.equal(storiesParameters.MonitorStoriesEnabled.Default, "false");
  assert.deepEqual(storiesParameters.MonitorStoriesEnabled.AllowedValues, ["true", "false"]);
  assert.equal(storiesDefinition.States["trend-drafts"].Next, "Run-monitor-stories", "the step comes after trend-drafts");
  assert.deepEqual(storiesDefinition.States["trend-drafts"].Catch, [{ ErrorEquals: ["States.ALL"], Next: "Run-monitor-stories" }]);
  assert.equal(storiesDefinition.States["Run-trend-drafts"].Default, "Run-monitor-stories", "trend drafts off: straight on to the next optional step");
  const storiesGate = storiesDefinition.States["Run-monitor-stories"];
  assert.equal(storiesGate.Type, "Choice");
  assert.equal(storiesGate.Choices.length, 1);
  assert.equal(storiesGate.Choices[0].Next, "monitor-stories");
  assert.equal(storiesGate.Default, "Done", "disabled: the run ends as before");
  assert.match(storiesGate.Choices[0].Condition, /^\{% '.*' = 'true' %\}$/);
  const storiesState = storiesDefinition.States["monitor-stories"];
  assert.deepEqual(storiesState.Arguments.Overrides.ContainerOverrides[0].Command, ["python", "/opt/papyrus-jobs/monitor_stories.py"]);
  assert.equal(storiesState.Next, "Done");
  assert.deepEqual(storiesState.Catch, [{ ErrorEquals: ["States.ALL"], Next: "Done" }], "a failure is swallowed, not a Fail state");
  assert.equal(storiesState.Retry[0].MaxAttempts, 0);
  assert.equal(storiesDefinition.States["Failed-monitor-stories"], undefined);
  assert.ok(storiesState.Arguments.Overrides.ContainerOverrides[0].Environment.some((entry: any) => entry.Name === "MONITOR_STORIES_ENDPOINT"), "the endpoint reaches the step");
  const storiesEnvironment = Object.fromEntries(
    (Object.values(withStories.template.findResources("AWS::ECS::TaskDefinition"))[0] as any).Properties.ContainerDefinitions[0].Environment.map((entry: any) => [entry.Name, entry.Value]),
  );
  assert.equal(storiesEnvironment.MONITOR_STORIES_LIMIT, "2");
  assert.equal(storiesEnvironment.KNOWLEDGE_LEDGER_TABLE !== undefined, true, "the step finds the ledger table it writes its cost row to");
  assert.equal(knowledgeStack((site) => { site.knowledgeRun.monitorStories = {}; }).config.monitorStories?.limit, 3, "the default is three a run");
}

// Execution input contract: JSONata expressions over the execution context, per stage.
const environmentOverrides = Object.fromEntries(
  definition.States["snapshot"].Arguments.Overrides.ContainerOverrides[0].Environment.map((entry: any) => [entry.Name, entry.Value]),
);
assert.match(environmentOverrides.KNOWLEDGE_PUBLICATION, /^\{% \$exists\(\$states\.context\.Execution\.Input\.publication\) \? .* : 'shipped' %\}$/);
assert.equal(environmentOverrides.KNOWLEDGE_EXECUTION_NAME, "{% $states.context.Execution.Name %}");
assert.equal(environmentOverrides.KNOWLEDGE_EXECUTION_START, "{% $states.context.Execution.StartTime %}");
assert.match(environmentOverrides.KNOWLEDGE_FAIL_STAGE, /Execution\.Input\.failStage.* : '' %\}$/);

// State machine type, logging, tracing.
template.hasResourceProperties("AWS::StepFunctions::StateMachine", {
  StateMachineType: "STANDARD",
  LoggingConfiguration: { Level: "ERROR" },
  TracingConfiguration: { Enabled: false },
});
template.hasResourceProperties("AWS::Logs::LogGroup", { RetentionInDays: 30 });

// Task definition: one ARM64 Graviton definition, 4 vCPU / 16 GB / 40 GiB, container "job", awslogs, static env.
template.resourceCountIs("AWS::ECS::TaskDefinition", 1);
template.hasResourceProperties("AWS::ECS::TaskDefinition", {
  Cpu: "4096",
  Memory: "16384",
  EphemeralStorage: { SizeInGiB: 40 },
  RuntimePlatform: { CpuArchitecture: "ARM64", OperatingSystemFamily: "LINUX" },
  RequiresCompatibilities: ["FARGATE"],
  ContainerDefinitions: [Match.objectLike({ Name: "job", LogConfiguration: Match.objectLike({ LogDriver: "awslogs" }) })],
});
const taskDefinition = Object.values(template.findResources("AWS::ECS::TaskDefinition"))[0];
const staticEnvironment = Object.fromEntries(taskDefinition.Properties.ContainerDefinitions[0].Environment.map((entry: any) => [entry.Name, entry.Value]));
assert.deepEqual(Object.keys(staticEnvironment).sort(), [
  "AWS_REGION", "HF_HOME", "HF_HUB_OFFLINE", "KNOWLEDGE_ALLOW_TEST_FAILURE", "KNOWLEDGE_BEATS_CONFIG", "KNOWLEDGE_CONTENT_ACTIONS_FUNCTION", "KNOWLEDGE_AMPLIFY_APP_ID", "PAPYRUS_PLUGINS",
  "KNOWLEDGE_APPSYNC_API_ID", "KNOWLEDGE_CONCEPT_KINDS", "KNOWLEDGE_DECISION_KEY_PARAMETER", "KNOWLEDGE_LEDGER_TABLE", "KNOWLEDGE_MONITOR_SOURCES", "KNOWLEDGE_MONITOR_SUGGESTIONS", "KNOWLEDGE_OPENAI_KEY_PARAMETER", "KNOWLEDGE_PUBLICATION", "KNOWLEDGE_SETTINGS_ARCHIVE", "KNOWLEDGE_SITE_BRANCH",
  "KNOWLEDGE_SITE_REPO", "KNOWLEDGE_STATE_BUCKET", "KNOWLEDGE_STATIC_SUBDIR", "PAPYRUS_EDGE_DISTRIBUTION_ID", "PAPYRUS_PROJECTION_LOCK_TABLE",
  "PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_PROJECTION_LOCK_WAIT_SECONDS", "PAPYRUS_PROVENANCE", "PAPYRUS_PUBLICATION_KIND", "PAPYRUS_TENANT_ID", "PAPYRUS_SITE_BUCKET", "TREND_DRAFTS_MAX_AGE_DAYS",
].sort());
assert.equal(staticEnvironment.TREND_DRAFTS_MAX_AGE_DAYS, "1", "the trend-drafts step accepts a snapshot one day older than the execution by default");
const withTrendKnobs = knowledgeStack((site) => { site.knowledgeRun.trendWindowDays = 14; site.knowledgeRun.trendSnapshotMaxAgeDays = 3; site.knowledgeRun.trendCooldownDays = 0; });
const trendEnvironment = Object.fromEntries(
  (Object.values(withTrendKnobs.template.findResources("AWS::ECS::TaskDefinition"))[0] as any).Properties.ContainerDefinitions[0].Environment.map((entry: any) => [entry.Name, entry.Value]),
);
assert.ok(!("TREND_DRAFTS_WINDOW_DAYS" in trendEnvironment), "trendWindowDays is retired: accepted, no variable");
assert.equal(trendEnvironment.TREND_DRAFTS_MAX_AGE_DAYS, "3");
assert.ok(!("TREND_DRAFTS_COOLDOWN_DAYS" in trendEnvironment), "trendCooldownDays is retired: accepted, no variable");
assert.equal(staticEnvironment.PAPYRUS_PROJECTION_LOCK_TABLE, PROJECTION_LOCK_TABLE_NAME);
assert.equal(staticEnvironment.PAPYRUS_PROJECTION_LOCK_WAIT_SECONDS, "1800");
assert.equal(staticEnvironment.KNOWLEDGE_MONITOR_SOURCES, "huggingface,routed");
assert.equal(staticEnvironment.KNOWLEDGE_CONCEPT_KINDS, "task,technique,concept,model_family");
const withoutMonitors = knowledgeStack((site) => { delete site.knowledgeRun.monitorSources; delete site.knowledgeRun.monitorWeeks; delete site.knowledgeRun.monitorSuggestions; });
const plainEnvironment = Object.fromEntries(
  (Object.values(withoutMonitors.template.findResources("AWS::ECS::TaskDefinition"))[0] as any).Properties.ContainerDefinitions[0].Environment.map((entry: any) => [entry.Name, entry.Value]),
);
assert.ok(!("KNOWLEDGE_MONITOR_SOURCES" in plainEnvironment), "monitor records are opt-in: no source set, no variable");
assert.ok(!("KNOWLEDGE_MONITOR_WEEKS" in staticEnvironment), "no monitorWeeks in the example config: no variable, so every record counts (all history)");
const withMonitors = knowledgeStack((site) => { site.knowledgeRun.monitorSources = ["huggingface"]; site.knowledgeRun.monitorWeeks = 26; site.knowledgeRun.monitorSuggestions = 5; });
const monitorEnvironment = Object.fromEntries(
  (Object.values(withMonitors.template.findResources("AWS::ECS::TaskDefinition"))[0] as any).Properties.ContainerDefinitions[0].Environment.map((entry: any) => [entry.Name, entry.Value]),
);
assert.equal(monitorEnvironment.KNOWLEDGE_MONITOR_SOURCES, "huggingface");
assert.equal(monitorEnvironment.KNOWLEDGE_MONITOR_WEEKS, "26");
assert.equal(monitorEnvironment.KNOWLEDGE_MONITOR_SUGGESTIONS, "5");
const withRouted = knowledgeStack((site) => { site.knowledgeRun.monitorSources = ["routed"]; });
const routedEnvironment = Object.fromEntries(
  (Object.values(withRouted.template.findResources("AWS::ECS::TaskDefinition"))[0] as any).Properties.ContainerDefinitions[0].Environment.map((entry: any) => [entry.Name, entry.Value]),
);
assert.equal(routedEnvironment.KNOWLEDGE_MONITOR_SOURCES, "routed", "routed References are a monitor source of their own");
// Excluded source hosts: no list, no variable; a list reaches the tasks as one comma-separated variable the trend-drafts and monitor-stories steps turn into --exclude-host flags.
assert.ok(!("KNOWLEDGE_EXCLUDED_SOURCE_HOSTS" in staticEnvironment), "no excludedSourceHosts: no variable");
const withExcluded = knowledgeStack((site) => { site.knowledgeRun.excludedSourceHosts = ["ipwatchdog.com", "news.example.org", "ipwatchdog.com"]; });
const excludedEnvironment = Object.fromEntries(
  (Object.values(withExcluded.template.findResources("AWS::ECS::TaskDefinition"))[0] as any).Properties.ContainerDefinitions[0].Environment.map((entry: any) => [entry.Name, entry.Value]),
);
assert.equal(excludedEnvironment.KNOWLEDGE_EXCLUDED_SOURCE_HOSTS, "ipwatchdog.com,news.example.org", "sorted, de-duplicated, comma-separated");
assert.ok(!("KNOWLEDGE_AUTHORING_ROLE_ARN" in staticEnvironment), "the task role signs AppSync itself; there is no role to assume");
assert.equal(staticEnvironment.PAPYRUS_PUBLICATION_KIND, "s3-projection");
assert.equal(staticEnvironment.PAPYRUS_PLUGINS, "newsletter,reader-steering", "the plugin list comes from site config");
assert.equal(staticEnvironment.KNOWLEDGE_AMPLIFY_APP_ID, "dkycd9pntgo6d");
assert.equal(staticEnvironment.KNOWLEDGE_CONTENT_ACTIONS_FUNCTION, "amplify-dkycd9pntgo6d-mai-papyruscontentactionsE8B-p01l4veHquVE");

// ECR repository.
template.hasResourceProperties("AWS::ECR::Repository", {
  RepositoryName: "papyrus-scheduled-jobs/knowledge-run",
  ImageScanningConfiguration: { ScanOnPush: true },
  ImageTagMutability: "IMMUTABLE",
  LifecyclePolicy: { LifecyclePolicyText: Match.stringLikeRegexp('"countNumber":10') },
});
assert.ok(JSON.stringify(taskDefinition.Properties.ContainerDefinitions[0].Image).endsWith(`"/",{"Ref":"JobRepositoryB1C7F3D3"},":test"]]}`), "image tag comes from context");
assert.ok(
  JSON.stringify(knowledgeStack(() => {}, "placeholder").template.toJSON()).includes(':placeholder"'),
  "a placeholder tag synthesizes",
);

// State bucket and ledger.
template.hasResourceProperties("AWS::S3::Bucket", {
  VersioningConfiguration: { Status: "Enabled" },
  BucketEncryption: { ServerSideEncryptionConfiguration: [{ ServerSideEncryptionByDefault: { SSEAlgorithm: "AES256" } }] },
  PublicAccessBlockConfiguration: { BlockPublicAcls: true, BlockPublicPolicy: true, IgnorePublicAcls: true, RestrictPublicBuckets: true },
  LifecycleConfiguration: {
    Rules: [
      Match.objectLike({ NoncurrentVersionExpiration: { NoncurrentDays: 90 }, Status: "Enabled" }),
      Match.objectLike({ Prefix: "runs/", ExpirationInDays: 120, Status: "Enabled" }),
    ],
  },
});
template.hasResource("AWS::S3::Bucket", { DeletionPolicy: "Retain", UpdateReplacePolicy: "Retain" });
template.hasResourceProperties("AWS::S3::BucketPolicy", {
  PolicyDocument: { Statement: Match.arrayWith([Match.objectLike({ Effect: "Deny", Condition: { Bool: { "aws:SecureTransport": "false" } } })]) },
});
template.hasResourceProperties("AWS::DynamoDB::Table", {
  BillingMode: "PAY_PER_REQUEST",
  KeySchema: [{ AttributeName: "publication", KeyType: "HASH" }, { AttributeName: "runKey", KeyType: "RANGE" }],
  PointInTimeRecoverySpecification: { PointInTimeRecoveryEnabled: true },
  TimeToLiveSpecification: { AttributeName: "expiresAt", Enabled: true },
});
template.hasResource("AWS::DynamoDB::Table", { DeletionPolicy: "Retain", UpdateReplacePolicy: "Retain" });

// Alarms and SNS. The address comes from an SSM parameter reference, never inline.
const subscription = Object.values(template.findResources("AWS::SNS::Subscription"))[0];
assert.equal(subscription.Properties.Protocol, "email");
assert.ok(subscription.Properties.Endpoint.Ref, "the endpoint is a reference");
const parameter = template.toJSON().Parameters[subscription.Properties.Endpoint.Ref];
assert.equal(parameter.Type, "AWS::SSM::Parameter::Value<String>");
assert.equal(parameter.Default, "/papyrus/shipped/knowledge-run/alarm-email");
assert.ok(!everything.includes("@"), "no e-mail address anywhere in the template");
template.hasResourceProperties("AWS::CloudWatch::Alarm", {
  ComparisonOperator: "GreaterThanOrEqualToThreshold",
  Threshold: 1,
  EvaluationPeriods: 1,
  TreatMissingData: "notBreaching",
  AlarmActions: [{ Ref: Match.stringLikeRegexp("^JobAlarmTopic") }],
  Metrics: Match.arrayWith([
    Match.objectLike({ Expression: "FILL(failed, 0) + FILL(timedOut, 0)" }),
    Match.objectLike({ MetricStat: Match.objectLike({ Metric: Match.objectLike({ MetricName: "ExecutionsFailed" }), Period: 300 }) }),
    Match.objectLike({ MetricStat: Match.objectLike({ Metric: Match.objectLike({ MetricName: "ExecutionsTimedOut" }) }) }),
  ]),
});
assert.ok(!everything.includes("ExecutionsAborted"), "the aborted metric cannot tell a requested stop, so no alarm counts it");

const REQUESTED_STOP_CAUSES: string[] = JSON.parse(fs.readFileSync(path.resolve(here, "../infra/scheduled-jobs/test/requested-stop-causes.json"), "utf8"));

function abortRulesOf(jobTemplate: Template): any[] {
  return Object.values<any>(jobTemplate.findResources("AWS::Events::Rule")).filter((rule) => rule.Properties.EventPattern);
}

function assertEveryUnrequestedAbortNotifies(jobTemplate: Template, causeFilter: object): void {
  const [stateMachineLogicalId] = Object.keys(jobTemplate.findResources("AWS::StepFunctions::StateMachine"));
  const [alarmTopicLogicalId] = Object.keys(jobTemplate.findResources("AWS::SNS::Topic"));
  const abortRules = abortRulesOf(jobTemplate);
  assert.equal(abortRules.length, 1, "one abort rule per state machine");
  const [{ Properties: rule }] = abortRules;
  assert.deepEqual(rule.EventPattern, {
    source: ["aws.states"],
    "detail-type": ["Step Functions Execution Status Change"],
    detail: { status: ["ABORTED"], stateMachineArn: [{ Ref: stateMachineLogicalId }], ...causeFilter },
  });
  assert.equal(rule.State, "ENABLED");
  assert.equal(rule.EventBusName, undefined, "Step Functions sends its events to the default bus");
  assert.equal(rule.Targets.length, 1);
  const [target] = rule.Targets;
  assert.deepEqual(target.Arn, { Ref: alarmTopicLogicalId });
  assert.deepEqual(Object.values(target.InputTransformer.InputPathsMap).sort(), ["$.detail.cause", "$.detail.executionArn", "$.detail.name"]);
  assert.ok(JSON.stringify(target.InputTransformer.InputTemplate).includes(JSON.stringify({ "Fn::GetAtt": [stateMachineLogicalId, "Name"] })), "the message names the state machine");
  assert.equal(Object.keys(jobTemplate.findResources("AWS::SNS::TopicPolicy")).length, 0, "a topic policy would replace the default one that lets the CloudWatch alarms publish");
  const roleLogicalId = target.RoleArn["Fn::GetAtt"][0];
  const [trust, ...otherTrusts] = jobTemplate.findResources("AWS::IAM::Role")[roleLogicalId].Properties.AssumeRolePolicyDocument.Statement;
  assert.equal(otherTrusts.length, 0);
  assert.deepEqual(trust, {
    Action: "sts:AssumeRole", Effect: "Allow", Principal: { Service: "events.amazonaws.com" }, Condition: { StringEquals: { "aws:SourceAccount": env.account } },
  });
  assert.deepEqual(
    policyStatements(jobTemplate, "JobAbortNotificationRoleDefaultPolicy"),
    [{ Action: "sns:Publish", Effect: "Allow", Resource: { Ref: alarmTopicLogicalId } }],
    "the rule may publish to this alarm topic and do nothing else",
  );
}

const EVERY_CAUSE_BUT_A_REQUESTED_STOP = {
  $or: [{ cause: [{ "anything-but": REQUESTED_STOP_CAUSES }] }, { cause: [{ exists: false }] }, { cause: [""] }],
};
assert.deepEqual(REQUESTED_STOP_CAUSES, ["job cancelled", "job expired"], "no third cause is silenced without changing this line");
assertEveryUnrequestedAbortNotifies(template, EVERY_CAUSE_BUT_A_REQUESTED_STOP);

// Missed week: CloudWatch cannot look back 8 days, so a daily watchdog publishes the days since the last success.
template.hasResourceProperties("AWS::CloudWatch::Alarm", {
  MetricName: "DaysSinceLastSuccess",
  Namespace: "Papyrus/ScheduledJob",
  Dimensions: [{ Name: "Job", Value: "knowledge-run" }, { Name: "Publication", Value: "shipped" }],
  Statistic: "Maximum",
  Period: 86400,
  EvaluationPeriods: 1,
  Threshold: 8,
  ComparisonOperator: "GreaterThanOrEqualToThreshold",
  TreatMissingData: "breaching",
  AlarmActions: [{ Ref: Match.stringLikeRegexp("^JobAlarmTopic") }],
});
template.hasResourceProperties("AWS::Lambda::Function", { Runtime: "python3.12", Architectures: ["arm64"], Environment: { Variables: Match.objectLike({ JOB: "knowledge-run", PUBLICATION: "shipped" }) } });
template.hasResourceProperties("AWS::Events::Rule", { ScheduleExpression: "cron(17 12 * * ? *)" });
// boto3 names the Step Functions client "stepfunctions" ("states" is the IAM prefix, not a boto3 service); the first deploy had it wrong.
const watchdog: any = Object.values(template.findResources("AWS::Lambda::Function")).find((fn: any) => fn.Properties.Description?.startsWith("Publishes the days since"));
assert.ok(watchdog, "the watchdog function exists");
assert.match(watchdog.Properties.Code.ZipFile, /boto3\.client\("stepfunctions"\)/);
assert.doesNotMatch(watchdog.Properties.Code.ZipFile, /boto3\.client\("states"\)/);
const watchdogStatements = policyStatements(template, "JobMissedWeekWatchdogServiceRoleDefaultPolicy");
assert.deepEqual(watchdogStatements.map((statement: any) => statement.Action).sort(), ["cloudwatch:PutMetricData", "states:ListExecutions"]);

// Schedule and its role.
template.hasResourceProperties("AWS::Scheduler::Schedule", {
  ScheduleExpression: "cron(0 5 * * ? *)",
  ScheduleExpressionTimezone: "UTC",
  State: "ENABLED",
  FlexibleTimeWindow: { Mode: "OFF" },
  Target: Match.objectLike({ Input: '{"publication":"shipped"}', Arn: { Ref: Match.stringLikeRegexp("^JobStateMachine") } }),
});
const scheduleStatements = policyStatements(template, "JobScheduleRoleDefaultPolicy");
assert.equal(scheduleStatements.length, 1);
assert.deepEqual(scheduleStatements[0].Action, "states:StartExecution");
assert.ok(scheduleStatements[0].Resource.Ref.startsWith("JobStateMachine"));
assert.equal(knowledgeStack((site) => { site.knowledgeRun.scheduleState = "DISABLED"; site.knowledgeRun.schedule = "cron(0 6 ? * TUE *)"; }).template
  .findResources("AWS::Scheduler::Schedule")["JobSchedule08391582"].Properties.State, "DISABLED");

// Task role: least privilege, SSM and not Secrets Manager.
const taskStatements = policyStatements(template, "JobTaskRoleDefaultPolicy");
const allowedActions = new Set([
  "s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts", "s3:ListBucket", "s3:GetBucketLocation",
  "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:Query", "dynamodb:BatchGetItem", "dynamodb:BatchWriteItem",
  "ssm:GetParameter", "appsync:GraphQL", "appsync:GetGraphqlApi", "lambda:GetFunctionConfiguration", "amplify:ListJobs", "cloudfront:CreateInvalidation",
]);
for (const statement of taskStatements) {
  const actions = ([] as string[]).concat(statement.Action);
  for (const action of actions) assert.ok(allowedActions.has(action), `unexpected task role action ${action}`);
  assert.ok(!actions.some((action) => action.includes("*")), "no wildcard actions");
  assert.equal(statement.Effect, "Allow");
  assert.notEqual(statement.Resource, "*", `${statement.Sid} must name its resources`);
  assert.ok(!([] as string[]).concat(statement.Resource).includes("*"));
}
const statementBySid = (sid: string) => taskStatements.find((statement) => statement.Sid === sid);
assert.deepEqual(statementBySid("ProjectionLockTable").Action, ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem"]);
assert.deepEqual(statementBySid("ProjectionLockTable").Resource, "arn:aws:dynamodb:us-east-1:712236451410:table/papyrus-projection-locks");
assert.deepEqual(statementBySid("ReadParameters").Resource, [
  `arn:aws:ssm:us-east-1:712236451410:parameter${PROJECTION_LOCK_PARAMETER_NAME}`,
  "arn:aws:ssm:us-east-1:712236451410:parameter/papyrus/shipped/openai-api-key",
  statementBySid("ReadParameters").Resource[2],
]);
assert.match(statementBySid("ReadParameters").Resource[2], /^arn:aws:ssm:us-east-1:\d{12}:parameter\/papyrus\/shared\/typesafe-api-key$/, "the entity step reads the Jev key, and only that parameter");
assert.equal(staticEnvironment.KNOWLEDGE_DECISION_KEY_PARAMETER, "/papyrus/shared/typesafe-api-key", "the entity step asks Jev with the shared TypeSafe key unless the site names its own");
assert.deepEqual(statementBySid("SignAppSyncRequests").Resource, [
  "arn:aws:appsync:us-east-1:712236451410:apis/6sw6454pozbgvdgm233gqkxsxu/types/Query/fields/*",
  "arn:aws:appsync:us-east-1:712236451410:apis/6sw6454pozbgvdgm233gqkxsxu/types/Mutation/fields/*",
]);
assert.deepEqual(
  statementBySid("ReadContentActionsConfiguration").Resource,
  "arn:aws:lambda:us-east-1:712236451410:function:amplify-dkycd9pntgo6d-mai-papyruscontentactionsE8B-p01l4veHquVE",
);
assert.deepEqual(statementBySid("ReadContentActionsConfiguration").Action, "lambda:GetFunctionConfiguration");
assert.deepEqual(statementBySid("ReadDeployedCommit").Resource, [
  "arn:aws:amplify:us-east-1:712236451410:apps/dkycd9pntgo6d/branches/main",
  "arn:aws:amplify:us-east-1:712236451410:apps/dkycd9pntgo6d/branches/main/jobs/*",
]);
assert.deepEqual(statementBySid("SiteBucketObjects").Resource, `arn:aws:s3:::${config.siteBucket}/*`);
assert.deepEqual(statementBySid("SiteBucketList").Resource, `arn:aws:s3:::${config.siteBucket}`);
assert.deepEqual(statementBySid("InvalidateEdge").Resource, "arn:aws:cloudfront::712236451410:distribution/EUQZ249T4OKXH");
assert.ok(!everything.toLowerCase().includes("secretsmanager"), "SSM only: no Secrets Manager anywhere");
template.hasResourceProperties("AWS::IAM::Role", {
  AssumeRolePolicyDocument: { Statement: [Match.objectLike({ Principal: { Service: "ecs-tasks.amazonaws.com" } })] },
});

// Outputs, tags, termination protection, stack name.
assert.deepEqual(
  Object.keys(template.toJSON().Outputs).sort(),
  ["AlarmTopicArn", "ClusterName", "LedgerTableName", "RepositoryUri", "StateBucketName", "StateMachineArn", "TaskDefinitionArn"],
);
assert.equal(stack.terminationProtection, true);
assert.equal(stack.stackName, "papyrus-scheduled-job-knowledge-run-shipped");
assert.equal(knowledgeRunStackName("shipped"), "papyrus-scheduled-job-knowledge-run-shipped");

const [ledgerLogicalId] = Object.keys(template.findResources("AWS::DynamoDB::Table"));
assert.match(ledgerLogicalId, /^JobLedgerTable[0-9A-F]{8}$/, "the staff door's right and its check are on names made from this logical id");
template.resourceCountIs("AWS::SSM::Parameter", 1);
template.hasResourceProperties("AWS::SSM::Parameter", { Name: "/papyrus/shipped/knowledge-run/ledger-table-name", Type: "String", Value: { Ref: ledgerLogicalId } });
assert.equal(knowledgeRunLedgerTableNameParameter("shipped"), "/papyrus/shipped/knowledge-run/ledger-table-name");
assert.ok(Object.values<any>(template.toJSON().Outputs).every((output) => output.Export === undefined), "no export, so no other stack can hold this one back");

for (const type of ["AWS::S3::Bucket", "AWS::DynamoDB::Table", "AWS::StepFunctions::StateMachine", "AWS::ECS::Cluster", "AWS::ECR::Repository", "AWS::SNS::Topic", "AWS::CloudWatch::Alarm", "AWS::EC2::VPC"]) {
  for (const [id, resource] of Object.entries<any>(template.findResources(type))) {
    const tags = Object.fromEntries((resource.Properties.Tags ?? []).map((tag: any) => [tag.Key, tag.Value]));
    assert.equal(tags.Project, "Papyrus", `${id} tagged Project`);
    assert.equal(tags.Publication, "shipped", `${id} tagged Publication`);
  }
}

// The lock table lives in its own stack with an SSM parameter holding its name.
const lockApp = new App();
const lockStack = new ProjectionLockStack(lockApp, "ProjectionLock", { env });
const lockTemplate = Template.fromStack(lockStack);
assert.equal(lockStack.stackName, "papyrus-projection-lock");
assert.equal(lockStack.terminationProtection, true);
lockTemplate.resourceCountIs("AWS::DynamoDB::Table", 1);
lockTemplate.hasResourceProperties("AWS::DynamoDB::Table", {
  TableName: "papyrus-projection-locks",
  KeySchema: [{ AttributeName: "publication", KeyType: "HASH" }],
  BillingMode: "PAY_PER_REQUEST",
  TimeToLiveSpecification: { AttributeName: "expiresAt", Enabled: true },
});
lockTemplate.hasResource("AWS::DynamoDB::Table", { DeletionPolicy: "Retain", UpdateReplacePolicy: "Retain" });
lockTemplate.hasResourceProperties("AWS::SSM::Parameter", {
  Name: "/papyrus/projection-lock/table-name",
  Type: "String",
  Value: { Ref: Match.stringLikeRegexp("^LockTable") },
});
assert.equal(Object.keys(template.findResources("AWS::DynamoDB::Table")).length, 1, "the job stack holds only the ledger table");
assert.ok(!everything.includes('"TableName":"papyrus-projection-locks"'));

// Failure injection input is only an environment value; stage and size overrides come from config.
const resized = knowledgeStack((site) => {
  Object.assign(site.knowledgeRun, { vCpu: 8, memoryMiB: 32768, ephemeralStorageGiB: 100, stageTimeouts: { "topic-model": 14400 } });
});
resized.template.hasResourceProperties("AWS::ECS::TaskDefinition", { Cpu: "8192", Memory: "32768", EphemeralStorage: { SizeInGiB: 100 } });
assert.equal(definitionOf(resized.template).States["topic-model"].TimeoutSeconds, 14400);
assert.equal(definitionOf(resized.template).States["corpus-sync"].TimeoutSeconds, 7200);
const customised = knowledgeStack((site) => {
  Object.assign(site.knowledgeRun, {
    openAiKeyParameter: "/papyrus/other/key",
    alarmEmailParameter: "/papyrus/other/alarm",
    environment: { EXTRA_FLAG: "1", HF_HOME: "/elsewhere" },
  });
});
const customStatements = policyStatements(customised.template, "JobTaskRoleDefaultPolicy");
assert.ok(JSON.stringify(customStatements).includes("parameter/papyrus/other/key"));
assert.ok(JSON.stringify(customised.template.toJSON().Parameters).includes("/papyrus/other/alarm"));
const customEnvironment = Object.fromEntries(
  Object.values<any>(customised.template.findResources("AWS::ECS::TaskDefinition"))[0].Properties.ContainerDefinitions[0].Environment.map((entry: any) => [entry.Name, entry.Value]),
);
assert.equal(customEnvironment.EXTRA_FLAG, "1");
assert.equal(customEnvironment.HF_HOME, "/opt/hf", "computed variables win over the free-form map");

// Generality: a different pipeline with per-stage sizes, retry and environment synthesizes with the same construct.
{
  const app = new App();
  const other = new Stack(app, "Other", { env });
  new ScheduledContainerJob(other, "Job", {
    jobId: "trend-story",
    publication: "demo",
    pipeline: {
      stages: [
        { name: "gather", command: ["python", "gather.py"] },
        { name: "render", command: ["python", "render.py"], vCpu: 2, memoryMiB: 8192, ephemeralStorageGiB: 30, timeoutSeconds: 900, retry: { maxAttempts: 5 }, environment: { MODE: "fast" } },
      ],
    },
    imageTag: "x",
    defaultSize: { vCpu: 4, memoryMiB: 16384, ephemeralStorageGiB: 40 },
    defaultStageTimeoutSeconds: 3600,
    schedule: { expression: "cron(0 7 ? * FRI *)", state: "ENABLED" },
    scheduleInput: { publication: "demo" },
    environment: {},
    stateBucketEnvVar: "JOB_STATE_BUCKET",
    ledgerTableEnvVar: "JOB_LEDGER_TABLE",
    taskPolicyStatements: [new iam.PolicyStatement({ actions: ["ssm:GetParameter"], resources: ["arn:aws:ssm:us-east-1:712236451410:parameter/demo/key"] })],
    alarmEmailParameter: "/demo/alarm",
  });
  const otherTemplate = Template.fromStack(other);
  otherTemplate.resourceCountIs("AWS::ECS::TaskDefinition", 2);
  otherTemplate.hasResourceProperties("AWS::ECR::Repository", { RepositoryName: "papyrus-scheduled-jobs/trend-story" });
  assertEveryUnrequestedAbortNotifies(otherTemplate, {});
  const otherDefinition = definitionOf(otherTemplate);
  assert.equal(otherDefinition.States.gather.Next, "render");
  assert.equal(otherDefinition.States.gather.TimeoutSeconds, 3600);
  assert.equal(otherDefinition.States.render.TimeoutSeconds, 900);
  assert.equal(otherDefinition.States.render.Retry[0].MaxAttempts, 5);
  assert.equal(otherDefinition.States.render.Next, "Done");
  assert.notEqual(otherDefinition.States.gather.Arguments.TaskDefinition, otherDefinition.States.render.Arguments.TaskDefinition);
  assert.equal(Object.keys(otherTemplate.findResources("AWS::EC2::NatGateway")).length, 0);
  assert.throws(() => new ScheduledContainerJob(new Stack(new App(), "Empty", { env }), "Job", { ...({} as any), pipeline: { stages: [] } }), /at least one stage/);
}

// Configuration validation names the offending field.
const rejects = (change: (block: any) => void, pattern: RegExp) => {
  const raw = readExample();
  change(raw.knowledgeRun);
  assert.throws(() => resolveKnowledgeRunConfig(parseSiteConfig(raw), process.env, exampleDirectory), pattern);
};
rejects((block) => { block.surprise = 1; }, /knowledgeRun\.surprise is not a known field/);
rejects((block) => { delete block.siteBucket; }, /knowledgeRun\.siteBucket must be a non-empty string/);
rejects((block) => { block.edgeDistributionId = "nope"; }, /knowledgeRun\.edgeDistributionId is invalid/);
rejects((block) => { block.vCpu = 3; }, /knowledgeRun\.vCpu must be one of/);
rejects((block) => { block.memoryMiB = 4096; }, /knowledgeRun\.memoryMiB must be at least/);
rejects((block) => { block.ephemeralStorageGiB = 10; }, /knowledgeRun\.ephemeralStorageGiB must be an integer from 21 to 200/);
rejects((block) => { block.scheduleState = "PAUSED"; }, /knowledgeRun\.scheduleState must be "ENABLED" or "DISABLED"/);
rejects((block) => { block.schedule = "every monday"; }, /knowledgeRun\.schedule is invalid/);
rejects((block) => { block.stageTimeouts = { bogus: 60 }; }, /knowledgeRun\.stageTimeouts\.bogus is not a stage/);
rejects((block) => { block.stageTimeouts = { snapshot: 5 }; }, /knowledgeRun\.stageTimeouts\.snapshot must be an integer/);
rejects((block) => { block.conceptKinds = []; }, /knowledgeRun\.conceptKinds must be a non-empty array/);
rejects((block) => { block.monitorSources = []; }, /knowledgeRun\.monitorSources must be a non-empty array/);
rejects((block) => { block.monitorSources = ["rss"]; }, /knowledgeRun\.monitorSources names an unsupported source "rss"/);
rejects((block) => { block.monitorSuggestions = 21; }, /knowledgeRun\.monitorSuggestions must be an integer from 0 to 20/);
rejects((block) => { block.trendSnapshotMaxAgeDays = 8; }, /knowledgeRun\.trendSnapshotMaxAgeDays must be an integer from 0 to 7/);
rejects((block) => { block.monitorStories = { limit: 0 }; }, /knowledgeRun\.monitorStories\.limit must be an integer from 1 to 20/);
rejects((block) => { block.monitorStories = { limit: 21 }; }, /knowledgeRun\.monitorStories\.limit must be an integer from 1 to 20/);
rejects((block) => { block.monitorStories = { sources: ["hn"] }; }, /knowledgeRun\.monitorStories\.sources is not a known field/);
rejects((block) => { block.monitorStories = 3; }, /knowledgeRun\.monitorStories must be an object/);
rejects((block) => { block.excludedSourceHosts = "ipwatchdog.com"; }, /knowledgeRun\.excludedSourceHosts must be an array of lowercase host names/);
rejects((block) => { block.excludedSourceHosts = ["https://ipwatchdog.com/"]; }, /knowledgeRun\.excludedSourceHosts must be an array of lowercase host names/);
rejects((block) => { block.monitorWeeks = 0; }, /knowledgeRun\.monitorWeeks must be an integer from 1 to 260/);
rejects((block) => { block.environment = { "1BAD": "x" }; }, /knowledgeRun\.environment\.1BAD is not a valid environment variable name/);
rejects((block) => { block.corpusKey = "Not A Key"; }, /knowledgeRun\.corpusKey is invalid/);
rejects((block) => { block.corpusKey = ""; }, /knowledgeRun\.corpusKey must be a non-empty string/);
rejects((block) => { block.openAiKeyParameter = "no-slash"; }, /knowledgeRun\.openAiKeyParameter is invalid/);
assert.throws(() => resolveKnowledgeRunConfig(parseSiteConfig((() => { const raw = readExample(); delete raw.knowledgeRun; return raw; })())), /has no knowledgeRun block/);
assert.throws(() => resolveKnowledgeRunConfig(parseSiteConfig((() => { const raw = readExample(); delete raw.aws; delete raw.knowledgeRun.settingsDirectory; return raw; })())), /needs PAPYRUS_AWS_ACCOUNT_ID \(or aws\.accountId\) and aws\.region/);
assert.equal(resolveKnowledgeRunConfig(parseSiteConfig((() => { const raw = readExample(); raw.aws = { region: "us-east-1" }; return raw; })()), { PAPYRUS_AWS_ACCOUNT_ID: "111122223333" }, exampleDirectory).account, "111122223333", "the account may come from the environment");

// Any site: a corpus key of its own, shared SSM parameters, and Shipped unchanged by all of it.
const environmentOf = (built: { template: Template }): Record<string, string> =>
  Object.fromEntries((Object.values(built.template.findResources("AWS::ECS::TaskDefinition"))[0] as any).Properties.ContainerDefinitions[0].Environment.map((entry: any) => [entry.Name, entry.Value]));
assert.ok(!("KNOWLEDGE_CORPUS_KEY" in staticEnvironment), "Shipped names no corpus key: the tasks find the corpus by the siteId, as before");
assert.equal(config.corpusKey, undefined);
assert.equal(staticEnvironment.KNOWLEDGE_APPSYNC_API_ID, "6sw6454pozbgvdgm233gqkxsxu", "the stage can seed config/amplify_outputs.json from the API id");
const withCorpusKey = knowledgeStack((site) => { delete site.knowledgeRun.monitorStories; site.knowledgeRun.corpusKey = "ai-ml-research"; });
const corpusEnvironment = environmentOf(withCorpusKey);
assert.equal(withCorpusKey.config.corpusKey, "ai-ml-research");
assert.equal(corpusEnvironment.KNOWLEDGE_CORPUS_KEY, "ai-ml-research");
assert.equal(corpusEnvironment.KNOWLEDGE_PUBLICATION, "shipped", "state, ledger and alarms stay keyed by the siteId");
assert.deepEqual(
  Object.keys(corpusEnvironment).filter((name) => !(name in staticEnvironment)),
  ["KNOWLEDGE_CORPUS_KEY"],
  "a corpus key adds one variable and changes nothing else",
);
assert.equal(withCorpusKey.stack.stackName, stack.stackName);
const withoutCorpusKey = environmentOf(knowledgeStack((site) => { delete site.knowledgeRun.monitorStories; delete site.knowledgeRun.corpusKey; }));
assert.deepEqual(withoutCorpusKey, staticEnvironment, "Shipped's task environment is what it was");
{
  const base = knowledgeStack();
  assert.deepEqual(base.template.toJSON(), knowledgeStack((site) => { site.knowledgeRun.corpusKey = undefined; }).template.toJSON(), "an absent corpus key leaves the template untouched");
}

// Reference documents: opt-in. Without the block nothing changes; with it the tasks get the bucket and the task role may read one prefix of it.
{
  const MEDIA = "media-bucket-for-test";
  const optIn = (site: any) => { delete site.knowledgeRun.monitorStories; site.knowledgeRun.corpusKey = "ai-ml-research"; site.knowledgeRun.referenceDocuments = { enabled: true, mediaBucket: MEDIA }; };
  const off = knowledgeStack((site) => { delete site.knowledgeRun.monitorStories; site.knowledgeRun.corpusKey = "ai-ml-research"; });
  const on = knowledgeStack(optIn);
  assert.equal(off.config.referenceDocuments, undefined);
  assert.ok(!("KNOWLEDGE_REFERENCE_DOCUMENTS_BUCKET" in environmentOf(off)), "no block: no variable");
  assert.equal(statementsOf(off, "ReferenceDocumentTexts"), undefined, "no block: no extra permission");
  assert.deepEqual(
    on.config.referenceDocuments,
    { mediaBucket: MEDIA, extractor: "markitdown", prefix: "corpora/ai-ml-research/extracted/markitdown/raw/" },
    "the prefix follows the corpus key and the extractor",
  );
  const onEnvironment = environmentOf(on);
  assert.equal(onEnvironment.KNOWLEDGE_REFERENCE_DOCUMENTS_BUCKET, MEDIA);
  assert.equal(onEnvironment.KNOWLEDGE_REFERENCE_DOCUMENTS_EXTRACTOR, "markitdown");
  assert.deepEqual(
    Object.keys(onEnvironment).filter((name) => !(name in environmentOf(off))).sort(),
    ["KNOWLEDGE_REFERENCE_DOCUMENTS_BUCKET", "KNOWLEDGE_REFERENCE_DOCUMENTS_EXTRACTOR"],
    "opting in adds two variables and changes nothing else",
  );
  const texts = statementsOf(on, "ReferenceDocumentTexts");
  assert.deepEqual(texts.Action, "s3:GetObject", "read only: no put, no delete");
  assert.deepEqual(texts.Resource, `arn:aws:s3:::${MEDIA}/corpora/ai-ml-research/extracted/markitdown/raw/*`);
  const list = statementsOf(on, "ReferenceDocumentList");
  assert.deepEqual(list.Action, "s3:ListBucket");
  assert.deepEqual(list.Resource, `arn:aws:s3:::${MEDIA}`);
  assert.deepEqual(list.Condition, { StringLike: { "s3:prefix": ["corpora/ai-ml-research/extracted/markitdown/raw/*"] } }, "listing is limited to the same prefix");
  const noKey = knowledgeStack((site) => { delete site.knowledgeRun.monitorStories; delete site.knowledgeRun.corpusKey; site.knowledgeRun.referenceDocuments = { enabled: true, mediaBucket: MEDIA, extractor: "pdf-text" }; });
  assert.equal(noKey.config.referenceDocuments?.prefix, "corpora/shipped/extracted/pdf-text/raw/", "without a corpus key the siteId names the corpus");
  const disabled = knowledgeStack((site) => { delete site.knowledgeRun.monitorStories; site.knowledgeRun.corpusKey = "ai-ml-research"; site.knowledgeRun.referenceDocuments = { enabled: false, mediaBucket: MEDIA }; });
  assert.deepEqual(disabled.template.toJSON(), off.template.toJSON(), "enabled false leaves the template untouched");
  rejects((block) => { block.referenceDocuments = []; }, /knowledgeRun\.referenceDocuments must be an object/);
  rejects((block) => { block.referenceDocuments = { enabled: true }; }, /knowledgeRun\.referenceDocuments\.mediaBucket must be a non-empty string/);
  rejects((block) => { block.referenceDocuments = { mediaBucket: MEDIA }; }, /knowledgeRun\.referenceDocuments\.enabled must be true or false/);
  rejects((block) => { block.referenceDocuments = { enabled: true, mediaBucket: MEDIA, extractor: "../x" }; }, /knowledgeRun\.referenceDocuments\.extractor is invalid/);
  rejects((block) => { block.referenceDocuments = { enabled: true, mediaBucket: MEDIA, prefix: "*" }; }, /knowledgeRun\.referenceDocuments\.prefix is not a known field/);
}

// A site may name any existing SSM parameter for the OpenAI key and the alarm address, and several sites may share them.
const sharedKey = "/papyrus/shared/openai-api-key";
const sharedAlarm = "/papyrus/shared/knowledge-run/alarm-email";
const sharedFor = (siteId: string) => knowledgeStack((site) => {
  site.siteId = siteId;
  site.knowledgeRun.openAiKeyParameter = sharedKey;
  site.knowledgeRun.alarmEmailParameter = sharedAlarm;
});
for (const siteId of ["shipped", "p-apyr-us"]) {
  const shared = sharedFor(siteId);
  assert.equal(shared.config.openAiKeyParameter, sharedKey);
  assert.equal(environmentOf(shared).KNOWLEDGE_OPENAI_KEY_PARAMETER, sharedKey);
  const readParameters = shared.template.toJSON();
  assert.match(JSON.stringify(readParameters), /parameter\/papyrus\/shared\/openai-api-key/, "the task role may read the shared key, and only that parameter");
  assert.ok(!JSON.stringify(readParameters).includes(`/papyrus/${siteId}/openai-api-key`), "the per-site default name is not granted");
  const alarmParameter = Object.values(shared.template.findParameters("*")).find((entry: any) => entry.Type === "AWS::SSM::Parameter::Value<String>") as any;
  assert.equal(alarmParameter.Default, sharedAlarm);
  assert.equal(shared.stack.stackName, knowledgeRunStackName(siteId), "each site still has a stack and an alarm topic of its own");
}

// Every site's example config carries a daily, staggered knowledge run that files routed records and monitor-story drafts.
const SHIPPED_KEY = "/papyrus/shipped/openai-api-key";
const SHIPPED_ALARM = "/papyrus/shipped/knowledge-run/alarm-email";
const siteExpectations: Record<string, { hour: number; key: string; corpusKey?: string; distribution?: string; noMonitorStories?: boolean; excludedSourceHosts?: string[]; referenceDocuments?: string }> = {
  shipped: { hour: 5, key: SHIPPED_KEY },
  "anth-us": { hour: 6, key: SHIPPED_KEY },
  "threat-intelligence": { hour: 7, key: "/amplify/shared/d12wnrx15qbcc2/OPENAI_API_KEY" },
  // Distinctive's own TTAB automation drafts its monitor decisions, so it keeps trend drafts and leaves monitor stories off; a rival publication is never cited.
  distinctive: { hour: 8, key: "/amplify/shared/d2xke8ygmrzqpp/OPENAI_API_KEY", noMonitorStories: true, excludedSourceHosts: ["ipwatchdog.com"] },
  "pilobol-us": { hour: 9, key: SHIPPED_KEY },
  "p-apyr-us": { hour: 10, key: "/papyrus/p-apyr-us/openai-api-key", corpusKey: "ai-ml-research", distribution: "E2EM0JLBC2W9WW" },
  dataparade: { hour: 11, key: "/amplify/shared/d35q7zv4zad2we/OPENAI_API_KEY", corpusKey: "data-parade" },
  "machines-on-machines": { hour: 12, key: SHIPPED_KEY, corpusKey: "ai-ml-research", distribution: "E1PTZ8B9ZF9GCU", referenceDocuments: "corpora/ai-ml-research/extracted/markitdown/raw/" },
};
const pinnedStateMachineNames: { brandId: string; siteId: string; stateMachineName: string; stackName: string }[] = JSON.parse(
  fs.readFileSync(path.resolve(here, "../infra/scheduled-jobs/test/state-machine-names.json"), "utf8"),
);
for (const { brandId, siteId, stateMachineName, stackName } of pinnedStateMachineNames) {
  assert.equal(knowledgeRunStateMachineName(brandId), stateMachineName);
  assert.equal(knowledgeRunStackName(siteId), stackName, `${brandId}: the stack is named after the siteId, which the runs command looks up`);
  assert.match(stateMachineName, /^[A-Za-z0-9_-]{1,80}$/, `${stateMachineName} is a name Step Functions takes`);
  const siteOfTheWakeQueue = wakeQueueNames(brandId).queue.replace(/^papyrus-/, "").replace(/-agent-wakes\.fifo$/, "");
  assert.equal(stateMachineName, `papyrus-${siteOfTheWakeQueue}-knowledge-run`, `${brandId}: the state machine and the wake queue name the same site`);
}
assert.throws(() => knowledgeRunStateMachineName("..."), /must contain a letter or digit/);

function assertOneFixedStateMachine(siteTemplate: Template, brandId: string): void {
  const machines = Object.entries<any>(siteTemplate.findResources("AWS::StepFunctions::StateMachine"));
  assert.equal(machines.length, 1);
  const [stateMachineLogicalId, machine] = machines[0];
  const pinned = pinnedStateMachineNames.find((entry) => entry.brandId === brandId);
  assert.ok(pinned, `${brandId} is pinned in state-machine-names.json`);
  assert.equal(machine.Properties.StateMachineName, pinned.stateMachineName);
  assert.equal(stateMachineLogicalId, "JobStateMachineE2E0FF72", "the logical id stays, so a deployed stack replaces its machine once and for the name only");
  const stateMachineReference = { Ref: stateMachineLogicalId };
  const [scheduleResource] = Object.values<any>(siteTemplate.findResources("AWS::Scheduler::Schedule"));
  assert.deepEqual(scheduleResource.Properties.Target.Arn, stateMachineReference);
  assert.deepEqual(policyStatements(siteTemplate, "JobScheduleRoleDefaultPolicy")[0].Resource, stateMachineReference);
  const watchdogFunction = Object.values<any>(siteTemplate.findResources("AWS::Lambda::Function")).find((fn) => fn.Properties.Environment?.Variables?.STATE_MACHINE_ARN);
  assert.deepEqual(watchdogFunction.Properties.Environment.Variables.STATE_MACHINE_ARN, stateMachineReference);
  const listing = policyStatements(siteTemplate, "JobMissedWeekWatchdogServiceRoleDefaultPolicy").find((statement) => statement.Action === "states:ListExecutions");
  assert.deepEqual(listing.Resource, stateMachineReference);
  const failureAlarm = Object.values<any>(siteTemplate.findResources("AWS::CloudWatch::Alarm")).find((alarm) => alarm.Properties.Metrics);
  const watchedMachines = failureAlarm.Properties.Metrics.filter((metric: any) => metric.MetricStat).map((metric: any) => metric.MetricStat.Metric.Dimensions);
  assert.deepEqual(watchedMachines, Array(2).fill([{ Name: "StateMachineArn", Value: stateMachineReference }]));
  assert.deepEqual(siteTemplate.toJSON().Outputs.StateMachineArn.Value, stateMachineReference);
}

const seenHours = new Set<number>();
for (const [siteId, expected] of Object.entries(siteExpectations)) {
  const site = JSON.parse(fs.readFileSync(path.join(exampleDirectory, `${siteId}.site.json`), "utf8"));
  const resolved = resolveKnowledgeRunConfig(parseSiteConfig(site), process.env, exampleDirectory);
  assert.equal(resolved.publication, siteId);
  assert.equal(resolved.schedule, `cron(0 ${expected.hour} * * ? *)`, `${siteId} runs daily at its own hour`);
  assert.ok(!seenHours.has(expected.hour), `${siteId}: no two sites share an hour`);
  seenHours.add(expected.hour);
  assert.ok(resolved.monitorSources?.includes("routed"), `${siteId} counts routed monitor records`);
  assert.equal(resolved.monitorWeeks, undefined, `${siteId} sets no monitorWeeks: all history counts`);
  assert.deepEqual(resolved.monitorStories, expected.noMonitorStories ? undefined : { limit: 3 });
  assert.deepEqual(resolved.excludedSourceHosts, expected.excludedSourceHosts);
  assert.equal(resolved.openAiKeyParameter, expected.key);
  assert.equal(resolved.alarmEmailParameter, SHIPPED_ALARM);
  assert.equal(resolved.corpusKey, expected.corpusKey);
  assert.equal(resolved.referenceDocuments?.prefix, expected.referenceDocuments, `${siteId}: only the site that opted in reads References as documents`);
  if (expected.referenceDocuments) assert.equal(resolved.stageTimeouts["typed-extraction"], 43200, `${siteId}: typed extraction of the Reference texts gets a longer timeout`);
  if (expected.distribution) assert.equal(resolved.edgeDistributionId, expected.distribution);
  const built = new KnowledgeRunStack(new App(), `KnowledgeRun-${siteId}`, resolved, { env, imageTag: "test" });
  assert.equal(built.stackName, knowledgeRunStackName(siteId));
  assertOneFixedStateMachine(Template.fromStack(built), resolved.brandId);
  assertEveryUnrequestedAbortNotifies(Template.fromStack(built), EVERY_CAUSE_BUT_A_REQUESTED_STOP);
  // A stack that reuses the account's one ECR repository has 44 resources, one fewer than Shipped's 45 (46 with the CDK metadata a synth adds).
  const builtTemplate = Template.fromStack(built);
  assert.equal(Object.keys(builtTemplate.toJSON().Resources).length, resolved.reuseImageRepository ? 44 : 45, `${siteId}: the same resources as Shipped, less the shared repository when reused`);
  assert.equal(Object.keys(builtTemplate.findResources("AWS::ECR::Repository")).length, resolved.reuseImageRepository ? 0 : 1);
}

// Committed settings: the site's vocabulary, stop words and review guidance ship with the stack as one asset the tasks may read, and nowhere else.
const SETTINGS_SITES = ["shipped", "machines-on-machines"];
const withoutSettings = (siteId: string) => {
  const site = JSON.parse(fs.readFileSync(path.join(exampleDirectory, `${siteId}.site.json`), "utf8"));
  delete site.knowledgeRun.settingsDirectory;
  return new KnowledgeRunStack(new App(), `KnowledgeRun-${siteId}`, resolveKnowledgeRunConfig(parseSiteConfig(site), process.env, exampleDirectory), { env, imageTag: "test" });
};
for (const siteId of Object.keys(siteExpectations)) {
  const site = JSON.parse(fs.readFileSync(path.join(exampleDirectory, `${siteId}.site.json`), "utf8"));
  const resolved = resolveKnowledgeRunConfig(parseSiteConfig(site), process.env, exampleDirectory);
  const built = new KnowledgeRunStack(new App(), `KnowledgeRun-${siteId}`, resolved, { env, imageTag: "test" });
  const builtTemplate = Template.fromStack(built);
  const taskEnvironment = JSON.stringify(Object.values(builtTemplate.findResources("AWS::ECS::TaskDefinition"))[0]);
  const readStatement = policyStatements(builtTemplate, "JobTaskRoleDefaultPolicy").find((statement) => statement.Sid === "ReadRunSettings");
  if (!SETTINGS_SITES.includes(siteId)) {
    assert.equal(resolved.settingsDirectory, undefined, `${siteId} commits no settings`);
    assert.ok(!taskEnvironment.includes("KNOWLEDGE_SETTINGS_ARCHIVE"), `${siteId}: no settings variable`);
    assert.equal(readStatement, undefined, `${siteId}: no read grant for settings`);
    continue;
  }
  const directory = path.join(exampleDirectory, "knowledge-run-settings", siteId);
  assert.equal(resolved.settingsDirectory, directory, `${siteId}: the settings directory is relative to its site file`);
  assert.deepEqual(fs.readdirSync(directory).sort(), ["stop-words.txt", "vocabulary.yml"], `${siteId}: what a person maintains in the run's config, committed`);
  assert.match(taskEnvironment, /KNOWLEDGE_SETTINGS_ARCHIVE/);
  assert.match(taskEnvironment, /s3:\/\//, "the variable names the asset as an s3:// address");
  assert.deepEqual(readStatement.Action, "s3:GetObject");
  assert.equal(readStatement.Effect, "Allow");
  assert.ok(!JSON.stringify(readStatement.Resource).includes("*"), `${siteId}: the grant names one object, not a prefix`);
  assert.equal(Object.keys(builtTemplate.toJSON().Resources).length, Object.keys(Template.fromStack(withoutSettings(siteId)).toJSON().Resources).length, `${siteId}: the asset adds no resource`);
}
{
  const machines = fs.readFileSync(path.join(exampleDirectory, "knowledge-run-settings", "machines-on-machines", "vocabulary.yml"), "utf8");
  const shipped = fs.readFileSync(path.join(exampleDirectory, "knowledge-run-settings", "shipped", "vocabulary.yml"), "utf8");
  assert.match(machines, /^description: a publication about artificial intelligence$/m, "Machines on Machines carries the evaluated description");
  assert.match(shipped, /^description: /m, "Shipped carries its described vocabulary");
}

// Settings directory validation names the field; the directory must exist, stay beside the site file and hold only settings files.
{
  const base = fs.mkdtempSync(path.join(os.tmpdir(), "run-settings-"));
  const make = (name: string, files: Record<string, string>) => {
    fs.mkdirSync(path.join(base, name), { recursive: true });
    for (const [file, text] of Object.entries(files)) fs.writeFileSync(path.join(base, name, file), text);
  };
  make("ok", { "vocabulary.yml": "version: 1\n", "review-guidance.md": "Prefer named things.\n" });
  make("stray", { "vocabulary.yml": "version: 1\n", "notes.txt": "x" });
  make("empty", {});
  const resolveWith = (settingsDirectory: string, directory: string | null = base) => {
    const raw = readExample();
    raw.knowledgeRun.settingsDirectory = settingsDirectory;
    return resolveKnowledgeRunConfig(parseSiteConfig(raw), process.env, directory ?? undefined);
  };
  assert.equal(resolveWith("ok").settingsDirectory, path.join(base, "ok"));
  assert.throws(() => resolveWith("stray"), /settingsDirectory holds "notes.txt", which is not a settings file/);
  assert.throws(() => resolveWith("empty"), /settingsDirectory is empty/);
  assert.throws(() => resolveWith("missing"), /settingsDirectory names a directory that does not exist/);
  assert.throws(() => resolveWith("../ok"), /settingsDirectory must stay inside the site file's directory/);
  assert.throws(() => resolveWith("ok", null), /needs the directory of the site file/);
  fs.rmSync(base, { recursive: true, force: true });
}

const pinnedCommandLineEnvironment = JSON.parse(fs.readFileSync(path.resolve(here, "../infra/knowledge-run/command-line-environment.json"), "utf8"));
assert.deepEqual(KNOWLEDGE_COMMAND_LINE_ENVIRONMENT, pinnedCommandLineEnvironment);
{
  const { config } = knowledgeStack();
  for (const [name, value] of Object.entries(pinnedCommandLineEnvironment)) {
    assert.equal(knowledgeEnvironment(config)[name], value, `${name} is set on every stage task`);
  }
  const { config: withOverride } = knowledgeStack((site) => { site.knowledgeRun.environment = { PAPYRUS_PROVENANCE: '{"actorKind":"person"}', PAPYRUS_GRAPHQL_AUTH: "user" }; });
  for (const [name, value] of Object.entries(pinnedCommandLineEnvironment)) {
    assert.equal(knowledgeEnvironment(withOverride)[name], value, `${name} cannot be overridden from the site's environment map`);
  }
}

const imageContract = JSON.parse(fs.readFileSync(path.resolve(here, "../infra/knowledge-run/image-contract.json"), "utf8"));
assertImageTagMeetsContract("27a28b9c0d3c-p6.63.1", imageContract.minimumPapyrusVersion);
assertImageTagMeetsContract("placeholder", imageContract.minimumPapyrusVersion);
assert.throws(() => assertImageTagMeetsContract("27a28b9c0d3c", imageContract.minimumPapyrusVersion), /does not name its Papyrus release/);
assert.throws(() => assertImageTagMeetsContract("27a28b9c0d3c-p5.42.0", imageContract.minimumPapyrusVersion), /older than/);
assert.throws(() => assertImageTagMeetsContract("27a28b9c0d3c-p6.63.1.dev1", imageContract.minimumPapyrusVersion), /does not name its Papyrus release/);
assertImageTagMeetsContract("0123456789ab-p6.0.0", "6.0.0");
assert.throws(() => assertImageTagMeetsContract("0123456789ab-p6.9.9", "6.10.0"), /older than/);

console.log("scheduled job synth: ok");
