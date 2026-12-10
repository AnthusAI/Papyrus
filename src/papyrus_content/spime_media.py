"""Retain the reader-visible raster for each version under a private, tenant-scoped key."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
from typing import Any

from botocore.exceptions import ClientError
from PIL import Image, ImageOps, UnidentifiedImageError

from .media_store import configured_media_bucket
from .renditions import media_key_for_source
from .story_reporting import referenced_media_paths


def _object_key(row: dict, source: str) -> str:
    identity = [row.get("tenantId"), row["lineageId"], row["id"], source]
    digest = hashlib.sha256(json.dumps(identity, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return f"newsroom/spimes/media/{digest}.webp"


def _document(value):
    return json.loads(value) if isinstance(value, str) else value or {}


def _sources(row):
    return referenced_media_paths(_document(row.get("bodyIr")), _document(row.get("metadata")).get("frontMatterYaml"))


def _bucket_client():
    import boto3
    bucket = configured_media_bucket(os.environ.get("PAPYRUS_MEDIA_BUCKET_NAME"))
    if not bucket:
        raise ValueError("A configured publication media bucket is required for historical story images.")
    return bucket, boto3.client("s3")


def _get(s3, bucket, key):
    try:
        return s3.get_object(Bucket=bucket, Key=key)
    except ClientError as error:
        if error.response["Error"]["Code"] in ("NoSuchKey", "404"):
            return None
        if error.response["Error"]["Code"] in ("AccessDenied", "403"):
            # S3 can return 403 for a missing key when GetObject lacks unconditional ListBucket.
            listing = s3.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1)
            if not any(entry["Key"] == key for entry in listing.get("Contents", [])):
                return None
        raise


def _verified_renditions(row: dict, media: list[dict], *, require_digest: bool):
    sources = set(_sources(row))
    if not sources:
        return
    bucket, s3 = _bucket_client()
    for asset in media:
        if asset.get("itemId") != row["id"] or asset.get("tenantId") != row.get("tenantId"):
            continue
        metadata = _document(asset.get("metadata"))
        source = metadata.get("srcPath")
        if source not in sources or asset.get("storagePath") != media_key_for_source(source):
            continue
        expected = metadata.get("sha256")
        if require_digest and not expected:
            continue
        original = _get(s3, bucket, asset["storagePath"])
        if not original:
            continue
        with original["Body"] as stream:
            data = stream.read()
        digest = hashlib.sha256(data).hexdigest()
        if expected and expected != digest:
            continue
        try:
            with Image.open(io.BytesIO(data)) as original_image:
                picture = ImageOps.exif_transpose(original_image).convert("RGBA")
        except UnidentifiedImageError:
            continue
        picture.thumbnail((960, 960), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        picture.save(output, "WEBP", method=4)
        yield bucket, s3, source, digest, output.getvalue(), _uploader(metadata.get("uploadProvenance"))


def _uploader(provenance):
    from .projection.spimes import _actor

    actor = _actor(provenance) if isinstance(provenance, dict) else None
    return actor if actor and actor.category != "unrecorded" else None


def archived_uploader(metadata):
    from .projection.spimes import PublicActor

    value = metadata.get("public-uploader")
    return PublicActor(**json.loads(base64.b64decode(value))) if value else None


def archive_published_images(row: dict, media: list[dict], *, require_digest: bool = False) -> None:
    from dataclasses import asdict

    for bucket, s3, source, digest, data, uploader in _verified_renditions(row, media, require_digest=require_digest):
        metadata = {"source-sha256": digest}
        if uploader:
            encoded = base64.b64encode(json.dumps(asdict(uploader), ensure_ascii=False).encode()).decode("ascii")
            if len(encoded) <= 1500:  # Keep the retained object under S3's user metadata limit.
                metadata["public-uploader"] = encoded
        try:
            s3.put_object(Bucket=bucket, Key=_object_key(row, source), Body=data, ContentType="image/webp",
                          Metadata=metadata, IfNoneMatch="*")
        except ClientError as error:
            if error.response["Error"]["Code"] != "PreconditionFailed":
                raise


def development_images(client, row: dict) -> dict[str, Any]:
    """Read a retained version's media only when its version-owned digest can verify the bytes."""
    from .projection.spimes import SpimeMedia

    sources = set(_sources(row))
    if not sources:
        return {}
    saved = retained_images(row)
    if sources <= saved.keys():
        return saved
    media = client.list_by_index("mediaAssetsByItemAndSortKey", row["id"])
    return {**{source: SpimeMedia.from_webp(digest, data, uploader=uploader)
               for _, _, source, digest, data, uploader in _verified_renditions(row, media, require_digest=True)}, **saved}


def retain_publication_media(client, row: dict, media: list[dict], previous: dict | None, now: str) -> None:
    from datetime import datetime
    from .spime_settings import spime_rollout_at

    if not _sources(row) and not (previous and _sources(previous)):
        return
    rollout = spime_rollout_at(client)
    if not rollout or datetime.fromisoformat(now) < datetime.fromisoformat(rollout):
        return
    archive_published_images(row, media)
    if previous and previous.get("sourceItemId") and previous["sourceItemId"] != row["id"]:
        former = client.get_record("Item", previous["sourceItemId"])
        if (former and former.get("tenantId") == row.get("tenantId") and former.get("lineageId") == row["lineageId"]
                and former.get("versionPublishedAt") and _sources(former)):
            archive_published_images(former, client.list_by_index("mediaAssetsByItemAndSortKey", former["id"]), require_digest=True)


def retained_images(row: dict) -> dict[str, Any]:
    from .projection.spimes import SpimeMedia

    sources = _sources(row)
    if not sources:
        return {}
    bucket, s3 = _bucket_client()
    media = {}
    for source in sources:
        obj = _get(s3, bucket, _object_key(row, source))
        if obj:
            with obj["Body"] as stream:
                media[source] = SpimeMedia.from_webp(obj["Metadata"]["source-sha256"], stream.read(), uploader=archived_uploader(obj["Metadata"]))
    return media
