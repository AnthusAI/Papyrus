import { parseCloudEmail, type CloudEmailConfig } from "./cloud-email-config";


export const BUILD_COMPUTE_TYPES = ["STANDARD", "STANDARD_8GB", "LARGE_16GB", "XLARGE_72GB"] as const;
export type BuildComputeType = (typeof BUILD_COMPUTE_TYPES)[number];
export type CmsRedirect = {
  source: string;
  status: 301 | 302;
};

export type ReaderRedirectStatus = "301" | "302" | "200" | "404" | "404-200";

export type ReaderRedirect = {
  source: string;
  target: string;
  status: ReaderRedirectStatus;
};

export type ReaderCustomHeaderRule = {
  pattern: string;
  headers: Record<string, string>;
};

export const READER_REDIRECT_STATUSES: ReaderRedirectStatus[] = ["301", "302", "200", "404", "404-200"];

/**
 * What the CMS `staging` branch builds to preview drafts of a markus-static site: the site build
 * command and the directory it writes. Without it, and without a `reader` to borrow them from,
 * the staging branch builds the newsroom only.
 */
export type StagingPreviewConfig = {
  buildCommand: string;
  baseDirectory: string;
};

/**
 * Opt-in deploy gate. Absent means today's build spec, unchanged.
 * `actions`: a public repository whose GitHub Actions workflow starts the Amplify job (requires autoDeploy).
 * `leftblock-receipt`: a private repository whose Amplify build first verifies the `statusContext` commit status
 * (posted by `leftblock ci`) for $AWS_COMMIT_ID and stops before `npm ci` when it is missing (requires autoDeploy false).
 * `receipt` (only with `leftblock-receipt`) says where the receipt is read from: `github-status` (the default, a GitHub
 * commit status read with a stored token) or `aws-ssm` (an SSM String parameter under `/papyrus/<siteId>/ci-receipts`
 * that `leftblock ci` writes with the operator's short-lived credentials; no GitHub token exists).
 */
export type CiGateConfig = {
  gate: "actions" | "leftblock-receipt";
  statusContext: string;
  requireSignature: boolean;
  receipt?: CiReceiptSource;
};

export type CiReceiptSource = "github-status" | "aws-ssm";

export const DEFAULT_CI_STATUS_CONTEXT = "leftblock/ci";

export type McpConfig = {
  enabled: boolean;
  /** Registered public OAuth client IDs, each with its exact redirect URIs (HTTPS, or HTTP on loopback). */
  oauthClients: Record<string, string[]>;
  /** Exposes the one Papyrus card App resource (`PAPYRUS_MCP_APPS`). */
  apps?: boolean;
  /** Enables Reference decisions on a verified single-tenant backend (`PAPYRUS_MCP_REFERENCE_SINGLE_TENANT`). */
  referenceSingleTenant?: boolean;
  /**
   * Renewable staff access (`PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF`): the site's backend adds a distinct Google-only Cognito app client for connected
   * agents, so a connection can outlive the original sign-in token for up to seven days. Off unless true; needs `enabled` (docs/mcp.md).
   */
  renewableStaff?: boolean;
  /**
   * Reader sign-in for a console on its own host (`PAPYRUS_MCP_SPLIT_READER`): the public site hands a verified reader to the console
   * through a short-lived sealed ticket (docs/mcp-oauth.md). Off unless true; needs `enabled` and a `cms.consoleOrigin`, and the public
   * site's edge must forward `/mcp/reader-handoff` to the CMS.
   */
  splitReader?: boolean;
};

export type CmsConfig = {
  appName?: string;
  domainName?: string;
  domainPrefix?: string;
  /** Public https origin of a site whose host is served by its own edge (no Amplify domain association). */
  siteOrigin?: string;
  /**
   * Public https origin of the newsroom console when it is served from its own host (such as https://newsroom.shipped.anth.us)
   * and not from the site origin. Defaults to `siteOrigin`. It is the origin of the CLI remote-login pages and the Cognito
   * callbacks; `PAPYRUS_SITE_ORIGIN` stays the public site's origin.
   */
  consoleOrigin?: string;
  staging?: boolean;
  stagingPreview?: StagingPreviewConfig;
  cognitoDomainPrefix: string;
  applyCognitoDomainPrefix?: boolean;
  // Amplify's build instance: STANDARD_8GB (4 vCPU, 8 GiB), LARGE_16GB (8 vCPU, 16 GiB) or XLARGE_72GB (36 vCPU, 72 GiB). STANDARD is the older name of the first.
  buildComputeType?: BuildComputeType;
  /**
   * How long Amplify lets one build job run, in whole minutes (Amplify's `_BUILD_TIMEOUT`, set on the app so every branch gets it).
   * Amplify allows 5 to 120 and stops a job at 30 without it. Defaults to the maximum, 120, because a large backend release
   * can need more than 30 minutes (docs/site-hosting.md, "Build timeout").
   */
  buildTimeoutMinutes?: number;
  environment: Record<string, string>;
  stagingDomainName?: string;
  stagingDomainPrefix?: string;
  redirects?: CmsRedirect[];
  /**
   * The production host is an apex domain (`domainName` with no `domainPrefix`): also serve `www.<domainName>` and redirect it
   * permanently (301) to the apex, keeping path and query. Off unless set; a site under a shared root domain uses `redirects`.
   */
  wwwRedirect?: boolean;
  prospectusAccountsApiStageArn?: string;
  /**
   * The site is a public-reader site that polls Prospectus for retired reader subjects. The template then generates a
   * shared secret that the scheduled snapshot run presents to the CMS route `/api/reader/retired` (requires
   * `prospectusAccountsApiStageArn`; docs/reader-steering.md).
   */
  readerRetirementPoll?: boolean;
  /**
   * Switch on `papyrus login --remote` for this site's production branch (docs/cli-login.md). The stack then sets
   * `PAPYRUS_ENABLE_CLI_REMOTE_LOGIN` and `PAPYRUS_CLI_INVOKER_ROLE_ARN` (this app's compute role, the only principal
   * allowed to invoke the approval pages function) on the branch. Off when absent: the branch is unchanged.
   */
  cliRemoteLogin?: boolean;
  /**
   * Switch on this site's MCP service (docs/mcp.md "Turn it on for a site"). The stack then sets `PAPYRUS_ENABLE_MCP`,
   * `PAPYRUS_MCP_INVOKER_ROLE_ARN` (this app's compute role, the only principal allowed to invoke the grant and tools
   * functions), `PAPYRUS_MCP_OAUTH_CLIENTS` and the optional flags on the production branch. Off when absent: the branch is unchanged.
   */
  mcp?: McpConfig;
  /**
   * Move `papyrus login` (and `--remote`) onto this site's registered Prospectus federation client (docs/cli-login.md
   * "Which client"). The stack then sets `PAPYRUS_ENABLE_CLI_ON_FEDERATION_CLIENT` on the production branch and the backend
   * adds the CLI's fixed loopback callback and `/cli/callback` to that client. Off when absent: the branch is unchanged.
   */
  cliOnFederationClient?: boolean;
  /**
   * The SNS topic that the site's alarms notify (today the remote-login broker's two alarms). The stack sets
   * `PAPYRUS_ALARM_TOPIC_ARN` on the production branch. The ARN belongs in the site's own config, never in this repo.
   */
  alarmTopicArn?: string;
  deployStackInBuild?: boolean;
  /**
   * What the production build runs as. `administrator` (the default, unchanged) is the managed AdministratorAccess policy; `scoped` is
   * AmplifyBackendDeployFullAccess plus this site's explicit grants and a deny on the pipeline's own roles and stacks (lib/build-role.ts).
   */
  buildRole?: BuildRoleKind;
};

export const BUILD_ROLE_KINDS = ["administrator", "scoped"] as const;
export type BuildRoleKind = (typeof BUILD_ROLE_KINDS)[number];
export const DEFAULT_BUILD_ROLE_KIND: BuildRoleKind = "administrator";

export type ChatConfig = {
  enabled: boolean;
  /** SSM SecureString parameter holding the site's OpenAI key; only the chat run worker may read it. */
  modelKeyParameter: string;
  /** Chat data stack name (also its CDK construct id). Default `papyrus-chat-<siteId>`. */
  stackName?: string;
  /** CloudWatch log group prefix of the two workers (`<prefix>-run-worker`, `<prefix>-probe-worker`). Default `/aws/lambda/papyrus-chat-<siteId>`. */
  logGroupPrefix?: string;
  /**
   * Pins the worker code to an already uploaded CDK asset object (key in the CDK assets bucket) instead of
   * bundling and uploading new bytes. Only for adopting a stack whose workers are already verified live.
   */
  workerCodeS3Key?: string;
};

