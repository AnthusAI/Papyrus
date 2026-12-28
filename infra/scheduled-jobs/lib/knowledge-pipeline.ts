import { CfnParameter, Stack, StackProps, Tags } from "aws-cdk-lib";
import * as iam from "aws-cdk-lib/aws-iam";
import * as s3assets from "aws-cdk-lib/aws-s3-assets";
import * as ssm from "aws-cdk-lib/aws-ssm";
import { Construct } from "constructs";
import { siteCostTags } from "../../amplify-app-shell/lib/cost-attribution";
import { KNOWLEDGE_STAGE_NAMES, DEFAULT_STAGE_TIMEOUT_SECONDS, type KnowledgeRunConfig } from "./knowledge-run-config";
import { PROJECTION_LOCK_PARAMETER_NAME, PROJECTION_LOCK_TABLE_NAME } from "./projection-lock-stack";
import { ScheduledContainerJob, type PipelineDefinition } from "./scheduled-container-job";

export const KNOWLEDGE_JOB_ID = "knowledge-run";

/** What the procedure runner gives as the cause when it stops a cancelled or expired job (`requested-stop-causes.json`). */
export const KNOWLEDGE_RUN_REQUESTED_STOP_CAUSES = ["job cancelled", "job expired"];

export const TREND_DRAFTS_STAGE = "trend-drafts";
/** The job script baked into the image (infra/knowledge-run/trend_drafts.py). It never exits non-zero. */
export const TREND_DRAFTS_COMMAND = ["python", "/opt/papyrus-jobs/trend_drafts.py"];

export const MONITOR_STORIES_STAGE = "monitor-stories";
/** The job script baked into the image (infra/knowledge-run/monitor_stories.py). It never exits non-zero and writes its own ledger row. */
export const MONITOR_STORIES_COMMAND = ["python", "/opt/papyrus-jobs/monitor_stories.py"];

/** CloudFormation parameter values (tokens) that switch on and aim the optional trend-drafts step. */
export type TrendDraftsOptions = { enabled: string; endpoint: string; snapshotUrl: string };
/** CloudFormation parameter values (tokens) that switch on and aim the optional monitor-stories step. */
export type MonitorStoriesOptions = { enabled: string; endpoint: string };

/** Where the stack publishes its ledger table's name, for the site's staff door to read when it is asked (docs/knowledge-cloud-run.md, "What a run costs"). */
export function knowledgeRunLedgerTableNameParameter(publication: string): string {
  return `/papyrus/${publication}/knowledge-run/ledger-table-name`;
}

const WAKE_QUEUE_SITE_ID_LENGTH = 40;

/** The procedure runner builds the same name from the site in the wake queue's name, so the site here is the brand id as that queue writes it (`state-machine-names.json`). */
export function knowledgeRunStateMachineName(brandId: string): string {
  const site = brandId.toLowerCase().replace(/[^a-z0-9-]/g, "-").replace(/-+/g, "-").replace(/^-|-$/g, "").slice(0, WAKE_QUEUE_SITE_ID_LENGTH);
  if (site === "") throw new Error(`The state machine is named after the site's brand, which must contain a letter or digit (got ${JSON.stringify(brandId)}).`);
  return `papyrus-${site}-${KNOWLEDGE_JOB_ID}`;
}

export function knowledgeRunStackName(publication: string): string {
  return `papyrus-scheduled-job-${KNOWLEDGE_JOB_ID}-${publication}`;
}

/**
 * The knowledge pipeline as a configuration of the generic construct: the ten stages in order, each running
 * `papyrus knowledge runs run-cloud-stage --stage <name>`, with the execution input read as
 * `{"publication": "<id>", "failStage": "<stage>"}` (both optional).
 */
