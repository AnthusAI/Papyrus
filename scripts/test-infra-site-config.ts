import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { papyrusVersionToPep440 } from "../infra/amplify-app-shell/lib/build-specs";
import { hasCmsApp, hostedZoneIdFromEnvironment, isStagingEnabled, parseSiteConfig, resolveCmsHostName, resolveDeployEnvironment, resolveProspectusAccountsEndpoint, resolveReaderPollSecretParameterName, resolveSiteOrigin, resolveStackName, resolveStagingDomainName } from "../infra/amplify-app-shell/lib/site-config";

const here = path.dirname(fileURLToPath(import.meta.url));
const examples = path.resolve(here, "../infra/amplify-app-shell/examples");
const readExample = (name: string) => JSON.parse(fs.readFileSync(path.join(examples, name), "utf8"));

function mutated(name: string, change: (config: any) => void): unknown {
  const config = readExample(name);
  change(config);
  return config;
}

function parseCmsSite(raw: unknown) {
  const config = parseSiteConfig(raw);
  assert.ok(hasCmsApp(config));
  return config;
}

function assertRejects(raw: unknown, fieldFragment: string): void {
  assert.throws(() => parseSiteConfig(raw), (error: Error) => {
    assert.match(error.message, new RegExp(fieldFragment.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
    return true;
  });
}

const staticConfig = parseCmsSite(readExample("pilobol-us.site.json"));
assert.equal(staticConfig.siteId, "pilobol-us");
assert.equal(staticConfig.reader?.domainName, "pilobol.us");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.reader.includeWww = true)), "includeWww");


// Optional features are off unless a site turns them on, and one that is on must carry what it needs (PPY optional-features-off).
const withEnvironment = (extra: Record<string, string>) => mutated("pilobol-us.site.json", (c) => Object.assign(c.cms.environment, extra));
parseCmsSite(withEnvironment({ PAPYRUS_ENABLE_SLACK: "true", PAPYRUS_ENABLE_STORAGE_BACKUPS: "true" }));   // these two need nothing at synth
assertRejects(withEnvironment({ PAPYRUS_ENABLE_CONSOLE_RESPONDER: "true" }), "PAPYRUS_ENABLE_CONSOLE_RESPONDER");
assertRejects(withEnvironment({ PAPYRUS_ENABLE_CONSOLE_RESPONDER: "true" }), "PAPYRUS_CONSOLE_RESPONDER_IMAGE_URI");
parseCmsSite(withEnvironment({ PAPYRUS_ENABLE_CONSOLE_RESPONDER: "true", PAPYRUS_CONSOLE_RESPONDER_IMAGE_URI: "123456789012.dkr.ecr.us-east-1.amazonaws.com/responder:1" }));
parseCmsSite(withEnvironment({ PAPYRUS_ENABLE_CONSOLE_RESPONDER: "false" }));
assertRejects(withEnvironment({ PAPYRUS_ENABLE_INBOUND_EMAIL: "true" }), "PAPYRUS_INBOUND_EMAIL_DOMAIN");
assertRejects(withEnvironment({ PAPYRUS_ENABLE_INBOUND_EMAIL: "true", PAPYRUS_INBOUND_EMAIL_DOMAIN: "mail.example.com" }), "PAPYRUS_INBOUND_EMAIL_CORPUS_KEY");
assertRejects(withEnvironment({ PAPYRUS_ENABLE_SLACK: "yes" }), "must be the string");