export type AmplifyAppShellSiteConfig = {
  siteId: string;
  repository: string;
  repositoryAccessTokenSecretArn?: string;
  brand: string;
  frontend: "pretext" | "markus-static";
  hostedZoneId?: string;
  stackName?: string;
  aws?: SiteAwsConfig;
  cms?: CmsConfig;
  /** Required for cloud CMS sites; independent of newsletter feature enablement. */
  email?: CloudEmailConfig;
  reader?: {
    appName?: string;
    domainName?: string;
    domainPrefixes?: string[];
    branchName?: string;
    buildCommand: string;
    baseDirectory: string;
    environment?: Record<string, string>;
    redirects?: ReaderRedirect[];
    customHeaders?: ReaderCustomHeaderRule[];
    preBuildCommands?: string[];
    skipContentExport?: boolean;
  };
  papyrusVersion: string;
  storagePreviewPrefix?: string;
  /**
   * Private newsroom chat for this publication (docs/private-newsroom-chat-per-site.md). Absent or
   * `enabled: false` means the site gets neither the chat data stack nor the chat environment on its CMS.
   */
  chat?: ChatConfig;
  /**
   * The scheduled cloud knowledge run for this publication. The app-shell stack ignores it; it is validated by
   * infra/scheduled-jobs/lib/knowledge-run-config.ts, which owns the schema.
   */
  knowledgeRun?: unknown;
  /**
   * Merge-to-main deploy from GitHub Actions through OIDC. When true (the default) the stack creates the
   * `<siteId>-github-deploy` role and turns off Amplify's own auto-build on the production branches, so the
   * public repository's workflow is the only trigger. Set false for a site whose repository is private:
   * private repositories get no Actions minutes, so Amplify's own repository-connected auto-build stays on.
   */
  autoDeploy: boolean;
  /**
   * Prospectus cost accounting (docs/cost-accounting.md) on the app shell and private chat stacks. Default true: every
   * resource gets the anthus: cost tags. The site backend tags itself in waves (papyrus-infra backend-deploy) and reads
   * its site ID from this file, so nothing here switches it.
   */
  costAccounting: boolean;
  ci?: CiGateConfig;
  github?: {
    owner: string;
    repo: string;
    branches: string[];
    ciCanDeployInfra: boolean;
    /**
     * GitHub's numeric ids of the owner and the repository. Repositories with the immutable OIDC subject
     * (`repo:<owner>@<ownerId>/<repo>@<repoId>:ref:...`, see `gh api repos/<owner>/<repo>/actions/oidc/customization/sub`)
     * present that form instead of `repo:<owner>/<repo>:ref:...`; with both ids set, roles trust both forms.
     */
    ownerId?: number;
    repoId?: number;
  };
};

/**
 * Where the site's AWS resources live. `bin/app-shell.ts` deploys the stack into exactly this account and
 * region (see `resolveDeployEnvironment`), and `papyrus system site set-google-secrets` asserts `accountId` with STS
 * before it writes anything.
 */
export type SiteAwsConfig = {
  profile?: string;
  accountId?: string;
  region?: string;
  /**
   * The name (not the ARN, so no account id) of the permissions boundary managed policy that the account's narrowed CDK execution policy
   * creates (`<prefix>-boundary`, docs/account-pipeline.md "Narrowed execution policy"). When set, every IAM role the app shell and the private
   * chat stack make carries it, and the stack sets `PAPYRUS_PERMISSIONS_BOUNDARY_NAME` on the Amplify app so the backend does the same.
   * Absent: no boundary anywhere and the templates are exactly what they were.
   */
  permissionsBoundaryName?: string;
};

export type CmsSiteConfig = AmplifyAppShellSiteConfig & { cms: CmsConfig };

export function hasCmsApp(config: AmplifyAppShellSiteConfig): config is CmsSiteConfig {
  return config.cms !== undefined;
}

export function resolveGithubRepository(config: Pick<AmplifyAppShellSiteConfig, "repository" | "github">): { owner: string; repo: string } {
  if (config.github) return { owner: config.github.owner, repo: config.github.repo };
  const [owner, repo] = config.repository.replace("https://github.com/", "").split("/");
  return { owner, repo };
}

/** The OIDC `sub` values a GitHub Actions run on `ref` of the site's repository can present. */
export function githubOidcSubjects(config: Pick<AmplifyAppShellSiteConfig, "repository" | "github">, ref: string): string[] {
  const { owner, repo } = resolveGithubRepository(config);
  const subjects = [`repo:${owner}/${repo}:ref:refs/heads/${ref}`];
  const { ownerId, repoId } = config.github ?? {};
  if (ownerId !== undefined && repoId !== undefined) {
    subjects.push(`repo:${owner}@${ownerId}/${repo}@${repoId}:ref:refs/heads/${ref}`);
  }
  return subjects;
}

export const DEFAULT_CI_BRANCHES = ["main", "staging"];

/** IAM managed policy names: 1 to 128 of letters, digits and + = , . @ _ - (a path is not part of the name). Kept here, free of aws-cdk-lib, so that parsing a site.json never loads the CDK. */
export const POLICY_NAME_PATTERN = /^[A-Za-z0-9+=,.@_-]{1,128}$/;
const SITE_ID_PATTERN = /^[a-z][a-z0-9]*(-[a-z0-9]+)*$/;
const REPOSITORY_PATTERN = /^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/;
const SECRETS_MANAGER_SECRET_ARN_PATTERN = /^arn:aws:secretsmanager:[a-z0-9-]+:\d{12}:secret:[A-Za-z0-9/_+=.@-]+$/;
const HOSTED_ZONE_ID_PATTERN = /^Z[A-Z0-9]+$/;
const HOST_NAME_PATTERN = /^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$/;
const SITE_ORIGIN_PATTERN = /^https:\/\/([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(:\d{1,5})?$/;
const DOMAIN_PREFIX_PATTERN = /^[a-z0-9]([a-z0-9-]*[a-z0-9])?$/;
const APP_NAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9 _.-]*$/;
const CHAT_MODEL_KEY_PARAMETER_PATTERN = /^\/[A-Za-z0-9_.-]+(\/[A-Za-z0-9_.-]+)+$/;
const CHAT_LOG_GROUP_PREFIX_PATTERN = /^\/aws\/lambda\/[A-Za-z0-9_.-]{1,100}$/;
const CHAT_WORKER_CODE_KEY_PATTERN = /^[0-9a-f]{64}\.zip$/;
const STACK_NAME_PATTERN = /^[A-Za-z][A-Za-z0-9-]{0,127}$/;
const BRANCH_NAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9/_.-]*$/;
const PAPYRUS_VERSION_PATTERN = /^\d+\.\d+\.\d+(-[0-9A-Za-z-]+\.\d+)?$/;
const GITHUB_OWNER_PATTERN = /^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$/;
const GITHUB_REPO_PATTERN = /^[A-Za-z0-9_.-]+$/;
const COGNITO_DOMAIN_PREFIX_PATTERN = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
const COGNITO_RESERVED_WORDS = ["aws", "amazon", "cognito"];
const PROSPECTUS_ACCOUNTS_API_STAGE_ARN_PATTERN = /^arn:aws:execute-api:[a-z0-9-]+:\d{12}:[a-z0-9]+\/api$/;
const REMOVED_UNIFIED_TOOLS = "was removed: papyrus and papyrus_write are the only MCP tools whenever cms.mcp.enabled is true; delete this setting";
const TEMPLATE_MANAGED_ENVIRONMENT_KEYS = ["PAPYRUS_EMAIL_FROM_ADDRESS", "PAPYRUS_EMAIL_IDENTITY_ARN", "PAPYRUS_EMAIL_CONFIGURATION_SET", "PAPYRUS_EMAIL_EVENT_TOPIC_NAME", "PAPYRUS_COGNITO_DOMAIN_PREFIX", "PAPYRUS_APPLY_COGNITO_DOMAIN_PREFIX", "PAPYRUS_DISABLE_GOOGLE_OAUTH", "PAPYRUS_REVALIDATE_SECRET_PARAMETER", "PAPYRUS_PROSPECTUS_ACCOUNTS_ENDPOINT", "PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER", "PAPYRUS_PROSPECTUS_SITE_PRODUCT", "PAPYRUS_READER_POLL_SECRET_PARAMETER", "PAPYRUS_SITE_ORIGIN", "PAPYRUS_CONSOLE_ORIGIN", "PAPYRUS_ENABLE_CLI_REMOTE_LOGIN", "PAPYRUS_CLI_INVOKER_ROLE_ARN", "PAPYRUS_ENABLE_MCP", "PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF", "PAPYRUS_MCP_INVOKER_ROLE_ARN", "PAPYRUS_MCP_OAUTH_CLIENTS", "PAPYRUS_MCP_APPS", "PAPYRUS_MCP_REFERENCE_SINGLE_TENANT", "PAPYRUS_MCP_SPLIT_READER", "PAPYRUS_ALARM_TOPIC_ARN", "PAPYRUS_AMPLIFY_APP_ID", "PAPYRUS_COMPUTE_ROLE_ARN", "PAPYRUS_PERMISSIONS_BOUNDARY_NAME"];

