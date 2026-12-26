from __future__ import annotations

import contextlib
import contextvars
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import random
import sys
import threading
import time
import http.client
import urllib.parse
from typing import Any, Callable, Iterator

from . import request_meter
from .content_item_lifecycle import HEAD_STAGE_KEY_FIELD
from .item_language import with_item_language
from .reference_feed_keys import without_null_index_keys
from .env import graphql_endpoint, graphql_timeout_seconds, site_tenant_id
from .guest_auth import refuse_guest_auth
from .graphql_http import CREDENTIAL_REJECTION_STATUS_CODES, graphql_request_headers
from .operator_errors import GraphQLRequestError, GraphQLTimeoutError, credential_recovery_guidance, hold_refusal_text
from .tenancy import (
    TENANT_FIELD,
    TENANT_ID_ENVIRONMENT_VARIABLE,
    is_shared_stack,
    TENANT_LISTING_QUERIES,
    TENANT_MODELS,
    TenantError,
    row_belongs_to_tenant,
    rows_for_tenant,
    tenant_id_from_environment,
    tenant_row_with_bare_record_id,
    tenant_scoped_index,
    tenant_scoped_record_id,
    tenant_scoped_value,
    TENANT_FIELD_MODELS,
    tenant_field_stamped_payload,
    tenant_stamped_payload,
    validate_tenant_id,
)

VERSION_FIELDS = (
    "lineageId versionNumber previousVersionId versionState versionCreatedAt "
    "versionCreatedBy changeReason contentHash"
)
CATEGORY_SET_FIELDS = (
    f"{VERSION_FIELDS} id corpusId classifierId displayName description status generatedAt "
    "categoryCount importRunId"
)
CATEGORY_FIELDS = (
    f"{VERSION_FIELDS} id categorySetId corpusId categoryKey parentCategoryId parentCategoryKey "
    "displayName shortTitle subtitle description aliases status seedItemIds holdoutItemIds rank depth "
    "isPinned importRunId updatedAt"
)
CATEGORY_KEYWORD_FIELDS = (
    "id categorySetId corpusId categoryKey categoryLineageId categoryId keyword normalizedKeyword weight rank "
    "source sourceTopicId importRunId metadata createdAt updatedAt"
)
PROPOSAL_FIELDS = (
    "id categorySetId corpusId importRunId proposalKind steeringDomain status title summary categoryKey "
    "targetCategoryKey graphEntityId relationshipType displayName shortTitle subtitle description "
    "evidenceItemIds suggestedSeedItemIds suggestedHoldoutItemIds sourceSnapshotId proposedAt "
    "reviewedAt reviewedBy updatedAt"
)
LEXICAL_STEERING_RULE_FIELDS = (
    "id tenantId ruleKind term normalizedTerm scope status corpusId classifierId categorySetId categoryKey note source createdBy createdAt updatedAt metadata"
)
DECISION_FIELDS = "id proposalId categorySetId action actorSub actorLabel note selectedCategoryKey createdAt"
SEMANTIC_RELATION_TYPE_FIELDS = (
    "id key label inverseLabel description domain status allowedSubjectKinds allowedObjectKinds "
    "isDirectional isSymmetric isTransitive contextPackTags createdAt updatedAt metadata"
)
KNOWLEDGE_CORPUS_FIELDS = "id name role itemCount generatedAt latestImportRunId createdAt updatedAt"
KNOWLEDGE_IMPORT_RUN_FIELDS = (
    "id corpusId importKind corpusImportKindKey classifierId sourceSnapshotId status generatedAt "
    "importedAt itemCount categoryCount proposalCount artifactCount referenceCount relationCount warningCount"
)
KNOWLEDGE_RAW_PAYLOAD_FIELDS = "id ownerType ownerId payloadKind importRunId createdAt updatedAt"
REFERENCE_FIELDS = (
    f"{VERSION_FIELDS} id tenantId corpusId externalItemId title authors sourceUri storagePath mediaType byteSize sha256 "
    "sourcePublishedAt sourceUpdatedAt retrievedAt inboundCitationCount outboundCitationCount "
    "importRunId importedAt createdAt curationStatus "
    "curationStatusKey curationStatusUpdatedAt curationStatusUpdatedBy curationStatusReason curationReasonCode curationActorKind curationSectionId curationSectionUpdatedAt curationSectionUpdatedBy curationSectionActorKind curationSectionReason curationSectionDecisionRelationId curationShareable curationDelegation curationDecisionRelationId curationNeighbours starRating starRatedAt starRatedBy newsroomFeedKey reviewedFeedKey "
    "discoveredByMonitorId discoveryDetails discoveryRule feedStateKey feedArrivalAt predictedAcceptProbability predictionDecidedAt predictionSortKey starFeedKey captureState captureReason contentNeededKey medium evidenceLevel playlistUrl mediumFeedKey thumbnailPath publicFeedKey publicOrderKey cardImage cardSummary cardSiteName cardPageTitle topicScopeKey topicDate updatedAt"
)
# What the topic scope index projects (amplify/data/schema.ts, PPY-bbb4d0): a scope read asks for these and nothing else, so it reads index pages and no table rows.
TOPIC_SCOPE_FIELDS = "id lineageId versionNumber contentHash topicScopeKey sourcePublishedAt"   # the earlier index (sort sourcePublishedAt); removed once the readers have moved
TOPIC_DATE_FIELDS = "id lineageId versionNumber contentHash topicScopeKey topicDate sourcePublishedAt"
REFERENCE_ATTACHMENT_FIELDS = (
    "id referenceId referenceLineageId referenceVersionNumber referenceVersionKey role sortKey storagePath "
    "sourceUri filename mediaType byteSize sha256 etag importRunId importedAt metadata"
)
ASSIGNMENT_FIELDS = (
    "id assignmentTypeKey queueKey queueStatusKey status priority title assigneeType assigneeId assigneeKey "
    "claimedAt claimExpiresAt completedAt canceledAt corpusId categorySetId classifierId sourceSnapshotId "
    "importRunId sectionId sectionKey sectionType sectionStatusKey sectionQueueStatusKey primaryFocusCategoryKey "
    "topicScopeCategoryKeys createdBy createdAt updatedAt summary newsroomFeedKey itemLineageId"
)
ASSIGNMENT_EVENT_FIELDS = (
    "id assignmentId assignmentTypeKey queueKey eventType fromStatus toStatus actorSub actorLabel note createdAt"
)
SEMANTIC_RELATION_FIELDS = (
    "id tenantId relationState predicate relationTypeId relationTypeKey relationDomain subjectKind subjectId "
    "subjectLineageId subjectVersionNumber objectKind objectId objectLineageId objectVersionNumber "
    "subjectStateKey objectStateKey objectSubjectStateKey predicateObjectStateKey subjectVersionKey "
    "objectVersionKey score confidence rank classifierId modelVersion reviewRecommended sourceSnapshotId "
    "importRunId importedAt createdAt updatedAt newsroomFeedKey metadata"
)
MESSAGE_FIELDS = (
    "id tenantId messageKind messageDomain status summary source importRunId authorSub authorUserProfileId authorLabel "
    "threadId parentMessageId sequenceNumber role messageType content semanticLayer searchVisibility responseTarget "
    "responseStatus responseOwner responseStartedAt responseCompletedAt responseError metadata newsroomFeedKey createdAt updatedAt "
    "editedAt deletedAt deletedBySub"
)
MESSAGE_THREAD_FIELDS = (
    "id tenantId threadKind status title summary primaryAnchorKind primaryAnchorId primaryAnchorLineageId primaryAnchorKey "
    "createdBySub createdByUserProfileId createdByLabel messageCount lastMessageId lastMessageAt contextDigest "
    "activeResponseMessageId responseLockOwner responseLockExpiresAt metadata createdAt updatedAt newsroomFeedKey sectionId"
)
PROCEDURE_DEFINITION_FIELDS = (
    "id procedureKey title category description enabled enabledStatus currentVersionId createdBy createdAt "
    "updatedBy updatedAt newsroomFeedKey"
)
PROCEDURE_VERSION_FIELDS = (
    "id procedureId procedureKey versionNumber status isCurrent label tactusSource parameterSchema defaults "
    "changelog createdBy createdAt updatedBy updatedAt"
)
PROCEDURE_RUN_FIELDS = (
    "id procedureId procedureKey procedureVersionId procedureVersionNumber assignmentId runStatus requestedBy "
    "requestedAt startedAt finishedAt resultSummary errorSummary attempt newsroomFeedKey"   # a run's input, output and error are its stored body (run_bodies.py)
)
PROCEDURE_RUN_TODAY_FIELDS = (   # one run as Today lists it: no input, output or usage, which hold whole bodies
    "id tenantId procedureKey runStatus outcome outcomeReason automationId responsibility subjectKind subjectId subjectVersion rung "
    "requestedAt startedAt finishedAt costUsd errorSummary"
)
PROCEDURE_RUN_ATTENTION_FIELDS = (   # one run that needs a person: what it was, why, and when it needed attention
    "id tenantId procedureKey runStatus outcome outcomeReason automationId responsibility subjectKind subjectId requestedAt finishedAt "
    "errorSummary attentionKey dueAt acknowledgedAt acknowledgedBy"
)
PROCEDURE_RUN_COST_FIELDS = "usage costUsd outcome outcomeReason automationId"   # added after the base list: a backend that predates them refuses a query that names them
AUTOMATION_FIELDS = (
    "id title description enabled trigger procedureKey responsibility definitionId definitionVersion definitionDigest definition definitionRetiredAt inputTemplate limits "
    "createdBy createdAt updatedBy updatedAt"
)
REVIEW_REQUEST_FIELDS = (
    "id tenantId subject mode reason ask raisedBy raisedAt deadline state reviewStateKey dueAt answer links history appliedIn updatedAt"
)
REVIEW_READ_MARK_FIELDS = "id requestId userKey readAt"
LOCALIZATION_REQUEST_FIELDS = (
    "id tenantId languageGroupId language sourceVersionId sourceVersionNumber sourceContentHash state requestedBy requestedAt runKey reason automationId publish updatedAt"
)
ENTITY_LABEL_FIELDS = (
    "id tenantId entityKind entityId entityKey language role text textLanguage nameKey sortKey description equivalence origin pinned reviewedBy reviewedAt "
    "sourceContentHash syncState workKey slug provenanceId createdAt updatedAt"
)
CONCEPT_MATCH_KEY_FIELDS = "id tenantId entityId nodeKind matchKey createdAt updatedAt"
STORY_VARIATION_FIELDS = (
    "id storyLineageId variationNumber status point headline deck bodyMarkus section connections origin basedOnVariationIds requestMessageId "
    "pointCheck runId model createdBy decidedBySub decidedByLabel decidedAt decisionReason createdAt updatedAt"
)
ANNOUNCEMENT_SPEND_FIELDS = "id accountId cycleStart total updatedAt"
ANNOUNCEMENT_DECISION_FIELDS = "id tenantId dedupeKey kind state releaseAt createdBy trigger history revision createdAt updatedAt"
DELIVERY_FIELDS = (
    "id tenantId announcementId channel accountId accountKey audience mode state blockedReason generation version textKey imageKey contentHash versions candidates draftedBy checks "
    "approval approvalPolicy approvedVersion approvedBy approvedAt releaseAt lockAt lockedAt lockedVersion preferredVersion machineVersion exampleScope exampleState exampleAt exampleKey nextAttemptAt waitingFor dueAt dueKey "
    "resultUrl providerId cost counts attempts supersedes supersededBy history revision createdAt updatedAt"
)
REVIEW_RECIPIENT_RULE_FIELDS = "id scope key roles emails updatedBy updatedAt"
EDITORIAL_CHECK_SETTINGS_FIELDS = "id tenantId settings spimesRolloutAt spimesMode"
USER_ROLE_ASSIGNMENT_FIELDS = (
    "id userProfileId userSub email role status grantedBy grantedAt revokedAt notes"
)
USER_PROFILE_PUBLIC_FIELDS = "id publicHandle"   # the home-page threads read only the opt-in handle of a profile, never its email or name
MODEL_ATTACHMENT_FIELDS = (
    "id tenantId ownerKind ownerId ownerLineageId ownerVersionNumber ownerVersionKey role sortKey storagePath filename "
    "mediaType byteSize sha256 etag importRunId createdAt updatedAt status"
)
NEWSROOM_SECTION_FIELDS = (
    "id title shortTitle type editorialMission editorialPolicy enabled enabledStatus sortOrder "
    "defaultArticleTypes defaultPageBudget assignmentGuidance killCriteria visualGuidance createdAt updatedAt tenantId coreConcepts"
)
EDITION_FIELDS = (
    f"{VERSION_FIELDS} id slug title status editionDate publishedAt description layoutPlan metadata"
)
PUBLISHED_EDITION_FIELDS = (
    "id sourceEditionId editionLineageId versionNumber slug title status editionDate publishedAt description layoutPlan metadata"
)
EDITION_ITEM_FIELDS = (
    "id editionId editionLineageId itemId itemLineageId placementKey sortKey pageNumber priority metadata"
)
EDITION_SLOT_FIELDS = (
    "id editionId sectionKey slotRank targetType targetLengthBand minImageAssets status selectedAssignmentId metadata createdAt updatedAt"
)
PUBLISHED_EDITION_ITEM_FIELDS = (
    "id publishedEditionId publishedItemId sourceEditionItemId sourceEditionId sourceItemId editionLineageId "
    "itemLineageId placementKey sortKey pageNumber priority metadata"
)
ITEM_FIELDS = (
    f"{VERSION_FIELDS} id tenantId tenantSlug type status typeStatus stage slug shortSlug section sectionStatus title headline deck body "
    "byline dateline publishedAt versionPublishedAt versionPublishedBy editionDate sortTitle pullQuotes layout editorial updatedAt bodyMarkus bodyIr aliases metadata starRating starRatedAt starRatedBy parentLineageId "
    "language languageGroupId sourceLineageId sourceVersionNumber sourceContentHash syncState"
)
PUBLISHED_ITEM_FIELDS = (
    "id createdAt updatedAt tenantId tenantSlug sourceItemId itemLineageId versionNumber type status typeStatus slug shortSlug section sectionStatus "
    "title headline deck body byline dateline publishedAt versionPublishedAt versionPublishedBy editionDate sortTitle pullQuotes layout editorial bodyMarkus bodyIr aliases metadata language languageGroupId"
)
SUMMARY_PAGE_SIZE = 1000
UNTENANTED_SWEEP_NAME = "untenanted-site-rows"   # the named sweep an untenanted site reads its own rows in (list_tenant_rows)
PUBLISHED_ITEM_SUMMARY_FIELDS = (
    "id tenantId sourceItemId itemLineageId versionNumber type status slug section title aliases publishedAt versionPublishedAt versionPublishedBy metadata language languageGroupId"
)
MEDIA_ASSET_FIELDS = (
    "id itemId tenantId type role sortKey storagePath externalUrl alt caption credit width height aspectRatio focalX focalY "
    "minHeight preferredHeight maxHeight crop wrapsText metadata"
)
PUBLISHED_MEDIA_ASSET_FIELDS = (
    "id sourceMediaAssetId tenantId publishedItemId sourceItemId itemLineageId type role sortKey storagePath externalUrl alt "
    "caption credit width height aspectRatio focalX focalY minHeight preferredHeight maxHeight crop wrapsText metadata"
)
PUBLIC_ID_CLAIM_FIELDS = "id tenantId publicId languageGroupId itemLineageId claimedAt legacyPaths"
ITEM_TAG_FIELDS = "id itemId tagId itemType itemStatus tagSlug publishedAt"
TAG_FIELDS = "id slug label type description"
SEMANTIC_NODE_FIELDS = (
    f"{VERSION_FIELDS} id nodeKey nodeKind corpusId categorySetId categoryLineageId categoryKey displayName "
    "description aliases authorityScore authorityRank acceptedReferenceMentionCount distinctSourceKindCount relationCount pageAnswer "
    "status importRunId createdAt updatedAt newsroomFeedKey"
)
# The nodes that name a language need the deploy that adds SemanticNode.language; the other readers of a node do not select it.
SEMANTIC_NODE_LANGUAGE_FIELDS = f"{SEMANTIC_NODE_FIELDS} language"
KNOWLEDGE_ARTIFACT_FIELDS = (
    "id corpusId artifactKind artifactId snapshotId displayName createdAt importRunId"
)

