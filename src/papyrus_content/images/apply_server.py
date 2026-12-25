"""What ``images/apply.py`` writes with, in the image function: the media bucket and the Story table, with the function's own role (PPY-c0f89e).

The function's role holds ``PutObject`` and ``GetObject`` on ``media/assets/*`` and read on the candidate prefix, and the Story table's transaction rights, all declared in
``amplify/functions/image-service/wire.ts``. The person's sign-in is checked at the door; nothing here ever sees a credential of the person's.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from papyrus_content.mcp_story_transaction import persist_agent_story_version
from papyrus_content.story_reporting import save_story_version

from .apply import AlreadyStored, MediaPlacer, StoryVersions
from .candidate_store import ItemCandidateStore


class S3MediaPlacer:
    """``media/`` objects in the site's media bucket. A file is named by its content (``sha256`` in its metadata), and a key that holds anything is never written again."""

    def __init__(self, s3: Any, bucket: str):
        if not bucket:
            raise ValueError("The image function has no media bucket name (PAPYRUS_MEDIA_BUCKET_NAME).")
        self.s3, self.bucket = s3, bucket

    def stored_sha256(self, key: str) -> str | None:
        from botocore.exceptions import ClientError

        try:
            return (self.s3.head_object(Bucket=self.bucket, Key=key).get("Metadata") or {}).get("sha256") or "unknown"
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return None
            raise

    def put_new(self, key: str, data: bytes, media_type: str, sha256: str) -> None:
        from botocore.exceptions import ClientError

        try:
            self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=media_type, Metadata={"sha256": sha256}, IfNoneMatch="*")
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in ("PreconditionFailed", "ConditionalRequestConflict"):
                raise AlreadyStored(key) from error
            raise


class TransactionalStoryVersions:
    """The Story's next version and the new pictures' MediaAsset rows, written by one conditional DynamoDB transaction (``mcp_story_transaction``)."""

    def __init__(self, client: Any, dynamodb: Any, *, item_table: str, activity_table: str, media_table: str):
        self.client, self.dynamodb = client, dynamodb
        self.item_table, self.activity_table, self.media_table = item_table, activity_table, media_table

    def save(self, *, lineage: str, expected_current_version_id: str, front_matter_yaml: str, body_markus: str, actor: str, reason: str,
             added_rows: Callable[[str], list[dict]], stage: str | None = None, measurements: dict | None = None, rewrite: bool = False) -> dict:
        current = self.client.get_record("Item", expected_current_version_id)
        # A Story created and never saved has only its first row, written as ``draft`` (story_reporting.working_rows); the transaction's condition takes either.
        if not current or current.get("lineageId") != lineage or current.get("versionState") not in ("current", "draft") or not current.get("updatedAt"):
            raise ValueError("stale_version: The Story changed; reload it before saving.")
        updated_at = current["updatedAt"]

        def persist(lineage_id: str, current_id: str, record: dict) -> None:
            persist_agent_story_version(self.client, self.item_table, self.dynamodb, lineage_id, current_id, updated_at, record,
                                        activity_table=self.activity_table, media_table=self.media_table, added_media_rows=added_rows)

        record = save_story_version(self.client, lineage, front_matter_yaml=front_matter_yaml, body_markus=body_markus, actor=actor, change_reason=reason, stage=stage,
                                    measurements=measurements, expected_current_id=expected_current_version_id, atomic_persist=persist, rewrite=rewrite)
        return {"versionId": record["id"], "versionNumber": record["versionNumber"], "stage": record.get("stage")}


def apply_handlers_for_function(client: Any, files: Any, env: Mapping[str, str], *, placer: MediaPlacer | None = None, versions: StoryVersions | None = None) -> dict:
    """The apply operations (and ``image_story_save``, which places pictures and saves the same way) bound to the image function: the site's data API through ``client``, candidate files through ``files``, and the media bucket and Story table named by ``env``."""
    from .apply import apply_handlers

    if placer is None:
        import boto3

        placer = S3MediaPlacer(boto3.client("s3"), (env.get("PAPYRUS_MEDIA_BUCKET_NAME") or "").strip())
    if versions is None:
        import boto3

        versions = TransactionalStoryVersions(client, boto3.client("dynamodb"), item_table=env.get("PAPYRUS_ITEM_TABLE", ""), activity_table=env.get("PAPYRUS_STORY_ACTIVITY_TABLE", ""),
                                              media_table=env.get("PAPYRUS_MEDIA_ASSET_TABLE", ""))
    from .story_save import story_save_handlers
    from .uploads import PictureUploads

    store = ItemCandidateStore(client, files)
    return {**apply_handlers(client, store, placer, versions, files=files),
            **story_save_handlers(client, PictureUploads(client, store, guideline_files=files), placer, versions)}