export function knowledgePipeline(config: KnowledgeRunConfig, trendDrafts?: TrendDraftsOptions, monitorStories?: MonitorStoriesOptions): PipelineDefinition {
  const input = "$states.context.Execution.Input";
  return {
    stages: [
      ...KNOWLEDGE_STAGE_NAMES.map((name) => ({
        name,
        command: ["papyrus", "knowledge", "runs", "run-cloud-stage", "--stage", name],
        timeoutSeconds: config.stageTimeouts[name] ?? DEFAULT_STAGE_TIMEOUT_SECONDS,
      })),
      // Optional and last: after projection has published the snapshot. A failure here never fails the run.
      ...(trendDrafts ? [{
        name: TREND_DRAFTS_STAGE,
        command: TREND_DRAFTS_COMMAND,
        timeoutSeconds: 1800,
        retry: { maxAttempts: 0 },
        bestEffort: true,
        runIf: `'${trendDrafts.enabled}' = 'true'`,
        environment: { TREND_DRAFTS_ENDPOINT: trendDrafts.endpoint, TREND_DRAFTS_SNAPSHOT_URL: trendDrafts.snapshotUrl },
      }] : []),
      // Optional, after trend-drafts, and only for a site that opted in with `knowledgeRun.monitorStories`. A failure here never fails the run.
      ...(monitorStories && config.monitorStories ? [{
        name: MONITOR_STORIES_STAGE,
        command: MONITOR_STORIES_COMMAND,
        timeoutSeconds: 1800,
        retry: { maxAttempts: 0 },
        bestEffort: true,
        runIf: `'${monitorStories.enabled}' = 'true'`,
        environment: { MONITOR_STORIES_ENDPOINT: monitorStories.endpoint },
      }] : []),
    ],
    executionEnvironment: {
      KNOWLEDGE_PUBLICATION: `$exists(${input}.publication) ? ${input}.publication : '${config.publication}'`,
      KNOWLEDGE_EXECUTION_NAME: "$states.context.Execution.Name",
      KNOWLEDGE_EXECUTION_START: "$states.context.Execution.StartTime",
      KNOWLEDGE_FAIL_STAGE: `$exists(${input}.failStage) ? ${input}.failStage : ''`,
    },
  };
}

/**
 * What the `papyrus` command line reads before it runs a stage command: the lane (every stage command is an operator command, run with the
 * task role's AWS credentials) and the declared actor it refuses to run without. A scheduled run is neither a person nor an interactive agent,
 * so it declares an autonomous agent that uses no model of its own. infra/knowledge-run/command-line-environment.json pins these values
 * and knowledge_cloud/startup_test.py runs every stage command through the real command line with them.
 */
export const KNOWLEDGE_COMMAND_LINE_ENVIRONMENT: Record<string, string> = {
  PAPYRUS_GRAPHQL_AUTH: "iam",
  PAPYRUS_PROVENANCE: JSON.stringify({
    actorKind: "agent",
    executionMode: "autonomous",
    agentVendor: "Papyrus",
    agentProduct: "scheduled-knowledge-run",
    modelName: "none",
    modelVersionStatus: "unavailable",
  }),
};

