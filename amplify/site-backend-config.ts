import type { PluginRequest } from "./plugins/types";
import { validateHeadersConfig, type PapyrusPublicationHeadersConfig } from "./publication/reader-security-headers";
import { isSharedTier, type SharedTier } from "./shared-stack/names";

/**
 * Per-site backend configuration: the argument of `defineSiteBackend(site)`.
 * Config is passed in; the environment is only a fallback so Papyrus's own
 * `amplify/backend.ts` keeps its current behaviour.
 */
export type PapyrusAuthConfig = {
  /** OAuth callback/logout URLs for Google sign-in (ignored when Google is disabled). */
  redirectUrls?: string[];
  disableGoogleOAuth?: boolean;
  /**
   * Public newsroom path prefix for sign-in return URLs. Default `/newsroom`;
   * `""` on a CMS-only host where the newsroom is the root. Filled from the
   * active brand's `newsroomBasePath` by `defineSiteBackend` when unset.
   */
  newsroomBasePath?: string;
  /** Desired Cognito hosted-UI domain prefix. Only applied when `applyCognitoDomainPrefix` is true. */
  cognitoDomainPrefix?: string;
  /**
   * Opt in to the prefix. Off by default because changing a live pool's
   * domain replaces it and changes the Google redirect URI.
   */
  applyCognitoDomainPrefix?: boolean;
};

export type S3ProjectionDistributionConfig = {
  create: boolean;
  aliases?: string[];
  certificateArn?: string;
  /**
   * The hosted zone that validates the certificate and holds the alias records. `hostedZoneId` is optional and should be left out: a zone id is an AWS
   * resource id, which does not belong in Git. Without it the synth reads PAPYRUS_ROUTE53_HOSTED_ZONE_ID (the app shell sets it on the Amplify branches
   * from the deploy environment) and stops, naming that variable, when it is not set. `hostedZoneName` is the zone's domain, for example `cms.domainName`.
   */
  acm?: { hostedZoneId?: string; hostedZoneName: string };
  /**
   * Write an A and an AAAA alias record for every alias, in the `acm` hosted zone, pointing at this distribution. Needs `acm` and aliases.
   * An alias whose record already exists in the zone (an Amplify domain association still holds it) makes the deploy fail: release the host first.
   */
  dnsRecords?: boolean;
  /**
   * Answer a request for `www.<host>` with a 301 to `https://<host>` (path and query kept), at the edge. Needs aliases that list both `<host>` and `www.<host>`.
   */
  wwwRedirect?: boolean;
  /**
   * The origin readers use when this distribution is the origin behind another site's CDN, for example `https://dataparade.io` when that site's
   * CloudFront forwards `/articles*` here. The projection then names this origin (canonical links, Open Graph URLs, feeds, the sitemap) and treats it as
   * production when it equals `site.productionUrl`. Without it the public origin is the first alias, else the distribution's own domain name.
   */
  publicOrigin?: string;
};

export type PapyrusPublicationCacheConfig = {
  /** Shared-cache lifetime (seconds) of projected HTML. Default 300 with targeted invalidation, 60 with `invalidation: "off"`. */
  htmlSMaxAgeSeconds?: number;
  /** `targeted` (default): purge exactly the written paths after each projection. `off`: rely on the short lifetime alone. */
  invalidation?: "targeted" | "off" | "all";
  /** Most paths one explicit page-refresh call may invalidate (default 25). A larger call is refused unless the caller names `--force-paths N`. */
  maxInvalidationPaths?: number;
  /**
   * Site-key prefixes (each ends in `/`, for example `conversations/`) whose pages are live: a forum cannot work behind an edge that keeps a page for minutes.
   * Every page and Markdown twin under a prefix is stored with `liveSMaxAgeSeconds` and no stale-while-revalidate. Needs no invalidation.
   */
  livePrefixes?: string[];
  /** Shared-cache lifetime (seconds) of the pages under `livePrefixes` (default 5). */
  liveSMaxAgeSeconds?: number;
};

