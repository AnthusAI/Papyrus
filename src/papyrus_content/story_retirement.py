"""Retire a Story and redirect its address to another Story (`papyrus stories retire`, docs/content-item-lifecycle.md#retiring-a-story).

Merging two Stories into one article leaves the retired Stories' public addresses with nothing to say. Retiring is the existing
`retired` stage (machine_writes.RETIRED_STAGE) with one more fact: where the address goes. The Story is unpublished (the live page, its
listing entries, sitemap and feed lines go; every version stays) and its head row records, in `metadata.retirement`, the lineage it
redirects to and what it was (`previous`), which is all `--undo` needs to put it back. The redirects themselves are made by the
projection (projection/retirement.py), which alone knows every address the Story was served at, and they follow the target when it is renamed.
Nothing is deleted.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .content_item_lifecycle import head_stage_fields, is_story_item_type
from .machine_writes import RETIRED_STAGE, _parse_json_object
from .publishing import PublishError, PublishResult, published_item_id_for, publish_item, unpublish_item, utc_now_iso
from .record_helpers import to_aws_json
from .story_reporting import current_story_version, published_story_version, story_versions

RETIREMENT_KEY = "retirement"
RETIRE_ACTOR = "papyrus-cli"


def retirement_of(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """The retirement record of a retired row (`redirectTo` is the target lineage), or None for any other row."""
    if not row or row.get("stage") != RETIRED_STAGE:
        return None
    record = _parse_json_object(row.get("metadata")).get(RETIREMENT_KEY)
    return record if isinstance(record, dict) and record.get("redirectTo") else None


def lineage_of_story(client, story: str) -> str:
    """The lineage of a lineage id or of one of its version ids."""
    item = client.get_record("Item", story)
    return (item.get("lineageId") or item["id"]) if item is not None else story


def retired_row(client, lineage_id: str) -> dict[str, Any] | None:
    """The row of the lineage that carries a retirement, or None."""
    return next((row for row in story_versions(client, lineage_id) if retirement_of(row)), None)


@dataclass(frozen=True)
class RetirePlan:
    lineage_id: str
    item_id: str                 # the row that is unpublished and marked: the live version, else the working one
    target_lineage_id: str
    target_slug: str | None
    live: bool
    previous: dict[str, Any]     # {"stage", "status", "wasLive"}: what `--undo` puts back
    item_type: str | None = None  # what the dry run shows of the addresses the Story answers at now
    slug: str | None = None
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class UndoPlan:
    lineage_id: str
    item_id: str
    target_lineage_id: str
    previous: dict[str, Any]


def _story_type_or_raise(row: dict[str, Any], lineage_id: str) -> None:
    if not is_story_item_type(row.get("type")):
        raise ValueError(f"{lineage_id} is not a Story (its type is {row.get('type')!r}); only Stories are retired.")


def stories_redirected_to(client, lineage_id: str) -> list[str]:
    """The Stories retired with a redirect to ``lineage_id`` (one read of the retired stage, then of each Story among them)."""
    found = []
    for head in client.list_by_index("itemHeadFieldsByStage", RETIRED_STAGE):
        if not is_story_item_type(head.get("type")):
            continue   # retired knowledge pages (machine_writes) are not Stories and never carry a redirect
        row = client.get_record("Item", head["id"]) or head
        record = retirement_of(row)
        if record and record["redirectTo"] == lineage_id:
            found.append(row.get("lineageId") or row["id"])
    return sorted(set(found))


def plan_retire(client, story: str, redirect_to: str) -> RetirePlan:
    """Check everything and say what will change; raises ValueError (one plain sentence) for the first thing that is wrong. Writes nothing."""
    lineage_id, target_lineage_id = lineage_of_story(client, story), lineage_of_story(client, redirect_to)
    if lineage_id == target_lineage_id:
        raise ValueError(f"{lineage_id} cannot redirect to itself: --redirect-to names a different Story.")
    versions = story_versions(client, lineage_id)
    if not versions:
        raise ValueError(f"No story found for {story}.")
    already = retired_row(client, lineage_id)
    if already is not None:
        raise ValueError(
            f"{lineage_id} is already retired (it redirects to {retirement_of(already)['redirectTo']}). "
            f"Run `papyrus stories retire --story {lineage_id} --undo` first to retire it somewhere else."
        )
    live_row = published_story_version(client, lineage_id)
    head = live_row or current_story_version(client, lineage_id)
    _story_type_or_raise(head, lineage_id)
    target_versions = story_versions(client, target_lineage_id)
    if not target_versions:
        raise ValueError(f"No story found for --redirect-to {redirect_to}.")
    target_retired = retired_row(client, target_lineage_id)
    if target_retired is not None:
        raise ValueError(
            f"{target_lineage_id} is itself retired (it redirects to {retirement_of(target_retired)['redirectTo']}), so a redirect to it would be a chain. "
            f"Use --redirect-to {retirement_of(target_retired)['redirectTo']}."
        )
    target_live = published_story_version(client, target_lineage_id)
    if target_live is None or client.get_record("PublishedItem", published_item_id_for(target_lineage_id)) is None:
        raise ValueError(f"{target_lineage_id} is not published: a redirect needs a live page to go to. Publish it first.")
    _story_type_or_raise(target_live, target_lineage_id)
    pointing = stories_redirected_to(client, lineage_id)
    if pointing:
        raise ValueError(
            f"{', '.join(pointing)} already redirect(s) to {lineage_id}; retiring {lineage_id} would leave them with nothing to go to. "
            f"Run `papyrus stories retire --story <each> --undo` and retire them to {target_lineage_id} first."
        )
    return RetirePlan(
        lineage_id=lineage_id,
        item_id=head["id"],
        target_lineage_id=target_lineage_id,
        target_slug=target_live.get("slug"),
        live=live_row is not None,
        previous={"stage": head.get("stage"), "status": head.get("status") or "draft", "wasLive": live_row is not None},
        item_type=head.get("type"),
        slug=head.get("slug"),
        aliases=tuple(head.get("aliases") or ()),
    )


def retire_story(client, plan: RetirePlan, *, actor: str = RETIRE_ACTOR, now: str | None = None) -> PublishResult:
    """Unpublish the Story if it is live, then move its head row to the `retired` stage and record where it redirects. Nothing is deleted."""
    now = now or utc_now_iso()
    result = unpublish_item(client, plan.item_id, actor=actor, now=now) if plan.live else PublishResult(
        True, plan.item_id, published_item_id_for(plan.lineage_id), None
    )
    row = client.get_record("Item", plan.item_id) or {}
    metadata = _parse_json_object(row.get("metadata"))
    metadata[RETIREMENT_KEY] = {"redirectTo": plan.target_lineage_id, "at": now, "by": actor, "previous": plan.previous}
    client.update_record(
        "Item",
        {
            "id": plan.item_id,
            "stage": RETIRED_STAGE,
            **head_stage_fields({**row, "stage": RETIRED_STAGE}),
            "versionCreatedAt": now,
            "versionCreatedBy": actor,
            "changeReason": "retire",
            "metadata": to_aws_json(metadata),
        },
    )
    return PublishResult(True, plan.item_id, result.published_item_id, result.version_number, result.deleted_media_ids)


def plan_undo(client, story: str) -> UndoPlan:
    lineage_id = lineage_of_story(client, story)
    row = retired_row(client, lineage_id)
    if row is None:
        raise ValueError(f"{lineage_id} is not retired with a redirect; there is nothing to undo.")
    record = retirement_of(row)
    return UndoPlan(lineage_id, row["id"], record["redirectTo"], dict(record.get("previous") or {}))


def undo_retire(client, plan: UndoPlan, *, actor: str = RETIRE_ACTOR, now: str | None = None) -> PublishResult:
    """Put the Story back as it was: the stage it had, and its page when it was live. The projection removes the redirects when the page returns
    (a Story that was not live has no redirects to remove: its record is dropped with the next projection of it)."""
    now = now or utc_now_iso()
    row = client.get_record("Item", plan.item_id) or {}
    metadata = _parse_json_object(row.get("metadata"))
    metadata.pop(RETIREMENT_KEY, None)
    was_live = bool(plan.previous.get("wasLive"))
    stage = "copywriting" if was_live or not plan.previous.get("stage") else str(plan.previous["stage"])
    client.update_record(
        "Item",
        {
            "id": plan.item_id,
            "stage": stage,
            **head_stage_fields({**row, "stage": stage}),
            "versionCreatedAt": now,
            "versionCreatedBy": actor,
            "changeReason": "retire undone",
            "metadata": to_aws_json(metadata),
        },
    )
    if not was_live:
        return PublishResult(True, plan.item_id, published_item_id_for(plan.lineage_id), None)
    return publish_item(client, plan.item_id, actor=actor, now=now)


def refuse_publishing_retired(item: dict[str, Any]) -> None:
    """Called by publish: a retired Story stays down until `stories retire --undo`."""
    record = retirement_of(item)
    if record:
        raise PublishError(
            "retired",
            f"This story is retired and redirects to {record['redirectTo']}. Run `papyrus stories retire --story {item.get('lineageId') or item['id']} --undo` to bring it back.",
        )
