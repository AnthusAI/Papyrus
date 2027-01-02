import { Stack } from "aws-cdk-lib";
import { Effect, PolicyStatement } from "aws-cdk-lib/aws-iam";
import type { Function as LambdaFunction } from "aws-cdk-lib/aws-lambda";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { FOLLOW_UP_ENTRY_PREFIX, scheduleNames } from "../agents/schedule-group";
import { setSiteOrigin } from "../agents/site-origin";
import { wakeQueueArn, wakeQueueNames } from "../agents/wake-queue";
import { monitoringViewParameterArn, monitoringViewTableArns } from "../functions/monitoring-view/wire";
import { connectToSiteApi } from "../site-api-access";
import { knowledgeRunLedgerParameterName, knowledgeRunLedgerTableNamePattern, type KnowledgeRunLedger } from "./knowledge-run-ledger";

/**
 * The IAM rights of the two doors come from `grants/*.json` and nowhere else, one file per work item, each line numbered as in the rights the owner approved.
 * A file names a resource by kind (`item-table`), never by ARN, and a kind takes one action, so a file cannot ask for a wildcard or for a right this loader does not know.
 */
export const GRANTS_DIRECTORY = path.join(path.dirname(fileURLToPath(import.meta.url)), "grants");
export const DOORS = ["staff", "admin"] as const;
export type Door = (typeof DOORS)[number];
export type DoorGrant = { line: number; door: Door; action: string; resources: string[]; operations: "every" | string[] };

const ITEM_TABLE = "item-table";
const AUDIT_RECORDS = "audit-records";
const REFERENCE_THUMBNAILS = "reference-thumbnails";
const MONITOR_ROWS = "monitor-rows";
const MONITORING_TABLE_NAME = "monitoring-table-name";
const LISTENER_INDEX = "listener-index";
const FOLLOW_UP_TIMERS = "follow-up-timers";
const MONITOR_ROW_KEYS = ["MONITOR#*"];
const KNOWLEDGE_RUN_LEDGER = "knowledge-run-ledger";
const KNOWLEDGE_RUN_LEDGER_NAME = "knowledge-run-ledger-name";
const WAKE_QUEUE = "wake-queue";
const CORPUS_FILES_READ = "corpus-files-read";
const CORPUS_FILES_WRITE = "corpus-files-write";
const CORPUS_LISTING = "corpus-listing";
const SITE_API_FIELD = /^site-api:(Query|Mutation)\/([A-Za-z][A-Za-z0-9]*)$/;
const GRANT_KEYS = ["action", "door", "line", "operations", "resources"];

function actionOf(resource: string): string | undefined {
  if (resource === ITEM_TABLE) return "dynamodb:GetResourcePolicy";
  if (resource === AUDIT_RECORDS || resource === REFERENCE_THUMBNAILS) return "s3:PutObject";
  if (resource === MONITOR_ROWS) return "dynamodb:UpdateItem";
  if (resource === MONITORING_TABLE_NAME) return "ssm:GetParameter";
  if (resource === LISTENER_INDEX) return "s3:GetObject";
  if (resource === FOLLOW_UP_TIMERS) return "scheduler:GetSchedule";
  if (resource === CORPUS_FILES_READ) return "s3:GetObject";
  if (resource === CORPUS_FILES_WRITE) return "s3:PutObject";
  if (resource === CORPUS_LISTING) return "s3:ListBucket";
  if (resource === KNOWLEDGE_RUN_LEDGER) return "dynamodb:Query";
  if (resource === WAKE_QUEUE) return "sqs:SendMessage";
  if (resource === KNOWLEDGE_RUN_LEDGER_NAME) return "ssm:GetParameter";
  return SITE_API_FIELD.test(resource) ? "appsync:GraphQL" : undefined;
}