export const MAXIMUM_HTML_S_MAXAGE_SECONDS = 86400;
/** The live lifetime is a few seconds by intent; a larger value is `htmlSMaxAgeSeconds` with extra steps. */
export const MAXIMUM_LIVE_S_MAXAGE_SECONDS = 60;

export type PapyrusMonitoringConfig = {
  /** Existing shared Monitoring partition that stores this site's private email receipts. */
  emailMonitorId?: string;
};

/**
 * The always-on agents of this site (docs/design/always-on-agents-architecture.md).
 */
export type PapyrusAgentsConfig = {
  /**
   * The NAME of the SSM SecureString parameter that holds the model (OpenAI) key for runs the site's change feeds start, for example
   * `/papyrus/shipped/openai-api-key`. A name is not a secret: the key's value is never read, printed or stored by the deploy. The feeds put this name on each wake; the
   * procedure runner reads the parameter with its own role, which names each parameter it may read in `infra/procedures/papyrus-procedure-runner.yaml`. Unset: a feed's runs
   * carry no key and fail closed with "The run has no model key" (there is no fallback key).
   */
  openAiKeyParameter?: string;
};

/** The same pattern the runner holds a request's parameter name to (`procedure_runner.SSM_PARAMETER`), and no trailing slash: a name, not a path. */
const AGENT_KEY_PARAMETER_PATTERN = /^\/[A-Za-z0-9_.\/-]{0,998}[A-Za-z0-9_.-]$/;

export function validateAgentsConfig(agents: unknown): string[] {
  if (agents === undefined) return [];
  if (typeof agents !== "object" || agents === null || Array.isArray(agents)) return ["agents must be an object"];
  const config = agents as { openAiKeyParameter?: unknown };
  if (config.openAiKeyParameter !== undefined
    && (typeof config.openAiKeyParameter !== "string" || !AGENT_KEY_PARAMETER_PATTERN.test(config.openAiKeyParameter))) {
    return ["agents.openAiKeyParameter must be an SSM parameter name that starts with '/' (for example /papyrus/shipped/openai-api-key), not a key"];
  }
  return [];
}

export function assertValidAgentsConfig(agents: unknown): void {
  const problems = validateAgentsConfig(agents);
  if (problems.length > 0) throw new Error(`Invalid backend.agents: ${problems.join("; ")}`);
}

const MONITOR_ID_PATTERN = /^[a-z0-9][a-z0-9-]{0,62}$/;

export function validateMonitoringConfig(monitoring: unknown): string[] {
  if (monitoring === undefined) return [];
  if (typeof monitoring !== "object" || monitoring === null || Array.isArray(monitoring)) {
    return ["monitoring must be an object"];
  }
  const config = monitoring as { emailMonitorId?: unknown };
  if (config.emailMonitorId !== undefined
    && (typeof config.emailMonitorId !== "string" || !MONITOR_ID_PATTERN.test(config.emailMonitorId))) {
    return ["monitoring.emailMonitorId must be a lowercase monitor id (1-63 letters, digits, or hyphens)"];
  }
  return [];
}

export function assertValidMonitoringConfig(monitoring: unknown): void {
  const problems = validateMonitoringConfig(monitoring);
  if (problems.length > 0) throw new Error(`Invalid backend.monitoring: ${problems.join("; ")}`);
}

