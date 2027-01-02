"""Adopting rows written before tenant scoping into one tenant.

Rows of the tenant models that carry no ``tenantId`` are invisible to a tenant
client, and Section rows used to be stored under the bare Section key. This
module finds those rows, builds the minimal writes that make them the tenant's
own (stamp ``tenantId`` and the tenant-prefixed index fields, give Sections
their tenant-scoped id), and applies them through the authoring client. Record
ids of items and media and every ``storagePath`` are left exactly as they are.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .tenancy import (
    TENANT_KEY_SEPARATOR,
    TENANT_MODELS,
    tenant_scoped_record_id,
    tenant_stamped_payload,
    validate_tenant_id,
)

ADOPTION_MODEL_ORDER = ("NewsroomSection", "Item", "PublishedItem", "MediaAsset", "PublishedMediaAsset")
SAMPLE_SIZE = 5
STAMPED_FIELDS_BY_MODEL = {
    "Item": ("typeStatus", "sectionStatus", "headStageKey", "slug"),
    "PublishedItem": ("typeStatus", "sectionStatus", "slug"),
    "MediaAsset": (),
    "PublishedMediaAsset": (),
}


@dataclass
class ModelAdoptionPlan:
    model_name: str
    adopt: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    reid: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)
    already_adopted: list[str] = field(default_factory=list)
    other_tenant: list[str] = field(default_factory=list)
    conflicts: list[tuple[str, str]] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {
            "adopt": len(self.adopt),
            "reid": len(self.reid),
            "alreadyAdopted": len(self.already_adopted),
            "otherTenant": len(self.other_tenant),
            "conflicts": len(self.conflicts),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "counts": self.counts(),
            "sample": {
                "adopt": [row_id for row_id, _ in self.adopt[:SAMPLE_SIZE]],
                "reid": [f"{bare} -> {scoped}" for bare, scoped, _ in self.reid[:SAMPLE_SIZE]],
                "otherTenant": self.other_tenant[:SAMPLE_SIZE],
                "conflicts": [f"{row_id}: {reason}" for row_id, reason in self.conflicts[:SAMPLE_SIZE]],
            },
        }


@dataclass
class AdoptionPlan:
    tenant_id: str
    models: list[ModelAdoptionPlan]

    @property
    def pending_writes(self) -> int:
        return sum(len(model.adopt) + len(model.reid) for model in self.models)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tenant": self.tenant_id,
            "pendingWrites": self.pending_writes,
            "models": {model.model_name: model.to_dict() for model in self.models},
        }


def adoption_payload(model_name: str, tenant_id: str, row: dict[str, Any]) -> dict[str, Any]:
    carried = {"id": row["id"]}
    for field_name in STAMPED_FIELDS_BY_MODEL.get(model_name, ()):
        if isinstance(row.get(field_name), str):
            carried[field_name] = row[field_name]
    stamped = tenant_stamped_payload(model_name, tenant_id, carried)
    if model_name in STAMPED_FIELDS_BY_MODEL and "slug" in stamped:
        stamped.pop("slug")
    if isinstance(row.get("updatedAt"), str):   # else the resolver gives the write its own time (PPY-b1edf1); every adopted model declares updatedAt
        stamped["updatedAt"] = row["updatedAt"]
    return stamped


def row_already_matches(row: dict[str, Any], payload: dict[str, Any]) -> bool:
    return all(row.get(name) == value for name, value in payload.items())


def scoped_section_row(tenant_id: str, row: dict[str, Any]) -> dict[str, Any]:
    scoped = {name: value for name, value in row.items() if value is not None}
    scoped["id"] = tenant_scoped_record_id("NewsroomSection", tenant_id, row["id"])
    scoped["tenantId"] = tenant_id
    return scoped


def plan_section_adoption(tenant_id: str, rows: list[dict[str, Any]]) -> ModelAdoptionPlan:
    plan = ModelAdoptionPlan("NewsroomSection")
    prefix = f"{tenant_id}{TENANT_KEY_SEPARATOR}"
    stored_ids = {row["id"] for row in rows}
    for row in sorted(rows, key=lambda candidate: candidate["id"]):
        row_id = row["id"]
        owner = row.get("tenantId")
        if owner and owner != tenant_id:
            plan.other_tenant.append(row_id)
        elif row_id.startswith(prefix) and owner == tenant_id:
            plan.already_adopted.append(row_id)
        elif row_id.startswith(prefix):
            plan.adopt.append((row_id, {"id": row_id, "tenantId": tenant_id}))
        elif TENANT_KEY_SEPARATOR in row_id:
            plan.conflicts.append((row_id, "the id contains a tenant separator but not this tenant's prefix"))
        elif tenant_scoped_record_id("NewsroomSection", tenant_id, row_id) in stored_ids:
            plan.conflicts.append((row_id, "a tenant-scoped row already exists next to this bare row; resolve by hand"))
        else:
            plan.reid.append((row_id, tenant_scoped_record_id("NewsroomSection", tenant_id, row_id), scoped_section_row(tenant_id, row)))
    return plan


def plan_record_adoption(model_name: str, tenant_id: str, rows: list[dict[str, Any]]) -> ModelAdoptionPlan:
    plan = ModelAdoptionPlan(model_name)
    for row in sorted(rows, key=lambda candidate: candidate["id"]):
        owner = row.get("tenantId")
        if owner and owner != tenant_id:
            plan.other_tenant.append(row["id"])
            continue
        payload = adoption_payload(model_name, tenant_id, row)
        if row_already_matches(row, payload):
            plan.already_adopted.append(row["id"])
        else:
            plan.adopt.append((row["id"], payload))
    return plan


def plan_tenant_adoption(client, tenant_id: str, models: list[str] | None = None) -> AdoptionPlan:
    """``models`` limits the adoption to those models (``--models MediaAsset``): a backend whose other models hold rows that must stay without a
    tenant (Machines on Machines keeps 1,376 such Items) can adopt only the rows a version saved without one, PPY-716252."""
    validate_tenant_id(tenant_id)
    unknown = [name for name in models or () if name not in ADOPTION_MODEL_ORDER]
    if unknown:
        raise ValueError(f"{', '.join(unknown)} cannot be adopted by this command. It covers: {', '.join(ADOPTION_MODEL_ORDER)}.")
    chosen = models or ADOPTION_MODEL_ORDER
    planned = []
    for model_name in (name for name in ADOPTION_MODEL_ORDER if name in chosen):
        rows = [row for row in client.list_records(model_name) if isinstance(row.get("id"), str)]
        if model_name == "NewsroomSection":
            planned.append(plan_section_adoption(tenant_id, rows))
        else:
            planned.append(plan_record_adoption(model_name, tenant_id, rows))
    return AdoptionPlan(tenant_id, planned)


def apply_tenant_adoption(client, plan: AdoptionPlan) -> dict[str, int]:
    written = {"adopted": 0, "reidentified": 0}
    for model in plan.models:
        for _row_id, payload in model.adopt:
            client.update_record_unscoped(model.model_name, payload)
            written["adopted"] += 1
        for bare_id, _scoped_id, scoped_row in model.reid:
            client.create_record(model.model_name, scoped_row)
            client.delete_record(model.model_name, bare_id)
            written["reidentified"] += 1
    return written


def adopt_legacy_item_family(client, tenant_id: str, item_id: str) -> int:
    """Stamp one legacy item, its media and its published projection as the tenant's."""
    from .publishing import published_item_id_for

    written = 0
    item = client.get_record_unscoped("Item", item_id)
    if item is None:
        return written
    related: list[tuple[str, dict[str, Any]]] = [("Item", item)]
    related += [("MediaAsset", row) for row in client.list_by_index("mediaAssetsByItemAndSortKey", item_id)]
    published_id = published_item_id_for(item.get("lineageId") or item_id)
    published = client.get_record_unscoped("PublishedItem", published_id)
    if published is not None:
        related.append(("PublishedItem", published))
        related += [
            ("PublishedMediaAsset", row)
            for row in client.list_by_index("publishedMediaAssetsByItemAndSortKey", published_id)
        ]
    for model_name, row in related:
        if model_name not in TENANT_MODELS or (row.get("tenantId") and row.get("tenantId") != tenant_id):
            continue
        payload = adoption_payload(model_name, tenant_id, row)
        if not row_already_matches(row, payload):
            client.update_record_unscoped(model_name, payload)
            written += 1
    return written