/** Routes Prospectus admits for a registered Papyrus site (Prospectus accounts/papyrus-sites.ts). */
export const PROSPECTUS_PAPYRUS_SITE_ROUTES = [
  "GET/v1/identities/me",
  "POST/v1/identities/google/challenge",
  "POST/v1/identities/google/resolve",
  "GET/v1/accounts",
  "GET/v1/accounts/*",
  "POST/v1/accounts/*/authorize",
  "GET/v1/account-directory",
  "GET/v1/account-directory/*",
];

export function resolveProspectusAccountsEndpoint(prospectusAccountsApiStageArn: string): string {
  const [, , , region, , apiPath] = prospectusAccountsApiStageArn.split(":");
  const [apiId, stageName] = apiPath.split("/");
  return `https://${apiId}.execute-api.${region}.amazonaws.com/${stageName}/`;
}
function originOfRedirectUrl(value: string): string {
  try {
    return new URL(value).origin;
  } catch {
    return value;
  }
}

export function resolveProspectusSessionSealingParameterName(config: Pick<AmplifyAppShellSiteConfig, "siteId">): string {
  return `/papyrus/${config.siteId}/prospectus-session-sealing`;
}

export function resolveGithubStatusTokenParameterName(config: Pick<AmplifyAppShellSiteConfig, "siteId">): string {
  return `/papyrus/${config.siteId}/github-status-token`;
}

/** The SSM path prefix of a site's CI receipts (`ci.receipt: "aws-ssm"`); the receipt of a commit is `<prefix>/<sha>`. */
export function resolveCiReceiptsPath(config: Pick<AmplifyAppShellSiteConfig, "siteId">): string {
  return `/papyrus/${config.siteId}/ci-receipts`;
}

export function resolveCiReceiptSource(config: Pick<AmplifyAppShellSiteConfig, "ci">): CiReceiptSource {
  return config.ci?.receipt ?? "github-status";
}

export function hasReceiptGate(config: Pick<AmplifyAppShellSiteConfig, "ci">): config is { ci: CiGateConfig } {
  return config.ci?.gate === "leftblock-receipt";
}

export function resolveReaderPollSecretParameterName(config: Pick<AmplifyAppShellSiteConfig, "siteId">): string {
  return `/papyrus/${config.siteId}/reader-poll-secret`;
}

export function resolveRevalidateSecretParameterName(config: Pick<AmplifyAppShellSiteConfig, "siteId">): string {
  return `/papyrus/${config.siteId}/revalidate-secret`;
}

const LOCAL_DEVELOPMENT_ORIGIN = "http://localhost:3001/";

function fail(field: string, problem: string): never {
  throw new Error(`site.json: ${field} ${problem}`);
}

function requireObject(value: unknown, field: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    fail(field, "must be an object");
  }
  return value as Record<string, unknown>;
}

function requireString(value: unknown, field: string, pattern?: RegExp, patternHint?: string): string {
  if (typeof value !== "string" || value.trim() === "") {
    fail(field, "must be a non-empty string");
  }
  if (pattern && !pattern.test(value as string)) {
    fail(field, `is invalid${patternHint ? ` (${patternHint})` : ""}: ${JSON.stringify(value)}`);
  }
  return value as string;
}

function optionalString(value: unknown, field: string, pattern?: RegExp, patternHint?: string): string | undefined {
  return value === undefined ? undefined : requireString(value, field, pattern, patternHint);
}

function requireStringRecord(value: unknown, field: string): Record<string, string> {
  const record = requireObject(value, field);
  const result: Record<string, string> = {};
  for (const [key, entry] of Object.entries(record)) {
    if (typeof entry !== "string") fail(`${field}.${key}`, "must be a string");
    result[key] = entry as string;
  }
  return result;
}

function rejectUnknownKeys(record: Record<string, unknown>, allowed: string[], field: string): void {
  for (const key of Object.keys(record)) {
    if (!allowed.includes(key)) fail(`${field}.${key}`, `is not a known field (known: ${allowed.join(", ")})`);
  }
}

function parseRedirects(value: unknown): CmsRedirect[] | undefined {
  if (value === undefined) return undefined;
  if (!Array.isArray(value) || value.length === 0) fail("cms.redirects", "must be a non-empty array");
  return (value as unknown[]).map((entry, index) => {
    const field = `cms.redirects[${index}]`;
    const record = requireObject(entry, field);
    rejectUnknownKeys(record, ["source", "status"], field);
    const source = requireString(record.source, `${field}.source`, HOST_NAME_PATTERN, "host name without scheme or path");
    const status = record.status ?? 301;
    if (status !== 301 && status !== 302) fail(`${field}.status`, `must be 301 or 302, got ${JSON.stringify(status)}`);
    return { source, status };
  });
}

function parseReaderDomainPrefixes(value: unknown): string[] | undefined {
  if (value === undefined) return undefined;
  if (!Array.isArray(value) || value.length === 0) fail("reader.domainPrefixes", "must be a non-empty array");
  const prefixes = (value as unknown[]).map((entry, index) => {
    const field = `reader.domainPrefixes[${index}]`;
    if (entry === "") return "";
    return requireString(entry, field, DOMAIN_PREFIX_PATTERN, 'single DNS label, or "" for the apex');
  });
  if (new Set(prefixes).size !== prefixes.length) fail("reader.domainPrefixes", "must not repeat a prefix");
  return prefixes;
}

function parseReaderRedirects(value: unknown): ReaderRedirect[] | undefined {
  if (value === undefined) return undefined;
  if (!Array.isArray(value) || value.length === 0) fail("reader.redirects", "must be a non-empty array");
  return (value as unknown[]).map((entry, index) => {
    const field = `reader.redirects[${index}]`;
    const record = requireObject(entry, field);
    rejectUnknownKeys(record, ["source", "target", "status"], field);
    const status = record.status ?? "301";
    if (typeof status !== "string" || !READER_REDIRECT_STATUSES.includes(status as ReaderRedirectStatus)) {
      fail(`${field}.status`, `must be one of ${READER_REDIRECT_STATUSES.join(", ")}, got ${JSON.stringify(status)}`);
    }
    return {
      source: requireString(record.source, `${field}.source`),
      target: requireString(record.target, `${field}.target`),
      status: status as ReaderRedirectStatus,
    };
  });
}

function parseReaderCustomHeaders(value: unknown): ReaderCustomHeaderRule[] | undefined {
  if (value === undefined) return undefined;
  if (!Array.isArray(value) || value.length === 0) fail("reader.customHeaders", "must be a non-empty array");
  return (value as unknown[]).map((entry, index) => {
    const field = `reader.customHeaders[${index}]`;
    const record = requireObject(entry, field);
    rejectUnknownKeys(record, ["pattern", "headers"], field);
    const headers = requireStringRecord(record.headers, `${field}.headers`);
    if (Object.keys(headers).length === 0) fail(`${field}.headers`, "must not be empty");
    return { pattern: requireString(record.pattern, `${field}.pattern`), headers };
  });
}

function parseReaderPreBuildCommands(value: unknown): string[] | undefined {
  if (value === undefined) return undefined;
  if (!Array.isArray(value) || value.length === 0) fail("reader.preBuildCommands", "must be a non-empty array of commands");
  return (value as unknown[]).map((command, index) => requireString(command, `reader.preBuildCommands[${index}]`));
}

export function resolveRedirectSubDomainPrefix(rootDomain: string, source: string): string {
  return source === rootDomain ? "" : source.slice(0, -rootDomain.length - 1);
}

export function isStagingEnabled(config: Pick<CmsSiteConfig, "cms">): boolean {
  return config.cms.staging !== false;
}

export function resolveCmsHostName(config: Pick<CmsSiteConfig, "cms">): string | undefined {
  if (!config.cms.domainName) return undefined;
  return config.cms.domainPrefix ? `${config.cms.domainPrefix}.${config.cms.domainName}` : config.cms.domainName;
}

