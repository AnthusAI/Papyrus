"""When a Story's draft preview is built again (Ryan, 2026-12-11; PPY-afcd94; docs/story-public-ids.md, "Draft previews").

A draft page is written when the Story changes, never on a request. Every save, by the console, the command line or an agent, is a change of an Item row, and
the Item table's stream already reaches the site: the content-actions function on a site without agent feeds (``spime_publication_feed``), the Item change
feed on a site with them (``amplify/functions/item-change-feed``). Both ask for one ``draft-preview`` task per changed Story version that could change its
preview (``draft_preview_task``); the task, in content-actions, makes one point read and builds the Story's pages only when the Story has no published
version (``needs_build``), so a save of a live Story's next version costs a read and nothing else. The build is the ``item`` task a publish runs: same
lease, same queue, same purge.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

DRAFT_PREVIEW_TASK = "draft-preview"
#: The fields of a Story version whose change can change its draft page or whether it has one.
WATCHED_FIELDS = ("versionState", "status", "stage", "type", "section", "slug", "contentHash", "metadata", "versionNumber", "language", "languageGroupId", "bodyMarkus")


def draft_preview_task(old: Mapping[str, Any] | None, new: Mapping[str, Any] | None) -> dict | None:
    """The ``draft-preview`` task for one Item change (decoded stream images), or None when the change cannot change a preview: not a Story, a version
    being superseded (the new current version brings its own change), or none of the watched fields changed."""
    from ..content_item_lifecycle import is_story_item_type

    row = new or old
    if not row or not row.get("id") or not is_story_item_type(row.get("type")):
        return None
    if new is not None and new.get("versionState") == "superseded":
        return None
    if old is not None and new is not None and all(old.get(name) == new.get(name) for name in WATCHED_FIELDS):
        return None   # a rating, a checklist count, a card refresh: the page is the same
    task = {"task": DRAFT_PREVIEW_TASK, "itemId": str(row["id"])}
    if row.get("lineageId"):
        task["lineageId"] = str(row["lineageId"])
    return task


def needs_build(client: Any, task: Mapping[str, Any]) -> bool:
    """Whether the Story of a ``draft-preview`` task has no published version, so its draft page is built (or taken down): one point read."""
    from ..publishing import published_item_id_for

    lineage = task.get("lineageId") or task.get("itemId")
    return client.get_record("PublishedItem", published_item_id_for(str(lineage))) is None


PROJECTION_TASK_KEY = "projectionTask"   # what content-actions reads a task from (amplify/functions/content-actions/handler.py)


def request_from_records(records: list[Mapping[str, Any]], *, decode, send, tenant_id: str | None, failed: list[dict]) -> list[dict]:
    """The Item change feed's part (a site with agent feeds, whose Item stream reaches the feed and not content-actions): one ``draft-preview`` task per
    stream record that can change a draft preview, sent with ``send(payload)`` (an asynchronous invocation of content-actions). Returns the batch failures:
    ``failed`` plus each record whose task could not be sent, so Lambda retries it (the task is the same on a retry, and building a page twice is harmless)."""
    failures = list(failed)
    already = {failure.get("itemIdentifier") for failure in failures}
    for record in records:
        sequence = (record.get("dynamodb") or {}).get("SequenceNumber")
        if sequence in already:
            continue
        images = record.get("dynamodb") or {}
        task = draft_preview_task(decode(images.get("OldImage")), decode(images.get("NewImage")))
        if task is None:
            continue
        try:
            send({PROJECTION_TASK_KEY: {**task, **({"tenantId": tenant_id} if tenant_id else {})}})
        except Exception:   # noqa: BLE001 - retried by the stream
            import logging

            logging.getLogger(__name__).exception("A draft preview request will be retried")
            failures.append({"itemIdentifier": sequence})
            already.add(sequence)
    return failures