CHECKLIST_STEP_ITEM_TYPE = "sub-task"
INDEX_KEYS_THAT_CARRY_THE_TENANT = ("typeStatus", "sectionStatus", "headStageKey")
STORY_NAMES_NO_TENANT = "its Story names no tenant"
STORY_NAMES_ANOTHER_TENANT = "its Story names another tenant"
STORY_NOT_FOUND = "its Story was not found"


@dataclass
class RepairOfRowsOfTenantStories:
    """What ``content adopt-tenant-data --rows-of-tenant-stories`` would write, and what it leaves alone.

    A site can hold Items that rightly carry no tenant, so this repair never adopts a row for what the row is. It adopts a checklist step with no
    tenant only when the Story it belongs to names the tenant, and it puts the tenant in front of an index key only on a row that already carries
    that tenant. Everything else with no tenant is counted and left as it is."""

    tenant_id: str
    steps_given_the_tenant: list[tuple[dict[str, Any], dict[str, Any]]] = field(default_factory=list)
    keys_given_the_tenant: list[tuple[dict[str, Any], dict[str, Any]]] = field(default_factory=list)
    stories_the_rating_agent_may_then_judge: list[str] = field(default_factory=list)
    steps_left_alone: dict[str, int] = field(default_factory=dict)
    other_rows_with_no_tenant_by_type: dict[str, int] = field(default_factory=dict)

    @property
    def pending_writes(self) -> int:
        return len(self.steps_given_the_tenant) + len(self.keys_given_the_tenant)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tenant": self.tenant_id,
            "pendingWrites": self.pending_writes,
            "stepsGivenTheTenant": [_change_of(row, payload) for row, payload in self.steps_given_the_tenant],
            "keysGivenTheTenant": [_change_of(row, payload) for row, payload in self.keys_given_the_tenant],
            "storiesTheRatingAgentMayThenJudge": list(self.stories_the_rating_agent_may_then_judge),
            "stepsWithNoTenantLeftAlone": dict(sorted(self.steps_left_alone.items())),
            "otherRowsWithNoTenantByType": dict(sorted(self.other_rows_with_no_tenant_by_type.items())),
        }