export type PapyrusPublicationConfig = {
  kind: "s3-projection";
  /** Site repo path (relative, `.py`) of the SiteProjector bundled into content-actions as `site_projector`. */
  projector?: string;
  /** Site repo directory (relative) bundled into content-actions as `site_static/`. */
  staticDir?: string;
  /** Existing CloudFront distribution that reads the site bucket through OAC. */
  edgeDistributionArn?: string;
  /** Response headers of the reader pages and machine files: extra frame ancestors (the newsroom), extra content policy hosts, and report-only or enforce. */
  headers?: PapyrusPublicationHeadersConfig;
  /** Edge cache lifetime of projected HTML and whether each projection purges the edge. */
  cache?: PapyrusPublicationCacheConfig;
  /** Create the distribution (and optionally its certificate) in the site backend. Default: not created. */
  distribution?: S3ProjectionDistributionConfig;
  /** Default true: the site bucket is retained when the stack is deleted. `false` destroys it and its objects. */
  retainBucketOnDelete?: boolean;
  /**
   * Re-project every published page after each backend deploy, so a theme or code change reaches the
   * site without a manual `papyrus system pages project --all`. Default: true for the publication a
   * Markus site gets when it sets none, false when `publication` is written out in the site config.
   */
  reprojectOnDeploy?: boolean;
  /**
   * The publication's IANA time zone ("America/New_York"). Setting it turns scheduled publishing on (docs/scheduled-publishing.md): editors pick a time in this zone,
   * only the UTC instant is stored, and the deploy wires the Scheduler role, dead letter queue and alarm. Needs the S3 projection publication.
   */
  timeZone?: string;
};

const CLOUDFRONT_DISTRIBUTION_ARN = /^arn:aws[a-z-]*:cloudfront::\d{12}:distribution\/[A-Z0-9]+$/;

function isLivePrefix(value: unknown): boolean {
  return typeof value === "string" && value.length > 1 && value.endsWith("/") && !value.startsWith("/") && !value.includes(",") && !value.split("/").includes("..");
}

function isRelativePathWithoutParentSegments(value: string): boolean {
  if (value === "" || value.startsWith("/") || value.includes("\\")) return false;
  return !value.split("/").includes("..");
}

/** An IANA zone name the runtime knows ("America/New_York"); the Python side reads times in it. */
export function isIanaTimeZone(name: unknown): boolean {
  if (typeof name !== "string" || !/^[A-Za-z_]+(\/[A-Za-z0-9_+-]+)+$|^UTC$/.test(name)) return false;
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: name });
    return true;
  } catch {
    return false;
  }
}

