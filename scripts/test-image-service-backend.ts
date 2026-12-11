import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { App, Stack } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { Bucket } from "aws-cdk-lib/aws-s3";
import { Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import { schema } from "../amplify/data/schema";
import { IMAGE_SERVICE_TIMEOUT_SECONDS } from "../amplify/functions/image-service/resource";
import { wireImageService, IMAGE_SERVICE_BUCKET_ACTIONS, IMAGE_SERVICE_BUCKET_PREFIX, IMAGE_SERVICE_FUNCTION_FIELDS, IMAGE_SERVICE_MEDIA_ACTIONS, IMAGE_SERVICE_MEDIA_PREFIX } from "../amplify/functions/image-service/wire";
import { imageFunctionStorage } from "./picture-storage-grants";

const text = schema.transform().schema;

// One query and one mutation, admitted for editors and admins only.
const query = /imageRead\([^)]*\): AWSJSON[^\n]*/.exec(text)?.[0] ?? "";
assert.ok(query, "the base schema defines imageRead");
assert.match(query, /groups: \["editor", "admin"\]|groups: \["editor","admin"\]/, "editors and admins only");
assert.ok(!/allow: public|allow: private|provider: apiKey|identityPool/.test(query), "no public, API-key or guest access");
assert.match(query, /op: String!/, "the operation is required");

const mutation = /imageWrite\([^)]*\): AWSJSON[^\n]*/.exec(text)?.[0] ?? "";
assert.ok(mutation, "the base schema defines imageWrite");
assert.match(mutation, /groups: \["editor", "admin"\]|groups: \["editor","admin"\]/, "editors and admins only");
assert.ok(!/allow: public|allow: private|provider: apiKey|identityPool/.test(mutation), "no public, API-key or guest access");
assert.match(mutation, /requestId: ID!/, "a write carries a request id so it is safe to repeat");
assert.ok(IMAGE_SERVICE_TIMEOUT_SECONDS < 30, "the resolver finishes inside AppSync's 30 seconds");

// The guidelines door is the same shape: editors and admins at the door, a request id on every write, the same function.
const guidelinesQuery = /guidelinesRead\([^)]*\): AWSJSON[^\n]*/.exec(text)?.[0] ?? "";
assert.ok(guidelinesQuery, "the base schema defines guidelinesRead");
assert.match(guidelinesQuery, /groups: \["editor", "admin"\]|groups: \["editor","admin"\]/, "editors and admins only");
assert.ok(!/allow: public|allow: private|provider: apiKey|identityPool/.test(guidelinesQuery), "no public, API-key or guest access");
assert.match(guidelinesQuery, /op: String!/, "the operation is required");
assert.match(guidelinesQuery, /actorKind: String/, "a caller may declare itself an agent");
const guidelinesMutation = /guidelinesWrite\([^)]*\): AWSJSON[^\n]*/.exec(text)?.[0] ?? "";
assert.ok(guidelinesMutation, "the base schema defines guidelinesWrite");
assert.match(guidelinesMutation, /groups: \["editor", "admin"\]|groups: \["editor","admin"\]/, "editors and admins only");
assert.ok(!/allow: public|allow: private|provider: apiKey|identityPool/.test(guidelinesMutation), "no public, API-key or guest access");
assert.match(guidelinesMutation, /requestId: ID!/, "a guideline write carries a request id so it is safe to repeat");
assert.match(guidelinesMutation, /actorKind: String/, "a caller may declare itself an agent");