/** Container environment from config. Computed variables win over the free-form `environment` map. */
export function knowledgeEnvironment(config: KnowledgeRunConfig, settingsArchive?: string): Record<string, string> {
  return {
    ...config.environment,
    ...KNOWLEDGE_COMMAND_LINE_ENVIRONMENT,
    PAPYRUS_PROJECTION_LOCK_TABLE: PROJECTION_LOCK_TABLE_NAME,
    PAPYRUS_PROJECTION_LOCK_WAIT_SECONDS: String(config.lockWaitSeconds),
    KNOWLEDGE_PUBLICATION: config.publication,
    // Only a site whose corpus key is not its siteId sets it; every other task finds the corpus by the siteId, as before.
    ...(config.corpusKey ? { KNOWLEDGE_CORPUS_KEY: config.corpusKey } : {}),
    // The zip of the site's committed settings (vocabulary, stop words, review guidance), shipped with this deploy; the run reads them from it and from nowhere else.
    ...(settingsArchive ? { KNOWLEDGE_SETTINGS_ARCHIVE: settingsArchive } : {}),
    // Lets every stage ask AppSync for the GraphQL endpoint it writes to config/amplify_outputs.json (the run only reads the endpoint from it).
    KNOWLEDGE_APPSYNC_API_ID: config.appSyncApiId,
    KNOWLEDGE_SITE_REPO: config.siteRepo,
    KNOWLEDGE_SITE_BRANCH: config.siteBranch,
    KNOWLEDGE_STATIC_SUBDIR: config.staticSubdir,
    KNOWLEDGE_OPENAI_KEY_PARAMETER: config.openAiKeyParameter,
    // Read by the typed-extraction stage, which hands the key to `papyrus knowledge runs extract-concepts` as TYPESAFE_API_KEY.
    KNOWLEDGE_DECISION_KEY_PARAMETER: config.decisionKeyParameter,
    // Read by the optional trend-drafts step only (infra/knowledge-run/trend_drafts.py).
    TREND_DRAFTS_MAX_AGE_DAYS: String(config.trendSnapshotMaxAgeDays),
    // Read by the optional monitor-stories step only (infra/knowledge-run/monitor_stories.py); set only when the site opted in.
    ...(config.monitorStories ? { MONITOR_STORIES_LIMIT: String(config.monitorStories.limit) } : {}),
    // Read by the trend-drafts and monitor-stories steps (infra/knowledge-run/*.py), which pass each host as --exclude-host; set only when the site lists hosts.
    ...(config.excludedSourceHosts?.length ? { KNOWLEDGE_EXCLUDED_SOURCE_HOSTS: config.excludedSourceHosts.join(",") } : {}),
    PAPYRUS_SITE_BUCKET: config.siteBucket,
    PAPYRUS_EDGE_DISTRIBUTION_ID: config.edgeDistributionId,
    PAPYRUS_PUBLICATION_KIND: "s3-projection",
    // The projection stages check this list against the deployed content-actions Lambda's before they write.
    PAPYRUS_PLUGINS: config.plugins.join(","),
    KNOWLEDGE_CONTENT_ACTIONS_FUNCTION: config.contentActionsFunction,
    KNOWLEDGE_AMPLIFY_APP_ID: config.amplifyAppId,
    AWS_REGION: config.region,
    HF_HOME: "/opt/hf",
    HF_HUB_OFFLINE: "1",
    // Honoured by the container only for an execution whose name starts with `test-`.
    KNOWLEDGE_ALLOW_TEST_FAILURE: "true",
    ...(config.beatsConfig ? { KNOWLEDGE_BEATS_CONFIG: config.beatsConfig } : {}),
    ...(config.conceptKinds ? { KNOWLEDGE_CONCEPT_KINDS: config.conceptKinds.join(",") } : {}),
    // Read by corpus-sync only; set only when the site opted in with `referenceDocuments`.
    ...(config.referenceDocuments
      ? { KNOWLEDGE_REFERENCE_DOCUMENTS_BUCKET: config.referenceDocuments.mediaBucket, KNOWLEDGE_REFERENCE_DOCUMENTS_EXTRACTOR: config.referenceDocuments.extractor }
      : {}),
    ...(config.monitorSources
      ? {
          KNOWLEDGE_MONITOR_SOURCES: config.monitorSources.join(","),
          ...(config.monitorWeeks !== undefined ? { KNOWLEDGE_MONITOR_WEEKS: String(config.monitorWeeks) } : {}),
          ...(config.monitorSuggestions ? { KNOWLEDGE_MONITOR_SUGGESTIONS: String(config.monitorSuggestions) } : {}),
        }
      : {}),
  };
}

function ssmParameterArn(config: KnowledgeRunConfig, name: string): string {
  return `arn:aws:ssm:${config.region}:${config.account}:parameter${name}`;
}