const awsConfig = parseCmsSite(mutated("pilobol-us.site.json", (c) => (c.aws = { profile: "papyrus-production", accountId: "123456789012", region: "us-east-1" })));
assert.deepEqual(awsConfig.aws, { profile: "papyrus-production", accountId: "123456789012", region: "us-east-1" });
assert.equal(staticConfig.aws?.accountId, "712236451410", "examples record their deploy account");
assert.deepEqual(resolveDeployEnvironment(awsConfig), { account: "123456789012", region: "us-east-1" });
assert.throws(() => resolveDeployEnvironment({ siteId: "x", aws: undefined }, {}), /does not say where it deploys.*PAPYRUS_AWS_ACCOUNT_ID \(or aws\.accountId\) and aws\.region/);
assert.throws(() => resolveDeployEnvironment({ siteId: "x", aws: { accountId: "123456789012" } }, {}), /aws\.region/);
assert.throws(() => resolveDeployEnvironment({ siteId: "x", aws: { region: "us-east-1" } }, {}), /PAPYRUS_AWS_ACCOUNT_ID/);
// The account may come from the environment instead of site.json; the environment wins over a literal, a literal still works.
assert.deepEqual(resolveDeployEnvironment({ siteId: "x", aws: { region: "us-east-1" } }, { PAPYRUS_AWS_ACCOUNT_ID: "111122223333" }), { account: "111122223333", region: "us-east-1" });
assert.deepEqual(resolveDeployEnvironment(awsConfig, { PAPYRUS_AWS_ACCOUNT_ID: "111122223333" }), { account: "111122223333", region: "us-east-1" }, "the environment wins over aws.accountId");
assert.deepEqual(resolveDeployEnvironment(awsConfig, { PAPYRUS_AWS_ACCOUNT_ID: "  " }), { account: "123456789012", region: "us-east-1" }, "a blank variable falls back to the literal");
assert.throws(() => resolveDeployEnvironment(awsConfig, { PAPYRUS_AWS_ACCOUNT_ID: "not-an-account" }), /PAPYRUS_AWS_ACCOUNT_ID must be a 12-digit/);
assert.throws(() => resolveDeployEnvironment({ siteId: "x", aws: { region: "us-east-1" } }, {}), /No account is assumed/);
// cms.prospectusAccountsApiStageArn may also come from the environment.
const shippedExampleRaw = () => readExample("shipped.site.json");
const prospectusArn = "arn:aws:execute-api:us-east-1:111122223333:abcde12345/api";
assert.equal(parseSiteConfig(mutated("shipped.site.json", (c) => { delete c.cms.prospectusAccountsApiStageArn; delete c.cms.readerRetirementPoll; }), { PAPYRUS_PROSPECTUS_ACCOUNTS_API_STAGE_ARN: prospectusArn }).cms?.prospectusAccountsApiStageArn, prospectusArn, "the environment supplies the ARN when site.json has none");
assert.equal(parseSiteConfig(shippedExampleRaw(), { PAPYRUS_PROSPECTUS_ACCOUNTS_API_STAGE_ARN: prospectusArn }).cms?.prospectusAccountsApiStageArn, prospectusArn, "the environment wins over the literal");
assert.equal(parseSiteConfig(shippedExampleRaw(), {}).cms?.prospectusAccountsApiStageArn, shippedExampleRaw().cms.prospectusAccountsApiStageArn, "the literal still works");
assert.throws(() => parseSiteConfig(shippedExampleRaw(), { PAPYRUS_PROSPECTUS_ACCOUNTS_API_STAGE_ARN: "nope" }), /PAPYRUS_PROSPECTUS_ACCOUNTS_API_STAGE_ARN/);
assertRejects(mutated("pilobol-us.site.json", (c) => (c.aws = { accountId: "1234" })), "aws.accountId");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.aws = { region: "mars" })), "aws.region");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.aws = { secret: "x" })), "aws.secret");

