import { defineBackend, secret } from "@aws-amplify/backend";
import { Stack } from "aws-cdk-lib";
import type * as backup from "aws-cdk-lib/aws-backup";
import * as dynamodb from "aws-cdk-lib/aws-dynamodb";
import { Effect, PolicyStatement } from "aws-cdk-lib/aws-iam";
import { CfnEventSourceMapping, CfnFunction, Function as LambdaFunction, FunctionUrlAuthType } from "aws-cdk-lib/aws-lambda";
import * as s3 from "aws-cdk-lib/aws-s3";
import { CfnIndex, CfnVectorBucket, CfnVectorBucketPolicy } from "aws-cdk-lib/aws-s3vectors";
import type { Construct } from "constructs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { DEFAULT_RESOLVER_WAVE_SIZE, orderModelStacksInWaves } from "./resolver-waves";
import { resolveSitePublication } from "./publication/default-publication";
import { readDraftPreviews } from "./publication/redirect-rules";
import { REPROJECT_ON_DEPLOY_TIMEOUT_SECONDS, addReprojectOnDeploy, reprojectDeployToken } from "./publication/reproject-on-deploy";
import { contentActionsCodeFingerprint, renderFingerprint } from "./publication/render-fingerprint";
import { signInOrigins } from "./publication/reader-security-headers";
import { addProjectionRetries, addS3ProjectionPublication, type S3ProjectionPublication } from "./publication/s3-projection";
import { addProjectionDeadLetterGrowthAlarm, addPublishedPagesFreshness } from "./publication/freshness-alarms";
import { addScheduledPublishing, MAXIMUM_SITE_ID_LENGTH, PUBLICATION_TIME_ZONE_ENV } from "./publication/scheduled-publishing";
import { planRenditions } from "./publication/renditions-settings";
import { addProjectionLeaseAccess } from "./publication/projection-lease";
import { contentActionsPublicationWiring, planS3ProjectionBackend } from "./publication/s3-projection-settings";
import { rebuildTriggerSettings } from "./rebuild-trigger-settings";
import { assertValidAgentsConfig, assertValidMonitoringConfig, assertValidPublicationConfig, assertValidTenancyConfig, resolveTenancyMode, tenancyFunctionEnvironment } from "./site-backend-config";
import { revalidateSecretReadStatement } from "./revalidate-secret-policy";
import {
  revalidateDistributionEnvironment,
  revalidateInvalidationStatement,
  validateRevalidateDistributionIds,
} from "./revalidate-invalidation-settings";
import { allowStoryActivityAppend, allowStoryOwnerResolution, createStoryActivityTable } from "./data/story-activity";
import { enablePointInTimeRecoveryOnDataTables } from "./data-table-recovery";
import { enableItemExpiry } from "./data-table-expiry";
import { applySiteBackendCostTags, sharedStackCostAttribution, siteCostAttribution, wireSiteUsageSender } from "./cost-attribution";
import { addSharedStackAlarms } from "./shared-stack/alarms";
import { addSharedStackDeny, isModelDataStack } from "./shared-stack/deny";
import { applyPermissionsBoundary, PERMISSIONS_BOUNDARY_ENV, resolvePermissionsBoundaryName } from "./permissions-boundary";
import { isInfrastructureConstructId } from "./shared-stack/inline-policy";
import { applySharedStackIsolation } from "./shared-stack/isolation";
import { sharedTierPlan } from "./shared-stack/names";
import { sharedStackSettings } from "./shared-stack/settings";
import { addInvalidationPathAlarm } from "./publication/invalidation-alarm";
import { applyCognitoDomainPrefix, applyGoogleEmailVerifiedMapping, authConfigFromEnv, defineSiteAuth, siteAuthRedirectUrls } from "./auth/resource";
import { PROSPECTUS_SIGN_IN_CALLBACK_PATH, addProspectusGoogleOnlyClient, cliFederationClientCallbackUrls, trustClientOnIdentityPool } from "./auth/prospectus-google-client";
import { cliLoginBrokerCode, cliLoginPagesCode } from "./cli-login/bundle";
import { addCliRemoteLogin, planCliEnrollment, planCliRemoteLogin } from "./cli-login/remote-login";
import { addMcpOAuth, planMcpOAuth } from "./mcp-oauth/resource";
import { addMcpStaffClient, assertDistinctMcpClients, planMcpStaffClient } from "./auth/mcp-staff-client";
import { wireImageRounds } from "./mcp-tools/image-rounds";
import { allowProcedureChecking } from "./mcp-tools/procedure-check";
import { addMcpTools, mcpSiteSettingsFiles, mcpToolsOutput, readerPublication, storageUploadOrigin } from "./mcp-tools/resource";
import { papyrusVersion } from "./functions/shared/python-bundle";
import { storyPublicationRequestsAvailable, wireMcpStoryTables } from "./mcp-tools/story-availability";
import { cognitoAuthorizeEndpoint, cognitoTokenEndpoint } from "./cli-login/cognito-endpoint";
import { wireMcpReferenceDecisionTable } from "./mcp-tools/reference-availability";
import { defineSiteData } from "./data/resource";
import { agentPieces } from "./agents/pieces";
import { enableItemStream } from "./agents/item-change-feed";
import { allowChangeFeedRelay, enableFeedStreams, STORY_SOURCE_TABLES } from "./agents/change-feeds";
import { FEED_STREAM_VIEW, planFeeds, tableStream, type FeedTable, type StreamReaderId } from "./agents/stream-readers";
import { addAgentsStack } from "./agents/stack";
import { AGENT_RUNTIME_OUTPUT, agentRuntimeOutput } from "./agents/runtime-output";
import { firstDeployDoorsNotice, isBootstrapStage, resolveExcludedModelGroups } from "./data/schema";
import { editorialChecks } from "./functions/editorial-checks/resource";
import { automationView } from "./functions/automation-view/resource";
import { imageService, setSiteFilesForImageServiceBundle } from "./functions/image-service/resource";
import { wireImageService } from "./functions/image-service/wire";
import { wireAutomationView } from "./functions/automation-view/wire";
import { wireEntityLabelSync } from "./functions/entity-label-sync/wire";
import { wireLinkedReferenceAcceptance } from "./functions/linked-reference-acceptance/wire";
import { wireLocalizationDispatch } from "./functions/localization-dispatch/wire";
import { announcements } from "./functions/announcements/resource";
import { wireAnnouncements } from "./functions/announcements/wire";
import { ADMIN_AGENT_POLICY_GRANT_STACK_NAME, ADMIN_AGENT_POLICY_GROUP, addAdminAgentPolicyGrant } from "./agents/admin-policy-grant";
import { agentPolicy } from "./functions/agent-policy/resource";
import { wireAgentPolicy } from "./functions/agent-policy/wire";
import { adminOperations, setSiteFilesForStaffDoorBundle, staffOperations } from "./staff-operations/resource";
import { resolveKnowledgeRunLedger } from "./staff-operations/knowledge-run-ledger";
import { wireStaffOperations } from "./staff-operations/wire";
import { proposalActions } from "./functions/proposal-actions/resource";
import { wireProposalActions } from "./functions/proposal-actions/wire";
import { monitoringView } from "./functions/monitoring-view/resource";
import { wireEmailReferenceIntake, wireMonitoringView } from "./functions/monitoring-view/wire";
import { wireEditorialChecks } from "./functions/editorial-checks/wire";
import { resolvePlugins } from "./plugins/registry";
import { addLambdaEnvironmentBudgetCheck } from "./lambda-environment-budget";
import { wirePlugins } from "./plugins/wire";
import { assignmentAction } from "./functions/assignment-action/resource";
import { scopeAssignmentDataAccess } from "./functions/assignment-action/data-access";
import { categoryAction } from "./functions/category-action/resource";
import { ConsoleChatResponderStack } from "./functions/console-chat-responder/resource";
import { contentActions, contentActionsBundledSettings, contentActionsRequirements, setSiteFilesForContentActionsBundle } from "./functions/content-actions/resource";
import { knowledgeQuery } from "./functions/knowledge-query/resource";
import { wireReferenceWordIndex } from "./functions/reference-word-index/wire";
import { allowSearchDocumentBuild, addSearchDocumentOnDeploy } from "./functions/search-document/build-on-deploy";
import { allowStoryLeadsRead, allowSearchDocumentRead, allowTopicRunsAccess, allowSearchDocumentRelay, itemStreamPlan, wireSearchDocument } from "./functions/search-document/wire";
import { manageUserRole } from "./functions/manage-user-role/resource";
import { tenantClaims } from "./functions/tenant-claims/resource";
import { applyTenantSessionClaims } from "./auth/tenant-session-claims";
import { modelAttachmentUpload } from "./functions/model-attachment-upload/resource";
import { newsroomSummary } from "./functions/newsroom-summary/resource";
import { derivePublicFormOrigins } from "./functions/public-forms/origins";
import { publicForms } from "./functions/public-forms/resource";
import { wirePublicForms } from "./functions/public-forms/wire";
import { procedureAction } from "./functions/procedure-action/resource";
import { readerSettings } from "./functions/reader-settings/resource";
import { emailSubmissionProcessor } from "./functions/email-submission-processor/resource";
import { sesInboundReceive } from "./functions/ses-inbound-receive/resource";
import { slackDelivery } from "./functions/slack-delivery/resource";
import { slackEvents } from "./functions/slack-events/resource";
import { addInboundEmailSesIntake } from "./inbound-email/ses-intake";
import { inboundDnsRecordName, resolveInboundEmailSettings } from "./inbound-email/settings";
import { InboundEmailStack } from "./inbound-email/stack";
import {
  deriveKnowledgeVectorIndexName,
  deriveReceiptRuleName,
  deriveReceiptRuleSetName,
  deriveStorageBackupVaultName,
  planInboundEmailSes,
  assertFeaturePrerequisites,
  resolveSiteBackendFeatureFlags,
  sanitizeAwsName,
  type SiteBackendIdentity,
} from "./site-backend-names";
import { addStorageBackups } from "./storage-backups/construct";
import { storage } from "./storage/resource";
import type { PapyrusSite } from "../lib/define-site";
import { connectToSiteApi } from "./site-api-access";
import { readSiteProductionUrl, readSiteUrls, siteUrlsEnvironment } from "./publication/site-urls";
import { bundledEnvironmentFile } from "./functions/shared/bundled-environment";

export type DefineSiteBackendOptions = {
  /**
   * Add the deny on the shared tier's resources to every dedicated role (default true). Only the synth test that proves the deny is
   * the whole difference turns it off, to get the template without it.
   */
  dedicatedSharedStackDeny?: boolean;
};

