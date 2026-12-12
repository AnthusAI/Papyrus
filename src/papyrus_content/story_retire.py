"""`papyrus stories retire`: take a published Story's page down and move it to the retired stage.

Papyrus implements no redirect mechanism (PPY-461dbb), so retiring a Story does not point its address anywhere: the address answers not found. This command

* unpublishes the Story (the page goes; every version stays) and moves it to the ``retired`` stage, recording when and by whom in the head row's
  ``metadata.retiredInto`` (the version that was live, the stage it came from), and
* leaves the rest to the projection: it removes the Story from listings, the sitemap, the feeds and the public data, like any unpublish.

``--undo`` clears the record and publishes the retired version again. Nothing is deleted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .content_item_lifecycle import CONTENT_ITEM_STAGES, RETIRED_INTO_KEY, RETIRED_STAGE, head_stage_fields, is_story_item_type
from . import story_address
from .publishing import _parse_json_object, unpublish_item, utc_now_iso
from .record_helpers import to_aws_json
from .story_reporting import current_story_version, published_story_version, story_versions

DEFAULT_ACTOR = "papyrus-cli"
UNRETIRED_KEY = "unretired"


class RetireRefused(ValueError):
    """The retirement is not allowed; nothing was written."""


@dataclass
class RetirePlan:
    lineage_id: str
    head_id: str
    live_id: str | None
    slug: str
    item_type: str
    undo: bool = False
    #: ``(label, text)`` lines for the dry run and the report: what changes, in order.
    changes: list[tuple[str, str]] = field(default_factory=list)
    unchanged: bool = False
    #: The ids of the versions that carry a schedule: retiring removes them first, so a scheduled publish cannot bring the retired Story back.
    scheduled: list[str] = field(default_factory=list)
    republish: bool = False
    note: str | None = None


def _resolve_lineage(client, reference: str, what: str) -> str:
    row = client.get_record("Item", reference)
    lineage_id = (row.get("lineageId") or row["id"]) if row is not None else reference
    if not client.list_by_index("itemsByLineageAndVersion", lineage_id):
        raise RetireRefused(f"No story found for {what} {reference!r} in this site.")
    return lineage_id


def _retired_into(row: dict[str, Any]) -> dict[str, Any] | None:
    info = _parse_json_object(row.get("metadata")).get(RETIRED_INTO_KEY)
    return info if row.get("stage") == RETIRED_STAGE and isinstance(info, dict) and info else None


def _was_published(row: dict[str, Any]) -> bool:
    """A version that was live: the published row, or one that recorded when it went live (``publishedAt`` alone proves nothing: every version carries the Story's
    first publication, and a draft takes it from its front matter date). ``changeReason`` ``publish`` / ``unpublish`` marks the versions published before publishing
    stopped overwriting it."""
    return row.get("status") == "published" or bool(row.get("versionPublishedAt")) or row.get("changeReason") in ("publish", "unpublish")


def plan_retire(client, story: str, *, undo: bool = False) -> RetirePlan:
    lineage_id = _resolve_lineage(client, story, "--story")
    versions = story_versions(client, lineage_id)
    head = current_story_version(client, lineage_id)
    live = published_story_version(client, lineage_id)
    plan = RetirePlan(lineage_id, head["id"], live["id"] if live else None, str(head.get("slug") or lineage_id), str(head.get("type") or ""), undo=undo)
    info = _retired_into(head)
    if undo:
        if info is None:
            raise RetireRefused(f"{lineage_id} is not retired; there is nothing to undo.")
        live_id = info.get("liveItemId")
        restorable = next((row for row in versions if row["id"] == live_id), None) if live_id else None
        plan.republish = restorable is not None and restorable["id"] == head["id"]
        plan.live_id = restorable["id"] if restorable else None
        plan.changes.append(("clear", f"metadata.{RETIRED_INTO_KEY} (kept as metadata.{UNRETIRED_KEY}) and move {head['id']} out of {RETIRED_STAGE}"))
        if plan.republish:
            plan.changes.append(("publish", f"{head['id']} (the version that was live); the projection then rebuilds its page"))
        else:
            plan.note = (
                f"{lineage_id} has a newer working version than the one that was live, so nothing is republished. "
                f"Publish when ready: papyrus stories publish --id {head['id']}"
            )
            plan.changes.append(("keep", "the story unpublished (a newer working version exists)"))
        return plan

    if not is_story_item_type(head.get("type")):
        raise RetireRefused(f"{lineage_id} is not a story (type {head.get('type')!r}).")
    if info is None and live is None and not any(_was_published(row) for row in versions):
        raise RetireRefused(f"{lineage_id} was never published, so there is no page to take down. Spike it instead: papyrus stories set-stage {lineage_id} --version-id <version-id> --revision <revision> --stage spiked")
    if info is not None:
        plan.unchanged = True
        return plan
    from .story_schedule import scheduled_versions

    plan.scheduled = [row["id"] for row in scheduled_versions(client, lineage_id)]
    if plan.scheduled:
        plan.changes.append(("unschedule", f"{', '.join(plan.scheduled)} (a scheduled publish would otherwise bring the Story back)"))
    if live is not None:
        plan.changes.append(("unpublish", f"{live['id']} (the page comes down; every version stays)"))
    plan.changes.append(("retire", f"{head['id']}: stage {head.get('stage')} -> {RETIRED_STAGE}, metadata.{RETIRED_INTO_KEY} recorded"))
    plan.changes.append(("projection", "listings, the sitemap, the feeds and the public data drop the story; its address answers not found (there is no redirect)"))
    return plan


def apply_retire(client, plan: RetirePlan, *, actor: str = DEFAULT_ACTOR, now: str | None = None) -> None:
    """Write the plan. Never deletes a record."""
    now = now or utc_now_iso()
    if plan.unchanged:
        return
    head = client.get_record("Item", plan.head_id) or {}
    metadata = _parse_json_object(head.get("metadata"))
    if plan.undo:
        info = metadata.pop(RETIRED_INTO_KEY, None) or {}
        metadata[UNRETIRED_KEY] = {**info, "at": now, "by": actor}
        previous = info.get("previousStage")
        stage = previous if previous in CONTENT_ITEM_STAGES and previous != "published" else "copywriting"
        client.update_record(
            "Item",
            {"id": plan.head_id, "stage": stage, **head_stage_fields({**head, "stage": stage}), "metadata": to_aws_json(metadata), "versionCreatedAt": now,
             "versionCreatedBy": actor, "changeReason": "restored from retired"},
        )
        if plan.republish:
            from .publishing import publish_item

            publish_item(client, plan.head_id, actor=actor, now=now)
        return
    if plan.live_id:
        unpublish_item(client, plan.live_id, actor=actor, now=now)
    metadata[RETIRED_INTO_KEY] = {
        "liveItemId": plan.live_id or plan.head_id,
        "previousStage": head.get("stage"),
        "at": now,
        "by": actor,
    }
    client.update_record(
        "Item",
        {"id": plan.head_id, "stage": RETIRED_STAGE, **head_stage_fields({**head, "stage": RETIRED_STAGE}), "metadata": to_aws_json(metadata),
         "versionCreatedAt": now, "versionCreatedBy": actor, "changeReason": "retired"},
    )


def print_plan(plan: RetirePlan, *, dry_run: bool) -> None:
    verb = "dry run" if dry_run else "write"
    action = "undo" if plan.undo else "retire"
    if plan.unchanged:
        print(f"stories\tretire\tunchanged\t{plan.lineage_id}\talready retired")
        return
    print(f"stories\tretire\t{action}\t{plan.lineage_id}\t{plan.slug} ({plan.item_type})\t{verb}")
    for label, text in plan.changes:
        print(f"stories\tretire\t{'would ' if dry_run else ''}{label}\t{text}")
    if plan.note:
        print(f"stories\tretire\tnote\t{plan.note}")


def withdraw_announcements(client, lineage_id: str, actor: str) -> None:
    """After a Story is retired, take back what was announced about it (PPY-bf9d26): one line for each Delivery, saying what happened. A post that already went on X is deleted by the
    site's own X channel, which this command line does not hold: its line says NOT withdrawn and names the Delivery."""
    import os

    from .announcements.retirement import WITHDRAWN, withdraw_for_story

    for result in withdraw_for_story(client, lineage_id, by=actor, addresses=story_address.from_environment(os.environ)):
        label = "withdrew" if result["outcome"] == WITHDRAWN else "NOT withdrawn"
        print(f"stories\tretire\t{label}\t{result['delivery']}\t{result['words']}")

