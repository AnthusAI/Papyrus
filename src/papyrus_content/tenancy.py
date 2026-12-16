"""Tenant keys for one backend that serves several publications.

A tenant is one Prospectus account's publication. Records of the tenant
models carry a ``tenantId``; the index values that would otherwise be global
(type and status, section and status, slug) are prefixed with it, so a
partition lookup can only ever return one tenant's rows. A backend without a
tenant id behaves exactly as before and writes nothing tenant-shaped.
"""

from __future__ import annotations

import os
import re
from typing import Any, Iterable

TENANT_ID_ENVIRONMENT_VARIABLE = "PAPYRUS_TENANT_ID"
TENANCY_MODE_ENVIRONMENT_VARIABLE = "PAPYRUS_TENANCY_MODE"
TENANT_KEY_SEPARATOR = "#"
TENANT_ITEM_ID_SEPARATOR = "."
TENANT_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
TENANT_MEDIA_PREFIX_TEMPLATE = "media/{tenant_id}/"

TENANT_MODELS = frozenset(
    {"Item", "PublishedItem", "MediaAsset", "PublishedMediaAsset", "NewsroomSection"}
)
#: Models that carry an optional ``tenantId`` and nothing else tenant-shaped yet (PPY-94d609): a tenant client stamps the field, keys and ids stay bare.
#: Global identity models (UserProfile, UserIdentity, PublicHandleClaim) stay out.
TENANT_FIELD_MODELS = frozenset({
    "UserRoleAssignment", "Assignment", "AssignmentEvent", "ProcedureDefinition", "ProcedureVersion", "ProcedureRun", "Automation",
    "ReviewRequest", "ReviewReadMark", "StoryVariation", "ReviewRecipientRule", "KnowledgeCorpus", "KnowledgeImportRun",
    "KnowledgeRawPayload", "CurationDelegationRecord", "KnowledgeArtifact", "CategorySet", "Category", "CategoryKeyword",
    "LexicalSteeringRule", "SteeringProposal", "SteeringDecision", "Reference", "ReferenceAttachment", "SemanticNode", "Message",
    "MessageThread", "ModelAttachment", "SemanticRelationType", "SemanticRelation", "Tag", "ItemTag", "Edition", "EditionItem",
    "PublishedEdition", "PublishedEditionItem", "PublishedCategorySet", "PublishedCategory", "EditorialPolicy",
    "EditorialCheckSettings", "EditorialFeedback", "EditorialCheckRun", "Proposal", "ReaderProfile", "ReaderHandle", "ReaderVote",
    "ReaderFlag", "ReaderComment", "ReaderSubmission", "ReaderReport", "ModerationAction", "SignupEntry", "LocalizationRequest", "EntityLabel", "ConceptMatchKey",
    "AnnouncementDecision", "Delivery", "PublicIdClaim",
})
TENANT_SCOPED_INDEX_FIELDS = ("typeStatus", "sectionStatus", "headStageKey", "languageGroupId")
TENANT_SLUG_FIELD = "tenantSlug"
TENANT_SLUG_MODELS = frozenset({"Item", "PublishedItem"})
TENANT_SCOPED_RECORD_ID_MODELS = frozenset({"NewsroomSection"})
STORED_RECORD_ID_FIELD = "storedId"
TENANT_INDEX_REDIRECTS = {"itemBySlug": "itemByTenantSlug"}
#: Indexes whose partition key is stored tenant-prefixed (a field in TENANT_SCOPED_INDEX_FIELDS): a query names the tenant's own partition.
TENANT_PREFIXED_INDEXES = frozenset({"itemsByHeadStage", "itemsByHeadStageForRating", "itemsByHeadStageForQuality", "itemsByHeadStageForRoundup", "itemsByLanguageGroup"})
#: The index of each model whose partition is ``tenantId``: the query field that lists every row of one tenant (PPY-1ce06f). Declared in
#: amplify/data/schema.ts and the plugin and function schemas; test_tenancy.py checks that this map and those declarations agree. A model whose
#: rows can be listed by tenant through another index (Reference through its corpora, docs/tenant-key-inventory.md) is not here.
TENANT_FIELD = "tenantId"
TENANT_LISTING_QUERIES = {
    "AnnouncementDecision": "listAnnouncementDecisionsByTenant",
    "Automation": "listAutomationsByTenant",
    "CategoryKeyword": "listCategoryKeywordsByTenant",
    "CurationDelegationRecord": "listCurationDelegationRecordsByTenant",
    "Delivery": "listDeliveriesByTenant",
    "EditionItem": "listEditionItemsByTenant",
    "EditorialCheckRun": "listEditorialCheckRunsByTenant",
    "EditorialCheckSettings": "listEditorialCheckSettingsByTenant",
    "EditorialFeedback": "listEditorialFeedbackByTenant",
    "EditorialPolicy": "listEditorialPoliciesByTenant",
    "ItemTag": "listItemTagsByTenant",
    "PublicIdClaim": "listPublicIdClaimsByTenant",
    "KnowledgeRawPayload": "listKnowledgeRawPayloadsByTenant",
    "ModerationAction": "listModerationActionsByTenant",
    "NewsroomSection": "listNewsroomSectionsByTenantAndSortOrder",
    "PublishedCategory": "listPublishedCategoriesByTenant",
    "PublishedEditionItem": "listPublishedEditionItemsByTenant",
    "PublishedItem": "listPublishedItemsByTenant",
    "ReaderFlag": "listReaderFlagsByTenant",
    "ReaderHandle": "listReaderHandlesByTenant",
    "ReaderProfile": "listReaderProfilesByTenant",
    "ReaderReport": "listReaderReportsByTenant",
    "ReaderVote": "listReaderVotesByTenant",
    "ReferenceAttachment": "listReferenceAttachmentsByTenant",
    "ReviewReadMark": "listReviewReadMarksByTenant",
    "ReviewRecipientRule": "listReviewRecipientRulesByTenant",
    "ReviewRequest": "listReviewRequestsByTenant",
    "SemanticNode": "listSemanticNodesByTenant",
    "SemanticRelation": "listSemanticRelationsByTenant",
    "SignupEntry": "listSignupEntriesByTenant",
    "SteeringDecision": "listSteeringDecisionsByTenant",
    "StoryVariation": "listStoryVariationsByTenant",
    "Tag": "listTagsByTenant",
    "TenantDomain": "listTenantDomainsByTenant",
    "TenantMembership": "listTenantMembershipsByTenant",
}


