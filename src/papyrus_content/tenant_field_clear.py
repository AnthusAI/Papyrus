"""Clear the ``tenantId`` of named rows on a site that has no tenant, and nothing else about them.

A row written by a command that acted for a tenant, on a site whose deploy acts for none, carries a ``tenantId`` the site's own readers never list. Deleting it would lose its
settings, schedule and history, so this removes only the field, the way ``tenant_field_backfill`` adds it: each write sends the row's own ``updatedAt`` and composite key partners
back unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import request_meter
from .tenant_field_backfill import SWEEP_NAME, TENANT_FIELD, kept_fields, reachable_models


@dataclass
class ModelClear:
    model_name: str
    clear: list[str] = field(default_factory=list)
    kept: dict[str, dict[str, Any]] = field(default_factory=dict)
    already_without: list[str] = field(default_factory=list)
    not_found: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"clear": self.clear, "alreadyWithoutTenant": self.already_without, "notFound": self.not_found}


def plan_tenant_id_clear(client, model_name: str, row_ids: list[str]) -> ModelClear:
    if model_name not in reachable_models():
        raise ValueError(f"{model_name} cannot be cleared by this command. It covers: {', '.join(reachable_models())}.")
    if not row_ids:
        raise ValueError("content clear-tenant-id needs --ids, the rows to clear: it never clears a whole table.")
    plan = ModelClear(model_name)
    with request_meter.sweep(SWEEP_NAME):
        owners = {row["id"]: row for row in client.list_row_owners(model_name, extra_fields=kept_fields(model_name)) if isinstance(row.get("id"), str)}
    for row_id in row_ids:
        row = owners.get(row_id)
        if row is None:
            plan.not_found.append(row_id)
        elif not row.get(TENANT_FIELD):
            plan.already_without.append(row_id)
        else:
            plan.clear.append(row_id)
            plan.kept[row_id] = {name: row[name] for name in kept_fields(model_name) if row.get(name) is not None}
    return plan


def apply_tenant_id_clear(client, plan: ModelClear) -> int:
    with request_meter.sweep(SWEEP_NAME):
        for row_id in plan.clear:
            client.update_record_unscoped(plan.model_name, {"id": row_id, **plan.kept[row_id], TENANT_FIELD: None})
    return len(plan.clear)