/** Task role statements beyond the state bucket and ledger: everything is named in config, nothing is `*`. */
export function knowledgeTaskStatements(config: KnowledgeRunConfig, settings?: s3assets.Asset): iam.PolicyStatement[] {
  const siteBucketArn = `arn:aws:s3:::${config.siteBucket}`;
  return [
    // Only a site that commits settings: read that one object of the CDK asset bucket, nothing else.
    ...(settings
      ? [new iam.PolicyStatement({ sid: "ReadRunSettings", actions: ["s3:GetObject"], resources: [`arn:aws:s3:::${settings.s3BucketName}/${settings.s3ObjectKey}`] })]
      : []),
    new iam.PolicyStatement({
      sid: "ProjectionLockTable",
      actions: ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem"],
      resources: [`arn:aws:dynamodb:${config.region}:${config.account}:table/${PROJECTION_LOCK_TABLE_NAME}`],
    }),
    new iam.PolicyStatement({
      sid: "ReadParameters",
      actions: ["ssm:GetParameter"],
      resources: [ssmParameterArn(config, PROJECTION_LOCK_PARAMETER_NAME), ssmParameterArn(config, config.openAiKeyParameter), ssmParameterArn(config, config.decisionKeyParameter)],
    }),
    new iam.PolicyStatement({
      sid: "ReadContentActionsConfiguration",
      actions: ["lambda:GetFunctionConfiguration"],
      resources: [`arn:aws:lambda:${config.region}:${config.account}:function:${config.contentActionsFunction}`],
    }),
    new iam.PolicyStatement({
      sid: "ReadDeployedCommit",
      actions: ["amplify:ListJobs"],
      resources: ["", "/jobs/*"].map((suffix) => `arn:aws:amplify:${config.region}:${config.account}:apps/${config.amplifyAppId}/branches/${config.siteBranch}${suffix}`),
    }),
    new iam.PolicyStatement({
      sid: "SignAppSyncRequests",
      actions: ["appsync:GraphQL"],
      resources: ["Query", "Mutation"].map((type) => `arn:aws:appsync:${config.region}:${config.account}:apis/${config.appSyncApiId}/types/${type}/fields/*`),
    }),
    new iam.PolicyStatement({
      sid: "ReadAppSyncEndpoint",
      actions: ["appsync:GetGraphqlApi"],
      resources: [`arn:aws:appsync:${config.region}:${config.account}:apis/${config.appSyncApiId}`],
    }),
    new iam.PolicyStatement({
      sid: "SiteBucketObjects",
      actions: ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
      resources: [`${siteBucketArn}/*`],
    }),
    new iam.PolicyStatement({ sid: "SiteBucketList", actions: ["s3:ListBucket", "s3:GetBucketLocation"], resources: [siteBucketArn] }),
    new iam.PolicyStatement({
      sid: "InvalidateEdge",
      actions: ["cloudfront:CreateInvalidation"],
      resources: [`arn:aws:cloudfront::${config.account}:distribution/${config.edgeDistributionId}`],
    }),
    // Only a site that opted in with `referenceDocuments`: read the extracted texts under one prefix of the media bucket, nothing else, no writes.
    ...(config.referenceDocuments
      ? [
          new iam.PolicyStatement({
            sid: "ReferenceDocumentTexts",
            actions: ["s3:GetObject"],
            resources: [`arn:aws:s3:::${config.referenceDocuments.mediaBucket}/${config.referenceDocuments.prefix}*`],
          }),
          new iam.PolicyStatement({
            sid: "ReferenceDocumentList",
            actions: ["s3:ListBucket"],
            resources: [`arn:aws:s3:::${config.referenceDocuments.mediaBucket}`],
            conditions: { StringLike: { "s3:prefix": [`${config.referenceDocuments.prefix}*`] } },
          }),
        ]
      : []),
  ];
}

export type KnowledgeRunStackProps = StackProps & { imageTag: string };

export class KnowledgeRunStack extends Stack {
  readonly job: ScheduledContainerJob;

