import { Duration, Stack } from "aws-cdk-lib";
import { Alarm, ComparisonOperator, Metric, TreatMissingData } from "aws-cdk-lib/aws-cloudwatch";
import { Rule, RuleTargetInput, Schedule } from "aws-cdk-lib/aws-events";
import { LambdaFunction as LambdaFunctionTarget } from "aws-cdk-lib/aws-events-targets";
import { Effect, PolicyStatement } from "aws-cdk-lib/aws-iam";
import { Architecture, Function as LambdaFunction, Runtime, type IFunction } from "aws-cdk-lib/aws-lambda";
import type { Construct } from "constructs";
import { pythonLambdaCode } from "../functions/shared/python-bundle";
import { connectToSiteApi } from "../site-api-access";
import type { AgentPiece } from "./stack";

/**
 * The agents' alarms (docs/design/always-on-agents-architecture.md, slice J1, PPY-45ef76). One alarm each, none with an action: the operator listener in papyrus-monitoring hears
 * every alarm in the account and emails the operator with the runbook line the alarm catalog holds for it (docs/operator-alerts.md, infra/monitoring/alarm-catalog.yaml). The
 * runbook lines and what each alarm measures are one list in `src/papyrus_content/agent_alarms.py`; `scripts/test-agent-alarms.ts` holds this file, the catalog and that list together.
 *
 * - `WakeDeadLetterAlarm` (wake-queue.ts) and `DroppedTickAlarm` (schedule-group.ts) were built with their queues.
 * - `FeedLagAlarm`: each change feed function's iterator age (the Lambda's own metric) at the longest one wake may run. `addFeedLagAlarm` is called by the feed pieces, which hold the
 *   function; the Item feed's function has no literal name, so the alarm belongs where the function is.
 * - `UnknownRunAlarm` (this piece): a schedule asks the health function every 15 minutes how long the oldest run that is still unknown and unacknowledged has waited
 *   (`amplify/functions/agent-health/handler.py`, the sparse attention index read by key); the alarm fires once the queue's limits are used up and no second delivery can settle it.
 * - `BudgetReachedAlarm` (this piece): the runner prints one metric line when it raises the cycle's one budget flag (`spend_stop.raise_cycle_flag`), so the alarm raises once for each
 *   cycle. The runner is shared; the metric's `Site` dimension is the site's brand id.
 *
 * The shared tier has no agent resources yet (a shared stack acts for no one tenant: `agentPieces` is empty there), so it has no agent alarm; its pieces bring theirs.
 */

export const AGENT_METRIC_NAMESPACE = "Papyrus/Agents";
export const SITE_DIMENSION = "Site";
export const UNKNOWN_RUN_MINUTES_METRIC = "UnknownRunMinutes";
export const BUDGET_REACHED_METRIC = "BudgetReached";
/** One alarm for each paid model account, so the alarm's own name says which account to top up (`agent_alarms.CREDIT_REFUSED_METRIC_OF_ACCOUNT`). */
export const MODEL_CREDIT_ALARMS = [
  { construct: "OpenAiCreditAlarm", metricName: "OpenAiCreditRefused", account: "OpenAI" },
  { construct: "TypeSafeCreditAlarm", metricName: "TypeSafeCreditRefused", account: "TypeSafe" },
  { construct: "OtherModelCreditAlarm", metricName: "OtherModelCreditRefused", account: "a paid model account other than OpenAI or TypeSafe" },
] as const;
export const MODEL_KEY_REFUSED_METRIC = "ModelKeyRefused";
export const MODEL_KEY_AGE_DAYS_METRIC = "ModelKeyAgeDays";
/** The model accounts in use issue keys that end after 30 days (`agent_alarms.MODEL_KEY_WARNING_AGE_DAYS`). */
export const MODEL_KEY_WARNING_AGE_DAYS = 23;
export const MODEL_KEY_LIFETIME_DAYS = 30;
export const MODEL_KEY_AGE_ALARM_PERIOD = Duration.hours(6);
export const MODEL_CREDIT_ALARM_PERIOD = Duration.hours(1);
export const HEALTH_CHECK_INTERVAL = Duration.minutes(15);
/** A run still unknown after this long has no wake in flight that could settle it: the queue holds a wake for the runner's 960 seconds and delivers it twice (`overdue.WAKE_SETTLES_AFTER_SECONDS`). */
export const UNKNOWN_RUN_THRESHOLD_MINUTES = 32;
/** The longest one wake may run (the runner Lambda's timeout, 900 seconds): a feed more than that behind is behind for a reason no running wake explains. */
export const FEED_LAG_THRESHOLD_SECONDS = 900;
/** The budget alarm stays up for an hour after the cycle's one metric line, so an operator who reads mail late still sees it open. */
export const BUDGET_ALARM_PERIOD = Duration.hours(1);
export const HEALTH_FUNCTION_DIR = "agent-health";
export const AGENT_HEALTH_API_FIELDS = ["Query/fields/listProcedureRunsByAttentionKeyAndDueAt"];