export function resolveSiteOrigin(config: Pick<CmsSiteConfig, "cms">): string | undefined {
  return config.cms.siteOrigin;
}

export function resolveStagingDomainName(config: Pick<CmsSiteConfig, "cms">): string | undefined {
  if (!isStagingEnabled(config)) return undefined;
  if (config.cms.domainPrefix) {
    return config.cms.stagingDomainPrefix ? `${config.cms.stagingDomainPrefix}.${config.cms.domainName}` : undefined;
  }
  if (config.cms.stagingDomainName) return config.cms.stagingDomainName;
  if (!config.cms.domainName) return undefined;
  const [, ...rest] = config.cms.domainName.split(".");
  return ["staging", ...rest].join(".");
}

export function resolveStackName(config: Pick<AmplifyAppShellSiteConfig, "siteId" | "stackName">): string {
  return config.stackName ?? `amplify-app-shell-${config.siteId}`;
}

/** The chat data stack of a site; its construct id and CloudFormation name. Nothing when chat is not enabled. */
export function resolveChatStackName(config: Pick<AmplifyAppShellSiteConfig, "siteId" | "chat">): string | undefined {
  if (!config.chat?.enabled) return undefined;
  return config.chat.stackName ?? `papyrus-chat-${config.siteId}`;
}

export function resolveChatLogGroupPrefix(config: Pick<AmplifyAppShellSiteConfig, "siteId" | "chat">): string {
  return config.chat?.logGroupPrefix ?? `/aws/lambda/papyrus-chat-${config.siteId}`;
}

/** CloudFormation export names the chat stack publishes and the app shell imports (no stack ever references the other directly). */
export const CHAT_EXPORTED_RESOURCES = ["MessagingTableName", "ConversationIndexTableName", "SessionBucketName", "TurnRunsQueueUrl", "TurnProbesQueueUrl"] as const;
export const CHAT_ENVIRONMENT_NAMES: Record<(typeof CHAT_EXPORTED_RESOURCES)[number], string> = {
  MessagingTableName: "PAPYRUS_CHAT_MESSAGING_TABLE",
  ConversationIndexTableName: "PAPYRUS_CHAT_CONVERSATIONS_TABLE",
  SessionBucketName: "PAPYRUS_CHAT_SESSION_BUCKET",
  TurnRunsQueueUrl: "PAPYRUS_CHAT_TURN_RUNS_QUEUE_URL",
  TurnProbesQueueUrl: "PAPYRUS_CHAT_TURN_PROBES_QUEUE_URL",
};
export const CHAT_PRIVATE_ASSISTANT_ID = "papyrus-private-assistant";
export const CHAT_PRIVATE_ASSISTANT_NAME = "Papyrus Assistant";
export function chatExportName(stackName: string, resource: (typeof CHAT_EXPORTED_RESOURCES)[number]): string {
  return `${stackName}:${resource}`;
}

function parseChat(value: unknown, cms: CmsConfig | undefined): ChatConfig | undefined {
  if (value === undefined) return undefined;
  const record = requireObject(value, "chat");
  rejectUnknownKeys(record, ["enabled", "modelKeyParameter", "stackName", "logGroupPrefix", "workerCodeS3Key"], "chat");
  if (typeof record.enabled !== "boolean") fail("chat.enabled", "must be a boolean");
  const chat: ChatConfig = {
    enabled: record.enabled,
    modelKeyParameter: requireString(record.modelKeyParameter, "chat.modelKeyParameter", CHAT_MODEL_KEY_PARAMETER_PATTERN, "SSM parameter name such as /papyrus/<site>/openai-api-key"),
    stackName: optionalString(record.stackName, "chat.stackName", STACK_NAME_PATTERN, "CloudFormation stack name"),
    logGroupPrefix: optionalString(record.logGroupPrefix, "chat.logGroupPrefix", CHAT_LOG_GROUP_PREFIX_PATTERN, "/aws/lambda/<name>"),
    workerCodeS3Key: optionalString(record.workerCodeS3Key, "chat.workerCodeS3Key", CHAT_WORKER_CODE_KEY_PATTERN, "<64 hex>.zip CDK asset key"),
  };
  for (const key of ["stackName", "logGroupPrefix", "workerCodeS3Key"] as const) {
    if (chat[key] === undefined) delete chat[key];
  }
  if (chat.enabled && cms === undefined) fail("chat.enabled", "requires cms (the chat gateway runs in the CMS compute role)");
  if (chat.enabled && cms) {
    for (const key of Object.keys(cms.environment)) {
      if (key === "PAPYRUS_PRIVATE_CHAT_ENABLED" || key.startsWith("PAPYRUS_CHAT_")) {
        fail(`cms.environment.${key}`, "is managed by the chat block when chat is enabled: remove it and use chat.enabled");
      }
    }
  }
  return chat;
}

export function resolveStoragePreviewPrefix(config: Pick<AmplifyAppShellSiteConfig, "storagePreviewPrefix">): string {
  return config.storagePreviewPrefix ?? "preview/";
}

function parseStagingPreview(value: unknown): StagingPreviewConfig | undefined {
  if (value === undefined) return undefined;
  const record = requireObject(value, "cms.stagingPreview");
  rejectUnknownKeys(record, ["buildCommand", "baseDirectory"], "cms.stagingPreview");
  return {
    buildCommand: requireString(record.buildCommand, "cms.stagingPreview.buildCommand"),
    baseDirectory: requireString(record.baseDirectory, "cms.stagingPreview.baseDirectory"),
  };
}

/** Amplify's documented range for `_BUILD_TIMEOUT` (AWS Amplify Hosting user guide, "Troubleshooting build issues"). */
export const MIN_BUILD_TIMEOUT_MINUTES = 5;
export const MAX_BUILD_TIMEOUT_MINUTES = 120;
export const DEFAULT_BUILD_TIMEOUT_MINUTES = MAX_BUILD_TIMEOUT_MINUTES;

/** The build timeout a CMS app gets: the site's setting, else the maximum. */
export function resolveBuildTimeoutMinutes(cms: Pick<CmsConfig, "buildTimeoutMinutes">): number {
  return cms.buildTimeoutMinutes ?? DEFAULT_BUILD_TIMEOUT_MINUTES;
}