export function defineSiteBackend(papyrusSite: PapyrusSite, options: DefineSiteBackendOptions = {}) {
  // `papyrus.config.ts`'s default export. Backend options live under `backend`;
  // the default brand id namespaces account-global resources.
  const site = { brandId: papyrusSite.defaultBrand, ...papyrusSite.backend };
  // Prospectus cost accounting: on when `papyrus-infra backend-deploy` asks for a cost tag wave (PAPYRUS_COST_TAG_WAVE).
  // Null, from a plain `ampx pipeline-deploy`, leaves the backend untouched. A shared stack is always tagged (see below).
  const knowledgeVectorDimension = 1536;
  const knowledgeEmbeddingModel = "text-embedding-3-small";

  const amplifyBranch = (process.env.AWS_BRANCH ?? "").trim();
  const amplifyAppId = (process.env.AWS_APP_ID ?? "").trim();
  // Amplify app id whose `main` branch is the original p.apyr.us backend; only
  // that app keeps the historical account-global names (see site-backend-names.ts).
  const productionAppId = (site.productionAppId ?? "").trim();
  const siteBackendIdentity: SiteBackendIdentity = {
    brandId: (
      site.brandId
      ?? process.env.PAPYRUS_SITE_BRAND
      ?? process.env.NEXT_PUBLIC_PAPYRUS_SITE_BRAND
      ?? "papyrus"
    ).trim().toLowerCase(),
    amplifyAppId,
    amplifyBranch,
    productionAppId,
  };
  const knowledgeVectorIndexName = deriveKnowledgeVectorIndexName(siteBackendIdentity);
  const featureFlags = resolveSiteBackendFeatureFlags(site.features, process.env, siteBackendIdentity);
  assertFeaturePrerequisites(featureFlags, process.env);
  const enableInboundEmail = featureFlags.inboundEmail;
  const enableSlackAgent = featureFlags.slack;
  const enableStorageBackups = featureFlags.storageBackups;

  const baseAuthConfig = site.auth ?? authConfigFromEnv();
  const activeBrand = (papyrusSite.brands ?? []).find((brand) => brand.id.toLowerCase() === siteBackendIdentity.brandId);
  const authConfig = {
    ...baseAuthConfig,
    newsroomBasePath: baseAuthConfig.newsroomBasePath ?? activeBrand?.newsroomBasePath,
  };
  const publication = resolveSitePublication(site, activeBrand?.renderer?.kind);
  if (publication !== undefined) assertValidPublicationConfig(publication);
  assertValidMonitoringConfig(site.monitoring);
  assertValidAgentsConfig(site.agents);
  assertValidTenancyConfig(site.tenancy);
  const tenancyMode = resolveTenancyMode(site.tenancy);
  // A shared stack is one of two fixed tiers (docs/shared-stack.md). Its settings (reserved concurrency, alarm thresholds) come from
  // amplify/shared-stack/settings.json, and a tier whose numbers are not measured yet refuses to synthesise.
  const sharedTier = tenancyMode === "shared" ? sharedTierPlan(site.tenancy!.tier!) : undefined;
  const sharedSettings = sharedTier ? sharedStackSettings(sharedTier.tier) : undefined;
  const costAttribution = sharedTier ? sharedStackCostAttribution(sharedTier) : siteCostAttribution();
  if (sharedTier && (publication?.projector !== undefined || publication?.staticDir !== undefined)) {
    throw new Error("A shared stack serves many sites, so its publication cannot name one site's projector or static directory.");
  }
  const emailMonitorId = site.monitoring?.emailMonitorId ?? "hn";
  const publicationPlan = planS3ProjectionBackend(publication);
  const renditionsPlan = planRenditions(publication, process.cwd());
  const plugins = resolvePlugins(site.plugins, { staticDir: publication?.staticDir });
  // The shared stack bundles no site's files: its configuration comes from the site store, one site per tenant.
  // A plugin's structured settings travel in the bundle (papyrus_settings.json), never in the environment, which Lambda caps at 4 KB.
  const bundledSettings = contentActionsBundledSettings(plugins, { livePrefixes: publication?.cache?.livePrefixes });
  const publicationFiles = sharedTier ? [] : publicationPlan.enabled ? publicationPlan.siteFiles : undefined;
  // The site's URL settings (a thread's link and a preview's link name the Story's page from them) travel in the bundles of the image service and the staff door too (papyrus_environment.json).
  const imageServiceEnvironment = bundledEnvironmentFile(siteUrlsEnvironment(readSiteUrls(publication?.staticDir)));
  setSiteFilesForImageServiceBundle(imageServiceEnvironment ? [imageServiceEnvironment] : undefined);
  setSiteFilesForStaffDoorBundle(sharedTier || !imageServiceEnvironment ? undefined : [imageServiceEnvironment]);
  setSiteFilesForContentActionsBundle(bundledSettings ? [...(publicationFiles ?? []), bundledSettings] : publicationFiles);
  const pluginDefinitions = Object.assign({}, ...plugins.map(({ plugin }) => plugin.schemaDefinitions()));
  const pluginFunctions: Record<never, never> = Object.assign({}, ...plugins.map(({ plugin }) => plugin.functions()));
  // Off unless the site turns it on; then it needs the site's origin and compute role (see amplify/cli-login/remote-login.ts).
  const cliRemoteLoginPlan = planCliRemoteLogin(featureFlags.cliRemoteLogin, process.env);
  if (cliRemoteLoginPlan && authConfig.disableGoogleOAuth === true) {
    throw new Error("Remote CLI login signs in through the Cognito hosted UI with Google, so it cannot be enabled when Google sign-in is disabled.");
  }
  if (featureFlags.cliOnFederationClient && authConfig.disableGoogleOAuth === true) {
    throw new Error("The CLI signs in on the Prospectus federation client, which is Google-only, so it cannot be enabled when Google sign-in is disabled.");
  }
  const cliFederationCallbackUrls = cliFederationClientCallbackUrls(featureFlags.cliOnFederationClient, process.env);
  const excludedModelGroups = resolveExcludedModelGroups(site.excludeModelGroups, process.env);
  const firstDeployDoorsNoticeLine = firstDeployDoorsNotice(excludedModelGroups);
  if (firstDeployDoorsNoticeLine) console.log(firstDeployDoorsNoticeLine);
  const serverDoorsIncluded = !excludedModelGroups.includes("serverDoors");
  const backend = defineBackend({
    ...pluginFunctions,
    ...(serverDoorsIncluded ? { adminOperations, staffOperations } : {}),
    agentPolicy,
    announcements,
    assignmentAction,
    automationView,
    auth: defineSiteAuth(authConfig, cliRemoteLoginPlan ? [cliRemoteLoginPlan.callbackUri] : []),
    categoryAction,
    contentActions,
    editorialChecks,
    imageService,
    data: defineSiteData(pluginDefinitions, excludedModelGroups),
    knowledgeQuery,
    manageUserRole,
    monitoringView,
    modelAttachmentUpload,
    newsroomSummary,
    procedureAction,
    proposalActions,
    publicForms,
    readerSettings,
    emailSubmissionProcessor,
    sesInboundReceive,
    slackEvents,
    slackDelivery,
    storage,
    tenantClaims,
  });

  // Tenancy mode reaches every function; dedicated adds nothing, so an existing site's template is unchanged.
  for (const resource of Object.values(backend) as Array<{ resources?: { lambda?: unknown }; addEnvironment?: unknown }>) {
    const lambda = resource?.resources?.lambda;
    if (!(lambda instanceof LambdaFunction)) continue;
    for (const [name, value] of Object.entries(tenancyFunctionEnvironment(tenancyMode))) lambda.addEnvironment(name, value);
  }

  enablePointInTimeRecoveryOnDataTables(backend.data.resources.cfnResources.amplifyDynamoDbTables);
  enableItemExpiry(backend.data.resources.cfnResources.amplifyDynamoDbTables);

  if (authConfig.disableGoogleOAuth !== true) {
    applyGoogleEmailVerifiedMapping(backend.auth.stack);
  }

  orderModelStacksInWaves(
    backend.data.resources.graphqlApi.node.scope as Construct,
    Object.keys(backend.data.resources.tables),
    site.resolverWaveSize ?? DEFAULT_RESOLVER_WAVE_SIZE,
  );

  // Session role claims (PPY-0bb0fd): the pre-token trigger moves to event version 2 on the Essentials plan and reads the two
  // tenancy models when the `tenancy` model group is deployed. Dark: no authorization rule reads the claims yet.
  applyTenantSessionClaims(
    backend.auth.resources.cfnResources.cfnUserPool,
    backend.tenantClaims.resources.lambda,
    "TenantMembership" in backend.data.resources.tables && "TenantSelection" in backend.data.resources.tables,
  );

  const requestedCognitoDomainPrefix = (authConfig.cognitoDomainPrefix ?? "").trim();
  if (
    authConfig.applyCognitoDomainPrefix === true
    && requestedCognitoDomainPrefix !== ""
    && authConfig.disableGoogleOAuth !== true
  ) {
    applyCognitoDomainPrefix(backend.auth.stack, requestedCognitoDomainPrefix);
  }

  const prospectusGoogleOnlyClient = authConfig.disableGoogleOAuth === true
    ? undefined
    : addProspectusGoogleOnlyClient(backend.auth.stack, backend.auth.resources.userPool, siteAuthRedirectUrls(authConfig), cliFederationCallbackUrls);

  // The CLI's signed-in editors upload story images straight to S3 with identity-pool credentials, so the pool must
  // trust the CLI's client too (the web client already is trusted). Only when the CLI is on the federation client.
  if (prospectusGoogleOnlyClient && featureFlags.cliOnFederationClient) {
    trustClientOnIdentityPool(
      backend.auth.resources.cfnResources.cfnIdentityPool,
      backend.auth.resources.cfnResources.cfnIdentityPoolRoleAttachment,
      prospectusGoogleOnlyClient.ref,
    );
  }

  const mcpPlan = planMcpOAuth(featureFlags.mcp, process.env);
  // Renewable staff access (off unless the site opts in): a distinct Google-only app client for connected agents, never trusted on the identity pool.
  const mcpStaffPlan = planMcpStaffClient(featureFlags, mcpPlan, authConfig.disableGoogleOAuth === true);
  const mcpStaffClient = mcpStaffPlan ? addMcpStaffClient(backend.auth.stack, backend.auth.resources.userPool, mcpStaffPlan) : undefined;
  if (mcpStaffClient) {
    assertDistinctMcpClients({
      web: backend.auth.resources.userPoolClient.userPoolClientId,
      cli: prospectusGoogleOnlyClient && featureFlags.cliOnFederationClient ? prospectusGoogleOnlyClient.ref : undefined,
      mcp: mcpStaffClient.ref,
    });
  }
  const mcpStaffProvider = mcpStaffPlan && mcpStaffClient ? {
    userPoolId: backend.auth.resources.userPool.userPoolId,
    userPoolArn: backend.auth.resources.userPool.userPoolArn,
    region: backend.auth.stack.region,
    clientId: mcpStaffClient.ref,
    redirectUri: mcpStaffPlan.callbackUrl,
    tokenEndpoint: cognitoTokenEndpoint(backend.auth.stack),
  } : undefined;
  const mcpOAuth = mcpPlan ? addMcpOAuth(backend.createStack("McpOAuth"), mcpPlan, undefined, mcpStaffProvider) : undefined;
  const readerResource = (backend as unknown as { readerActions?: { resources: { lambda: LambdaFunction } } }).readerActions;
  const mcpTools = mcpPlan ? addMcpTools(backend.createStack("McpTools"), mcpPlan, {
    endpoint: backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl,
    tenant: (process.env.PAPYRUS_TENANT_ID ?? "").trim(),
    publication: readerPublication((process.env.PAPYRUS_SITE_ORIGIN ?? "").trim()),
    reader: readerResource?.resources.lambda,
    referenceSingleTenant: (process.env.PAPYRUS_MCP_REFERENCE_SINGLE_TENANT ?? "").trim() === "true",
    singlePublication: (process.env.PAPYRUS_SINGLE_PUBLICATION_BACKEND ?? "").trim() === "true",
    siteId: siteBackendIdentity.brandId,
    publicationName: (activeBrand?.publicationName ?? "").trim() || undefined,
    storyPublishRequests: storyPublicationRequestsAvailable(backend.data.resources.tables),
    storyDrafts: Boolean(backend.data.resources.tables.Item),
    siteFiles: mcpSiteSettingsFiles(publication?.staticDir),   // the site's projection.json, in the bundle: the story checks judge a Story against it (PPY-4b669e)
    systemReads: {
      cmsAppId: amplifyAppId,
      cmsBranch: amplifyBranch,
      reader: site.reader,
      stagingEnabled: site.stagingBuild?.enabled === true,
      tenant: (process.env.PAPYRUS_TENANT_ID ?? "").trim(),
      siteBucketName: backend.storage.resources.bucket.bucketName,
      siteBucketArn: backend.storage.resources.bucket.bucketArn,
      siteConfig: {
        publication: readerPublication((process.env.PAPYRUS_SITE_ORIGIN ?? "").trim()),
        tenant: (process.env.PAPYRUS_TENANT_ID ?? "").trim(),
        tenancyMode,
        cmsAppId: amplifyAppId,
        branch: amplifyBranch,
        papyrusVersion: papyrusVersion(),
        mcp: {
          referenceDecisions: (process.env.PAPYRUS_MCP_REFERENCE_SINGLE_TENANT ?? "").trim() === "true",
          storyDrafts: Boolean(backend.data.resources.tables.Item),
          storyPublishRequests: storyPublicationRequestsAvailable(backend.data.resources.tables),
        },
      },
    },
  }) : undefined;

  const cliEnrollmentPlan = cliRemoteLoginPlan
    ? planCliEnrollment(process.env.PAPYRUS_ENABLE_CLI_ENROLLMENT?.trim() === "true")
    : undefined;
  const cliRemoteLogin = cliRemoteLoginPlan
    ? addCliRemoteLogin(backend.createStack("CliRemoteLogin"), {
        plan: cliRemoteLoginPlan,
        clientId: prospectusGoogleOnlyClient && featureFlags.cliOnFederationClient
          ? prospectusGoogleOnlyClient.ref
          : backend.auth.resources.userPoolClient.userPoolClientId,
        graphqlEndpoint: backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl,
        authorizeEndpoint: cognitoAuthorizeEndpoint(backend.auth.stack),
        product: `Papyrus (${new URL(cliRemoteLoginPlan.origin).host})`,
        brokerCode: cliLoginBrokerCode(),
        pagesCode: cliLoginPagesCode(),
        alarmTopicArn: (process.env.PAPYRUS_ALARM_TOPIC_ARN ?? "").trim() || undefined,
        ...cliEnrollmentPlan,
      })
    : undefined;

  const amplifyBackendDir = dirname(fileURLToPath(import.meta.url));
  // Repo root in a Papyrus checkout; package root when installed from npm.
  const projectRoot = resolve(amplifyBackendDir, "..");
  const enableConsoleResponder = featureFlags.consoleResponder;

  const inboundEmailLocalParts = (process.env.PAPYRUS_INBOUND_EMAIL_LOCAL_PARTS ?? "submissions,suggestions")
    .split(",")
    .map((entry) => entry.trim().toLowerCase())
    .filter(Boolean);
  const inboundSesPlan = planInboundEmailSes(siteBackendIdentity, enableInboundEmail, site.inboundEmailSes);
  // Undefined while the site has inbound email off; when it is on, a missing setting stops the synth here.
  const inbound = enableInboundEmail
    ? resolveInboundEmailSettings(process.env, { manageDomainIdentity: inboundSesPlan.manageDomainIdentity })
    : undefined;

  let slackEventsUrl: string | undefined;

  if (enableConsoleResponder || enableSlackAgent) {
    const messageTable = backend.data.resources.tables.Message;
    const cfnTables = backend.data.resources.cfnResources.cfnTables;
    const messageCfnTable =
      cfnTables.Message
      ?? cfnTables.MessageTable
      ?? Object.entries(cfnTables).find(([key]) => {
        const normalized = key.toLowerCase();
        return normalized.includes("message") && !normalized.includes("thread");
      })?.[1];

    if (messageCfnTable) {
      messageCfnTable.streamSpecification = {
        streamViewType: dynamodb.StreamViewType.NEW_IMAGE,
      };
    }

    const messageStreamArn = messageTable.tableStreamArn ?? messageCfnTable?.attrStreamArn;
    if (!messageStreamArn) {
      throw new Error(`Message agents require Message table stream ARN. cfnTables=${Object.keys(cfnTables).join(",")}`);
    }

    const messageThreadTable = backend.data.resources.tables.MessageThread;
    const dataStack = Stack.of(messageTable);
    const graphqlEndpoint = backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl;
    const amplifySsmEnvConfig = process.env.AMPLIFY_SSM_ENV_CONFIG?.trim() || "";

    if (enableConsoleResponder) {
      new ConsoleChatResponderStack(dataStack, "ConsoleChatResponder", {
        messageTable,
        messageStreamArn,
        threadTable: messageThreadTable,
        projectRoot,
        graphqlEndpoint,
        responseTarget: process.env.PAPYRUS_CONSOLE_RESPONSE_TARGET,
        model: process.env.PAPYRUS_CONSOLE_MODEL,
        prebuiltImageUri: process.env.PAPYRUS_CONSOLE_RESPONDER_IMAGE_URI,
      });
    }

    if (enableSlackAgent) {
      const slackEventsLambda = backend.slackEvents.resources.lambda as LambdaFunction;
      const slackDeliveryLambda = backend.slackDelivery.resources.lambda as LambdaFunction;
      slackEventsLambda.addToRolePolicy(
        new PolicyStatement({
          actions: ["appsync:GraphQL"],
          resources: ["*"],
        }),
      );
      connectToSiteApi(backend.slackEvents, graphqlEndpoint);
      backend.slackEvents.addEnvironment(
        "PAPYRUS_CONSOLE_RESPONSE_TARGET",
        (process.env.PAPYRUS_CONSOLE_RESPONSE_TARGET ?? "cloud").trim() || "cloud",
      );
      backend.slackEvents.addEnvironment(
        "PAPYRUS_SLACK_ALLOWED_USER_IDS",
        (process.env.PAPYRUS_SLACK_ALLOWED_USER_IDS ?? "").trim(),
      );
      if (amplifySsmEnvConfig) {
        backend.slackEvents.addEnvironment("AMPLIFY_SSM_ENV_CONFIG", amplifySsmEnvConfig);
        backend.slackDelivery.addEnvironment("AMPLIFY_SSM_ENV_CONFIG", amplifySsmEnvConfig);
      }
      connectToSiteApi(backend.slackDelivery, graphqlEndpoint);
      backend.slackDelivery.addEnvironment(
        "PAPYRUS_CONSOLE_RESPONSE_TARGET",
        (process.env.PAPYRUS_CONSOLE_RESPONSE_TARGET ?? "cloud").trim() || "cloud",
      );
      const slackBotTokenName = (process.env.PAPYRUS_SLACK_BOT_TOKEN_NAME ?? "PAPYRUS_SLACK_BOT_TOKEN").trim();
      backend.slackDelivery.addEnvironment("PAPYRUS_SLACK_BOT_TOKEN", secret(slackBotTokenName));

      const slackStack = Stack.of(slackEventsLambda);
      const slackSsmResources = amplifyAppId
        ? [
            `arn:aws:ssm:${slackStack.region}:${slackStack.account}:parameter/amplify/${amplifyAppId}/*`,
            `arn:aws:ssm:${slackStack.region}:${slackStack.account}:parameter/amplify/shared/${amplifyAppId}/*`,
          ]
        : [`arn:aws:ssm:${slackStack.region}:${slackStack.account}:parameter/amplify/*`];
      const slackSsmPolicy = new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ["ssm:GetParameter", "ssm:GetParameters"],
        resources: slackSsmResources,
      });
      slackEventsLambda.addToRolePolicy(slackSsmPolicy);
      slackDeliveryLambda.addToRolePolicy(slackSsmPolicy);

      // Wire Slack on the data stack (not a nested SlackAgent stack) to avoid CloudFormation
      // circular dependencies between Message and slack-delivery in the data resource group.
      const slackEventsFunctionUrl = slackEventsLambda.addFunctionUrl({
        authType: FunctionUrlAuthType.NONE,
      });
      slackEventsUrl = slackEventsFunctionUrl.url;

      const slackConsumerStack = backend.createStack("slack-consumer");
      new CfnEventSourceMapping(slackConsumerStack, "SlackDeliveryMessageStreamMapping", {
        batchSize: 1,
        eventSourceArn: messageStreamArn,
        functionName: slackDeliveryLambda.functionArn,
        functionResponseTypes: ["ReportBatchItemFailures"],
        maximumRetryAttempts: 2,
        startingPosition: "LATEST",
      });

      slackDeliveryLambda.addToRolePolicy(
        new PolicyStatement({
          effect: Effect.ALLOW,
          actions: [
            "dynamodb:DescribeStream",
            "dynamodb:GetRecords",
            "dynamodb:GetShardIterator",
            "dynamodb:ListStreams",
          ],
          resources: [messageStreamArn],
        }),
      );
      slackDeliveryLambda.addToRolePolicy(
        new PolicyStatement({
          effect: Effect.ALLOW,
          actions: ["dynamodb:GetItem", "dynamodb:Query", "dynamodb:BatchGetItem"],
          resources: [messageTable.tableArn, `${messageTable.tableArn}/index/*`],
        }),
      );
      slackDeliveryLambda.addToRolePolicy(
        new PolicyStatement({
          effect: Effect.ALLOW,
          actions: ["appsync:GraphQL"],
          resources: ["*"],
        }),
      );
    }
  }

  const storageBucket = backend.storage.resources.bucket;
  const storageStack = Stack.of(storageBucket);

  let storageBackupPlan: backup.BackupPlan | undefined;
  let storageBackupVault: backup.BackupVault | undefined;

  const storageBucketCfn = storageBucket.node.defaultChild as s3.CfnBucket | undefined;
  if ((enableStorageBackups || enableInboundEmail || renditionsPlan.enabled) && storageBucketCfn) {
    // Backups, inbound-email intake and upload-time renditions all rely on S3 → EventBridge notifications.
    storageBucketCfn.addPropertyOverride(
      "NotificationConfiguration.EventBridgeConfiguration.EventBridgeEnabled",
      true,
    );
  }

  if (enableStorageBackups) {
    const storageBackupsStack = backend.createStack("storage-backups");
    const storageBackupVaultName = deriveStorageBackupVaultName(
      siteBackendIdentity,
      process.env.PAPYRUS_STORAGE_BACKUP_VAULT_NAME,
    );

    const storageBackups = addStorageBackups(storageBackupsStack, {
      storageBucket,
      backupVaultName: storageBackupVaultName,
    });
    storageBackupVault = storageBackups.vault;
    storageBackupPlan = storageBackups.plan;
  }

  // Grant S3 access on Lambda roles only (not storage bucket policies) to avoid
  // storage ↔ data nested-stack circular dependencies from allow.resource().
  const corporaObjectArn = `${storageBucket.bucketArn}/corpora/*`;
  const mediaObjectArn = `${storageBucket.bucketArn}/media/*`;
  const newsroomObjectArn = `${storageBucket.bucketArn}/newsroom/*`;
  const grantCorporaRead = (lambda: LambdaFunction) => {
    lambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["s3:GetObject"],
        resources: [corporaObjectArn],
      }),
    );
  };
  const grantNewsroomReadWrite = (lambda: LambdaFunction) => {
    lambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["s3:GetObject", "s3:PutObject"],
        resources: [newsroomObjectArn],
      }),
    );
  };
  const grantNewsroomReadWriteDelete = (lambda: LambdaFunction) => {
    lambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
        resources: [newsroomObjectArn],
      }),
    );
  };
  const grantMediaReadWriteDelete = (lambda: LambdaFunction) => {
    lambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
        resources: [mediaObjectArn],
      }),
    );
  };
  const mediaBucketName = storageBucket.bucketName;
  const withMediaBucketEnv = (resource: { addEnvironment: (key: string, value: string) => void }) => {
    resource.addEnvironment("PAPYRUS_MEDIA_BUCKET_NAME", mediaBucketName);
    resource.addEnvironment("papyrusMedia_BUCKET_NAME", mediaBucketName);
  };
  // content-actions, the function nearest Lambda's 4 KB environment cap, holds the storage bucket's name once: its Python reads PAPYRUS_MEDIA_BUCKET_NAME, and the
  // search document lives in the same bucket (amplify/functions/search-document/build-on-deploy.ts).
  backend.contentActions.addEnvironment("PAPYRUS_MEDIA_BUCKET_NAME", mediaBucketName);
  for (const resource of [
    backend.assignmentAction,
    backend.categoryAction,
    backend.emailSubmissionProcessor,
    backend.knowledgeQuery,
    backend.modelAttachmentUpload,
    backend.newsroomSummary,
    backend.procedureAction,
    backend.sesInboundReceive,
  ]) {
    withMediaBucketEnv(resource);
  }
  grantCorporaRead(backend.knowledgeQuery.resources.lambda as LambdaFunction);
  grantNewsroomReadWrite(backend.assignmentAction.resources.lambda as LambdaFunction);
  scopeAssignmentDataAccess(
    backend.assignmentAction.resources.lambda as LambdaFunction,
    backend.data.resources.graphqlApi.arn,
  );
  grantNewsroomReadWrite(backend.categoryAction.resources.lambda as LambdaFunction);
  // A run's input, output and error are its stored body, a model payload (PPY-8b131e): the function that starts and reads runs reaches it.
  grantNewsroomReadWrite(backend.procedureAction.resources.lambda as LambdaFunction);
  grantNewsroomReadWrite(backend.newsroomSummary.resources.lambda as LambdaFunction);
  const contentActionsLambda = backend.contentActions.resources.lambda as LambdaFunction;
  grantNewsroomReadWriteDelete(contentActionsLambda);
  // Historical renditions are built from this site's stored originals. The projector can
  // distinguish a missing rendition from an existing object it lacks permission to read.
  contentActionsLambda.addToRolePolicy(new PolicyStatement({ actions: ["s3:GetObject"], resources: [mediaObjectArn] }));
  // The gated write door (agentGatedWrite) reads the live agent policy, `tenants/<tenant>/site/agents/<version>.json`, before it makes an agent run's write. Read only: the policy
  // is changed only through the agent-policy function.
  contentActionsLambda.addToRolePolicy(new PolicyStatement({ actions: ["s3:GetObject"], resources: [`${storageBucket.bucketArn}/tenants/*/site/agents/*`] }));
  contentActionsLambda.addToRolePolicy(new PolicyStatement({
    actions: ["s3:ListBucket"], resources: [storageBucket.bucketArn],
    conditions: { StringLike: { "s3:prefix": ["media/*", "newsroom/spimes/media/*", "newsroom/spimes/snapshots/*"] } },
  }));
  // Missing optional model groups leave no corresponding DynamoDB table.
  wireMcpStoryTables(contentActionsLambda, backend.data.resources.tables);
  // A backend whose editorial records (sections, doctrine, stories) carry a tenant (one copied with --stamp-tenant) is read and written as that tenant:
  // the editorial check refuses a record whose tenant differs from the Lambda's, so without this a story on such a backend cannot be created or edited.
  // Set PAPYRUS_TENANT_ID on the site's build (docs/multi-tenancy.md); a site with no tenant sets nothing and is unchanged.
  const backendTenantId = (process.env.PAPYRUS_TENANT_ID ?? "").trim();
  if (backendTenantId !== "") {
    // editorialChecks too: it compares the site's editorial context (a tenant's publication) with its own tenant and refuses a mismatch,
    // so without the variable every check after a save-version on a tenant site fails with "Editorial context tenant mismatch" (PPY-49303f).
    // tenantClaims: a dedicated stack's fixed tenant is the one its session claims name (PPY-0bb0fd).
    for (const tenantLambda of [contentActionsLambda, backend.categoryAction.resources.lambda, backend.assignmentAction.resources.lambda, backend.newsroomSummary.resources.lambda, backend.editorialChecks.resources.lambda, backend.tenantClaims.resources.lambda, backend.agentPolicy.resources.lambda]) {
      (tenantLambda as LambdaFunction).addEnvironment("PAPYRUS_TENANT_ID", backendTenantId);
    }
  }
  // Explicit operator attestation. A backend with no tenant is one publication. A backend that carries a tenant (Machines on Machines) decides
  // References only when it also declares it serves one publication (the declaration Reference intake already uses, docs/multi-tenancy.md):
  // Reference rows carry no tenant authorization, so the declaration is what says the backend's References are the tenant's. Never a shared stack.
  if ((process.env.PAPYRUS_MCP_REFERENCE_SINGLE_TENANT ?? "").trim() === "true") {
    const singlePublication = (process.env.PAPYRUS_SINGLE_PUBLICATION_BACKEND ?? "").trim() === "true";
    if (tenancyMode === "shared") throw new Error("MCP Reference decisions are not available on a shared stack.");
    if (backendTenantId && !singlePublication) throw new Error("MCP Reference decisions on a backend with PAPYRUS_TENANT_ID need PAPYRUS_SINGLE_PUBLICATION_BACKEND=true.");
    const categoryActionLambda = backend.categoryAction.resources.lambda as LambdaFunction;
    categoryActionLambda.addEnvironment("PAPYRUS_MCP_REFERENCE_SINGLE_TENANT", "true");
    if (backendTenantId && singlePublication) categoryActionLambda.addEnvironment("PAPYRUS_SINGLE_PUBLICATION_BACKEND", "true");
    // The decision commits with a guard on the lineage's next version in one transaction (docs/mcp.md#reference-decisions).
    wireMcpReferenceDecisionTable(categoryActionLambda, backend.data.resources.tables);
  }
  // The CLI's own sign-in client, so the curation delegation routes can tell a CLI session from the Newsroom's: a token's client is signed by
  // Cognito, so an agent working in an editor's CLI session can ask for a delegation but cannot approve it. Without a separate CLI client,
  // signed-in sessions cannot ask or relay, while the configured web client can approve an operator's request (docs/story-reporting.md).
  (backend.categoryAction.resources.lambda as LambdaFunction).addEnvironment("CURATION_WEB_CLIENT_ID", backend.auth.resources.userPoolClient.userPoolClientId);
  if (prospectusGoogleOnlyClient && featureFlags.cliOnFederationClient) {
    (backend.categoryAction.resources.lambda as LambdaFunction).addEnvironment("CURATION_CLI_CLIENT_ID", prospectusGoogleOnlyClient.ref);
  }
  // The MCP agent's own client, so a connected agent can decide as the person but never approve a delegation (docs/story-reporting.md).
  if (mcpStaffClient) (backend.categoryAction.resources.lambda as LambdaFunction).addEnvironment("CURATION_MCP_CLIENT_ID", mcpStaffClient.ref);
  // --- stories group (PPY-617c64, PPY-802c06) ---
  // content-actions runs the stories commands (the storyCommand mutation) and tells a CLI or agent session from the Newsroom's the way category-action does, so only
  // a person at the Newsroom can approve a publish. It also records every delete first (audit/ in the media bucket), lists and deletes a Story's payloads, and deletes
  // the Story's rows in one conditional transaction.
  contentActionsLambda.addEnvironment("CURATION_WEB_CLIENT_ID", backend.auth.resources.userPoolClient.userPoolClientId);
  if (prospectusGoogleOnlyClient && featureFlags.cliOnFederationClient) {
    contentActionsLambda.addEnvironment("CURATION_CLI_CLIENT_ID", prospectusGoogleOnlyClient.ref);
  }
  if (mcpStaffClient) contentActionsLambda.addEnvironment("CURATION_MCP_CLIENT_ID", mcpStaffClient.ref);
  contentActionsLambda.addToRolePolicy(new PolicyStatement({ actions: ["s3:PutObject"], resources: [`${storageBucket.bucketArn}/audit/*`] }));
  contentActionsLambda.addToRolePolicy(new PolicyStatement({
    actions: ["s3:ListBucket"], resources: [storageBucket.bucketArn], conditions: { StringLike: { "s3:prefix": ["newsroom/payloads/item/*"] } },
  }));
  const storyActivityTable = createStoryActivityTable(backend.createStack("story-activity"));
  allowStoryActivityAppend(contentActionsLambda, storyActivityTable);
  allowStoryOwnerResolution(contentActionsLambda, storyActivityTable);
  const streamMappings = backend.createStack("story-publications");
  for (const [model, mapping] of [["PublishedItem", "PublishedChanges"], ["SemanticRelation", "StoryRelationChanges"]]) {
    const arn = tableStream(backend, model, FEED_STREAM_VIEW);
    if (!arn) continue;
    if (model === "SemanticRelation") contentActionsLambda.addEnvironment("PAPYRUS_STORY_RELATION_TABLE", backend.data.resources.tables.SemanticRelation.tableName);
    contentActionsLambda.addToRolePolicy(new PolicyStatement({
      actions: ["dynamodb:DescribeStream", "dynamodb:GetRecords", "dynamodb:GetShardIterator", "dynamodb:ListStreams"], resources: [arn],
    }));
    new CfnEventSourceMapping(streamMappings, mapping, {
      eventSourceArn: arn, functionName: contentActionsLambda.functionArn, startingPosition: "LATEST",
      batchSize: 10, bisectBatchOnFunctionError: true, functionResponseTypes: ["ReportBatchItemFailures"],
    });
  }
  storyActivityTable.grant(contentActionsLambda, "dynamodb:GetItem", "dynamodb:Query");
  allowStoryActivityAppend(backend.categoryAction.resources.lambda as LambdaFunction, storyActivityTable);
  const storyItemTable = backend.data.resources.tables.Item;
  if (storyItemTable) {
    const ratingLambda = backend.categoryAction.resources.lambda as LambdaFunction;
    ratingLambda.addEnvironment("PAPYRUS_ITEM_TABLE", storyItemTable.tableName);
    ratingLambda.addToRolePolicy(new PolicyStatement({
      actions: ["dynamodb:UpdateItem", "dynamodb:ConditionCheckItem"], resources: [storyItemTable.tableArn],
      conditions: { "ForAnyValue:StringEquals": { "dynamodb:EnclosingOperation": ["TransactWriteItems"] } },
    }));
    ratingLambda.addToRolePolicy(new PolicyStatement({
      actions: ["dynamodb:GetItem"], resources: [storyActivityTable.tableArn],
      conditions: { "ForAllValues:StringLike": { "dynamodb:LeadingKeys": ['["ratingOperation",*'] } },
    }));
    contentActionsLambda.addToRolePolicy(new PolicyStatement({
      actions: ["dynamodb:DeleteItem"], resources: [storyItemTable.tableArn], conditions: { "ForAnyValue:StringEquals": { "dynamodb:EnclosingOperation": ["TransactWriteItems"] } },
    }));
    contentActionsLambda.addEnvironment("PAPYRUS_ITEM_TABLE_ARN", storyItemTable.tableArn);
    contentActionsLambda.addToRolePolicy(new PolicyStatement({ actions: ["dynamodb:GetResourcePolicy"], resources: [storyItemTable.tableArn] }));
  }
  // --- end stories group ---
  // A backend that carries a tenant but serves one publication says so (exactly "true"), which lets an editor add References
  // (docs/multi-tenancy.md). Only content-actions runs Reference intake with the tenant set; the monitoring-view Lambda never gets the tenant.
  if (backendTenantId !== "" && (process.env.PAPYRUS_SINGLE_PUBLICATION_BACKEND ?? "").trim() === "true") {
    contentActionsLambda.addEnvironment("PAPYRUS_SINGLE_PUBLICATION_BACKEND", "true");
  }
  if ((activeBrand?.corpusKey ?? "").trim() !== "") {
    // A deploy creates the publication's canonical corpus from the brand when the backend has none.
    contentActionsLambda.addEnvironment("PAPYRUS_PUBLICATION_CORPUS_KEY", (activeBrand?.corpusKey ?? "").trim());
    contentActionsLambda.addEnvironment("PAPYRUS_PUBLICATION_NAME", (activeBrand?.publicationName ?? activeBrand?.corpusKey ?? "").trim());
  }
  // AppSync validates the token; pending intake additionally binds its actor
  // and publication to this deployment's pool and existing API endpoint.
  contentActionsLambda.addEnvironment(
    "PAPYRUS_USER_POOL_ISSUER",
    `https://cognito-idp.${Stack.of(contentActionsLambda).region}.amazonaws.com/${backend.auth.resources.userPool.userPoolId}`,
  );
  connectToSiteApi(contentActionsLambda, backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl);
  wireEmailReferenceIntake(contentActionsLambda, emailMonitorId);
  contentActionsLambda.addToRolePolicy(
    new PolicyStatement({
      actions: ["appsync:GraphQL"],
      resources: ["*"],
    }),
  );
  const rebuildSettings = rebuildTriggerSettings({
    reader: site.reader,
    stagingBuildEnabled: site.stagingBuild?.enabled === true,
    cmsAppId: amplifyAppId,
    region: Stack.of(contentActionsLambda).region,
    account: Stack.of(contentActionsLambda).account,
  });
  for (const [name, value] of Object.entries(rebuildSettings.environment)) {
    contentActionsLambda.addEnvironment(name, value);
  }
  if (rebuildSettings.resources.length > 0) {
    contentActionsLambda.addToRolePolicy(
      new PolicyStatement({ actions: rebuildSettings.actions, resources: rebuildSettings.resources }),
    );
  }
  let s3ProjectionPublication: S3ProjectionPublication | undefined;
  if (publication !== undefined) {
    s3ProjectionPublication = addS3ProjectionPublication(backend.createStack("s3-projection"), publication, {
      mediaBucket: storageBucket,
      renditions: renditionsPlan,
    }, { sharedEdgeOrigin: readSiteProductionUrl(publication.staticDir), signInOrigins: signInOrigins(siteAuthRedirectUrls(authConfig)) });
    (contentActionsLambda.node.defaultChild as CfnFunction).memorySize = publicationPlan.contentActionsMemorySize;
    if (publication.reprojectOnDeploy === true) {
      (contentActionsLambda.node.defaultChild as CfnFunction).timeout = REPROJECT_ON_DEPLOY_TIMEOUT_SECONDS;
      // The bootstrap stage leaves out the knowledge models the render reads, so the first deploy of a new site
      // skips the post-deploy render; the second deploy (variable removed) renders as usual.
      if (!isBootstrapStage(process.env)) {
        // Runs again only when something the render reads changed (render-fingerprint.ts): a deploy that changes none of it leaves the resource's properties as they were.
        const fingerprint = renderFingerprint({
          code: contentActionsCodeFingerprint(contentActionsRequirements),
          siteFiles: publicationPlan.siteFiles,
          publication,
          plugins: plugins.map(({ plugin, config }) => ({ name: plugin.manifest.name, settings: plugin.publicSettings(config) })),
          sharedTier: sharedTier !== undefined,
          environment: process.env,
        });
        contentActionsLambda.addEnvironment("PAPYRUS_RENDER_VERSION", fingerprint);
        addReprojectOnDeploy(backend.createStack("reproject-on-deploy"), contentActionsLambda, reprojectDeployToken(process.env, fingerprint), { after: [s3ProjectionPublication.redirectFunction] });
      }
    }
  }
  if (s3ProjectionPublication !== undefined) {
    addProjectionRetries(contentActionsLambda, s3ProjectionPublication.deadLetterQueue);
    addProjectionLeaseAccess(contentActionsLambda);
    // Production breaks and somebody is told (PPY-2d24fe): no actions; the operator listener hears every alarm in the account. A dedicated site only:
    // the shared tier names its own alarms with its stack prefix (shared-stack/alarms.ts, which already watches its projection dead-letter queue), and its
    // publish jobs are kept per tenant, which a check for no tenant cannot read.
    if (!sharedTier) {
      const freshnessSiteId = siteBackendIdentity.brandId;
      addProjectionDeadLetterGrowthAlarm(Stack.of(s3ProjectionPublication.deadLetterQueue), s3ProjectionPublication.deadLetterQueue, freshnessSiteId);
      addPublishedPagesFreshness(backend.createStack("site-freshness"), contentActionsLambda, freshnessSiteId);
    }
    if (publication?.timeZone !== undefined) {
      addScheduledPublishing(contentActionsLambda, { siteId: sanitizeAwsName(siteBackendIdentity.brandId, MAXIMUM_SITE_ID_LENGTH), timeZone: publication.timeZone });
    }
    // Rating a Story asks content-actions (one asynchronous call) to re-render the listings whose order the rating changed.
    const categoryActionLambda = backend.categoryAction.resources.lambda as LambdaFunction;
    contentActionsLambda.grantInvoke(categoryActionLambda);
    categoryActionLambda.addEnvironment("PAPYRUS_CONTENT_ACTIONS_FUNCTION", contentActionsLambda.functionName);
  }
  const publicationWiring = contentActionsPublicationWiring(s3ProjectionPublication);
  for (const [name, value] of Object.entries(publicationWiring.environment)) {
    contentActionsLambda.addEnvironment(name, value);
  }
  for (const statement of publicationWiring.policyStatements) {
    contentActionsLambda.addToRolePolicy(statement);
  }
  if ((site.revalidateBaseUrl ?? "").trim() !== "") {
    backend.contentActions.addEnvironment("PAPYRUS_REVALIDATE_BASE_URL", (site.revalidateBaseUrl ?? "").trim());
    const revalidateSecretParameter = (process.env.PAPYRUS_REVALIDATE_SECRET_PARAMETER ?? "").trim();
    if (!revalidateSecretParameter.startsWith("/")) {
      throw new Error(
        "revalidateBaseUrl is set but PAPYRUS_REVALIDATE_SECRET_PARAMETER is not (an SSM parameter name starting with /). The app-shell template sets it on the production branch for Pretext sites; see docs/site-hosting.md.",
      );
    }
    backend.contentActions.addEnvironment("PAPYRUS_REVALIDATE_SECRET_PARAMETER", revalidateSecretParameter);
    const revalidateStack = Stack.of(contentActionsLambda);
    contentActionsLambda.addToRolePolicy(
      new PolicyStatement(
        revalidateSecretReadStatement({
          partition: revalidateStack.partition,
          region: revalidateStack.region,
          account: revalidateStack.account,
          parameterName: revalidateSecretParameter,
        }),
      ),
    );
    const distributionProblems = validateRevalidateDistributionIds(site.revalidateDistributionIds, site.revalidateBaseUrl);
    if (distributionProblems.length > 0) throw new Error(`Invalid backend config: ${distributionProblems.join("; ")}`);
    const distributionIds = site.revalidateDistributionIds ?? [];
    if (distributionIds.length > 0) {
      for (const [name, value] of Object.entries(revalidateDistributionEnvironment(distributionIds))) {
        backend.contentActions.addEnvironment(name, value);
      }
      contentActionsLambda.addToRolePolicy(
        new PolicyStatement(
          revalidateInvalidationStatement({ partition: revalidateStack.partition, account: revalidateStack.account, distributionIds }),
        ),
      );
      for (const id of distributionIds) {
        addInvalidationPathAlarm(revalidateStack, `ReaderEdgeInvalidationPaths${id}`, id);
      }
    }
  } else if (site.revalidateDistributionIds !== undefined) {
    throw new Error("Invalid backend config: revalidateDistributionIds requires revalidateBaseUrl");
  }
  grantNewsroomReadWriteDelete(backend.modelAttachmentUpload.resources.lambda as LambdaFunction);
  grantMediaReadWriteDelete(backend.modelAttachmentUpload.resources.lambda as LambdaFunction);
  if (backend.sesInboundReceive) {
    grantNewsroomReadWrite(backend.sesInboundReceive.resources.lambda as LambdaFunction);
  }

  if (inbound) {
    if (!backend.sesInboundReceive || !backend.emailSubmissionProcessor) {
      throw new Error("Inbound email is enabled but sesInboundReceive/emailSubmissionProcessor were not registered.");
    }
    const inboundReceive = backend.sesInboundReceive;
    const inboundProcessor = backend.emailSubmissionProcessor;
    const receiveLambda = inboundReceive.resources.lambda as LambdaFunction;
    const processorLambda = inboundProcessor.resources.lambda as LambdaFunction;
    const graphqlEndpoint = backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl;
    const inboundEmailDomain = inbound.domain;
    const inboundEmailCorpusKey = inbound.corpusKey;
    const inboundRecipients = inboundEmailLocalParts.map((localPart) => `${localPart}@${inboundEmailDomain}`);

    inboundReceive.addEnvironment(
      "PAPYRUS_EMAIL_SUBMISSION_PROCESSOR_FUNCTION_NAME",
      processorLambda.functionName,
    );
    inboundReceive.addEnvironment("PAPYRUS_INBOUND_EMAIL_DOMAIN", inboundEmailDomain);
    inboundReceive.addEnvironment("PAPYRUS_INBOUND_EMAIL_LOCAL_PARTS", inboundEmailLocalParts.join(","));
    inboundReceive.addEnvironment("PAPYRUS_INBOUND_EMAIL_CORPUS_KEY", inboundEmailCorpusKey);
    connectToSiteApi(inboundReceive, graphqlEndpoint);

    inboundProcessor.addEnvironment("PAPYRUS_INBOUND_EMAIL_CORPUS_KEY", inboundEmailCorpusKey);
    inboundProcessor.addEnvironment("PAPYRUS_INBOUND_EMAIL_DOMAIN", inboundEmailDomain);
    inboundProcessor.addEnvironment("PAPYRUS_INBOUND_FEEDBACK_EMAIL_ENABLED", "true");
    inboundProcessor.addEnvironment(
      "PAPYRUS_INBOUND_FEEDBACK_FROM_EMAIL",
      `Papyrus Submissions <submissions@${inboundEmailDomain}>`,
    );
    inboundProcessor.addEnvironment("PAPYRUS_PUBLIC_SITE_BASE_URL", inbound.publicSiteBaseUrl);
    connectToSiteApi(inboundProcessor, graphqlEndpoint);

    receiveLambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["lambda:InvokeFunction"],
        resources: [processorLambda.functionArn],
      }),
    );
    receiveLambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["s3:GetObject", "s3:ListBucket"],
        resources: [
          storageBucket.bucketArn,
          `${storageBucket.bucketArn}/inbound-email/*`,
        ],
      }),
    );
    processorLambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["s3:ListBucket"],
        resources: [storageBucket.bucketArn],
      }),
    );
    processorLambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
        resources: [
          `${storageBucket.bucketArn}/inbound-email/*`,
          `${storageBucket.bucketArn}/inbound-email-archived/*`,
        ],
      }),
    );
    processorLambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["s3:GetObject", "s3:PutObject"],
        resources: [corporaObjectArn],
      }),
    );
    receiveLambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["appsync:GraphQL"],
        resources: ["*"],
      }),
    );
    processorLambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["appsync:GraphQL"],
        resources: ["*"],
      }),
    );
    processorLambda.addToRolePolicy(
      new PolicyStatement({
        actions: ["ses:SendEmail", "ses:SendRawEmail"],
        resources: ["*"],
      }),
    );

    const inboundEventStack = Stack.of(receiveLambda);

    // SES allows one active receipt rule set per account and region, so a non-legacy site
    // creates its own brand-named rule set and never activates it here.
    if (inboundSesPlan.createReceiptRules) {
      addInboundEmailSesIntake(storageStack, {
        storageBucket,
        recipients: inboundRecipients,
        ruleSetName: deriveReceiptRuleSetName(siteBackendIdentity, inboundEmailDomain),
        existingRuleSetName: site.inboundEmailSes?.existingReceiptRuleSetName,
        ruleName: deriveReceiptRuleName(siteBackendIdentity),
        activateRuleSet: inboundSesPlan.activateReceiptRuleSet,
        domainIdentity: inbound.dnsZone
          ? {
              domain: inboundEmailDomain,
              hostedZoneId: inbound.dnsZone.id,
              hostedZoneName: inbound.dnsZone.name,
              recordName: inboundDnsRecordName(inboundEmailDomain, inbound.dnsZone.name),
            }
          : undefined,
      });
    }

    new InboundEmailStack(inboundEventStack, "InboundEmail", {
      storageBucket,
      receiveFunctionArn: receiveLambda.functionArn,
    });
  }

  const knowledgeVectorsStack = backend.createStack("knowledge-vectors");
  const knowledgeVectorBucket = new CfnVectorBucket(knowledgeVectorsStack, "PapyrusKnowledgeVectorBucket", {
    encryptionConfiguration: {
      sseType: "AES256",
    },
  });
  const knowledgeVectorIndex = new CfnIndex(knowledgeVectorsStack, "PapyrusKnowledgeVectorIndex", {
    dataType: "float32",
    dimension: knowledgeVectorDimension,
    distanceMetric: "cosine",
    indexName: knowledgeVectorIndexName,
    metadataConfiguration: {
      nonFilterableMetadataKeys: ["text", "summary", "sourceUri", "title"],
    },
    vectorBucketArn: knowledgeVectorBucket.attrVectorBucketArn,
  });
  knowledgeVectorIndex.node.addDependency(knowledgeVectorBucket);
  const knowledgeVectorBucketPolicy = new CfnVectorBucketPolicy(knowledgeVectorsStack, "PapyrusKnowledgeVectorBucketPolicy", {
    vectorBucketArn: knowledgeVectorBucket.attrVectorBucketArn,
    policy: {
      Version: "2012-10-17",
      Statement: [
        {
          Sid: "AllowSameAccountPapyrusKnowledgeVectorAccess",
          Effect: "Allow",
          Principal: {
            AWS: `arn:aws:iam::${knowledgeVectorsStack.account}:root`,
          },
          Action: [
            "s3vectors:GetIndex",
            "s3vectors:GetVectors",
            "s3vectors:ListVectors",
            "s3vectors:PutVectors",
            "s3vectors:QueryVectors",
            "s3vectors:DeleteVectors",
          ],
          Resource: [
            knowledgeVectorBucket.attrVectorBucketArn,
            knowledgeVectorIndex.attrIndexArn,
          ],
        },
      ],
    },
  });
  knowledgeVectorBucketPolicy.node.addDependency(knowledgeVectorIndex);

  const knowledgeQueryLambda = backend.knowledgeQuery.resources.lambda as LambdaFunction;
  backend.knowledgeQuery.addEnvironment("OPENAI_API_KEY", secret("OPENAI_API_KEY"));
  knowledgeQueryLambda.addEnvironment("PAPYRUS_STORAGE_BUCKET_NAME", storageBucket.bucketName);
  connectToSiteApi(knowledgeQueryLambda, backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl);
  knowledgeQueryLambda.addEnvironment("PAPYRUS_S3_VECTOR_INDEX_ARN", knowledgeVectorIndex.attrIndexArn);
  knowledgeQueryLambda.addEnvironment("PAPYRUS_S3_VECTOR_INDEX_NAME", knowledgeVectorIndexName);
  knowledgeQueryLambda.addEnvironment("PAPYRUS_EMBEDDING_MODEL", knowledgeEmbeddingModel);
  knowledgeQueryLambda.addEnvironment("PAPYRUS_EMBEDDING_DIMENSIONS", String(knowledgeVectorDimension));
  knowledgeQueryLambda.addToRolePolicy(
    new PolicyStatement({
      actions: [
        "s3vectors:GetIndex",
        "s3vectors:GetVectors",
        "s3vectors:ListVectors",
        "s3vectors:QueryVectors",
      ],
      resources: [knowledgeVectorIndex.attrIndexArn],
    }),
  );
  // The References search reads a word table kept current by a stream consumer on the Reference table (docs/reference-search.md#word-index).
  const referenceWordIndex = wireReferenceWordIndex(backend, knowledgeQueryLambda);

  // `papyrus topics model --dry-run` (PPY-5e07e7) reads the metadata of Reference summary vectors by key, in batches, from the tools function: the index and GetVectors on it, no data and no query.
  const imageKeyParameter = `/amplify/shared/${amplifyAppId || "papyrus"}/OPENAI_API_KEY`;
  // A save of a Story with an embedded X post translates the post (`tweet_translation.py`), so every function that saves a Story reads the site's model key from the one shared parameter.
  contentActionsLambda.addEnvironment("PAPYRUS_OPENAI_KEY_PARAMETER", imageKeyParameter);
  contentActionsLambda.addToRolePolicy(new PolicyStatement({
    actions: ["ssm:GetParameter"],
    resources: [`arn:aws:ssm:${knowledgeVectorsStack.region}:${knowledgeVectorsStack.account}:parameter${imageKeyParameter}`],
  }));
  if (mcpTools) {
    mcpTools.fn.addEnvironment("PAPYRUS_S3_VECTOR_INDEX_ARN", knowledgeVectorIndex.attrIndexArn);
    mcpTools.fn.addToRolePolicy(new PolicyStatement({ actions: ["s3vectors:GetVectors"], resources: [knowledgeVectorIndex.attrIndexArn] }));
    // `papyrus stories coverage` embeds a free-text lead with the model the summary vectors use, so the tools function reads the site's OpenAI key itself (PPY-1ef7bb):
    // the one shared parameter, named in the environment; the same one the knowledge-query function is granted. Nothing else of the key's path is granted.
    const coverageKeyParameter = imageKeyParameter;
    mcpTools.fn.addEnvironment("PAPYRUS_OPENAI_KEY_PARAMETER", coverageKeyParameter);
    mcpTools.fn.addEnvironment("PAPYRUS_EMBEDDING_MODEL", knowledgeEmbeddingModel);
    mcpTools.fn.addToRolePolicy(new PolicyStatement({
      actions: ["ssm:GetParameter"],
      resources: [`arn:aws:ssm:${knowledgeVectorsStack.region}:${knowledgeVectorsStack.account}:parameter${coverageKeyParameter}`],
    }));
  }
  // suggestReferenceLinks runs in content-actions and reads the Reference's stored summary vector, so it needs the index and no OpenAI key.
  contentActionsLambda.addEnvironment("PAPYRUS_S3_VECTOR_INDEX_ARN", knowledgeVectorIndex.attrIndexArn);
  contentActionsLambda.addToRolePolicy(
    new PolicyStatement({
      actions: ["s3vectors:GetVectors", "s3vectors:QueryVectors"],
      resources: [knowledgeVectorIndex.attrIndexArn],
    }),
  );
  knowledgeQueryLambda.addToRolePolicy(
    new PolicyStatement({
      actions: ["ssm:GetParameter"],
      resources: [
        `arn:aws:ssm:${knowledgeVectorsStack.region}:${knowledgeVectorsStack.account}:parameter/amplify/papyrus/*/OPENAI_API_KEY`,
        `arn:aws:ssm:${knowledgeVectorsStack.region}:${knowledgeVectorsStack.account}:parameter/amplify/shared/papyrus/OPENAI_API_KEY`,
        // Pipeline-deployed apps store secrets under amplify/<appId>/... rather
        // than the sandbox's amplify/papyrus/... path. Grant the app's own
        // secret path so a second CMS app (e.g. pilobol-us) can read its key.
        ...(amplifyAppId
          ? [
              `arn:aws:ssm:${knowledgeVectorsStack.region}:${knowledgeVectorsStack.account}:parameter/amplify/${amplifyAppId}/*/OPENAI_API_KEY`,
              `arn:aws:ssm:${knowledgeVectorsStack.region}:${knowledgeVectorsStack.account}:parameter/amplify/shared/${amplifyAppId}/OPENAI_API_KEY`,
            ]
          : []),
      ],
    }),
  );

  const publicFormsEndpoint = wirePublicForms(backend, {
    allowedOrigins: derivePublicFormOrigins({
      explicit: site.publicForms?.allowedOrigins,
      hosts: [activeBrand?.readerDeployment?.domain, ...(publication?.distribution?.aliases ?? [])],
      urls: [site.revalidateBaseUrl, ...siteAuthRedirectUrls(authConfig)],
    }),
    honeypotFields: site.publicForms?.honeypotFields,
  });

  backend.addOutput({
    custom: {
      publicForms: { endpoint: publicFormsEndpoint },
      ...(featureFlags.agents && tenancyMode !== "shared" ? { [AGENT_RUNTIME_OUTPUT]: agentRuntimeOutput(siteBackendIdentity.brandId, site.agents?.openAiKeyParameter, { openai: imageKeyParameter }) } : {}),
      ...(mcpOAuth ? { mcpOAuth: { ...mcpOAuth, ...(mcpStaffProvider && mcpStaffClient ? { staff: { clientId: mcpStaffProvider.clientId, redirectUri: mcpStaffProvider.redirectUri, authorizeEndpoint: cognitoAuthorizeEndpoint(backend.auth.stack) } } : {}) } } : {}),
      // The draft preview loads the site's stylesheets, fonts and pictures from the site's public origin, and pictures not yet public from the storage bucket's preview addresses.
      ...(mcpTools ? { mcpTools: mcpToolsOutput(mcpTools, process.env, storageUploadOrigin(storageBucket.bucketName, Stack.of(storageBucket).region, Stack.of(storageBucket).urlSuffix), [...(s3ProjectionPublication?.environment.PAPYRUS_SITE_PUBLIC_URL ? [s3ProjectionPublication.environment.PAPYRUS_SITE_PUBLIC_URL] : []), storageUploadOrigin(storageBucket.bucketName, Stack.of(storageBucket).region, Stack.of(storageBucket).urlSuffix)]) } : {}),
      // Lets the operator CLI re-project on publish without PAPYRUS_PUBLICATION_KIND / PAPYRUS_CONTENT_ACTIONS_FUNCTION (PPY-0c0b75).
      publication:
        s3ProjectionPublication !== undefined
          ? { kind: "s3-projection", contentActionsFunction: contentActionsLambda.functionName }
          : null,
      // Only a site that turned remote CLI login on gets this key; `papyrus-cli.json` then publishes the broker.
      ...(cliRemoteLogin
        ? { cliLogin: { brokerEndpoint: cliRemoteLogin.brokerEndpoint, remoteCallbackUri: cliRemoteLogin.remoteCallbackUri, pagesFunctionArn: cliRemoteLogin.pagesFunctionArn, ...(cliEnrollmentPlan && cliRemoteLogin.throttleTableName ? { enrollment: true, throttleTable: cliRemoteLogin.throttleTableName } : {}) } }
        : {}),
      ...(featureFlags.cliOnFederationClient ? { cliOnFederationClient: true } : {}),
      prospectusSignIn: prospectusGoogleOnlyClient
        ? { clientId: prospectusGoogleOnlyClient.ref, callbackPath: PROSPECTUS_SIGN_IN_CALLBACK_PATH }
        : null,
      inboundEmail: inbound
        ? {
            domain: inbound.domain,
            localParts: inboundEmailLocalParts,
            addresses: inboundEmailLocalParts.map((localPart) => `${localPart}@${inbound.domain}`),
            corpusKey: inbound.corpusKey,
          }
        : null,
      referenceWordIndex: { tableName: referenceWordIndex.tableName },
      knowledgeQuery: {
        s3VectorBucketArn: knowledgeVectorBucket.attrVectorBucketArn,
        s3VectorIndexArn: knowledgeVectorIndex.attrIndexArn,
        s3VectorIndexName: knowledgeVectorIndexName,
        embeddingModel: knowledgeEmbeddingModel,
        embeddingDimensions: knowledgeVectorDimension,
      },
      storageBackups: storageBackupPlan && storageBackupVault
        ? {
            backupPlanId: storageBackupPlan.backupPlanId,
            backupVaultArn: storageBackupVault.backupVaultArn,
            backupVaultName: storageBackupVault.backupVaultName,
            protectedBucketArn: storageBucket.bucketArn,
            protectedBucketName: storageBucket.bucketName,
          }
        : null,
      slack: enableSlackAgent && slackEventsUrl
        ? {
            eventsUrl: slackEventsUrl,
          }
        : null,
    },
  });
  wireEditorialChecks(backend);
  // The functions that call models report their tokens to the site's Prospectus usage queue.
  if (costAttribution && !sharedTier) {
    const editorialChecksLambda = backend.editorialChecks.resources.lambda as LambdaFunction;
    wireSiteUsageSender(editorialChecksLambda, costAttribution);
    wireSiteUsageSender(knowledgeQueryLambda, costAttribution);
    // Every resource in every backend stack carries the anthus: cost tags (Prospectus reads cost by them), in waves that
    // each fit one CloudFormation operation; the usage senders' stacks change in the first pass, so they go first.
    applySiteBackendCostTags(backend.stack, costAttribution, [Stack.of(editorialChecksLambda), Stack.of(knowledgeQueryLambda)]);
  }
  // The shared stack reports usage per tenant through Prospectus later (kanbus-f45f7f); until then its resources are only tagged.
  if (costAttribution && sharedTier) applySiteBackendCostTags(backend.stack, costAttribution);
  wireMonitoringView(backend, emailMonitorId);
  wireAutomationView(backend, siteBackendIdentity.brandId, publication?.timeZone, tenancyMode !== "shared" ? { tenantId: backendTenantId } : undefined);
  // Translate on publish (languages.auto): a stream consumer on the LocalizationRequest records. A shared stack's rows carry a tenant it does not act for.
  if (tenancyMode !== "shared") wireLocalizationDispatch(backend, contentActionsLambda, siteBackendIdentity.brandId);
  // The names of concepts in each language: a stream consumer on the SemanticNode records writes every concept's primary-language label rows.
  if (tenancyMode !== "shared") wireEntityLabelSync(backend);
  // A pending Reference someone links to a Story, a concept or another Reference is accepted: a stream consumer on the SemanticRelation records.
  if (tenancyMode !== "shared") wireLinkedReferenceAcceptance(backend);
  wireImageService(backend, tenancyMode !== "shared" ? { brandId: siteBackendIdentity.brandId, tenantId: backendTenantId } : undefined,
    { openAiKeyParameter: site.agents?.openAiKeyParameter, siteOrigin: (process.env.PAPYRUS_SITE_ORIGIN ?? "").trim() || undefined },
    // Apply saves the Story's next version with its pictures' rows in one conditional transaction, as the stories commands do, and tells the command line, the hosted tools and the
    // newsroom apart by the sign-in client the token names. The bucket name is already on this function (wire.ts), so it is not set again here.
    (imageLambda) => {
      wireMcpStoryTables(imageLambda, backend.data.resources.tables);
      allowStoryActivityAppend(imageLambda, storyActivityTable);
      imageLambda.addEnvironment("CURATION_WEB_CLIENT_ID", backend.auth.resources.userPoolClient.userPoolClientId);
      if (prospectusGoogleOnlyClient && featureFlags.cliOnFederationClient) imageLambda.addEnvironment("CURATION_CLI_CLIENT_ID", prospectusGoogleOnlyClient.ref);
      if (mcpStaffClient) imageLambda.addEnvironment("CURATION_MCP_CLIENT_ID", mcpStaffClient.ref);
    });
  wireProposalActions(backend);
  // The two server doors, with the rights amplify/staff-operations/grants lists and nothing else. A shared stack's doors are left without any and answer that they are not available.
  if (serverDoorsIncluded && tenancyMode !== "shared") {
    wireStaffOperations(backend, {
      brandId: siteBackendIdentity.brandId, tenantId: backendTenantId, bucketName: storageBucket.bucketName, bucketArn: storageBucket.bucketArn,
      monitoringTableName: (process.env.PAPYRUS_MONITORING_TABLE_NAME ?? "").trim(),
      knowledgeRunLedger: resolveKnowledgeRunLedger(),
      hasAgents: featureFlags.agents,
    });
  }
  // Announcements are off until the owner turns them on; the parameters and the lease are per site (the brand id names the site).
  wireAnnouncements(backend, siteBackendIdentity.brandId, tenancyMode !== "shared" && Boolean(backendTenantId));
  // Every always-on agent resource is in the one `agents` stack, which the first deploy of a new site leaves out (amplify/agents/stack.ts).
  // The Item change feed (slice B2) reads the Item table's stream, so the stream is switched on with the stack that reads it, never in the first deploy. A dedicated site
  // with a tenant id only: a shared stack's rows carry tenants it does not act for, and the listener index is one site's document.
  const bootstrapStage = isBootstrapStage(process.env);
  const agentsEnabled = featureFlags.agents;
  if (agentsEnabled && !site.agents?.openAiKeyParameter) {
    console.warn("WARNING: agents are on and agents.openAiKeyParameter is not set in the site's backend configuration, so the wakes the feeds send carry no model key, and an agent that calls the OpenAI model (copy-edit, finish, a site's own agents) will fail with an invalid key. Set it to the name of the SSM parameter that holds the site's model key.");
  }
  // `papyrus images generate` over the connector (PPY-8ea845): the tools function records the round and puts one wake on the site's wake queue; the runner makes the pictures with the key it reads itself.
  // The function gets permission to send to its own site's queue and the NAME of each provider's key parameter, never a key. A site with agents off or on a shared stack has no queue, so it is not offered.
  if (mcpTools && agentsEnabled && tenancyMode !== "shared") wireImageRounds(mcpTools.fn, siteBackendIdentity.brandId, { openai: imageKeyParameter });
  if (mcpTools && agentsEnabled && tenancyMode !== "shared") allowProcedureChecking(mcpTools.fn);
  const { feedsRun, itemStream: itemStreamWanted } = itemStreamPlan({ agentsEnabled, tenancyMode, tenantId: backendTenantId, bootstrapStage });
  const itemStreamArn = itemStreamWanted ? enableItemStream(backend) : undefined;
  // The change feeds of the other tables (slice B3) follow the same rule, and no table gets a third stream reader: the readers that exist on each stream are counted
  // here (amplify/agents/stream-readers.ts), a table with fewer than two gets a feed of its own, and one with two gets the feed behind a reader that stays on the stream.
  const homePagePlugin = plugins.find(({ plugin }) => plugin.manifest.name === "home-page");
  const streamReaders: StreamReaderId[] = [
    "reference-word-index",
    ...(homePagePlugin ? (["home-page-references"] as const) : []),
    ...(homePagePlugin && (homePagePlugin.config as { threads?: boolean }).threads ? (["home-page-threads"] as const) : []),
    ...(enableConsoleResponder ? (["console-responder"] as const) : []),
    ...(enableSlackAgent ? (["slack-delivery"] as const) : []),
    ...(tenancyMode !== "shared" && backend.data.resources.tables.LocalizationRequest ? (["localization-dispatch"] as const) : []),
  ];
  const feedStreams = feedsRun ? enableFeedStreams(backend) : undefined;
  const feedPlacements = planFeeds(streamReaders);
  // A shared backend has no dedicated site's agent feeds. Each source record runs under its own verified tenant.
  const sharedMessage = feedPlacements.Message;
  if (!feedsRun && !bootstrapStage) {
    const privateStreams: string[] = [];
    for (const model of ["Item", "Message", "ReviewRequest", ...STORY_SOURCE_TABLES]) {
      const arn = tableStream(backend, model, FEED_STREAM_VIEW);
      const sourceTable = backend.data.resources.tables[model as keyof typeof backend.data.resources.tables];
      if (!arn || !sourceTable) continue;
      privateStreams.push(model);
      if (model === "Message" && sharedMessage.mode === "behind") {
        const carrier = sharedMessage.reader === "slack-delivery"
          ? backend.slackDelivery.resources.lambda : (backend as any).homePageTrigger.resources.lambda;
        carrier.addEnvironment("PAPYRUS_CHANGE_FEED_FUNCTION", contentActionsLambda.functionName);
        carrier.addEnvironment("PAPYRUS_CHANGE_FEED_RELAY_STREAMS", Stack.of(carrier).toJsonString([arn]));
        contentActionsLambda.grantInvoke(carrier);
        continue;
      }
      contentActionsLambda.addToRolePolicy(new PolicyStatement({
        actions: ["dynamodb:DescribeStream", "dynamodb:GetRecords", "dynamodb:GetShardIterator", "dynamodb:ListStreams"], resources: [arn],
      }));
      new CfnEventSourceMapping(streamMappings, `${model}StoryActivity`, {
        eventSourceArn: arn, functionName: contentActionsLambda.functionArn, startingPosition: "LATEST",
        batchSize: 25, bisectBatchOnFunctionError: true, functionResponseTypes: ["ReportBatchItemFailures"],
      });
    }
    // Model names, not table names: the handler reads a record's table from its stream ARN, and the full names (a JSON list) pushed the environment past Lambda's 4 KB.
    contentActionsLambda.addEnvironment("PAPYRUS_PRIVATE_SOURCE_MODELS", privateStreams.join(","));
  }
  addAgentsStack(
    (name) => backend.createStack(name),
    // A site with agents off has no piece, so no agents stack (features.agents, amplify/site-backend-names.ts).
    !agentsEnabled ? [] : agentPieces(siteBackendIdentity.brandId, {
      itemChangeFeed:
        !feedsRun || itemStreamArn === undefined
          ? undefined
          : {
              streamArn: itemStreamArn,
              storyActivityTable,
              graphqlUrl: backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl as string,
              apiId: backend.data.resources.graphqlApi.apiId as string,
              tenantId: backendTenantId,
              bucketName: storageBucket.bucketName,
              bucketArn: storageBucket.bucketArn,
              openAiKeyParameter: site.agents?.openAiKeyParameter,
              siteUrls: readSiteUrls(publication?.staticDir),
              draftPreviewFunction: readDraftPreviews(publication?.staticDir) ? { name: contentActionsLambda.functionName, arn: contentActionsLambda.functionArn } : undefined,
            },
      changeFeeds:
        feedStreams === undefined
          ? undefined
          : {
              streams: feedStreams,
              storySources: {
                table: storyActivityTable,
                streams: Object.fromEntries(STORY_SOURCE_TABLES.flatMap((table) => {
                  const stream = tableStream(backend, table, FEED_STREAM_VIEW);
                  return stream === undefined ? [] : [[table, stream]];
                })),
              },
              placements: feedPlacements,
              graphqlUrl: backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl as string,
              apiId: backend.data.resources.graphqlApi.apiId as string,
              tenantId: backendTenantId,
              bucketName: storageBucket.bucketName,
              bucketArn: storageBucket.bucketArn,
              openAiKeyParameter: site.agents?.openAiKeyParameter,
              siteUrls: readSiteUrls(publication?.staticDir),
            },
      // The unknown-run check and the budget alarm read this one site's own runs and metric; a shared stack acts for no one tenant, so it has neither (`feedsRun`).
      health: !feedsRun
        ? undefined
        : { graphqlUrl: backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl as string, apiId: backend.data.resources.graphqlApi.apiId as string },
    }),
    bootstrapStage,
  );
  // --- Ranked discovery (PPY-388a28): the search document ---
  // `stories list/search` and `references list/search` read per-site derived objects under `search/v1/` in the storage bucket. A stream consumer keeps them current from the
  // Item stream (a second reader there, with the Item change feed) and from the Reference stream (through the word index's consumer: no new reader). The tools function reads
  // them. Every site gets it, whatever its tenancy, agents flag and tenant id (PPY-27f8fb); the first deploy leaves it out and a site without it answers "not built yet".
  // A shared stack keeps one document per tenant (PPY-a1861c): the consumer routes each record by its own tenant, and the tools function reads the caller's tenant's.
  if (itemStreamArn !== undefined) {
    const sharedSearch = tenancyMode === "shared";
    const referenceStreamArn = tableStream(backend, "Reference", FEED_STREAM_VIEW);
    const searchDocument = wireSearchDocument(backend, {
      brandId: siteBackendIdentity.brandId,
      tenantId: sharedSearch ? "" : backendTenantId,
      bucketName: storageBucket.bucketName,
      bucketArn: storageBucket.bucketArn,
      itemStreamArn,
      apiId: backend.data.resources.graphqlApi.apiId as string,
      graphqlUrl: backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl as string,
    });
    // A deploy never leaves the document unbuilt: the post-deploy step builds it in the background when its marker is missing (search_document/ensure.py). A shared
    // stack has no such step: its stream is wired before it holds any tenant's rows, so each tenant's document is built by the stream from its first row (stream.py
    // `_mark_built`), and content-actions gains no setting there.
    if (!sharedSearch) {
      allowSearchDocumentBuild(contentActionsLambda, storageBucket);
      addSearchDocumentOnDeploy(backend.createStack("search-document-build"), contentActionsLambda);
    }
    if (referenceStreamArn !== undefined) {
      allowSearchDocumentRelay(referenceWordIndex.consumer, sharedSearch ? searchDocument.fn.functionName : searchDocument.functionName, [referenceStreamArn]);
    }
    if (mcpTools) allowSearchDocumentRead(mcpTools.fn, storageBucket, { removeStories: true, tenantDocuments: sharedSearch });
    if (mcpTools) allowStoryLeadsRead(mcpTools.fn, storageBucket);   // `ideas leads list` reads the one file the router writes (PPY-92e946)
    if (mcpTools) allowTopicRunsAccess(mcpTools.fn, storageBucket);   // `topics model | list | show | members` keep runs and analyses under topics/ (PPY-db5dfc)
  }
  // `--since today` on the lists starts the day in the site's own time zone, the one `papyrus today` reads.
  if (mcpTools && publication?.timeZone !== undefined) mcpTools.fn.addEnvironment(PUBLICATION_TIME_ZONE_ENV, publication.timeZone);
  // --- end Ranked discovery ---
  // A signed-in admin reads the agent policy document's versions directly and changes it only through the agent-policy function, which refuses a credential that is not
  // a person's. A dedicated site only: both grants name every tenant's prefix, which a shared stack must not hold.
  if (tenancyMode !== "shared") {
    addAdminAgentPolicyGrant(
      backend.createStack(ADMIN_AGENT_POLICY_GRANT_STACK_NAME),
      backend.auth.resources.groups[ADMIN_AGENT_POLICY_GROUP].role,
      storageBucket.bucketArn,
    );
    wireAgentPolicy(backend, storageBucket.bucketName, storageBucket.bucketArn, siteBackendIdentity.brandId);
    // The deploy asks the agent-policy function (the only writer of the lists) to take a removed field out of the stored lists (list_cadence/store.py `remove_retired_fields`), by a direct
    // invocation: its role alone may make it, and nothing of a signed-in person's reaches this event shape. The name is the one variable this adds to the function nearest the 4 KB cap.
    const agentPolicyLambda = backend.agentPolicy.resources.lambda as LambdaFunction;
    contentActionsLambda.addEnvironment("PAPYRUS_AGENT_POLICY_FUNCTION", agentPolicyLambda.functionName);
    contentActionsLambda.addToRolePolicy(new PolicyStatement({ actions: ["lambda:InvokeFunction"], resources: [agentPolicyLambda.functionArn] }));
    // The learned rules page changes the rules through the image service function's announcements door, which sends each change to the agent-policy function with the identity it was called with
    // (announcements/learned_door.py): the function may invoke that one function and nothing else, and the function still checks the admin group on the identity it is given.
    const imageServiceLambda = backend.imageService.resources.lambda as LambdaFunction;
    imageServiceLambda.addEnvironment("PAPYRUS_AGENT_POLICY_FUNCTION", agentPolicyLambda.functionName);
    imageServiceLambda.addToRolePolicy(new PolicyStatement({ actions: ["lambda:InvokeFunction"], resources: [agentPolicyLambda.functionArn] }));
  }
  wirePlugins(backend, plugins, contentActionsLambda, s3ProjectionPublication !== undefined);
  if (feedStreams !== undefined) {
    // The readers that carry a feed pass their batches to it: they may invoke the one function, and it is named in their settings. No resource is added.
    const carriers: Record<StreamReaderId, LambdaFunction | undefined> = {
      "reference-word-index": referenceWordIndex.consumer,
      "slack-delivery": enableSlackAgent ? (backend.slackDelivery.resources.lambda as LambdaFunction) : undefined,
      "home-page-threads": homePagePlugin ? ((backend as any).homePageTrigger?.resources.lambda as LambdaFunction | undefined) : undefined,
      "home-page-references": undefined,
      "console-responder": undefined,
      "localization-dispatch": undefined,
    };
    const relayed = new Map<LambdaFunction, string[]>();
    for (const table of Object.keys(feedPlacements) as FeedTable[]) {
      const placement = feedPlacements[table];
      const streamArn = feedStreams[table];
      if (placement.mode !== "behind" || streamArn === undefined) continue;
      const carrier = carriers[placement.reader];
      if (carrier === undefined) throw new Error(`The ${table} change feed sits behind ${placement.reader}, which this backend does not have.`);
      relayed.set(carrier, [...(relayed.get(carrier) ?? []), streamArn]);
    }
    for (const [carrier, streamArns] of relayed) allowChangeFeedRelay(carrier, siteBackendIdentity.brandId, streamArns);
  }

  if (tenancyMode === "shared") {
    // The loop at the top reaches the functions Amplify defines. A shared stack also has functions that wires and plugins make with `new Function`
    // (the console chat responder, the reference word index consumer, the public forms handler); each must know it is shared.
    for (const node of backend.stack.node.findAll()) {
      if (!(node instanceof LambdaFunction) || isInfrastructureConstructId(node.node.id)) continue;
      for (const [name, value] of Object.entries(tenancyFunctionEnvironment(tenancyMode))) node.addEnvironment(name, value);
    }
  }
  if (sharedTier && sharedSettings) {
    // Layers 2, 3 and 5 of the shared tier's isolation (the key, the boundary, reserved concurrency, alarms); the foundation stack holds the key and the boundary policy.
    const isolation = applySharedStackIsolation(backend, sharedTier, sharedSettings);
    const alarmsStack = backend.createStack("shared-alarms");
    addSharedStackAlarms(alarmsStack, sharedTier, sharedSettings, {
      functions: isolation.functionTargets,
      appSyncApiId: backend.data.resources.graphqlApi.apiId,
      tableNames: Object.values(backend.data.resources.tables).map((table) => table.tableName),
      projectionDeadLetterQueueName: s3ProjectionPublication?.deadLetterQueue.queueName,
      distributionId: s3ProjectionPublication?.distributionId,
    });
  } else if (options.dedicatedSharedStackDeny !== false) {
    // A dedicated site's roles may not touch the shared tier. Roles of the per-model data stacks are left alone (see addSharedStackDeny).
    const modelNames = new Set(Object.keys(backend.data.resources.tables));
    addSharedStackDeny(backend.stack, (stack) => isModelDataStack(stack, modelNames));
  }

  // A dedicated newsroom in an account with the narrowed CDK execution policy: every role carries that policy's boundary (PPY-61e96f).
  // Off unless PAPYRUS_PERMISSIONS_BOUNDARY_NAME is set (the app shell sets it from site.json `aws.permissionsBoundaryName`).
  const permissionsBoundaryName = resolvePermissionsBoundaryName();
  if (permissionsBoundaryName !== undefined && sharedTier) {
    throw new Error(`${PERMISSIONS_BOUNDARY_ENV} is for a dedicated newsroom; the shared tier already puts its own boundary on every role (amplify/shared-stack/isolation.ts).`);
  }
  applyPermissionsBoundary(backend.stack, permissionsBoundaryName);

  // Lambda refuses an environment over 4 KB only at deploy; fail the synth instead, naming the variables (amplify/lambda-environment-budget.ts).
  addLambdaEnvironmentBudgetCheck(backend.stack);

  return backend;
}