/** The iterator-age alarm of one change feed function. `siteId` names the site in the description, as every alarm of the stack does. */
export function addFeedLagAlarm(scope: Construct, feed: IFunction, siteId: string): Alarm {
  return new Alarm(scope, "FeedLagAlarm", {
    alarmDescription:
      `${siteId}: a change feed is reading its stream ${FEED_LAG_THRESHOLD_SECONDS / 60} minutes or more behind, so agents woken by changes hear of them late. ` +
      "Read the feed function's log group for the failing record; the overdue check finds the work a late wake missed.",
    metric: feed.metric("IteratorAge", { statistic: "Maximum", period: Duration.minutes(5) }),
    threshold: FEED_LAG_THRESHOLD_SECONDS * 1000,
    evaluationPeriods: 1,
    comparisonOperator: ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
    treatMissingData: TreatMissingData.NOT_BREACHING,
  });
}

/** What the health function needs from the site's backend. */
export type AgentHealthSource = { graphqlUrl: string; apiId: string };

/** The health check function, its schedule, and the unknown-run and budget-reached alarms. */
export function agentHealthPiece(brandId: string, source: AgentHealthSource): AgentPiece {
  return {
    id: "agent-health",
    add(scope: Construct) {
      const stack = Stack.of(scope);
      const check = new LambdaFunction(scope, "HealthCheck", {
        runtime: Runtime.PYTHON_3_12,
        architecture: Architecture.ARM_64,
        handler: "handler.handler",
        timeout: Duration.seconds(60),
        memorySize: 256,
        description: "Every 15 minutes, measures how long the oldest run that is still unknown and unacknowledged has waited, for the site's UnknownRunAlarm (PPY-45ef76).",
        code: pythonLambdaCode({ functionDir: HEALTH_FUNCTION_DIR, modules: ["papyrus_content"], noDeps: true }, [
          "bash",
          "-c",
          [
            "set -euo pipefail",
            "mkdir -p /asset-output/papyrus_content",
            `cp amplify/functions/${HEALTH_FUNCTION_DIR}/handler.py /asset-output/handler.py`,
            "cp -R src/papyrus_content/. /asset-output/papyrus_content/",
          ].join(" && "),
        ]),
      });
      connectToSiteApi(check, source.graphqlUrl);
      check.addEnvironment("PAPYRUS_AGENT_PUBLICATION_ID", brandId);
      check.addToRolePolicy(
        new PolicyStatement({
          effect: Effect.ALLOW,
          actions: ["appsync:GraphQL"],
          resources: AGENT_HEALTH_API_FIELDS.map((field) => `arn:${stack.partition}:appsync:${stack.region}:${stack.account}:apis/${source.apiId}/types/${field}`),
        }),
      );
      new Rule(scope, "HealthCheckSchedule", {
        description: `${brandId}: every 15 minutes, measure how long the oldest unknown agent run has waited (PPY-45ef76).`,
        schedule: Schedule.rate(HEALTH_CHECK_INTERVAL),
        targets: [new LambdaFunctionTarget(check, { event: RuleTargetInput.fromObject({}), retryAttempts: 0 })],
      });
      const metric = (name: string, statistic: string, period: Duration) =>
        new Metric({ namespace: AGENT_METRIC_NAMESPACE, metricName: name, dimensionsMap: { [SITE_DIMENSION]: brandId }, statistic, period });
      new Alarm(scope, "UnknownRunAlarm", {
        alarmDescription:
          `${brandId}: an agent run is still unknown and unacknowledged ${UNKNOWN_RUN_THRESHOLD_MINUTES} minutes or more after it started, and no second delivery of its wake is left to settle it. ` +
          "Open the run (`papyrus procedures runs show`), read what it wrote, and settle it.",
        metric: metric(UNKNOWN_RUN_MINUTES_METRIC, "Maximum", HEALTH_CHECK_INTERVAL),
        threshold: UNKNOWN_RUN_THRESHOLD_MINUTES,
        evaluationPeriods: 1,
        comparisonOperator: ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        treatMissingData: TreatMissingData.NOT_BREACHING,
      });
      new Alarm(scope, "BudgetReachedAlarm", {
        alarmDescription:
          `${brandId}: the site's AI budget for the cycle was reached and paid agent work is waiting for the next cycle. The cycle's one flag on Today says how to run it now; ` +
          "free checks, reading, editing and serving continue.",
        metric: metric(BUDGET_REACHED_METRIC, "Sum", BUDGET_ALARM_PERIOD),
        threshold: 1,
        evaluationPeriods: 1,
        comparisonOperator: ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        treatMissingData: TreatMissingData.NOT_BREACHING,
      });
      for (const modelCreditAlarm of MODEL_CREDIT_ALARMS) {
        new Alarm(scope, modelCreditAlarm.construct, {
          alarmDescription:
            `${brandId}: ${modelCreditAlarm.account} refused an agent run because the account is out of credit or quota. Paid agent runs that use it fail until it has credit again; ` +
            "add credit, then wake the failed agents again from Today.",
          metric: metric(modelCreditAlarm.metricName, "Sum", MODEL_CREDIT_ALARM_PERIOD),
          threshold: 1,
          evaluationPeriods: 1,
          comparisonOperator: ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
          treatMissingData: TreatMissingData.NOT_BREACHING,
        });
      }
      new Alarm(scope, "ModelKeyAgingAlarm", {
        alarmDescription:
          `${brandId}: the stored model key is ${MODEL_KEY_WARNING_AGE_DAYS} days old or older. A key that lasts ${MODEL_KEY_LIFETIME_DAYS} days has ` +
          `${MODEL_KEY_LIFETIME_DAYS - MODEL_KEY_WARNING_AGE_DAYS} days or fewer left; store a new one before it ends. The runner's log line gives the exact age.`,
        metric: metric(MODEL_KEY_AGE_DAYS_METRIC, "Maximum", MODEL_KEY_AGE_ALARM_PERIOD),
        threshold: MODEL_KEY_WARNING_AGE_DAYS,
        evaluationPeriods: 1,
        comparisonOperator: ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        treatMissingData: TreatMissingData.NOT_BREACHING,
      });
      new Alarm(scope, "ModelKeyRefusedAlarm", {
        alarmDescription:
          `${brandId}: a paid model account refused an agent run because the site's key is invalid, revoked or expired. Paid agent runs that use it fail until a working key is stored; ` +
          "the newest failed run on Today names the account.",
        metric: metric(MODEL_KEY_REFUSED_METRIC, "Sum", MODEL_CREDIT_ALARM_PERIOD),
        threshold: 1,
        evaluationPeriods: 1,
        comparisonOperator: ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        treatMissingData: TreatMissingData.NOT_BREACHING,
      });
    },
  };
}
