import { Stack } from "aws-cdk-lib";
import { Effect, PolicyStatement } from "aws-cdk-lib/aws-iam";
import type { Function as LambdaFunction } from "aws-cdk-lib/aws-lambda";
import { allowFollowUpTimers } from "../../agents/schedule-group";
import { setModelKeyParameter } from "../../agents/model-key";
import { connectToSiteApi } from "../../site-api-access";
import { allowTopicRunsAccess } from "../search-document/wire";
import { MONITORING_TABLE_PARAMETER, monitoringViewParameterArn, monitoringViewTableArns } from "../monitoring-view/wire";
import siteDocumentGrants from "../agent-policy/site-document-grants.json";

/**
 * What the function reads and writes with its own role, through the site's own API (`allow.resource(imageService)` in the schema grants query and
 * mutate; the function calls no other service). Today: the doctrine and Story `Item` records it reads by index and the new profile version it writes,
 * the `NewsroomSection` it reads, the `ModelAttachment` row of an example picture it checks before listing it, and the canonical `KnowledgeCorpus` that names the publication. The guideline operations add the `ModelAttachment` rows
 * that name a document's file (read by owner index, created with the file) and, below, the storage prefix of Item payloads. Later build steps add the
 * candidate model; each adds its own grant here, and none is granted before its operations exist.
 */
export const IMAGE_SERVICE_FUNCTION_FIELDS = [
  "Query/fields/listKnowledgeCorporaByRoleAndName",
  "Query/fields/itemBySlug",
  // A site whose records carry a tenant: the function reads as that tenant (PAPYRUS_TENANT_ID below), and a slug is found through the tenant's own index.
  "Query/fields/itemByTenantSlug",
  "Query/fields/listItemsByLineageAndVersion",
  "Query/fields/getNewsroomSection",
  "Query/fields/getModelAttachment",
  "Query/fields/listNewsroomSections",
  // Guideline documents (PPY-8d41d7): the attachment rows that name each version's file, found by owner and role.
  "Query/fields/listModelAttachmentsByOwnerRoleAndSortKey",
  // The announcements door (PPY-e4ae3a) reads, never writes: an Announcement by id, its Deliveries, what is due, the planned list, the relation both ways, a Story's title and an open flag.
  "Query/fields/getAnnouncementDecision",
  "Query/fields/listAnnouncementDecisionsByStateAndReleaseAt",
  "Query/fields/listDeliveriesByAnnouncementAndCreatedAt",
  "Query/fields/listDeliveriesByDueKeyAndDueAt",
  "Query/fields/listSemanticRelationsByObjectState",
  "Query/fields/listSemanticRelationsBySubjectState",
  "Query/fields/getItem",
  "Query/fields/getReviewRequest",
  // Putting a picture on a Story (PPY-c0f89e): the pictures a version holds, and the signed-in person's public handle for the version's provenance.
  "Query/fields/listMediaAssetsByItemAndSortKey",
  "Query/fields/listUserIdentitiesByCognitoSub",
  "Query/fields/getUserProfile",
  // The announcements write door: one Delivery read and its review changed (a person's approval), with the row's own revision as the condition.
  "Query/fields/getDelivery",
  // ...and the publication's review a person's X thread of a published Story goes out under (PPY-e05b8a): the agent policy's catalogue rows, read only; its body is read below.
  "Query/fields/getSiteDocument",
  "Query/fields/getSiteDocumentVersion",
  "Mutation/fields/updateDelivery",
  // ...and the flag that asked a person for a late newsletter issue's new time, acknowledged when they give it one.
  "Mutation/fields/updateReviewRequest",
  // A person's correction (PPY-e7a232): the next generation of a sent Delivery is created, and the ``supersedes`` relation between the two is written (read, then created or updated).
  "Mutation/fields/createDelivery",
  "Query/fields/getSemanticRelation",
  "Mutation/fields/createSemanticRelation",
  "Mutation/fields/updateSemanticRelation",
  // ...and the edits of a Delivery's words (PPY-e7a232): each version is one attachment, uploaded and read through presigned slots.
  "Mutation/fields/createModelAttachmentUpload",
  "Mutation/fields/completeModelAttachmentUpload",
  "Mutation/fields/createModelAttachmentDownload",
  "Mutation/fields/createItem",
  "Mutation/fields/updateItem",
  "Mutation/fields/createModelAttachment",
  // A picture brought in from a web address (PPY-24a00d): the Story or Reference it is for is read, and the candidate is written with the Item, attachment and payload grants above.
  "Query/fields/getReference",
  "Query/fields/listReferencesByLineageAndVersion",
  // A Story saved with its pictures (`image_story_save`, PPY-beea64): each upload is completed and checked here, and a picture that fails its checks is given back to the upload
  // function, which deletes the file (the function itself deletes nothing).
  "Mutation/fields/abortModelAttachmentUpload",
  // An issue Story's next version (PPY-2c29e5): the door's change is the site's `issueStorySave` mutation, which content-actions answers, so one function holds the Story tables for it and the runner and this door write the same way.
  "Mutation/fields/issueStorySave",
  // The learned rules page lists what the drafter learned with its health (the account's Deliveries newest first) and the active examples (the sparse example index).
  ...siteDocumentGrants.imageServiceAppsyncFieldsForLearnedRules,
];