const anthUsFixture = () => JSON.parse(fs.readFileSync(path.resolve(here, "fixtures/anth-us.site.json"), "utf8"));
const mutatedAnthUs = (change: (config: any) => void): unknown => {
  const config = anthUsFixture();
  change(config);
  return config;
};
const anthUsConfig = parseCmsSite(anthUsFixture());
assert.deepEqual(anthUsConfig.reader?.domainPrefixes, ["", "www"]);
assert.equal(anthUsConfig.reader?.skipContentExport, true);
assert.equal(anthUsConfig.reader?.redirects?.[0].status, "301");
assert.equal(staticConfig.reader?.domainPrefixes, undefined);
assert.equal(staticConfig.reader?.redirects, undefined);
assert.equal(staticConfig.reader?.customHeaders, undefined);
assertRejects(mutatedAnthUs((c) => (c.reader.domainPrefixes = [])), "reader.domainPrefixes");
assertRejects(mutatedAnthUs((c) => (c.reader.domainPrefixes = ["www", "www"])), "must not repeat");
assertRejects(mutatedAnthUs((c) => (c.reader.domainPrefixes = ["a.b"])), "reader.domainPrefixes[0]");
assertRejects(mutatedAnthUs((c) => { delete c.reader.domainName; delete c.hostedZoneId; }), "requires reader.domainName");
assertRejects(mutatedAnthUs((c) => (c.reader.redirects[0].status = "307")), "reader.redirects[0].status");
assertRejects(mutatedAnthUs((c) => delete c.reader.redirects[0].target), "reader.redirects[0].target");
assertRejects(mutatedAnthUs((c) => (c.reader.redirects = [])), "reader.redirects");
assertRejects(mutatedAnthUs((c) => (c.reader.customHeaders[0].headers = {})), "reader.customHeaders[0].headers");
assertRejects(mutatedAnthUs((c) => (c.reader.customHeaders[0].headers = { A: 1 })), "reader.customHeaders[0].headers.A");
assertRejects(mutatedAnthUs((c) => (c.reader.preBuildCommands = [])), "reader.preBuildCommands");
assertRejects(mutatedAnthUs((c) => (c.reader.skipContentExport = "yes")), "reader.skipContentExport");

const readerOnlyConfig = parseSiteConfig(mutatedAnthUs((c) => { delete c.cms; delete c.github; delete c.email; }));
assert.equal(readerOnlyConfig.cms, undefined);
assert.equal(readerOnlyConfig.reader?.skipContentExport, true);
assertRejects(mutated("pretext.site.json", (c) => delete c.cms), "cms");
assertRejects(mutatedAnthUs((c) => { delete c.cms; }), "github requires cms");

const pretextConfig = parseCmsSite(readExample("pretext.site.json"));
assert.equal(pretextConfig.frontend, "pretext");
assert.equal(pretextConfig.reader, undefined);
assert.equal(resolveStagingDomainName(pretextConfig), "staging.example.test");