def is_shared_stack() -> bool:
    """True on a shared stack. The only reader of ``PAPYRUS_TENANCY_MODE``; unset means a dedicated stack."""
    return (os.environ.get(TENANCY_MODE_ENVIRONMENT_VARIABLE) or "").strip().lower() == "shared"


class TenantError(ValueError):
    pass


def validate_tenant_id(tenant_id: str) -> str:
    if not TENANT_ID_PATTERN.match(tenant_id):
        raise TenantError(
            f"Tenant id {tenant_id!r} must be lowercase letters, digits and hyphens, starting with a letter or digit."
        )
    return tenant_id


def tenant_id_from_environment() -> str | None:
    value = (os.environ.get(TENANT_ID_ENVIRONMENT_VARIABLE) or "").strip()
    return validate_tenant_id(value) if value else None


SINGLE_PUBLICATION_ENVIRONMENT_VARIABLE = "PAPYRUS_SINGLE_PUBLICATION_BACKEND"


def single_publication_from_environment() -> bool:
    """A dedicated stack that carries a tenant declares it serves that one publication (exactly ``true``); twin of the TypeScript helper."""
    return tenant_id_from_environment() is not None and os.environ.get(SINGLE_PUBLICATION_ENVIRONMENT_VARIABLE) == "true"


def configured_tenant_id(endpoint: str | None = None) -> str | None:
    """``PAPYRUS_TENANT_ID``, else the tenant the signed-in site that owns the endpoint publishes (the CLI only; None elsewhere)."""
    from .env import site_tenant_id
    return tenant_id_from_environment() or site_tenant_id(endpoint)


def tenant_scoped_value(tenant_id: str | None, value: str) -> str:
    if not tenant_id:
        return value
    prefix = f"{tenant_id}{TENANT_KEY_SEPARATOR}"
    return value if value.startswith(prefix) else f"{prefix}{value}"


def tenant_scoped_record_id(model_name: str, tenant_id: str | None, record_id: str) -> str:
    if not tenant_id or model_name not in TENANT_SCOPED_RECORD_ID_MODELS:
        return record_id
    return tenant_scoped_value(tenant_id, record_id)


def tenant_bare_record_id(tenant_id: str | None, record_id: str) -> str:
    prefix = f"{tenant_id}{TENANT_KEY_SEPARATOR}" if tenant_id else ""
    return record_id[len(prefix):] if prefix and record_id.startswith(prefix) else record_id


