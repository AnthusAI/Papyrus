import { CfnOutput, Duration, RemovalPolicy, Stack } from "aws-cdk-lib";
import * as cloudwatch from "aws-cdk-lib/aws-cloudwatch";
import * as cwActions from "aws-cdk-lib/aws-cloudwatch-actions";
import * as dynamodb from "aws-cdk-lib/aws-dynamodb";
import * as ec2 from "aws-cdk-lib/aws-ec2";
import * as ecr from "aws-cdk-lib/aws-ecr";
import * as ecs from "aws-cdk-lib/aws-ecs";
import * as events from "aws-cdk-lib/aws-events";
import * as eventTargets from "aws-cdk-lib/aws-events-targets";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as iam from "aws-cdk-lib/aws-iam";
import * as logs from "aws-cdk-lib/aws-logs";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as scheduler from "aws-cdk-lib/aws-scheduler";
import * as sns from "aws-cdk-lib/aws-sns";
import * as subs from "aws-cdk-lib/aws-sns-subscriptions";
import * as sfn from "aws-cdk-lib/aws-stepfunctions";
import * as tasks from "aws-cdk-lib/aws-stepfunctions-tasks";
import * as ssm from "aws-cdk-lib/aws-ssm";
import { Construct } from "constructs";

export type StageRetry = { maxAttempts: number; intervalSeconds: number; backoffRate: number };

/** One step of a pipeline: a single Fargate task running `command` in the job's container image. */
export type StageDefinition = {
  name: string;
  command: string[];
  vCpu?: number;
  memoryMiB?: number;
  ephemeralStorageGiB?: number;
  timeoutSeconds?: number;
  retry?: Partial<StageRetry>;
  /** Extra container environment for this stage only. */
  environment?: Record<string, string>;
  /**
   * A JSONata expression (no `{% %}` wrapper). When set, the stage runs only if it is true; otherwise the execution
   * skips it. A CloudFormation parameter reference may be used inside the expression.
   */
  runIf?: string;
  /**
   * A failure after the retries is logged and swallowed: the execution continues (to the next stage, or to success)
   * instead of ending in a Fail state. Use it only for an optional step after the work that matters.
   */
  bestEffort?: boolean;
};

export type PipelineDefinition = {
  /** Stages run strictly in this order; a stage failing after its retries ends the execution in a Fail state. */
  stages: StageDefinition[];
  /**
   * Per-execution container environment: variable name to a JSONata expression (no `{% %}` wrapper). Evaluated by
   * Step Functions for every stage, against `$states.context` (the execution input, name and start time).
   */
  executionEnvironment?: Record<string, string>;
};

export type ScheduledContainerJobProps = {
  /** Short id of the job kind, such as `knowledge-run`. Names the ECR repository and the schedule. */
  jobId: string;
  publication: string;
  /** Setting or changing it on a deployed stack replaces the state machine and loses its execution history. */
  stateMachineName?: string;
  pipeline: PipelineDefinition;
  /** ECR image tag. The repository is created by this construct, so the first deploy can use a placeholder. */
  imageTag: string;
  /**
   * The repository is named by `jobId`, so one account has exactly one of it. Set this on every stack after the first
   * (the one that created it) to use the existing repository instead of failing on the name; the image tag is shared.
   */
  reuseImageRepository?: boolean;
  /** Default task size for stages that do not set their own. */
  defaultSize: { vCpu: number; memoryMiB: number; ephemeralStorageGiB: number };
  defaultStageTimeoutSeconds: number;
  defaultRetry?: Partial<StageRetry>;
  /** EventBridge Scheduler expression and state. The execution input is `scheduleInput`. */
  schedule: { expression: string; state: "ENABLED" | "DISABLED" };
  scheduleInput: Record<string, unknown>;
  /** Static container environment. */
  environment: Record<string, string>;
  /** Environment variable names that receive the state bucket and ledger table names. */
  stateBucketEnvVar: string;
  ledgerTableEnvVar: string;
  /** Extra statements for the task role (config-driven access to the site, secrets, other tables). */
  taskPolicyStatements: iam.PolicyStatement[];
  /** SSM String parameter holding the alarm e-mail address. The address is never in the template or the code. */
  alarmEmailParameter: string;
  /** The exact StopExecution causes of a stop someone asked for. Every other abort notifies the alarm topic; with none given, every abort does. */
  requestedStopCauses?: string[];
};