export function validatePublicationConfig(publication: unknown): string[] {
  const problems: string[] = [];
  if (typeof publication !== "object" || publication === null) {
    return ["publication must be an object"];
  }
  const config = publication as Partial<PapyrusPublicationConfig> & { kind?: unknown };
  if (config.kind !== "s3-projection") {
    problems.push(`publication.kind must be "s3-projection" (got ${JSON.stringify(config.kind)})`);
  }
  if (config.projector !== undefined) {
    if (typeof config.projector !== "string" || !isRelativePathWithoutParentSegments(config.projector) || !config.projector.endsWith(".py")) {
      problems.push("publication.projector must be a relative .py path without '..'");
    }
  }
  if (config.staticDir !== undefined) {
    if (typeof config.staticDir !== "string" || !isRelativePathWithoutParentSegments(config.staticDir)) {
      problems.push("publication.staticDir must be a relative path without '..'");
    }
  }
  if (config.edgeDistributionArn !== undefined && !CLOUDFRONT_DISTRIBUTION_ARN.test(config.edgeDistributionArn)) {
    problems.push("publication.edgeDistributionArn must be a CloudFront distribution ARN (arn:aws:cloudfront::<account>:distribution/<id>)");
  }
  if (config.timeZone !== undefined && !isIanaTimeZone(config.timeZone)) {
    problems.push("publication.timeZone must be an IANA time zone name such as America/New_York");
  }
  if (config.reprojectOnDeploy !== undefined && typeof config.reprojectOnDeploy !== "boolean") {
    problems.push("publication.reprojectOnDeploy must be a boolean");
  }
  const cache = config.cache;
  if (cache !== undefined) {
    const lifetime = cache.htmlSMaxAgeSeconds;
    if (lifetime !== undefined && (!Number.isInteger(lifetime) || lifetime < 0 || lifetime > MAXIMUM_HTML_S_MAXAGE_SECONDS)) {
      problems.push(`publication.cache.htmlSMaxAgeSeconds must be an integer from 0 to ${MAXIMUM_HTML_S_MAXAGE_SECONDS}`);
    }
    const liveLifetime = cache.liveSMaxAgeSeconds;
    if (liveLifetime !== undefined && (!Number.isInteger(liveLifetime) || liveLifetime < 0 || liveLifetime > MAXIMUM_LIVE_S_MAXAGE_SECONDS)) {
      problems.push(`publication.cache.liveSMaxAgeSeconds must be an integer from 0 to ${MAXIMUM_LIVE_S_MAXAGE_SECONDS}`);
    }
    if (cache.livePrefixes !== undefined) {
      const prefixes = cache.livePrefixes;
      if (!Array.isArray(prefixes) || prefixes.length === 0 || !prefixes.every(isLivePrefix)) {
        problems.push("publication.cache.livePrefixes must be a non-empty list of site-key prefixes that end in '/' (for example \"conversations/\"), with no leading '/', no '..' and no ','");
      }
    } else if (liveLifetime !== undefined) {
      problems.push("publication.cache.liveSMaxAgeSeconds needs publication.cache.livePrefixes");
    }
    for (const name of ["maxInvalidationPaths"] as const) {
      const value = cache[name];
      if (value !== undefined && (!Number.isInteger(value) || value < 1)) problems.push(`publication.cache.${name} must be a positive integer`);
    }
    if (cache.invalidation !== undefined && cache.invalidation !== "targeted" && cache.invalidation !== "off" && cache.invalidation !== "all") {
      problems.push('publication.cache.invalidation must be "targeted" (the default), "off" or "all" (billable, discouraged)');
    }
  }
  problems.push(...validateHeadersConfig(config.headers));
  const distribution = config.distribution;
  if (distribution !== undefined) {
    if (config.edgeDistributionArn !== undefined && distribution.create === true) {
      problems.push("publication.edgeDistributionArn and publication.distribution.create are mutually exclusive");
    }
    const aliases = distribution.aliases ?? [];
    if (aliases.length > 0 && distribution.create !== true) {
      problems.push("publication.distribution.aliases require distribution.create to be true");
    }
    if (aliases.length > 0 && !distribution.certificateArn && !distribution.acm) {
      problems.push("publication.distribution.aliases require certificateArn or acm");
    }
    if (distribution.acm !== undefined && !distribution.acm.hostedZoneName) {
      problems.push("publication.distribution.acm requires hostedZoneName (hostedZoneId is optional; leave it out and set PAPYRUS_ROUTE53_HOSTED_ZONE_ID)");
    }
    if (distribution.dnsRecords !== undefined && typeof distribution.dnsRecords !== "boolean") {
      problems.push("publication.distribution.dnsRecords must be a boolean");
    }
    if (distribution.dnsRecords === true && (distribution.acm === undefined || aliases.length === 0)) {
      problems.push("publication.distribution.dnsRecords requires acm (the hosted zone) and aliases");
    }
    if (distribution.wwwRedirect !== undefined && typeof distribution.wwwRedirect !== "boolean") {
      problems.push("publication.distribution.wwwRedirect must be a boolean");
    }
    if (distribution.publicOrigin !== undefined && !isHttpsOrigin(distribution.publicOrigin)) {
      problems.push("publication.distribution.publicOrigin must be an https origin with no path, for example \"https://example.org\"");
    }
    if (distribution.publicOrigin !== undefined && distribution.create !== true) {
      problems.push("publication.distribution.publicOrigin requires distribution.create to be true");
    }
    if (distribution.wwwRedirect === true) {
      const hasPair = aliases.some((alias) => alias.startsWith("www.") && aliases.includes(alias.slice(4)));
      if (!hasPair) problems.push("publication.distribution.wwwRedirect requires aliases that list both <host> and www.<host>");
    }
  }
  return problems;
}