export function readDoorGrants(directory: string = GRANTS_DIRECTORY): DoorGrant[] {
  const grants: DoorGrant[] = [];
  for (const file of fs.readdirSync(directory).filter((name) => name.endsWith(".json")).sort()) {
    const document = JSON.parse(fs.readFileSync(path.join(directory, file), "utf8")) as { item?: unknown; grants?: unknown };
    const refuse = (reason: string): never => { throw new Error(`amplify/staff-operations/grants/${file}: ${reason}`); };
    if (document.item !== path.basename(file, ".json") || !Array.isArray(document.grants)) refuse("names its own work item and a list of grants");
    const grantsOfThisFile: DoorGrant[] = [];
    for (const grant of document.grants as DoorGrant[]) {
      if (JSON.stringify(Object.keys(grant).sort()) !== JSON.stringify(GRANT_KEYS)) refuse(`a grant has exactly the fields ${GRANT_KEYS.join(", ")}`);
      const sharesItsLine = (earlier: DoorGrant) => earlier.line === grant.line && !grantsOfThisFile.includes(earlier);
      if (!Number.isInteger(grant.line) || grants.some(sharesItsLine)) refuse(`grant line ${grant.line} is not a number of its own`);
      if (grantsOfThisFile.some((earlier) => earlier.line === grant.line && (earlier.action === grant.action || earlier.door !== grant.door))) refuse(`grant line ${grant.line} repeats an action or a door`);
      if (!DOORS.includes(grant.door)) refuse(`line ${grant.line} names no door`);
      if (grant.operations !== "every" && !(Array.isArray(grant.operations) && grant.operations.length > 0)) refuse(`line ${grant.line} names no operation`);
      if (!Array.isArray(grant.resources) || grant.resources.length === 0) refuse(`line ${grant.line} names no resource`);
      for (const resource of grant.resources) {
        if (actionOf(resource) !== grant.action) refuse(`line ${grant.line} asks for ${grant.action} on ${resource}, which is not a right a door may hold`);
      }
      grants.push(grant);
      grantsOfThisFile.push(grant);
    }
  }
  return grants;
}

export type DoorSite = { brandId: string; tenantId: string; sharedStack?: boolean; bucketName: string; bucketArn: string; monitoringTableName?: string; knowledgeRunLedger?: KnowledgeRunLedger; hasAgents?: boolean };

/**
 * Environment and IAM for both doors of a dedicated site. The audit records are create-only: the role may put an object under the site's own folder only with an
 * `If-None-Match` header, so it cannot replace a record, and it can neither read nor delete one. The staff door may also put, and overwrite, a Reference's thumbnail in the
 * media folder of those copies, with no right to read, list or delete there. It may update, and not read, a monitor's row in the monitoring table (its code names
 * only this site's publication), read the site's listener index when the site has a tenant, and read the site's follow-up timers. The monitoring
 * stack names its own table, so the door reads the name when it runs, from the one parameter that stack writes. It may query the site's own knowledge run ledger, and read the one
 * parameter in which the ledger's own stack publishes the table's name; a build that does not know its site ID gives neither right. The door may read no
 * parameter but these two. On a site with agents it may read, list, create and update the site's run records, which its code keeps to runs of jobs, and put a message on the site's
 * own wake queue, whose address it is given because it may not look one up. It can neither read nor delete a message.
 * The admin door may read and add objects under the site's corpus folder (`corpora/`, and on a shared stack only `corpora/<tenant>/`) and list the bucket
 * with a prefix condition on that folder; it can delete nothing. One approved line that holds two actions is written as one grant for each, with the same line number in the same file. A first deploy leaves the Item table out; the doors then have nothing to
 * read the hold from and answer that they are not available. A shared stack is not wired: its one role would need every tenant's audit folder, which is not an approved right.
 */
