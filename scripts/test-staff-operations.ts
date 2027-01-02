/**
 * The two server doors in the schema and the stack (amplify/staff-operations): who AppSync admits, and that each function's role holds the approved rights, line by line,
 * and nothing else. Stories: features_backend/platform/parity-doors.feature. That each granted right is declared by an operation is checked in
 * src/papyrus_content/door_ops/door_test.py.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { App, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import { schema } from "../amplify/data/schema";
import { lambdaEnvironmentBudgetErrors } from "../amplify/lambda-environment-budget";
import { knowledgeRunLedgerTableNameParameter, knowledgeRunStackName } from "../infra/scheduled-jobs/lib/knowledge-pipeline";
import { DOOR_TIMEOUT_SECONDS } from "../amplify/staff-operations/resource";
import { knowledgeRunLedgerParameterName, knowledgeRunLedgerTableNamePattern, resolveKnowledgeRunLedger, type KnowledgeRunLedger } from "../amplify/staff-operations/knowledge-run-ledger";
import { readDoorGrants, wireStaffOperations, type DoorGrant } from "../amplify/staff-operations/wire";

const text = schema.transform().schema;
for (const [field, groups] of [["staffOperation", /groups: \["editor", ?"admin"\]/], ["adminOperation", /groups: \["admin"\]/]] as const) {
  const declaration = new RegExp(`${field}\\([^)]*\\): AWSJSON[^\\n]*`).exec(text)?.[0] ?? "";
  assert.ok(declaration, `the base schema defines ${field}`);
  assert.match(declaration, groups);
  assert.equal((declaration.match(/allow:/g) ?? []).length, 1, "one rule");
  assert.ok(!/allow: public|allow: private|provider: apiKey|provider: iam|identityPool/.test(declaration), "no public, API-key, IAM or guest rule");
  assert.match(declaration, /op: String!/);
  assert.match(declaration, /requestId: String!/);
  assert.ok(!/tenant/i.test(declaration), "the tenant is never an argument");
}
assert.ok(DOOR_TIMEOUT_SECONDS < 30, "the resolver finishes inside AppSync's 30 seconds");

const schemaSource = fs.readFileSync(new URL("../amplify/data/schema.ts", import.meta.url), "utf8");
const functionGrants = schemaSource.slice(schemaSource.indexOf("function functionGrants"), schemaSource.indexOf("export const schema"));
assert.ok(!/staffOperations|adminOperations/.test(functionGrants), "no door is opened every model by a schema-level grant");

const TABLE_ARN = "arn:aws:dynamodb:us-east-1:123456789012:table/Item-api123-NONE";
const BUCKET_ARN = "arn:aws:s3:::example-media-bucket";

function wired(options: { tenantId?: string; sharedStack?: boolean; withItemTable?: boolean; monitoringTableName?: string; grants?: DoorGrant[]; knowledgeRunLedger?: KnowledgeRunLedger; hasAgents?: boolean } = {}) {
  const stack = new Stack(new App(), "data", { env: { account: "123456789012", region: "us-east-1" } });
  const door = (id: string) => new LambdaFunction(stack, id, { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: Code.fromInline("def handler(e, c): pass") });
  const backend = {
    staffOperations: { resources: { lambda: door("StaffDoor") } },
    adminOperations: { resources: { lambda: door("AdminDoor") } },
    data: {
      resources: {
        tables: options.withItemTable === false ? {} : { Item: { tableArn: TABLE_ARN } },
        graphqlApi: { apiId: "api123" },
        cfnResources: { cfnGraphqlApi: { attrGraphQlUrl: "https://example.test/graphql" } },
      },
    },
  };
  const site = {
    brandId: "example-site", tenantId: options.tenantId ?? "", sharedStack: options.sharedStack, bucketName: "example-media-bucket", bucketArn: BUCKET_ARN,
    monitoringTableName: options.monitoringTableName, knowledgeRunLedger: options.knowledgeRunLedger, hasAgents: options.hasAgents,
  };
  if (options.grants) wireStaffOperations(backend, site, options.grants);
  else wireStaffOperations(backend, site);
  const template = Template.fromStack(stack);
  const statementsOf = (id: string) => Object.entries(template.findResources("AWS::IAM::Policy")).filter(([name]) => name.startsWith(id))
    .flatMap(([, policy]) => policy.Properties.PolicyDocument.Statement as Record<string, unknown>[]);
  const environmentOf = (id: string) => (Object.entries(template.findResources("AWS::Lambda::Function")).find(([name]) => name.startsWith(id))![1].Properties.Environment?.Variables ?? {}) as Record<string, string>;
  return { stack, statementsOf, environmentOf };
}

const holdRead = { Action: "dynamodb:GetResourcePolicy", Effect: "Allow", Resource: TABLE_ARN };
const auditPut = (folder: string) => ({ Action: "s3:PutObject", Condition: { Null: { "s3:if-none-match": "false" } }, Effect: "Allow", Resource: `${BUCKET_ARN}/audit/operations/${folder}/*` });
const siteFields = {
  Action: "appsync:GraphQL",
  Effect: "Allow",
  Resource: ["Query/fields/getMessage", "Mutation/fields/updateMessage"].map((field) => `arn:aws:appsync:us-east-1:123456789012:apis/api123/types/${field}`),
};
const packetFields = {
  Action: "appsync:GraphQL",
  Effect: "Allow",
  Resource: ["Query/fields/getAssignment", "Query/fields/getMessage", "Mutation/fields/createMessage", "Mutation/fields/updateMessage"]
    .map((field) => `arn:aws:appsync:us-east-1:123456789012:apis/api123/types/${field}`),
};
const previewFields = {
  Action: "appsync:GraphQL",
  Effect: "Allow",
  Resource: ["Query/fields/getReference", "Query/fields/getReferenceAttachment", "Mutation/fields/createReferenceAttachment", "Mutation/fields/updateReferenceAttachment"]
    .map((field) => `arn:aws:appsync:us-east-1:123456789012:apis/api123/types/${field}`),
};
const jobRunFields = {
  Action: "appsync:GraphQL",
  Effect: "Allow",
  Resource: ["Query/fields/getProcedureRun", "Query/fields/listProcedureRunsByProcedureAndRequestedAt", "Mutation/fields/createProcedureRun", "Mutation/fields/updateProcedureRun"]
    .map((field) => `arn:aws:appsync:us-east-1:123456789012:apis/api123/types/${field}`),
};
const thumbnailPut = { Action: "s3:PutObject", Effect: "Allow", Resource: `${BUCKET_ARN}/media/assets/reference-thumbnails/*` };
const monitorRowUpdate = {
  Action: "dynamodb:UpdateItem",
  Condition: { "ForAllValues:StringLike": { "dynamodb:LeadingKeys": ["MONITOR#*"] } },
  Effect: "Allow",
  Resource: "arn:aws:dynamodb:us-east-1:123456789012:table/papyrus-monitoring-MonitoringTable-*",
};
const monitoringTableNameRead = { Action: "ssm:GetParameter", Effect: "Allow", Resource: "arn:aws:ssm:us-east-1:123456789012:parameter/papyrus/monitoring/table-name" };
const listenerIndexRead = { Action: "s3:GetObject", Effect: "Allow", Resource: `${BUCKET_ARN}/tenants/alpha/site/listeners/*` };
const corporaRead = { Action: "s3:GetObject", Effect: "Allow", Resource: `${BUCKET_ARN}/corpora/*` };
const corporaWrite = { Action: "s3:PutObject", Effect: "Allow", Resource: `${BUCKET_ARN}/corpora/*` };
const corporaListing = (folder: string) => ({ Action: "s3:ListBucket", Condition: { StringLike: { "s3:prefix": [`${folder}/*`] } }, Effect: "Allow", Resource: BUCKET_ARN });
const byAction = (statements: Record<string, unknown>[]) => [...statements].sort((left, right) => String(left.Action).localeCompare(String(right.Action)));

const timerReadOf = (stack: Stack) => ({
  Action: "scheduler:GetSchedule",
  Effect: "Allow",
  Resource: stack.resolve(`arn:${stack.partition}:scheduler:us-east-1:123456789012:schedule/papyrus-example-site-agent-schedules/follow-up-*`),
});

const site = wired();
assert.deepEqual(byAction(site.statementsOf("StaffDoor")), [packetFields, siteFields, previewFields, jobRunFields, holdRead, monitorRowUpdate, thumbnailPut, auditPut("example-site"), timerReadOf(site.stack), monitoringTableNameRead],
  "with no tenant and no known site ID, the staff door holds lines 1, 2, 3, 4, 5, 6, 9, 11, 34 and 35 and nothing else");
assert.deepEqual(byAction(site.statementsOf("AdminDoor")), [holdRead, corporaRead, corporaListing("corpora"), corporaWrite, auditPut("example-site")], "the admin door holds lines 12, 13, 27 and 28 and nothing else");
assert.equal(site.environmentOf("StaffDoor").PAPYRUS_GRAPHQL_ENDPOINT, "https://example.test/graphql");
assert.equal(site.environmentOf("AdminDoor").PAPYRUS_GRAPHQL_ENDPOINT, undefined, "the admin door is not told of an API it may not call");
assert.equal(site.environmentOf("StaffDoor").PAPYRUS_TENANT_ID, undefined);
assert.deepEqual(lambdaEnvironmentBudgetErrors(site.stack), []);

const ledgerQuery = { Action: "dynamodb:Query", Effect: "Allow", Resource: `arn:aws:dynamodb:us-east-1:123456789012:table/papyrus-scheduled-job-knowledge-run-example-JobLedgerTable*` };
const LEDGER_PARAMETER = "/papyrus/example/knowledge-run/ledger-table-name";
const ledgerNameRead = { Action: "ssm:GetParameter", Effect: "Allow", Resource: `arn:aws:ssm:us-east-1:123456789012:parameter${LEDGER_PARAMETER}` };
const siteWithLedger = wired({ knowledgeRunLedger: { publication: "example" } });
assert.deepEqual(byAction(siteWithLedger.statementsOf("StaffDoor")),
  [packetFields, siteFields, previewFields, jobRunFields, holdRead, ledgerQuery, monitorRowUpdate, thumbnailPut, auditPut("example-site"), timerReadOf(siteWithLedger.stack), monitoringTableNameRead, ledgerNameRead], "a known site ID adds lines 8 and 36, the ledger and the parameter with its name");
assert.deepEqual(byAction(siteWithLedger.statementsOf("AdminDoor")), [holdRead, corporaRead, corporaListing("corpora"), corporaWrite, auditPut("example-site")], "the admin door has no right on the ledger");
assert.equal(siteWithLedger.environmentOf("StaffDoor").PAPYRUS_KNOWLEDGE_RUN_LEDGER_PARAMETER, LEDGER_PARAMETER);
assert.equal(siteWithLedger.environmentOf("StaffDoor").PAPYRUS_KNOWLEDGE_RUN_PUBLICATION, "example");
assert.equal(siteWithLedger.environmentOf("AdminDoor").PAPYRUS_KNOWLEDGE_RUN_LEDGER_PARAMETER, undefined);
assert.equal(site.environmentOf("StaffDoor").PAPYRUS_KNOWLEDGE_RUN_LEDGER_PARAMETER, undefined);
assert.deepEqual(lambdaEnvironmentBudgetErrors(siteWithLedger.stack), []);

assert.doesNotMatch(JSON.stringify(Template.fromStack(siteWithLedger.stack).toJSON().Resources), /Fn::ImportValue|\{\{resolve:/, "the backend looks nothing of the ledger's stack up while it deploys");

assert.equal(knowledgeRunLedgerParameterName("example"), knowledgeRunLedgerTableNameParameter("example"), "the door reads the parameter the ledger's stack publishes");
assert.equal(knowledgeRunLedgerTableNamePattern("example"), `${knowledgeRunStackName("example")}-JobLedgerTable*`, "the right is on tables of the stack that makes the ledger");
const ownLedgers = new RegExp(`^${knowledgeRunLedgerTableNamePattern("example").replace("*", ".*")}$`);
for (const other of ["another", "exam", "example-two", "my-example"]) assert.doesNotMatch(`${knowledgeRunStackName(other)}-JobLedgerTable0A1B2C3D-1ABCDEF2GHIJ`, ownLedgers, `the right does not reach the ledger of ${other}`);

/** IAM's resource wildcard: `*` stands for any run of characters, `?` for one, and everything else stands for itself. */
function iamGlobMatches(pattern: string, value: string): boolean {
  const escaped = pattern.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".");
  return new RegExp(`^${escaped}$`).test(value);
}
const ledgerTableNameOf = (site: string) => `${knowledgeRunStackName(site)}-JobLedgerTable0A1B2C3D-1ABCDEF2GHIJ`;
for (const [shorterSite, longerSite] of [["shipped", "shipped-news"], ["a", "a-b"], ["example", "example-two"]]) {
  assert.ok(iamGlobMatches(knowledgeRunLedgerTableNamePattern(shorterSite), ledgerTableNameOf(shorterSite)), `the right of ${shorterSite} reaches its own ledger`);
  assert.ok(iamGlobMatches(knowledgeRunLedgerTableNamePattern(longerSite), ledgerTableNameOf(longerSite)), `the right of ${longerSite} reaches its own ledger`);
  assert.ok(!iamGlobMatches(knowledgeRunLedgerTableNamePattern(shorterSite), ledgerTableNameOf(longerSite)), `the right of ${shorterSite} does not reach the ledger of ${longerSite}, whose name starts with it`);
  assert.ok(!iamGlobMatches(knowledgeRunLedgerTableNamePattern(longerSite), ledgerTableNameOf(shorterSite)), `the right of ${longerSite} does not reach the ledger of ${shorterSite}`);
}