function parseCms(value: unknown, environment: Record<string, string | undefined>): CmsConfig {
  const cmsRecord = requireObject(value, "cms");
  rejectUnknownKeys(cmsRecord, ["appName", "domainName", "staging", "cognitoDomainPrefix", "applyCognitoDomainPrefix", "buildComputeType", "buildTimeoutMinutes", "environment", "stagingDomainName", "domainPrefix", "siteOrigin", "consoleOrigin", "stagingDomainPrefix", "redirects", "wwwRedirect", "stagingPreview", "prospectusAccountsApiStageArn", "readerRetirementPoll", "cliRemoteLogin", "mcp", "deployStackInBuild", "cms", "alarmTopicArn", "cms", "cliOnFederationClient", "buildRole"], "cms");
  const buildComputeType = cmsRecord.buildComputeType;
  if (buildComputeType !== undefined && !(BUILD_COMPUTE_TYPES as readonly unknown[]).includes(buildComputeType)) {
    fail("cms.buildComputeType", `must be one of ${BUILD_COMPUTE_TYPES.map((type) => JSON.stringify(type)).join(", ")}, got ${JSON.stringify(buildComputeType)}`);
  }
  const buildTimeoutMinutes = cmsRecord.buildTimeoutMinutes;
  if (buildTimeoutMinutes !== undefined && (!Number.isInteger(buildTimeoutMinutes) || (buildTimeoutMinutes as number) < MIN_BUILD_TIMEOUT_MINUTES || (buildTimeoutMinutes as number) > MAX_BUILD_TIMEOUT_MINUTES)) {
    fail("cms.buildTimeoutMinutes", `must be a whole number of minutes from ${MIN_BUILD_TIMEOUT_MINUTES} to ${MAX_BUILD_TIMEOUT_MINUTES} (Amplify's range for _BUILD_TIMEOUT), got ${JSON.stringify(buildTimeoutMinutes)}`);
  }
  if (cmsRecord.staging !== undefined && typeof cmsRecord.staging !== "boolean") {
    fail("cms.staging", `must be a boolean, got ${JSON.stringify(cmsRecord.staging)}`);
  }
  if (cmsRecord.applyCognitoDomainPrefix !== undefined && typeof cmsRecord.applyCognitoDomainPrefix !== "boolean") {
    fail("cms.applyCognitoDomainPrefix", `must be a boolean, got ${JSON.stringify(cmsRecord.applyCognitoDomainPrefix)}`);
  }
  if (cmsRecord.readerRetirementPoll !== undefined && typeof cmsRecord.readerRetirementPoll !== "boolean") {
    fail("cms.readerRetirementPoll", `must be a boolean, got ${JSON.stringify(cmsRecord.readerRetirementPoll)}`);
  }
  // The ARN carries an account and an API id, so a site can keep it out of Git: the environment value wins over the literal.
  const prospectusFromEnvironment = environment[PROSPECTUS_ACCOUNTS_API_STAGE_ARN_ENVIRONMENT_VARIABLE]?.trim();
  const prospectusAccountsApiStageArn = prospectusFromEnvironment || cmsRecord.prospectusAccountsApiStageArn;
  if (cmsRecord.readerRetirementPoll === true && prospectusAccountsApiStageArn === undefined) {
    fail("cms.readerRetirementPoll", "requires cms.prospectusAccountsApiStageArn: the poll calls Prospectus as the site");
  }
  if (cmsRecord.wwwRedirect !== undefined && typeof cmsRecord.wwwRedirect !== "boolean") {
    fail("cms.wwwRedirect", `must be a boolean, got ${JSON.stringify(cmsRecord.wwwRedirect)}`);
  }
  if (cmsRecord.cliRemoteLogin !== undefined && typeof cmsRecord.cliRemoteLogin !== "boolean") {
    fail("cms.cliRemoteLogin", `must be a boolean, got ${JSON.stringify(cmsRecord.cliRemoteLogin)}`);
  }
  if (cmsRecord.cliOnFederationClient !== undefined && typeof cmsRecord.cliOnFederationClient !== "boolean") {
    fail("cms.cliOnFederationClient", `must be a boolean, got ${JSON.stringify(cmsRecord.cliOnFederationClient)}`);
  }
  if (cmsRecord.alarmTopicArn !== undefined && (typeof cmsRecord.alarmTopicArn !== "string" || !/^arn:aws[a-z-]*:sns:[a-z0-9-]+:\d{12}:[A-Za-z0-9_-]{1,256}$/.test(cmsRecord.alarmTopicArn))) {
    fail("cms.alarmTopicArn", `must be an SNS topic ARN, got ${JSON.stringify(cmsRecord.alarmTopicArn)}`);
  }
  if (cmsRecord.deployStackInBuild !== undefined && typeof cmsRecord.deployStackInBuild !== "boolean") {
    fail("cms.deployStackInBuild", `must be a boolean, got ${JSON.stringify(cmsRecord.deployStackInBuild)}`);
  }
  if (cmsRecord.buildRole !== undefined && !(BUILD_ROLE_KINDS as readonly unknown[]).includes(cmsRecord.buildRole)) {
    fail("cms.buildRole", `must be ${BUILD_ROLE_KINDS.map((kind) => JSON.stringify(kind)).join(" or ")}, got ${JSON.stringify(cmsRecord.buildRole)}`);
  }
  const cms: CmsConfig = {
    appName: optionalString(cmsRecord.appName, "cms.appName", APP_NAME_PATTERN),
    domainName: optionalString(cmsRecord.domainName, "cms.domainName", HOST_NAME_PATTERN, "host name"),
    domainPrefix: optionalString(cmsRecord.domainPrefix, "cms.domainPrefix", DOMAIN_PREFIX_PATTERN, "single DNS label"),
    siteOrigin: optionalString(cmsRecord.siteOrigin, "cms.siteOrigin", SITE_ORIGIN_PATTERN, "https origin with no path, query or trailing slash, such as https://shipped.anth.us"),
    consoleOrigin: optionalString(cmsRecord.consoleOrigin, "cms.consoleOrigin", SITE_ORIGIN_PATTERN, "https origin with no path, query or trailing slash, such as https://newsroom.shipped.anth.us"),
    staging: cmsRecord.staging as boolean | undefined,
    cognitoDomainPrefix: requireString(
      cmsRecord.cognitoDomainPrefix,
      "cms.cognitoDomainPrefix",
      COGNITO_DOMAIN_PREFIX_PATTERN,
      "lowercase letters, digits and hyphens; globally unique per region",
    ),
    applyCognitoDomainPrefix: cmsRecord.applyCognitoDomainPrefix as boolean | undefined,
    buildComputeType: buildComputeType as BuildComputeType | undefined,
    buildTimeoutMinutes: buildTimeoutMinutes as number | undefined,
    environment: requireStringRecord(cmsRecord.environment, "cms.environment"),
    stagingDomainName: optionalString(cmsRecord.stagingDomainName, "cms.stagingDomainName", HOST_NAME_PATTERN, "host name"),
    stagingDomainPrefix: optionalString(cmsRecord.stagingDomainPrefix, "cms.stagingDomainPrefix", DOMAIN_PREFIX_PATTERN, "single DNS label"),
    redirects: parseRedirects(cmsRecord.redirects),
    wwwRedirect: cmsRecord.wwwRedirect as boolean | undefined,
    deployStackInBuild: cmsRecord.deployStackInBuild as boolean | undefined,
    buildRole: cmsRecord.buildRole as BuildRoleKind | undefined,
    readerRetirementPoll: cmsRecord.readerRetirementPoll as boolean | undefined,
    cliRemoteLogin: cmsRecord.cliRemoteLogin as boolean | undefined,
    mcp: parseMcp(cmsRecord.mcp),
    cliOnFederationClient: cmsRecord.cliOnFederationClient as boolean | undefined,
    alarmTopicArn: cmsRecord.alarmTopicArn as string | undefined,
    stagingPreview: parseStagingPreview(cmsRecord.stagingPreview),
    prospectusAccountsApiStageArn: optionalString(
      prospectusAccountsApiStageArn,
      prospectusFromEnvironment ? PROSPECTUS_ACCOUNTS_API_STAGE_ARN_ENVIRONMENT_VARIABLE : "cms.prospectusAccountsApiStageArn",
      PROSPECTUS_ACCOUNTS_API_STAGE_ARN_PATTERN,
      "arn:aws:execute-api:<region>:<account>:<api id>/api",
    ),
  };

  const reservedWord = COGNITO_RESERVED_WORDS.find((word) => cms.cognitoDomainPrefix.includes(word));
  if (reservedWord) {
    fail("cms.cognitoDomainPrefix", `must not contain "${reservedWord}" (Cognito reserves it): ${JSON.stringify(cms.cognitoDomainPrefix)}`);
  }
  if ("PAPYRUS_MCP_UNIFIED_TOOLS" in cms.environment) {
    fail("cms.environment.PAPYRUS_MCP_UNIFIED_TOOLS", REMOVED_UNIFIED_TOOLS);
  }
  for (const key of TEMPLATE_MANAGED_ENVIRONMENT_KEYS) {
    if (key in cms.environment) {
      fail(`cms.environment.${key}`, "is managed by the template: Google sign-in is always on, the Cognito domain comes from cms.cognitoDomainPrefix, the revalidation secret parameter is derived from siteId and the Prospectus endpoint comes from cms.prospectusAccountsApiStageArn and the public site origin comes from the site host");
    }
  }
  assertOptionalFeatures(cms.environment);
  const privateChatEnabled = cms.environment.PAPYRUS_PRIVATE_CHAT_ENABLED;
  if (privateChatEnabled !== undefined && privateChatEnabled !== "true" && privateChatEnabled !== "false") {
    fail("cms.environment.PAPYRUS_PRIVATE_CHAT_ENABLED", "must be the string \"true\" or \"false\"");
  }

  if (cms.siteOrigin && cms.domainName) {
    fail("cms.siteOrigin", "is for sites whose host is served by their own edge; remove it when cms.domainName is set");
  }
  if (cms.consoleOrigin && !cms.siteOrigin) {
    fail("cms.consoleOrigin", "requires cms.siteOrigin (a console on its own host belongs to a site served by its own edge)");
  }
  if (cms.consoleOrigin && cms.consoleOrigin === cms.siteOrigin) {
    fail("cms.consoleOrigin", "must differ from cms.siteOrigin; omit it when the console is served from the site origin");
  }
  if (cms.mcp?.splitReader && !cms.consoleOrigin) {
    fail("cms.mcp.splitReader", "needs cms.consoleOrigin: the handoff exists only when the console is on a different origin from the public site (cms.siteOrigin)");
  }
  if (cms.mcp?.enabled && !cms.consoleOrigin && !cms.siteOrigin && !cms.domainName) {
    fail("cms.mcp.enabled", "needs a console origin: MCP is served from <console origin>/api/mcp and the origin is never inferred from a request. Set cms.consoleOrigin (a console on its own host, with cms.siteOrigin), or cms.siteOrigin or cms.domainName when the console is served from the site host");
  }
  if (cms.staging === false && cms.stagingDomainName) {
    fail("cms.stagingDomainName", "must not be set when cms.staging is false");
  }
  if (cms.stagingDomainName && !cms.domainName) {
    fail("cms.stagingDomainName", "requires cms.domainName");
  }
  if (cms.domainPrefix && !cms.domainName) {
    fail("cms.domainPrefix", "requires cms.domainName (the root domain)");
  }
  if (cms.stagingDomainPrefix && !cms.domainPrefix) {
    fail("cms.stagingDomainPrefix", "requires cms.domainPrefix");
  }
  if (cms.domainPrefix && cms.stagingDomainName) {
    fail("cms.stagingDomainName", "must not be set with cms.domainPrefix: use cms.stagingDomainPrefix");
  }
  if (cms.staging === false && cms.stagingDomainPrefix) {
    fail("cms.stagingDomainPrefix", "must not be set when cms.staging is false");
  }
  if (cms.domainPrefix && cms.staging !== false && !cms.stagingDomainPrefix) {
    fail("cms.stagingDomainPrefix", "is required when cms.domainPrefix is set and staging is enabled: the staging host is never derived under a shared root domain");
  }
  if (cms.domainPrefix && cms.stagingDomainPrefix === cms.domainPrefix) {
    fail("cms.stagingDomainPrefix", "must differ from cms.domainPrefix");
  }

  if (cms.wwwRedirect) {
    if (!cms.domainName) fail("cms.wwwRedirect", "requires cms.domainName: it redirects www.<domainName> to the apex");
    if (cms.domainPrefix) fail("cms.wwwRedirect", "is for an apex production host; with cms.domainPrefix (a shared root domain) use cms.redirects");
  }

  if (cms.redirects) {
    if (!cms.domainPrefix) fail("cms.redirects", "requires cms.domainPrefix (redirects target the primary host under a shared root domain)");
    cms.redirects.forEach((redirect, index) => {
      const field = `cms.redirects[${index}].source`;
      const root = cms.domainName as string;
      if (redirect.source !== root && !(redirect.source.endsWith(`.${root}`) && DOMAIN_PREFIX_PATTERN.test(redirect.source.slice(0, -root.length - 1)))) {
        fail(field, `must be the root domain ${root} or a single label under it: ${JSON.stringify(redirect.source)}`);
      }
      if (redirect.source === resolveCmsHostName({ cms })) fail(field, "must differ from the primary host");
      if (redirect.source === resolveStagingDomainName({ cms })) fail(field, "must differ from the staging host");
    });
    if (new Set(cms.redirects.map((redirect) => redirect.source)).size !== cms.redirects.length) {
      fail("cms.redirects", "must not repeat a source");
    }
  }

  return cms;
}