const RETRY_DEFAULTS: StageRetry = { maxAttempts: 2, intervalSeconds: 60, backoffRate: 2 };
const RETRYABLE_ERRORS = ["States.TaskFailed", "ECS.AmazonECSException", "ECS.ServerException", "ECS.ClientException"];
const MISSED_WEEK_DAYS = 8;
export const WATCHDOG_NAMESPACE = "Papyrus/ScheduledJob";
export const WATCHDOG_METRIC = "DaysSinceLastSuccess";

function abortedExecutionPattern(stateMachineArn: string, requestedStopCauses: string[]): events.EventPattern {
  return {
    source: ["aws.states"],
    detailType: ["Step Functions Execution Status Change"],
    detail: {
      status: ["ABORTED"],
      stateMachineArn: [stateMachineArn],
      ...(requestedStopCauses.length > 0
        ? { $or: [{ cause: [{ "anything-but": requestedStopCauses }] }, { cause: [{ exists: false }] }, { cause: [""] }] }
        : {}),
    },
  };
}

const WATCHDOG_SOURCE = `
import datetime, os
import boto3


def handler(event, context):
    states = boto3.client("stepfunctions")
    found = states.list_executions(stateMachineArn=os.environ["STATE_MACHINE_ARN"], statusFilter="SUCCEEDED", maxResults=1)["executions"]
    now = datetime.datetime.now(datetime.timezone.utc)
    days = (now - found[0]["stopDate"]).total_seconds() / 86400 if found else 999.0
    boto3.client("cloudwatch").put_metric_data(
        Namespace=os.environ["NAMESPACE"],
        MetricData=[{
            "MetricName": "${WATCHDOG_METRIC}",
            "Dimensions": [{"Name": "Job", "Value": os.environ["JOB"]}, {"Name": "Publication", "Value": os.environ["PUBLICATION"]}],
            "Value": days,
            "Unit": "None",
        }],
    )
    return {"daysSinceLastSuccess": days}
`;

/**
 * A weekly (or any schedule) container job: EventBridge Scheduler starts a Standard Step Functions state machine
 * whose states are Fargate tasks (`ecs:runTask.sync`) from one image, in a public-subnet VPC with no NAT gateway,
 * with a state bucket, a run ledger table, a least-privilege task role and failure / missed-run alarms to SNS.
 */
export class ScheduledContainerJob extends Construct {
  readonly vpc: ec2.Vpc;
  readonly securityGroup: ec2.SecurityGroup;
  readonly cluster: ecs.Cluster;
  readonly repository: ecr.IRepository;
  readonly stateBucket: s3.Bucket;
  readonly ledgerTable: dynamodb.Table;
  readonly taskRole: iam.Role;
  readonly taskDefinition: ecs.FargateTaskDefinition;
  readonly stateMachine: sfn.StateMachine;
  readonly alarmTopic: sns.Topic;
  readonly failureAlarm: cloudwatch.Alarm;
  readonly unrequestedAbortRule: events.Rule;
  readonly missedWeekAlarm: cloudwatch.Alarm;
  readonly schedule: scheduler.CfnSchedule;