const sharedTenantSite = wired({ tenantId: "alpha", sharedStack: true });
assert.deepEqual(byAction(sharedTenantSite.statementsOf("AdminDoor")), [holdRead, { ...corporaRead, Resource: `${BUCKET_ARN}/corpora/alpha/*` }, corporaListing("corpora/alpha"), { ...corporaWrite, Resource: `${BUCKET_ARN}/corpora/alpha/*` }, auditPut("alpha")],
  "on a shared stack the corpus rights, the prefix condition included, are the token's tenant's folder only");
assert.throws(() => wired({ sharedStack: true }), /only its own tenant's corpus folder/);
for (const door of ["StaffDoor"]) assert.ok(!JSON.stringify(sharedTenantSite.statementsOf(door)).includes("corpora"), "the staff door holds no corpus right");
assert.ok(!JSON.stringify(site.statementsOf("AdminDoor")).includes("DeleteObject"), "the admin door can delete nothing");

const noSiteFile = os.tmpdir();
assert.deepEqual(resolveKnowledgeRunLedger({ PAPYRUS_SITE_ID: "example" }, noSiteFile), { publication: "example" });
for (const siteId of [undefined, " ", "exam*", "a/b", "Example"]) assert.equal(resolveKnowledgeRunLedger({ PAPYRUS_SITE_ID: siteId }, noSiteFile), undefined, `${siteId} gives no right and stops no deploy`);

const tenantSite = wired({ tenantId: "alpha" });
for (const id of ["StaffDoor", "AdminDoor"]) {
  assert.ok(byAction(tenantSite.statementsOf(id)).some((statement) => JSON.stringify(statement) === JSON.stringify(auditPut("alpha"))), "a tenant site's records are in its tenant's folder");
  assert.equal(tenantSite.environmentOf(id).PAPYRUS_TENANT_ID, "alpha");
}

assert.deepEqual(byAction(tenantSite.statementsOf("StaffDoor")), [packetFields, siteFields, previewFields, jobRunFields, holdRead, monitorRowUpdate, listenerIndexRead, thumbnailPut, auditPut("alpha"), timerReadOf(tenantSite.stack), monitoringTableNameRead],
  "with a tenant the staff door also holds line 10, on its own tenant's listener index");
const tenantSiteWithLedger = wired({ tenantId: "alpha", knowledgeRunLedger: { publication: "example" } });
assert.deepEqual(byAction(tenantSiteWithLedger.statementsOf("StaffDoor")),
  [packetFields, siteFields, previewFields, jobRunFields, holdRead, ledgerQuery, monitorRowUpdate, listenerIndexRead, thumbnailPut, auditPut("alpha"), timerReadOf(tenantSiteWithLedger.stack), monitoringTableNameRead, ledgerNameRead],
  "with a tenant and a known site ID the staff door holds every staff line but the wake queue's, 1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 34, 35 and 36, and nothing else");
assert.equal(site.environmentOf("StaffDoor").PAPYRUS_MONITORING_TABLE_NAME, undefined);
const siteWithAMonitoringTable = wired({ monitoringTableName: "papyrus-monitoring-MonitoringTable-EXAMPLE" });
assert.equal(siteWithAMonitoringTable.environmentOf("StaffDoor").PAPYRUS_MONITORING_TABLE_NAME, "papyrus-monitoring-MonitoringTable-EXAMPLE");
assert.equal(siteWithAMonitoringTable.environmentOf("AdminDoor").PAPYRUS_MONITORING_TABLE_NAME, undefined);

const siteWithAgents = wired({ tenantId: "alpha", knowledgeRunLedger: { publication: "example" }, hasAgents: true });
const wakeSendOf = (stack: Stack) => ({ Action: "sqs:SendMessage", Effect: "Allow", Resource: stack.resolve(`arn:${stack.partition}:sqs:us-east-1:123456789012:papyrus-example-site-agent-wakes.fifo`) });
assert.deepEqual(byAction(siteWithAgents.statementsOf("StaffDoor")),
  [packetFields, siteFields, previewFields, jobRunFields, holdRead, ledgerQuery, monitorRowUpdate, listenerIndexRead, thumbnailPut, auditPut("alpha"), timerReadOf(siteWithAgents.stack), wakeSendOf(siteWithAgents.stack), monitoringTableNameRead, ledgerNameRead],
  "a site with agents adds line 7: sending to its own wake queue, and no other right on any queue");
assert.deepEqual(byAction(siteWithAgents.statementsOf("AdminDoor")), [holdRead, corporaRead, corporaListing("corpora"), corporaWrite, auditPut("alpha")], "the admin door sends no wake and reads no run");
const wakeQueueAddress = JSON.stringify(siteWithAgents.environmentOf("StaffDoor").PAPYRUS_WAKE_QUEUE_URL);
assert.match(wakeQueueAddress, /https:\/\/sqs\.us-east-1\./);
assert.match(wakeQueueAddress, /\/123456789012\/papyrus-example-site-agent-wakes\.fifo/);
assert.equal(siteWithAgents.environmentOf("AdminDoor").PAPYRUS_WAKE_QUEUE_URL, undefined);
assert.equal(site.environmentOf("StaffDoor").PAPYRUS_WAKE_QUEUE_URL, undefined, "a site with no agents has no queue to name");
assert.ok(site.statementsOf("StaffDoor").every((statement) => !String(statement.Action).startsWith("sqs:")));
assert.deepEqual(lambdaEnvironmentBudgetErrors(siteWithAgents.stack), []);

const firstDeploy = wired({ withItemTable: false });
assert.deepEqual([...firstDeploy.statementsOf("StaffDoor"), ...firstDeploy.statementsOf("AdminDoor")], [], "with no Item table there is nothing to wire");
assert.throws(() => wired({ tenantId: "al*ha" }), /audit folder/);

const backendSource = fs.readFileSync(new URL("../amplify/site-backend.ts", import.meta.url), "utf8");
const procedureAction = fs.readFileSync(new URL("../amplify/functions/procedure-action/handler.ts", import.meta.url), "utf8");
assert.equal((procedureAction.match(/^\s+refuseJobKey\(/gm) ?? []).length, 2, "a job's key is refused where a procedure is saved and where one is started");
assert.match(backendSource, /if \(serverDoorsIncluded && tenancyMode !== "shared"\) \{\n\s+wireStaffOperations\(/, "a shared stack's doors are given no right");

assert.deepEqual([...new Set(readDoorGrants().map((grant) => grant.line))].sort((left, right) => left - right), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 27, 28, 34, 35, 36], "the approved lines and no other");
const directory = fs.mkdtempSync(path.join(os.tmpdir(), "papyrus-door-grants-"));
try {
  const file = path.join(directory, "X01.json");
  const line = { line: 99, door: "staff", action: "appsync:GraphQL", resources: ["site-api:Query/getMessage"], operations: ["x.y"] };
  const reading = (grant: Record<string, unknown>, item = "X01") => { fs.writeFileSync(file, JSON.stringify({ item, grants: [grant] })); return () => readDoorGrants(directory); };
  assert.equal(reading(line)().length, 1);
  for (const refused of [
    { ...line, resources: ["*"] },
    { ...line, resources: ["site-api:Mutation/*"] },
    { ...line, resources: ["arn:aws:s3:::example-media-bucket/*"], action: "s3:PutObject" },
    { ...line, resources: ["audit-records"], action: "s3:DeleteObject" },
    { ...line, resources: ["item-table"], action: "dynamodb:*" },
    { ...line, resources: ["reference-thumbnails"], action: "s3:DeleteObject" },
    { ...line, resources: ["reference-thumbnails"], action: "s3:GetObject" },
    { ...line, resources: ["monitor-rows"], action: "dynamodb:PutItem" },
    { ...line, resources: ["monitor-rows"], action: "dynamodb:DeleteItem" },
    { ...line, resources: ["monitoring-table-name"], action: "ssm:PutParameter" },
    { ...line, resources: ["monitoring-table-name"], action: "ssm:GetParametersByPath" },
    { ...line, resources: ["/papyrus/monitoring/table-name"], action: "ssm:GetParameter" },
    { ...line, resources: ["listener-index"], action: "s3:PutObject" },
    { ...line, resources: ["follow-up-timers"], action: "scheduler:DeleteSchedule" },
    { ...line, resources: ["media/*"], action: "s3:PutObject" },
    { ...line, resources: ["wake-queue"], action: "sqs:GetQueueUrl" },
    { ...line, resources: ["wake-queue"], action: "sqs:ReceiveMessage" },
    { ...line, resources: ["wake-queue"], action: "sqs:DeleteMessage" },
    { ...line, resources: ["wake-queue"], action: "sqs:*" },
    { ...line, resources: ["wake-dead-letter-queue"], action: "sqs:SendMessage" },
    { ...line, resources: ["site-api:Query/*"] },
    { ...line, resources: ["knowledge-run-ledger"], action: "dynamodb:GetItem" },
    { ...line, resources: ["knowledge-run-ledger"], action: "dynamodb:PutItem" },
    { ...line, resources: ["item-table"], action: "dynamodb:Query" },
    { ...line, resources: ["knowledge-run-ledger-name"], action: "ssm:PutParameter" },
    { ...line, resources: ["knowledge-run-ledger-name"], action: "ssm:GetParametersByPath" },
    { ...line, resources: ["knowledge-run-ledger"], action: "ssm:GetParameter" },
    { ...line, resources: ["corpus-files-read"], action: "s3:DeleteObject" },
    { ...line, resources: ["corpus-files-read"], action: "s3:PutObject" },
    { ...line, resources: ["corpus-files-write"], action: "s3:GetObject" },
    { ...line, resources: ["corpus-listing"], action: "s3:GetObject" },
    { ...line, resources: ["corpora/*"], action: "s3:GetObject" },
    { ...line, resources: [] },
    { ...line, operations: [] },
    { ...line, door: "side" },
    { ...line, note: "x" },
  ]) assert.throws(reading(refused), /X01\.json/, JSON.stringify(refused));
  assert.throws(reading(line, "X02"), /names its own work item/);
  const two = (second: Record<string, unknown>) => { fs.writeFileSync(file, JSON.stringify({ item: "X01", grants: [line, second] })); return () => readDoorGrants(directory); };
  assert.equal(two({ ...line, action: "s3:GetObject", resources: ["corpus-files-read"], door: "staff" })().length, 2, "one line may hold two actions in one file");
  assert.throws(two({ ...line }), /repeats an action or a door/);
  assert.throws(two({ ...line, door: "admin", action: "s3:GetObject", resources: ["corpus-files-read"] }), /repeats an action or a door/);
  fs.writeFileSync(path.join(directory, "X00.json"), JSON.stringify({ item: "X00", grants: [line] }));
  assert.throws(() => { fs.writeFileSync(file, JSON.stringify({ item: "X01", grants: [line] })); readDoorGrants(directory); }, /not a number of its own/);
} finally {
  fs.rmSync(directory, { recursive: true, force: true });
}

console.log("staff operations: ok");