function validateOauthRedirectUrls(config: CmsSiteConfig): void {
  const redirectValue = config.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS;
  if (redirectValue === undefined) fail("config.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS", "is required");
  const redirectUrls = redirectValue.split(",").map((url) => url.trim());
  const stagingDomainName = resolveStagingDomainName(config);
  const listedOrigins = new Set(redirectUrls.map(originOfRedirectUrl));
  const requiredOrigins = [
    ...(resolveCmsHostName(config) ? [`https://${resolveCmsHostName(config)}`] : []),
    ...(stagingDomainName ? [`https://${stagingDomainName}`] : []),
    originOfRedirectUrl(LOCAL_DEVELOPMENT_ORIGIN),
  ];
  for (const origin of requiredOrigins) {
    if (!listedOrigins.has(origin)) {
      fail("config.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS", `must include ${origin}/ (or just the origin: the backend also registers its newsroom path)`);
    }
  }
}

function parseAws(value: unknown): SiteAwsConfig | undefined {
  if (value === undefined) return undefined;
  const record = requireObject(value, "aws");
  rejectUnknownKeys(record, ["profile", "accountId", "region", "permissionsBoundaryName"], "aws");
  const permissionsBoundaryName = optionalString(record.permissionsBoundaryName, "aws.permissionsBoundaryName", POLICY_NAME_PATTERN, "an IAM managed policy name (letters, digits and + = , . @ _ -, at most 128)");
  return {
    profile: optionalString(record.profile, "aws.profile", /^[A-Za-z0-9_.-]+$/, "AWS CLI profile name"),
    accountId: optionalString(record.accountId, "aws.accountId", /^\d{12}$/, "12-digit account id"),
    region: optionalString(record.region, "aws.region", /^[a-z]{2}(-[a-z]+)+-\d$/, "AWS region such as us-east-1"),
    ...(permissionsBoundaryName === undefined ? {} : { permissionsBoundaryName }),
  };
}

const CI_STATUS_CONTEXT_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._\/-]{0,99}$/;

function parseCi(raw: unknown, autoDeploy: boolean): CiGateConfig | undefined {
  if (raw === undefined) return undefined;
  const record = requireObject(raw, "ci");
  rejectUnknownKeys(record, ["gate", "statusContext", "requireSignature", "receipt"], "ci");
  const gate = requireString(record.gate, "ci.gate");
  if (gate !== "actions" && gate !== "leftblock-receipt") {
    fail("ci.gate", `must be "actions" or "leftblock-receipt", got ${JSON.stringify(gate)}`);
  }
  if (autoDeploy && gate !== "actions") {
    fail("ci.gate", `must be "actions" when autoDeploy is true (the Actions workflow is the only trigger)`);
  }
  if (!autoDeploy && gate !== "leftblock-receipt") {
    fail("ci.gate", `must be "leftblock-receipt" when autoDeploy is false (Amplify auto-build is on for a private repository)`);
  }
  let receipt: CiReceiptSource | undefined;
  if (record.receipt !== undefined) {
    if (record.receipt !== "github-status" && record.receipt !== "aws-ssm") {
      fail("ci.receipt", `must be "github-status" or "aws-ssm", got ${JSON.stringify(record.receipt)}`);
    }
    if (gate !== "leftblock-receipt") fail("ci.receipt", `is only valid with ci.gate "leftblock-receipt", got ci.gate ${JSON.stringify(gate)}`);
    if (record.receipt === "aws-ssm" && record.statusContext !== undefined) {
      fail("ci.statusContext", `applies to the GitHub commit status and cannot be set with ci.receipt "aws-ssm"`);
    }
    receipt = record.receipt;
  }
  const statusContext = record.statusContext === undefined
    ? DEFAULT_CI_STATUS_CONTEXT
    : requireString(record.statusContext, "ci.statusContext", CI_STATUS_CONTEXT_PATTERN, "a GitHub commit status context such as leftblock/ci");
  const requireSignature = record.requireSignature ?? false;
  if (typeof requireSignature !== "boolean") fail("ci.requireSignature", "must be a boolean");
  if (requireSignature) fail("ci.requireSignature", "true is not supported yet: signature verification arrives with the LeftBlock verify-ci story (PPY-466bdd)");
  return { gate: gate as CiGateConfig["gate"], statusContext, requireSignature: false, ...(receipt ? { receipt } : {}) };
}

/**
 * The four optional backend features are off unless a site turns them on. A flag must be exactly "true" or "false", and a feature that is on must carry what
 * it needs, so a missing prerequisite fails here, at synth, and not as a half-built backend: the console responder needs a prebuilt image, inbound email its
 * own domain and hosted zone. The same rule is `assertFeaturePrerequisites` in amplify/site-backend-names.ts, which the backend build applies.
 */
const OPTIONAL_FEATURES: ReadonlyArray<{ flag: string; needs: readonly string[]; why: string }> = [
  { flag: "PAPYRUS_ENABLE_CONSOLE_RESPONDER", needs: ["PAPYRUS_CONSOLE_RESPONDER_IMAGE_URI"], why: "the console responder runs a container image that this package does not build: publish an ARM64 image to ECR and name it" },
  { flag: "PAPYRUS_ENABLE_INBOUND_EMAIL", needs: ["PAPYRUS_INBOUND_EMAIL_DOMAIN", "PAPYRUS_INBOUND_EMAIL_CORPUS_KEY", "PAPYRUS_PUBLIC_SITE_BASE_URL"], why: "inbound email receives mail for a domain of the site's own, files it into a corpus and links reply emails to the site's public origin (a hosted zone is also needed when the stack verifies the domain: amplify/inbound-email/settings.ts)" },
  { flag: "PAPYRUS_ENABLE_SLACK", needs: [], why: "" },
  { flag: "PAPYRUS_ENABLE_STORAGE_BACKUPS", needs: [], why: "" },
];

