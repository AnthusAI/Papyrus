/**
 * Environment and IAM read grants for the hosted tools function's `papyrus system` reads (PPY-7f1d9e).
 * Pure (no CDK imports) so the grants can be tested without synthesizing, like `rebuild-trigger-settings.ts`.
 *
 * The reads are build jobs (Amplify ListJobs of the site's own branches), the AI spend ledger (two kinds of key of this
 * site's tenant in the shared monitoring table), corpus catalog files (S3 GetObject of each corpus's metadata/catalog.json file in the
 * site bucket) and the deployed configuration. The configuration is a small snapshot in an environment variable, so it
 * needs no grant: this is narrower than the broad read access the epic expected.
 */
import { monitoringViewParameterArn, monitoringViewTableArns, MONITORING_TABLE_PARAMETER } from "../functions/monitoring-view/wire";

export type SiteConfigSnapshot = {
  publication: string;
  tenant: string;
  tenancyMode: string;
  cmsAppId: string;
  branch: string;
  papyrusVersion: string;
  mcp: { referenceDecisions: boolean; storyDrafts: boolean; storyPublishRequests: boolean };
};

export type SystemReadInput = {
  cmsAppId: string;
  cmsBranch: string;
  reader?: { amplifyAppId: string; branchName?: string };
  stagingEnabled: boolean;
  tenant: string;
  siteBucketName: string;
  siteBucketArn: string;
  siteConfig: SiteConfigSnapshot;
};

export type SystemReadSettings = {
  environment: Record<string, string>;
  statements: Array<{ actions: string[]; resources: string[]; conditions?: Record<string, Record<string, string[]>> }>;
};

/** What the snapshot may hold: nothing that is a secret, and small enough to travel in an environment variable. */
export const SITE_CONFIG_MAX_BYTES = 2048;
const SNAPSHOT_KEYS = ["publication", "tenant", "tenancyMode", "cmsAppId", "branch", "papyrusVersion", "mcp"];

export function siteConfigJson(config: SiteConfigSnapshot): string {
  const unknown = Object.keys(config).filter(key => !SNAPSHOT_KEYS.includes(key));
  if (unknown.length > 0) throw new Error(`The site config snapshot holds only ${SNAPSHOT_KEYS.join(", ")}, not ${unknown.join(", ")}`);
  const json = JSON.stringify(config);
  if (Buffer.byteLength(json, "utf8") > SITE_CONFIG_MAX_BYTES) throw new Error(`The site config snapshot is larger than ${SITE_CONFIG_MAX_BYTES} bytes`);
  return json;
}

export function systemReadSettings(input: SystemReadInput & { region: string; account: string }): SystemReadSettings {
  const environment: Record<string, string> = {};
  const statements: SystemReadSettings["statements"] = [];
  const jobs = (appId: string, branch: string) => `arn:aws:amplify:${input.region}:${input.account}:apps/${appId}/branches/${branch}/jobs/*`;
  const jobResources: string[] = [];
  const cmsAppId = input.cmsAppId.trim();
  const cmsBranch = input.cmsBranch.trim();
  if (cmsAppId !== "" && cmsBranch !== "") {
    environment.PAPYRUS_CMS_AMPLIFY_APP_ID = cmsAppId;
    environment.PAPYRUS_CMS_BRANCH = cmsBranch;
    jobResources.push(jobs(cmsAppId, cmsBranch));
  }
  const readerAppId = (input.reader?.amplifyAppId ?? "").trim();
  if (readerAppId !== "") {
    const readerBranch = (input.reader?.branchName ?? "").trim() || "main";
    environment.PAPYRUS_READER_AMPLIFY_APP_ID = readerAppId;
    environment.PAPYRUS_READER_BRANCH = readerBranch;
    jobResources.push(jobs(readerAppId, readerBranch));
  }
  if (input.stagingEnabled && cmsAppId !== "") {
    environment.PAPYRUS_STAGING_BRANCH = "staging";
    jobResources.push(jobs(cmsAppId, "staging"));
  }
  if (jobResources.length > 0) statements.push({ actions: ["amplify:ListJobs"], resources: jobResources });

  const tenant = input.tenant.trim();
  if (tenant !== "") {
    environment.PAPYRUS_TENANT_ID = tenant;
    environment.PAPYRUS_MONITORING_TABLE_PARAMETER = MONITORING_TABLE_PARAMETER;
    statements.push({ actions: ["ssm:GetParameter"], resources: [monitoringViewParameterArn(input.region, input.account)] });
    statements.push({
      actions: ["dynamodb:GetItem"],
      resources: [monitoringViewTableArns(input.region, input.account)[0]],
      conditions: { "ForAllValues:StringLike": { "dynamodb:LeadingKeys": [`SPEND#${tenant}#ai*`, `SPEND#HALT#${tenant}`, "SPEND#HALT#ALL"] } },
    });
  }

  if (input.siteBucketArn !== "" && input.siteBucketName !== "") {
    environment.PAPYRUS_SITE_BUCKET = input.siteBucketName;
    statements.push({ actions: ["s3:GetObject"], resources: [`${input.siteBucketArn}/*/metadata/catalog.json`] });
    // The site's agent policy document, which `procedures runbook show` and `procedures pauses list` read (PPY-7b05f7): only the bodies of the `agents` site document
    // (`tenants/<tenant>/site/agents/<version>.json`), of this site's tenant when it has one, and of the call's tenant on a shared stack (the code reads only the call's own).
    // The catalogue rows are read with the caller's own token, which only an admin holds, before any body is read.
    // The site's list settings (`tenants/<tenant>/site/lists/<version>.json`) are read the same way, by `announcements lists show` and `lists check`: without this grant those commands
    // failed on the hosted MCP tools with a bare site_error while the command line (the person's own credential) read them.
    statements.push({ actions: ["s3:GetObject"], resources: [`${input.siteBucketArn}/tenants/${tenant !== "" ? tenant : "*"}/site/agents/*`, `${input.siteBucketArn}/tenants/${tenant !== "" ? tenant : "*"}/site/lists/*`] });
  }
  environment.PAPYRUS_SITE_CONFIG = siteConfigJson(input.siteConfig);
  return { environment, statements };
}