LIST_DEFINITIONS: dict[str, dict[str, str]] = {
    "KnowledgeCorpus": {"field": "listKnowledgeCorpuses", "fields": KNOWLEDGE_CORPUS_FIELDS},
    "KnowledgeImportRun": {"field": "listKnowledgeImportRuns", "fields": KNOWLEDGE_IMPORT_RUN_FIELDS},
    "KnowledgeRawPayload": {"field": "listKnowledgeRawPayloads", "fields": KNOWLEDGE_RAW_PAYLOAD_FIELDS},
    "Reference": {"field": "listReferences", "fields": REFERENCE_FIELDS},
    "ReferenceAttachment": {"field": "listReferenceAttachments", "fields": REFERENCE_ATTACHMENT_FIELDS},
    "Assignment": {"field": "listAssignments", "fields": ASSIGNMENT_FIELDS},
    "AssignmentEvent": {"field": "listAssignmentEvents", "fields": ASSIGNMENT_EVENT_FIELDS},
    "CategorySet": {"field": "listCategorySets", "fields": CATEGORY_SET_FIELDS},
    "Category": {"field": "listCategories", "fields": CATEGORY_FIELDS},
    "CategoryKeyword": {"field": "listCategoryKeywords", "fields": CATEGORY_KEYWORD_FIELDS},
    "SteeringProposal": {"field": "listSteeringProposals", "fields": PROPOSAL_FIELDS},
    "SteeringDecision": {"field": "listSteeringDecisions", "fields": DECISION_FIELDS},
    "LexicalSteeringRule": {"field": "listLexicalSteeringRules", "fields": LEXICAL_STEERING_RULE_FIELDS},
    "SemanticRelationType": {"field": "listSemanticRelationTypes", "fields": SEMANTIC_RELATION_TYPE_FIELDS},
    "SemanticRelation": {"field": "listSemanticRelations", "fields": SEMANTIC_RELATION_FIELDS},
    "Message": {"field": "listMessages", "fields": MESSAGE_FIELDS},
    "MessageThread": {"field": "listMessageThreads", "fields": MESSAGE_THREAD_FIELDS},
    "ProcedureDefinition": {"field": "listProcedureDefinitions", "fields": PROCEDURE_DEFINITION_FIELDS},
    "ProcedureVersion": {"field": "listProcedureVersions", "fields": PROCEDURE_VERSION_FIELDS},
    "ProcedureRun": {"field": "listProcedureRuns", "fields": PROCEDURE_RUN_FIELDS},
    "Automation": {"field": "listAutomations", "fields": AUTOMATION_FIELDS},
    "ReviewRequest": {"field": "listReviewRequests", "fields": REVIEW_REQUEST_FIELDS},
    "ReviewReadMark": {"field": "listReviewReadMarks", "fields": REVIEW_READ_MARK_FIELDS},
    "LocalizationRequest": {"field": "listLocalizationRequests", "fields": LOCALIZATION_REQUEST_FIELDS},
    "EntityLabel": {"field": "listEntityLabels", "fields": ENTITY_LABEL_FIELDS},
    "ConceptMatchKey": {"field": "listConceptMatchKeys", "fields": CONCEPT_MATCH_KEY_FIELDS},
    "StoryVariation": {"field": "listStoryVariations", "fields": STORY_VARIATION_FIELDS},
    "AnnouncementSpend": {"field": "listAnnouncementSpends", "fields": ANNOUNCEMENT_SPEND_FIELDS},
    "AnnouncementDecision": {"field": "listAnnouncementDecisions", "fields": ANNOUNCEMENT_DECISION_FIELDS},
    "Delivery": {"field": "listDeliveries", "fields": DELIVERY_FIELDS},
    "ReviewRecipientRule": {"field": "listReviewRecipientRules", "fields": REVIEW_RECIPIENT_RULE_FIELDS},
    "EditorialCheckSettings": {"field": "listEditorialCheckSettings", "fields": EDITORIAL_CHECK_SETTINGS_FIELDS},
    "UserRoleAssignment": {"field": "listUserRoleAssignments", "fields": USER_ROLE_ASSIGNMENT_FIELDS},
    "UserProfile": {"field": "listUserProfiles", "fields": USER_PROFILE_PUBLIC_FIELDS},
    "ModelAttachment": {"field": "listModelAttachments", "fields": MODEL_ATTACHMENT_FIELDS},
    "NewsroomSection": {"field": "listNewsroomSections", "fields": NEWSROOM_SECTION_FIELDS},
    "Edition": {"field": "listEditions", "fields": EDITION_FIELDS},
    "PublishedEdition": {"field": "listPublishedEditions", "fields": PUBLISHED_EDITION_FIELDS},
    "EditionItem": {"field": "listEditionItems", "fields": EDITION_ITEM_FIELDS},
    "EditionSlot": {"field": "listEditionSlots", "fields": EDITION_SLOT_FIELDS},
    "PublishedEditionItem": {"field": "listPublishedEditionItems", "fields": PUBLISHED_EDITION_ITEM_FIELDS},
    "Item": {"field": "listItems", "fields": ITEM_FIELDS},
    "PublishedItem": {"field": "listPublishedItems", "fields": PUBLISHED_ITEM_FIELDS},
    "PublishedItemSummary": {"field": "listPublishedItems", "fields": PUBLISHED_ITEM_SUMMARY_FIELDS},
    "MediaAsset": {"field": "listMediaAssets", "fields": MEDIA_ASSET_FIELDS},
    "PublishedMediaAsset": {"field": "listPublishedMediaAssets", "fields": PUBLISHED_MEDIA_ASSET_FIELDS},
    "PublicIdClaim": {"field": "listPublicIdClaims", "fields": PUBLIC_ID_CLAIM_FIELDS},
    "ItemTag": {"field": "listItemTags", "fields": ITEM_TAG_FIELDS},
    "Tag": {"field": "listTags", "fields": TAG_FIELDS},
    "SemanticNode": {"field": "listSemanticNodes", "fields": SEMANTIC_NODE_FIELDS},
    "KnowledgeArtifact": {"field": "listKnowledgeArtifacts", "fields": KNOWLEDGE_ARTIFACT_FIELDS},
}

#: Models read by key that have no ``list<Model>`` field of their own (they are listed through an index): a stored editorial check, which the hard floor of the
#: announce agent and the newsletter assembler reads for one Story version (``announcements.eligibility._doubts``).
GET_ONLY_DEFINITIONS: dict[str, str] = {
    "EditorialCheckRun": "id tenantId itemId lineageId versionNumber section contentHash packVersion violations reviews findings lanes checkedAt",
}

GET_DEFINITIONS: dict[str, dict[str, str]] = {
    **{model: {"field": f"get{model}", "fields": LIST_DEFINITIONS[model]["fields"]} for model in LIST_DEFINITIONS},
    **{model: {"field": f"get{model}", "fields": fields} for model, fields in GET_ONLY_DEFINITIONS.items()},
}

UPDATE_NEWSROOM_SUMMARY_MUTATION = """
mutation UpdateNewsroomSummary($delta: AWSJSON!, $actorLabel: String, $reason: String) {
  updateNewsroomSummary(delta: $delta, actorLabel: $actorLabel, reason: $reason) {
    generatedAt
    staleAt
    source
    counts
    facets
    assignmentStatusCounts
    assignmentTypeCounts
    referenceStatusCounts
    messageKindCounts
    messageDomainCounts
  }
}
"""

MODEL_ATTACHMENT_UPLOAD_FIELDS = """
  ok
  uploadId
  attachmentId
  ownerKind
  ownerId
  role
  sortKey
  method
  uploadUrl
  storagePath
  mediaType
  byteSize
  sha256
  expiresAt
  requiredHeaders
"""

CREATE_MODEL_ATTACHMENT_UPLOAD_MUTATION = f"""
mutation CreateModelAttachmentUpload(
  $ownerKind: String!
  $ownerId: ID!
  $ownerLineageId: ID
  $ownerVersionNumber: Int
  $ownerVersionKey: String
  $role: String!
  $sortKey: String
  $filename: String!
  $mediaType: String!
  $byteSize: Int!
  $sha256: String
  $importRunId: ID
  $status: String
) {{
  createModelAttachmentUpload(
    ownerKind: $ownerKind
    ownerId: $ownerId
    ownerLineageId: $ownerLineageId
    ownerVersionNumber: $ownerVersionNumber
    ownerVersionKey: $ownerVersionKey
    role: $role
    sortKey: $sortKey
    filename: $filename
    mediaType: $mediaType
    byteSize: $byteSize
    sha256: $sha256
    importRunId: $importRunId
    status: $status
  ) {{
    {MODEL_ATTACHMENT_UPLOAD_FIELDS}
  }}
}}
"""

LIST_EDITIONS_QUERY = """
query ListPublishedEditionsByStatusAndEditionDate($status: String!, $limit: Int, $nextToken: String) {
  listPublishedEditionsByStatusAndEditionDate(status: $status, limit: $limit, nextToken: $nextToken) {
    items { id slug title editionDate publishedAt description }
    nextToken
  }
}
"""

LIST_ARTICLES_QUERY = """
query ListPublishedItemsByTypeStatusAndPublishedAt($typeStatus: String!, $limit: Int, $nextToken: String) {
  listPublishedItemsByTypeStatusAndPublishedAt(typeStatus: $typeStatus, limit: $limit, nextToken: $nextToken) {
    items { id slug shortSlug headline title publishedAt }
    nextToken
  }
}
"""

LIST_MESSAGES_SAFE_QUERY = """
query ListMessagesSafe($limit: Int, $nextToken: String) {
  listMessages(limit: $limit, nextToken: $nextToken) {
    items {
      id
      createdAt
      updatedAt
      messageKind
      messageDomain
    }
    nextToken
  }
}
"""

LIST_MESSAGES_STATUS_PAGE_QUERY = """
query ListMessagesStatusPage($limit: Int, $nextToken: String) {
  listMessages(limit: $limit, nextToken: $nextToken) {
    items {
      id
      status
    }
    nextToken
  }
}
"""

GET_MESSAGE_STATUS_QUERY = """
query GetMessageStatus($id: ID!) {
  getMessage(id: $id) {
    id
    status
    updatedAt
  }
}
"""

SCHEMA_TYPE_FIELDS_QUERY = """
query PapyrusSchemaCheck($type: String!) {
  __type(name: $type) {
    name
    fields { name }
  }
}
"""

# The optional `provenance` and `operationId` arguments (backends from 2026-12-08, #2273) are declared only when sent: a site
# backend older than that has no StoryActorProvenanceInput type, and a document that merely declares it fails validation there.
COMPLETE_MODEL_ATTACHMENT_UPLOAD_OPTIONAL = {"provenance": "StoryActorProvenanceInput", "operationId": "String"}
COMPLETE_MODEL_ATTACHMENT_UPLOAD_TEMPLATE = """
mutation CompleteModelAttachmentUpload(
{declarations}  $uploadId: String!
  $ownerKind: String!
  $ownerId: ID!
  $ownerLineageId: ID
  $ownerVersionNumber: Int
  $ownerVersionKey: String
  $role: String!
  $sortKey: String
  $filename: String!
  $mediaType: String!
  $byteSize: Int!
  $sha256: String
  $importRunId: ID
  $status: String
) {{
  completeModelAttachmentUpload(
{arguments}    uploadId: $uploadId
    ownerKind: $ownerKind
    ownerId: $ownerId
    ownerLineageId: $ownerLineageId
    ownerVersionNumber: $ownerVersionNumber
    ownerVersionKey: $ownerVersionKey
    role: $role
    sortKey: $sortKey
    filename: $filename
    mediaType: $mediaType
    byteSize: $byteSize
    sha256: $sha256
    importRunId: $importRunId
    status: $status
  ) {{
    id ownerKind ownerId role sortKey storagePath filename mediaType byteSize sha256 importRunId createdAt updatedAt status
  }}
}}
"""


def complete_model_attachment_upload_mutation(sent: Any) -> str:
    """The completeModelAttachmentUpload document declaring only the optional arguments in `sent`."""
    names = [name for name in COMPLETE_MODEL_ATTACHMENT_UPLOAD_OPTIONAL if name in sent]
    return COMPLETE_MODEL_ATTACHMENT_UPLOAD_TEMPLATE.format(
        declarations="".join(f"  ${name}: {COMPLETE_MODEL_ATTACHMENT_UPLOAD_OPTIONAL[name]}\n" for name in names),
        arguments="".join(f"    {name}: ${name}\n" for name in names))


COMPLETE_MODEL_ATTACHMENT_UPLOAD_MUTATION = complete_model_attachment_upload_mutation(COMPLETE_MODEL_ATTACHMENT_UPLOAD_OPTIONAL)

ABORT_MODEL_ATTACHMENT_UPLOAD_MUTATION = """
mutation AbortModelAttachmentUpload(
  $uploadId: String!
  $ownerKind: String!
  $ownerId: ID!
  $role: String!
  $sortKey: String
  $filename: String!
  $mediaType: String!
  $byteSize: Int!
  $sha256: String
) {
  abortModelAttachmentUpload(
    uploadId: $uploadId
    ownerKind: $ownerKind
    ownerId: $ownerId
    role: $role
    sortKey: $sortKey
    filename: $filename
    mediaType: $mediaType
    byteSize: $byteSize
    sha256: $sha256
  ) {
    ok
    uploadId
    attachmentId
    storagePath
    status
  }
}
"""