export function wireStaffOperations(backend: any, site: DoorSite, grants: DoorGrant[] = readDoorGrants()): void {
  const itemTable = backend.data.resources.tables.Item as { tableArn: string } | undefined;
  if (itemTable === undefined) return;
  const functions: Record<Door, LambdaFunction> = { staff: backend.staffOperations.resources.lambda, admin: backend.adminOperations.resources.lambda };
  const auditFolder = site.tenantId || site.brandId;
  if (!/^[a-z0-9][a-z0-9-]*$/.test(auditFolder)) throw new Error(`The doors' audit folder must be a plain site or tenant id, not "${auditFolder}".`);
  if (site.sharedStack && site.tenantId === "") throw new Error("A shared stack's door may reach only its own tenant's corpus folder, and no tenant is known.");
  const corporaFolder = site.sharedStack ? `corpora/${site.tenantId}` : "corpora";
  const apiId = backend.data.resources.graphqlApi.apiId as string;

  for (const door of DOORS) {
    const lambda = functions[door];
    const stack = Stack.of(lambda);
    const resourceArn = (resource: string): string => {
      if (resource === ITEM_TABLE) return itemTable.tableArn;
      if (resource === AUDIT_RECORDS) return `${site.bucketArn}/audit/operations/${auditFolder}/*`;
      if (resource === REFERENCE_THUMBNAILS) return `${site.bucketArn}/media/assets/reference-thumbnails/*`;
      if (resource === MONITOR_ROWS) return monitoringViewTableArns(stack.region, stack.account)[0];
      if (resource === MONITORING_TABLE_NAME) return monitoringViewParameterArn(stack.region, stack.account);
      if (resource === LISTENER_INDEX) return `${site.bucketArn}/tenants/${site.tenantId}/site/listeners/*`;
      if (resource === FOLLOW_UP_TIMERS) return `arn:${stack.partition}:scheduler:${stack.region}:${stack.account}:schedule/${scheduleNames(site.brandId).group}/${FOLLOW_UP_ENTRY_PREFIX}*`;
      if (resource === WAKE_QUEUE) return wakeQueueArn(site.brandId, stack.partition, stack.region, stack.account);
      if (resource === CORPUS_FILES_READ || resource === CORPUS_FILES_WRITE) return `${site.bucketArn}/${corporaFolder}/*`;
      if (resource === CORPUS_LISTING) return site.bucketArn;
      if (resource === KNOWLEDGE_RUN_LEDGER) return `arn:aws:dynamodb:${stack.region}:${stack.account}:table/${knowledgeRunLedgerTableNamePattern(site.knowledgeRunLedger!.publication)}`;
      if (resource === KNOWLEDGE_RUN_LEDGER_NAME) return `arn:aws:ssm:${stack.region}:${stack.account}:parameter${knowledgeRunLedgerParameterName(site.knowledgeRunLedger!.publication)}`;
      const [, type, field] = SITE_API_FIELD.exec(resource)!;
      return `arn:aws:appsync:${stack.region}:${stack.account}:apis/${apiId}/types/${type}/fields/${field}`;
    };
    const resourcesThisSiteLacks = [...(site.tenantId === "" ? [LISTENER_INDEX] : []), ...(site.knowledgeRunLedger === undefined ? [KNOWLEDGE_RUN_LEDGER, KNOWLEDGE_RUN_LEDGER_NAME] : []), ...(site.hasAgents ? [] : [WAKE_QUEUE])];
    const ownGrants = grants.filter((grant) => grant.door === door && !resourcesThisSiteLacks.some((resource) => grant.resources.includes(resource)));
    for (const grant of ownGrants) {
      lambda.addToRolePolicy(
        new PolicyStatement({
          effect: Effect.ALLOW,
          actions: [grant.action],
          resources: grant.resources.map(resourceArn),
          ...(grant.resources.includes(AUDIT_RECORDS) ? { conditions: { Null: { "s3:if-none-match": "false" } } } : {}),
          ...(grant.resources.includes(CORPUS_LISTING) ? { conditions: { StringLike: { "s3:prefix": [`${corporaFolder}/*`] } } } : {}),
          ...(grant.resources.includes(MONITOR_ROWS) ? { conditions: { "ForAllValues:StringLike": { "dynamodb:LeadingKeys": MONITOR_ROW_KEYS } } } : {}),
        }),
      );
    }
    if (ownGrants.some((grant) => grant.action === "appsync:GraphQL")) {
      connectToSiteApi(lambda, backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl as string);
    }
    if (site.monitoringTableName && ownGrants.some((grant) => grant.resources.includes(MONITOR_ROWS))) {
      lambda.addEnvironment("PAPYRUS_MONITORING_TABLE_NAME", site.monitoringTableName);
    }
    if (site.knowledgeRunLedger && ownGrants.some((grant) => grant.resources.includes(KNOWLEDGE_RUN_LEDGER_NAME))) {
      lambda.addEnvironment("PAPYRUS_KNOWLEDGE_RUN_LEDGER_PARAMETER", knowledgeRunLedgerParameterName(site.knowledgeRunLedger.publication));
      lambda.addEnvironment("PAPYRUS_KNOWLEDGE_RUN_PUBLICATION", site.knowledgeRunLedger.publication);
    }
    if (ownGrants.some((grant) => grant.resources.includes(WAKE_QUEUE))) {
      lambda.addEnvironment("PAPYRUS_WAKE_QUEUE_URL", `https://sqs.${stack.region}.${stack.urlSuffix}/${stack.account}/${wakeQueueNames(site.brandId).queue}`);
      setSiteOrigin(lambda);
    }
    lambda.addEnvironment("PAPYRUS_ITEM_TABLE_ARN", itemTable.tableArn);
    lambda.addEnvironment("PAPYRUS_DOOR_AUDIT_BUCKET", site.bucketName);
    lambda.addEnvironment("PAPYRUS_DOOR_SITE_ID", site.brandId);
    if (site.tenantId !== "") lambda.addEnvironment("PAPYRUS_TENANT_ID", site.tenantId);
  }
}
