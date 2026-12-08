import assert from "node:assert/strict";
import { Token } from "aws-cdk-lib";
import {
  deriveKnowledgeVectorIndexName,
  deriveReceiptRuleName,
  deriveReceiptRuleSetName,
  deriveSiteGlobalResourceNames,
  deriveStorageBackupVaultName,
  planInboundEmailSes,
  assertFeaturePrerequisites,
  resolveSiteBackendFeatureFlags,
  sanitizeAwsName,
  type SiteBackendIdentity,
} from "../amplify/site-backend-names";

const legacyAppId = "dbsyytcm9drqa";
const legacyMain: SiteBackendIdentity = {
  brandId: "papyrus",
  amplifyAppId: legacyAppId,
  amplifyBranch: "main",
  productionAppId: legacyAppId,
};
const newSiteMain: SiteBackendIdentity = {
  brandId: "p-apyr-us",
  amplifyAppId: "d2newsiteapp1",
  amplifyBranch: "main",
  productionAppId: "",
};
const otherSiteMain: SiteBackendIdentity = {
  brandId: "pilobol-us",
  amplifyAppId: "d1od6t7lzbwanr",
  amplifyBranch: "main",
  productionAppId: "",
};
const sandbox: SiteBackendIdentity = {
  brandId: "p-apyr-us",
  amplifyAppId: "",
  amplifyBranch: "",
  productionAppId: "",
};
const domain = "p.apyr.us";

assert.equal(sanitizeAwsName("My Site_1!!", 50), "my-site-1");

assert.equal(deriveKnowledgeVectorIndexName(legacyMain), "papyrus-knowledge");
assert.equal(deriveKnowledgeVectorIndexName(newSiteMain), "papyrus-knowledge-p-apyr-us");
assert.equal(deriveReceiptRuleSetName(legacyMain, domain), "papyrus-inbound-p-apyr-us");
assert.equal(deriveReceiptRuleName(legacyMain), undefined);
assert.equal(deriveStorageBackupVaultName(legacyMain), `papyrus-${legacyAppId}-main-media-backup-vault`);

assert.equal(deriveReceiptRuleSetName(newSiteMain, domain), "papyrus-site-inbound-p-apyr-us");
assert.notEqual(deriveReceiptRuleSetName(newSiteMain, domain), deriveReceiptRuleSetName(legacyMain, domain));
assert.notEqual(
  deriveReceiptRuleSetName({ ...newSiteMain, brandId: "papyrus" }, domain),
  deriveReceiptRuleSetName(legacyMain, domain),
);

const siteNames = [legacyMain, newSiteMain, otherSiteMain].map((identity) =>
  deriveSiteGlobalResourceNames(identity, domain),
);
for (const key of ["knowledgeVectorIndexName", "storageBackupVaultName"] as const) {
  const values = siteNames.map((names) => names[key]);
  assert.equal(new Set(values).size, values.length, `${key} must be unique across sites: ${values.join(",")}`);
}
const newSiteNames = siteNames.slice(1);
assert.equal(
  new Set(newSiteNames.map((names) => names.receiptRuleSetName)).size,
  newSiteNames.length,
  "receipt rule set names must be unique across new sites",
);
assert.equal(new Set(newSiteNames.map((names) => names.receiptRuleName)).size, newSiteNames.length);
for (const names of siteNames) {
  assert.ok(names.storageBackupVaultName.length <= 50, names.storageBackupVaultName);
  assert.ok(names.receiptRuleSetName.length <= 64, names.receiptRuleSetName);
}

const sameBrandTwoBranchVaults = [
  deriveStorageBackupVaultName(newSiteMain),
  deriveStorageBackupVaultName({ ...newSiteMain, amplifyBranch: "staging" }),
];
assert.notEqual(sameBrandTwoBranchVaults[0], sameBrandTwoBranchVaults[1]);
assert.equal(deriveStorageBackupVaultName(newSiteMain, " my vault "), "my-vault");

assert.equal(deriveStorageBackupVaultName(newSiteMain), deriveStorageBackupVaultName({ ...newSiteMain }));
assert.match(deriveStorageBackupVaultName(newSiteMain), /^papyrus-p-apyr-us-[0-9a-f]{8}-media-vault$/);
for (const names of siteNames) {
  for (const value of Object.values(names)) {
    assert.ok(value === undefined || !/token/i.test(value), `name contains token: ${value}`);
  }
}
assert.equal(siteNames[0].knowledgeVectorIndexName, "papyrus-knowledge");
assert.equal(siteNames[0].receiptRuleSetName, "papyrus-inbound-p-apyr-us");

const tokenBrand = { ...newSiteMain, brandId: Token.asString({ resolve: () => "x" }) };
for (const derive of [
  () => deriveKnowledgeVectorIndexName(tokenBrand),
  () => deriveReceiptRuleSetName(tokenBrand, domain),
  () => deriveReceiptRuleName(tokenBrand),
  () => deriveStorageBackupVaultName(tokenBrand),
]) {
  assert.throws(derive, /unresolved CDK token/);
}
assert.throws(() => deriveStorageBackupVaultName(newSiteMain, Token.asString({ resolve: () => "x" })), /unresolved CDK token/);