DOWNLOAD_SLOT_FIELDS = "ok attachmentId method downloadUrl storagePath mediaType byteSize expiresAt requiredHeaders"
CREATE_MODEL_ATTACHMENT_DOWNLOAD_MUTATION = """
mutation CreateModelAttachmentDownload($attachmentId: ID!) {
  createModelAttachmentDownload(attachmentId: $attachmentId) {
    ok
    attachmentId
    method
    downloadUrl
    storagePath
    mediaType
    byteSize
    expiresAt
    requiredHeaders
  }
}
"""

PUBLISHED_STORY_LIST_FIELDS = (
    "id tenantId sourceItemId itemLineageId type status slug section sectionStatus title headline deck publishedAt"
)

STORY_SECTION_LINK_FIELDS = "id tenantId lineageId versionState stage status type section sectionStatus"
#: A version with its schedule (docs/scheduled-publishing.md). Kept out of ITEM_FIELDS: a site that has not had the deploy that adds the fields would refuse every Item read.
SCHEDULE_ROW_FIELDS = (
    "id tenantId lineageId versionNumber versionState status stage type slug title headline updatedAt "
    "scheduledPublishAt scheduledBy scheduledAt scheduleState scheduleName"
)
HEAD_INDEX_ROW_FIELDS = "id tenantId lineageId versionNumber versionState versionCreatedAt stage type updatedAt"
ITEM_DECK_ROW_FIELDS = "id tenantId lineageId versionNumber versionState type updatedAt deck metadata"
ITEM_LANGUAGE_ROW_FIELDS = "id tenantId lineageId versionNumber versionState type updatedAt language languageGroupId"

LIST_STORY_ROW_FIELDS = ("id tenantId lineageId versionNumber versionState type stage status section slug title headline deck language languageGroupId sourceLineageId "
                         "starRating starRevision starRatedBy updatedAt publishedAt")
LIST_REFERENCE_ROW_FIELDS = ("id tenantId lineageId versionNumber versionState corpusId title sourceUri medium curationStatus curationSectionId starRating starRatedBy "
                             "feedArrivalAt createdAt predictedAcceptProbability predictionDecidedAt sourcePublishedAt captureState cardSummary updatedAt "
                             "curationStatusUpdatedBy curationStatusUpdatedAt curationActorKind curationDelegation")

INDEX_DEFINITIONS: dict[str, dict[str, str]] = {
    # A signed-in person's identity by their token's subject, to read their own profile's display name (signed_in_person.py). Global, never tenant-scoped.
    "userIdentitiesByCognitoSub": {"field": "userIdentityByCognitoSub", "partitionKey": "cognitoSub", "fields": "id userProfileId cognitoSub status"},
    "itemsByStage": {"field": "listItemsByStageAndUpdatedAt", "partitionKey": "stage", "fields": STORY_SECTION_LINK_FIELDS},
    # One row per story: only the head row of a lineage carries headStageKey (docs/plans/story-head-stage-index.md). Tenant-prefixed (tenancy.py).
    "itemsByHeadStage": {"field": "listItemsByHeadStageAndUpdatedAt", "partitionKey": "headStageKey", "fields": STORY_SECTION_LINK_FIELDS},
    # The published head rows with what the rating agent judges, whether a person rated them and whether stars were suggested (src/papyrus_content/rating_agent.py). Same partition as itemsByHeadStage.
    "itemsByHeadStageForRating": {"field": "listItemsByHeadStageAndUpdatedAt", "partitionKey": "headStageKey",
                                  "fields": "id tenantId lineageId versionState stage status type section title headline deck bodyMarkus sourceLineageId languageGroupId starRating starRatedBy starSuggestion updatedAt"},
    # The published head rows with only what the roundup assembler judges from the row (its lineage, language group, rating and update time), not the Story's body or words: a row with its
    # body is up to ~20 KB, which cut each page of 50 to as few as 19 rows and made a week's read 12 requests. Same partition as itemsByHeadStage.
    "itemsByHeadStageForRoundup": {"field": "listItemsByHeadStageAndUpdatedAt", "partitionKey": "headStageKey",
                                   "fields": "id tenantId lineageId versionState stage type languageGroupId starRating updatedAt"},
    # The published head rows with who rated each and when, for the quality decision to learn from a site's person ratings (src/papyrus_content/story_quality_cyclotron.py). Same partition as itemsByHeadStage.
    "itemsByHeadStageForQuality": {"field": "listItemsByHeadStageAndUpdatedAt", "partitionKey": "headStageKey",
                                   "fields": "id tenantId lineageId versionState stage status type section title headline deck bodyMarkus sourceLineageId languageGroupId starRating starRatedBy starRatedAt updatedAt"},
    # The rows of one old stage partition with what `stories backfill-head-index` needs to pick each lineage's head (the WithKey form once the site has it).
    "itemHeadFieldsByStage": {"field": "listItemsByStageAndUpdatedAt", "partitionKey": "stage", "fields": HEAD_INDEX_ROW_FIELDS},
    "itemHeadFieldsWithKeyByStage": {"field": "listItemsByStageAndUpdatedAt", "partitionKey": "stage", "fields": f"{HEAD_INDEX_ROW_FIELDS} headStageKey"},
    # A Story's language group: every version of the primary and of each localization, one language with sortEq (item_language.py). Tenant-prefixed.
    # Today (docs/design/always-on-agents-architecture.md section 7.1): the runs of one status inside a time range.
    "procedureRunsByStatus": {"field": "listProcedureRunsByStatusAndRequestedAt", "partitionKey": "runStatus", "sortKey": "requestedAt", "fields": PROCEDURE_RUN_TODAY_FIELDS},
    # The runs that wait for the budget cycle (PPY-9376f8, spend_stop.py): the same status index, with the wake each one keeps to run again.
    "procedureRunsWaiting": {"field": "listProcedureRunsByStatusAndRequestedAt", "partitionKey": "runStatus", "sortKey": "requestedAt",
                             "fields": "id tenantId procedureKey runStatus automationId requestedAt wakeKey waitingFor dueAt wake"},
    # The runs still `started`, with the wake each began from (PPY-e9f21f, run_sweep.py): the runner closes the ones past their time.
    "procedureRunsStarted": {"field": "listProcedureRunsByStatusAndRequestedAt", "partitionKey": "runStatus", "sortKey": "requestedAt",
                             "fields": "id tenantId procedureKey runStatus outcome automationId requestedAt startedAt wakeKey"},
    # The runs that need a person: failed or outcome unknown, not acknowledged (sparse; run_attention.py). Sorted by when they needed attention.
    "procedureRunsByAttention": {"field": "listProcedureRunsByAttentionKeyAndDueAt", "partitionKey": "attentionKey", "sortKey": "dueAt", "fields": PROCEDURE_RUN_ATTENTION_FIELDS},
    # One procedure's runs, newest last, and the definitions of one procedure key (the priming export reads a monitor's runs this way).
    # One agent's runs by its automation id (PPY-577310): the run history of a schedule, event or manual agent, newest first.
    "procedureRunsByAutomation": {"field": "listProcedureRunsByAutomationAndRequestedAt", "partitionKey": "automationId", "sortKey": "requestedAt",
                                  "fields": f"{PROCEDURE_RUN_FIELDS} {PROCEDURE_RUN_COST_FIELDS} tenantId"},
    # One agent's runs with the wake each kept (PPY-e6f31e, agent_poke_in.py): what a resume catches up and what wake now sends again. Same automation index.
    "procedureRunWakesByAutomation": {"field": "listProcedureRunsByAutomationAndRequestedAt", "partitionKey": "automationId", "sortKey": "requestedAt",
                                      "fields": "id tenantId automationId runStatus outcome outcomeReason requestedAt wakeKey wake"},
    "procedureRunsByProcedure": {"field": "listProcedureRunsByProcedureAndRequestedAt", "partitionKey": "procedureId", "sortKey": "requestedAt", "fields": PROCEDURE_RUN_FIELDS},
    "jobRunsByKind": {"field": "listProcedureRunsByProcedureAndRequestedAt", "partitionKey": "procedureId", "partitionType": "ID", "sortKey": "requestedAt",
                      "fields": f"{PROCEDURE_RUN_FIELDS} tenantId outcome outcomeReason wakeKey costUsd"},
    "procedureDefinitionsByKey": {"field": "listProcedureDefinitionsByKeyAndUpdatedAt", "partitionKey": "procedureKey", "sortKey": "updatedAt", "fields": PROCEDURE_DEFINITION_FIELDS},
    "itemsByLanguageGroup": {"field": "listItemsByLanguageGroupAndLanguage", "partitionKey": "languageGroupId", "sortKey": "language", "fields": ITEM_FIELDS},
    # The rows of one version-state partition with what `stories backfill-languages` needs (every Item row has a version state).
    "itemLanguageFieldsByVersionState": {"field": "listItemsByVersionStateAndUpdatedAt", "partitionKey": "versionState", "fields": ITEM_LANGUAGE_ROW_FIELDS},
    # The rows of one version-state partition with what `stories backfill-decks` needs: the stored deck and the front matter it derives from.
    "itemDeckFieldsByVersionState": {"field": "listItemsByVersionStateAndUpdatedAt", "partitionKey": "versionState", "fields": ITEM_DECK_ROW_FIELDS},
    # Every current Story row, newest change first, with the text `stories search` reads (src/papyrus_content/command_runner.py): a key-condition query on the existing version-state index, never a table scan.
    "itemSearchFieldsByVersionState": {"field": "listItemsByVersionStateAndUpdatedAt", "partitionKey": "versionState", "sortKey": "updatedAt",
                                       "fields": "id tenantId lineageId versionNumber versionState type stage status section slug title headline deck bodyMarkus metadata updatedAt publishedAt starRating starRevision language sourceLineageId"},
    "itemsBySectionStatus": {"field": "listItemsBySectionStatusAndPublishedAt", "partitionKey": "sectionStatus", "fields": STORY_SECTION_LINK_FIELDS},
    "messageThreadsByAnchor": {"field": "listMessageThreadsByAnchorAndUpdatedAt", "partitionKey": "primaryAnchorKey", "fields": MESSAGE_THREAD_FIELDS},
    "publishedItemsBySectionStatus": {"field": "listPublishedItemsBySectionStatusAndPublishedAt", "partitionKey": "sectionStatus", "fields": PUBLISHED_STORY_LIST_FIELDS},
    "messageThreadsByKindAndUpdatedAt": {"field": "listMessageThreadsByKindAndUpdatedAt", "partitionKey": "threadKind", "fields": MESSAGE_THREAD_FIELDS},
    "messagesByThreadAndSequence": {
        "field": "listMessagesByThreadAndSequence",
        "partitionKey": "threadId",
        "partitionType": "ID",
        "fields": MESSAGE_FIELDS,
    },
    "knowledgeCorporaByRoleAndName": {"field": "listKnowledgeCorporaByRoleAndName", "partitionKey": "role", "fields": KNOWLEDGE_CORPUS_FIELDS},
    # The names of concepts (src/papyrus_content/entity_labels): every name of one concept, the concepts with one name in one language, the labels that need work.
    "entityLabelsByEntity": {"field": "listEntityLabelsByEntityAndSortKey", "partitionKey": "entityKey", "fields": ENTITY_LABEL_FIELDS},
    "entityLabelsByName": {"field": "listEntityLabelsByNameKey", "partitionKey": "nameKey", "fields": ENTITY_LABEL_FIELDS},
    "entityLabelsByWork": {"field": "listEntityLabelsByWorkKeyAndUpdatedAt", "partitionKey": "workKey", "fields": ENTITY_LABEL_FIELDS},
    # The filings of Concept names for the fuzzy duplicate rules (src/papyrus_content/concept_match_keys.py): the Concepts filed under one key, the filings of one Concept.
    "conceptMatchKeysByKey": {"field": "listConceptMatchKeysByMatchKey", "partitionKey": "matchKey", "fields": CONCEPT_MATCH_KEY_FIELDS},
    "conceptMatchKeysByEntity": {"field": "listConceptMatchKeysByEntityId", "partitionKey": "entityId", "partitionType": "ID", "fields": CONCEPT_MATCH_KEY_FIELDS},
    "semanticNodesByLineage": {"field": "listSemanticNodesByLineageAndVersion", "partitionKey": "lineageId", "partitionType": "ID", "fields": SEMANTIC_NODE_LANGUAGE_FIELDS},
    # Every current concept row (the partition `current` of the version-state index): what `knowledge concepts search` reads names from, with no table list.
    "semanticNodesByVersionState": {"field": "listSemanticNodesByVersionStateAndUpdatedAt", "partitionKey": "versionState", "fields": SEMANTIC_NODE_LANGUAGE_FIELDS},
    "semanticNodesByNodeKey": {"field": "listSemanticNodesByNodeKeyAndVersion", "partitionKey": "nodeKey", "fields": SEMANTIC_NODE_FIELDS},
    "localizationRequestsByState": {"field": "listLocalizationRequestsByStateAndRequestedAt", "partitionKey": "state", "fields": LOCALIZATION_REQUEST_FIELDS},
    "itemBySlug": {"field": "itemBySlug", "partitionKey": "slug", "fields": ITEM_FIELDS},
    "itemByTenantSlug": {"field": "itemByTenantSlug", "partitionKey": "tenantSlug", "fields": ITEM_FIELDS},
    "itemsByLineageAndVersion": {
        "field": "listItemsByLineageAndVersion",
        "partitionKey": "lineageId",
        "partitionType": "ID",
        "fields": ITEM_FIELDS,
    },
    "itemVersionsLightByLineage": {   # a Story's versions without their text (PPY-1d205c: the stage, status and when it last changed)
        "field": "listItemsByLineageAndVersion",
        "partitionKey": "lineageId",
        "partitionType": "ID",
        "fields": "id lineageId versionNumber versionState stage status title headline starRating versionCreatedAt updatedAt",
    },
    "itemScheduleByLineage": {
        "field": "listItemsByLineageAndVersion",
        "partitionKey": "lineageId",
        "partitionType": "ID",
        "fields": SCHEDULE_ROW_FIELDS,
    },
    "assignmentsByItemLineageAndCreatedAt": {
        "field": "listAssignmentsByItemLineageAndCreatedAt",
        "partitionKey": "itemLineageId",
        "partitionType": "ID",
        "fields": ASSIGNMENT_FIELDS,
    },
    "mediaAssetsByItemAndSortKey": {
        "field": "listMediaAssetsByItemAndSortKey",
        "partitionKey": "itemId",
        "fields": MEDIA_ASSET_FIELDS,
    },
    "publishedMediaAssetsByItemAndSortKey": {
        "field": "listPublishedMediaAssetsByItemAndSortKey",
        "partitionKey": "publishedItemId",
        "fields": PUBLISHED_MEDIA_ASSET_FIELDS,
    },
    "assignmentsByQueueStatusAndPriority": {
        "field": "listAssignmentsByQueueStatusAndPriority",
        "partitionKey": "queueStatusKey",
        "fields": ASSIGNMENT_FIELDS,
    },
    "assignmentsByTypeStatusAndCreatedAt": {
        "field": "listAssignmentsByTypeStatusAndCreatedAt",
        "partitionKey": "assignmentTypeKey",
        "fields": ASSIGNMENT_FIELDS,
    },
    "assignmentsBySectionQueueStatusAndPriority": {
        "field": "listAssignmentsBySectionQueueStatusAndPriority",
        "partitionKey": "sectionQueueStatusKey",
        "fields": ASSIGNMENT_FIELDS,
    },
    "assignmentEventsByAssignmentAndCreatedAt": {
        "field": "listAssignmentEventsByAssignmentAndCreatedAt",
        "partitionKey": "assignmentId",
        "fields": ASSIGNMENT_EVENT_FIELDS,
        "partitionType": "ID",
    },
    "newsroomSectionsByEnabledStatus": {   # the sections of one state ("enabled" or "disabled"): a small partition, read without scanning the table
        "field": "listNewsroomSectionsByEnabledStatusAndSortOrder",
        "partitionKey": "enabledStatus",
        "fields": NEWSROOM_SECTION_FIELDS,
    },
    "referencesByLineageAndVersion": {
        "field": "listReferencesByLineageAndVersion",
        "partitionKey": "lineageId",
        "partitionType": "ID",
        "fields": REFERENCE_FIELDS,
    },
    "referencesByFeedStateAndPrediction": {
        "field": "listReferencesByFeedStateAndPrediction",
        "partitionKey": "feedStateKey",
        "fields": REFERENCE_FIELDS,
    },
    "referencesByFeedStateAndArrival": {
        "field": "listReferencesByFeedStateAndArrival",
        "partitionKey": "feedStateKey",
        "fields": REFERENCE_FIELDS,
    },
    "referencesByCorpusAndExternalItem": {
        "field": "listReferencesByCorpusAndExternalItem",
        "partitionKey": "corpusId",
        "partitionType": "ID",
        "sortKey": "externalItemId",
        "fields": REFERENCE_FIELDS,
    },
    "referencesByMediumFeedAndArrival": {
        "field": "listReferencesByMediumFeedAndArrival",
        "partitionKey": "mediumFeedKey",
        "fields": REFERENCE_FIELDS,
    },
    "referencesByTopicScopeAndSourceDate": {
        "field": "listReferencesByTopicScopeAndSourcePublishedAt",
        "partitionKey": "topicScopeKey",
        "sortKey": "sourcePublishedAt",
        "fields": TOPIC_SCOPE_FIELDS,
    },
    "referencesByTopicScopeAndTopicDate": {
        "field": "listReferencesByTopicScopeAndTopicDate",
        "partitionKey": "topicScopeKey",
        "sortKey": "topicDate",
        "fields": TOPIC_DATE_FIELDS,
    },
    "referencesByContentNeededAndArrival": {
        "field": "listReferencesByContentNeededAndArrival",
        "partitionKey": "contentNeededKey",
        "fields": REFERENCE_FIELDS,
    },
    "referencesByCurationStatusKey": {
        "field": "listReferencesByCurationStatusKeyAndUpdatedAt",
        "partitionKey": "curationStatusKey",
        "fields": REFERENCE_FIELDS,
    },
    "publishedItemsByTypeStatus": {
        "field": "listPublishedItemsByTypeStatusAndPublishedAt",
        "partitionKey": "typeStatus",
        "fields": "id itemLineageId slug title type status metadata",
    },
    "semanticRelationsByObjectState": {
        "field": "listSemanticRelationsByObjectState",
        "partitionKey": "objectStateKey",
        "sortKey": "predicate",
        "fields": SEMANTIC_RELATION_FIELDS,
    },
    "storyVariationsByStoryAndNumber": {
        "field": "listStoryVariationsByStoryAndNumber",
        "partitionKey": "storyLineageId",
        "partitionType": "ID",
        "fields": STORY_VARIATION_FIELDS,
    },
    # The Announcement and Delivery records (docs/announcement-records.md). Every read of them is one of these indexes.
    "announcementDecisionsByDedupeKey": {
        "field": "listAnnouncementDecisionsByDedupeKeyAndCreatedAt",
        "partitionKey": "dedupeKey",
        "sortKey": "createdAt",
        "fields": ANNOUNCEMENT_DECISION_FIELDS,
    },
    "announcementDecisionsByState": {
        "field": "listAnnouncementDecisionsByStateAndReleaseAt",
        "partitionKey": "state",
        "sortKey": "releaseAt",
        "fields": ANNOUNCEMENT_DECISION_FIELDS,
    },
    "deliveriesByAnnouncement": {
        "field": "listDeliveriesByAnnouncementAndCreatedAt",
        "partitionKey": "announcementId",
        "sortKey": "createdAt",
        "fields": DELIVERY_FIELDS,
    },
    "deliveriesByAccount": {
        "field": "listDeliveriesByAccountKeyAndCreatedAt",
        "partitionKey": "accountKey",
        "sortKey": "createdAt",
        "fields": DELIVERY_FIELDS,
    },
    # The review requests in one state (review_requests.review_state_key), most recently changed last: open ones for the Notification Center, answered ones for steering (PPY-9b8e59).
    "reviewRequestsByState": {
        "field": "listReviewRequestsByReviewStateKeyAndUpdatedAt",
        "partitionKey": "reviewStateKey",
        "sortKey": "updatedAt",
        "fields": REVIEW_REQUEST_FIELDS,
    },
    "deliveriesByDue": {
        "field": "listDeliveriesByDueKeyAndDueAt",
        "partitionKey": "dueKey",
        "sortKey": "dueAt",
        "fields": DELIVERY_FIELDS,
    },
    "deliveriesByExample": {
        "field": "listDeliveriesByExampleKeyAndExampleAt",
        "partitionKey": "exampleKey",
        "sortKey": "exampleAt",
        "fields": DELIVERY_FIELDS,
    },
    "itemsByParent": {
        "field": "listItemsByParentAndOrder",
        "partitionKey": "parentLineageId",
        "partitionType": "ID",
        "fields": ITEM_FIELDS,
    },
    "semanticRelationsByNewsroomFeedAndCreatedAt": {
        "field": "listSemanticRelationsByNewsroomFeedAndCreatedAt",
        "partitionKey": "newsroomFeedKey",
        "fields": SEMANTIC_RELATION_FIELDS,
    },
    "semanticRelationsBySubjectState": {
        "field": "listSemanticRelationsBySubjectState",
        "partitionKey": "subjectStateKey",
        "fields": SEMANTIC_RELATION_FIELDS,
    },
    "knowledgeImportRunsByCorpusKindAndImportedAt": {
        "field": "listKnowledgeImportRunsByCorpusKindAndImportedAt",
        "partitionKey": "corpusImportKindKey",
        "fields": KNOWLEDGE_IMPORT_RUN_FIELDS,
    },
    "knowledgeImportRunsByKindAndImportedAt": {
        "field": "listKnowledgeImportRunsByKindAndImportedAt",
        "partitionKey": "importKind",
        "fields": KNOWLEDGE_IMPORT_RUN_FIELDS,
    },
    "knowledgeArtifactsByImportRunAndKind": {
        "field": "listKnowledgeArtifactsByImportRunAndKind",
        "partitionKey": "importRunId",
        "fields": KNOWLEDGE_ARTIFACT_FIELDS,
        "partitionType": "ID",
    },
    "editionItemsByEditionAndSortKey": {
        "field": "listEditionItemsByEditionAndSortKey",
        "partitionKey": "editionId",
        "fields": EDITION_ITEM_FIELDS,
        "partitionType": "ID",
    },
    "publishedEditionItemsByEditionAndSortKey": {
        "field": "listPublishedEditionItemsByEditionAndSortKey",
        "partitionKey": "publishedEditionId",
        "fields": PUBLISHED_EDITION_ITEM_FIELDS,
        "partitionType": "ID",
    },
    "mediaAssetsByItemAndSortKey": {
        "field": "listMediaAssetsByItemAndSortKey",
        "partitionKey": "itemId",
        "fields": MEDIA_ASSET_FIELDS,
        "partitionType": "ID",
    },
    "publishedMediaAssetsByItemAndSortKey": {
        "field": "listPublishedMediaAssetsByItemAndSortKey",
        "partitionKey": "publishedItemId",
        "fields": PUBLISHED_MEDIA_ASSET_FIELDS,
        "partitionType": "ID",
    },
    "semanticNodesByImportRunAndNodeKey": {
        "field": "listSemanticNodesByImportRunAndNodeKey",
        "partitionKey": "importRunId",
        "fields": SEMANTIC_NODE_FIELDS,
        "partitionType": "ID",
    },
    "semanticRelationsByImportRunAndImportedAt": {
        "field": "listSemanticRelationsByImportRunAndImportedAt",
        "partitionKey": "importRunId",
        "fields": SEMANTIC_RELATION_FIELDS,
        "partitionType": "ID",
    },
    "procedureVersionsByProcedure": {
        "field": "listProcedureVersionsByProcedureAndVersion",
        "partitionKey": "procedureId",
        "fields": PROCEDURE_VERSION_FIELDS,
        "partitionType": "ID",
    },
    "modelAttachmentsByOwnerRoleAndSortKey": {
        "field": "listModelAttachmentsByOwnerRoleAndSortKey",
        "partitionKey": "ownerId",
        "fields": MODEL_ATTACHMENT_FIELDS,
        "partitionType": "ID",
    },
    "knowledgeRawPayloadsByOwner": {
        "field": "listKnowledgeRawPayloadsByOwnerAndKind",
        "partitionKey": "ownerId",
        "fields": KNOWLEDGE_RAW_PAYLOAD_FIELDS,
        "partitionType": "ID",
    },
    "referenceAttachmentsByReferenceVersionAndSortKey": {
        "field": "listReferenceAttachmentsByReferenceVersionAndSortKey",
        "partitionKey": "referenceVersionKey",
        "fields": REFERENCE_ATTACHMENT_FIELDS,
    },
    "referenceAttachmentsByReferenceLineageAndSortKey": {
        "field": "listReferenceAttachmentsByReferenceLineageAndSortKey",
        "partitionKey": "referenceLineageId",
        "fields": REFERENCE_ATTACHMENT_FIELDS,
        "partitionType": "ID",
    },
}


