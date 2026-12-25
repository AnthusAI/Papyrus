import { ArnFormat, Stack } from "aws-cdk-lib";
import * as iam from "aws-cdk-lib/aws-iam";
import type { AmplifyAppShellSiteConfig, BuildRoleKind } from "./site-config";
import { DEFAULT_BUILD_ROLE_KIND } from "./site-config";

/**
 * What the Amplify build of a site's CMS app runs as (features/build-role-scope.feature).
 *
 * `administrator` is the role every site has had: the AWS-managed AdministratorAccess policy. `scoped` replaces it with AWS's own
 * AmplifyBackendDeployFullAccess (what `ampx pipeline-deploy` needs), the explicit grants the build commands in build-specs.ts use, and an explicit
 * deny on the pipeline's own roles and stacks, so a bad build cannot rewrite the deploy roles or reach another tenant's shared-tier resources.
 *
 * Plainly, what scoping does not do: the backend deploy and `papyrus-infra deploy` go through the account's CDK bootstrap roles, and the
 * CloudFormation execution role there decides what a deployed template may create. Narrowing that role is separate account work.
 */
export const SCOPED_BUILD_ROLE_MANAGED_POLICY_NAME = "AmplifyBackendDeployFullAccess";
// AWS publishes it under the service-role path (arn:aws:iam::aws:policy/service-role/AmplifyBackendDeployFullAccess); without the path IAM answers 404.
export const SCOPED_BUILD_ROLE_MANAGED_POLICY_PATH = `service-role/${SCOPED_BUILD_ROLE_MANAGED_POLICY_NAME}`;
export const SCOPED_BUILD_ROLE_GRANTS_POLICY_ID = "ScopedBuildRoleGrants";
export const PIPELINE_ROLE_NAME_PREFIXES = ["papyrus-pipeline-", "papyrus-stack-", "papyrus-shared-"];
export const PIPELINE_STACK_NAMES = ["papyrus-stack-pipeline", "papyrus-pipeline-approver"];

export function resolveBuildRoleKind(cms: { buildRole?: BuildRoleKind }): BuildRoleKind {
  return cms.buildRole ?? DEFAULT_BUILD_ROLE_KIND;
}

export function buildRoleManagedPolicies(kind: BuildRoleKind): iam.IManagedPolicy[] {
  return [iam.ManagedPolicy.fromAwsManagedPolicyName(kind === "scoped" ? SCOPED_BUILD_ROLE_MANAGED_POLICY_PATH : "AdministratorAccess")];
}

export function buildRoleDescription(appName: string, kind: BuildRoleKind): string {
  return kind === "scoped"
    ? `Backend deploy and staging build service role for Amplify app ${appName} (scoped: ${SCOPED_BUILD_ROLE_MANAGED_POLICY_NAME} plus this site's grants)`
    : `Backend deploy and staging build service role for Amplify app ${appName} (AdministratorAccess: documented risk)`;
}

/**
 * The monitoring stack (infra/monitoring/papyrus-monitoring.yaml) writes its table's name to this parameter and leaves the table unnamed, so
 * CloudFormation names it `papyrus-monitoring-MonitoringTable-<id>`. The id is not known when this stack synthesizes, so the grant is the stack's
 * table name prefix, as amplify/functions/monitoring-view/wire.ts grants it.
 */
export const MONITORING_TABLE_NAME_PARAMETER = "/papyrus/monitoring/table-name";
export const MONITORING_TABLE_NAME_PREFIX = "papyrus-monitoring-MonitoringTable-";
/** The one shared developer account every site's Alexa skill is synced with (amplify/plugins/alexa/sync/sync.ts). */
export const ALEXA_DEVELOPER_PARAMETERS = ["lwa-client-id", "lwa-client-secret", "lwa-refresh-token", "vendor-id"].map((name) => `/papyrus/alexa/${name}`);

/**
 * `cmsAppId` names the site's media bucket (`amplify-<app id>-*`) and its Amplify functions (`amplify-<app id>-<branch>-<function><hash>`).
 */