def tenant_row_with_bare_record_id(model_name: str, tenant_id: str | None, row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not tenant_id or model_name not in TENANT_SCOPED_RECORD_ID_MODELS or not row or not isinstance(row.get("id"), str):
        return row
    bare = dict(row)
    bare[STORED_RECORD_ID_FIELD] = row["id"]
    bare["id"] = tenant_bare_record_id(tenant_id, row["id"])
    return bare


def tenant_scoped_item_id(tenant_id: str | None, item_id: str) -> str:
    if not tenant_id:
        return item_id
    prefix = f"{tenant_id}{TENANT_ITEM_ID_SEPARATOR}"
    return item_id if item_id.startswith(prefix) else f"{prefix}{item_id}"


def tenant_id_from_options(options: dict[str, Any]) -> str | None:
    raw_value = options.get("tenant")
    explicit = raw_value.strip() if isinstance(raw_value, str) else ""
    return validate_tenant_id(explicit) if explicit else configured_tenant_id()


def tenant_media_prefix(tenant_id: str) -> str:
    return TENANT_MEDIA_PREFIX_TEMPLATE.format(tenant_id=tenant_id)


def tenant_media_path(tenant_id: str, storage_path: str) -> str:
    prefix = tenant_media_prefix(tenant_id)
    if storage_path.startswith(prefix):
        return storage_path
    if storage_path.startswith("media/"):
        return prefix + storage_path[len("media/"):]
    return storage_path


def tenant_stamped_payload(model_name: str, tenant_id: str | None, payload: dict[str, Any]) -> dict[str, Any]:
    if not tenant_id or model_name not in TENANT_MODELS:
        return payload
    stamped = dict(payload)
    stamped["tenantId"] = tenant_id
    stamped.pop(STORED_RECORD_ID_FIELD, None)
    if isinstance(stamped.get("id"), str):
        stamped["id"] = tenant_scoped_record_id(model_name, tenant_id, stamped["id"])
    for field_name in TENANT_SCOPED_INDEX_FIELDS:
        if isinstance(stamped.get(field_name), str):
            stamped[field_name] = tenant_scoped_value(tenant_id, stamped[field_name])
    if model_name in TENANT_SLUG_MODELS and isinstance(stamped.get("slug"), str):
        stamped[TENANT_SLUG_FIELD] = tenant_scoped_value(tenant_id, stamped["slug"])
    # storagePath is never stamped: a picture's object is media/<srcPath> on every site (renditions.media_key_for_source),
    # and a row that names another key points at nothing (PPY-5978b4).
    return stamped


def tenant_field_stamped_payload(model_name: str, tenant_id: str | None, payload: dict[str, Any]) -> dict[str, Any]:
    """Stamp ``tenantId`` on a TENANT_FIELD_MODELS write; no tenant, another model, or a caller-set value leaves the payload as it was."""
    if not tenant_id or model_name not in TENANT_FIELD_MODELS or payload.get("tenantId"):
        return payload
    return {**payload, "tenantId": tenant_id}


def row_belongs_to_tenant(model_name: str, tenant_id: str | None, row: dict[str, Any] | None) -> bool:
    """A tenant client sees a row of a TENANT_MODELS model only when it carries the client's tenant. On a SHARED stack the same holds for the
    models in TENANT_FIELD_MODELS (a row with no ``tenantId`` is nobody's); a dedicated stack keeps reading them whole, as it always has."""
    if not tenant_id or row is None:
        return True
    if model_name in TENANT_MODELS or (model_name in TENANT_FIELD_MODELS and is_shared_stack()):
        return row.get("tenantId") == tenant_id
    return True


def rows_for_tenant(model_name: str, tenant_id: str | None, rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in rows if row_belongs_to_tenant(model_name, tenant_id, row)]


def tenant_scoped_index(tenant_id: str | None, index_name: str, key_value: str) -> tuple[str, str]:
    if tenant_id and index_name in TENANT_PREFIXED_INDEXES:
        return index_name, tenant_scoped_value(tenant_id, key_value)
    if not tenant_id or index_name not in TENANT_INDEX_REDIRECTS:
        return index_name, key_value
    return TENANT_INDEX_REDIRECTS[index_name], tenant_scoped_value(tenant_id, key_value)


def require_tenant_for_tenanted_rows(tenant_id: str | None, rows: Iterable[dict[str, Any]]) -> None:
    """Refuse a command that has no tenant when the backend's Items carry one: what it wrote would have no tenant stamp,
    and every tenant-scoped reader (the renders, the console) would never see it. Pass the Items the command already read."""
    if tenant_id:
        return
    tenants = sorted({str(row["tenantId"]) for row in rows if row.get("tenantId")})
    if tenants:
        raise TenantError(
            f"This backend's Items belong to tenant {', '.join(tenants)}, but this command has no tenant, so what it writes would be invisible to the publication. "
            "Pass --tenant, or set PAPYRUS_TENANT_ID (the cloud knowledge run: the knowledgeRun `environment` of the site's infra/site.json)."
        )
