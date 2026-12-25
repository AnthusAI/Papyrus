/**
 * Announcements: the schema, the wiring and the page's plain-words helpers. The function's rules are in
 * features_backend/announcements/x-account-connection.feature and announcement-settings.feature; the page is in features/newsroom-announcements.feature.
 */
import assert from "node:assert/strict";
import { workingIssueHref } from "../lib/announcement-lines";
import { opportunityProblemText } from "../lib/opportunity-search-view";
import { readFileSync } from "node:fs";
import { Kind, parse, type OperationDefinitionNode, type FieldNode } from "graphql";
import { App, type CfnElement, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { AttributeType, Table } from "aws-cdk-lib/aws-dynamodb";
import { Architecture, Code, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import { schema } from "../amplify/data/schema";
import { ANNOUNCEMENT_MUTATION_OPERATIONS, ANNOUNCEMENT_QUERY_OPERATIONS, OPPORTUNITY_MUTATION_OPERATIONS } from "../amplify/functions/announcements/operations";
import { wireSpendLedger } from "../amplify/functions/announcements/spend-ledger-wire";
import { announcementsParameterPrefix, wireAnnouncements, X_ENDPOINTS } from "../amplify/functions/announcements/wire";
import { announcementOperationDocument, announcementsApi, type AnnouncementOperation } from "../lib/announcements-client";
import {
  callbackUrl, linkedInCallbackUrl, linkedInConnectionWords, linkedInSetupSteps, connectionWords, hasMediaPermission, effectiveFromWords, failureText, formatDate, formatMoney, modeBlockers, newRule, pauseHistoryWords, pauseText, ruleWords, setupSteps, toggled, STAR_CHOICES, QUALITY_FLOOR_STARS,
  type AnnouncementSettings, type XStatus,
} from "../lib/announcements-model";
import { createFixtureApi } from "../lib/announcements-fixture";

// The schema: every operation is group-only and handled by the one function; the models are admin read only.
const base = schema.transform().schema;
for (const name of [...ANNOUNCEMENT_QUERY_OPERATIONS, ...ANNOUNCEMENT_MUTATION_OPERATIONS]) {
  const operation = base.split("\n").find((line) => line.trim().startsWith(`${name}(`)) ?? "";
  assert.ok(operation, `${name} is in the schema`);
  assert.match(operation, /@function/);
  assert.match(operation, (ANNOUNCEMENT_QUERY_OPERATIONS as readonly string[]).includes(name) ? /groups: \["editor", "admin"\]/ : /groups: \["admin"\]\}/, `${name} admits the right groups: ${operation}`);
  assert.equal(/provider: (apiKey|iam|identityPool)|allow: (public|private)|guest/.test(operation), false, `${name} is open to groups only`);
}
for (const name of OPPORTUNITY_MUTATION_OPERATIONS) {
  const operation = base.split("\n").find((line) => line.trim().startsWith(`${name}(`)) ?? "";
  assert.match(operation, /@function/);
  assert.match(operation, /groups: \["editor", "admin"\]/);
  assert.equal(/provider: (apiKey|iam|identityPool)|allow: (public|private)|guest/.test(operation), false);
  assert.match(announcementOperationDocument(name), /^mutation /);
}
for (const model of ["AnnouncementSettings", "XConnection"]) {
  const start = base.indexOf(`type ${model} @model`);
  assert.ok(start >= 0, `${model} is a model`);
  const declaration = base.slice(start, base.indexOf("{\n", start));
  assert.match(declaration, /groups: \["admin"\]/);
  assert.equal(/groups: \["editor"\]/.test(declaration), false, `${model} is not read by editors directly`);
}
// The Announcement and Delivery records (docs/announcement-records.md): catalog only, read by editors, written by the pipeline, read through indexes.
const modelBlock = (model: string) => {
  const start = base.indexOf(`type ${model} @model`);
  assert.ok(start >= 0, `${model} is a model`);
  return base.slice(start, base.indexOf("\n}", start));
};
for (const model of ["AnnouncementDecision", "Delivery"]) {
  const block = modelBlock(model);
  assert.match(block.split("{\n")[0], /groups: \["editor", "admin"\]/, `${model} is read by editors and admins`);
  assert.equal(/ensureDisabled|onCreate|onUpdate|onDelete/.test(block), false, `${model} has no subscriptions`);
  for (const text of ["text:", "body:", "bodyMarkus:", "html:", "markus:", "post:", "content:"]) assert.equal(block.includes(`\n  ${text}`), false, `${model} holds no ${text} field`);
}
assert.equal(base.includes("type AnnouncementDecision") && !/type AnnouncementDecision[^{]*\{[^}]*approval/.test(base), true, "the Announcement holds no approval field");
for (const field of ["approval", "approvalPolicy", "approvedVersion", "approvedBy", "approvedAt", "lockAt", "lockedAt", "lockedVersion", "nextAttemptAt", "waitingFor", "dueAt", "dueKey", "textKey", "contentHash", "versions", "candidates", "preferredVersion", "supersedes", "supersededBy"]) {
  assert.match(modelBlock("Delivery"), new RegExp(`\\n  ${field}: `), `a Delivery has ${field}`);
}
for (const index of [
  'dedupeKey: String! @index(sortKeyFields: ["createdAt"], queryField: "listAnnouncementDecisionsByDedupeKeyAndCreatedAt")',
  'state: String! @index(sortKeyFields: ["releaseAt"], queryField: "listAnnouncementDecisionsByStateAndReleaseAt")',
  'tenantId: String @index(sortKeyFields: ["id"], queryField: "listAnnouncementDecisionsByTenant")',
  'announcementId: String! @index(sortKeyFields: ["createdAt"], queryField: "listDeliveriesByAnnouncementAndCreatedAt")',
  'accountKey: String! @index(sortKeyFields: ["createdAt"], queryField: "listDeliveriesByAccountKeyAndCreatedAt")',
  'tenantId: String @index(sortKeyFields: ["id"], queryField: "listDeliveriesByTenant")',
  // The due index is sparse: its keys are optional, so a Delivery with no pending time has neither and is not in it.
  'dueKey: String @index(sortKeyFields: ["dueAt"], queryField: "listDeliveriesByDueKeyAndDueAt")',
]) assert.ok(base.includes(index), `the schema has ${index}`);
assert.match(modelBlock("Delivery"), /\n  dueAt: AWSDateTime\n/, "dueAt is optional, so the due index is sparse");

assert.equal(announcementOperationDocument("announcementsXStatus"), "query AnnouncementsXStatus($input: AWSJSON) { announcementsXStatus(input: $input) }");
assert.equal(announcementOperationDocument("announcementsXDisconnect"), "mutation AnnouncementsXDisconnect($input: AWSJSON) { announcementsXDisconnect(input: $input) }");

// The wiring: two tables, the endpoints, and parameters under the site's announcements path only.
const app = new App();
const stack = new Stack(app, "Data", { env: { account: "123456789012", region: "us-east-1" } });
const lambda = new Function(stack, "Announcements", { runtime: Runtime.PYTHON_3_12, architecture: Architecture.ARM_64, handler: "handler.handler", code: Code.fromInline("x") });
const table = (id: string) => new Table(stack, id, { partitionKey: { name: "id", type: AttributeType.STRING } });
wireAnnouncements({ announcements: { resources: { lambda } }, data: { resources: { tables: { AnnouncementSettings: table("S"), XConnection: table("C"), Item: table("I") } } } }, "mom");
const template = Template.fromStack(stack);
const variables = Object.values(template.findResources("AWS::Lambda::Function")).map((r) => (r as { Properties: { Environment: { Variables: Record<string, unknown> } } }).Properties.Environment.Variables)[0];
for (const name of ["SITE_ID", "ANNOUNCEMENT_SETTINGS_TABLE", "X_CONNECTION_TABLE", "X_REFRESH_LEASE_SECONDS", ...Object.keys(X_ENDPOINTS)]) assert.ok(name in variables, `${name} is set`);
assert.equal(variables.X_TOKEN_URL, "https://api.x.com/2/oauth2/token");
const policy = JSON.stringify(template.findResources("AWS::IAM::Policy"));
assert.ok(policy.includes("ssm:PutParameter") && policy.includes(`parameter${announcementsParameterPrefix("mom")}/*`), "parameters are limited to the site's announcements path");
assert.equal(/"Fn::GetAtt":\["I"/.test(policy), false, "no other table");

// A dedicated site's Story saves may ask this function for one embedded X post; the function that saves gets its name and the right to call it, and no part of the connection.
const embedStack = new Stack(new App(), "Embeds", { env: { account: "123456789012", region: "us-east-1" } });
const embedFunction = (id: string) => new Function(embedStack, id, { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: Code.fromInline("x") });
const embedTable = (id: string) => new Table(embedStack, id, { partitionKey: { name: "id", type: AttributeType.STRING } });
const embedAnnouncements = embedFunction("EmbedAnnouncements");
const storySaver = embedFunction("StorySaver");
wireAnnouncements({
  announcements: { resources: { lambda: embedAnnouncements } }, contentActions: { resources: { lambda: storySaver } },
  data: { resources: { tables: { AnnouncementSettings: embedTable("ES"), XConnection: embedTable("EC") } } },
}, "mom", true);
const embedTemplate = Template.fromStack(embedStack);
const embedAnnouncementsId = embedStack.getLogicalId(embedAnnouncements.node.defaultChild as CfnElement);
embedTemplate.hasResourceProperties("AWS::Lambda::Function", { Environment: { Variables: { X_POST_READER: { Ref: embedAnnouncementsId } } } });
const storySaverPolicy = JSON.stringify(Object.values(embedTemplate.findResources("AWS::IAM::Policy")).filter((policy) => JSON.stringify(policy).includes("StorySaverServiceRole")));
assert.match(storySaverPolicy, /lambda:InvokeFunction/);
assert.doesNotMatch(storySaverPolicy, /ssm:|dynamodb:/, "a Story save never reaches the connection's token or tables");
assert.equal(policy.includes("lambda:InvokeFunction"), false, "a site without a tenant of its own gives no such right");

const opportunitiesStack = new Stack(new App(), "Opportunities", { env: { account: "123456789012", region: "us-east-1" } });
const opportunitiesHandler = new Function(opportunitiesStack, "Newsroom", { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: Code.fromInline("x") });
const announcementsSender = new Function(opportunitiesStack, "Sender", { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: Code.fromInline("x") });
wireSpendLedger(opportunitiesHandler, "mom", true);
wireSpendLedger(announcementsSender, "mom");
const opportunitiesPolicies = JSON.stringify(Template.fromStack(opportunitiesStack).findResources("AWS::IAM::Policy"));
assert.equal(opportunitiesPolicies.match(/OPPORTUNITY_RUN#mom/g)?.length, 1, "only the newsroom handler can record runs");
assert.match(opportunitiesPolicies, /"ForAllValues:StringEquals":\{"dynamodb:LeadingKeys":\["OPPORTUNITY_RUN#mom"\]\}/, "receipt reads and writes are scoped to the exact tenant partition");

assert.equal(opportunitiesPolicies.match(/dynamodb:Query/g)?.length, 2, "only the newsroom handler can query the run and decision partitions");
assert.match(announcementOperationDocument("opportunitiesRunHistory"), /^query /);
assert.match(announcementOperationDocument("opportunitiesInbox"), /announcementsRead\(op:/);
assert.match(announcementOperationDocument("opportunitiesDecide"), /announcementsWrite\(op:/);
assert.doesNotMatch(base, /(?:opportunitiesInbox|opportunitiesDecide)\(/, "review reuses existing schema fields");
assert.match(opportunitiesPolicies, /"ForAllValues:StringEquals":\{"dynamodb:LeadingKeys":\["OPPORTUNITY_DECISION#mom"\]\}/, "the inbox grant is scoped to the exact tenant");

// The page's words.
assert.equal(callbackUrl("https://mom.example/", "/newsroom"), "https://mom.example/newsroom/settings/announcements/x/callback");
assert.equal(callbackUrl("https://news.example", ""), "https://news.example/settings/announcements/x/callback");

// LinkedIn: the address registered at LinkedIn is served by the newsroom page at exactly this path, and the setup guide shows that same string to copy.
assert.equal(linkedInCallbackUrl("https://newsroom.machines-on-machines.anth.us/", "/newsroom"), "https://newsroom.machines-on-machines.anth.us/newsroom/settings/announcements/linkedin/callback");
assert.equal(linkedInCallbackUrl("https://news.example", ""), "https://news.example/settings/announcements/linkedin/callback");
assert.ok(readFileSync("app/newsroom/settings/announcements/linkedin/callback/page.tsx", "utf8").includes("LinkedInCallback"), "the page at the registered LinkedIn redirect address exists");
assert.equal(linkedInSetupSteps("https://x.example/cb").filter((step) => step.copy === "https://x.example/cb").length, 1, "the guide shows the redirect address once, to copy");
assert.equal(linkedInConnectionWords({ connection: "connected", authorType: "organization", authorId: "123", refreshesItself: false, accessDaysLeft: 40 } as never), "Connected: posting as Company Page 123; sign in again within 40 days");
assert.equal(linkedInConnectionWords({ connection: "not_connected" } as never), "Not connected");
assert.deepEqual([...STAR_CHOICES], [3, 4, 5]);
assert.equal(QUALITY_FLOOR_STARS, 3);
assert.equal(setupSteps("https://x/cb").length, 6);
assert.equal(setupSteps("https://x/cb").filter((step) => step.copy).length, 1);
assert.equal(formatMoney(0.2), "$0.20");
assert.equal(formatMoney(0.015), "$0.015");
assert.equal(formatDate("2026-11-12"), "12 Nov 2026");
assert.deepEqual(toggled(["a"], "b"), ["a", "b"]);
assert.deepEqual(toggled(["a", "b"], "a"), ["b"]);
const notPaused = { paused: false, reason: null, detail: null, by: null, at: null } as const;
assert.equal(pauseText(notPaused), "Posts follow the mode below.");
assert.equal(pauseText({ paused: true, reason: "manual", detail: "Paused by hand.", by: "Ryan", at: "2026-11-13T10:02:00Z" }), "Paused by Ryan, 13 Nov 10:02 UTC: paused by hand.");
// A pause that was lifted still says who paused and who resumed, when and why, so it can be checked.
assert.deepEqual(pauseHistoryWords(notPaused), []);
assert.deepEqual(pauseHistoryWords({ ...notPaused, lastPause: { reason: "manual", detail: "Checking the X drafts", by: "Ryan", at: "2026-11-13T10:02:00Z" }, lastResume: { by: "Ryan", at: "2026-11-13T10:09:00Z", detail: "Drafts look right" } }),
  [{ kind: "pause", text: "Last paused by Ryan, 13 Nov 10:02 UTC: Checking the X drafts" }, { kind: "resume", text: "Last resumed by Ryan, 13 Nov 10:09 UTC: Drafts look right" }]);
assert.deepEqual(pauseHistoryWords({ paused: true, reason: "manual", detail: "Paused by hand.", by: "Ryan", at: "2026-11-14T08:00:00Z", lastResume: { by: "system", at: "2026-11-13T10:09:00Z" } }),
  [{ kind: "resume", text: "Last resumed by the system, 13 Nov 10:09 UTC" }], "while paused the pause itself is the line above; the last resume is kept");
assert.match(pauseText({ paused: true, reason: "budget", detail: null, by: "system", at: "2026-11-13T10:02:00Z" }), /budget for this X billing cycle was reached/);
assert.match(pauseText({ paused: true, reason: "disconnected", detail: "X refused.", by: "system", at: null }), /the X account is not connected\. X refused\./);
const status = (connection: XStatus["connection"]): XStatus => ({ clientId: "c", secretSaved: true, secretSavedAt: null, connection, handle: "mom_test", accountId: "1", scopes: [], connectedAt: null, lastRefreshAt: null, refreshHealth: { healthy: connection === "connected", error: null } });
assert.equal(connectionWords(status("connected")), "Connected: @mom_test");
assert.equal(connectionWords(status("needs_reconnecting")), "Needs reconnecting (@mom_test)");
assert.deepEqual(modeBlockers("off", { budget: null, labelConfirmed: false }, status("not_connected")), []);
assert.deepEqual(modeBlockers("dry_run", { budget: null, labelConfirmed: false }, status("not_connected")), ["Connect an X account first."]);
assert.equal(modeBlockers("on", { budget: null, labelConfirmed: false }, status("connected")).length, 2);
assert.deepEqual(modeBlockers("on", { budget: 10, labelConfirmed: true }, status("connected")), []);
assert.equal(failureText({ ok: false, error: "forbidden" }), "Your role cannot do this.");
assert.equal(failureText({ ok: false, error: "x", message: "Plain words." }), "Plain words.");

// Every page call, through the page's client and a fake transport that does what AppSync and Amplify do: it reads the field the
// document selects, checks the schema declares it on that root type, and builds the payload Amplify's function directive sends
// (typeName, fieldName, arguments, identity, source, request, prev; no "info").
const rootFields = (typeName: string) => {
  const start = base.indexOf(`type ${typeName} {`);
  assert.ok(start >= 0, `the schema has a ${typeName} type`);
  return new Set([...base.slice(start, base.indexOf("\n}", start)).matchAll(/^\s+(\w+)\(/gm)].map((match) => match[1]));
};
const declared = { Query: rootFields("Query"), Mutation: rootFields("Mutation") };
const delivered: Record<string, unknown>[] = [];
const amplifyLike = announcementsApi(async ({ query, variables }) => {
  const operations = parse(query).definitions.filter((definition): definition is OperationDefinitionNode => definition.kind === Kind.OPERATION_DEFINITION);
  assert.equal(operations.length, 1);
  const fields = operations[0].selectionSet.selections.filter((selection): selection is FieldNode => selection.kind === Kind.FIELD);
  assert.equal(fields.length, 1);
  const typeName = operations[0].operation === "mutation" ? "Mutation" : "Query";
  const fieldName = fields[0].name.value;
  assert.ok(declared[typeName].has(fieldName), `${typeName}.${fieldName} is declared in the schema`);
  delivered.push({
    typeName, fieldName, arguments: { input: variables.input }, source: null, request: { headers: {}, domainName: null }, prev: null,
    identity: { sub: "sub-ryan", username: "ryan", claims: { email: "ryan@example.test" }, groups: ["admin"], defaultAuthStrategy: "ALLOW" },
  });
  return { data: { [fieldName]: JSON.stringify({ ok: true }) } };
});
const pageCalls: [AnnouncementOperation, Record<string, unknown>][] = [
  ["announcementsSettings", {}], ["announcementsXStatus", {}], ["announcementsXUsage", {}],
  ["announcementsSaveSettings", { settings: { mode: "off" } }], ["announcementsPause", { paused: true }],
  ["announcementsXSaveApp", { clientId: "client-123", clientSecret: "s3cret-value" }], ["announcementsXBegin", { redirectUri: "https://mom.example/cb" }],
  ["announcementsXComplete", { code: "c", state: "s", redirectUri: "https://mom.example/cb" }], ["announcementsXDisconnect", {}],
  ["announcementsLinkedInStatus", {}], ["announcementsLinkedInSaveApp", { clientId: "client-123", clientSecret: "s3cret-value" }],
  ["announcementsLinkedInSetAuthor", { authorType: "organization", authorId: "123456" }], ["announcementsLinkedInSetMode", { mode: "dry_run" }], ["announcementsLinkedInBegin", { redirectUri: "https://mom.example/li" }],
  ["announcementsLinkedInComplete", { code: "c", state: "s", redirectUri: "https://mom.example/li" }], ["announcementsLinkedInDisconnect", {}],
];
const COMMAND_LINE_ONLY: readonly string[] = ["announcementsXSpend"]; // the budget's spend reads, asked by `papyrus announcements` through the function, never by the page
assert.deepEqual(pageCalls.map(([name]) => name).sort(), [...ANNOUNCEMENT_QUERY_OPERATIONS, ...ANNOUNCEMENT_MUTATION_OPERATIONS].filter((name) => !COMMAND_LINE_ONLY.includes(name) && name !== "opportunitiesRunHistory").sort(), "every legacy operation but the command line's is a page call");
// The function's side (src/papyrus_content/announcements/actions_test.py) feeds this same file to handle_event, so the two sides are
// held to one contract: the requests the page's calls become on the way to the Lambda.
const PAGE_REQUESTS = "features_backend/fixtures/announcements-page-requests.json";
async function pageCallsReachTheirOperations(): Promise<void> {
  for (const [name, input] of pageCalls) assert.deepEqual(await amplifyLike(name, input), { ok: true }, name);
  assert.deepEqual(delivered.map((event) => event.fieldName), pageCalls.map(([name]) => name), "each page call names its operation as the field");
  assert.ok(delivered.every((event) => !("info" in event)), "Amplify sends no info object");
  assert.deepEqual(delivered, JSON.parse(readFileSync(PAGE_REQUESTS, "utf8")), `${PAGE_REQUESTS} is what the page sends`);
  assert.deepEqual(await amplifyLike("opportunitiesRunHistory", { cursor: "example-cursor" }), { ok: true });
  assert.equal(delivered.at(-1)?.typeName, "Query");
  assert.deepEqual(delivered.at(-1)?.arguments, { input: '{"cursor":"example-cursor"}' });
}

// The rule list: plain words, the new-rule default, and the fixture API that mirrors the function's save rules (stamping, validation codes, rules_needed).
assert.equal(ruleWords({ storyTypes: ["post"], sections: [], minStars: 4 }), "Posts, 4 stars or more");
assert.equal(ruleWords({ storyTypes: ["article", "post"], sections: ["sec"], minStars: 5 }, () => "Security"), "Articles and Posts in Security, 5 stars");
assert.deepEqual(newRule(), { storyTypes: ["article"], sections: [], minStars: 5 });
const savedRules = [{ storyTypes: ["article" as const], sections: [], minStars: 5, effectiveFrom: "2026-11-12T00:00:00Z" }];
assert.equal(effectiveFromWords(savedRules[0], savedRules), "In effect since 12 Nov 00:00 UTC");
assert.equal(effectiveFromWords({ ...savedRules[0], minStars: 4 }, savedRules), "Takes effect when you save");
assert.equal(effectiveFromWords(newRule(), []), "Takes effect when you save");

async function ruleListBehaviour(): Promise<void> {
  const fixture = createFixtureApi();
  const read = async () => ((await fixture("announcementsSettings")) as { settings: AnnouncementSettings }).settings;
  const save = (changes: Partial<AnnouncementSettings>, base?: AnnouncementSettings) => read().then((current) => fixture("announcementsSaveSettings", { settings: { ...(base ?? current), ...changes } })) as Promise<{ ok: boolean; error?: string; message?: string; settings?: AnnouncementSettings }>;
  const first = (await read()).rules;
  assert.deepEqual(first, [{ storyTypes: ["article"], sections: [], minStars: 5, effectiveFrom: "2026-11-12T00:00:00Z" }], "seeded with one rule");

  // Adding a rule: the new one is stamped now, the unchanged one keeps its date, and the page's own effectiveFrom is ignored.
  const added = await save({ rules: [{ ...first[0], effectiveFrom: "2030-01-01T00:00:00Z" }, { storyTypes: ["post"], sections: [], minStars: 4, effectiveFrom: "1999-01-01T00:00:00Z" }] });
  assert.equal(added.ok, true);
  assert.equal(added.settings!.rules.length, 2);
  assert.equal(added.settings!.rules[0].effectiveFrom, "2026-11-12T00:00:00Z", "an unchanged rule keeps its date");
  const stamped = added.settings!.rules[1].effectiveFrom!;
  assert.ok(Date.now() - new Date(stamped).getTime() < 60_000 && stamped !== "1999-01-01T00:00:00Z", "a new rule is stamped now");

  // Changing a rule's bar restamps it; reordering and a different order of types keep the date.
  const later = await save({ rules: [first[0], { storyTypes: ["post"], sections: [], minStars: 5 }] });
  assert.notEqual(later.settings!.rules[1].effectiveFrom, undefined);
  const reordered = await save({ rules: [{ storyTypes: ["post"], sections: [], minStars: 5 }, first[0]] });
  assert.equal(reordered.settings!.rules[0].effectiveFrom, later.settings!.rules[1].effectiveFrom, "same types, sections and bar keep the date when moved");
  assert.equal(reordered.settings!.rules[1].effectiveFrom, "2026-11-12T00:00:00Z");

  // Removing a rule.
  const removed = await save({ rules: [first[0]] });
  assert.deepEqual(removed.settings!.rules, first);

  // Validation: plain sentences, numbered from 1.
  const refusal = async (rules: unknown, mode: AnnouncementSettings["mode"] = "off") => save({ rules: rules as AnnouncementSettings["rules"], mode });
  assert.deepEqual(await refusal("x"), { ok: false, error: "rules_invalid", message: "Rules must be a list." });
  assert.deepEqual(await refusal([first[0], { storyTypes: [], sections: [], minStars: 5 }]), { ok: false, error: "types_invalid", message: "Rule 2 has no Story types. Choose Articles, Posts or both." });
  assert.deepEqual(await refusal([first[0], { storyTypes: ["post"], sections: [], minStars: 6 }]), { ok: false, error: "stars_invalid", message: "Rule 2 needs a minimum star rating from 3 to 5." });
  assert.deepEqual(await refusal([first[0], { storyTypes: ["post"], sections: [], minStars: 2 }]), { ok: false, error: "below_quality_floor", message: "Rule 2 can't go below your quality floor of 3 stars." });
  assert.equal((await refusal([first[0], { storyTypes: ["post"], sections: "x", minStars: 4 }])).error, "sections_invalid");
  assert.deepEqual(await refusal([first[0], { storyTypes: ["post"], sections: [], minStars: 4 }, { storyTypes: ["article"], sections: [], minStars: 5 }]), { ok: false, error: "rule_repeated", message: "Rule 3 repeats rule 1." });
  assert.deepEqual(await refusal([], "dry_run"), { ok: false, error: "rules_needed", message: "Add at least one rule before choosing Dry run or On." });
  assert.equal((await refusal([], "off")).ok, true, "no rules is fine while the mode is Off");
}

/** The demo's pause keeps the last pause and the last resume, as the site's settings do. */
async function pauseKeepsItsHistory() {
  const demo = createFixtureApi();
  await demo("announcementsPause", { paused: true, reason: "Checking the X drafts" });
  await demo("announcementsPause", { paused: false, reason: "Drafts look right" });
  const settings = ((await demo("announcementsSettings")) as unknown as { settings: AnnouncementSettings }).settings;
  assert.equal(settings.pause.paused, false);
  assert.equal(settings.pause.lastPause?.detail, "Checking the X drafts");
  assert.equal(settings.pause.lastResume?.detail, "Drafts look right");
  assert.equal(pauseHistoryWords(settings.pause).length, 2);
}

// X renamed its upload scope to media; connections that hold the older media.write alias keep working.
assert.equal(hasMediaPermission(["tweet.write", "media"]), true);
assert.equal(hasMediaPermission(["tweet.write", "media.write"]), true);
assert.equal(hasMediaPermission(["tweet.write", "tweet.read"]), false);
assert.equal(hasMediaPermission(undefined), false);

void ruleListBehaviour().then(pauseKeepsItsHistory).then(pageCallsReachTheirOperations).then(() => console.log("announcements ok"), (error) => { console.error(error); process.exit(1); });

// Search feedback stays safe: a listed code gets its own words and next step, an unlisted one only the function's message, never raw provider text.
assert.match(opportunityProblemText("search_budget_exhausted"), /No X request was sent/);
assert.match(opportunityProblemText("search_provider_rate_limited"), /rate limiting/);
assert.match(opportunityProblemText("search_permission"), /authorize/);
assert.equal(opportunityProblemText("search_reservation_receipt_failed", "Nothing was searched on X. $0.150 was reserved."), "Nothing was searched on X. $0.150 was reserved.");
assert.match(opportunityProblemText("anything_else"), /did not finish/);

// Delivery-backed lists keep their existing route; an explicit Story opens the issue work surface.
assert.equal(workingIssueHref({}), null);
assert.match(workingIssueHref({workingIssueLineage: "content-item-issue:&"}) ?? "", /\/announcements\/issue\?issue=content-item-issue%3A%26$/);