const MCP_REDIRECT_HOST_PATTERN = /^[a-z0-9.-]+$/;
const MCP_LOOPBACK_HOSTS = ["127.0.0.1", "[::1]", "localhost"];

/** An exact redirect URI: HTTPS, or HTTP on loopback; no wildcard, credentials or fragment (the same rule as lib/mcp/oauth-clients.ts). */
function assertMcpRedirect(value: unknown, field: string): void {
  if (typeof value !== "string" || value === "") fail(field, `must be a non-empty string, got ${JSON.stringify(value)}`);
  if (value.includes("*")) fail(field, `must be an exact redirect URI; wildcards are not allowed, got ${JSON.stringify(value)}`);
  let url: URL;
  try { url = new URL(value); } catch { fail(field, `must be an absolute URL, got ${JSON.stringify(value)}`); }
  if (url.protocol !== "https:" && !(url.protocol === "http:" && MCP_LOOPBACK_HOSTS.includes(url.hostname))) {
    fail(field, `must be an HTTPS URL, or HTTP on a loopback host (127.0.0.1, [::1], localhost), got ${JSON.stringify(value)}`);
  }
  if (url.hostname !== "[::1]" && !MCP_REDIRECT_HOST_PATTERN.test(url.hostname)) fail(field, `has an unsupported host, got ${JSON.stringify(value)}`);
  if (url.username || url.password || url.hash) fail(field, `must not carry credentials or a fragment, got ${JSON.stringify(value)}`);
}

function parseMcp(value: unknown): McpConfig | undefined {
  if (value === undefined) return undefined;
  const record = requireObject(value, "cms.mcp");
  if ("unifiedTools" in record) fail("cms.mcp.unifiedTools", REMOVED_UNIFIED_TOOLS);
  rejectUnknownKeys(record, ["enabled", "oauthClients", "apps", "referenceSingleTenant", "renewableStaff", "splitReader"], "cms.mcp");
  if (typeof record.enabled !== "boolean") fail("cms.mcp.enabled", `must be a boolean, got ${JSON.stringify(record.enabled)}`);
  for (const flag of ["apps", "referenceSingleTenant", "renewableStaff", "splitReader"] as const) {
    if (record[flag] !== undefined && typeof record[flag] !== "boolean") fail(`cms.mcp.${flag}`, `must be a boolean, got ${JSON.stringify(record[flag])}`);
  }
  const clients = record.oauthClients === undefined ? {} : requireObject(record.oauthClients, "cms.mcp.oauthClients");
  const oauthClients: Record<string, string[]> = {};
  for (const [clientId, redirects] of Object.entries(clients)) {
    const field = `cms.mcp.oauthClients[${JSON.stringify(clientId)}]`;
    if (clientId.trim() === "") fail("cms.mcp.oauthClients", "client IDs must be non-empty");
    if (!Array.isArray(redirects) || redirects.length === 0) fail(field, "must be a non-empty array of exact redirect URIs");
    redirects.forEach((redirect, index) => assertMcpRedirect(redirect, `${field}[${index}]`));
    oauthClients[clientId] = redirects as string[];
  }
  if (record.enabled && Object.keys(oauthClients).length === 0) {
    fail("cms.mcp.oauthClients", "needs at least one registered client when cms.mcp.enabled is true: without one MCP stays unavailable");
  }
  if (record.renewableStaff === true && !record.enabled) {
    fail("cms.mcp.renewableStaff", "needs cms.mcp.enabled: renewable staff access is part of the MCP service, and enabling it alone would leave a Cognito client with nothing using it");
  }
  if (record.splitReader === true && !record.enabled) {
    fail("cms.mcp.splitReader", "needs cms.mcp.enabled: split-origin reader sign-in is part of the MCP service");
  }
  return { enabled: record.enabled, oauthClients, apps: record.apps as boolean | undefined, referenceSingleTenant: record.referenceSingleTenant as boolean | undefined, renewableStaff: record.renewableStaff as boolean | undefined, splitReader: record.splitReader as boolean | undefined };
}

function assertOptionalFeatures(environment: Record<string, string>): void {
  for (const { flag, needs, why } of OPTIONAL_FEATURES) {
    const value = environment[flag];
    if (value === undefined) continue;
    if (value !== "true" && value !== "false") fail(`cms.environment.${flag}`, `must be the string "true" or "false", got ${JSON.stringify(value)}`);
    if (value !== "true") continue;
    const missing = needs.filter((name) => (environment[name] ?? "").trim() === "");
    if (missing.length > 0) {
      fail(`cms.environment.${flag}`, `is "true" but ${missing.join(", ")} ${missing.length === 1 ? "is" : "are"} missing from cms.environment: ${why}. Add ${missing.length === 1 ? "it" : "them"} or set the flag to "false"`);
    }
  }
}

