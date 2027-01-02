import { Stack } from "aws-cdk-lib";
import { Effect, PolicyStatement } from "aws-cdk-lib/aws-iam";
import type { Function as LambdaFunction } from "aws-cdk-lib/aws-lambda";
import { connectToSiteApi } from "../../site-api-access";

/** The monitoring stack writes the table's name here (infra/monitoring/papyrus-monitoring.yaml). */
export const MONITORING_TABLE_PARAMETER = "/papyrus/monitoring/table-name";

/** Reads only: a single item or a key-range query. No Scan, no writes, no other table. */
export const MONITORING_VIEW_TABLE_ACTIONS = ["dynamodb:GetItem", "dynamodb:Query"];

/**
 * The monitoring table is auto-named by CloudFormation (`papyrus-monitoring-MonitoringTable-<id>`), so
 * the grant is the stack's table name prefix, not a wildcard on the account. In a deployment account the
 * table comes from infra/account/stacks/monitoring-table.yaml, named `papyrus-monitoring-MonitoringTable-<prefix>`
 * so this same grant covers it (PPY-31e4dd).
 */
export function monitoringViewTableArns(region: string, account: string): string[] {
  const table = `arn:aws:dynamodb:${region}:${account}:table/papyrus-monitoring-MonitoringTable-*`;
  return [table, `${table}/index/routing`];
}

export function monitoringViewParameterArn(region: string, account: string): string {
  return `arn:aws:ssm:${region}:${account}:parameter${MONITORING_TABLE_PARAMETER}`;
}

/**
 * Environment and least-privilege IAM for the monitoring-view function. A site outside the monitoring
 * account simply finds no parameter and the page says monitoring is not configured.
 */
export function wireMonitoringView(backend: any, emailMonitorId = "hn"): void {
  const lambda = backend.monitoringView.resources.lambda as LambdaFunction;
  const stack = Stack.of(lambda);
  lambda.addEnvironment("PAPYRUS_USER_POOL_ISSUER", `https://cognito-idp.${stack.region}.amazonaws.com/${backend.auth.resources.userPool.userPoolId}`);
  connectToSiteApi(lambda, backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl as string);
  lambda.addEnvironment("PAPYRUS_MONITORING_TABLE_PARAMETER", MONITORING_TABLE_PARAMETER);
  lambda.addEnvironment("PAPYRUS_EMAIL_MONITOR_ID", emailMonitorId);
  lambda.addToRolePolicy(monitorSettingsWriteStatement(stack.region, stack.account));
  lambda.addEnvironment("PAPYRUS_MONITORING_COLLECTOR_FUNCTION", MONITORING_COLLECTOR_FUNCTION);
  lambda.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: ["lambda:InvokeFunction"],
      resources: [`arn:aws:lambda:${stack.region}:${stack.account}:function:${MONITORING_COLLECTOR_FUNCTION}`],
    }),
  );
  lambda.addEnvironment("PAPYRUS_MONITORING_PRIME_RUBRIC_FUNCTION", MONITORING_PRIME_RUBRIC_FUNCTION);
  lambda.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: ["lambda:InvokeFunction"],
      resources: [`arn:aws:lambda:${stack.region}:${stack.account}:function:${MONITORING_PRIME_RUBRIC_FUNCTION}`],
    }),
  );
  lambda.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: ["ssm:GetParameter"],
      resources: [monitoringViewParameterArn(stack.region, stack.account)],
    }),
  );
  lambda.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: MONITORING_VIEW_TABLE_ACTIONS,
      resources: monitoringViewTableArns(stack.region, stack.account),
    }),
  );
  // Resolving a selected newsletter article records its destination in the
  // same receipt partition. The editor-facing resolver validates the receipt
  // and candidate before this single-key write.
  lambda.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: ["dynamodb:PutItem"],
      resources: monitoringViewTableArns(stack.region, stack.account).slice(0, 1),
      conditions: { "ForAllValues:StringEquals": { "dynamodb:LeadingKeys": [`MONITOR#${emailMonitorId}`] } },
    }),
  );
}

/**
 * Monitor definitions are data (PPY-596f35, Ryan 2026-12-14): the signed-in data API writes a monitor's records through this function. One PutItem, and only on the monitors' own
 * partitions (`MONITOR#<id>`: CONFIG, CONFIG#router, AUDIT#, and the roster `MONITORS`), never the spend ledgers, queues or other families of the table. Who may change which monitor is
 * decided in code (`src/papyrus_content/monitor_settings.py`: the caller's groups and site), not by this grant, so it is the second line and the code is the first.
 */
export const MONITOR_SETTINGS_LEADING_KEYS = ["MONITOR#*", "MONITORS"];

export function monitorSettingsWriteStatement(region: string, account: string): PolicyStatement {
  return new PolicyStatement({
    effect: Effect.ALLOW,
    actions: ["dynamodb:PutItem"],
    resources: monitoringViewTableArns(region, account).slice(0, 1),
    conditions: { "ForAllValues:StringLike": { "dynamodb:LeadingKeys": MONITOR_SETTINGS_LEADING_KEYS } },
  });
}

/** The collector's function name is fixed by the monitoring stack (`FunctionName: papyrus-monitoring-collector`). "Run now" starts one run of it in the background. */
export const MONITORING_COLLECTOR_FUNCTION = "papyrus-monitoring-collector";

/** The narrow function (monitoring stack) that only prepares or sends one publication's classifier rubric. The data API may invoke this function and no other router code. */
export const MONITORING_PRIME_RUBRIC_FUNCTION = "papyrus-monitoring-prime-rubric";

/** Lets the authenticated Reference-intake action verify a selected email receipt. */
export function wireEmailReferenceIntake(lambda: LambdaFunction, emailMonitorId = "hn"): void {
  const stack = Stack.of(lambda);
  lambda.addEnvironment("PAPYRUS_MONITORING_TABLE_PARAMETER", MONITORING_TABLE_PARAMETER);
  lambda.addEnvironment("PAPYRUS_EMAIL_MONITOR_ID", emailMonitorId);
  lambda.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: ["ssm:GetParameter"],
      resources: [monitoringViewParameterArn(stack.region, stack.account)],
    }),
  );
  lambda.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: MONITORING_VIEW_TABLE_ACTIONS,
      resources: monitoringViewTableArns(stack.region, stack.account).slice(0, 1),
      conditions: { "ForAllValues:StringEquals": { "dynamodb:LeadingKeys": [`MONITOR#${emailMonitorId}`] } },
    }),
  );
  // A Reference this function creates is queued for one Cyclotron prediction (src/papyrus_content/reference_prediction_queue.py): one conditional
  // PutItem per Reference in the same partition, which the router's `email-references` task drains. Nothing else is written.
  lambda.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: ["dynamodb:PutItem"],
      resources: monitoringViewTableArns(stack.region, stack.account).slice(0, 1),
      conditions: { "ForAllValues:StringEquals": { "dynamodb:LeadingKeys": [`MONITOR#${emailMonitorId}`] } },
    }),
  );
}