/**
 * The payloads of Item versions are the only files this function touches: guideline documents and, for a picture brought in from a web address (`images candidates create --url`, PPY-24a00d), the
 * candidate picture, which is private and never under `media/`. Nothing else in the bucket is reachable, and no new permission was needed for the fetch: it is outbound HTTPS from a function that
 * is not in a private network, to public addresses only (`src/papyrus_content/images/safe_fetch.py`), and the bytes are written here with this same grant.
 */
export const IMAGE_SERVICE_BUCKET_PREFIX = "newsroom/payloads/item/";
export const IMAGE_SERVICE_BUCKET_ACTIONS = ["s3:GetObject", "s3:PutObject"];

/**
 * Apply copies a candidate's file into the site's media (PPY-c0f89e): this is the one function that writes `media/assets/*` for a Story picture. It reads a key to see what it holds (a name
 * that holds other content is numbered, the same content keeps its path) and writes only a key nothing holds (a conditional put); it never deletes. The candidate's file is read through
 * the payload prefix above.
 */
export const IMAGE_SERVICE_MEDIA_PREFIX = "media/assets/";
export const IMAGE_SERVICE_MEDIA_ACTIONS = ["s3:GetObject", "s3:PutObject"];

/**
 * Apply asks `HeadObject` whether a `media/assets/` key is taken, and S3 answers a key that does not exist with 403, not 404, to a caller that cannot list the bucket: so the first apply of any
 * picture failed with "403 Forbidden" (PPY-3ff949). `s3:ListBucket` on the bucket is what turns that answer into the 404 the placer reads as "free". It is granted on the bucket itself, without a
 * `s3:prefix` condition, because the condition does not apply to a HeadObject check and would leave the 403. It lets the function list key names, never read or write any beyond the prefixes above.
 */
export const IMAGE_SERVICE_LIST_ACTIONS = ["s3:ListBucket"];

/**
 * What apply needs to save the Story's next version in one conditional transaction, handed in by the site backend, which owns the tables, the Story activity table and the sign-in client
 * ids: the same wiring the stories commands have in content-actions, so the two never differ.
 */
export type ImageServiceStoryWriting = (lambda: LambdaFunction) => void;

/**
 * Where the announcements write door sets a Delivery's follow-up timer (PPY-e2829f): a person's review change, release, edit or unlock moves the Delivery's due time, and its
 * timer moves with it, so the scheduled send goes at the new time. Only a dedicated site with a tenant: the wake names the tenant and bucket where the runner reads the site's
 * agent policy, and a shared stack's function acts for many tenants.
 */
export type ImageServiceFollowUps = { brandId: string; tenantId: string };