// The announcements door only reads: editors and admins, no request id, and the function lists no announcement mutation.
const announcementsQuery = /announcementsRead\([^)]*\): AWSJSON[^\n]*/.exec(text)?.[0] ?? "";
assert.ok(announcementsQuery, "the base schema defines announcementsRead");
assert.match(announcementsQuery, /groups: \["editor", "admin"\]|groups: \["editor","admin"\]/, "editors and admins only");
assert.ok(!/allow: public|allow: private|provider: apiKey|identityPool/.test(announcementsQuery), "no public, API-key or guest access");
assert.match(announcementsQuery, /op: String!/, "the operation is required");
// The announcements write door: a person's decision about one Delivery, editors and admins at the door, with a request id.
const announcementsMutation = /announcementsWrite\([^)]*\): AWSJSON[^\n]*/.exec(text)?.[0] ?? "";
assert.ok(announcementsMutation, "the base schema defines announcementsWrite");
assert.match(announcementsMutation, /groups: \["editor", "admin"\]|groups: \["editor","admin"\]/, "editors and admins only");
assert.ok(!/allow: public|allow: private|provider: apiKey|identityPool/.test(announcementsMutation), "no public, API-key or guest access");
assert.match(announcementsMutation, /requestId: ID!/, "a write carries a request id");

// The function writes Item versions, the attachment rows of guideline documents, and Deliveries with their words and the relation of a correction: no other model is created or updated.
const mutations = IMAGE_SERVICE_FUNCTION_FIELDS.filter((field) => field.startsWith("Mutation/"));
assert.deepEqual(mutations.sort(), ["Mutation/fields/completeModelAttachmentUpload", "Mutation/fields/createDelivery", "Mutation/fields/createItem", "Mutation/fields/createModelAttachment", "Mutation/fields/createModelAttachmentDownload", "Mutation/fields/createModelAttachmentUpload", "Mutation/fields/createSemanticRelation", "Mutation/fields/updateDelivery", "Mutation/fields/updateItem", "Mutation/fields/updateSemanticRelation"]);

// Its role reaches only the payloads of Item versions in the bucket, to read and write, never delete or list.
assert.equal(IMAGE_SERVICE_BUCKET_PREFIX, "newsroom/payloads/item/");
assert.deepEqual([...IMAGE_SERVICE_BUCKET_ACTIONS].sort(), ["s3:GetObject", "s3:PutObject"]);

// Apply (PPY-c0f89e): the function may read and write only `media/assets/*` of the site's media, besides the payload prefix, and holds no delete.
assert.equal(IMAGE_SERVICE_MEDIA_PREFIX, "media/assets/");
assert.deepEqual([...IMAGE_SERVICE_MEDIA_ACTIONS].sort(), ["s3:GetObject", "s3:PutObject"]);
const storage = imageFunctionStorage();
assert.equal(storage.length, 2, "two storage grants: the candidate payloads and the picture copies");
assert.ok(storage.some((statement) => statement.resources.every((resource) => resource.includes("/media/assets/*"))), "one grant is media/assets/* only");
assert.ok(storage.every((statement) => statement.resources.every((resource) => resource.includes("/media/assets/*") || resource.includes("/newsroom/payloads/item/*"))), "no other prefix");
assert.equal(storage.some((statement) => statement.actions.some((action) => /Delete|\*/.test(action))), false, "the function deletes nothing");

// The section style is one optional JSON field on the section.
const section = /type NewsroomSection @model[\s\S]*?\n}\n/.exec(text)?.[0] ?? "";
assert.match(section, /visualStyle: AWSJSON\n/, "NewsroomSection has an optional visualStyle");

// The Python function keeps the door closed to anyone outside the staff groups and reads the field the schema declares.
const python = readFileSync(join(process.cwd(), "src/papyrus_content/image_service.py"), "utf8");
assert.match(python, /has_editor_rights/, "the function repeats the group check");
assert.match(readFileSync(join(process.cwd(), "src/papyrus_content/images/profile_handlers.py"), "utf8"), /SECTION_STYLE_FIELD = "visualStyle"/);
assert.match(python, /guidelinesRead/, "the function serves the guidelines doors");
assert.match(python, /announcementsRead/, "the function serves the announcements door");
assert.match(python, /announcementsWrite/, "the function serves the announcements write door");
assert.match(readFileSync(join(process.cwd(), "src/papyrus_content/guidelines/s3_files.py"), "utf8"), /PAYLOAD_PREFIX = "newsroom\/payloads\/item\/"/, "the Python files stay under the prefix the role allows");

