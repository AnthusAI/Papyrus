import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { App, Stack } from "aws-cdk-lib";
import { Match, Template } from "aws-cdk-lib/assertions";
import { Architecture, Code, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import vm from "node:vm";
import { schemaWithPlugins } from "../amplify/data/schema";
import { resolveNewsletterConfig, type NewsletterConfig } from "../amplify/plugins/newsletter/config";
import {
  newsletterBundledEnvironment,
  newsletterEnvironment,
  newsletterKeyParameterName,
  newsletterManifest,
  newsletterPlugin,
  overrideNewsletterCodeForTests,
} from "../amplify/plugins/newsletter/papyrus.plugin";
import { NEWSLETTER_MUTATIONS, NEWSLETTER_OPERATION_GROUPS, NEWSLETTER_QUERIES, newsletterSchemaDefinitions } from "../amplify/plugins/newsletter/schema";
import {
  NEWSLETTER_APPSYNC_FIELDS,
  SEND_MAX_RECEIVE_COUNT,
  WORKER_TIMEOUT_SECONDS,
  newsletterFunctionName,
  newsletterSendQueueName,
  newsletterWorkerName,
  postalAddressParameterArns,
} from "../amplify/plugins/newsletter/sending";
import { SECURE_STRING_PARAMETER_HANDLER_SOURCE } from "../amplify/plugins/newsletter/secure-string-parameter";
import { KNOWN_PLUGINS, resolvePlugins } from "../amplify/plugins/registry";
import { wirePlugins } from "../amplify/plugins/wire";
import { bundledEnvironmentFile } from "../amplify/functions/shared/bundled-environment";
import { environmentSize, LAMBDA_ENVIRONMENT_BUDGET_BYTES, LAMBDA_ENVIRONMENT_LIMIT_BYTES } from "../amplify/lambda-environment-budget";
import { pluginSettings } from "../lib/plugin-settings";

const computeRoleArn = "arn:aws:iam::123456789012:role/AmplifyComputeRole-abc";
const account = "123456789012";
const base = {
  name: "newsletter",
  siteId: "example",
  siteOrigin: "https://news.example.com",
  computeRoleArn,
  sendingDomain: "example.com",
  fromAddress: "newsletter@example.com",
  fromName: "Example News",
  theme: { accent: "#aa3300", text: "#111111", background: "#ffffff" },
  lists: [
    {
      id: "weekly", name: "Weekly roundup", description: "The week in review.", kind: "roundup",
      schedule: { draft: "cron(0 13 ? * FRI *)", timezone: "America/New_York" }, issueType: "post", types: ["article"], archivePath: "/roundup/",
    },
    { id: "alerts-x", name: "Alerts", description: "Breaking items.", kind: "alert", rule: { sections: ["Security"], tags: ["breaking"] } },
  ],
};
const with_ = (changes: Record<string, unknown>) => ({ ...base, ...changes });
const refuses = (request: Record<string, unknown>, pattern: RegExp, message?: string) =>
  assert.throws(() => resolveNewsletterConfig(request as never), pattern, message);

// PAPYRUS_COMPUTE_ROLE_ARN (set on the Amplify branch by the app-shell stack) supplies or replaces computeRoleArn, so the ARN need not be in Git.
{
  const exampleRole = "arn:aws:iam::111122223333:role/ExampleComputeRole";
  const previous = process.env.PAPYRUS_COMPUTE_ROLE_ARN;
  try {
    delete process.env.PAPYRUS_COMPUTE_ROLE_ARN;
    const { computeRoleArn: _omitted, ...withoutRole } = base;
    assert.throws(() => resolveNewsletterConfig(withoutRole as never), /computeRoleArn.*PAPYRUS_COMPUTE_ROLE_ARN/, "neither the setting nor the variable: a clear error naming both");
    assert.equal(resolveNewsletterConfig(base as never).computeRoleArn, computeRoleArn, "the written value still works");
    process.env.PAPYRUS_COMPUTE_ROLE_ARN = exampleRole;
    assert.equal(resolveNewsletterConfig(withoutRole as never).computeRoleArn, exampleRole, "the variable supplies the role");
    assert.equal(resolveNewsletterConfig(base as never).computeRoleArn, exampleRole, "the variable wins over the written value");
    process.env.PAPYRUS_COMPUTE_ROLE_ARN = "not-an-arn";
    assert.throws(() => resolveNewsletterConfig(base as never), /computeRoleArn/, "a malformed variable is rejected");
  } finally {
    if (previous === undefined) delete process.env.PAPYRUS_COMPUTE_ROLE_ARN;
    else process.env.PAPYRUS_COMPUTE_ROLE_ARN = previous;
  }
}

// The manifest, the registry and the schema agree; the plugin opens nothing to guests and adds no model to the content API.
assert.equal(KNOWN_PLUGINS.newsletter, newsletterPlugin);
assert.deepEqual(newsletterManifest.guest.mutations, [], "no guest access");
assert.deepEqual(newsletterManifest.models, []);
const operations = [...NEWSLETTER_QUERIES, ...NEWSLETTER_MUTATIONS].sort();
assert.deepEqual(operations, [
  "newsletterApproveIssue", "newsletterCancelIssue", "newsletterCreateDraft", "newsletterErase", "newsletterExport",
  "newsletterIssue", "newsletterIssueDeliveries", "newsletterIssues", "newsletterOverview", "newsletterPreview",
  "newsletterResume", "newsletterStopIssue", "newsletterSubscribers", "newsletterTestSend",
]);
assert.deepEqual([...(newsletterManifest.queries ?? []), ...newsletterManifest.mutations].sort(), operations);
assert.deepEqual(Object.keys(newsletterSchemaDefinitions()).sort(), operations, "the plugin defines operations and no model");
assert.deepEqual(Object.keys(newsletterPlugin.schemaDefinitions()).sort(), operations);
assert.deepEqual(Object.keys(newsletterPlugin.functions()), ["newsletterOps"]);
assert.deepEqual(newsletterManifest.staticAssets, ["_plugins/papyrus-newsletter@1.js", "_plugins/papyrus-newsletter-pages@1.js"]);
const withPlugin = schemaWithPlugins(newsletterPlugin.schemaDefinitions()).transform().schema;
const withoutPlugins = schemaWithPlugins({}).transform().schema;
assert.notEqual(withPlugin, withoutPlugins);
for (const name of operations) {
  const groups = NEWSLETTER_OPERATION_GROUPS[name];
  assert.ok(groups, `${name} has a group rule`);
  const line = withPlugin.split("\n").find((entry) => entry.includes(`${name}(`));
  assert.ok(line, `${name} is in the schema`);
  assert.match(line, /input: AWSJSON/);
  assert.match(line, /: AWSJSON/);
  assert.match(line, /@function\(/, `${name} is handled by the operations function`);
  for (const group of groups) assert.match(line, new RegExp(`"${group}"`), `${name} admits ${group}`);
  assert.ok(!/@aws_(api_key|iam)/.test(line) && !line.includes("@aws_cognito_user_pools(cognito_groups: [\"user"), `${name} is closed to guests`);
}
// Approving, cancelling, stopping, and everything that shows a full address or changes subscriber data or the pause is admin only.
for (const name of [
  "newsletterApproveIssue", "newsletterCancelIssue", "newsletterStopIssue",
  "newsletterSubscribers", "newsletterExport", "newsletterErase", "newsletterResume",
]) {
  assert.deepEqual(NEWSLETTER_OPERATION_GROUPS[name], ["admin"], `${name} is admin only`);
  const line = withPlugin.split("\n").find((entry) => entry.includes(`${name}(`)) ?? "";
  assert.ok(!line.includes('"editor"'), `${name} does not admit editors`);
}
for (const name of [
  "newsletterIssues", "newsletterIssue", "newsletterPreview", "newsletterTestSend", "newsletterCreateDraft",
  "newsletterOverview", "newsletterIssueDeliveries",
]) {
  assert.deepEqual(NEWSLETTER_OPERATION_GROUPS[name], ["editor", "admin"]);
}
assert.deepEqual(withoutPlugins.includes("newsletter"), false);

// Config: defaults and derived names.
const config = resolvePlugins([base])[0].config as NewsletterConfig;
assert.equal(config.configurationSet, "papyrus-example");
assert.equal(config.eventTopicName, "papyrus-newsletter-events-example");
assert.equal(config.basePath, "", "a site at the root has no base path");
assert.equal(resolveNewsletterConfig(with_({ basePath: "/posts" })).basePath, "posts");
assert.equal(resolveNewsletterConfig(with_({ basePath: "posts/" })).basePath, "posts");
assert.equal(resolveNewsletterConfig(with_({ basePath: "/" })).basePath, "");
refuses(with_({ itemUrlStyle: "directory" }), /itemUrlStyle/);   // a renamed or dead option is a hard break
assert.equal(config.floorStars, undefined, "no floor unless the site sets one");
assert.equal(resolveNewsletterConfig(with_({ floorStars: 3 })).floorStars, 3);
assert.throws(() => resolveNewsletterConfig(with_({ floorStars: 0 })), /floorStars/, "a floor under one star would let unrated items in");
assert.throws(() => resolveNewsletterConfig(with_({ floorStars: 6 })), /floorStars/);
assert.equal(config.lists[0].kind === "roundup" && config.lists[0].issueType, "post", "the issue type is whatever the site configures");
assert.deepEqual(config.lists[1].kind === "alert" && config.lists[1].approval, "admin");
assert.equal(resolveNewsletterConfig(with_({ configurationSet: "custom-set", eventTopicName: "custom-topic" })).configurationSet, "custom-set");
assert.equal(resolveNewsletterConfig(with_({ configurationSet: "custom-set", eventTopicName: "custom-topic" })).eventTopicName, "custom-topic");
assert.equal(newsletterKeyParameterName("example"), "/papyrus/example/newsletter-key");

// Config validation errors.
refuses({ name: "newsletter" }, /siteId/);
refuses(with_({ siteId: "Bad Id" }), /siteId/);
refuses(with_({ siteOrigin: "http://news.example.com" }), /siteOrigin/);
refuses(with_({ siteOrigin: "https://news.example.com/path" }), /siteOrigin/);
refuses(with_({ siteOrigin: undefined }), /siteOrigin/);
refuses(with_({ computeRoleArn: "*" }), /computeRoleArn/);
refuses(with_({ computeRoleArn: undefined }), /computeRoleArn/);
refuses(with_({ sendingDomain: "News Example" }), /sendingDomain/);
refuses(with_({ fromAddress: "newsletter@example.org" }), /fromAddress must be an address on example.com/);
refuses(with_({ fromAddress: ["newsletter", "sub.example.com"].join("@") }), /fromAddress/);
refuses(with_({ fromAddress: "News <newsletter@example.com>" }), /fromAddress/);
refuses(with_({ fromAddress: "a@b@example.com" }), /fromAddress/);
refuses(with_({ fromName: "" }), /fromName/);
refuses(with_({ fromName: "Two\nLines" }), /fromName/);
refuses(with_({ theme: undefined }), /theme must be an object/);
refuses(with_({ theme: { accent: "#fff", text: "#000" } }), /theme.background/);
refuses(with_({ theme: { ...base.theme, accent: "red; background:url(x)" } }), /theme.accent/);
refuses(with_({ theme: { ...base.theme, logoUrl: "http://x.test/logo.png" } }), /logoUrl must be an https URL/);
refuses(with_({ theme: { ...base.theme, extra: "x" } }), /unknown settings: extra/);

// Branding keys: accepted whole, validated like the other style values, and a plain theme gains nothing.
const branded = {
  ...base.theme, surface: "#FFFFFF", muted: "#5E5752", fontFamily: "Archivo, Arial, Helvetica, sans-serif",
  headerBand: "#C6F432", headerText: "#1A1615", buttonFill: "#C6F432", buttonText: "#1A1615", buttonBorder: "#1A1615",
  footerBand: "#C6F432", footerText: "#1A1615", labelFont: "'JetBrains Mono', 'Courier New', monospace",
  wordmarkImageUrl: "https://shipped.anth.us/assets/email/shipped-wordmark-2x.png", wordmarkAlt: "Shipped",
  wordmarkWidth: 168, wordmarkHeight: 40,
};
assert.deepEqual(resolveNewsletterConfig(with_({ theme: branded })).theme, branded);
assert.deepEqual(resolveNewsletterConfig(base as never).theme, base.theme, "a plain theme stays plain");
for (const key of ["headerBand", "headerText", "buttonFill", "buttonText", "buttonBorder", "footerBand", "footerText", "labelFont"]) {
  refuses(with_({ theme: { ...branded, [key]: "red; background:url(x)" } }), new RegExp(`theme.${key}`));
}
refuses(with_({ theme: { ...branded, wordmarkImageUrl: "http://x.test/w.png" } }), /wordmarkImageUrl must be an absolute https URL/);
refuses(with_({ theme: { ...branded, wordmarkImageUrl: "https://x.test/w.png\"onerror=x" } }), /wordmarkImageUrl must be an absolute https URL/);
refuses(with_({ theme: { ...branded, wordmarkWidth: undefined } }), /wordmarkWidth is required with theme.wordmarkImageUrl/);
refuses(with_({ theme: { ...branded, wordmarkHeight: 0 } }), /wordmarkHeight is required/);
refuses(with_({ theme: { ...branded, wordmarkHeight: "40" } }), /wordmarkHeight is required/);
refuses(with_({ theme: { ...base.theme, wordmarkWidth: 168 } }), /need theme.wordmarkImageUrl/);
refuses(with_({ theme: { ...branded, wordmarkAlt: "two\nlines" } }), /wordmarkAlt/);
assert.equal(resolveNewsletterConfig(with_({ theme: { ...branded, footerWordmarkWidth: 110 } })).theme.footerWordmarkWidth, 110);
assert.equal(resolveNewsletterConfig(with_({ theme: { ...branded, footerWordmarkWidth: 400 } })).theme.footerWordmarkWidth, 400);
for (const bad of [0, -5, 401, 110.5, "110", null]) {
  refuses(with_({ theme: { ...branded, footerWordmarkWidth: bad } }), /footerWordmarkWidth must be a whole number of pixels from 1 to 400/);
}
refuses(with_({ theme: { ...base.theme, footerWordmarkWidth: 110 } }), /footerWordmarkWidth needs theme.wordmarkImageUrl/);
refuses(with_({ webhook: "https://x.test" }), /unknown settings: webhook/);
refuses(with_({ configurationSet: "bad name" }), /configurationSet/);
refuses(with_({ lists: [] }), /lists must be a list of 1 to 20/);
refuses(with_({ lists: undefined }), /lists must be a list/);
refuses(with_({ lists: [base.lists[0], { ...base.lists[1], id: "weekly" }] }), /duplicate ids: weekly/);
refuses(with_({ lists: [{ ...base.lists[0], id: "Weekly" }] }), /lists\[0\].id/);
refuses(with_({ lists: [{ ...base.lists[0], kind: "digest" }] }), /kind must be "roundup" or "alert"/);
refuses(with_({ lists: [{ ...base.lists[0], name: "" }] }), /lists\[0\].name is required/);
refuses(with_({ lists: [{ ...base.lists[0], schedule: { draft: "0 13 * * FRI", timezone: "America/New_York" } }] }), /schedule.draft/);
refuses(with_({ lists: [{ ...base.lists[0], schedule: { draft: "cron(0 13 ? * FRI *)", timezone: "Mars/Olympus" } }] }), /IANA time zone/);
refuses(with_({ lists: [{ ...base.lists[0], schedule: undefined }] }), /schedule must be an object/);
refuses(with_({ lists: [{ ...base.lists[0], archivePath: "roundup" }] }), /archivePath/);
refuses(with_({ lists: [{ ...base.lists[0], archivePath: "/news/roundup/" }] }), /archivePath/, "one path segment: it is also the item section");
refuses(with_({ basePath: "/Posts here" }), /basePath must be the site's urls.basePath/);
refuses(with_({ basePath: "/a/../b" }), /basePath/);
refuses(with_({ basePath: "https://x.test/posts" }), /basePath/);
refuses(with_({ basePath: 7 }), /basePath/);
refuses(with_({ lists: [{ ...base.lists[0], archivePath: undefined }] }), /archivePath/);
refuses(with_({ lists: [{ ...base.lists[0], issueType: "Not Valid" }] }), /issueType/);
refuses(with_({ lists: [{ ...base.lists[0], types: undefined }] }), /types is required/, "a roundup declares the Story types it carries");
refuses(with_({ lists: [{ ...base.lists[0], issueType: undefined }] }), /issueType must be the lowercase Item type the site gives its issues/);
refuses(with_({ lists: [{ ...base.lists[0], rule: {} }] }), /unknown settings: rule/);
refuses(with_({ lists: [{ ...base.lists[1], schedule: {} }] }), /unknown settings: schedule/);
refuses(with_({ lists: [base.lists[0], { ...base.lists[0], id: "other" }] }), /different archivePath/);
refuses(with_({ lists: [{ ...base.lists[1], rule: { sections: [] } }] }), /rule.sections must be a list of 1 to 50/);
refuses(with_({ lists: [{ ...base.lists[1], rule: { colours: ["red"] } }] }), /unknown settings: colours/);
refuses(with_({ lists: [{ ...base.lists[1], approval: "sometimes" }] }), /approval must be "admin" or "none"/);


// What is published to amplify_outputs.json: names and the theme, never the key, the role or the table.
const published = newsletterPlugin.publicSettings(config);
assert.deepEqual(published, {
  contract: 1,
  fromName: "Example News",
  basePath: "",
  lists: [
    { id: "weekly", name: "Weekly roundup", description: "The week in review.", kind: "roundup", issueType: "post", archivePath: "/roundup/" },
    { id: "alerts-x", name: "Alerts", description: "Breaking items.", kind: "alert" },
  ],
  theme: base.theme,
});
for (const secret of [computeRoleArn, "newsletter-key", "newsletter@example.com", "cron(", "Security"]) {
  assert.ok(!JSON.stringify(published).includes(secret), `the public settings do not carry ${secret}`);
}
assert.equal(pluginSettings({ custom: { papyrusPlugins: { newsletter: published } } }, "newsletter"), published);

// The function environment.
const environment = newsletterEnvironment(config, "table-name", "/papyrus/example/newsletter-key");
assert.deepEqual(Object.keys(environment).sort(), [
  "ALARM_NAMES", "CONFIGURATION_SET", "FROM_ADDRESS", "FROM_NAME", "KEY_PARAMETER", "SENDING_DOMAIN", "SITE_BASE_PATH", "SITE_ID",
  "SITE_ORIGIN", "TABLE_NAME",
]);
assert.equal(environment.SITE_ORIGIN, "https://news.example.com");
assert.equal(environment.SITE_BASE_PATH, "");
assert.equal(newsletterEnvironment(resolveNewsletterConfig(with_({ basePath: "/posts" })), "t", "k").SITE_BASE_PATH, "posts");
assert.equal(environment.ITEM_URL_STYLE, undefined, "the style is part of the urls block");
assert.equal(newsletterBundledEnvironment(config).SITE_URLS_JSON, undefined, "a site without projection.json hands over no URL settings");
assert.equal(environment.SITE_URLS_JSON, undefined, "the urls block is never an environment variable");
// A roundup names each Story's page from the site's own URL settings (PPY-8086a8): the urls block of projection.json, as the projector reads it.
const siteDirectory = mkdtempSync(path.join(tmpdir(), "papyrus-site-urls-"));
const siteUrls = { style: "directory", types: { article: { base: "articles", label: "Articles" } } };
writeFileSync(path.join(siteDirectory, "projection.json"), JSON.stringify({ site: { name: "News" }, urls: siteUrls }));
const withSite = resolveNewsletterConfig(with_({}), { staticDir: siteDirectory });
assert.deepEqual(withSite.siteUrls, siteUrls);
assert.deepEqual(JSON.parse(newsletterBundledEnvironment(withSite).SITE_URLS_JSON), siteUrls, "the function gets the urls block, and only it");
assert.equal(environment.LISTS_JSON, undefined, "the lists travel in the bundle");
assert.equal(environment.THEME_JSON, undefined, "the theme travels in the bundle");
assert.deepEqual(JSON.parse(newsletterBundledEnvironment(config).LISTS_JSON), [
  {
    id: "weekly", name: "Weekly roundup", description: "The week in review.", kind: "roundup",
    issueType: "post", types: ["article"], archivePath: "/roundup/", timezone: "America/New_York",
  },
  {
    id: "alerts-x", name: "Alerts", description: "Breaking items.", kind: "alert",
    rule: { sections: ["Security"], tags: ["breaking"] }, approval: "admin",
  },
]);
assert.ok(!newsletterBundledEnvironment(config).LISTS_JSON.includes("cron("), "schedules stay out of the environment");

// A site without plugins touches nothing.
wirePlugins(new Proxy({}, { get: () => assert.fail("a site without plugins must not touch the backend") }), [], undefined as never);

// Synthesis. The Python asset is a pip install, so the test uses inline code in its place.
overrideNewsletterCodeForTests(Code.fromInline("def handler(event, context): pass"));
function synthesize(settings: NewsletterConfig = config) {
  const app = new App();
  const awsEnvironment = { account, region: "us-east-1" };
  const outputs: unknown[] = [];
  const stacks: Stack[] = [];
  const dataStack = new Stack(app, "Data", { env: awsEnvironment });
  const operations = new Function(dataStack, "NewsletterOps", {
    runtime: Runtime.PYTHON_3_12, architecture: Architecture.ARM_64, handler: "handler.handler", code: Code.fromInline("x"),
  });
  const backend = {
    newsletterOps: { resources: { lambda: operations } },
    data: { resources: { tables: {}, graphqlApi: { apiId: "api" }, cfnResources: { cfnGraphqlApi: { attrGraphQlUrl: "https://x.test/graphql" } } } },
    createStack: (name: string) => {
      const stack = new Stack(app, name, { env: awsEnvironment });
      stacks.push(stack);
      return stack;
    },
    addOutput: (value: unknown) => outputs.push(value),
  };
  const contentActions = new Function(dataStack, "ContentActions", {
    runtime: Runtime.PYTHON_3_12, architecture: Architecture.ARM_64, handler: "handler.handler", code: Code.fromInline("x"),
  });
  wirePlugins(backend, [{ plugin: newsletterPlugin, config: settings }], contentActions);
  return { template: Template.fromStack(stacks[0]), operationsTemplate: Template.fromStack(dataStack), outputs, stacks, contentActions };
}

const { template, operationsTemplate, outputs, stacks, contentActions } = synthesize();
assert.deepEqual(stacks.map((stack) => stack.node.id), ["newsletter"], "one stack for the plugin");
template.resourceCountIs("AWS::DynamoDB::Table", 1);
template.hasResource("AWS::DynamoDB::Table", {
  Properties: {
    BillingMode: "PAY_PER_REQUEST",
    KeySchema: [{ AttributeName: "pk", KeyType: "HASH" }, { AttributeName: "sk", KeyType: "RANGE" }],
    TimeToLiveSpecification: { AttributeName: "expiresAt", Enabled: true },
    SSESpecification: { SSEEnabled: true, SSEType: "KMS", KMSMasterKeyId: Match.anyValue() },
    PointInTimeRecoverySpecification: { PointInTimeRecoveryEnabled: false },
    GlobalSecondaryIndexes: Match.arrayWith([
      Match.objectLike({
        IndexName: "byList",
        KeySchema: [{ AttributeName: "gsiList", KeyType: "HASH" }, { AttributeName: "sk", KeyType: "RANGE" }],
      }),
      Match.objectLike({ IndexName: "byHid", KeySchema: [{ AttributeName: "gsiHid", KeyType: "HASH" }], Projection: { ProjectionType: "KEYS_ONLY" } }),
    ]),
  },
  DeletionPolicy: "Retain",
  UpdateReplacePolicy: "Retain",
});
template.hasResource("AWS::KMS::Key", { Properties: { EnableKeyRotation: true }, DeletionPolicy: "Retain", UpdateReplacePolicy: "Retain" });
template.hasResourceProperties("Custom::SecureStringParameter", { ParameterName: "/papyrus/example/newsletter-key", Length: "64" });
template.hasResource("Custom::SecureStringParameter", { DeletionPolicy: "Retain" });
assert.ok(!JSON.stringify(template.toJSON()).match(/secretsmanager/i), "no Secrets Manager secret");

type FunctionResource = {
  Properties: {
    FunctionName?: string; Handler: string; Timeout: number; MemorySize: number; Architectures: string[];
    ReservedConcurrentExecutions?: number; Environment?: { Variables: Record<string, unknown> };
  };
};
const functions = Object.values(template.findResources("AWS::Lambda::Function")) as FunctionResource[];
const newsletter = functions.filter((entry) => entry.Properties.Handler === "papyrus_content.newsletter.handler.handler");
assert.equal(newsletter.length, 1, "one newsletter function");
assert.equal(newsletter[0].Properties.FunctionName, newsletterFunctionName("example"));
assert.equal(newsletter[0].Properties.Timeout, 120);
assert.equal(newsletter[0].Properties.MemorySize, 512);
assert.deepEqual(newsletter[0].Properties.Architectures, ["arm64"]);
const variables = newsletter[0].Properties.Environment?.Variables ?? {};
assert.equal(variables.ALARM_NAMES, "papyrus-newsletter-example-bounce-rate,papyrus-newsletter-example-complaint-rate");
for (const name of [
  "TABLE_NAME", "KEY_PARAMETER", "SITE_ID", "SITE_ORIGIN", "SENDING_DOMAIN", "FROM_ADDRESS", "FROM_NAME", "CONFIGURATION_SET",
  "SITE_BASE_PATH", "FUNCTION_ARN", "SCHEDULER_ROLE_ARN", "QUEUE_URL", "CONTENT_ACTIONS_FUNCTION", "PAPYRUS_GRAPHQL_ENDPOINT",
]) {
  assert.ok(name in variables, `${name} is set`);
}
assert.equal(variables.KEY_PARAMETER, "/papyrus/example/newsletter-key");
assert.equal(variables.CONFIGURATION_SET, "papyrus-example");
assert.equal(variables.PAPYRUS_GRAPHQL_ENDPOINT, "https://x.test/graphql");
assert.equal(variables.PAPYRUS_GRAPHQL_AUTH, "iam", "the function calls the site API as itself, so it names the operator lane with the endpoint");
assert.match(JSON.stringify(variables.FUNCTION_ARN), /:function:papyrus-newsletter-example/, "the schedules target the function by its fixed name");

// Only the CMS compute role may invoke it directly; SNS (the SES event topic and the alarm topic) may invoke it from those topics only.
const permissions = Object.values(template.findResources("AWS::Lambda::Permission")) as Array<{ Properties: { Principal: string; Action: string; SourceArn?: unknown } }>;
const direct = permissions.filter((entry) => entry.Properties.Principal !== "sns.amazonaws.com");
assert.deepEqual(direct.map((entry) => [entry.Properties.Principal, entry.Properties.Action]), [[computeRoleArn, "lambda:InvokeFunction"]]);
const fromSns = permissions.filter((entry) => entry.Properties.Principal === "sns.amazonaws.com");
assert.equal(fromSns.length, 2, "two topics may invoke it");
assert.ok(fromSns.every((entry) => entry.Properties.Action === "lambda:InvokeFunction" && entry.Properties.SourceArn !== undefined));
assert.ok(fromSns.some((entry) => JSON.stringify(entry.Properties.SourceArn).includes("papyrus-newsletter-events-example")), "the SES event topic, by literal name");
assert.ok(fromSns.some((entry) => JSON.stringify(entry.Properties.SourceArn).includes("AlarmTopic")), "the alarm topic");

// The subscriptions and the alarms.
template.resourceCountIs("AWS::SNS::Subscription", 2);
const subscriptions = Object.values(template.findResources("AWS::SNS::Subscription")) as Array<{ Properties: { Protocol: string; TopicArn: unknown } }>;
assert.ok(subscriptions.every((entry) => entry.Properties.Protocol === "lambda"));
assert.ok(subscriptions.some((entry) => JSON.stringify(entry.Properties.TopicArn).includes(":sns:us-east-1:123456789012:papyrus-newsletter-events-example")), "subscribed to the sending stack's topic");
template.hasResourceProperties("AWS::SNS::Topic", { TopicName: "papyrus-newsletter-alarms-example" });
template.resourceCountIs("AWS::CloudWatch::Alarm", 2);
for (const [name, metricName, threshold] of [
  ["papyrus-newsletter-example-bounce-rate", "Bounce", 0.04],
  ["papyrus-newsletter-example-complaint-rate", "Complaint", 0.0008],
] as const) {
  template.hasResourceProperties("AWS::CloudWatch::Alarm", {
    AlarmName: name,
    Threshold: threshold,
    ComparisonOperator: "GreaterThanThreshold",
    EvaluationPeriods: 1,
    TreatMissingData: "notBreaching",
    AlarmActions: [Match.anyValue()],
    Metrics: Match.arrayWith([
      Match.objectLike({ Expression: "IF(sent >= 50, FILL(events, 0) / sent, 0)", ReturnData: true }),
      Match.objectLike({ Id: "sent", MetricStat: Match.objectLike({ Metric: Match.objectLike({ MetricName: "Send" }) }) }),
      Match.objectLike({
        Id: "events",
        MetricStat: Match.objectLike({
          Period: 86400,
          Stat: "Sum",
          Metric: Match.objectLike({ Namespace: "AWS/SES", MetricName: metricName, Dimensions: [{ Name: "ses:configuration-set", Value: "papyrus-example" }] }),
        }),
      }),
    ]),
  });
}
assert.ok(JSON.stringify(template.findResources("AWS::CloudWatch::Alarm")).includes("AlarmTopic"), "alarms notify the alarm topic");

// The send queue: a dead letter queue after three receives, and a visibility timeout of six times the worker timeout.
template.resourceCountIs("AWS::SQS::Queue", 2);
template.hasResourceProperties("AWS::SQS::Queue", {
  QueueName: newsletterSendQueueName("example"),
  VisibilityTimeout: WORKER_TIMEOUT_SECONDS * 6,
  RedrivePolicy: { maxReceiveCount: SEND_MAX_RECEIVE_COUNT, deadLetterTargetArn: Match.anyValue() },
  SqsManagedSseEnabled: true,
});
template.hasResourceProperties("AWS::SQS::Queue", { QueueName: `${newsletterSendQueueName("example")}-dlq`, MessageRetentionPeriod: 14 * 24 * 60 * 60 });
assert.equal(SEND_MAX_RECEIVE_COUNT, 3);

// The worker: its own function on the same package, one message at a time, concurrency 1, fed by the queue.
const worker = functions.filter((entry) => entry.Properties.Handler === "papyrus_content.newsletter.worker.handler");
assert.equal(worker.length, 1, "one send worker");
assert.equal(worker[0].Properties.FunctionName, newsletterWorkerName("example"));
assert.equal(worker[0].Properties.ReservedConcurrentExecutions, 1);
assert.equal(worker[0].Properties.Timeout, WORKER_TIMEOUT_SECONDS);
assert.ok(WORKER_TIMEOUT_SECONDS * 6 >= worker[0].Properties.Timeout * 6, "visibility timeout is at least six times the function timeout");
for (const name of ["TABLE_NAME", "KEY_PARAMETER", "QUEUE_URL", "CONTENT_ACTIONS_FUNCTION", "SITE_ID"]) {
  assert.ok(name in (worker[0].Properties.Environment?.Variables ?? {}), `the worker has ${name}`);
}
template.resourceCountIs("AWS::Lambda::EventSourceMapping", 1);
template.hasResourceProperties("AWS::Lambda::EventSourceMapping", { BatchSize: 1 });

// One scheduler role and one draft schedule per roundup list, in the list's time zone, naming the task.
template.resourceCountIs("AWS::Scheduler::Schedule", 1);
template.hasResourceProperties("AWS::Scheduler::Schedule", {
  ScheduleExpression: "cron(0 13 ? * FRI *)",
  ScheduleExpressionTimezone: "America/New_York",
  FlexibleTimeWindow: { Mode: "OFF" },
  Target: Match.objectLike({ Input: JSON.stringify({ task: "assemble-roundup", listId: "weekly" }), Arn: Match.anyValue(), RoleArn: Match.anyValue() }),
});
template.hasResourceProperties("AWS::IAM::Role", {
  AssumeRolePolicyDocument: { Statement: [Match.objectLike({ Principal: { Service: "scheduler.amazonaws.com" } })] },
});

// IAM, statement by statement.
type Statement = { Action: string | string[]; Resource: unknown; Condition?: unknown; Effect: string };
const statements = Object.values(template.findResources("AWS::IAM::Policy")).flatMap(
  (policy) => (policy as { Properties: { PolicyDocument: { Statement: Statement[] } } }).Properties.PolicyDocument.Statement,
);
const actionsOf = (statement: Statement) => ([] as string[]).concat(statement.Action);
const ses = statements.filter((statement) => actionsOf(statement).includes("ses:SendEmail"));
assert.equal(ses.length, 2, "the function and the worker may send");
for (const statement of ses) {
  assert.deepEqual(statement.Action, ["ses:SendEmail", "ses:SendRawEmail"]);
  assert.deepEqual(statement.Condition, { StringEquals: { "ses:FromAddress": "newsletter@example.com" } });
  const resources = JSON.stringify(statement.Resource);
  assert.match(resources, new RegExp(`:ses:us-east-1:${account}:identity/example.com`));
  assert.match(resources, new RegExp(`:ses:us-east-1:${account}:configuration-set/papyrus-example`));
}
const ssm = statements.filter((statement) => actionsOf(statement).includes("ssm:GetParameter") && !actionsOf(statement).includes("ssm:PutParameter"));
const ssmResources = ssm.map((statement) => JSON.stringify(statement.Resource));
assert.equal(ssm.length, 3, "key (function), postal address (function), key (worker)");
assert.equal(ssmResources.filter((entry) => entry.includes("parameter/papyrus/example/newsletter-key")).length, 2);
const postal = ssm.find((statement) => JSON.stringify(statement.Resource).includes("postal-address"));
assert.ok(postal);
const postalResources = (postal.Resource as unknown[]).map((entry) => JSON.stringify(entry));
assert.equal(postalResources.length, 2, "exactly the two postal address parameters");
assert.ok(postalResources.some((entry) => entry.endsWith(`:ssm:us-east-1:${account}:parameter/papyrus/example/email/postal-address"]]}`)));
assert.ok(postalResources.some((entry) => entry.endsWith(`:ssm:us-east-1:${account}:parameter/papyrus/email/postal-address"]]}`)));
assert.deepEqual(postalAddressParameterArns(new Stack(new App(), "X", { env: { account, region: "us-east-1" } }), "example").length, 2);
const scheduler = statements.find((statement) => actionsOf(statement).some((action) => action.startsWith("scheduler:")));
assert.ok(scheduler);
assert.deepEqual(scheduler.Action, ["scheduler:CreateSchedule", "scheduler:UpdateSchedule", "scheduler:DeleteSchedule"]);
assert.ok(JSON.stringify(scheduler.Resource).endsWith(`:scheduler:us-east-1:${account}:schedule/default/papyrus-nl-example-*"]]}`));
const passRole = statements.find((statement) => actionsOf(statement).includes("iam:PassRole"));
assert.ok(passRole);
assert.deepEqual(passRole.Condition, { StringEquals: { "iam:PassedToService": "scheduler.amazonaws.com" } });
assert.doesNotMatch(JSON.stringify(passRole.Resource), /\*/, "PassRole names the one scheduler role");
const appsync = statements.find((statement) => actionsOf(statement).includes("appsync:GraphQL"));
assert.ok(appsync);
assert.deepEqual(
  (appsync.Resource as unknown[]).map((entry) => JSON.stringify(entry).split("/types/")[1].replace(/"\]\]\}$/, "")).sort(),
  [...NEWSLETTER_APPSYNC_FIELDS].sort(),
  "the Story, Announcement, Delivery, relation and attachment fields of a roundup issue, and no others",
);
// The records are not reached with an IAM field: a plugin's Lambda cannot be granted a model at the schema, so the function and its worker go through the content-actions door.
assert.ok(!NEWSLETTER_APPSYNC_FIELDS.some((field) => /Announcement|Delivery|SemanticRelation|ModelAttachment/.test(field)), "no Announcement, Delivery, relation or attachment field is granted to the plugin's own role");
assert.ok(!NEWSLETTER_APPSYNC_FIELDS.some((field) => /^Mutation\/fields\/delete/.test(field)), "it deletes nothing");
const schemaSource = readFileSync("amplify/data/schema.ts", "utf8");
const functionGrants = schemaSource.slice(schemaSource.indexOf("function functionGrants"), schemaSource.indexOf("export const schema"));
assert.ok(functionGrants.includes("allow.resource(contentActions)"), "content-actions holds the schema-level model grant the door relies on");
const handlerSource = readFileSync("amplify/functions/content-actions/handler.py", "utf8");
assert.ok(handlerSource.includes("handle_records_door(authoring_client(), arguments)") && handlerSource.includes("RECORDS_DOOR_FIELD"), "content-actions answers the records door");
const sendingSource = readFileSync("amplify/plugins/newsletter/sending.ts", "utf8");
assert.equal((sendingSource.match(/contentActions\.grantInvoke\(/g) ?? []).length, 2, "the function and the send worker may both invoke content-actions");
assert.ok(
  statements.some((statement) => actionsOf(statement).includes("sqs:SendMessage")),
  "the function and the worker can queue",
);
assert.ok(statements.some((statement) => actionsOf(statement).includes("sqs:ReceiveMessage")), "the worker consumes the queue");
const getAccount = statements.filter((statement) => actionsOf(statement).includes("ses:GetAccount"));
assert.equal(getAccount.length, 1);
assert.deepEqual(getAccount[0].Action, "ses:GetAccount");
assert.ok(
  statements.some((statement) => actionsOf(statement).some((action) => action.startsWith("kms:Decrypt")) && JSON.stringify(statement.Resource).includes("Key")),
  "the function can decrypt the table key",
);
const wildcards = statements.filter((statement) => statement.Resource === "*");
assert.deepEqual(
  wildcards.map((statement) => statement.Action).sort(),
  ["ses:DeleteSuppressedDestination", "ses:GetAccount"],
  "the two actions IAM cannot scope to a resource: lifting a suppression and reading the send rate",
);
const sending = statements.filter((statement) => actionsOf(statement).includes("ses:PutConfigurationSetSendingOptions"));
assert.equal(sending.length, 1);
assert.match(JSON.stringify(sending[0].Resource), /configuration-set\/papyrus-example/, "pausing is limited to the site's own configuration set");
assert.ok(!JSON.stringify(sending[0].Resource).includes("identity"));
const invokes = statements.filter((statement) => actionsOf(statement).includes("lambda:InvokeFunction"));
assert.ok(invokes.length >= 3, "the scheduler role, and the function and worker invoking content-actions");

// The AppSync operations function may invoke the newsletter function and nothing else; the content-actions function holds no such grant (a publish tells it nothing).
const operationsStatements = Object.values(operationsTemplate.findResources("AWS::IAM::Policy")).flatMap(
  (policy) => (policy as { Properties: { PolicyDocument: { Statement: Statement[] } } }).Properties.PolicyDocument.Statement,
);
assert.equal(operationsStatements.length, 1);
for (const statement of operationsStatements) {
  assert.deepEqual(statement.Action, "lambda:InvokeFunction");
  assert.ok(JSON.stringify(statement.Resource).endsWith(`:lambda:us-east-1:${account}:function:papyrus-newsletter-example"]]}`));
}
const operationsEnvironment = Object.values(operationsTemplate.findResources("AWS::Lambda::Function")).map(
  (entry) => (entry as FunctionResource).Properties.Environment?.Variables ?? {},
);
assert.ok(operationsEnvironment.some((value) => value.NEWSLETTER_FUNCTION_NAME === "papyrus-newsletter-example"));

// Alerts: the function knows each alert list's rule and approval.
const listsInEnvironment = JSON.parse(newsletterBundledEnvironment(config).LISTS_JSON) as Array<Record<string, unknown>>;
const alertList = listsInEnvironment.find((entry) => entry.kind === "alert");
assert.ok(alertList && "rule" in alertList && alertList.approval === "admin", "alert lists carry rule and approval");
assert.ok(!("rule" in listsInEnvironment.find((entry) => entry.kind === "roundup")!), "roundup lists carry no rule");

// A publish does not call this function (PPY-e3bb2b): the content-actions function is told nothing about it and may invoke nothing here. A Story's page going live
// reaches the announce agent from the Item change feed.
const contentActionsResources = Object.values(operationsTemplate.findResources("AWS::Lambda::Function")) as FunctionResource[];
assert.ok(
  !contentActionsResources.some((entry) => entry.Properties.Environment?.Variables?.PAPYRUS_NEWSLETTER_FUNCTION !== undefined),
  "content-actions is not given the newsletter function's name",
);
const invokeStatements = Object.entries(operationsTemplate.findResources("AWS::IAM::Policy")).filter(([id]) => id.startsWith("ContentActions")).flatMap(
  ([, policy]) => ((policy as any).Properties.PolicyDocument.Statement as Array<{ Action: unknown; Resource: unknown }>),
).filter((statement) => JSON.stringify(statement.Action).includes("lambda:InvokeFunction") && JSON.stringify(statement.Resource).includes("papyrus-newsletter-example"));
assert.equal(invokeStatements.length, 0, "content-actions has no grant to invoke the newsletter function");
assert.ok(!JSON.stringify(template.toJSON()).includes("PAPYRUS_NEWSLETTER_FUNCTION"), "the variable is on no function of the newsletter stack");

// A site with only alert lists schedules nothing.
const alertsOnly = resolveNewsletterConfig(with_({ lists: [base.lists[1]] }));
synthesize(alertsOnly).template.resourceCountIs("AWS::Scheduler::Schedule", 0);

// The CMS routes find the function from the outputs.
const output = outputs.map((value) => (value as { custom: Record<string, { actionsFunction?: unknown }> }).custom.newsletter).filter(Boolean);
assert.equal(output.length, 1);
assert.ok(output[0].actionsFunction);
assert.equal(contentActions.node.id, "ContentActions");

// The key generator creates once, never overwrites, never returns or logs the value.
(async () => {
  const exported: Record<string, any> = {};
  const logs: unknown[] = [];
  vm.runInNewContext(SECURE_STRING_PARAMETER_HANDLER_SOURCE, {
    exports: exported,
    require: (name: string) => (name === "node:crypto" ? require("node:crypto") : assert.fail(`unexpected require ${name}`)),
    console: { log: (...parts: unknown[]) => logs.push(parts), error: (...parts: unknown[]) => logs.push(parts) },
  });
  const puts: Array<Record<string, unknown>> = [];
  class Put { constructor(public input: Record<string, unknown>) {} }
  const ssm = (error?: string) => ({
    send: async (command: Put) => {
      puts.push(command.input);
      if (error) throw Object.assign(new Error(error), { name: error });
      return {};
    },
  });
  const properties = { ParameterName: "/papyrus/example/newsletter-key", Description: "d", Length: "64" };
  const created = await exported.createHandler(ssm(), Put)({ RequestType: "Create", ResourceProperties: properties });
  assert.deepEqual(JSON.parse(JSON.stringify(created)), { PhysicalResourceId: "/papyrus/example/newsletter-key" });
  assert.equal(puts[0].Type, "SecureString");
  assert.equal(puts[0].Overwrite, false);
  assert.match(String(puts[0].Value), /^[A-Za-z0-9]{64}$/);
  assert.ok(!JSON.stringify(created).includes(String(puts[0].Value)));
  await exported.createHandler(ssm("ParameterAlreadyExists"), Put)({ RequestType: "Update", ResourceProperties: properties, PhysicalResourceId: "x" });
  const before = puts.length;
  await exported.createHandler(ssm(), Put)({ RequestType: "Delete", ResourceProperties: properties, PhysicalResourceId: "x" });
  assert.equal(puts.length, before, "delete touches nothing");
  assert.deepEqual(logs, []);
  console.log("newsletter plugin ok");
})().catch((error) => {
  console.error(error);
  process.exit(1);
});

// A site whose settings are large still fits Lambda's environment budget (Shipped on Papyrus 6.18.0: SITE_URLS_JSON 1,050 + LISTS_JSON 893 + THEME_JSON 553 took the function to 3,629 bytes).
// The structured settings travel in the bundle with the text they had as variables, so the function reads the same settings.
{
  const bigUrls: Record<string, unknown> = { style: "directory", types: {} as Record<string, unknown> };
  for (let index = 0; index < 200; index += 1) (bigUrls.types as Record<string, unknown>)[`type-${index}`] = { base: `base-${index}`, label: `Label number ${index}` };
  const bigConfig = { ...config, siteUrls: bigUrls, theme: { ...config.theme, extra: "x".repeat(3000) } } as NewsletterConfig;
  const small = newsletterEnvironment(bigConfig, "t", "k");
  assert.ok(environmentSize(small).total < LAMBDA_ENVIRONMENT_BUDGET_BYTES / 2, "the environment holds names and ids only, whatever the settings weigh");
  const bundled = newsletterBundledEnvironment(bigConfig);
  assert.deepEqual(Object.keys(bundled).sort(), ["LISTS_JSON", "SITE_URLS_JSON", "THEME_JSON"]);
  assert.deepEqual(JSON.parse(bundled.SITE_URLS_JSON), bigUrls, "the function reads the same urls block");
  assert.deepEqual(JSON.parse(bundled.THEME_JSON), bigConfig.theme, "the function reads the same theme");
  assert.ok(environmentSize(bundled).total > LAMBDA_ENVIRONMENT_LIMIT_BYTES, "as environment variables these settings would not have fit");
  const file = bundledEnvironmentFile(bundled)!;
  assert.equal(file.to, "papyrus_environment.json");
  assert.deepEqual("content" in file ? JSON.parse(file.content) : undefined, bundled, "the bundle file holds the variables as they were");
  assert.equal(bundledEnvironmentFile({}), undefined);
}