# The indexes `stories list` and `references list` page newest first (src/papyrus_content/story_reference_list.py), each with only the fields a list row shows. They are kept
# apart from INDEX_DEFINITIONS so that no query field has two definitions there.
LIST_INDEX_DEFINITIONS: dict[str, dict[str, str]] = {
    "itemsByVersionStateForList": {"field": "listItemsByVersionStateAndUpdatedAt", "partitionKey": "versionState", "sortKey": "updatedAt", "fields": LIST_STORY_ROW_FIELDS},
    "itemsByStageForList": {"field": "listItemsByStageAndUpdatedAt", "partitionKey": "stage", "sortKey": "updatedAt", "fields": LIST_STORY_ROW_FIELDS},
    "itemsByTypeStatusForList": {"field": "listItemsByTypeStatusAndPublishedAt", "partitionKey": "typeStatus", "sortKey": "publishedAt", "fields": LIST_STORY_ROW_FIELDS},
    "referencesByNewsroomFeedForList": {"field": "listReferencesByNewsroomFeedAndCreatedAt", "partitionKey": "newsroomFeedKey", "sortKey": "createdAt", "fields": LIST_REFERENCE_ROW_FIELDS},
    "referencesByCurationStatusKeyForList": {"field": "listReferencesByCurationStatusKeyAndUpdatedAt", "partitionKey": "curationStatusKey", "sortKey": "curationStatusUpdatedAt",
                                            "fields": LIST_REFERENCE_ROW_FIELDS},
    "referencesByFeedStateAndPredictionForList": {"field": "listReferencesByFeedStateAndPrediction", "partitionKey": "feedStateKey", "sortKey": "predictionSortKey",
                                                  "fields": LIST_REFERENCE_ROW_FIELDS},
}


def _index_query(field: str, partition_key: str, fields: str, partition_type: str = "String", sort_key: str | None = None) -> str:
    operation = field[0].upper() + field[1:]
    # `sort_key` narrows the partition to the rows whose sort field equals one value (a key condition, not a filter: only those rows are read).
    sort_variable = ", $sortEq: ModelStringKeyConditionInput" if sort_key else ""
    sort_argument = f", {sort_key}: $sortEq" if sort_key else ""
    return f"""
query {operation}(${partition_key}: {partition_type}!{sort_variable}, $limit: Int, $nextToken: String) {{
  {field}({partition_key}: ${partition_key}{sort_argument}, limit: $limit, nextToken: $nextToken) {{
    items {{ {fields} }}
    nextToken
  }}
}}
"""


def _newest_first_query(field: str, partition_key: str, fields: str, partition_type: str = "String", sort_key: str | None = None) -> str:
    operation = field[0].upper() + field[1:]
    # `sort_key` bounds the partition by its sort field (a key condition: only the rows asked for are read), so a later page starts where the last one ended.
    sort_variable = ", $sortBound: ModelStringKeyConditionInput" if sort_key else ""
    sort_argument = f", {sort_key}: $sortBound" if sort_key else ""
    return f"""
query {operation}NewestFirst(${partition_key}: {partition_type}!{sort_variable}, $limit: Int, $nextToken: String) {{
  {field}({partition_key}: ${partition_key}{sort_argument}, sortDirection: DESC, limit: $limit, nextToken: $nextToken) {{
    items {{ {fields} }}
    nextToken
  }}
}}
"""


def _list_query(field: str, fields: str) -> str:
    operation = field[0].upper() + field[1:]
    return f"""
query {operation}($limit: Int, $nextToken: String) {{
  {field}(limit: $limit, nextToken: $nextToken) {{
    items {{ {fields} }}
    nextToken
  }}
}}
"""


def _get_query(field: str, fields: str) -> str:
    operation = field[0].upper() + field[1:]
    return f"""
query {operation}($id: ID!) {{
  {field}(id: $id) {{ {fields} }}
}}
"""


# AppSync bills per request, so reads for many keys ride in one request as aliased fields (the same size as components/news-desk-taxonomy-client.ts).
ALIAS_BATCH_SIZE = 25


def _aliased_get_query(field: str, fields: str, count: int) -> str:
    variables = ", ".join(f"$k{index}: ID!" for index in range(count))
    selections = "\n  ".join(f"r{index}: {field}(id: $k{index}) {{ {fields} }}" for index in range(count))
    return f"query BatchGet{field.removeprefix('get')}({variables}) {{\n  {selections}\n}}"


#: What a list says about a procedure's last run. The stored body and the cost are read with one procedure's history, never for a list.
NEWEST_RUN_FIELDS = "id tenantId runStatus outcome outcomeReason requestedAt startedAt finishedAt requestedBy"


DOWNLOAD_SLOTS_AT_ONCE = 8


def _aliased_index_query(field: str, partition_key: str, partition_type: str, fields: str, count: int, limit: int, *, newest_first: bool = False) -> str:
    variables = ", ".join(f"$k{index}: {partition_type}!" for index in range(count))
    selections = "\n  ".join(
        f"r{index}: {field}({partition_key}: $k{index}{', sortDirection: DESC' if newest_first else ''}, limit: {int(limit)}) {{ items {{ {fields} }} nextToken }}" for index in range(count))
    return f"query BatchIndex{field[0].upper() + field[1:]}({variables}) {{\n  {selections}\n}}"