export function scopedBuildRoleStatements(stack: Stack, config: AmplifyAppShellSiteConfig, cmsAppId: string): iam.PolicyStatement[] {
  const { partition, region, account } = stack;
  const brandId = config.brand.toLowerCase();
  const arn = (service: string, resource: string, resourceName: string, arnFormat: ArnFormat) => stack.formatArn({ service, resource, resourceName, arnFormat });
  const roleArn = (name: string) => `arn:${partition}:iam::${account}:role/${name}`;
  const parameterArn = (name: string) => `arn:${partition}:ssm:${region}:${account}:parameter${name}`;
  const mediaBucketArn = `arn:${partition}:s3:::amplify-${cmsAppId}-*`;
  return [
    new iam.PolicyStatement({
      sid: "ReadThisSitesParameters",
      actions: ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"],
      resources: [`arn:${partition}:ssm:${region}:${account}:parameter/papyrus/${config.siteId}/*`],
    }),
    // `papyrus procedures sync-schedules` finds the monitoring table through its name parameter (monitoring_view.default_store_factory) before it reads anything,
    // then reads each agent's router publication from it (automations.MonitoringReader: GetItem and a key-range Query on the base table, nothing else).
    new iam.PolicyStatement({
      sid: "ReadMonitoringTableName",
      actions: ["ssm:GetParameter"],
      resources: [parameterArn(MONITORING_TABLE_NAME_PARAMETER)],
    }),
    new iam.PolicyStatement({
      sid: "ReadMonitoringRouterConfig",
      actions: ["dynamodb:GetItem", "dynamodb:Query"],
      resources: [`arn:${partition}:dynamodb:${region}:${account}:table/${MONITORING_TABLE_NAME_PREFIX}*`],
    }),
    // The site store (site_store.py) keeps a document's versions as S3 objects in the media bucket at tenants/<tenant>/site/<kind>/<version>.json.
    // `agents schedules` reads the lists document; `agents listeners` reads and writes the listeners document. The tenant is not known at synth.
    new iam.PolicyStatement({
      sid: "ReadSiteListSettings",
      actions: ["s3:GetObject"],
      resources: [`${mediaBucketArn}/tenants/*/site/lists/*`],
    }),
    new iam.PolicyStatement({
      sid: "WriteSiteListenerIndex",
      actions: ["s3:GetObject", "s3:PutObject"],
      resources: [`${mediaBucketArn}/tenants/*/site/listeners/*`],
    }),
    // `papyrus-app alexa-sync` (a site without the alexa plugin skips before any call). It reads the shared developer credentials, stores the skill id
    // and content hash under this site's /papyrus/<site>/alexa/ (reads are ReadThisSitesParameters), scopes the skill function's invoke permission to the
    // skill, and reads the account-linking client secret from the site's user pool.
    new iam.PolicyStatement({
      sid: "ReadAlexaDeveloperCredentials",
      actions: ["ssm:GetParameter"],
      resources: ALEXA_DEVELOPER_PARAMETERS.map(parameterArn),
    }),
    new iam.PolicyStatement({
      sid: "WriteThisSitesAlexaParameters",
      actions: ["ssm:PutParameter"],
      resources: [parameterArn(`/papyrus/${config.siteId}/alexa/*`)],
    }),
    new iam.PolicyStatement({
      sid: "ScopeThisSitesAlexaSkillFunction",
      actions: ["lambda:GetPolicy", "lambda:AddPermission", "lambda:RemovePermission"],
      resources: [arn("lambda", "function", `amplify-${cmsAppId}-*papyrusalexaskill*`, ArnFormat.COLON_RESOURCE_NAME)],
    }),
    new iam.PolicyStatement({
      sid: "ReadAlexaAccountLinkingClient",
      actions: ["cognito-idp:DescribeUserPoolClient"],
      resources: [arn("cognito-idp", "userpool", "*", ArnFormat.SLASH_RESOURCE_NAME)],
    }),
    // Amplify Hosting writes the site's server-side (SSR) logs to /aws/amplify/<app id> with the app's service role, which is this role.
    // Without it every server log line is dropped (first seen on Machines on Machines, the day it moved to the scoped role).
    new iam.PolicyStatement({
      sid: "WriteThisSitesServerLogs",
      actions: ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogGroups"],
      resources: [
        `arn:${partition}:logs:${region}:${account}:log-group:/aws/amplify/${cmsAppId}`,
        `arn:${partition}:logs:${region}:${account}:log-group:/aws/amplify/${cmsAppId}:log-stream:*`,
      ],
    }),
    new iam.PolicyStatement({
      sid: "WakeQueueAddress",
      actions: ["sqs:GetQueueUrl"],
      resources: [`arn:${partition}:sqs:${region}:${account}:papyrus-${brandId}-agent-wakes.fifo`],
    }),
    // `sync-schedules` writes where this site is for the shared procedure runner, which trusts this parameter and not a wake's message: this site's one parameter only.
    new iam.PolicyStatement({
      sid: "WriteThisSitesRuntimeRecord",
      actions: ["ssm:GetParameter", "ssm:PutParameter"],
      resources: [parameterArn(`/papyrus/sites/${brandId}/runtime`)],
    }),
    new iam.PolicyStatement({ sid: "ListSchedules", actions: ["scheduler:ListSchedules"], resources: ["*"] }),
    new iam.PolicyStatement({
      sid: "SiteScheduleGroupEntries",
      actions: ["scheduler:GetSchedule", "scheduler:CreateSchedule", "scheduler:UpdateSchedule", "scheduler:DeleteSchedule"],
      resources: [arn("scheduler", "schedule", `papyrus-${brandId}-agent-schedules/*`, ArnFormat.SLASH_RESOURCE_NAME)],
    }),
    new iam.PolicyStatement({
      sid: "PassTheSchedulerRoleToTheSchedulerOnly",
      actions: ["iam:PassRole"],
      resources: [roleArn(`papyrus-${brandId}-agent-scheduler`)],
      conditions: { StringEquals: { "iam:PassedToService": "scheduler.amazonaws.com" } },
    }),
    new iam.PolicyStatement({
      sid: "DenyChangesToThePipelinesOwnRoles",
      effect: iam.Effect.DENY,
      actions: ["iam:*", "sts:AssumeRole"],
      resources: PIPELINE_ROLE_NAME_PREFIXES.map((prefix) => roleArn(`${prefix}*`)),
    }),
    new iam.PolicyStatement({
      sid: "DenyChangesToThePipelinesOwnStacks",
      effect: iam.Effect.DENY,
      actions: ["cloudformation:*"],
      resources: PIPELINE_STACK_NAMES.map((name) => `arn:${partition}:cloudformation:${region}:${account}:stack/${name}/*`),
    }),
  ];
}