def _change_of(row: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    changed = {name: {"was": row.get(name), "willBe": value} for name, value in payload.items() if name not in ("id", "updatedAt") and row.get(name) != value}
    return {"id": row["id"], "story": row.get("parentLineageId") or row.get("lineageId") or row["id"], "changes": changed}


def rating_agent_may_judge_once_keyed(tenant_id: str, row: dict[str, Any], keys_given_the_tenant: dict[str, str]) -> bool:
    """The rating agent reads the published partition of the head stage index and judges each Story there that nobody has rated. A published head
    row whose bare head stage key gets the tenant joins that partition. This says whether such a row is one the agent may judge: a Story type, with
    no star rating, that is not a translation. A suggestion already waiting is not in the fields this read has, so the count is an upper bound."""
    from .content_item_lifecycle import is_story_item_type
    from .item_stars import item_stars

    joins_the_published_partition = keys_given_the_tenant.get("headStageKey") == tenant_stamped_payload("Item", tenant_id, {"headStageKey": "published"})["headStageKey"]
    return joins_the_published_partition and is_story_item_type(row.get("type")) and not row.get("sourceLineageId") and item_stars(row) is None


def plan_repair_of_rows_of_tenant_stories(client, tenant_id: str, *, only_steps: bool = False) -> RepairOfRowsOfTenantStories:
    """``only_steps`` plans the checklist steps alone and leaves every index key of the tenant's own rows as it is."""
    validate_tenant_id(tenant_id)
    rows = [row for row in client.list_records("Item") if isinstance(row.get("id"), str)]
    tenants_named_by_story: dict[str, set[str]] = {}
    for row in rows:
        if row.get("type") != CHECKLIST_STEP_ITEM_TYPE:
            tenants_named_by_story.setdefault(str(row.get("lineageId") or row["id"]), set()).update({row["tenantId"]} if row.get("tenantId") else set())
    plan = RepairOfRowsOfTenantStories(tenant_id)
    for row in sorted(rows, key=lambda candidate: candidate["id"]):
        owner = row.get("tenantId")
        is_step = row.get("type") == CHECKLIST_STEP_ITEM_TYPE
        if owner == tenant_id and only_steps:
            continue
        if owner == tenant_id:
            bare_keys = {name: tenant_stamped_payload("Item", tenant_id, {name: row[name]})[name] for name in INDEX_KEYS_THAT_CARRY_THE_TENANT if isinstance(row.get(name), str)}
            bare_keys = {name: value for name, value in bare_keys.items() if value != row[name]}
            if bare_keys:
                kept_time = {"updatedAt": row["updatedAt"]} if isinstance(row.get("updatedAt"), str) else {}
                plan.keys_given_the_tenant.append((row, {"id": row["id"], **bare_keys, **kept_time}))
                if rating_agent_may_judge_once_keyed(tenant_id, row, bare_keys):
                    plan.stories_the_rating_agent_may_then_judge.append(str(row.get("lineageId") or row["id"]))
        elif owner:
            continue
        elif not is_step:
            kind = str(row.get("type") or "no type")
            plan.other_rows_with_no_tenant_by_type[kind] = plan.other_rows_with_no_tenant_by_type.get(kind, 0) + 1
        else:
            named = tenants_named_by_story.get(str(row.get("parentLineageId") or ""))
            if named == {tenant_id}:
                plan.steps_given_the_tenant.append((row, adoption_payload("Item", tenant_id, row)))
            else:
                reason = STORY_NOT_FOUND if named is None else STORY_NAMES_NO_TENANT if not named else STORY_NAMES_ANOTHER_TENANT
                plan.steps_left_alone[reason] = plan.steps_left_alone.get(reason, 0) + 1
    return plan


def apply_repair_of_rows_of_tenant_stories(client, plan: RepairOfRowsOfTenantStories) -> dict[str, int]:
    for _row, payload in [*plan.steps_given_the_tenant, *plan.keys_given_the_tenant]:
        client.update_record_unscoped("Item", payload)
    return {"stepsGivenTheTenant": len(plan.steps_given_the_tenant), "keysGivenTheTenant": len(plan.keys_given_the_tenant)}