assertRejects(mutated("pilobol-us.site.json", (c) => { delete c.reader; delete c.cms; delete c.github; delete c.hostedZoneId; }), "reader");
const markusWithoutReader = parseCmsSite(mutated("pilobol-us.site.json", (c) => { delete c.reader; delete c.hostedZoneId; delete c.cms.domainName; delete c.cms.stagingDomainName; }));
assert.equal(markusWithoutReader.reader, undefined, "a markus-static site with a cms section needs no reader");
const stagingPreview = { buildCommand: "python3 build.py", baseDirectory: "web/dist" };
const markusWithPreview = parseCmsSite(mutated("pilobol-us.site.json", (c) => { c.cms.stagingPreview = stagingPreview; }));
assert.deepEqual(markusWithPreview.cms.stagingPreview, stagingPreview);
assertRejects(mutated("pilobol-us.site.json", (c) => { c.cms.stagingPreview = { buildCommand: "x" }; }), "cms.stagingPreview.baseDirectory");
assertRejects(mutated("pilobol-us.site.json", (c) => { c.cms.stagingPreview = { ...stagingPreview, extra: 1 }; }), "cms.stagingPreview.extra");
assertRejects(mutated("pilobol-us.site.json", (c) => { c.cms.staging = false; delete c.cms.stagingDomainName; c.cms.stagingPreview = stagingPreview; }), "cms.stagingPreview");
assertRejects(mutated("pretext.site.json", (c) => { c.cms.stagingPreview = stagingPreview; }), "cms.stagingPreview");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.siteId = "Pilobol_US")), "siteId");
assertRejects(
  mutated("pilobol-us.site.json", (c) => (c.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS = "http://localhost:3001/,https://newsroom.pilobol.us/")),
  "https://staging.pilobol.us/",
);
assertRejects(
  mutated("pilobol-us.site.json", (c) => (c.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS = "https://newsroom.pilobol.us/,https://staging.pilobol.us/")),
  "http://localhost:3001/",
);
assertRejects(mutated("pilobol-us.site.json", (c) => (c.frontend = "gatsby")), "frontend");
assertRejects(mutated("pretext.site.json", (c) => (c.reader = { domainName: "example.test", buildCommand: "x", baseDirectory: "dist" })), "reader");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.papyrusVersion = "latest")), "papyrusVersion");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.githubTokenSecretName = "amplify/github-app-token")), "githubTokenSecretName");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.github.branches = ["main", "release/*"])), "wildcards");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.github.branches = ["*"])), "github.branches[0]");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.github.branches = [])), "github.branches");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.github.owner = "Anthus*")), "github.owner");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.github.owner = "AnthusAI/other")), "github.owner");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.github.owner = "Other")), "must match repository");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.github.ciCanDeployInfra = "yes")), "ciCanDeployInfra");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.github.token = "x")), "github.token");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.github.ownerId = 152415604)), "ownerId and repoId must be set together");
assertRejects(mutated("pilobol-us.site.json", (c) => { c.github.ownerId = 1; c.github.repoId = "7"; }), "github.repoId");
assertRejects(mutated("pilobol-us.site.json", (c) => { c.github.ownerId = -1; c.github.repoId = 7; }), "github.ownerId");
const domainFree = (c: any) => {
  delete c.hostedZoneId;
  delete c.cms.domainName;
  c.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS = "http://localhost:3001/";
};
const domainFreeConfig = parseCmsSite(mutated("pretext.site.json", domainFree));
assert.equal(domainFreeConfig.cms.domainName, undefined);
assert.equal(domainFreeConfig.hostedZoneId, undefined);
assert.equal(resolveStagingDomainName(domainFreeConfig), undefined);
const edgeSiteConfig = parseCmsSite(mutated("pretext.site.json", (c) => { domainFree(c); c.cms.siteOrigin = "https://shipped.anth.us"; }));
assert.equal(resolveSiteOrigin(edgeSiteConfig), "https://shipped.anth.us");
assert.equal(resolveSiteOrigin(domainFreeConfig), undefined);
for (const bad of ["http://shipped.anth.us", "https://shipped.anth.us/newsroom", "https://shipped.anth.us/", "https://shipped.anth.us?x=1", "shipped.anth.us", "https://Shipped.anth.us"]) {
  assertRejects(mutated("pretext.site.json", (c) => { domainFree(c); c.cms.siteOrigin = bad; }), "cms.siteOrigin");
}
assertRejects(mutated("pretext.site.json", (c) => { c.cms.siteOrigin = "https://shipped.anth.us"; }), "remove it when cms.domainName is set");
const consoleSiteConfig = parseCmsSite(mutated("pretext.site.json", (c) => { domainFree(c); c.cms.siteOrigin = "https://shipped.anth.us"; c.cms.consoleOrigin = "https://newsroom.shipped.anth.us"; }));
assert.equal(consoleSiteConfig.cms.consoleOrigin, "https://newsroom.shipped.anth.us");
assert.equal(edgeSiteConfig.cms.consoleOrigin, undefined);
for (const bad of ["http://newsroom.shipped.anth.us", "https://newsroom.shipped.anth.us/newsroom", "https://newsroom.shipped.anth.us/", "newsroom.shipped.anth.us"]) {
  assertRejects(mutated("pretext.site.json", (c) => { domainFree(c); c.cms.siteOrigin = "https://shipped.anth.us"; c.cms.consoleOrigin = bad; }), "cms.consoleOrigin");
}
assertRejects(mutated("pretext.site.json", (c) => { domainFree(c); c.cms.consoleOrigin = "https://newsroom.shipped.anth.us"; }), "requires cms.siteOrigin");
assertRejects(mutated("pretext.site.json", (c) => { domainFree(c); c.cms.siteOrigin = "https://shipped.anth.us"; c.cms.consoleOrigin = "https://shipped.anth.us"; }), "must differ from cms.siteOrigin");
const noStagingConfig = parseCmsSite(mutated("pretext.site.json", (c) => {
  c.cms.staging = false;
  c.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS = "http://localhost:3001/,https://newsroom.example.test/";
}));
assert.equal(isStagingEnabled(noStagingConfig), false);
assert.equal(resolveStagingDomainName(noStagingConfig), undefined);
assert.deepEqual(noStagingConfig.github?.branches, ["main"]);
parseSiteConfig(mutated("pilobol-us.site.json", (c) => {
  domainFree(c);
  delete c.reader.domainName;
  delete c.cms.stagingDomainName;
}));
// A zone id is an AWS resource id, so a domain does not need one in site.json: the app shell reads it from the deploy environment when it needs one.
assert.equal(parseSiteConfig(mutated("pretext.site.json", (c) => delete c.hostedZoneId)).hostedZoneId, undefined);
assertRejects(mutated("pretext.site.json", (c) => (c.hostedZoneId = "not-a-zone")), "hostedZoneId");
assert.equal(hostedZoneIdFromEnvironment({}), undefined);
assert.equal(hostedZoneIdFromEnvironment({ PAPYRUS_ROUTE53_HOSTED_ZONE_ID: "  " }), undefined);
assert.equal(hostedZoneIdFromEnvironment({ PAPYRUS_ROUTE53_HOSTED_ZONE_ID: " Z0123456789ABCDEFGHIJ " }), "Z0123456789ABCDEFGHIJ");
assert.throws(() => hostedZoneIdFromEnvironment({ PAPYRUS_ROUTE53_HOSTED_ZONE_ID: "example.com" }), /PAPYRUS_ROUTE53_HOSTED_ZONE_ID must be a Route 53 hosted zone id/);
assertRejects(mutated("pretext.site.json", (c) => delete c.cms.domainName), "only allowed when");
assertRejects(mutated("pretext.site.json", (c) => { domainFree(c); c.hostedZoneId = "Z0000000EXAMPLE"; }), "only allowed when");
assertRejects(mutated("pretext.site.json", (c) => (c.cms.staging = "no")), "cms.staging");
assertRejects(mutated("pretext.site.json", (c) => { c.cms.staging = false; c.cms.stagingDomainName = "s.example.test"; }), "must not be set when cms.staging is false");
assertRejects(mutated("pretext.site.json", (c) => { domainFree(c); c.cms.stagingDomainName = "s.example.test"; }), "requires cms.domainName");
assertRejects(mutated("pretext.site.json", (c) => { domainFree(c); c.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS = "https://x.example.test/"; }), "http://localhost:3001/");
assert.deepEqual(pretextConfig.github?.branches, ["main", "staging"]);
assert.equal(pretextConfig.github?.ciCanDeployInfra, true);
assert.equal(staticConfig.github?.ciCanDeployInfra, false);
assert.equal(staticConfig.cms.cognitoDomainPrefix, "papyrus-pilobol-us");
assertRejects(mutated("pilobol-us.site.json", (c) => delete c.cms.cognitoDomainPrefix), "cms.cognitoDomainPrefix");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.cms.cognitoDomainPrefix = "Papyrus_Pilobol")), "cms.cognitoDomainPrefix");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.cms.cognitoDomainPrefix = "my-cognito-cms")), "reserves");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.cms.environment.PAPYRUS_DISABLE_GOOGLE_OAUTH = "1")), "cms.environment.PAPYRUS_DISABLE_GOOGLE_OAUTH");
assert.equal(staticConfig.cms.applyCognitoDomainPrefix, undefined);
assert.equal(pretextConfig.cms.applyCognitoDomainPrefix, true);
assertRejects(mutated("pilobol-us.site.json", (c) => (c.cms.applyCognitoDomainPrefix = "yes")), "cms.applyCognitoDomainPrefix");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.cms.environment.PAPYRUS_APPLY_COGNITO_DOMAIN_PREFIX = "true")), "cms.environment.PAPYRUS_APPLY_COGNITO_DOMAIN_PREFIX");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.cms.environment.PAPYRUS_COGNITO_DOMAIN_PREFIX = "x-cms")), "cms.environment.PAPYRUS_COGNITO_DOMAIN_PREFIX");
const sharedRootConfig = parseCmsSite(readExample("threat-intelligence.site.json"));
assert.equal(sharedRootConfig.cms.domainName, "anth.us");
assert.equal(resolveCmsHostName(sharedRootConfig), "threat-intelligence.anth.us");
assert.equal(resolveStagingDomainName(sharedRootConfig), "threat-intelligence-staging.anth.us");
assert.equal(resolveCmsHostName(pretextConfig), "newsroom.example.test");
assertRejects(mutated("threat-intelligence.site.json", (c) => delete c.cms.stagingDomainPrefix), "cms.stagingDomainPrefix");
assertRejects(mutated("threat-intelligence.site.json", (c) => (c.cms.stagingDomainPrefix = "threat-intelligence")), "must differ");
assertRejects(mutated("threat-intelligence.site.json", (c) => (c.cms.stagingDomainName = "staging.anth.us")), "cms.stagingDomainPrefix");
assertRejects(mutated("threat-intelligence.site.json", (c) => (c.cms.domainPrefix = "Threat.Intel")), "cms.domainPrefix");
assertRejects(mutated("threat-intelligence.site.json", (c) => { c.cms.staging = false; }), "must not be set when cms.staging is false");
assertRejects(mutated("threat-intelligence.site.json", (c) => (c.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS = "http://localhost:3001/,https://anth.us/,https://threat-intelligence-staging.anth.us/")), "https://threat-intelligence.anth.us/");
assertRejects(mutated("threat-intelligence.site.json", (c) => (c.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS = "http://localhost:3001/,https://threat-intelligence.anth.us/")), "https://threat-intelligence-staging.anth.us/");
assertRejects(mutated("pretext.site.json", (c) => (c.cms.stagingDomainPrefix = "s")), "requires cms.domainPrefix");
assertRejects(mutated("pretext.site.json", (c) => { domainFree(c); c.cms.domainPrefix = "x"; }), "requires cms.domainName");
parseSiteConfig(mutated("threat-intelligence.site.json", (c) => {
  c.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS = "http://localhost:3001,https://threat-intelligence.anth.us,https://threat-intelligence-staging.anth.us";
}));
parseSiteConfig(mutated("threat-intelligence.site.json", (c) => {
  c.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS = "http://localhost:3001/newsroom,https://threat-intelligence.anth.us/newsroom,https://threat-intelligence-staging.anth.us/newsroom";
}));
assertRejects(mutated("threat-intelligence.site.json", (c) => (c.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS = "http://localhost:3001,https://threat-intelligence.anth.us/newsroom,https://other.anth.us")), "https://threat-intelligence-staging.anth.us");
parseSiteConfig(mutated("threat-intelligence.site.json", (c) => {
  c.cms.staging = false;
  delete c.cms.stagingDomainPrefix;
  c.cms.environment.PAPYRUS_OAUTH_REDIRECT_URLS = "http://localhost:3001/,https://threat-intelligence.anth.us/";
}));
const apexRedirectConfig = parseCmsSite(readExample("p-apyr-us.site.json"));
assert.equal(resolveCmsHostName(apexRedirectConfig), "p.apyr.us");
assert.equal(resolveStagingDomainName(apexRedirectConfig), "p-staging.apyr.us");
assert.deepEqual(apexRedirectConfig.cms.redirects, [{ source: "apyr.us", status: 301 }]);
assert.equal(parseCmsSite(mutated("p-apyr-us.site.json", (c) => delete c.cms.redirects[0].status)).cms.redirects?.[0].status, 301);
assert.equal(parseCmsSite(mutated("p-apyr-us.site.json", (c) => (c.cms.redirects[0].status = 302))).cms.redirects?.[0].status, 302);
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.redirects[0].status = 307)), "cms.redirects[0].status");
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.redirects[0].to = "https://x.test")), "cms.redirects[0].to");
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.redirects = [])), "cms.redirects");
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.redirects[0].source = "other.test")), "cms.redirects[0].source");
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.redirects[0].source = "p.apyr.us")), "must differ from the primary host");
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.redirects[0].source = "p-staging.apyr.us")), "must differ from the staging host");
assertRejects(mutated("p-apyr-us.site.json", (c) => c.cms.redirects.push({ source: "apyr.us" })), "must not repeat");
assertRejects(mutated("pretext.site.json", (c) => (c.cms.redirects = [{ source: "newsroom.example.test" }])), "cms.redirects");
assertRejects("not an object", "site");