/**
 * What a person's correction needs to check its words (the facts of an X post are judged by a model): the NAME of the SSM parameter the model key is read from
 * (`agents.openAiKeyParameter`, as the agent runs do: `model-key.ts`) and the site's public origin, which the post's link is built from. Neither is a secret.
 */
export type ImageServiceCorrections = { openAiKeyParameter?: string; siteOrigin?: string };

/** The function's environment: the site's own API, and (for a correction's checks) the name of the model key's parameter, which it reads with its own role and never stores. */
/**
 * What the function may do in the monitoring table, and only to this site's own rows. A function that spends must not be able to lift a halt, so the halt switches are read and never written;
 * the AI totals and the reservations are read, added to and queried; nothing is deleted (releasing a reservation settles it with an update). The condition requires the key to be present,
 * so a request that names no key passes none of them.
 */
export const imageServiceSpendGrants = (tenantId: string) => [
  { actions: ["dynamodb:GetItem"], leadingKeys: [`SPEND#HALT#${tenantId}`, "SPEND#HALT#ALL"] },
  { actions: ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query"], leadingKeys: [`SPEND#${tenantId}#ai*`, `SPEND#${tenantId}#reservations`] },
];

export const imageServiceBudgetPolicyObjectPattern = (policyOwner: string) => `tenants/${policyOwner}/site/agents/*`;

export function wireImageService(backend: any, followUps?: ImageServiceFollowUps, corrections: ImageServiceCorrections = {}, storyWriting?: ImageServiceStoryWriting): void {
  const lambda = backend.imageService.resources.lambda as LambdaFunction;
  connectToSiteApi(lambda, backend.data.resources.cfnResources.cfnGraphqlApi.attrGraphQlUrl as string);
  // Read and write of the guideline documents, on the payload prefix of Item versions only (the role, not a bucket policy, as the other functions do it,
  // so the storage and data stacks do not depend on each other).
  const bucket = backend.storage.resources.bucket;
  lambda.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: IMAGE_SERVICE_BUCKET_ACTIONS,
      resources: [`${bucket.bucketArn}/${IMAGE_SERVICE_BUCKET_PREFIX}*`],
    }),
  );
  lambda.addToRolePolicy(
    new PolicyStatement({
      effect: Effect.ALLOW,
      actions: IMAGE_SERVICE_MEDIA_ACTIONS,
      resources: [`${bucket.bucketArn}/${IMAGE_SERVICE_MEDIA_PREFIX}*`],
    }),
  );
  lambda.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: IMAGE_SERVICE_LIST_ACTIONS, resources: [bucket.bucketArn] }));
  // The topics write door (PPY-39cc01) reads a run to check the request and signs an upload address for one `topics/` object; the editor and admin sign-in roles keep read only there.
  allowTopicRunsAccess(lambda, bucket);
  if (storyWriting) storyWriting(lambda);
  setModelKeyParameter(lambda, corrections.openAiKeyParameter);
  if (corrections.openAiKeyParameter !== undefined) {
    const stack = Stack.of(lambda);
    lambda.addToRolePolicy(
      new PolicyStatement({
        effect: Effect.ALLOW,
        actions: ["ssm:GetParameter"],
        resources: [`arn:${stack.partition}:ssm:${stack.region}:${stack.account}:parameter${corrections.openAiKeyParameter}`],
      }),
    );
  }
  if (corrections.siteOrigin) lambda.addEnvironment("SITE_ORIGIN", corrections.siteOrigin);
  lambda.addEnvironment("PAPYRUS_MEDIA_BUCKET_NAME", bucket.bucketName);
  lambda.addEnvironment("papyrusMedia_BUCKET_NAME", bucket.bucketName);
  if (followUps !== undefined && followUps.tenantId !== "") {
    const stack = Stack.of(lambda);
    allowFollowUpTimers(lambda, followUps.brandId);
    lambda.addEnvironment("PAPYRUS_AGENT_PUBLICATION_ID", followUps.brandId);
    // The function reads and writes as the site's tenant, as the signed-in command line and the hosted tools do: a Story, a candidate and a guideline document of a
    // site whose records carry a tenant are found only through the tenant's own slug index (itemByTenantSlug). Without it, apply and a picture from a web address
    // could not find the Story they were for (PPY-83bba1). A Delivery's follow-up wake names the same tenant.
    lambda.addEnvironment("PAPYRUS_TENANT_ID", followUps.tenantId);
    lambda.addEnvironment("PAPYRUS_SITE_BUCKET", bucket.bucketName);
    // The site documents this function reads and never writes (`tenants/<tenant>/site/<kind>/<version>.json`, kinds in site-document-grants.json): the agent policy, for the review of a person's X thread
    // of a published Story (PPY-e05b8a); the lists, for a person's `lists assemble` (PPY-dc5d9e); and the learned rules, which the learned rules page lists and whose changes it sends to the agent-policy function (PPY-e705a8).
    for (const kind of siteDocumentGrants.imageServiceReadOnlySiteDocumentKinds) {
      lambda.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:GetObject"], resources: [`${bucket.bucketArn}/tenants/${followUps.tenantId}/site/${kind}/*`] }));
    }
    // A facts check on words a person or an agent saved makes a model call, so it is set aside in and counted against the site's one AI budget (src/papyrus_content/announcements/recheck_budget.py).
    lambda.addEnvironment("PAPYRUS_MONITORING_TABLE_PARAMETER", MONITORING_TABLE_PARAMETER);
    lambda.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["ssm:GetParameter"], resources: [monitoringViewParameterArn(stack.region, stack.account)] }));
    for (const grant of imageServiceSpendGrants(followUps.tenantId)) {
      lambda.addToRolePolicy(new PolicyStatement({
        effect: Effect.ALLOW,
        actions: grant.actions,
        resources: monitoringViewTableArns(stack.region, stack.account).slice(0, 1),
        conditions: {
          "ForAllValues:StringLike": { "dynamodb:LeadingKeys": grant.leadingKeys },
          "Null": { "dynamodb:LeadingKeys": "false" },
        },
      }));
    }
    lambda.addEnvironment("PAPYRUS_AWS_ACCOUNT_ID", stack.account);
    lambda.addEnvironment("PAPYRUS_AWS_PARTITION", stack.partition);
  } else if (followUps !== undefined) {
    // A site with no tenant is known by its policy owner, the site itself (docs/design/always-on-agents-architecture.md): its agent policy is kept under that name and its AI spend under `publication:` and that name, as every other writer of the spend ledger names it (policy_location.ledger_site_for). The function
    // is given only what counting a model call against the site's AI budget needs, so it makes no paid call it cannot count. It reads the agent policy and nothing else of the site's documents.
    const stack = Stack.of(lambda);
    lambda.addEnvironment("PAPYRUS_POLICY_OWNER", followUps.brandId);
    lambda.addEnvironment("PAPYRUS_SITE_BUCKET", bucket.bucketName);
    lambda.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["s3:GetObject"], resources: [`${bucket.bucketArn}/${imageServiceBudgetPolicyObjectPattern(followUps.brandId)}`] }));
    lambda.addEnvironment("PAPYRUS_MONITORING_TABLE_PARAMETER", MONITORING_TABLE_PARAMETER);
    lambda.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["ssm:GetParameter"], resources: [monitoringViewParameterArn(stack.region, stack.account)] }));
    for (const grant of imageServiceSpendGrants(`publication:${followUps.brandId}`)) {
      lambda.addToRolePolicy(new PolicyStatement({
        effect: Effect.ALLOW,
        actions: grant.actions,
        resources: monitoringViewTableArns(stack.region, stack.account).slice(0, 1),
        conditions: {
          "ForAllValues:StringLike": { "dynamodb:LeadingKeys": grant.leadingKeys },
          "Null": { "dynamodb:LeadingKeys": "false" },
        },
      }));
    }
  }
}
