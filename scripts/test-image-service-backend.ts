import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { schema } from "../amplify/data/schema";
import { IMAGE_SERVICE_TIMEOUT_SECONDS } from "../amplify/functions/image-service/resource";
import { IMAGE_SERVICE_BUCKET_ACTIONS, IMAGE_SERVICE_BUCKET_PREFIX, IMAGE_SERVICE_FUNCTION_FIELDS, IMAGE_SERVICE_LIST_ACTIONS, IMAGE_SERVICE_MEDIA_ACTIONS, IMAGE_SERVICE_MEDIA_PREFIX, imageServiceSpendGrants, imageServiceBudgetPolicyObjectPattern } from "../amplify/functions/image-service/wire";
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

// The topics write door (PPY-39cc01): a signed-in editor's own session records a topic analysis through it, so the editor roles keep read only under topics/.
const topicsMutation = /topicsWrite\([^)]*\): AWSJSON[^\n]*/.exec(text)?.[0] ?? "";
assert.ok(topicsMutation, "the base schema defines topicsWrite");
assert.match(topicsMutation, /groups: \["editor", "admin"\]|groups: \["editor","admin"\]/, "editors and admins only");
assert.ok(!/allow: public|allow: private|provider: apiKey|identityPool/.test(topicsMutation), "no public, API-key or guest access");
assert.match(topicsMutation, /requestId: ID!/, "a write carries a request id");
assert.match(readFileSync(join(process.cwd(), "amplify/functions/image-service/wire.ts"), "utf8"), /allowTopicRunsAccess\(lambda, bucket\)/, "the function's role (not the editor's) reaches topics/");
assert.doesNotMatch(readFileSync(join(process.cwd(), "amplify/storage/resource.ts"), "utf8"), /"topics\/\*": \[\s*allow\.groups\(\["editor", "admin"\]\)\.to\(\[[^\]]*"write"/, "the editor and admin grant on topics/ stays read only");

// The function writes Item versions, the attachment rows of guideline documents, and Deliveries with their words and the relation of a correction: no other model is created or updated.
// It also gives a failed picture upload back to the upload function (abort), which deletes that file.
const mutations = IMAGE_SERVICE_FUNCTION_FIELDS.filter((field) => field.startsWith("Mutation/"));
assert.deepEqual(mutations.sort(), ["Mutation/fields/abortModelAttachmentUpload", "Mutation/fields/completeModelAttachmentUpload", "Mutation/fields/createDelivery", "Mutation/fields/createItem", "Mutation/fields/createModelAttachment", "Mutation/fields/createModelAttachmentDownload", "Mutation/fields/createModelAttachmentUpload", "Mutation/fields/createSemanticRelation", "Mutation/fields/issueStorySave", "Mutation/fields/updateDelivery", "Mutation/fields/updateItem", "Mutation/fields/updateReviewRequest", "Mutation/fields/updateSemanticRelation"]);

// Its role reaches only the payloads of Item versions in the bucket, to read and write, never delete (it lists the bucket only so a free key answers 404, PPY-3ff949).
assert.equal(IMAGE_SERVICE_BUCKET_PREFIX, "newsroom/payloads/item/");
assert.deepEqual([...IMAGE_SERVICE_BUCKET_ACTIONS].sort(), ["s3:GetObject", "s3:PutObject"]);

// Apply (PPY-c0f89e): the function may read and write only `media/assets/*` of the site's media, besides the payload prefix, and holds no delete.
assert.equal(IMAGE_SERVICE_MEDIA_PREFIX, "media/assets/");
assert.deepEqual([...IMAGE_SERVICE_MEDIA_ACTIONS].sort(), ["s3:GetObject", "s3:PutObject"]);
const storage = imageFunctionStorage();
// PPY-3ff949: HeadObject on a key that is not there answers 403 unless the role may list the bucket, so apply's first copy of any picture failed. The bucket-level ListBucket is the
// third grant; every key prefix apply reads or writes (the media copies and the candidate file) is covered by an object grant, and the listing grant is on the bucket itself.
assert.deepEqual([...IMAGE_SERVICE_LIST_ACTIONS], ["s3:ListBucket"]);
// PPY-39cc01: the topics write door adds the two grants of `allowTopicRunsAccess` (read and put on `topics/*`, and listing with that prefix), so a signed-in editor's request can be checked and signed.
assert.equal(storage.length, 5, "five storage grants: the candidate payloads, the picture copies, listing the bucket so a free key answers 404, and topics/ read, put and list");
const listing = storage.filter((statement) => statement.actions.includes("s3:ListBucket"));
assert.equal(listing.length, 2, "a listing grant for the free-key answer and one limited to topics/");
assert.ok(listing.every((statement) => statement.resources.every((resource) => !resource.includes("/media/") && !resource.includes("/newsroom/") && !resource.includes("/topics/"))), "the listing grants are on the bucket, not a prefix");
const objectGrants = storage.filter((statement) => !statement.actions.includes("s3:ListBucket"));
for (const prefix of ["/media/assets/*", "/newsroom/payloads/item/*", "/topics/*"]) {
  assert.ok(objectGrants.some((statement) => statement.actions.includes("s3:GetObject") && statement.resources.some((resource) => resource.includes(prefix))), `GetObject covers ${prefix}`);
}
assert.ok(storage.some((statement) => statement.resources.every((resource) => resource.includes("/media/assets/*"))), "one grant is media/assets/* only");
assert.ok(objectGrants.every((statement) => statement.resources.every((resource) => resource.includes("/media/assets/*") || resource.includes("/newsroom/payloads/item/*") || resource.includes("/topics/*"))), "no other prefix");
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
assert.match(python, /topicsWrite/, "the function serves the topics write door");
assert.match(readFileSync(join(process.cwd(), "src/papyrus_content/guidelines/s3_files.py"), "utf8"), /PAYLOAD_PREFIX = "newsroom\/payloads\/item\/"/, "the Python files stay under the prefix the role allows");

// The announcements write door moves a Delivery's follow-up timer with its due time (PPY-e2829f): the function may set `follow-up-*` entries in its own site's schedule group
// and names the site, the tenant and the bucket where the runner reads the agent policy. It reads and writes as the site's tenant (PPY-83bba1): a tenant site's Stories and candidates
// are found by slug only through the tenant's slug index.
const wire = readFileSync(join(process.cwd(), "amplify/functions/image-service/wire.ts"), "utf8");
assert.match(wire, /allowFollowUpTimers\(lambda, followUps\.brandId\)/, "the write door may set the site's follow-up timers");
for (const name of ["PAPYRUS_AGENT_PUBLICATION_ID", "PAPYRUS_TENANT_ID", "PAPYRUS_SITE_BUCKET", "PAPYRUS_AWS_ACCOUNT_ID"]) assert.match(wire, new RegExp(`"${name}"`), `the function is told ${name}`);
assert.ok(!/"PAPYRUS_AGENT_TENANT_ID"/.test(wire), "the tenant is named once, as the function's own");
assert.match(python, /DeliveryTimers\.from_environment/, "the write door builds the site's Delivery timers");

// A person's X thread of a published Story goes out under the publication's review (PPY-e05b8a): the door reads the agent policy, its catalogue rows and its body, and nothing else of the site store.
for (const field of ["Query/fields/getSiteDocument", "Query/fields/getSiteDocumentVersion"]) assert.ok(IMAGE_SERVICE_FUNCTION_FIELDS.includes(field), `the function may read ${field}`);
const siteDocumentGrants = JSON.parse(readFileSync(join(process.cwd(), "amplify/functions/agent-policy/site-document-grants.json"), "utf8"));
assert.deepEqual([...siteDocumentGrants.imageServiceReadOnlySiteDocumentKinds].sort(), ["agents", "learned_rules", "lists"], "it reads exactly the agent policy, the lists and the learned rules of the site store (PPY-e05b8a, PPY-dc5d9e, PPY-e705a8)");
assert.match(wire, /for \(const kind of siteDocumentGrants\.imageServiceReadOnlySiteDocumentKinds\) \{\s*lambda\.addToRolePolicy\(new PolicyStatement\(\{ effect: Effect\.ALLOW, actions: \["s3:GetObject"\], resources: \[`\$\{bucket\.bucketArn\}\/tenants\/\$\{followUps\.tenantId\}\/site\/\$\{kind\}\/\*`\] \}\)\);\s*\}/, "each of those is read only (s3:GetObject), under its own tenant's site documents and nothing else");
assert.ok(!/site\/\$\{kind\}[^\n]*s3:(Put|Delete)/.test(wire), "the function never writes a site document: the agent-policy function is their only writer");

console.log("image service backend: ok");

// A facts check on saved words is counted against the site's AI budget: this site's own rows only, a halt can be read and never lifted, and nothing is deleted.
const spendGrants = imageServiceSpendGrants("tenant-1");
assert.deepEqual(spendGrants, [
  { actions: ["dynamodb:GetItem"], leadingKeys: ["SPEND#HALT#tenant-1", "SPEND#HALT#ALL"] },
  { actions: ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query"], leadingKeys: ["SPEND#tenant-1#ai*", "SPEND#tenant-1#reservations"] },
]);
assert.ok(spendGrants.every((grant) => !grant.actions.includes("dynamodb:DeleteItem")), "no spend row is deleted");
assert.ok(spendGrants.every((grant) => grant.leadingKeys.every((key) => key.startsWith("SPEND#"))), "only spend rows");
assert.ok(!spendGrants.flatMap((grant) => grant.leadingKeys).some((key) => key.includes("tenant-2")), "no other site's rows");

// A site with no tenant is counted under its ledger name, publication:<owner> (policy_location.ledger_site_for): the same rights keyed by that name, and the agent policy of the bare owner is the only site document its function reads for the budget.
assert.match(wire, /imageServiceSpendGrants\(`publication:\$\{followUps\.brandId\}`\)/, "an untenanted site's spend rows are keyed by its ledger name");
assert.deepEqual(imageServiceSpendGrants("publication:anth-us"), [
  { actions: ["dynamodb:GetItem"], leadingKeys: ["SPEND#HALT#publication:anth-us", "SPEND#HALT#ALL"] },
  { actions: ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query"], leadingKeys: ["SPEND#publication:anth-us#ai*", "SPEND#publication:anth-us#reservations"] },
]);
assert.equal(imageServiceBudgetPolicyObjectPattern("anth-us"), "tenants/anth-us/site/agents/*");