const prospectusAccountsApiStageArn = "arn:aws:execute-api:us-east-1:712236451410:abc123defg/api";
assert.equal(apexRedirectConfig.cms.prospectusAccountsApiStageArn, undefined);
assert.equal(
  parseCmsSite(mutated("p-apyr-us.site.json", (c) => (c.cms.prospectusAccountsApiStageArn = prospectusAccountsApiStageArn))).cms.prospectusAccountsApiStageArn,
  prospectusAccountsApiStageArn,
);
assert.equal(apexRedirectConfig.cms.readerRetirementPoll, undefined);
assert.equal(
  parseCmsSite(mutated("p-apyr-us.site.json", (c) => { c.cms.prospectusAccountsApiStageArn = prospectusAccountsApiStageArn; c.cms.readerRetirementPoll = true; })).cms.readerRetirementPoll,
  true,
);
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.readerRetirementPoll = true)), "cms.readerRetirementPoll");
assertRejects(mutated("p-apyr-us.site.json", (c) => { c.cms.prospectusAccountsApiStageArn = prospectusAccountsApiStageArn; c.cms.readerRetirementPoll = "yes"; }), "cms.readerRetirementPoll");
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.environment.PAPYRUS_READER_POLL_SECRET_PARAMETER = "/x")), "PAPYRUS_READER_POLL_SECRET_PARAMETER");
assert.equal(resolveReaderPollSecretParameterName({ siteId: "shipped" }), "/papyrus/shipped/reader-poll-secret");
assert.equal(resolveProspectusAccountsEndpoint(prospectusAccountsApiStageArn), "https://abc123defg.execute-api.us-east-1.amazonaws.com/api/");
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.prospectusAccountsApiStageArn = "arn:aws:execute-api:us-east-1:712236451410:abc123defg/*")), "cms.prospectusAccountsApiStageArn");
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.prospectusAccountsApiStageArn = "https://abc123defg.execute-api.us-east-1.amazonaws.com/api/")), "cms.prospectusAccountsApiStageArn");
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.environment.PAPYRUS_PROSPECTUS_ACCOUNTS_ENDPOINT = "https://example.test/")), "cms.environment.PAPYRUS_PROSPECTUS_ACCOUNTS_ENDPOINT");
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.environment.PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER = "/papyrus/x/y")), "cms.environment.PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER");
assertRejects(mutated("p-apyr-us.site.json", (c) => (c.cms.environment.PAPYRUS_PROSPECTUS_SITE_PRODUCT = "papyrus-other")), "cms.environment.PAPYRUS_PROSPECTUS_SITE_PRODUCT");

