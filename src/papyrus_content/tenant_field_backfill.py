"""Stamping ``tenantId`` on rows written without one (PPY-8f9462): ``papyrus content backfill-tenant-id``.

Every model in ``TENANT_FIELD_MODELS`` carries an optional ``tenantId``, and the sparse ``tenantId`` index of each (``list<Models>ByTenant``)
holds only the rows that carry it. Rows written before the Python client stamped every write (it did so only when a deploy flag was set, and
no deploy set it) have none, so ``list_tenant_rows`` cannot see them: ``agents apply`` finds an agent's automation "missing" and the Today page
lists none. This command writes the tenant on those rows, once.

* A dry run unless ``--apply``. It reads ``id`` and ``tenantId`` of every row of each model (one named sweep, paged, only those two fields)
  and writes nothing.
* It changes ``tenantId`` and nothing else. Amplify's update resolver sets ``updatedAt`` to the time of the write unless the input names it,
  and refuses an update that names one part of ANY composite index sort key of the model without the others. Sending a partner can pull in
  another key: Assignment's ``status#updatedAt`` brings ``status``, ``status#createdAt`` then brings ``createdAt``, and ``priority#createdAt``
  brings ``priority``. So the fields kept are the closure over every composite sort key of the model (``kept_fields``), and the sweep reads them
  and each write sends them back unchanged: the row's timestamp and its place in every index stay as they were (PPY-b1edf1; the first stamp of
  Distinctive Mark, 2026-12-10, rewrote ``updatedAt`` on every row and failed on Assignment; the second, on 6.7.2, failed on
  ``assignmentsByAssignmentTypeKeyAndStatusAndCreatedAt`` because only the keys holding ``updatedAt`` were followed). A row with a kept field
  empty cannot be written without changing an index, so it is listed and left (no write, no fallback). Only a
  model that declares ``updatedAt`` in the data schema accepts it in its update input, so every model it writes declares it (a test holds that).
  Running it again writes nothing, and its dry run is the health check.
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
#: Every composite index sort key (two fields or more) of each model this command reaches, read from the data schema (amplify/data/resource.ts
#: and the plugin and function schemas). The resolver refuses a write that names one field of any of them without the others.
#: ``tenant_field_backfill_test.py`` holds this map against every schema, so a new composite key cannot be missed.
COMPOSITE_SORT_KEYS: dict[str, tuple[tuple[str, ...], ...]] = {
    "Assignment": (("priority", "createdAt"), ("status", "createdAt"), ("status", "updatedAt")),
    "CategoryKeyword": (("categoryKey", "rank"),),
    "Message": (("responseStatus", "createdAt"),),
    "ModelAttachment": (("ownerKind", "role"), ("role", "sortKey"), ("status", "createdAt")),
}


def composite_closure(model_name: str, named: set[str] | frozenset[str]) -> tuple[str, ...]:
    """The fields a write naming ``named`` must also name: every field of every composite sort key that shares a field with what is named,
    followed until nothing new is pulled in. Sorted; ``named`` itself left out."""
    fields, grown = set(named), True
    while grown:
        grown = False
        for key in COMPOSITE_SORT_KEYS.get(model_name, ()):
            if fields & set(key) and not set(key) <= fields:
                fields |= set(key)
                grown = True
    return tuple(sorted(fields - set(named)))


def kept_fields(model_name: str) -> tuple[str, ...]:
    """What each stamp of ``model_name`` sends back as it was, so the write changes ``tenantId`` only: ``updatedAt`` and the closure of composite
    sort key partners of what the write names (``updatedAt`` and ``tenantId``). Every model this command and the adoption write declares
    ``updatedAt`` in the data schema, so its update input accepts it (a model that left it implicit would refuse the field);
    tenant_field_backfill_test.py fails for a model that does not."""
    return (UPDATED_AT, *(name for name in composite_closure(model_name, {UPDATED_AT, TENANT_FIELD})))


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
    #: rows a stamp cannot write without moving them in an index: a composite key partner it must send is empty -> the empty fields
    unwritable: dict[str, list[str]] = field(default_factory=dict)

    def counts(self) -> dict[str, int]:
        return {"rows": len(self.stamp) + self.already + len(self.other_tenant) + len(self.unwritable), "stamp": len(self.stamp),
                "alreadyStamped": self.already, "otherTenant": len(self.other_tenant), "unwritable": len(self.unwritable)}

    def to_dict(self) -> dict[str, Any]:
        return {"counts": self.counts(), "sample": {"stamp": self.stamp[:SAMPLE_SIZE], "otherTenant": self.other_tenant[:SAMPLE_SIZE],
                                                    "unwritable": {row: self.unwritable[row] for row in sorted(self.unwritable)[:SAMPLE_SIZE]}}}


@dataclass
class BackfillPlan:
    tenant_id: str
    models: list[ModelBackfill]

    @property
    def pending_writes(self) -> int:
        return sum(len(model.stamp) for model in self.models)

    def to_dict(self) -> dict[str, Any]:
        return {"tenant": self.tenant_id, "pendingWrites": self.pending_writes,
                "models": {model.model_name: model.to_dict() for model in self.models}, "notReached": unreachable_models()}


def plan_model(model_name: str, tenant_id: str, owners: list[dict[str, Any]]) -> ModelBackfill:
    plan = ModelBackfill(model_name)
    for row in sorted((row for row in owners if isinstance(row.get("id"), str)), key=lambda candidate: candidate["id"]):
        owner = row.get(TENANT_FIELD)
        if not owner:
            empty = [name for name in kept_fields(model_name)[1:] if row.get(name) is None]
            if empty:
                plan.unwritable[row["id"]] = empty   # naming it empty would write a broken composite key; not naming it is refused
                continue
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
