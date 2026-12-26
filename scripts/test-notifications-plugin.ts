import assert from "node:assert/strict";
import { App, Stack } from "aws-cdk-lib";
import { Match, Template } from "aws-cdk-lib/assertions";
import { AttributeType, Table } from "aws-cdk-lib/aws-dynamodb";
import { Architecture, Code, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import { schemaWithPlugins } from "../amplify/data/schema";
import { resolveNotificationsConfig, type NotificationsConfig } from "../amplify/plugins/notifications/config";
import {
  CADUCUS_REQUIREMENT,
  EMAIL_HAND_OVER_FIELDS,
  EMAIL_SETTLE_FIELDS,
  HANDLERS,
  notificationsXName,
  notificationsLinkedInName,
  NOTIFICATIONS_REQUIREMENTS,
  notificationsAlarmNames,
  notificationsPauseAlarmNames,
  notificationsEmailName,
  notificationsBundledEnvironment,
  notificationsEnvironment,
  notificationsFunctionName,
  notificationsManifest,
  notificationsOperatorsParameterName,
  notificationsPlugin,
  overrideNotificationsCodeForTests,
  X_SETTLE_FIELDS,
} from "../amplify/plugins/notifications/papyrus.plugin";
import { announcementsRequirements } from "../amplify/functions/announcements/resource";
import { pipInstallSteps } from "../amplify/functions/shared/python-bundle";
import { KNOWN_PLUGINS, resolvePlugins } from "../amplify/plugins/registry";
import { wirePlugins } from "../amplify/plugins/wire";
process.env.PAPYRUS_TENANT_ID = "example-tenant"; // the site build's tenant (docs/multi-tenancy.md): the X spend counter is keyed by it
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { readSiteUrls, siteUrlsEnvironment } from "../amplify/publication/site-urls";

const computeRoleArn = "arn:aws:iam::123456789012:role/AmplifyComputeRole-abc";
const account = "123456789012";
const base = {
  name: "notifications",
  siteId: "example",
  siteOrigin: "https://news.example.com",
  computeRoleArn,
  sendingDomain: "example.com",
  fromAddress: "notifications@example.com",
  fromName: "Example News",
  theme: { accent: "#aa3300", text: "#111111", background: "#ffffff" },
  lists: [{ id: "stories", name: "New stories", description: "Every published story.", rule: { sections: ["News"] } }],
  consent: "I agree to get the emails I choose from Example News and can unsubscribe at any time.",
};
const refuses = (request: Record<string, unknown>, pattern: RegExp, message?: string) =>
  assert.throws(() => resolveNotificationsConfig(request as never), pattern, message);

// The manifest and the registry agree; it adds no model, guest access, panel or static file, and one operation: the test send (PPY-e490d0).
assert.equal(KNOWN_PLUGINS.notifications, notificationsPlugin);
assert.deepEqual(notificationsManifest, {
  name: "notifications", contract: 1, models: [], queries: [], mutations: ["notificationsTestSend"], guest: { mutations: [] }, newsroomPanels: [], staticAssets: [],
});
assert.deepEqual(Object.keys(notificationsPlugin.schemaDefinitions()), ["notificationsTestSend"], "no GraphQL models, so no AppSync realtime");
assert.deepEqual(Object.keys(notificationsPlugin.functions()), ["notificationsOps"]);
{
  // A site that sends through `notifications` and has no `newsletter` plugin must have every operation the issue commands call
  // (`papyrus announcements issues list|show`, `deliveries test-send`): this gap shipped once, with the commands built on the newsletter plugin's operations.
  const schema = schemaWithPlugins(notificationsPlugin.schemaDefinitions()).transform().schema;
  const lines = schema.split("\n");
  const python = (file: string) => readFileSync(path.join(process.cwd(), "src/papyrus_content", file), "utf8");
  const calledByTestSend = /\{ (notifications\w+)\(input: \$input\) \}/.exec(python("newsletter/signed_in.py"))?.[1];
  assert.equal(calledByTestSend, "notificationsTestSend", "the command asks the notifications plugin's operation");
  assert.ok(lines.some((line) => line.includes(`${calledByTestSend}(`)), `${calledByTestSend} is in a notifications-only site's schema`);
  // issues list and show, and the test send's read of the issue, read the Delivery model (get, and the account index newest first): announcements/roundup_issues.py.
  assert.ok(lines.some((line) => line.startsWith("type Delivery @model")), "the Delivery model (getDelivery) is in the schema");
  assert.ok(lines.some((line) => line.includes('queryField: "listDeliveriesByAccountKeyAndCreatedAt"')), "the account index issues list reads is in the schema");
  const line = lines.find((entry) => entry.includes("notificationsTestSend("))!;
  assert.match(line, /input: AWSJSON/);
  assert.match(line, /@function\(/, "handled by the thin operations function");
  for (const group of ["editor", "admin"]) assert.match(line, new RegExp(`"${group}"`));
  assert.ok(!/@aws_(api_key|iam)/.test(line), "closed to guests");
  assert.notEqual(schema, schemaWithPlugins({}).transform().schema);
  assert.match(python("announcements/roundup_issues.py"), /for_account\(records\.EMAIL/, "issues list reads the account's email Deliveries through the index named above");
}

// Config: defaults, derived names and refusals that stop the synth.
const config = resolvePlugins([base])[0].config as NotificationsConfig;
assert.equal(config.configurationSet, "papyrus-example");
assert.equal(config.basePath, "");
assert.equal(config.confirmWindowHours, 72, "the newsletter's promise to readers by default");
assert.equal(resolveNotificationsConfig({ ...base, confirmWindowHours: 24 } as never).confirmWindowHours, 24);
refuses({ ...base, confirmWindowHours: 1.5 }, /confirmWindowHours must be a whole number of hours/);
refuses({ ...base, consent: undefined }, /notifications plugin consent/, "the form's consent wording is required");
assert.deepEqual(config.lists, [{ id: "stories", name: "New stories", description: "Every published story.", rule: { sections: ["News"] }, approval: "admin" }]);
assert.equal(resolveNotificationsConfig({ ...base, lists: [{ ...base.lists[0], approval: "none" }] } as never).lists[0].approval, "none");
refuses({ ...base, siteId: "Bad Id" }, /notifications plugin siteId/);
refuses({ ...base, siteOrigin: "http://news.example.com" }, /notifications plugin siteOrigin/);
refuses({ ...base, fromAddress: "x@other.example" }, /notifications plugin fromAddress must be an address on example.com/);
refuses({ ...base, lists: [] }, /lists must be a list of 1 to 20 lists/);
refuses({ ...base, lists: [base.lists[0], base.lists[0]] }, /duplicate ids: stories/);
refuses({ ...base, lists: [{ ...base.lists[0], approval: "sometimes" }] }, /approval must be "admin" or "none"/);
refuses({ ...base, lists: [{ ...base.lists[0], kind: "alert" }] }, /kind must be "story.published" or "roundup"/);
// A roundup list (the newsletter's weekly issue, moved by PPY-6b2d35) is never sent each story, so it names no rule.
const roundup = { id: "weekly", name: "Weekly roundup", description: "", kind: "roundup" };
assert.equal(resolveNotificationsConfig({ ...base, lists: [base.lists[0], roundup] } as never).lists[1].kind, "roundup");
refuses({ ...base, lists: [{ ...roundup, rule: { sections: ["News"] } }] }, /roundup list, which is never sent each story/);
// Old newsletter links are off unless asked for, and the old key is read only then.
assert.equal(config.legacyNewsletterLinks, false);
refuses({ ...base, legacyNewsletterLinks: "yes" }, /legacyNewsletterLinks must be true or false/);
const periodic = resolveNotificationsConfig({ ...base, lists: [{ ...base.lists[0], cadence: "daily", sendAt: { time: "06:00" }, timeZone: "America/New_York" }] } as never);
assert.deepEqual(periodic.lists[0].sendAt, { time: "06:00" }, "a periodic list keeps its local send time");
assert.equal(resolveNotificationsConfig({ ...base, lists: [{ ...base.lists[0], selected: true }] } as never).lists[0].selected, true);
assert.equal("selected" in config.lists[0], false, "no selected means Off, as before");
assert.deepEqual((notificationsPlugin.publicSettings(resolveNotificationsConfig({ ...base, lists: [{ ...base.lists[0], selected: true }] } as never)) as { lists: unknown[] }).lists, [{ id: "stories", name: "New stories", description: "Every published story.", selected: true }]);
refuses({ ...base, lists: [{ ...base.lists[0], selected: "yes" }] }, /selected must be true or false/);
refuses({ ...base, lists: [{ ...base.lists[0], family: "new-stories" }] }, /family/i); // there are no families: a reader may hold any list
refuses({ ...base, lists: [{ ...base.lists[0], cadence: "hourly" }] }, /cadence must be one of/);
refuses({ ...base, lists: [{ ...base.lists[0], cadence: "daily" }] }, /sendAt/);
refuses({ ...base, lists: [{ ...base.lists[0], cadence: "each", timeZone: "America/New_York" }] }, /names no sendAt or timeZone/);
refuses({ ...base, theme: { ...base.theme, accent: "red;}" } }, /notifications plugin theme.accent/, "an unsafe theme stops the synth, worded for this plugin");
refuses({ ...base, extra: 1 }, /unknown settings: extra/);
{
  const previous = process.env.PAPYRUS_COMPUTE_ROLE_ARN;
  try {
    delete process.env.PAPYRUS_COMPUTE_ROLE_ARN;
    const { computeRoleArn: _omitted, ...withoutRole } = base;
    refuses(withoutRole, /notifications plugin computeRoleArn/);
  } finally {
    if (previous !== undefined) process.env.PAPYRUS_COMPUTE_ROLE_ARN = previous;
  }
}

// Caducus is pinned exactly; the requirement file the bundler installs says the same.
assert.equal(CADUCUS_REQUIREMENT, "caducus[notify]==0.8.0");
assert.ok(NOTIFICATIONS_REQUIREMENTS.includes(CADUCUS_REQUIREMENT));
const requirements = readFileSync(new URL("../amplify/plugins/notifications/function/requirements.txt", import.meta.url), "utf8").split("\n");
assert.ok(requirements.includes(CADUCUS_REQUIREMENT), "requirements.txt pins the same Caducus");

// The announcements function answers `announcementsXStatus`, which reports the Caducus installed in the function that answers: it carries the sender's own pin (PPY-dc0ae8),
// in a package-mode (site) bundle and in a checkout bundle.
assert.deepEqual(announcementsRequirements, [CADUCUS_REQUIREMENT]);
assert.ok(pipInstallSteps({ noDeps: true, requirements: announcementsRequirements }, {}).some((step) => step.includes(CADUCUS_REQUIREMENT)), "a site bundle of the announcements function installs Caducus");
assert.ok(readFileSync(new URL("../amplify/functions/announcements/requirements.txt", import.meta.url), "utf8").split("\n").includes(CADUCUS_REQUIREMENT), "a checkout bundle of the announcements function installs it too");

// Environment: names, theme and lists, no secrets.
const environment = notificationsEnvironment(config, { table: "t", operators: notificationsOperatorsParameterName("example"), key: "/k" });
assert.equal(environment.SITE_ID, "example");
assert.equal(environment.OPERATORS_PARAMETER, "/papyrus/example/notifications/operators");
assert.equal(environment.THEME_JSON, undefined, "the theme travels in the bundle");
assert.deepEqual(JSON.parse(notificationsBundledEnvironment(config).THEME_JSON), base.theme);
assert.deepEqual(JSON.parse(notificationsBundledEnvironment(config).LISTS_JSON), config.lists);
assert.equal(environment.LEGACY_NEWSLETTER_KEY_PARAMETER, undefined, "no old-link key unless asked for");
assert.equal(notificationsBundledEnvironment(config).SITE_URLS_JSON, undefined, "a site without projection.json hands over no URL settings");

// The announce agent names a Story's page from the site's own URL settings (PPY-8086a8): the urls block of projection.json, as the projector reads it.
const siteDirectory = mkdtempSync(path.join(tmpdir(), "papyrus-site-urls-"));
const mom = { style: "directory", types: { post: { base: "posts", label: "Posts" }, article: { base: "articles", label: "Articles" } } };
writeFileSync(path.join(siteDirectory, "projection.json"), JSON.stringify({ site: { name: "Machines on Machines" }, urls: mom, nav: [] }));
const withSite = resolveNotificationsConfig(base as never, { staticDir: siteDirectory });
assert.deepEqual(withSite.siteUrls, mom);
assert.deepEqual(JSON.parse(notificationsBundledEnvironment(withSite).SITE_URLS_JSON), mom, "the functions get the urls block, and only it");
assert.equal(resolveNotificationsConfig(base as never, { staticDir: path.join(siteDirectory, "missing") }).siteUrls, undefined);
assert.deepEqual(siteUrlsEnvironment(undefined), {});
writeFileSync(path.join(siteDirectory, "projection.json"), JSON.stringify({ site: { name: "x" }, urls: ["not", "settings"] }));
assert.throws(() => readSiteUrls(siteDirectory), /urls .* must be an object/);
const legacyConfig = resolveNotificationsConfig({ ...base, legacyNewsletterLinks: true } as never);
assert.equal(
  notificationsEnvironment(legacyConfig, { table: "t", operators: "/o", key: "/k" }).LEGACY_NEWSLETTER_KEY_PARAMETER,
  "/papyrus/example/newsletter-key",
  "the key the newsletter plugin generated and retained",
);
assert.equal(environment.CONSENT, base.consent);
assert.equal(environment.CONFIRM_WINDOW_SECONDS, "259200");
assert.equal((notificationsPlugin.publicSettings(config) as { consent: string }).consent, base.consent, "the subscribe form shows the stored wording");
assert.ok(!JSON.stringify(environment).includes("@example.com") || environment.FROM_ADDRESS === "notifications@example.com");

// A site without plugins touches nothing.
wirePlugins(new Proxy({}, { get: () => assert.fail("a site without plugins must not touch the backend") }), [], undefined as never);

/** The announcements function's three model tables, as the site's data stack holds them. */
function announcementTables(dataStack: Stack) {
  return Object.fromEntries(
    ["AnnouncementSettings", "XConnection"].map((name) => [name, new Table(dataStack, name, { partitionKey: { name: "id", type: AttributeType.STRING } })]),
  );
}

// Synthesis. The Python asset is a pip install, so the test uses inline code in its place.
overrideNotificationsCodeForTests(Code.fromInline("def handler(event, context): pass"));
function synthesize(settings: NotificationsConfig = config) {
  const app = new App();
  const awsEnvironment = { account, region: "us-east-1" };
  const outputs: unknown[] = [];
  const stacks: Stack[] = [];
  const dataStack = new Stack(app, "Data", { env: awsEnvironment });
  const operations = new Function(dataStack, "NotificationsOps", {
    runtime: Runtime.PYTHON_3_12, architecture: Architecture.ARM_64, handler: "handler.handler", code: Code.fromInline("x"),
  });
  const backend = {
    data: { resources: { tables: announcementTables(dataStack), graphqlApi: { apiId: "api" }, cfnResources: { cfnGraphqlApi: { attrGraphQlUrl: "https://x.test/graphql" } } } },
    notificationsOps: { resources: { lambda: operations } },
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
  wirePlugins(backend, [{ plugin: notificationsPlugin, config: settings }], contentActions);
  return { template: Template.fromStack(stacks[0]), dataTemplate: Template.fromStack(dataStack), outputs, stacks };
}

const { template, dataTemplate, outputs, stacks } = synthesize();
assert.deepEqual(stacks.map((stack) => stack.node.id), ["notifications"], "one stack, and only where the plugin is enabled");

// The test send's thin AppSync function may invoke the email function and nothing else, and names it in its environment (additions only: no existing resource changes).
dataTemplate.hasResourceProperties("AWS::Lambda::Function", {
  Environment: { Variables: Match.objectLike({ NOTIFICATIONS_EMAIL_FUNCTION_NAME: notificationsEmailName("example") }) },
});
const invokers = Object.values(dataTemplate.findResources("AWS::IAM::Policy")).flatMap((policy) =>
  (policy.Properties.PolicyDocument.Statement as Array<{ Action: unknown; Resource: unknown }>).filter((statement) => statement.Action === "lambda:InvokeFunction"),
);
assert.equal(invokers.length, 1, "exactly one invoke statement");
assert.ok(JSON.stringify(invokers[0].Resource).endsWith(`:function:${notificationsEmailName("example")}"]]}`), "it may invoke the email function and nothing else");

// The table: retained, customer-managed key, TTL, byRecipient and byList, no point-in-time recovery.
template.resourceCountIs("AWS::DynamoDB::Table", 1);
template.hasResource("AWS::DynamoDB::Table", {
  DeletionPolicy: "Retain",
  Properties: {
    TableName: "papyrus-notifications-example",
    BillingMode: "PAY_PER_REQUEST",
    KeySchema: [{ AttributeName: "pk", KeyType: "HASH" }, { AttributeName: "sk", KeyType: "RANGE" }],
    TimeToLiveSpecification: { AttributeName: "expiresAt", Enabled: true },
    SSESpecification: { SSEEnabled: true, SSEType: "KMS", KMSMasterKeyId: Match.anyValue() },
    PointInTimeRecoverySpecification: { PointInTimeRecoveryEnabled: false },
    GlobalSecondaryIndexes: [
      {
        IndexName: "byRecipient",
        KeySchema: [{ AttributeName: "recipientKey", KeyType: "HASH" }, { AttributeName: "queuedAt", KeyType: "RANGE" }],
        Projection: { ProjectionType: "ALL" },
      },
      { IndexName: "byList", KeySchema: [{ AttributeName: "gsiList", KeyType: "HASH" }], Projection: { ProjectionType: "KEYS_ONLY" } },
    ],
  },
});
template.hasResource("AWS::KMS::Key", { DeletionPolicy: "Retain", Properties: { EnableKeyRotation: true } });
template.resourceCountIs("Custom::SecureStringParameter", 1);
template.hasResourceProperties("Custom::SecureStringParameter", { ParameterName: "/papyrus/example/notifications/recipient-key" });

// Four Python arm64 functions with the right handlers, names and timeouts.
const functions = template.findResources("AWS::Lambda::Function");
const ours = Object.values(functions).filter((entry) => (entry as { Properties: { Handler?: string } }).Properties.Handler?.startsWith("papyrus_content."));
assert.equal(ours.length, 8, "router, email, x, linkedin, flush, SES events, the runner's broadcast function, and the pause (no newsletter on this site)");
for (const [handler, name] of [
  [HANDLERS.router, notificationsFunctionName("example")],
  [HANDLERS.email, notificationsEmailName("example")],
  [HANDLERS.x, notificationsXName("example")],
  [HANDLERS.linkedin, notificationsLinkedInName("example")],
  [HANDLERS.flush, "papyrus-notifications-flush-example"],
  [HANDLERS.sesEvents, "papyrus-notifications-ses-example"],
  [HANDLERS.pause, "papyrus-notifications-pause-example"],
  [HANDLERS.broadcast, "papyrus-notifications-broadcast-example"],
] as const) {
  template.hasResourceProperties("AWS::Lambda::Function", {
    Handler: handler, FunctionName: name, Runtime: "python3.12", Architectures: ["arm64"],
    Environment: { Variables: Match.objectLike({ SITE_ID: "example", TABLE_NAME: Match.anyValue() }) },
  });
}
template.hasResourceProperties("AWS::Lambda::Function", { FunctionName: notificationsEmailName("example"), ReservedConcurrentExecutions: 1 });
template.hasResourceProperties("AWS::Lambda::Function", {
  FunctionName: notificationsFunctionName("example"),
  DeadLetterConfig: { TargetArn: Match.anyValue() },
});

// X: its queue (one consumer, one message at a time, the Lambda maximum to wait out X's rate limit), its dead letter queue, and only the announcements stores and parameters.
template.hasResourceProperties("AWS::Lambda::Function", { FunctionName: notificationsXName("example"), ReservedConcurrentExecutions: 1, Timeout: 900 });
template.hasResourceProperties("AWS::SQS::Queue", {
  QueueName: "papyrus-notifications-example-x",
  RedrivePolicy: { maxReceiveCount: 3, deadLetterTargetArn: Match.anyValue() },
  VisibilityTimeout: 5400,
  SqsManagedSseEnabled: true,
});
template.hasResourceProperties("AWS::Lambda::EventSourceMapping", { FunctionResponseTypes: ["ReportBatchItemFailures"], BatchSize: 1 });
template.hasResourceProperties("AWS::Lambda::Function", {
  FunctionName: notificationsXName("example"),
  Environment: { Variables: Match.objectLike({ X_QUEUE_URL: Match.anyValue(), X_API_BASE: "https://api.x.com", ANNOUNCEMENT_SETTINGS_TABLE: Match.anyValue(), X_CONNECTION_TABLE: Match.anyValue(), PAPYRUS_TENANT_ID: "example-tenant", PAPYRUS_MONITORING_TABLE_PARAMETER: "/papyrus/monitoring/table-name" }) },
});
// The router, email, flush and SES functions hold no grant on the announcement stores, so they must not be wired to read them at cold start (the signup answered 502).
for (const name of [notificationsFunctionName("example"), notificationsEmailName("example"), "papyrus-notifications-flush-example", "papyrus-notifications-ses-example"]) {
  const [fn] = Object.values(template.findResources("AWS::Lambda::Function", { Properties: { FunctionName: name } })) as Array<{ Properties: { Environment: { Variables: Record<string, string> } } }>;
  assert.equal(fn.Properties.Environment.Variables.X_CONNECTION_TABLE, undefined, `${name} is not wired for X`);
  assert.equal(fn.Properties.Environment.Variables.ANNOUNCEMENT_SETTINGS_TABLE, undefined, `${name} does not read the announcement settings`);
}
template.hasResourceProperties("AWS::Lambda::Function", { FunctionName: "papyrus-notifications-broadcast-example", Environment: { Variables: Match.objectLike({ X_CONNECTION_TABLE: Match.anyValue() }) } });
assert.match(JSON.stringify(template.findResources("AWS::IAM::Policy")), /parameter\/papyrus\/example\/announcements\/x\/\*/, "the account's token parameters, and no other of the site's");
// The X spend counter is in the shared ledger (PPY-fa165c): the consumer reads and adds to this site's X rows only, by the leading key, and the site has no spend table of its own.
assert.match(JSON.stringify(template.findResources("AWS::IAM::Policy")), /"dynamodb:LeadingKeys":\["SPEND#example-tenant#x:\*"\]/, "the spend ledger grant is this tenant's X rows");
assert.doesNotMatch(JSON.stringify(template.toJSON()), /ANNOUNCEMENT_SPEND_TABLE/, "no spend table of the site's own");

// LinkedIn: its own queue and dead letter queue, one consumer a message at a time, wired to the connection's row and its own token parameters only, and the marker that tells the owner's
// mode switch a sender is installed.
template.hasResourceProperties("AWS::Lambda::Function", { FunctionName: notificationsLinkedInName("example"), ReservedConcurrentExecutions: 1, Timeout: 900 });
template.hasResourceProperties("AWS::SQS::Queue", {
  QueueName: "papyrus-notifications-example-linkedin",
  RedrivePolicy: { maxReceiveCount: 3, deadLetterTargetArn: Match.anyValue() },
  VisibilityTimeout: 5400,
  SqsManagedSseEnabled: true,
});
template.hasResourceProperties("AWS::Lambda::Function", {
  FunctionName: notificationsLinkedInName("example"),
  Environment: { Variables: Match.objectLike({ LINKEDIN_QUEUE_URL: Match.anyValue(), LINKEDIN_CONNECTION_TABLE: Match.anyValue(), LINKEDIN_REFRESH_LEASE_SECONDS: Match.anyValue(), PAPYRUS_TENANT_ID: "example-tenant" }) },
});
for (const name of [notificationsFunctionName("example"), notificationsEmailName("example"), "papyrus-notifications-flush-example", "papyrus-notifications-ses-example"]) {
  const [fn] = Object.values(template.findResources("AWS::Lambda::Function", { Properties: { FunctionName: name } })) as Array<{ Properties: { Environment: { Variables: Record<string, string> } } }>;
  assert.equal(fn.Properties.Environment.Variables.ANNOUNCEMENT_SETTINGS_TABLE, undefined, `${name} does not read the announcement settings`);
}
assert.match(JSON.stringify(template.findResources("AWS::IAM::Policy")), /parameter\/papyrus\/example\/announcements\/linkedin\/\*/, "the author's token parameters");
template.hasResourceProperties("AWS::SSM::Parameter", { Name: "/papyrus/example/announcements/linkedin/sender", Value: "installed" });

// Everything the LinkedIn function touches from start to a finished post has a grant, and nothing it does not touch has one: the runtime's start (the notifications table, the recipient key),
// the connection's row, its token parameters, the Delivery's close through the site's API, and its own queue. It reads no operators' list, no spend ledger, no announcement settings.
const policyOfFunction = (functionId: string) => JSON.stringify(Object.entries(template.findResources("AWS::IAM::Policy")).filter(([id]) => id.startsWith(functionId)).map(([, entry]) => entry));
const linkedInPolicy = policyOfFunction("LinkedInFunction");
assert.match(linkedInPolicy, /parameter\/papyrus\/example\/notifications\/recipient-key/, "the runtime reads the recipient key at start");
assert.doesNotMatch(linkedInPolicy, /notifications\/operators/, "the LinkedIn function never reads the operators' list");
assert.match(linkedInPolicy, /dynamodb:PutItem/, "the notifications table's delivery log");
assert.ok(linkedInPolicy.includes("NotificationsTable"), "the notifications table is granted");
assert.ok(linkedInPolicy.includes("XConnection") || /announcements/.test(linkedInPolicy), "the connection's row is granted");
assert.match(linkedInPolicy, /ssm:PutParameter/, "a refresh saves the next token");
assert.match(linkedInPolicy, /sqs:ReceiveMessage/, "the consumer reads its own queue");
assert.ok(linkedInPolicy.includes("LinkedInQueue"), "its own queue only");
for (const field of X_SETTLE_FIELDS) assert.ok(linkedInPolicy.includes(`types/${field}"`), `the LinkedIn function may call ${field}`);
assert.ok(!linkedInPolicy.includes("SES") && !/ses:/.test(linkedInPolicy), "the LinkedIn function mails nothing");
assert.ok(!linkedInPolicy.includes("SPEND#") && !linkedInPolicy.includes("AnnouncementSettings"), "no spend ledger and no announcement settings");
assert.ok(!linkedInPolicy.includes("announcements/x/"), "not the X account's token parameters");
const variablesOfFunction = (name: string): Record<string, string> =>
  (Object.values(template.findResources("AWS::Lambda::Function", { Properties: { FunctionName: name } })) as Array<{ Properties: { Environment: { Variables: Record<string, string> } } }>)[0].Properties.Environment.Variables;
const routerVariableNames = new Set(Object.keys(variablesOfFunction(notificationsFunctionName("example"))));
const linkedInOwnVariableNames = Object.keys(variablesOfFunction(notificationsLinkedInName("example"))).filter((name) => !routerVariableNames.has(name)).sort();
const linkedInGrants = JSON.parse(readFileSync("amplify/plugins/notifications/linkedin-function-grants.json", "utf8")) as { parametersRead: string[]; parametersReadAndWritePrefixes: string[]; environmentNamesBeyondTheRouters: string[] };
assert.deepEqual(linkedInOwnVariableNames, [...linkedInGrants.environmentNamesBeyondTheRouters].sort(), "the LinkedIn function is wired to exactly the stores its role covers (no X settings, spend ledger or X endpoints)");
const linkedInParameterResources = [...new Set(linkedInPolicy.match(/parameter\/papyrus\/example\/[A-Za-z0-9/*_-]+/g) ?? [])].sort();
assert.deepEqual(
  linkedInParameterResources,
  [...linkedInGrants.parametersRead.map((name) => `parameter/papyrus/example/${name}`), ...linkedInGrants.parametersReadAndWritePrefixes.map((prefix) => `parameter/papyrus/example/${prefix}*`)].sort(),
  "the parameters the LinkedIn role grants are exactly the ones the grants file lists, which function_grants_test.py runs the real handler against",
);

// Queues: the email queue, the x queue and the dead letter queues, each dead letter queue watched by an alarm with no action.
template.resourceCountIs("AWS::SQS::Queue", 7);
template.hasResourceProperties("AWS::SQS::Queue", {
  QueueName: "papyrus-notifications-example-email",
  RedrivePolicy: { maxReceiveCount: 3, deadLetterTargetArn: Match.anyValue() },
  SqsManagedSseEnabled: true,
});
template.hasResourceProperties("AWS::Lambda::EventSourceMapping", { FunctionResponseTypes: ["ReportBatchItemFailures"], BatchSize: 10 });
const alarmNames = notificationsAlarmNames("example");
template.resourceCountIs("AWS::CloudWatch::Alarm", 6);
for (const alarmName of Object.values(alarmNames)) {
  template.hasResourceProperties("AWS::CloudWatch::Alarm", {
    AlarmName: alarmName, Namespace: "AWS/SQS", MetricName: "ApproximateNumberOfMessagesVisible", Threshold: 1,
    ComparisonOperator: "GreaterThanOrEqualToThreshold", TreatMissingData: "notBreaching",
  });
}
// Without the newsletter plugin the site gets the newsletter's two rate alarms under its own names, and a pause.
for (const [alarmName, threshold] of [[notificationsPauseAlarmNames("example").bounce, 0.04], [notificationsPauseAlarmNames("example").complaint, 0.0008]] as const) {
  template.hasResourceProperties("AWS::CloudWatch::Alarm", { AlarmName: alarmName, Threshold: threshold, ComparisonOperator: "GreaterThanThreshold", TreatMissingData: "notBreaching" });
}
assert.deepEqual(Object.values(notificationsPauseAlarmNames("example")), ["papyrus-notifications-example-bounce-rate", "papyrus-notifications-example-complaint-rate"], "python pause.alarm_names");
template.hasResourceProperties("AWS::Events::Rule", {
  EventPattern: {
    source: ["aws.cloudwatch"],
    "detail-type": ["CloudWatch Alarm State Change"],
    detail: { alarmName: Object.values(notificationsPauseAlarmNames("example")), state: { value: ["ALARM"] } },
  },
});
assert.match(JSON.stringify(template.findResources("AWS::IAM::Policy")), /ses:PutConfigurationSetSendingOptions/);
for (const entry of Object.values(template.findResources("AWS::CloudWatch::Alarm"))) {
  const properties = (entry as { Properties: Record<string, unknown> }).Properties;
  assert.equal(properties.AlarmActions, undefined, "no alarm listener per site: the operator piece reads every alarm");
}

// Rules: a minute schedule for the flush, and SES events of this site's configuration set only for mail Caducus tagged.
template.hasResourceProperties("AWS::Events::Rule", { ScheduleExpression: "rate(1 minute)" });
template.hasResourceProperties("AWS::Events::Rule", {
  EventPattern: {
    source: ["aws.ses"],
    detail: {
      mail: {
        $or: [
          { tags: { "ses:configuration-set": ["papyrus-example"], site: ["example"], delivery: [{ exists: true }] } },
          { tags: { "ses:configuration-set": ["papyrus-example"], site: ["example"], kind: ["test"] } },
        ],
      },
    },
  },
});
assert.ok(!JSON.stringify(template.toJSON()).match(/"(open|click|Open|Click)"/), "open and click events are never enabled");

// IAM: sending only from the configured address through this site's identity and set; the operators and key parameters only.
const policies = JSON.stringify(template.findResources("AWS::IAM::Policy"));
assert.match(policies, /ses:SendEmail/);
// The SES v2 GetAccount API is authorised by ses:GetAccount; sesv2:GetAccount does not exist and the email function was denied (found 2026-11-10 on Machines on Machines).
assert.match(policies, /"ses:GetAccount"/);
assert.doesNotMatch(policies, /sesv2:/);
assert.match(policies, /"ses:FromAddress":"notifications@example.com"/);
assert.match(policies, /identity\/example.com/);
assert.match(policies, /configuration-set\/papyrus-example/);
assert.match(policies, /parameter\/papyrus\/example\/notifications\/operators/);
assert.match(policies, /types\/Query\/fields\/getPublishedItem/);
// The one write to the site's API: the X function closes a Delivery's attempt after a post (PPY-8037b8). It never writes content.
// The flush function closes an email Delivery (PPY-de0b7a): its attempt and counts, the link to each Story that went, and the next issue's words. Neither writes a Story.
assert.deepEqual([...new Set(policies.match(/types\/Mutation\/fields\/\w+/g) ?? [])].sort(), EMAIL_SETTLE_FIELDS.filter((field) => field.startsWith("Mutation/")).map((field) => `types/${field}`).sort());
assert.doesNotMatch(policies, /fields\/(create|update|delete)(Item|PublishedItem)"/);
const policyOf = (functionId: string) => JSON.stringify(Object.entries(template.findResources("AWS::IAM::Policy")).filter(([id]) => id.startsWith(functionId)).map(([, entry]) => entry));
for (const field of EMAIL_SETTLE_FIELDS) assert.ok(policyOf("FlushFunction").includes(`types/${field}"`), `the flush function may call ${field}`);
for (const field of EMAIL_HAND_OVER_FIELDS) assert.ok(policyOf("BroadcastFunction").includes(`types/${field}"`), `the broadcast function may call ${field}`);
assert.ok(!policyOf("BroadcastFunction").includes("types/Mutation/"), "the broadcast function checks the site's records and writes none");
assert.ok(!policyOf("BroadcastFunction").includes("ses:Send") && !policyOf("FlushFunction").includes("ses:Send"), "only the email function mails");
assert.match(policyOf("BroadcastFunction"), /"sqs:SendMessage"[^}]*?"Resource":\{"Fn::GetAtt":\["EmailQueue/, "the broadcast function queues an approved email on the site's existing email queue");
template.hasResourceProperties("AWS::Lambda::Function", { FunctionName: "papyrus-notifications-flush-example", ReservedConcurrentExecutions: 1, Environment: { Variables: Match.objectLike({ PAPYRUS_TENANT_ID: "example-tenant" }) } });
assert.match(policies, /types\/Query\/fields\/getDelivery/);
assert.ok(!/"ses:\*"|"sqs:\*"|"dynamodb:\*"/.test(policies));

// Only the CMS role may invoke the router (a resource policy); no principal "*".
template.hasResourceProperties("AWS::Lambda::Permission", {
  FunctionName: Match.anyValue(), Action: "lambda:InvokeFunction", Principal: computeRoleArn,
});
assert.ok(!/"Principal":"\*"/.test(JSON.stringify(template.findResources("AWS::Lambda::Permission"))));

// A publish does not call the router (PPY-e3bb2b): the content-actions function is told nothing about it and holds no grant to invoke it.
const contentActionsFunctions = Object.values(dataTemplate.findResources("AWS::Lambda::Function")) as Array<{ Properties: { Environment?: { Variables?: Record<string, string> } } }>;
assert.ok(!contentActionsFunctions.some((entry) => entry.Properties.Environment?.Variables?.PAPYRUS_NOTIFICATIONS_FUNCTION !== undefined));
assert.ok(contentActionsFunctions.some((entry) => entry.Properties.Environment?.Variables?.PAPYRUS_PLUGINS === "notifications"));
assert.doesNotMatch(JSON.stringify(dataTemplate.findResources("AWS::IAM::Policy")), /function:papyrus-notifications-example/);

// Outputs: public settings (no secrets) and the function the routes invoke.
assert.equal(outputs.length, 2);
const published = (outputs[1] as { custom: { papyrusPlugins: { notifications: Record<string, unknown> } } }).custom.papyrusPlugins.notifications;
assert.deepEqual(Object.keys(published).sort(), ["basePath", "consent", "contract", "fromName", "lists", "theme"]);
assert.deepEqual(published.lists, [{ id: "stories", name: "New stories", description: "Every published story." }]);
assert.ok(!JSON.stringify(published).includes("computeRoleArn"));
assert.deepEqual(Object.keys((outputs[0] as { custom: { notifications: object } }).custom.notifications), ["actionsFunction", "xQueueUrl", "linkedInQueueUrl"]);

// A site that also has the newsletter plugin: the newsletter owns the rate alarms and the pause, so none is added here.
{
  const app = new App();
  const awsEnvironment = { account, region: "us-east-1" };
  const stacks: Stack[] = [];
  const dataStack = new Stack(app, "Data", { env: awsEnvironment });
  const backend = {
    data: { resources: { tables: announcementTables(dataStack), graphqlApi: { apiId: "api" }, cfnResources: { cfnGraphqlApi: { attrGraphQlUrl: "https://x.test/graphql" } } } },
    createStack: (name: string) => {
      const stack = new Stack(app, name, { env: awsEnvironment });
      stacks.push(stack);
      return stack;
    },
    addOutput: () => undefined,
  };
  const contentActions = new Function(dataStack, "ContentActions", {
    runtime: Runtime.PYTHON_3_12, architecture: Architecture.ARM_64, handler: "handler.handler", code: Code.fromInline("x"),
  });
  const newsletterStub = { manifest: { name: "newsletter" }, publicSettings: () => ({}), wire: () => undefined } as never;
  wirePlugins(backend, [{ plugin: newsletterStub, config: {} }, { plugin: notificationsPlugin, config }], contentActions);
  const withNewsletter = Template.fromStack(stacks[0]);
  withNewsletter.resourceCountIs("AWS::CloudWatch::Alarm", 4);
  assert.ok(!JSON.stringify(withNewsletter.toJSON()).includes("papyrus-notifications-pause-example"));
  assert.ok(!JSON.stringify(withNewsletter.toJSON()).includes("PutConfigurationSetSendingOptions"));
}

// Two sites do not share: a different site id gives different names and parameters, and no cross-reference.
const other = synthesize(resolveNotificationsConfig({ ...base, siteId: "other", sendingDomain: "other.example", fromAddress: "notifications@other.example", siteOrigin: "https://other.example" }));
assert.match(JSON.stringify(other.template.toJSON()), /papyrus-notifications-other/);
assert.ok(!JSON.stringify(other.template.toJSON()).includes("papyrus-notifications-example"));

// Old newsletter links: the functions read the retained newsletter key only while the setting is on.
assert.ok(!JSON.stringify(template.toJSON()).includes("newsletter-key"), "no grant on the newsletter key by default");
const legacy = JSON.stringify(synthesize(legacyConfig).template.toJSON());
assert.match(legacy, /LEGACY_NEWSLETTER_KEY_PARAMETER/);
assert.match(legacy, /newsletter-key/, "and may read the retained key");

console.log("notifications plugin ok");