// The announcements write door moves a Delivery's follow-up timer with its due time (PPY-e2829f): the function may set `follow-up-*` entries in its own site's schedule group
// and names the site, the tenant (as the wake's, never as its own) and the bucket where the runner reads the agent policy.
const wire = readFileSync(join(process.cwd(), "amplify/functions/image-service/wire.ts"), "utf8");
assert.match(wire, /allowFollowUpTimers\(lambda, followUps\.brandId\)/, "the write door may set the site's follow-up timers");
for (const name of ["PAPYRUS_AGENT_PUBLICATION_ID", "PAPYRUS_AGENT_TENANT_ID", "PAPYRUS_SITE_BUCKET", "PAPYRUS_AWS_ACCOUNT_ID"]) assert.match(wire, new RegExp(`"${name}"`), `the function is told ${name}`);
assert.match(wire, /addEnvironment\("PAPYRUS_TENANT_ID", followUps\.tenantId\)/, "the function reads and writes as the dedicated site's tenant (PPY-5a22d9)");
assert.match(python, /DeliveryTimers\.from_environment/, "the write door builds the site's Delivery timers");

// The function acts as the site's tenant (PPY-5a22d9): a dedicated site with a tenant sets PAPYRUS_TENANT_ID from the same value the tools function gets, and a shared stack, whose one
// function serves many tenants, never holds a fixed one. The environment stays far under Lambda's 4 KB limit (budget 3,500 bytes; it was 854 before the tenant variable).
const ENVIRONMENT_BYTE_BUDGET = 3500;
const wiredEnvironment = (followUps?: { brandId: string; tenantId: string }) => {
  const stack = new Stack(new App(), "ImageService", { env: { account: "123456789012", region: "us-east-1" } });
  const lambda = new LambdaFunction(stack, "ImageServiceFunction", { runtime: Runtime.PYTHON_3_12, handler: "handler.handler", code: Code.fromInline("def handler(event, context): pass") });
  const backend = { imageService: { resources: { lambda } }, data: { resources: { cfnResources: { cfnGraphqlApi: { attrGraphQlUrl: "https://graphql.example/graphql" } } } }, storage: { resources: { bucket: new Bucket(stack, "Bucket") } } };
  wireImageService(backend, followUps, { openAiKeyParameter: "/papyrus/site/openai-key", siteOrigin: "https://site.example" });
  const functions = Object.values(Template.fromStack(stack).findResources("AWS::Lambda::Function")) as Array<{ Properties: { Environment: { Variables: Record<string, unknown> } } }>;
  return functions[0].Properties.Environment.Variables;
};
const environmentBytes = (variables: Record<string, unknown>) => Object.entries(variables).reduce((total, [name, value]) => total + Buffer.byteLength(name) + Buffer.byteLength(JSON.stringify(value)), 0);
const dedicated = wiredEnvironment({ brandId: "machines-on-machines-site", tenantId: "machines-on-machines" });
assert.equal(dedicated.PAPYRUS_TENANT_ID, "machines-on-machines", "a dedicated tenant site's image function acts as the tenant");
assert.equal(dedicated.PAPYRUS_AGENT_TENANT_ID, dedicated.PAPYRUS_TENANT_ID, "the wake and the client name the same tenant");
assert.equal(wiredEnvironment({ brandId: "site", tenantId: "" }).PAPYRUS_TENANT_ID, undefined, "a site with no tenant sets none");
assert.equal(wiredEnvironment(undefined).PAPYRUS_TENANT_ID, undefined, "a shared stack's image function holds no fixed tenant");
assert.equal(wiredEnvironment(undefined).PAPYRUS_AGENT_TENANT_ID, undefined, "nor does it name one for wakes");
const dedicatedBytes = environmentBytes(dedicated);
assert.ok(dedicatedBytes < ENVIRONMENT_BYTE_BUDGET, `the image function's environment is ${dedicatedBytes} bytes, over the ${ENVIRONMENT_BYTE_BUDGET} budget`);
console.log(`image service environment: ${dedicatedBytes} bytes on a dedicated tenant site, ${environmentBytes(wiredEnvironment(undefined))} on a shared stack`);

console.log("image service backend: ok");