  constructor(scope: Construct, id: string, props: ScheduledContainerJobProps) {
    super(scope, id);
    if (props.pipeline.stages.length === 0) throw new Error("a pipeline needs at least one stage");
    const names = props.pipeline.stages.map((stage) => stage.name);
    if (new Set(names).size !== names.length) throw new Error(`pipeline stage names must be unique: ${names.join(", ")}`);

    // Public subnets only, no NAT gateway: tasks get a public IP for egress, the security group admits nothing.
    this.vpc = new ec2.Vpc(this, "Vpc", {
      maxAzs: 2,
      natGateways: 0,
      subnetConfiguration: [{ name: "public", subnetType: ec2.SubnetType.PUBLIC, mapPublicIpOnLaunch: true }],
      gatewayEndpoints: {
        S3: { service: ec2.GatewayVpcEndpointAwsService.S3 },
        DynamoDb: { service: ec2.GatewayVpcEndpointAwsService.DYNAMODB },
      },
    });
    this.securityGroup = new ec2.SecurityGroup(this, "TaskSecurityGroup", {
      vpc: this.vpc,
      description: `Egress-only security group for the ${props.jobId} tasks of ${props.publication}`,
      allowAllOutbound: true,
    });
    this.cluster = new ecs.Cluster(this, "Cluster", { vpc: this.vpc });

    const repositoryName = `papyrus-scheduled-jobs/${props.jobId}`;
    this.repository = props.reuseImageRepository
      ? ecr.Repository.fromRepositoryName(this, "Repository", repositoryName)
      : new ecr.Repository(this, "Repository", {
          repositoryName,
          imageScanOnPush: true,
          imageTagMutability: ecr.TagMutability.IMMUTABLE,
          lifecycleRules: [{ maxImageCount: 10, description: "Keep the last 10 images" }],
          removalPolicy: RemovalPolicy.RETAIN,
        });

    this.stateBucket = new s3.Bucket(this, "StateBucket", {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      versioned: true,
      removalPolicy: RemovalPolicy.RETAIN,
      lifecycleRules: [
        { id: "expire-noncurrent-versions", noncurrentVersionExpiration: Duration.days(90) },
        { id: "expire-runs", prefix: "runs/", expiration: Duration.days(120) },
      ],
    });

    this.ledgerTable = new dynamodb.Table(this, "LedgerTable", {
      partitionKey: { name: "publication", type: dynamodb.AttributeType.STRING },
      sortKey: { name: "runKey", type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: true },
      timeToLiveAttribute: "expiresAt",
      removalPolicy: RemovalPolicy.RETAIN,
    });

    const taskLogGroup = new logs.LogGroup(this, "TaskLogGroup", {
      retention: logs.RetentionDays.ONE_MONTH,
      removalPolicy: RemovalPolicy.RETAIN,
    });

    this.taskRole = new iam.Role(this, "TaskRole", {
      assumedBy: new iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
      description: `Task role of the ${props.jobId} job for ${props.publication}`,
    });
    this.taskRole.addToPolicy(new iam.PolicyStatement({
      sid: "StateBucketObjects",
      actions: ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"],
      resources: [this.stateBucket.arnForObjects("*")],
    }));
    this.taskRole.addToPolicy(new iam.PolicyStatement({
      sid: "StateBucketList",
      actions: ["s3:ListBucket", "s3:GetBucketLocation"],
      resources: [this.stateBucket.bucketArn],
    }));
    this.taskRole.addToPolicy(new iam.PolicyStatement({
      sid: "LedgerTable",
      actions: ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:Query", "dynamodb:BatchGetItem", "dynamodb:BatchWriteItem"],
      resources: [this.ledgerTable.tableArn],
    }));
    for (const statement of props.taskPolicyStatements) this.taskRole.addToPolicy(statement);

    const environment: Record<string, string> = {
      ...props.environment,
      [props.stateBucketEnvVar]: this.stateBucket.bucketName,
      [props.ledgerTableEnvVar]: this.ledgerTable.tableName,
    };

    // One task definition per distinct task size; a pipeline whose stages share the default size has exactly one.
    const taskDefinitions = new Map<string, ecs.FargateTaskDefinition>();
    const taskDefinitionFor = (stage: StageDefinition): ecs.FargateTaskDefinition => {
      const vCpu = stage.vCpu ?? props.defaultSize.vCpu;
      const memoryMiB = stage.memoryMiB ?? props.defaultSize.memoryMiB;
      const ephemeralStorageGiB = stage.ephemeralStorageGiB ?? props.defaultSize.ephemeralStorageGiB;
      const key = `${vCpu}-${memoryMiB}-${ephemeralStorageGiB}`;
      const existing = taskDefinitions.get(key);
      if (existing) return existing;
      const definition = new ecs.FargateTaskDefinition(this, taskDefinitions.size === 0 ? "TaskDefinition" : `TaskDefinition${key}`, {
        cpu: vCpu * 1024,
        memoryLimitMiB: memoryMiB,
        ephemeralStorageGiB,
        runtimePlatform: { cpuArchitecture: ecs.CpuArchitecture.ARM64, operatingSystemFamily: ecs.OperatingSystemFamily.LINUX },
        taskRole: this.taskRole,
      });
      definition.addContainer("job", {
        containerName: "job",
        image: ecs.ContainerImage.fromEcrRepository(this.repository, props.imageTag),
        environment,
        logging: ecs.LogDrivers.awsLogs({ streamPrefix: props.jobId, logGroup: taskLogGroup }),
      });
      taskDefinitions.set(key, definition);
      return definition;
    };

    const retryDefaults = { ...RETRY_DEFAULTS, ...props.defaultRetry };
    const executionEnvironment = Object.entries(props.pipeline.executionEnvironment ?? {}).map(([name, expression]) => ({
      name,
      value: `{% ${expression} %}`,
    }));
    const done = sfn.Succeed.jsonata(this, "Done", { stateName: "Done" });
    const taskStates = props.pipeline.stages.map((stage) => {
      const retry = { ...retryDefaults, ...stage.retry };
      const state = tasks.EcsRunTask.jsonata(this, stage.name, {
        stateName: stage.name,
        integrationPattern: sfn.IntegrationPattern.RUN_JOB,
        cluster: this.cluster,
        taskDefinition: taskDefinitionFor(stage),
        launchTarget: new tasks.EcsFargateLaunchTarget({ platformVersion: ecs.FargatePlatformVersion.LATEST }),
        assignPublicIp: true,
        subnets: { subnetType: ec2.SubnetType.PUBLIC },
        securityGroups: [this.securityGroup],
        containerOverrides: [{
          containerDefinition: taskDefinitionFor(stage).findContainer("job") as ecs.ContainerDefinition,
          command: stage.command,
          environment: [
            ...executionEnvironment,
            ...Object.entries(stage.environment ?? {}).map(([name, value]) => ({ name, value })),
          ],
        }],
        taskTimeout: sfn.Timeout.duration(Duration.seconds(stage.timeoutSeconds ?? props.defaultStageTimeoutSeconds)),
      });
      state.addRetry({
        errors: RETRYABLE_ERRORS,
        maxAttempts: retry.maxAttempts,
        interval: Duration.seconds(retry.intervalSeconds),
        backoffRate: retry.backoffRate,
        jitterStrategy: sfn.JitterType.FULL,
      });
      if (!stage.bestEffort) {
        const failed = sfn.Fail.jsonata(this, `Failed-${stage.name}`, {
          stateName: `Failed-${stage.name}`,
          error: "StageFailed",
          cause: `Stage ${stage.name} failed after its retries; later stages did not run.`,
        });
        state.addCatch(failed, { errors: [sfn.Errors.ALL] });
      }
      // A stage with `runIf` is entered through a Choice that skips it when the expression is false.
      const choice = stage.runIf === undefined ? undefined : sfn.Choice.jsonata(this, `Run-${stage.name}`, { stateName: `Run-${stage.name}` });
      choice?.when(sfn.Condition.jsonata(`{% ${stage.runIf} %}`), state);
      return { stage, state, choice, entry: (choice ?? state) as sfn.IChainable };
    });
    taskStates.forEach(({ stage, state, choice }, index) => {
      const following = index + 1 < taskStates.length ? taskStates[index + 1].entry : done;
      state.next(following);
      choice?.otherwise(following);
      if (stage.bestEffort) state.addCatch(following, { errors: [sfn.Errors.ALL] });
    });

    const stateMachineLogs = new logs.LogGroup(this, "StateMachineLogGroup", {
      retention: logs.RetentionDays.ONE_MONTH,
      removalPolicy: RemovalPolicy.RETAIN,
    });
    this.stateMachine = new sfn.StateMachine(this, "StateMachine", {
      stateMachineName: props.stateMachineName,
      stateMachineType: sfn.StateMachineType.STANDARD,
      queryLanguage: sfn.QueryLanguage.JSONATA,
      definitionBody: sfn.DefinitionBody.fromChainable(sfn.Chain.start(taskStates[0].entry)),
      logs: { destination: stateMachineLogs, level: sfn.LogLevel.ERROR },
      tracingEnabled: false,
    });
    this.taskDefinition = taskDefinitions.values().next().value as ecs.FargateTaskDefinition;

    // Weekly schedule. Its role may do nothing but start this state machine.
    const scheduleRole = new iam.Role(this, "ScheduleRole", { assumedBy: new iam.ServicePrincipal("scheduler.amazonaws.com") });
    scheduleRole.addToPolicy(new iam.PolicyStatement({ actions: ["states:StartExecution"], resources: [this.stateMachine.stateMachineArn] }));
    this.schedule = new scheduler.CfnSchedule(this, "Schedule", {
      description: `${props.jobId} for ${props.publication}`,
      scheduleExpression: props.schedule.expression,
      scheduleExpressionTimezone: "UTC",
      state: props.schedule.state,
      flexibleTimeWindow: { mode: "OFF" },
      target: {
        arn: this.stateMachine.stateMachineArn,
        roleArn: scheduleRole.roleArn,
        input: JSON.stringify(props.scheduleInput),
        retryPolicy: { maximumRetryAttempts: 2, maximumEventAgeInSeconds: 3600 },
      },
    });

    // Alarms. The address comes from an SSM String parameter resolved by CloudFormation at deploy time.
    this.alarmTopic = new sns.Topic(this, "AlarmTopic", { displayName: `${props.jobId} ${props.publication}` });
    this.alarmTopic.addSubscription(new subs.EmailSubscription(ssm.StringParameter.valueForStringParameter(this, props.alarmEmailParameter)));
    const alarmAction = new cwActions.SnsAction(this.alarmTopic);

    // Step Functions emits a failure metric only when something fails, so each series is filled with 0.
    const fiveMinutes = { period: Duration.minutes(5), statistic: "Sum" };
    this.failureAlarm = new cloudwatch.Alarm(this, "FailureAlarm", {
      alarmDescription: `A ${props.jobId} execution for ${props.publication} failed or timed out.`,
      metric: new cloudwatch.MathExpression({
        expression: "FILL(failed, 0) + FILL(timedOut, 0)",
        period: Duration.minutes(5),
        usingMetrics: {
          failed: this.stateMachine.metricFailed(fiveMinutes),
          timedOut: this.stateMachine.metricTimedOut(fiveMinutes),
        },
      }),
      threshold: 1,
      evaluationPeriods: 1,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    });
    this.failureAlarm.addAlarmAction(alarmAction);

    // The aborted metric does not carry the stop cause, so aborts notify through a rule that can read it. The rule publishes with a role:
    // a topic policy would replace the topic's default policy, which is what lets the CloudWatch alarms publish.
    const abortNotificationRole = new iam.Role(this, "AbortNotificationRole", {
      assumedBy: new iam.ServicePrincipal("events.amazonaws.com", { conditions: { StringEquals: { "aws:SourceAccount": Stack.of(this).account } } }),
    });
    this.unrequestedAbortRule = new events.Rule(this, "UnrequestedAbortRule", {
      description: `A ${props.jobId} execution for ${props.publication} was aborted and nobody asked for it through the job.`,
      eventPattern: abortedExecutionPattern(this.stateMachine.stateMachineArn, props.requestedStopCauses ?? []),
      targets: [new eventTargets.SnsTopic(this.alarmTopic, {
        role: abortNotificationRole,
        message: events.RuleTargetInput.fromText(
          `The ${props.jobId} execution ${events.EventField.fromPath("$.detail.name")} for ${props.publication} was aborted. ` +
          `State machine: ${this.stateMachine.stateMachineName}. ` +
          `Execution: ${events.EventField.fromPath("$.detail.executionArn")}. ` +
          `Cause (blank or null when none was given): ${events.EventField.fromPath("$.detail.cause")}`,
        ),
      })],
    });
    this.failureAlarm.node.addDependency(this.unrequestedAbortRule, abortNotificationRole);

    // Missed week: no successful execution in 8 days. CloudWatch cannot evaluate a metric over more than 7 days
    // (EvaluationPeriods * Period <= 604800 for periods of an hour or more), so a small daily watchdog publishes
    // the days since the last success and the alarm watches that. Missing data breaches: a dead watchdog alarms too.
    // A new stack has no success yet, so it alarms (and notifies) until its first successful run; that is expected.
    const watchdog = new lambda.Function(this, "MissedWeekWatchdog", {
      runtime: lambda.Runtime.PYTHON_3_12,
      architecture: lambda.Architecture.ARM_64,
      handler: "index.handler",
      timeout: Duration.seconds(30),
      description: `Publishes the days since the last successful ${props.jobId} execution for ${props.publication}.`,
      environment: { STATE_MACHINE_ARN: this.stateMachine.stateMachineArn, JOB: props.jobId, PUBLICATION: props.publication, NAMESPACE: WATCHDOG_NAMESPACE },
      code: lambda.Code.fromInline(WATCHDOG_SOURCE),
    });
    watchdog.addToRolePolicy(new iam.PolicyStatement({ actions: ["states:ListExecutions"], resources: [this.stateMachine.stateMachineArn] }));
    watchdog.addToRolePolicy(
      new iam.PolicyStatement({ actions: ["cloudwatch:PutMetricData"], resources: ["*"], conditions: { StringEquals: { "cloudwatch:namespace": WATCHDOG_NAMESPACE } } }),
    );
    new events.Rule(this, "MissedWeekWatchdogSchedule", {
      schedule: events.Schedule.cron({ minute: "17", hour: "12" }),
      targets: [new eventTargets.LambdaFunction(watchdog)],
    });
    this.missedWeekAlarm = new cloudwatch.Alarm(this, "MissedWeekAlarm", {
      alarmDescription: `No successful ${props.jobId} execution for ${props.publication} in ${MISSED_WEEK_DAYS} days.`,
      metric: new cloudwatch.Metric({
        namespace: WATCHDOG_NAMESPACE,
        metricName: WATCHDOG_METRIC,
        dimensionsMap: { Job: props.jobId, Publication: props.publication },
        period: Duration.days(1),
        statistic: "Maximum",
      }),
      threshold: MISSED_WEEK_DAYS,
      evaluationPeriods: 1,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: cloudwatch.TreatMissingData.BREACHING,
    });
    this.missedWeekAlarm.addAlarmAction(alarmAction);
  }

  /** Publishes the standard outputs on `scope` (normally the stack), with plain logical ids. */
  addOutputs(scope: Construct): void {
    for (const [name, value] of Object.entries({
      RepositoryUri: this.repository.repositoryUri,
      StateMachineArn: this.stateMachine.stateMachineArn,
      StateBucketName: this.stateBucket.bucketName,
      LedgerTableName: this.ledgerTable.tableName,
      AlarmTopicArn: this.alarmTopic.topicArn,
      ClusterName: this.cluster.clusterName,
      TaskDefinitionArn: this.taskDefinition.taskDefinitionArn,
    })) {
      new CfnOutput(scope, name, { value });
    }
  }
}