assert.equal(resolveStackName(parseSiteConfig(mutated("pretext.site.json", () => {}))), "amplify-app-shell-pretext-example");
assert.equal(resolveStackName(parseSiteConfig(mutated("pretext.site.json", (c) => (c.stackName = "pretext-new")))), "pretext-new");
assertRejects(mutated("pretext.site.json", (c) => (c.stackName = "-bad")), "stackName");

assert.equal(papyrusVersionToPep440("1.0.0"), "1.0.0");
assert.equal(papyrusVersionToPep440("1.0.0-next.12"), "1.0.0.dev12");

console.log("infra site config tests passed");

const repositoryTokenSecretArn = "arn:aws:secretsmanager:us-east-1:712236451410:secret:github-amplify-token-AbCdEf";
assert.equal(staticConfig.repositoryAccessTokenSecretArn, undefined);
assert.equal(
  parseCmsSite(mutated("pilobol-us.site.json", (c) => (c.repositoryAccessTokenSecretArn = repositoryTokenSecretArn))).repositoryAccessTokenSecretArn,
  repositoryTokenSecretArn,
);
assertRejects(mutated("pilobol-us.site.json", (c) => (c.repositoryAccessTokenSecretArn = "ghp_plaintexttoken")), "repositoryAccessTokenSecretArn");
assertRejects(mutated("pilobol-us.site.json", (c) => (c.repositoryAccessTokenSecretArn = 7)), "repositoryAccessTokenSecretArn");