export function parseSiteConfig(raw: unknown, environment: Record<string, string | undefined> = process.env): AmplifyAppShellSiteConfig {
  const record = requireObject(raw, "site");
  rejectUnknownKeys(
    record,
    ["siteId", "repository", "repositoryAccessTokenSecretArn", "brand", "frontend", "hostedZoneId", "stackName", "aws", "cms", "email", "reader", "papyrusVersion", "storagePreviewPrefix", "chat", "knowledgeRun", "autoDeploy", "costAccounting", "ci", "github"],
    "site",
  );

  const siteId = requireString(record.siteId, "siteId", SITE_ID_PATTERN, "kebab-case");
  const repository = requireString(record.repository, "repository", REPOSITORY_PATTERN, "https://github.com/<org>/<repo>");
  const repositoryAccessTokenSecretArn = record.repositoryAccessTokenSecretArn === undefined
    ? undefined
    : requireString(record.repositoryAccessTokenSecretArn, "repositoryAccessTokenSecretArn", SECRETS_MANAGER_SECRET_ARN_PATTERN, "Secrets Manager secret ARN");
  const brand = requireString(record.brand, "brand");
  const frontend = requireString(record.frontend, "frontend");
  if (frontend !== "pretext" && frontend !== "markus-static") {
    fail("frontend", `must be "pretext" or "markus-static", got ${JSON.stringify(frontend)}`);
  }
  const hostedZoneId = optionalString(record.hostedZoneId, "hostedZoneId", HOSTED_ZONE_ID_PATTERN, "Route 53 zone id");
  const stackName = optionalString(record.stackName, "stackName", STACK_NAME_PATTERN, "CloudFormation stack name");
  const aws = parseAws(record.aws);
  const papyrusVersion = requireString(record.papyrusVersion, "papyrusVersion", PAPYRUS_VERSION_PATTERN, "exact version such as 1.0.0 or 1.0.0-next.1");
  const storagePreviewPrefix = optionalString(record.storagePreviewPrefix, "storagePreviewPrefix", /^[A-Za-z0-9._-]+\/$/, "must end with /");

  const cms = record.cms === undefined && frontend === "markus-static" ? undefined : parseCms(record.cms, environment);

  let reader: AmplifyAppShellSiteConfig["reader"];
  if (record.reader !== undefined) {
    if (frontend !== "markus-static") fail("reader", `is only allowed when frontend is "markus-static"`);
    const readerRecord = requireObject(record.reader, "reader");
    rejectUnknownKeys(readerRecord, ["appName", "domainName", "domainPrefixes", "branchName", "buildCommand", "baseDirectory", "environment", "redirects", "customHeaders", "preBuildCommands", "skipContentExport"], "reader");
    if (readerRecord.skipContentExport !== undefined && typeof readerRecord.skipContentExport !== "boolean") {
      fail("reader.skipContentExport", `must be a boolean, got ${JSON.stringify(readerRecord.skipContentExport)}`);
    }
    reader = {
      appName: optionalString(readerRecord.appName, "reader.appName", APP_NAME_PATTERN),
      domainName: optionalString(readerRecord.domainName, "reader.domainName", HOST_NAME_PATTERN, "host name"),
      branchName: optionalString(readerRecord.branchName, "reader.branchName", BRANCH_NAME_PATTERN),
      buildCommand: requireString(readerRecord.buildCommand, "reader.buildCommand"),
      baseDirectory: requireString(readerRecord.baseDirectory, "reader.baseDirectory"),
      environment: readerRecord.environment === undefined ? undefined : requireStringRecord(readerRecord.environment, "reader.environment"),
      domainPrefixes: parseReaderDomainPrefixes(readerRecord.domainPrefixes),
      redirects: parseReaderRedirects(readerRecord.redirects),
      customHeaders: parseReaderCustomHeaders(readerRecord.customHeaders),
      preBuildCommands: parseReaderPreBuildCommands(readerRecord.preBuildCommands),
      skipContentExport: readerRecord.skipContentExport as boolean | undefined,
    };
    if (reader.domainPrefixes && !reader.domainName) fail("reader.domainPrefixes", "requires reader.domainName");
  } else if (frontend === "markus-static" && cms === undefined) {
    fail("reader", `is required when frontend is "markus-static" and there is no cms section`);
  }
  if (cms?.stagingPreview !== undefined && frontend !== "markus-static") {
    fail("cms.stagingPreview", `is only allowed when frontend is "markus-static"`);
  }
  if (cms?.stagingPreview !== undefined && cms.staging === false) {
    fail("cms.stagingPreview", "must not be set when cms.staging is false");
  }

  const autoDeploy = record.autoDeploy ?? true;
  if (typeof autoDeploy !== "boolean") fail("autoDeploy", "must be a boolean");

  const costAccounting = record.costAccounting ?? true;
  if (typeof costAccounting !== "boolean") fail("costAccounting", "must be a boolean");

  const ci = parseCi(record.ci, autoDeploy as boolean);

  let github: AmplifyAppShellSiteConfig["github"];
  if (record.github !== undefined) {
    if (cms === undefined) fail("github", "requires cms (the CI role is scoped to the CMS app)");
    const githubRecord = requireObject(record.github, "github");
    rejectUnknownKeys(githubRecord, ["owner", "repo", "branches", "ciCanDeployInfra", "ownerId", "repoId"], "github");
    const owner = requireString(githubRecord.owner, "github.owner", GITHUB_OWNER_PATTERN, "plain GitHub login");
    const repo = requireString(githubRecord.repo, "github.repo", GITHUB_REPO_PATTERN);
    if (repository !== `https://github.com/${owner}/${repo}`) {
      fail("github", `owner/repo must match repository ${repository}`);
    }
    let branches = cms?.staging === false ? DEFAULT_CI_BRANCHES.filter((branch) => branch !== "staging") : DEFAULT_CI_BRANCHES;
    if (githubRecord.branches !== undefined) {
      if (!Array.isArray(githubRecord.branches) || githubRecord.branches.length === 0) {
        fail("github.branches", "must be a non-empty array of branch names");
      }
      branches = (githubRecord.branches as unknown[]).map((branch, index) => {
        if (typeof branch === "string" && /[*?]/.test(branch)) {
          fail(`github.branches[${index}]`, `must not contain wildcards: ${JSON.stringify(branch)}`);
        }
        return requireString(branch, `github.branches[${index}]`, BRANCH_NAME_PATTERN);
      });
    }
    const ciCanDeployInfra = githubRecord.ciCanDeployInfra ?? false;
    if (typeof ciCanDeployInfra !== "boolean") fail("github.ciCanDeployInfra", "must be a boolean");
    const optionalId = (value: unknown, name: string): number | undefined => {
      if (value === undefined) return undefined;
      if (typeof value !== "number" || !Number.isSafeInteger(value) || value <= 0) fail(name, "must be a positive integer (GitHub numeric id)");
      return value as number;
    };
    const ownerId = optionalId(githubRecord.ownerId, "github.ownerId");
    const repoId = optionalId(githubRecord.repoId, "github.repoId");
    if ((ownerId === undefined) !== (repoId === undefined)) fail("github", "ownerId and repoId must be set together");
    github = { owner, repo, branches, ciCanDeployInfra: ciCanDeployInfra as boolean, ...(ownerId !== undefined ? { ownerId, repoId } : {}) };
  }

  const chat = parseChat(record.chat, cms);

  const hasDomain = cms?.domainName !== undefined || reader?.domainName !== undefined;
  if (!hasDomain && hostedZoneId !== undefined) {
    fail("hostedZoneId", "is only allowed when cms.domainName or reader.domainName is set");
  }

  const config: AmplifyAppShellSiteConfig = {
    siteId,
    repository,
    repositoryAccessTokenSecretArn,
    brand,
    frontend,
    hostedZoneId,
    stackName,
    aws,
    cms,
    email: parseCloudEmail(record.email, cms !== undefined, siteId),
    reader,
    papyrusVersion,
    storagePreviewPrefix,
    ...(chat ? { chat } : {}),
    autoDeploy: autoDeploy as boolean,
    costAccounting: costAccounting as boolean,
    ...(ci ? { ci } : {}),
    github,
    ...(record.knowledgeRun !== undefined ? { knowledgeRun: record.knowledgeRun } : {}),
  };

  if (hasCmsApp(config)) validateOauthRedirectUrls(config);

  return config;
}

/** Environment variable that names the AWS account a site deploys to, so `infra/site.json` need not carry it. */
export const AWS_ACCOUNT_ID_ENVIRONMENT_VARIABLE = "PAPYRUS_AWS_ACCOUNT_ID";
/** Environment variable that replaces `cms.prospectusAccountsApiStageArn`, so the ARN need not live in Git. */
export const PROSPECTUS_ACCOUNTS_API_STAGE_ARN_ENVIRONMENT_VARIABLE = "PAPYRUS_PROSPECTUS_ACCOUNTS_API_STAGE_ARN";

/** Environment variable that names the site's Route 53 hosted zone, so `infra/site.json` need not carry the zone id (the backend reads the same name). */
export const HOSTED_ZONE_ID_ENVIRONMENT_VARIABLE = "PAPYRUS_ROUTE53_HOSTED_ZONE_ID";

/**
 * The hosted zone id from the deploy environment (`PAPYRUS_ROUTE53_HOSTED_ZONE_ID`), or undefined. The app shell itself never needs the id (Amplify
 * finds the zone of a domain by name); it hands the value to the Amplify branches, so the backend build can write the certificate and alias records of
 * `publication.distribution.acm` in that zone. The backend stops, naming this variable, when it needs a zone and has none. A `hostedZoneId` literal in
 * `infra/site.json` is still accepted (existing sites keep their templates) but no site has to write one. A value that is not a zone id is an error.
 */
export function hostedZoneIdFromEnvironment(environment: Record<string, string | undefined> = process.env): string | undefined {
  const value = environment[HOSTED_ZONE_ID_ENVIRONMENT_VARIABLE]?.trim();
  if (!value) return undefined;
  if (!HOSTED_ZONE_ID_PATTERN.test(value)) {
    throw new Error(`${HOSTED_ZONE_ID_ENVIRONMENT_VARIABLE} must be a Route 53 hosted zone id (Z followed by capital letters and digits)`);
  }
  return value;
}

/**
 * The account a site deploys to: `PAPYRUS_AWS_ACCOUNT_ID` when set, otherwise the `aws.accountId` literal of
 * `infra/site.json` (still honoured so existing sites keep deploying), otherwise undefined. An environment value
 * that is not a 12-digit account id is an error rather than something to guess around.
 */
export function resolveAwsAccountId(
  aws: SiteAwsConfig | undefined,
  environment: Record<string, string | undefined> = process.env,
): string | undefined {
  const fromEnvironment = environment[AWS_ACCOUNT_ID_ENVIRONMENT_VARIABLE]?.trim();
  if (fromEnvironment) {
    if (!/^\d{12}$/.test(fromEnvironment)) {
      throw new Error(`${AWS_ACCOUNT_ID_ENVIRONMENT_VARIABLE} must be a 12-digit AWS account id`);
    }
    return fromEnvironment;
  }
  return aws?.accountId || undefined;
}

/**
 * The CDK environment for a site's app-shell stack, taken only from the deploy environment
 * (`PAPYRUS_AWS_ACCOUNT_ID`) or the site's own `aws` block. There is deliberately no default account: a deploy
 * that guesses an account can land in, or fail against, the wrong one.
 */
export function resolveDeployEnvironment(
  config: Pick<AmplifyAppShellSiteConfig, "siteId" | "aws">,
  environment: Record<string, string | undefined> = process.env,
): { account: string; region: string } {
  const account = resolveAwsAccountId(config.aws, environment);
  const region = config.aws?.region;
  const missing = [account ? "" : `${AWS_ACCOUNT_ID_ENVIRONMENT_VARIABLE} (or aws.accountId)`, region ? "" : "aws.region"].filter(Boolean);
  if (!account || !region) {
    throw new Error(
      `site "${config.siteId}" does not say where it deploys: set ${missing.join(" and ")}, e.g. ${AWS_ACCOUNT_ID_ENVIRONMENT_VARIABLE}=<12-digit account> in the environment and "aws": { "region": "us-east-1" } in its site.json. No account is assumed.`,
    );
  }
  return { account, region };
}
