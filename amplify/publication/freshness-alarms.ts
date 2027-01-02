import { Duration } from "aws-cdk-lib";
import * as cloudwatch from "aws-cdk-lib/aws-cloudwatch";
import { Rule, RuleTargetInput, Schedule } from "aws-cdk-lib/aws-events";
import { LambdaFunction as LambdaFunctionTarget } from "aws-cdk-lib/aws-events-targets";
import type { IFunction } from "aws-cdk-lib/aws-lambda";
import type { IQueue } from "aws-cdk-lib/aws-sqs";
import type { Construct } from "constructs";

/**
 * Production breaks and somebody is told (PPY-2d24fe). Two alarms per site with a projection, neither with an action: the operator listener
 * in papyrus-monitoring hears every alarm in the account and emails the operator (docs/operator-alerts.md).
 *
 * - PublishedPagesBehindAlarm: a schedule asks content-actions every 15 minutes how long the site's oldest unfinished build has waited without
 *   progress (`src/papyrus_content/projection/freshness.py`, the lock table read by key); the alarm fires at an hour. A quiet site reports zero.
 * - ProjectionDeadLetterGrowthAlarm: a projection task was dead-lettered in the last hour. It watches messages arriving, not the depth, so an
 *   old backlog that nobody has handled yet does not keep it in ALARM and hide the next failure.
 */

export const FRESHNESS_TASK = "freshness-check";
export const FRESHNESS_METRIC_NAMESPACE = "Papyrus/Projection";
export const UNBUILT_MINUTES_METRIC = "UnbuiltPublishMinutes";
/** The oldest waiting Story alone, counted from its request: the alarm watches this, so a slow background redraw of every page cannot raise it. */
export const UNBUILT_STORY_MINUTES_METRIC = "UnbuiltStoryMinutes";
/** How long the redraw of every page has been unfinished, from its request. A new release redraws every page and that takes hours, so its alarm is set in hours. */
export const ITEM_PAGES_PASS_MINUTES_METRIC = "ItemPagesPassMinutes";
export const ITEM_PAGES_PASS_MINUTES_THRESHOLD = 360;
export const FRESHNESS_CHECK_INTERVAL = Duration.minutes(15);
/** Published work whose pages have not moved for this long is late. A Story builds in seconds to minutes; a pass part runs at most 15 minutes. */
export const UNBUILT_MINUTES_THRESHOLD = 60;
export const DEAD_LETTER_WINDOW = Duration.hours(1);

export function addPublishedPagesFreshness(scope: Construct, contentActions: IFunction, siteId: string): { rule: Rule; alarm: cloudwatch.Alarm; passAlarm: cloudwatch.Alarm } {
  const rule = new Rule(scope, "FreshnessCheckSchedule", {
    description: `${siteId}: every 15 minutes, measure how long published work has waited for its pages (PPY-2d24fe).`,
    schedule: Schedule.rate(FRESHNESS_CHECK_INTERVAL),
    targets: [new LambdaFunctionTarget(contentActions, { event: RuleTargetInput.fromObject({ projectionTask: { task: FRESHNESS_TASK } }), retryAttempts: 0 })],
  });
  const alarm = new cloudwatch.Alarm(scope, "PublishedPagesBehindAlarm", {
    alarmDescription:
      `${siteId}: a published Story has waited ${UNBUILT_MINUTES_THRESHOLD} minutes or more for its pages, so the public site is behind. ` +
      "The content-actions log line with freshness.waiting names the Stories. The pass over every page (__item-pages__) is in UnbuiltPublishMinutes, which no alarm watches.",
    metric: new cloudwatch.Metric({
      namespace: FRESHNESS_METRIC_NAMESPACE,
      metricName: UNBUILT_STORY_MINUTES_METRIC,
      dimensionsMap: { FunctionName: contentActions.functionName },
      statistic: "Maximum",
      period: FRESHNESS_CHECK_INTERVAL,
    }),
    threshold: UNBUILT_MINUTES_THRESHOLD,
    evaluationPeriods: 1,
    comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
    treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
  });
  const passAlarm = new cloudwatch.Alarm(scope, "ItemPagesPassBehindAlarm", {
    alarmDescription:
      `${siteId}: the redraw of every page has been unfinished for ${ITEM_PAGES_PASS_MINUTES_THRESHOLD / 60} hours or more, so some older pages still show an earlier design or content. ` +
      "The content-actions log lines papyrus_item_pages_part show where it stopped last.",
    metric: new cloudwatch.Metric({
      namespace: FRESHNESS_METRIC_NAMESPACE,
      metricName: ITEM_PAGES_PASS_MINUTES_METRIC,
      dimensionsMap: { FunctionName: contentActions.functionName },
      statistic: "Maximum",
      period: FRESHNESS_CHECK_INTERVAL,
    }),
    threshold: ITEM_PAGES_PASS_MINUTES_THRESHOLD,
    evaluationPeriods: 1,
    comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
    treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
  });
  return { rule, alarm, passAlarm };
}

export function addProjectionDeadLetterGrowthAlarm(scope: Construct, deadLetterQueue: IQueue, siteId: string): cloudwatch.Alarm {
  return new cloudwatch.Alarm(scope, "ProjectionDeadLetterGrowthAlarm", {
    alarmDescription:
      `${siteId}: a projection task (a Story's pages, the pass over every page, a page refresh) failed for good in the last hour and was dead-lettered, ` +
      "so the pages it was to write may be stale.",
    metric: new cloudwatch.Metric({
      namespace: "AWS/SQS",
      metricName: "NumberOfMessagesSent",
      dimensionsMap: { QueueName: deadLetterQueue.queueName },
      statistic: "Sum",
      period: DEAD_LETTER_WINDOW,
    }),
    threshold: 1,
    evaluationPeriods: 1,
    comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
    treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
  });
}
