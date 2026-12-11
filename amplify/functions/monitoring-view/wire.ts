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