export function assertValidPublicationConfig(publication: unknown): void {
  const problems = validatePublicationConfig(publication);
  if (problems.length > 0) throw new Error(`Invalid backend.publication: ${problems.join("; ")}`);
}

/**
 * Tenancy mode (docs/multi-tenancy.md). `dedicated` (the default) is one stack per site, exactly as every site has been.
 * `shared` is one stack serving several tenants. The mode reaches functions as PAPYRUS_TENANCY_MODE, which only the
 * helpers `papyrus_content.tenancy` (Python) and `lib/tenant-keys.ts` (TypeScript) may read.
 */
export type PapyrusTenancyMode = "dedicated" | "shared";
/** `tier` names which shared stack this backend is (docs/shared-stack.md); required with mode "shared", refused without it. */
export type PapyrusTenancyConfig = { mode?: PapyrusTenancyMode; tier?: SharedTier };

export const TENANCY_MODE_ENVIRONMENT_VARIABLE = "PAPYRUS_TENANCY_MODE";

export function validateTenancyConfig(tenancy: unknown): string[] {
  if (tenancy === undefined) return [];
  if (typeof tenancy !== "object" || tenancy === null || Array.isArray(tenancy)) return ["tenancy must be an object"];
  const { mode, tier } = tenancy as { mode?: unknown; tier?: unknown };
  if (mode !== undefined && mode !== "dedicated" && mode !== "shared") {
    return [`tenancy.mode must be "dedicated" or "shared" (got ${JSON.stringify(mode)})`];
  }
  if (mode === "shared" && !isSharedTier(tier)) {
    return [`tenancy.tier must be "production" or "staging" for a shared stack (got ${JSON.stringify(tier)})`];
  }
  if (mode !== "shared" && tier !== undefined) return ["tenancy.tier is only for tenancy.mode \"shared\""];
  return [];
}

export function assertValidTenancyConfig(tenancy: unknown): void {
  const problems = validateTenancyConfig(tenancy);
  if (problems.length > 0) throw new Error(`Invalid backend.tenancy: ${problems.join("; ")}`);
}

export function resolveTenancyMode(tenancy: PapyrusTenancyConfig | undefined): PapyrusTenancyMode {
  return tenancy?.mode === "shared" ? "shared" : "dedicated";
}

/**
 * Environment every function gets. Dedicated sets nothing (an unset variable means dedicated), so a site
 * without a tenancy setting synthesises the template it always did.
 */
export function tenancyFunctionEnvironment(mode: PapyrusTenancyMode): Record<string, string> {
  return mode === "shared" ? { [TENANCY_MODE_ENVIRONMENT_VARIABLE]: "shared" } : {};
}