def _model_mutations(model_name: str) -> dict[str, str]:
    return {
        "create": f"""
mutation Create{model_name}($input: Create{model_name}Input!) {{
  create{model_name}(input: $input) {{ id }}
}}
""",
        "update": f"""
mutation Update{model_name}($input: Update{model_name}Input!) {{
  update{model_name}(input: $input) {{ id }}
}}
""",
        "delete": f"""
mutation Delete{model_name}($input: Delete{model_name}Input!) {{
  delete{model_name}(input: $input) {{ id }}
}}
""",
    }


MUTATIONS = {model: _model_mutations(model) for model in LIST_DEFINITIONS}


# Reference, Item and NewsroomSection fields newer than some deployed sites (Stories got the same three star fields a Reference has; a section got coreConcepts). One router serves sites on different versions, so a site whose
# schema does not have these yet is read without them instead of failing every Reference read.
TOPIC_SCOPE_KEY_FIELD = "topicScopeKey"
TOPIC_DATE_FIELD = "topicDate"
PUBLIC_REFERENCE_FIELDS = ("publicFeedKey", "publicOrderKey", "cardImage", "cardSummary", "cardSiteName", "cardPageTitle")   # the public-blocks attributes (docs/plans/public-blocks-from-indexes.md)
NEWER_REFERENCE_FIELDS = ("curationNeighbours", "starRating", "starRatedAt", "starRatedBy", "starFeedKey", "captureState", "coreConcepts", "medium", "evidenceLevel", "playlistUrl", "mediumFeedKey", "captureReason", "contentNeededKey", "thumbnailPath", TOPIC_SCOPE_KEY_FIELD, TOPIC_DATE_FIELD, *PUBLIC_REFERENCE_FIELDS)
_UNDEFINED_NEWER_FIELD = re.compile(r"FieldUndefined: Field '(?:" + "|".join(NEWER_REFERENCE_FIELDS) + r")' in type")
_NEWER_FIELD_SELECTION = re.compile(r"(?<![$\w])(?:" + "|".join(NEWER_REFERENCE_FIELDS) + r")\b\s*")
# The medium fields are derived from the address and rebuilt by `papyrus references backfill-medium` (a vote's neighbourhood, `curationNeighbours`, is as new), so a write that names them to a site whose data API does
# not have them yet is sent again without them (one router serves sites on different versions) instead of failing the Reference write.
MEDIUM_REFERENCE_FIELDS = ("curationNeighbours", "medium", "evidenceLevel", "playlistUrl", "mediumFeedKey", "captureReason", "contentNeededKey", "thumbnailPath", TOPIC_SCOPE_KEY_FIELD, TOPIC_DATE_FIELD, *PUBLIC_REFERENCE_FIELDS)
_UNDEFINED_MEDIUM_INPUT = re.compile(r"field name '(?:" + "|".join(MEDIUM_REFERENCE_FIELDS) + r")'")


# The head stage key (docs/plans/story-head-stage-index.md) is newer than some deployed sites, and one CLI install serves them all: a site whose Item
# type has no headStageKey is written without it. Checked once per endpoint per process (graphql_type_field_names), and a write the schema refuses
# anyway is sent again without it (a validation error means it never ran).
_UNDEFINED_HEAD_STAGE_KEY_INPUT = re.compile(r"field name '" + HEAD_STAGE_KEY_FIELD + r"'")
_HEAD_STAGE_KEY_SUPPORT: dict[str, bool] = {}
_SCHEDULE_FIELDS_SUPPORT: dict[str, bool] = {}
_CONDITION_FAILED = re.compile(r"conditional request failed|ConditionalCheckFailed", re.IGNORECASE)
_HEAD_STAGE_KEY_NOTICE_SHOWN: set[str] = set()


def _without_head_stage_key(variables: dict[str, Any] | None) -> dict[str, Any] | None:
    if not variables or not isinstance(variables.get("input"), dict) or HEAD_STAGE_KEY_FIELD not in variables["input"]:
        return variables
    return {**variables, "input": {key: value for key, value in variables["input"].items() if key != HEAD_STAGE_KEY_FIELD}}


def _without_medium_fields(variables: dict[str, Any] | None) -> dict[str, Any] | None:
    if not variables or not isinstance(variables.get("input"), dict):
        return variables
    return {**variables, "input": {key: value for key, value in variables["input"].items() if key not in MEDIUM_REFERENCE_FIELDS}}


#: A read (a ``query``) changes nothing, so it is sent again, with a growing pause, when the failure is the network's or the data store's and not the request's:
#: a reset connection, a timeout, a throttled or briefly unavailable service, or an answer whose only errors are the store's own transient ones (AppSync
#: reports a DynamoDB client timeout inside a 200 answer). A rejected request (validation, credentials, authorization) is never repeated. A mutation is
#: never repeated by this rule: it may already have run.
READ_ATTEMPTS = 5
READ_BACKOFF_SECONDS = 0.5   # the pause before the second attempt; it doubles each time (to a ceiling of 8 seconds) and is spread by random jitter
TRANSIENT_STATUS_CODES = (408, 429, 500, 502, 503, 504)
#: ``DynamoDB:ApiCallTimeoutException`` is AppSync's own 10-second limit on one DynamoDB call ("Client execution did not complete before the specified
#: timeout configuration: 10000 millis"). A scan page of a large table takes longer than that now and then, and the same page answers in under a second
#: when asked again, so it is a transient failure of a read, not a refusal (PPY-aede4b).
STORE_TIMEOUT_ERROR_TYPE = "DynamoDB:ApiCallTimeoutException"
TRANSIENT_ERROR_TYPES = ("DynamoDB:SdkClientException", "DynamoDB:ProvisionedThroughputExceededException", "DynamoDB:ThrottlingException",
                         "DynamoDB:InternalServerError", STORE_TIMEOUT_ERROR_TYPE)
#: The smallest page ``list_row_owners`` shrinks to when a page keeps timing out after every attempt.
MIN_OWNER_PAGE_SIZE = 25
STORE_TIMEOUT_TEXT = "Client execution did not complete before the specified timeout"


SMALLEST_LIST_PAGE = 50
DATA_SOURCE_TIMEOUT_TEXT = "did not complete before the specified timeout"


def _is_data_source_timeout(error: Exception) -> bool:
    """Whether AppSync answered that its data store ran out of time on the request (a page too large to read in its limit), not that the request was wrong."""
    return DATA_SOURCE_TIMEOUT_TEXT in str(error)


def _only_transient_errors(errors: list[Any]) -> bool:
    """Whether every error of an answer is one of the data store's transient kinds (so the same read may succeed a moment later)."""
    return bool(errors) and all(isinstance(entry, dict) and entry.get("errorType") in TRANSIENT_ERROR_TYPES for entry in errors)


