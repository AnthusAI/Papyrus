import assert from "node:assert/strict";
import { SITE_CONFIG_MAX_BYTES, siteConfigJson, systemReadSettings, type SiteConfigSnapshot } from "../amplify/mcp-tools/system-read-access";

const config: SiteConfigSnapshot = {
  publication: "news.example", tenant: "news", tenancyMode: "dedicated", cmsAppId: "cms1", branch: "main", papyrusVersion: "1.0.0",
  mcp: { referenceDecisions: false, storyDrafts: true, storyPublishRequests: false },
};
const base = {
  cmsAppId: "cms1", cmsBranch: "main", stagingEnabled: false, tenant: "news", siteBucketName: "site-bucket", siteBucketArn: "arn:aws:s3:::site-bucket",
  siteConfig: config, region: "us-east-1", account: "111122223333",
};

// ListJobs is scoped to the app's branch jobs.
const plain = systemReadSettings(base);
const jobs = plain.statements.find(statement => statement.actions.includes("amplify:ListJobs"))!;
assert.deepEqual(jobs.actions, ["amplify:ListJobs"]);
assert.deepEqual(jobs.resources, ["arn:aws:amplify:us-east-1:111122223333:apps/cms1/branches/main/jobs/*"]);
assert.equal(plain.environment.PAPYRUS_CMS_AMPLIFY_APP_ID, "cms1");
assert.equal(plain.environment.PAPYRUS_CMS_BRANCH, "main");
const withReader = systemReadSettings({ ...base, stagingEnabled: true, reader: { amplifyAppId: "rdr1", branchName: "live" } });
assert.deepEqual(withReader.statements.find(statement => statement.actions.includes("amplify:ListJobs"))!.resources, [
  "arn:aws:amplify:us-east-1:111122223333:apps/cms1/branches/main/jobs/*",
  "arn:aws:amplify:us-east-1:111122223333:apps/rdr1/branches/live/jobs/*",
  "arn:aws:amplify:us-east-1:111122223333:apps/cms1/branches/staging/jobs/*",
]);
assert.equal(withReader.environment.PAPYRUS_STAGING_BRANCH, "staging");
assert.equal(plain.environment.PAPYRUS_STAGING_BRANCH, undefined);

// The ledger grant uses leading keys for this tenant only, and one item read; no Query, no Scan, no write.
const ledger = plain.statements.find(statement => statement.actions.includes("dynamodb:GetItem"))!;
assert.deepEqual(ledger.actions, ["dynamodb:GetItem"]);
assert.equal(ledger.resources.length, 1);
assert.match(ledger.resources[0], /table\/papyrus-monitoring-MonitoringTable-\*$/);
assert.deepEqual(ledger.conditions, { "ForAllValues:StringLike": { "dynamodb:LeadingKeys": ["SPEND#news#ai*", "SPEND#HALT#news", "SPEND#HALT#ALL"] } });
assert.ok(plain.statements.some(statement => statement.actions.includes("ssm:GetParameter") && statement.resources[0].endsWith("/papyrus/monitoring/table-name")));
assert.equal(plain.environment.PAPYRUS_TENANT_ID, "news");

// No ledger grant without a tenant.
const noTenant = systemReadSettings({ ...base, tenant: "" });
assert.equal(noTenant.statements.some(statement => statement.actions.some(action => action.startsWith("dynamodb:") || action.startsWith("ssm:"))), false);
assert.equal(noTenant.environment.PAPYRUS_TENANT_ID, undefined);
assert.equal(noTenant.environment.PAPYRUS_MONITORING_TABLE_PARAMETER, undefined);

// The catalog grant covers only metadata/catalog.json files in the site bucket.
const catalog = plain.statements.find(statement => statement.actions.includes("s3:GetObject") && statement.resources[0].endsWith("catalog.json"))!;
assert.deepEqual(catalog.actions, ["s3:GetObject"]);
assert.deepEqual(catalog.resources, ["arn:aws:s3:::site-bucket/*/metadata/catalog.json"]);
assert.equal(plain.environment.PAPYRUS_SITE_BUCKET, "site-bucket");

// The agent policy grant covers only the bodies of the agents site document: of the site's tenant, or of any tenant on a shared stack (the code reads the call's own).
const policy = plain.statements.find(statement => statement.actions.includes("s3:GetObject") && statement.resources[0].endsWith("/site/agents/*"))!;
assert.deepEqual(policy.resources, ["arn:aws:s3:::site-bucket/tenants/news/site/agents/*", "arn:aws:s3:::site-bucket/tenants/news/site/lists/*"]);
const sharedPolicy = systemReadSettings({ ...base, tenant: "" }).statements.find(statement => statement.resources[0].endsWith("/site/agents/*"))!;
assert.deepEqual(sharedPolicy.resources, ["arn:aws:s3:::site-bucket/tenants/*/site/agents/*", "arn:aws:s3:::site-bucket/tenants/*/site/lists/*"]);

// Nothing else is granted: every action is one of these four reads.
for (const statement of withReader.statements) for (const action of statement.actions) assert.ok(["amplify:ListJobs", "ssm:GetParameter", "dynamodb:GetItem", "s3:GetObject"].includes(action), action);

// The config snapshot stays within 2 KB and holds no secret: it is the whitelisted keys, and the grant for it is none.
const snapshot = JSON.parse(plain.environment.PAPYRUS_SITE_CONFIG);
assert.deepEqual(Object.keys(snapshot).sort(), ["branch", "cmsAppId", "mcp", "papyrusVersion", "publication", "tenancyMode", "tenant"]);
assert.ok(Buffer.byteLength(plain.environment.PAPYRUS_SITE_CONFIG) < SITE_CONFIG_MAX_BYTES);
assert.throws(() => siteConfigJson({ ...config, apiKey: "secret" } as unknown as SiteConfigSnapshot), /holds only/);
assert.throws(() => siteConfigJson({ ...config, publication: "x".repeat(SITE_CONFIG_MAX_BYTES) }), /larger than/);

console.log("mcp system read access ok");