export type PapyrusSiteBackendConfig = {
  /** One synth-time switch: `{ mode: "dedicated" | "shared" }`. Default dedicated; see `PapyrusTenancyMode`. */
  tenancy?: PapyrusTenancyConfig;
  /** Brand id; namespaces account-global resources (S3 Vectors index name). */
  brandId?: string;
  /**
   * Amplify app id whose `main` branch is this site's production pipeline.
   * Owns the account-global resources (SES rule set, backup vault, legacy
   * S3 Vectors index name). Unset for sandbox/scratch/new sites.
   */
  productionAppId?: string;
  auth?: PapyrusAuthConfig;
  /** Shared Monitoring partition used by private email intake for this publication. */
  monitoring?: PapyrusMonitoringConfig;
  /** The site's always-on agents: today the name of the SSM parameter holding the model key their runs use. */
  agents?: PapyrusAgentsConfig;
  /**
   * Maximum number of data model nested stacks CloudFormation creates at once.
   * Stacks are chained in waves of this size so a new AWS account is not hit
   * with every AppSync CreateResolver call in parallel (429). Only adds
   * DependsOn ordering; no resource changes. Default 12; 0 turns it off.
   */
  resolverWaveSize?: number;
  /**
   * Optional model groups to leave out of the data API (see `OPTIONAL_MODEL_GROUPS`; today `editions`).
   * CloudFormation allows 2,500 resources per stack operation, nested stacks included, and a fresh create of the full
   * model set exceeds it. Deploy a new site once with a group excluded, then remove the exclusion and deploy again:
   * the second deploy is an ordinary update that adds the models.
   */
  excludeModelGroups?: string[];
  /** Static reader app (Markus-static sites) that a publish rebuilds through IAM `amplify:StartJob`. */
  reader?: { amplifyAppId: string; branchName?: string };
  /** Lets the newsroom start the `staging` branch build of this CMS app. */
  stagingBuild?: { enabled: boolean };
  /** Base URL of a Pretext reader whose `/api/revalidate` a publish calls (authenticated by the SSM secret named in branch variable `PAPYRUS_REVALIDATE_SECRET_PARAMETER`). */
  revalidateBaseUrl?: string;
  /**
   * CloudFront distribution ids (same account) in front of that reader. After a publish refreshes the reader's
   * cache, content-actions invalidates the revalidated paths on each of them. Needs `revalidateBaseUrl`.
   */
  revalidateDistributionIds?: string[];
  /**
   * SES receipt options for a site that is not the legacy p.apyr.us backend.
   * By default the site gets its own brand-named rule set that is never
   * activated by CloudFormation (SES allows one active rule set per account/region).
   */
  inboundEmailSes?: {
    /** Add this site's rule to a rule set another stack owns instead of creating one. */
    existingReceiptRuleSetName?: string;
    /** Let this stack verify the SES domain identity and write its TXT record. Default false: verify once by hand. */
    manageDomainIdentity?: boolean;
  };
  /**
   * Static projection of published pages into an S3 site bucket. Unset: a Markus site without a
   * `reader` gets `{ kind: "s3-projection" }`; any other site gets nothing. `false` opts a Markus
   * site out. See `resolveSitePublication`.
   */
  publication?: PapyrusPublicationConfig | false;
  /**
   * Deploy-time plugins (docs/plugins.md): `["signup"]`, or `[{ name: "signup", forms: ["news"] }]`.
   * Unset: no plugin, and the synthesized backend is exactly what it was before plugins existed.
   */
  plugins?: PluginRequest[];
  /**
   * The public form receiving endpoint every site gets (docs/public-forms.md). It accepts posts only from the site's
   * own public hosts (distribution aliases, reader domain, revalidate URL, sign-in redirect URLs) plus these.
   */
  publicForms?: {
    /** Extra https origins (or http://localhost) allowed to post, for example `https://www.example.org`. */
    allowedOrigins?: string[];
    /** Extra honeypot field names besides `website`. */
    honeypotFields?: string[];
  };
  features?: {
    consoleResponder?: boolean;
    inboundEmail?: boolean;
    slack?: boolean;
    storageBackups?: boolean;
    /** `papyrus login --remote` (docs/cli-login.md). Off unless true or PAPYRUS_ENABLE_CLI_REMOTE_LOGIN=true. */
    cliRemoteLogin?: boolean;
    /** Opt in to the private MCP grant service. */
    mcp?: boolean;
    /** Renewable staff MCP access: adds a distinct MCP agent app client to the site's user pool (docs/mcp.md). Needs `mcp`. Off unless true or PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF=true. */
    mcpRenewableStaff?: boolean;
    /** The CLI signs in on the registered Prospectus federation client (docs/cli-login.md "Which client"). Off unless true or PAPYRUS_ENABLE_CLI_ON_FEDERATION_CLIENT=true. */
    cliOnFederationClient?: boolean;
    /**
     * The always-on agents stack (amplify/agents/stack.ts). On unless false or PAPYRUS_ENABLE_AGENTS=false: the one feature on by default, because every
     * existing site has the stack. A site in an account without the shared procedure runner sets false; its agent definitions still apply, and none can wake.
     */
    agents?: boolean;
  };
};

function isHttpsOrigin(value: unknown): boolean {
  return typeof value === "string" && /^https:\/\/[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/.test(value);
}