assert.deepEqual(planInboundEmailSes(newSiteMain, false, undefined), {
  createReceiptRules: false,
  activateReceiptRuleSet: false,
  manageDomainIdentity: false,
});
assert.deepEqual(planInboundEmailSes(newSiteMain, true, undefined), {
  createReceiptRules: true,
  activateReceiptRuleSet: false,
  manageDomainIdentity: false,
});
assert.equal(planInboundEmailSes(newSiteMain, true, { manageDomainIdentity: true }).manageDomainIdentity, true);
assert.equal(planInboundEmailSes(newSiteMain, true, undefined).activateReceiptRuleSet, false);
assert.equal(planInboundEmailSes(sandbox, true, undefined).createReceiptRules, false);
assert.equal(planInboundEmailSes({ ...newSiteMain, amplifyBranch: "staging" }, true, undefined).createReceiptRules, false);
assert.deepEqual(planInboundEmailSes(legacyMain, true, undefined), {
  createReceiptRules: true,
  activateReceiptRuleSet: true,
  manageDomainIdentity: true,
});

const allOff = {
  PAPYRUS_ENABLE_CONSOLE_RESPONDER: "false",
  PAPYRUS_ENABLE_SLACK: "false",
  PAPYRUS_ENABLE_INBOUND_EMAIL: "false",
  PAPYRUS_ENABLE_STORAGE_BACKUPS: "false",
};
assert.deepEqual(resolveSiteBackendFeatureFlags(undefined, allOff, newSiteMain), {
  consoleResponder: false,
  inboundEmail: false,
  slack: false,
  storageBackups: false,
  cliRemoteLogin: false,
  cliOnFederationClient: false,
  mcp: false,
  mcpRenewableStaff: false,
  agents: true,
});
assert.deepEqual(
  resolveSiteBackendFeatureFlags(undefined, { ...allOff, PAPYRUS_ENABLE_INBOUND_EMAIL: "true", PAPYRUS_ENABLE_STORAGE_BACKUPS: "1" }, newSiteMain),
  { consoleResponder: false, inboundEmail: true, slack: false, storageBackups: true, cliRemoteLogin: false, cliOnFederationClient: false, mcp: false, mcpRenewableStaff: false, agents: true },
);
assert.equal(
  resolveSiteBackendFeatureFlags({ inboundEmail: false }, { PAPYRUS_ENABLE_INBOUND_EMAIL: "true" }, newSiteMain).inboundEmail,
  false,
  "site config wins over environment",
);
const defaultsNewSite = resolveSiteBackendFeatureFlags(undefined, {}, newSiteMain);
assert.equal(defaultsNewSite.inboundEmail, false);
assert.equal(defaultsNewSite.storageBackups, false);
assert.equal(defaultsNewSite.slack, false);
const defaultsLegacy = resolveSiteBackendFeatureFlags(undefined, {}, legacyMain);
for (const defaults of [defaultsNewSite, defaultsLegacy]) {
  assert.deepEqual(defaults, { consoleResponder: false, inboundEmail: false, slack: false, storageBackups: false, cliRemoteLogin: false, cliOnFederationClient: false, mcp: false, mcpRenewableStaff: false, agents: true },
    "every optional feature is off when nothing says otherwise, for every site; agents, which every existing site has, are on");
}
assert.equal(resolveSiteBackendFeatureFlags(undefined, { PAPYRUS_ENABLE_CONSOLE_RESPONDER: "true" }, newSiteMain).consoleResponder, true, "and on when the site says so");

// A feature that is on without what it needs fails, naming the flag and what is missing.
const on = (extra: Partial<Record<string, boolean>>) => ({ ...defaultsNewSite, ...extra });
assert.throws(() => assertFeaturePrerequisites(on({ consoleResponder: true }), {}), /PAPYRUS_ENABLE_CONSOLE_RESPONDER is on but PAPYRUS_CONSOLE_RESPONDER_IMAGE_URI is not set/);
assert.doesNotThrow(() => assertFeaturePrerequisites(on({ consoleResponder: true }), { PAPYRUS_CONSOLE_RESPONDER_IMAGE_URI: "r/x:1" }));
assert.doesNotThrow(() => assertFeaturePrerequisites(on({ inboundEmail: true }), {}), "inbound email is checked once, by resolveInboundEmailSettings");
assert.doesNotThrow(() => assertFeaturePrerequisites(defaultsNewSite, {}), "a feature that is off needs nothing");
assert.doesNotThrow(() => assertFeaturePrerequisites(on({ slack: true, storageBackups: true }), {}));
assert.throws(() => assertFeaturePrerequisites(resolveSiteBackendFeatureFlags({ consoleResponder: true }, {}, newSiteMain), {}), /PAPYRUS_ENABLE_CONSOLE_RESPONDER/, "a features entry in papyrus.config.ts is held to the same rule");
assert.equal(defaultsNewSite.cliRemoteLogin, false, "remote CLI login is off by default");
assert.equal(defaultsLegacy.cliRemoteLogin, false, "and off even for the legacy production pipeline");

console.log("site backend names: ok");