class PapyrusGraphQLAuthoringClient:
    def __init__(
        self,
        endpoint: str | None = None,
        header_factory: Callable[[bytes], dict[str, str]] | None = None,
        tenant_id: str | None = None,
        site_tenant: bool = True,
    ) -> None:
        self.endpoint = endpoint or graphql_endpoint()
        # An explicit tenant wins, then PAPYRUS_TENANT_ID, then (signed-in CLI) the tenant the site itself publishes.
        # `site_tenant=False` is for a command that must read every row, such as `content adopt-tenant-data`.
        self.tenant_id = validate_tenant_id(tenant_id) if tenant_id else (
            tenant_id_from_environment() or (site_tenant_id(self.endpoint) if site_tenant else None))
        self.header_factory = header_factory
        self.timeout_seconds = graphql_timeout_seconds()
        self._parsed_endpoint = urllib.parse.urlparse(self.endpoint)
        if self._parsed_endpoint.scheme != "https":
            raise ValueError(f"Unsupported GraphQL endpoint scheme: {self.endpoint}")
        self._endpoint_path = self._parsed_endpoint.path or "/"
        if self._parsed_endpoint.query:
            self._endpoint_path = f"{self._endpoint_path}?{self._parsed_endpoint.query}"
        self._local = threading.local()   # each thread keeps its own connection, so reads may run side by side (``list_cadence.read_ahead``)
        self._connection = None
        self._schema_lacks_newer_reference_fields = False
        self._schema_lacks_medium_fields = False

    def _request_headers(self, payload: bytes) -> dict[str, str]:
        if self.header_factory is not None:
            return self.header_factory(payload)
        return graphql_request_headers(endpoint=self.endpoint, body=payload)

    def graphql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._schema_lacks_newer_reference_fields:
            query = _NEWER_FIELD_SELECTION.sub("", query)
        if getattr(self, "_schema_lacks_medium_fields", False):
            variables = _without_medium_fields(variables)
        try:
            return self._send_graphql(query, variables)
        except GraphQLRequestError as error:
            if _UNDEFINED_HEAD_STAGE_KEY_INPUT.search(str(error)) and _without_head_stage_key(variables) is not variables:
                self._note_no_head_stage_key()   # the request never ran (a validation error), so sending it again cannot repeat a write
                return self.graphql(query, _without_head_stage_key(variables))
            if not getattr(self, "_schema_lacks_medium_fields", False) and _UNDEFINED_MEDIUM_INPUT.search(str(error)):
                self._schema_lacks_medium_fields = True   # the request never ran (a validation error), so sending it again cannot repeat a write
                return self.graphql(query, variables)
            # A validation error means the request never ran, so sending it again cannot repeat a write.
            if self._schema_lacks_newer_reference_fields or not _UNDEFINED_NEWER_FIELD.search(str(error)):
                raise
        self._schema_lacks_newer_reference_fields = True
        return self._send_graphql(_NEWER_FIELD_SELECTION.sub("", query), variables)

    def _send_graphql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
        headers = self._request_headers(payload)
        aliases = len(re.findall(r"^\s*r\d+:", query, re.MULTILINE)) if query.lstrip().startswith(("query BatchGet", "query BatchIndex")) else 0
        body: dict[str, Any] | None = None
        last_error: Exception | None = None
        from .user_auth_mode import user_auth_requested
        # An uncertain user-authenticated mutation must not be submitted again.
        is_read = query.lstrip().startswith("query")
        attempts = READ_ATTEMPTS if is_read else (1 if user_auth_requested() else 2)
        for attempt in range(attempts):
            try:
                request_meter.record_request(query, aliases=aliases)
                connection = self._connection or self._open_connection()
                connection.request("POST", self._endpoint_path, body=payload, headers=headers)
                response = connection.getresponse()
                response_body = response.read().decode("utf-8", errors="replace")
                if response.status >= 400:
                    message = f"GraphQL request failed: {response.status} {response.reason}: {response_body}"
                    if hold_refusal_text(response_body):
                        message = hold_refusal_text(response_body)
                    elif response.status in CREDENTIAL_REJECTION_STATUS_CODES:
                        message = f"{message}\n{credential_recovery_guidance()}"
                    raise GraphQLRequestError(message, status_code=response.status)
                body = json.loads(response_body)
                if is_read and attempt < attempts - 1 and _only_transient_errors(body.get("errors") or []):
                    last_error = GraphQLRequestError("GraphQL request failed: " + "; ".join(str(entry.get("message") or entry) for entry in body["errors"]))
                    body = None
                    self._pause_before_retry(attempt)
                    continue
                break
            except (TimeoutError, OSError, http.client.HTTPException, json.JSONDecodeError, RuntimeError) as error:
                last_error = error
                self._reset_connection()
                if attempt == attempts - 1:
                    if isinstance(error, GraphQLRequestError):
                        raise
                    if isinstance(error, TimeoutError):
                        raise GraphQLTimeoutError(f"GraphQL request failed: {error}") from error
                    raise GraphQLRequestError(f"GraphQL request failed: {error}") from error
                if is_read:
                    if isinstance(error, GraphQLRequestError) and error.status_code not in TRANSIENT_STATUS_CODES:
                        raise   # the request itself was refused: sending it again cannot change the answer
                    self._pause_before_retry(attempt)
                continue
        if body is None:
            raise GraphQLRequestError(f"GraphQL request failed: {last_error}")

        errors = body.get("errors") or []
        if errors:
            messages = "; ".join(str(entry.get("message") or entry) for entry in errors)
            raise GraphQLRequestError(hold_refusal_text(messages) or f"GraphQL request failed: {messages}")
        data = body.get("data")
        if not isinstance(data, dict):
            raise GraphQLRequestError("GraphQL response did not include data.")
        return data

    def _pause_before_retry(self, attempt: int) -> None:
        """The wait before attempt ``attempt + 2`` of a read: exponential, with jitter so many workers do not come back together."""
        time.sleep(min(READ_BACKOFF_SECONDS * 2 ** attempt, 8.0) * (0.5 + random.random()))

    @contextlib.contextmanager
    def long_call(self, seconds: float):
        """Wait up to ``seconds`` (never less than the client's own timeout) for the answers inside the block, e.g. a page-building mutation."""
        previous = self.timeout_seconds
        self.timeout_seconds = max(previous, seconds)
        self._reset_connection()
        try:
            yield
        finally:
            self.timeout_seconds = previous
            self._reset_connection()

    @property
    def _connection(self) -> http.client.HTTPSConnection | None:
        return getattr(self._local, "connection", None)

    @_connection.setter
    def _connection(self, connection: http.client.HTTPSConnection | None) -> None:
        self._local.connection = connection

    def _open_connection(self) -> http.client.HTTPSConnection:
        connection = http.client.HTTPSConnection(
            self._parsed_endpoint.hostname,
            self._parsed_endpoint.port or 443,
            timeout=self.timeout_seconds,
        )
        self._connection = connection
        return connection

    def _reset_connection(self) -> None:
        connection = self._connection
        self._connection = None
        if connection is None:
            return
        try:
            connection.close()
        except Exception:
            pass

    def inspect_reachability(self) -> dict[str, Any]:
        return self.graphql(LIST_EDITIONS_QUERY, {"status": "published", "limit": 1})

    def list_published_articles(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        next_token = None
        while True:
            result = self.graphql(
                LIST_ARTICLES_QUERY,
                {
                    "typeStatus": tenant_scoped_value(self.tenant_id, "article#published"),
                    "limit": 100,
                    "nextToken": next_token,
                },
            )
            connection = result.get("listPublishedItemsByTypeStatusAndPublishedAt") or {}
            items.extend(entry for entry in connection.get("items") or [] if entry)
            next_token = connection.get("nextToken")
            if not next_token:
                break
        return items

    def list_messages_safe(
        self,
        *,
        limit: int = 100,
        next_token: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        result = self.graphql(
            LIST_MESSAGES_SAFE_QUERY,
            {"limit": limit, "nextToken": next_token},
        )
        connection = result.get("listMessages") or {}
        return [entry for entry in connection.get("items") or [] if entry], connection.get("nextToken")

    def get_message_status(self, message_id: str) -> dict[str, Any] | None:
        result = self.graphql(GET_MESSAGE_STATUS_QUERY, {"id": message_id})
        return result.get("getMessage")

    def list_messages_status_page(
        self,
        *,
        limit: int = 100,
        next_token: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        result = self.graphql(
            LIST_MESSAGES_STATUS_PAGE_QUERY,
            {"limit": limit, "nextToken": next_token},
        )
        connection = result.get("listMessages") or {}
        return [entry for entry in connection.get("items") or [] if entry], connection.get("nextToken")

    def graphql_type_field_names(self, type_name: str) -> list[str]:
        result = self.graphql(SCHEMA_TYPE_FIELDS_QUERY, {"type": type_name})
        graphql_type = result.get("__type")
        if not graphql_type:
            raise ValueError(f"GraphQL type '{type_name}' was not found.")
        fields = graphql_type.get("fields") or []
        return sorted(str(field.get("name")) for field in fields if field.get("name"))

    def has_head_stage_key(self) -> bool:
        """Whether this site's Item type has ``headStageKey`` (the deploy that adds the head stage index). Asked once per endpoint per process; a
        site that cannot be asked is assumed to have it, and a write it refuses is sent again without the field."""
        if self.endpoint not in _HEAD_STAGE_KEY_SUPPORT:
            try:
                _HEAD_STAGE_KEY_SUPPORT[self.endpoint] = HEAD_STAGE_KEY_FIELD in self.graphql_type_field_names("Item")
            except Exception:   # noqa: BLE001 - a site that cannot answer (introspection off, a stand-in transport) is assumed to have it
                _HEAD_STAGE_KEY_SUPPORT[self.endpoint] = True
            if not _HEAD_STAGE_KEY_SUPPORT[self.endpoint]:
                self._note_no_head_stage_key()
        return _HEAD_STAGE_KEY_SUPPORT[self.endpoint]

    def _note_no_head_stage_key(self) -> None:
        _HEAD_STAGE_KEY_SUPPORT[self.endpoint] = False
        if self.endpoint in _HEAD_STAGE_KEY_NOTICE_SHOWN:
            return
        _HEAD_STAGE_KEY_NOTICE_SHOWN.add(self.endpoint)
        host = self._parsed_endpoint.netloc or self.endpoint
        print(f"papyrus: the data API at {host} has no {HEAD_STAGE_KEY_FIELD} yet (the deploy that adds the head stage index); stories are written "
              "without it. After that deploy, `papyrus stories backfill-head-index --apply` fills it in.", file=sys.stderr)

    def iter_record_pages(self, model_name: str, *, page_size: int = 100, fields: str | None = None) -> Iterator[list[dict[str, Any]]]:
        """The rows of the model one page at a time, read only as far as the caller asks: a reader that needs a few rows stops after the first pages and never pays for the whole
        table. A page the store could not read in its time limit is read again in smaller pages from the same place."""
        request_meter.note_unbounded_list(model_name)
        definition = LIST_DEFINITIONS[model_name]
        query = _list_query(definition["field"], fields or definition["fields"])
        next_token = None
        while True:
            try:
                with request_meter.model(model_name):
                    result = self.graphql(query, {"limit": page_size, "nextToken": next_token})
            except GraphQLRequestError as error:
                if page_size <= SMALLEST_LIST_PAGE or not _is_data_source_timeout(error):
                    raise
                page_size = max(SMALLEST_LIST_PAGE, page_size // 2)   # the store could not read that many rows in its time limit: read fewer from the same place
                continue
            connection = result.get(definition["field"]) or {}
            items = [entry for entry in connection.get("items") or [] if entry]
            yield self._rows_with_bare_ids(model_name, rows_for_tenant(model_name, self.tenant_id, items))
            next_token = connection.get("nextToken")
            if not next_token:
                return

    def list_records(self, model_name: str, *, page_size: int = 100, fields: str | None = None) -> list[dict[str, Any]]:
        """EVERY row of the model (the columns in ``fields`` when given, else the model's whole selection): a whole-table read that costs one request per ``page_size`` rows (100). Outside a named sweep (`request_meter.sweep`)
        it is logged and counted as an unbounded list; read through an index (`list_by_index`, `index_many`) instead."""
        return [row for page in self.iter_record_pages(model_name, page_size=page_size, fields=fields) for row in page]

    def list_tenant_rows(self, model_name: str, fields: str, *, page_size: int = 100) -> list[dict[str, Any]]:
        """Every row of ``model_name`` that belongs to this client's site. A tenanted client reads its tenant's rows through the model's ``tenantId``
        index: one Query, followed page by page, never a whole-table read (what export, deletion and usage read, PPY-1ce06f). The index holds only
        rows that carry a ``tenantId``, so the list is complete once the tenantId backfill (PPY-8f9462) has stamped every row. An untenanted site
        (no tenant id: Shipped, Pilobol.us) has no such index to read, because its rows carry no ``tenantId`` and the sparse index never holds them;
        it reads the model through ``_list_untenanted_rows`` instead."""
        if model_name not in TENANT_LISTING_QUERIES:
            raise TenantError(f"{model_name} has no tenantId index (see docs/tenant-key-inventory.md for how its rows are listed by tenant).")
        if not self.tenant_id:
            return self._list_untenanted_rows(model_name, fields, page_size=page_size)
        field = TENANT_LISTING_QUERIES[model_name]
        query = _index_query(field, TENANT_FIELD, fields)
        items: list[dict[str, Any]] = []
        next_token = None
        while True:
            with request_meter.model(model_name):
                result = self.graphql(query, {TENANT_FIELD: self.tenant_id, "limit": page_size, "nextToken": next_token})
            connection = result.get(field) or {}
            items.extend(entry for entry in connection.get("items") or [] if entry)
            next_token = connection.get("nextToken")
            if not next_token:
                return self._rows_with_bare_ids(model_name, items)

    def _list_untenanted_rows(self, model_name: str, fields: str, *, page_size: int) -> list[dict[str, Any]]:
        """The rows of ``model_name`` that carry no ``tenantId``: an untenanted site's own rows. No index holds them (the ``tenantId`` index is sparse),
        so this is a bounded, named sweep (``untenanted-site-rows``, one request per ``page_size`` rows) of the model's table, which for the models
        in ``TENANT_LISTING_QUERIES`` that a site lists this way (Automation: a handful of rows per site) is small. Rows that carry a ``tenantId``
        belong to a tenant and are dropped, so an untenanted read never sees a tenanted row. A model with no list query has no way to be read
        untenanted, so it raises like a model with no tenantId index."""
        if model_name not in LIST_DEFINITIONS:
            raise TenantError(f"{model_name} has no list query, so an untenanted site cannot list its rows.")
        definition = LIST_DEFINITIONS[model_name]
        query = _list_query(definition["field"], f"{fields} {TENANT_FIELD}")
        rows: list[dict[str, Any]] = []
        next_token = None
        with request_meter.sweep(UNTENANTED_SWEEP_NAME):
            while True:
                with request_meter.model(model_name):
                    result = self.graphql(query, {"limit": page_size, "nextToken": next_token})
                connection = result.get(definition["field"]) or {}
                rows.extend(entry for entry in connection.get("items") or [] if entry and not entry.get(TENANT_FIELD))
                next_token = connection.get("nextToken")
                if not next_token:
                    return rows

    def list_row_owners(self, model_name: str, *, page_size: int = SUMMARY_PAGE_SIZE, extra_fields: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        """``id`` and ``tenantId`` of EVERY row of ``model_name``, whatever its tenant, plus ``extra_fields`` (the backfill reads ``updatedAt`` and
        its composite key partners, to send them back unchanged): the whole-table read the tenantId backfill makes once (``tenant_field_backfill``),
        so call it inside a named sweep. Only those few fields travel, so a page is small even for a large table.

        No index can find a row that has no ``tenantId`` (the ``ByTenant`` index is sparse), so this is a scan; what keeps it whole is that a page which
        times out in the store is sent again from the same ``nextToken`` (``graphql`` retries a read), and, if it still times out, with a smaller page."""
        request_meter.note_unbounded_list(model_name)
        field = LIST_DEFINITIONS[model_name]["field"]
        query = _list_query(field, " ".join(dict.fromkeys(("id", TENANT_FIELD, *extra_fields))))
        owners: list[dict[str, Any]] = []
        next_token = None
        while True:
            try:
                with request_meter.model(model_name):
                    result = self.graphql(query, {"limit": page_size, "nextToken": next_token})
            except GraphQLRequestError as error:
                # The page timed out in the store on every attempt: ask for half as many rows from the SAME token, so no row is skipped and none read twice.
                if STORE_TIMEOUT_TEXT not in str(error) or page_size <= MIN_OWNER_PAGE_SIZE:
                    raise
                page_size = max(MIN_OWNER_PAGE_SIZE, page_size // 2)
                continue
            connection = result.get(field) or {}
            owners.extend(entry for entry in connection.get("items") or [] if entry)
            next_token = connection.get("nextToken")
            if not next_token:
                return owners

    def _rows_with_bare_ids(self, model_name: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [tenant_row_with_bare_record_id(model_name, self.tenant_id, row) for row in rows]

    def _stored_record_id(self, model_name: str, record_id: str) -> str:
        return tenant_scoped_record_id(model_name, self.tenant_id, record_id)

    def list_published_item_summaries(self) -> list[dict[str, Any]]:
        """The listing fields of every published row (no body): what every projection reads. Pages of 1,000 rows (a summary is a few KB, well inside
        a DynamoDB page of 1 MB), so a site of a few hundred Stories costs one request (PPY-3acc8d)."""
        rows = self.list_records("PublishedItemSummary", page_size=SUMMARY_PAGE_SIZE)
        return rows_for_tenant("PublishedItem", self.tenant_id, rows)

    def get_record(self, model_name: str, record_id: str) -> dict[str, Any] | None:
        definition = GET_DEFINITIONS[model_name]
        query = _get_query(definition["field"], definition["fields"])
        with request_meter.model(model_name):
            result = self.graphql(query, {"id": self._stored_record_id(model_name, record_id)})
        row = result.get(definition["field"])
        if not row_belongs_to_tenant(model_name, self.tenant_id, row):
            return None
        return tenant_row_with_bare_record_id(model_name, self.tenant_id, row)

    def get_record_with_fields(self, model_name: str, record_id: str, extra_fields: str) -> dict[str, Any] | None:
        """`get_record` with more fields than the model's fixed list (for fields a backend may not have yet)."""
        definition = GET_DEFINITIONS[model_name]
        query = _get_query(definition["field"], f"{definition['fields']} {extra_fields}")
        result = self.graphql(query, {"id": self._stored_record_id(model_name, record_id)})
        row = result.get(definition["field"])
        if not row_belongs_to_tenant(model_name, self.tenant_id, row):
            return None
        return tenant_row_with_bare_record_id(model_name, self.tenant_id, row)

    def recent_procedure_runs(self, procedure_key: str, limit: int = 25) -> list[dict[str, Any]]:
        """The newest ProcedureRuns of a procedure (one page, newest first), with their usage and cost when the backend has them."""
        from .cloud_procedures import get_cloud_procedure_definition_by_key

        definition = get_cloud_procedure_definition_by_key(self, procedure_key)
        if not definition:
            return []
        field = "listProcedureRunsByProcedureAndRequestedAt"
        for fields in (f"{PROCEDURE_RUN_FIELDS} {PROCEDURE_RUN_COST_FIELDS}", PROCEDURE_RUN_FIELDS):
            query = (f"query RecentProcedureRuns($procedureId: ID!, $limit: Int) {{ {field}(procedureId: $procedureId, "
                     f"sortDirection: DESC, limit: $limit) {{ items {{ {fields} }} }} }}")
            try:
                result = self.graphql(query, {"procedureId": definition["id"], "limit": limit})
            except Exception:
                if fields == PROCEDURE_RUN_FIELDS:
                    raise
                continue
            return [entry for entry in (result.get(field) or {}).get("items") or [] if entry]
        return []

    def agent_procedure_runs(self, automation_id: str, limit: int) -> list[dict[str, Any]]:
        """One agent's newest runs, read from the run index by automation id. An agent id is a slug each tenant chooses, so on a shared
        stack the partition can hold other tenants' runs; only this tenant's are kept, and reading stops once `limit` are found. A dedicated
        stack's partition is its own site's, so its runs are kept whether or not they carry the site's tenant (``row_belongs_to_tenant``)."""
        runs: list[dict[str, Any]] = []
        for run in self.iterate_newest_first("procedureRunsByAutomation", automation_id, page_size=max(limit, 10)):
            if not row_belongs_to_tenant("ProcedureRun", self.tenant_id, run):
                continue
            runs.append(run)
            if len(runs) >= limit:
                break
        return runs

    def newest_procedure_runs(self, automation_ids: list[str]) -> dict[str, dict[str, Any]]:
        """The newest run of each of many agents, 25 agents to one request and one row for each: what a list of procedures shows (PPY-52a02a). On a shared stack an agent's
        partition can hold other tenants' runs, so an agent whose newest row is not this tenant's is read on its own."""
        definition = INDEX_DEFINITIONS["procedureRunsByAutomation"]
        newest: dict[str, dict[str, Any]] = {}
        unique = [automation_id for automation_id in dict.fromkeys(automation_ids) if automation_id]
        for offset in range(0, len(unique), ALIAS_BATCH_SIZE):
            chunk = unique[offset:offset + ALIAS_BATCH_SIZE]
            query = _aliased_index_query(definition["field"], definition["partitionKey"], "String", NEWEST_RUN_FIELDS, len(chunk), 1, newest_first=True)
            result = self.graphql(query, {f"k{index}": value for index, value in enumerate(chunk)})
            for index, automation_id in enumerate(chunk):
                row = next((entry for entry in (result.get(f"r{index}") or {}).get("items") or [] if entry), None)
                if row is None:
                    continue
                if not row_belongs_to_tenant("ProcedureRun", self.tenant_id, row):
                    row = next(iter(self.agent_procedure_runs(automation_id, 1)), None)
                if row:
                    newest[automation_id] = row
        return newest

    def get_record_unscoped(self, model_name: str, record_id: str) -> dict[str, Any] | None:
        definition = GET_DEFINITIONS[model_name]
        query = _get_query(definition["field"], definition["fields"])
        result = self.graphql(query, {"id": record_id})
        return result.get(definition["field"])

    def update_record_unscoped(self, model_name: str, input_payload: dict[str, Any]) -> None:
        if model_name not in MUTATIONS:
            raise ValueError(f"Unsupported model for update: {model_name}")
        if model_name == "Item" and HEAD_STAGE_KEY_FIELD in input_payload and not self.has_head_stage_key():
            input_payload = {key: value for key, value in input_payload.items() if key != HEAD_STAGE_KEY_FIELD}
        self.graphql(MUTATIONS[model_name]["update"], {"input": input_payload})

    def get_records_by_id(self, model_name: str, record_ids: list[str]) -> dict[str, dict[str, Any]]:
        unique_ids = [record_id for record_id in dict.fromkeys(record_ids) if record_id]
        if not unique_ids:
            return {}
        if model_name not in LIST_DEFINITIONS:
            raise ValueError(f"Unsupported model for get_records_by_id: {model_name}")
        # Point lookups, 25 to a request: never a read of the whole table (a table of thousands of References).
        if model_name in GET_DEFINITIONS:
            return self.get_many(model_name, unique_ids)
        rows = self.list_records(model_name)   # a model with no get query: the only way left, and an unbounded list
        by_id = {row["id"]: row for row in rows if row.get("id")}
        return {record_id: by_id[record_id] for record_id in unique_ids if record_id in by_id}

    def get_many(self, model_name: str, record_ids: list[str], extra_fields: str = "") -> dict[str, dict[str, Any]]:
        """`get_record` for many ids with the same result (`{id: row}`, a missing or foreign-tenant row left out), 25 ids to one request.
        ``extra_fields`` are further fields of the model to select with each row, as ``get_record_with_fields`` selects them for one."""
        definition = GET_DEFINITIONS[model_name]
        if extra_fields:
            definition = {**definition, "fields": f"{definition['fields']} {extra_fields}"}
        unique_ids = [record_id for record_id in dict.fromkeys(record_ids) if record_id]
        resolved: dict[str, dict[str, Any]] = {}
        for offset in range(0, len(unique_ids), ALIAS_BATCH_SIZE):
            chunk = unique_ids[offset:offset + ALIAS_BATCH_SIZE]
            query = _aliased_get_query(definition["field"], definition["fields"], len(chunk))
            with request_meter.model(model_name):
                result = self.graphql(query, {f"k{index}": self._stored_record_id(model_name, record_id) for index, record_id in enumerate(chunk)})
            for index, record_id in enumerate(chunk):
                row = result.get(f"r{index}")
                if row and row_belongs_to_tenant(model_name, self.tenant_id, row):
                    resolved[record_id] = tenant_row_with_bare_record_id(model_name, self.tenant_id, row)
        return resolved

    def index_many(self, index_name: str, key_values: list[str], *, limit: int = 100, fields: str | None = None, first_page_only: bool = False) -> dict[str, list[dict[str, Any]]]:
        """`list_by_index` for many partition keys with the same rows for each (`{key: rows}`), 25 keys to one request. A key with more
        than one page is finished on its own, so each key's list is complete unless ``first_page_only`` is set. ``fields`` asks for fewer fields."""
        unique_keys = [key for key in dict.fromkeys(key_values) if key]
        scoped_name = tenant_scoped_index(self.tenant_id, index_name, "")[0]   # the tenant's own index may be a different one
        definition = INDEX_DEFINITIONS[scoped_name]
        partition_type = definition.get("partitionType", "String")
        results: dict[str, list[dict[str, Any]]] = {}
        for offset in range(0, len(unique_keys), ALIAS_BATCH_SIZE):
            chunk = unique_keys[offset:offset + ALIAS_BATCH_SIZE]
            scoped = [tenant_scoped_index(self.tenant_id, index_name, key)[1] for key in chunk]
            query = _aliased_index_query(definition["field"], definition["partitionKey"], partition_type, fields or definition["fields"], len(chunk), limit)
            result = self.graphql(query, {f"k{index}": value for index, value in enumerate(scoped)})
            for index, key in enumerate(chunk):
                connection = result.get(f"r{index}") or {}
                rows = [entry for entry in connection.get("items") or [] if entry]
                token = connection.get("nextToken")
                if token and not first_page_only:
                    rows.extend(self._index_pages_after(index_name, key, token, limit=limit, fields=fields))
                results[key] = rows
        return results

    def index_first_pages(self, index_name: str, key_values: list[str], *, limit: int, fields: str | None = None) -> dict[str, list[dict[str, Any]]]:
        """A strictly bounded indexed read: at most one page per named partition."""
        return self.index_many(index_name, key_values, limit=limit, fields=fields, first_page_only=True)

    def _index_pages_after(self, index_name: str, key_value: str, next_token: str, *, limit: int, fields: str | None = None) -> list[dict[str, Any]]:
        index_name, key_value = tenant_scoped_index(self.tenant_id, index_name, key_value)
        definition = INDEX_DEFINITIONS[index_name]
        query = _index_query(definition["field"], definition["partitionKey"], fields or definition["fields"], definition.get("partitionType", "String"))
        rows: list[dict[str, Any]] = []
        while next_token:
            result = self.graphql(query, {definition["partitionKey"]: key_value, "limit": limit, "nextToken": next_token})
            connection = result.get(definition["field"]) or {}
            rows.extend(entry for entry in connection.get("items") or [] if entry)
            next_token = connection.get("nextToken")
        return rows

    def list_by_index(
        self, index_name: str, key_value: str, *, limit: int = 100, sort_eq: str | None = None, sort_condition: dict[str, Any] | None = None,
        max_items: int | None = None, fields: str | None = None
    ) -> list[dict[str, Any]]:
        """Every row of one index partition. ``fields`` names the columns to read instead of the index's whole selection, for a reader of a big partition that needs a few. ``sort_eq`` (for an index whose definition names a ``sortKey``) keeps only the rows with that sort value;
        ``sort_condition`` keeps the rows whose sort value meets one key condition (``{"le": value}``, ``{"between": [low, high]}``): a key condition, so only
        those rows are read. ``max_items`` stops the read once that many rows are in hand (the first ones in sort order, oldest first), so a bounded
        reader never pages through a whole partition."""
        index_name, key_value = tenant_scoped_index(self.tenant_id, index_name, key_value)
        definition = INDEX_DEFINITIONS[index_name]
        if sort_eq is not None and sort_condition is not None:
            raise ValueError("Name the sort value with sort_eq or sort_condition, not both.")
        condition = {"eq": sort_eq} if sort_eq is not None else sort_condition
        sort_key = definition.get("sortKey") if condition is not None else None
        if condition is not None and not sort_key:
            raise ValueError(f"Index {index_name} has no sort key to match.")
        query = _index_query(
            definition["field"],
            definition["partitionKey"],
            fields or definition["fields"],
            definition.get("partitionType", "String"),
            sort_key,
        )
        items: list[dict[str, Any]] = []
        next_token = None
        while True:
            variables = {
                definition["partitionKey"]: key_value,
                "limit": min(limit, max_items) if max_items else limit,
                "nextToken": next_token,
            }
            if sort_key:
                variables["sortEq"] = condition
            result = self.graphql(query, variables)
            connection = result.get(definition["field"]) or {}
            items.extend(entry for entry in connection.get("items") or [] if entry)
            next_token = connection.get("nextToken")
            if not next_token or (max_items and len(items) >= max_items):
                break
        return items[:max_items] if max_items else items

    def reference_null_typed_fields(self, index_name: str, key_value: str, fields: tuple[str, ...]) -> dict[str, list[str]]:
        """``{row id: [the named fields stored as the NULL type]}`` for one partition of a Reference index. A stored NULL reads back as null, exactly like an
        absent attribute, so this asks DynamoDB which rows hold one (a filter on the attribute's type: it reads the partition, like ``list_by_index``, and returns
        only those rows). One pass finds the rows with any NULL-typed field; one more pass for each field that reads null on one of them says which fields."""
        candidates = self._null_typed_rows(index_name, key_value, fields)
        found: dict[str, list[str]] = {}
        for name in sorted({name for names in candidates.values() for name in names}):
            for row_id in self._null_typed_rows(index_name, key_value, (name,)):
                found.setdefault(row_id, []).append(name)
        return found

    def _null_typed_rows(self, index_name: str, key_value: str, fields: tuple[str, ...]) -> dict[str, list[str]]:
        """The rows of one Reference index partition where any of ``fields`` is stored as the NULL type, with the fields that read null on each."""
        index_name, key_value = tenant_scoped_index(self.tenant_id, index_name, key_value)
        definition = INDEX_DEFINITIONS[index_name]
        operation = definition["field"][0].upper() + definition["field"][1:]
        query = (f"query {operation}NullTyped(${definition['partitionKey']}: {definition.get('partitionType', 'String')}!, $filter: ModelReferenceFilterInput, "
                 f"$limit: Int, $nextToken: String) {{ {definition['field']}({definition['partitionKey']}: ${definition['partitionKey']}, filter: $filter, limit: $limit, "
                 f"nextToken: $nextToken) {{ items {{ id {' '.join(fields)} }} nextToken }} }}")
        null_filter = {"or": [{name: {"attributeType": "_null"}} for name in fields]}
        found: dict[str, list[str]] = {}
        next_token = None
        while True:
            result = self.graphql(query, {definition["partitionKey"]: key_value, "filter": null_filter, "limit": 100, "nextToken": next_token})
            connection = result.get(definition["field"]) or {}
            for entry in connection.get("items") or []:
                if entry:
                    found[entry["id"]] = [name for name in fields if entry.get(name) is None]
            next_token = connection.get("nextToken")
            if not next_token:
                return found

    def iterate_newest_first(self, index_name: str, key_value: str, *, page_size: int = 50, sort_before: str | None = None):
        """Rows of an index by its sort key, newest first, one page at a time; stop reading and no further page is fetched. ``sort_before`` starts below that sort value."""
        index_name, key_value = tenant_scoped_index(self.tenant_id, index_name, key_value)
        definition = INDEX_DEFINITIONS[index_name]
        bounded = sort_before is not None
        query = _newest_first_query(
            definition["field"], definition["partitionKey"], definition["fields"], definition.get("partitionType", "String"), definition["sortKey"] if bounded else None
        )
        next_token = None
        while True:
            variables = {definition["partitionKey"]: key_value, "limit": page_size, "nextToken": next_token}
            if bounded:
                variables["sortBound"] = {"lt": sort_before}
            result = self.graphql(query, variables)
            connection = result.get(definition["field"]) or {}
            for entry in connection.get("items") or []:
                if entry:
                    yield entry
            next_token = connection.get("nextToken")
            if not next_token:
                return

    def index_page_newest_first(self, index_name: str, key_value: str, *, limit: int, next_token: str | None = None,
                                sort_at_least: str | None = None) -> tuple[list[dict[str, Any]], str | None]:
        """One page of an index partition by its sort key, newest (largest) first, and the cursor of the next page (None at the end). ``sort_at_least`` keeps
        only the rows whose sort value is at or after it, a key condition: no row before it is read."""
        definition = LIST_INDEX_DEFINITIONS[index_name]
        bounded = sort_at_least is not None
        query = _newest_first_query(
            definition["field"], definition["partitionKey"], definition["fields"], definition.get("partitionType", "String"), definition["sortKey"] if bounded else None
        )
        variables: dict[str, Any] = {definition["partitionKey"]: key_value, "limit": limit, "nextToken": next_token}
        if bounded:
            variables["sortBound"] = {"ge": sort_at_least}
        connection = self.graphql(query, variables).get(definition["field"]) or {}
        return [entry for entry in connection.get("items") or [] if entry], connection.get("nextToken")

    def list_assignments_by_queue_status_and_priority(self, queue_status_key: str) -> list[dict[str, Any]]:
        return self.list_by_index("assignmentsByQueueStatusAndPriority", queue_status_key)

    def list_assignments_by_type_status_and_created_at(self, assignment_type_key: str) -> list[dict[str, Any]]:
        return self.list_by_index("assignmentsByTypeStatusAndCreatedAt", assignment_type_key)

    def list_assignments_by_section_queue_status_and_priority(self, section_queue_status_key: str) -> list[dict[str, Any]]:
        return self.list_by_index("assignmentsBySectionQueueStatusAndPriority", section_queue_status_key)

    def list_assignment_events_by_assignment_and_created_at(self, assignment_id: str) -> list[dict[str, Any]]:
        return self.list_by_index("assignmentEventsByAssignmentAndCreatedAt", assignment_id)

    def list_semantic_relations_by_object_state(self, object_state_key: str) -> list[dict[str, Any]]:
        return self.list_by_index("semanticRelationsByObjectState", object_state_key)

    def list_semantic_relations_by_subject_state(self, subject_state_key: str) -> list[dict[str, Any]]:
        return self.list_by_index("semanticRelationsBySubjectState", subject_state_key)

    def list_knowledge_import_runs_by_corpus_kind_and_imported_at(self, corpus_import_kind_key: str) -> list[dict[str, Any]]:
        return self.list_by_index("knowledgeImportRunsByCorpusKindAndImportedAt", corpus_import_kind_key)

    def list_knowledge_import_runs_by_kind_and_imported_at(self, import_kind: str) -> list[dict[str, Any]]:
        return self.list_by_index("knowledgeImportRunsByKindAndImportedAt", import_kind)

    def list_knowledge_artifacts_by_import_run_and_kind(self, import_run_id: str) -> list[dict[str, Any]]:
        return self.list_by_index("knowledgeArtifactsByImportRunAndKind", import_run_id)

    def list_semantic_nodes_by_import_run_and_node_key(self, import_run_id: str) -> list[dict[str, Any]]:
        return self.list_by_index("semanticNodesByImportRunAndNodeKey", import_run_id)

    def list_semantic_relations_by_import_run_and_imported_at(self, import_run_id: str) -> list[dict[str, Any]]:
        return self.list_by_index("semanticRelationsByImportRunAndImportedAt", import_run_id)

    def list_reference_attachments_by_lineage(self, reference_lineage_id: str) -> list[dict[str, Any]]:
        return self.list_by_index("referenceAttachmentsByReferenceLineageAndSortKey", reference_lineage_id)

    def delete_record(self, model_name: str, record_id: str) -> None:
        if model_name not in MUTATIONS:
            raise ValueError(f"Unsupported model for delete: {model_name}")
        self._require_row_in_tenant(model_name, record_id)
        self.graphql(MUTATIONS[model_name]["delete"], {"input": {"id": self._stored_record_id(model_name, record_id)}})

    def delete_lineage_row(self, model_name: str, record_id: str, lineage_id: str) -> bool:
        """Delete one row that a lineage's own index partition listed, whether or not it carries this client's ``tenantId``. True when it deleted
        the row, False when the row is already gone.

        ``delete_record`` refuses a row it cannot read as the tenant's, and a row written before tenant stamping (or by a writer that did not stamp it)
        has no ``tenantId``: the index lists it, the tenant-checked read cannot see it, and the delete failed with "does not exist in tenant". The row
        is the lineage's all the same: its ``itemLineageId`` names the lineage whose publish is pruning it, and a lineage id belongs to one tenant. So
        this reads the row unscoped and deletes it when it is unstamped or this tenant's and names this lineage; a row of another tenant, or of
        another lineage, is refused. A row that is already gone (an index that lags a delete, or an overlapping publish of the same lineage) is the
        state the caller wanted, so it is not an error."""
        if model_name not in MUTATIONS:
            raise ValueError(f"Unsupported model for delete: {model_name}")
        stored_id = self._stored_record_id(model_name, record_id)
        row = self.get_record_unscoped(model_name, stored_id)
        if row is None:
            return False
        owner = row.get("tenantId")
        if owner and owner != self.tenant_id:
            raise TenantError(f"{model_name} {record_id} belongs to tenant {owner}, not {self.tenant_id}.")
        if row.get("itemLineageId") != lineage_id:
            raise TenantError(f"{model_name} {record_id} belongs to lineage {row.get('itemLineageId')}, not {lineage_id}.")
        self.graphql(MUTATIONS[model_name]["delete"], {"input": {"id": stored_id}})
        return True

    def safe_list_records(self, model_name: str) -> list[dict[str, Any]]:
        try:
            return self.list_records(model_name)
        except RuntimeError as error:
            message = str(error)
            if "FieldUndefined" in message or "not available" in message.lower():
                return []
            raise

    def update_newsroom_summary(
        self,
        delta: dict[str, Any],
        *,
        actor_label: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        result = self.graphql(
            UPDATE_NEWSROOM_SUMMARY_MUTATION,
            {
                "delta": json.dumps(delta),
                "actorLabel": actor_label,
                "reason": reason,
            },
        )
        return result.get("updateNewsroomSummary") or {}

    def _require_row_in_tenant(self, model_name: str, record_id: str) -> None:
        if not self.tenant_id or not (model_name in TENANT_MODELS or (model_name in TENANT_FIELD_MODELS and is_shared_stack())):
            return
        if self.get_record(model_name, record_id) is None:
            raise TenantError(f"{model_name} {record_id} does not exist in tenant {self.tenant_id}.")

    def _prepared_payload(self, model_name: str, input_payload: dict[str, Any], *, creating: bool = False) -> dict[str, Any]:
        if model_name == "Item" and HEAD_STAGE_KEY_FIELD in input_payload and not self.has_head_stage_key():
            input_payload = {key: value for key, value in input_payload.items() if key != HEAD_STAGE_KEY_FIELD}
        stamped = tenant_stamped_payload(model_name, self.tenant_id, input_payload)
        if self.tenant_id and model_name in TENANT_FIELD_MODELS:
            stamped = tenant_field_stamped_payload(model_name, self.tenant_id, stamped)
        prepared = strip_unsupported_payload_fields(model_name, add_operational_index_fields(model_name, stamped))
        # A new Reference never carries an explicit null on an index key attribute: AppSync stores it as the NULL type, which is not a missing attribute.
        return without_null_index_keys(prepared) if creating and model_name == "Reference" else prepared

    def primary_language(self) -> str:
        """The site's primary language (its editorial check settings' ``languages.primary``), read once per client. Every Item a writer creates
        without a language is written in it (``item_language``)."""
        if getattr(self, "_primary_language", None) is None:
            from .editorial_checks import GraphQLEditorialStore, settings_from
            from .editorial_languages import primary_language

            self._primary_language = primary_language(settings_from(GraphQLEditorialStore(execute=self.graphql, tenant_id=self.tenant_id)))
        return self._primary_language

    def _language_source(self, payload: dict[str, Any], current: dict[str, Any] | None) -> dict[str, Any] | None:
        """The stored row an Item write takes its language from when the payload names none: the row it replaces, else the version it follows
        (``previousVersionId``), so every version of a lineage is written in the language of the one before it (``item_language.with_item_language``).
        Read only when the payload names no language, so a writer that carries the language forward costs no read."""
        if payload.get("language") or (current or {}).get("language") or not payload.get("previousVersionId"):
            return current
        return self.get_record("Item", payload["previousVersionId"]) or current

    def create_record(self, model_name: str, input_payload: dict[str, Any]) -> None:
        if model_name not in MUTATIONS:
            raise ValueError(f"Unsupported model for create: {model_name}")
        if model_name == "Item":
            input_payload = with_item_language(input_payload, self._language_source(input_payload, None), self.primary_language())
        prepared = self._prepared_payload(model_name, input_payload, creating=True)
        self.graphql(MUTATIONS[model_name]["create"], {"input": prepared})

    def create_record_if_absent(self, model_name: str, input_payload: dict[str, Any]) -> bool:
        """Create a row only when no row has its id, in one conditional write (the create mutation fails its condition when the id exists). False when the id
        was already taken, so another writer got there first; any other failure raises."""
        if model_name not in MUTATIONS:
            raise ValueError(f"Unsupported model for create: {model_name}")
        prepared = self._prepared_payload(model_name, input_payload, creating=True)
        try:
            self.graphql(MUTATIONS[model_name]["create"], {"input": prepared})
        except Exception as error:   # noqa: BLE001 - only a failed condition is an answer; anything else is the caller's to see
            if _CONDITION_FAILED.search(str(error)):
                return False
            raise
        return True

    def upsert(self, model_name: str, input_payload: dict[str, Any]) -> str:
        prepared = self._prepared_payload(model_name, input_payload)
        current = self.get_record(model_name, prepared["id"])
        if model_name == "Item":
            input_payload = with_item_language(input_payload, self._language_source(input_payload, current), self.primary_language())
        prepared = self._prepared_payload(model_name, input_payload, creating=not current)
        mutation = MUTATIONS[model_name]["update" if current else "create"]
        self.graphql(mutation, {"input": prepared})
        return "updated" if current else "created"

    def update_record(self, model_name: str, input_payload: dict[str, Any]) -> None:
        if model_name not in MUTATIONS:
            raise ValueError(f"Unsupported model for update: {model_name}")
        self._require_row_in_tenant(model_name, input_payload["id"])
        prepared = self._prepared_payload(model_name, input_payload)
        self.graphql(MUTATIONS[model_name]["update"], {"input": prepared})

    def update_record_if(self, model_name: str, input_payload: dict[str, Any], condition: dict[str, Any]) -> bool:
        """Update a row only when ``condition`` (an Amplify ``Model<Name>ConditionInput``) holds on the stored row, in one conditional write. False when the
        condition failed, so another writer got there first; any other failure raises."""
        if model_name not in MUTATIONS:
            raise ValueError(f"Unsupported model for update: {model_name}")
        self._require_row_in_tenant(model_name, input_payload["id"])
        prepared = self._prepared_payload(model_name, input_payload)
        mutation = (f"mutation Update{model_name}If($input: Update{model_name}Input!, $condition: Model{model_name}ConditionInput) "
                    f"{{ update{model_name}(input: $input, condition: $condition) {{ id }} }}")
        try:
            self.graphql(mutation, {"input": prepared, "condition": condition})
        except Exception as error:   # noqa: BLE001 - only a failed condition is an answer; anything else is the caller's to see
            if _CONDITION_FAILED.search(str(error)):
                return False
            raise
        return True

    def list_schedule(self, state: str, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        """The versions in one schedule state whose ``scheduledPublishAt`` is within ``start``..``end`` (either may be None), read from the sparse
        ``scheduleState`` index: only scheduled versions are in it, so this never reads the table."""
        if start and end:
            condition, variables = "{between: $range}", {"range": [start, end]}
        elif start:
            condition, variables = "{ge: $at}", {"at": start}
        elif end:
            condition, variables = "{le: $at}", {"at": end}
        else:
            condition, variables = "", {}
        declared = "".join(f", ${name}: {kind}" for name, kind in (("range", "[String]"), ("at", "String")) if name in variables)
        sort = f", scheduledPublishAt: {condition}" if condition else ""
        query = (f"query Schedule($state: String!{declared}, $limit: Int, $nextToken: String) {{ listItemsByScheduleStateAndScheduledPublishAt("
                 f"scheduleState: $state{sort}, limit: $limit, nextToken: $nextToken) {{ items {{ {SCHEDULE_ROW_FIELDS} }} nextToken }} }}")
        rows: list[dict[str, Any]] = []
        next_token = None
        while True:
            result = self.graphql(query, {"state": state, **variables, "limit": 100, "nextToken": next_token})
            connection = result.get("listItemsByScheduleStateAndScheduledPublishAt") or {}
            rows.extend(entry for entry in connection.get("items") or [] if entry)
            next_token = connection.get("nextToken")
            if not next_token:
                break
        return rows_for_tenant("Item", self.tenant_id, rows)

    def has_schedule_fields(self) -> bool:
        """Whether this site's Item type has the schedule fields (the deploy that adds scheduled publishing). Asked once per endpoint per process."""
        if self.endpoint not in _SCHEDULE_FIELDS_SUPPORT:
            _SCHEDULE_FIELDS_SUPPORT[self.endpoint] = "scheduleState" in self.graphql_type_field_names("Item")
        return _SCHEDULE_FIELDS_SUPPORT[self.endpoint]

    def create_model_attachment_upload(self, attachment: dict[str, Any]) -> dict[str, Any]:
        result = self.graphql(
            CREATE_MODEL_ATTACHMENT_UPLOAD_MUTATION,
            model_attachment_upload_variables(attachment),
        )
        slot = result.get("createModelAttachmentUpload") or {}
        headers = slot.get("requiredHeaders")
        if isinstance(headers, str):
            try:
                slot["requiredHeaders"] = json.loads(headers)
            except json.JSONDecodeError:
                slot["requiredHeaders"] = {}
        return slot

    def complete_model_attachment_upload(self, upload_id: str, attachment: dict[str, Any]) -> dict[str, Any]:
        variables = {"uploadId": upload_id, **model_attachment_upload_variables(attachment),
                     **{key: attachment[key] for key in ("provenance", "operationId") if attachment.get(key)}}
        result = self.graphql(complete_model_attachment_upload_mutation(variables), variables)
        return result.get("completeModelAttachmentUpload") or {}

    def abort_model_attachment_upload(self, upload_id: str, attachment: dict[str, Any]) -> dict[str, Any]:
        """Delete the file an upload slot stored. The upload function holds the storage permission, so a caller with only its sign-in can remove a file that failed its checks."""
        variables = {"uploadId": upload_id, **{key: model_attachment_upload_variables(attachment)[key]
                                                for key in ("ownerKind", "ownerId", "role", "sortKey", "filename", "mediaType", "byteSize", "sha256")}}
        return self.graphql(ABORT_MODEL_ATTACHMENT_UPLOAD_MUTATION, variables).get("abortModelAttachmentUpload") or {}

    def create_model_attachment_download(self, attachment_id: str) -> dict[str, Any]:
        result = self.graphql(CREATE_MODEL_ATTACHMENT_DOWNLOAD_MUTATION, {"attachmentId": attachment_id})
        return _download_slot(result.get("createModelAttachmentDownload") or {})

    def create_model_attachment_downloads(self, attachment_ids: list[str]) -> dict[str, dict[str, Any]]:
        """``create_model_attachment_download`` for many attachments (``{id: slot}``), asked for side by side. It is a mutation, and the fields of one mutation run one after another on
        the server, so ten aliased in one request took as long as ten requests in turn: 4 to 5 seconds of a run history (PPY-52a02a)."""
        ids = [attachment_id for attachment_id in dict.fromkeys(attachment_ids) if attachment_id]
        if not ids:
            return {}
        with ThreadPoolExecutor(max_workers=min(DOWNLOAD_SLOTS_AT_ONCE, len(ids))) as pool:   # each thread keeps its own connection
            return dict(zip(ids, pool.map(self.create_model_attachment_download, ids)))


def _download_slot(slot: dict[str, Any]) -> dict[str, Any]:
    headers = slot.get("requiredHeaders")
    if isinstance(headers, str):
        try:
            slot["requiredHeaders"] = json.loads(headers)
        except json.JSONDecodeError:
            slot["requiredHeaders"] = {}
    return slot


_CALLER_CLIENT: contextvars.ContextVar[Any] = contextvars.ContextVar("papyrus_caller_client", default=None)


@contextlib.contextmanager
def caller_client(client: Any):
    """Within this context, ``create_authoring_client`` hands out ``client`` (the caller's own sign-in) and reads neither the environment nor any sign-in file.
    The value lives in the context of the running thread or task, so two calls in one warm process never see each other's client."""
    token = _CALLER_CLIENT.set(client)
    try:
        yield client
    finally:
        _CALLER_CLIENT.reset(token)


def create_authoring_client(tenant_id: str | None = None, *, site_tenant: bool = True) -> tuple[PapyrusGraphQLAuthoringClient, dict[str, Any]]:
    caller = _CALLER_CLIENT.get()
    if caller is not None:
        return caller, {}
    refuse_guest_auth("this command")
    from .agent_gate.door_client import for_environment

    # A process an agent's wake started has a run context: its record writes go through the site's gated write door (agent_gate/door_client.py).
    return for_environment(PapyrusGraphQLAuthoringClient(tenant_id=tenant_id, site_tenant=site_tenant)), {}


def model_attachment_upload_variables(attachment: dict[str, Any]) -> dict[str, Any]:
    return {
        "ownerKind": attachment["ownerKind"],
        "ownerId": attachment["ownerId"],
        "ownerLineageId": attachment.get("ownerLineageId"),
        "ownerVersionNumber": attachment.get("ownerVersionNumber"),
        "ownerVersionKey": attachment.get("ownerVersionKey"),
        "role": attachment["role"],
        "sortKey": attachment.get("sortKey"),
        "filename": attachment["filename"],
        "mediaType": attachment["mediaType"],
        "byteSize": attachment["byteSize"],
        "sha256": attachment.get("sha256"),
        "importRunId": attachment.get("importRunId"),
        "status": attachment.get("status"),
    }


def add_operational_index_fields(model_name: str, input_payload: dict[str, Any]) -> dict[str, Any]:
    prepared = dict(input_payload)
    if model_name == "Assignment":
        status = _clean_string(prepared.get("status")) or "open"
        queue_key = _clean_string(prepared.get("queueKey"))
        section_key = _clean_string(prepared.get("sectionKey")) or _clean_string(prepared.get("sectionId"))
        prepared["queueStatusKey"] = prepared.get("queueStatusKey") or (f"{queue_key}#{status}" if queue_key else None)
        prepared["sectionStatusKey"] = f"{section_key}#{status}" if section_key else None
        prepared["sectionQueueStatusKey"] = (
            f"{section_key}#{queue_key}#{status}" if section_key and queue_key else None
        )
    if model_name == "KnowledgeImportRun":
        corpus_id = _clean_string(prepared.get("corpusId"))
        import_kind = _clean_string(prepared.get("importKind"))
        prepared["corpusImportKindKey"] = (
            f"{corpus_id}#{import_kind}" if corpus_id and import_kind else prepared.get("corpusImportKindKey")
        )
    return prepared


def strip_unsupported_payload_fields(model_name: str, input_payload: dict[str, Any]) -> dict[str, Any]:
    prepared = dict(input_payload)
    if model_name == "Message":
        prepared.pop("body", None)
        prepared.pop("metadata", None)
    elif model_name == "Assignment":
        prepared.pop("sectionTypeStatusKey", None)
        prepared.pop("brief", None)
        prepared.pop("instructions", None)
        prepared.pop("metadata", None)
    elif model_name == "AssignmentEvent":
        prepared.pop("metadata", None)
    elif model_name == "KnowledgeRawPayload":
        prepared.pop("payload", None)
    return prepared


def _clean_string(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()