  constructor(scope: Construct, id: string, config: KnowledgeRunConfig, props: KnowledgeRunStackProps) {
    const { imageTag, ...stackProps } = props;
    super(scope, id, {
      stackName: knowledgeRunStackName(config.publication),
      terminationProtection: true,
      ...stackProps,
    });
    Tags.of(this).add("Project", "Papyrus");
    Tags.of(this).add("Publication", config.publication);
    // The knowledge run serves one site (its publication is the site ID): its owner Account pays for it.
    for (const [key, value] of Object.entries(siteCostTags(config.publication))) Tags.of(this).add(key, value);

    // Off by default. The three values are parameters so that enabling the step is a change set, not a code change.
    const trendDrafts = {
      enabled: new CfnParameter(this, "TrendDraftsEnabled", {
        type: "String", default: "false", allowedValues: ["true", "false"],
        description: "true: after a successful run, draft trend stories from the fresh snapshot (private Proposals, nothing published).",
      }).valueAsString,
      endpoint: new CfnParameter(this, "TrendDraftsEndpoint", {
        type: "String", default: "", allowedPattern: "^(https://[a-z0-9]+\\.appsync-api\\.[a-z0-9-]+\\.amazonaws\\.com/graphql)?$",
        description: "The publication's AppSync GraphQL endpoint (the step signs its requests with the task role).",
      }).valueAsString,
      snapshotUrl: new CfnParameter(this, "TrendDraftsSnapshotUrl", {
        type: "String", default: "", allowedPattern: "^(https://[^ ]+/_data/knowledge/index\\.json)?$",
        description: "The published snapshot index, such as https://shipped.anth.us/_data/knowledge/index.json.",
      }).valueAsString,
    };
    // Only a site that opted in with `knowledgeRun.monitorStories` gets the step and its parameter (any other stack's template is unchanged); the
    // step is still off until the parameter says true. It reads the same AppSync endpoint as trend-drafts, so it has no endpoint parameter of its own.
    const monitorStories = config.monitorStories
      ? {
          enabled: new CfnParameter(this, "MonitorStoriesEnabled", {
            type: "String", default: "false", allowedValues: ["true", "false"],
            description: "true: after trend-drafts, write a cited story draft for each of the top monitored items (private Proposals, nothing published). Needs TrendDraftsEndpoint.",
          }).valueAsString,
          endpoint: trendDrafts.endpoint,
        }
      : undefined;
    // Only a site that commits settings gets the asset (any other stack's template is unchanged). CDK zips the directory and uploads it at deploy.
    const settings = config.settingsDirectory ? new s3assets.Asset(this, "RunSettings", { path: config.settingsDirectory }) : undefined;
    this.job = new ScheduledContainerJob(this, "Job", {
      jobId: KNOWLEDGE_JOB_ID,
      publication: config.publication,
      stateMachineName: knowledgeRunStateMachineName(config.brandId),
      pipeline: knowledgePipeline(config, trendDrafts, monitorStories),
      imageTag,
      reuseImageRepository: config.reuseImageRepository,
      defaultSize: { vCpu: config.vCpu, memoryMiB: config.memoryMiB, ephemeralStorageGiB: config.ephemeralStorageGiB },
      defaultStageTimeoutSeconds: DEFAULT_STAGE_TIMEOUT_SECONDS,
      schedule: { expression: config.schedule, state: config.scheduleState },
      scheduleInput: { publication: config.publication },
      environment: knowledgeEnvironment(config, settings ? `s3://${settings.s3BucketName}/${settings.s3ObjectKey}` : undefined),
      stateBucketEnvVar: "KNOWLEDGE_STATE_BUCKET",
      ledgerTableEnvVar: "KNOWLEDGE_LEDGER_TABLE",
      taskPolicyStatements: knowledgeTaskStatements(config, settings),
      alarmEmailParameter: config.alarmEmailParameter,
      requestedStopCauses: KNOWLEDGE_RUN_REQUESTED_STOP_CAUSES,
    });
    this.job.addOutputs(this);
    new ssm.StringParameter(this, "LedgerTableNameParameter", {
      parameterName: knowledgeRunLedgerTableNameParameter(config.publication),
      stringValue: this.job.ledgerTable.tableName,
      description: `Name of the knowledge run ledger table of ${config.publication}`,
    });
  }
}
