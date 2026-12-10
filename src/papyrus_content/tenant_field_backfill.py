"""Stamping ``tenantId`` on rows written without one (PPY-8f9462): ``papyrus content backfill-tenant-id``.

Every model in ``TENANT_FIELD_MODELS`` carries an optional ``tenantId``, and the sparse ``tenantId`` index of each (``list<Models>ByTenant``)
holds only the rows that carry it. Rows written before the Python client stamped every write (it did so only when a deploy flag was set, and
no deploy set it) have none, so ``list_tenant_rows`` cannot see them: ``agents apply`` finds an agent's automation "missing" and the Today page
lists none. This command writes the tenant on those rows, once.

* A dry run unless ``--apply``. It reads ``id`` and ``tenantId`` of every row of each model (one named sweep, paged, only those two fields)
  and writes nothing.
* It changes ``tenantId`` and nothing else. Amplify's update resolver sets ``updatedAt`` to the time of the write unless the input names it,
  and refuses an update that touches one part of a composite sort key without the others (Assignment's ``status#updatedAt`` on
  ``assignmentsByAssigneeKeyAndStatusAndUpdatedAt``). So the sweep also reads each row's ``updatedAt`` and the other fields of every composite
  sort key that holds it (``kept_fields``), and each write sends them back unchanged: the row's timestamp and its place in every index stay as
  they were (PPY-b1edf1; the first stamp of Distinctive Mark, 2026-12-10, rewrote ``updatedAt`` on every row and failed on Assignment). Only a
  model that declares ``updatedAt`` in the data schema accepts it in its update input (``UPDATED_AT_IN_UPDATE_INPUT``); on the others a write
  through the API always takes the time of the write, and the report names them (``timestampNotKept``). Running it again writes nothing, and
  its dry run is the health check.
* A row that already names this tenant is left; a row that names another tenant is never touched and is listed.
* It reaches the models the authoring client can list and update. The others (``unreachable_models``) are written by the backend's own
  functions and cannot be listed by this client; they are named in the report so the gap is never silent, and need their own backfill.
* ``--models Automation`` stamps one model alone: what ``agents apply`` needs first, in two writes, before the large tables.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import request_meter
from .graphql_authoring import LIST_DEFINITIONS, MUTATIONS
from .tenancy import TENANT_FIELD, TENANT_FIELD_MODELS, validate_tenant_id

SWEEP_NAME = "tenant-id-backfill"
SAMPLE_SIZE = 5
UPDATED_AT = "updatedAt"
#: For each model, the fields of every composite index sort key that holds ``updatedAt`` other than ``updatedAt`` itself, read from the data
#: schema (amplify/data/resource.ts and the plugin and function schemas). A write that names ``updatedAt`` must name these too, or the resolver
#: refuses it. ``tenant_field_backfill_test.py`` holds this map against every schema, so a new composite key cannot be missed.
COMPOSITE_SORT_KEY_PARTNERS: dict[str, tuple[str, ...]] = {
    "Assignment": ("status",),
}


#: The models whose update input accepts ``updatedAt``: the ones that declare it as a field in the data schema. A model that leaves it implicit
#: has no ``updatedAt`` in its update input (the API refuses the field), so its resolver always gives a write the time of the write and a stamp
#: through the API cannot keep it. ``tenant_field_backfill_test.py`` holds this set against every schema for the models the backfill and the
#: adoption write.
UPDATED_AT_IN_UPDATE_INPUT = frozenset({
    "Assignment", "Automation", "Category", "CategoryKeyword", "EntityLabel", "Item", "KnowledgeCorpus", "KnowledgeRawPayload",
    "LocalizationRequest", "Message", "MessageThread", "ModelAttachment", "NewsroomSection", "ProcedureDefinition", "ProcedureVersion",
    "Reference", "ReviewRecipientRule", "ReviewRequest", "SemanticNode", "SemanticRelation", "SemanticRelationType", "SteeringProposal",
    "StoryVariation",
})


def kept_fields(model_name: str) -> tuple[str, ...]:
    """What each stamp of ``model_name`` sends back as it was, so the write changes ``tenantId`` only: ``updatedAt`` where the update input
    accepts it, and its composite sort key partners."""
    if model_name not in UPDATED_AT_IN_UPDATE_INPUT:
        return ()
    return (UPDATED_AT, *COMPOSITE_SORT_KEY_PARTNERS.get(model_name, ()))


def reachable_models() -> list[str]:
    """The tenant-field models the authoring client can list and update, in a fixed order."""
    return sorted(model for model in TENANT_FIELD_MODELS if model in LIST_DEFINITIONS and model in MUTATIONS)


def unreachable_models() -> list[str]:
    return sorted(TENANT_FIELD_MODELS - set(reachable_models()))


@dataclass
class ModelBackfill:
    model_name: str
    stamp: list[str] = field(default_factory=list)
    kept: dict[str, dict[str, Any]] = field(default_factory=dict)   # row id -> the fields its write sends back unchanged
    already: int = 0
    other_tenant: list[str] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {"rows": len(self.stamp) + self.already + len(self.other_tenant), "stamp": len(self.stamp), "alreadyStamped": self.already,
                "otherTenant": len(self.other_tenant)}

    def to_dict(self) -> dict[str, Any]:
        return {"counts": self.counts(), "sample": {"stamp": self.stamp[:SAMPLE_SIZE], "otherTenant": self.other_tenant[:SAMPLE_SIZE]}}


@dataclass
class BackfillPlan:
    tenant_id: str
    models: list[ModelBackfill]

    @property
    def pending_writes(self) -> int:
        return sum(len(model.stamp) for model in self.models)

    def to_dict(self) -> dict[str, Any]:
        return {"tenant": self.tenant_id, "pendingWrites": self.pending_writes,
                "models": {model.model_name: model.to_dict() for model in self.models}, "notReached": unreachable_models(),
                "timestampNotKept": sorted(model.model_name for model in self.models if model.stamp and not kept_fields(model.model_name))}


def plan_model(model_name: str, tenant_id: str, owners: list[dict[str, Any]]) -> ModelBackfill:
    plan = ModelBackfill(model_name)
    for row in sorted((row for row in owners if isinstance(row.get("id"), str)), key=lambda candidate: candidate["id"]):
        owner = row.get(TENANT_FIELD)
        if not owner:
            plan.stamp.append(row["id"])
            plan.kept[row["id"]] = {name: row[name] for name in kept_fields(model_name) if row.get(name) is not None}
        elif owner == tenant_id:
            plan.already += 1
        else:
            plan.other_tenant.append(row["id"])
    return plan


def plan_tenant_id_backfill(client, tenant_id: str, models: list[str] | None = None) -> BackfillPlan:
    validate_tenant_id(tenant_id)
    chosen = models or reachable_models()
    unknown = [model for model in chosen if model not in reachable_models()]
    if unknown:
        raise ValueError(f"{', '.join(unknown)} cannot be backfilled by this command. It covers: {', '.join(reachable_models())}.")
    with request_meter.sweep(SWEEP_NAME):
        return BackfillPlan(tenant_id, [plan_model(model, tenant_id, client.list_row_owners(model, extra_fields=kept_fields(model)))
                                        for model in chosen])


def apply_tenant_id_backfill(client, plan: BackfillPlan) -> dict[str, int]:
    """Write ``tenantId`` on each planned row. Each write names the row's id, the tenant, and the row's own ``updatedAt`` and composite key
    partners as they were read, so nothing else about the row changes."""
    written: dict[str, int] = {}
    with request_meter.sweep(SWEEP_NAME):
        for model in plan.models:
            for row_id in model.stamp:
                client.update_record_unscoped(model.model_name, {"id": row_id, **model.kept.get(row_id, {}), TENANT_FIELD: plan.tenant_id})
            if model.stamp:
                written[model.model_name] = len(model.stamp)
    return written
