"""Content-addressed private copies of the publication view, independent of mutable Item rows."""
from __future__ import annotations

import hashlib
import json
import re

from botocore.exceptions import ClientError

from .projection.spimes import SpimeMedia, SpimeVersion, published_spime_version
from .spime_media import _bucket_client, _get, _object_key, retained_images


def _identity(tenant, lineage, version):
    return hashlib.sha256(json.dumps([tenant, lineage, version], ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _key(tenant, lineage, version, digest):
    return f"newsroom/spimes/snapshots/{_identity(tenant, lineage, version)}/{digest}.json"


def capture_snapshot(client, row, *, verified_media=False):
    if not row:
        return None
    tenant, lineage, version_id = client.tenant_id, row["itemLineageId"], row["sourceItemId"]
    if row.get("tenantId") not in (None, tenant):
        raise ValueError("The published snapshot belongs to a different tenant.")
    item = client.get_record("Item", version_id)
    if not item or item.get("tenantId") != tenant or item.get("lineageId") != lineage or not item.get("versionNumber"):
        return "unavailable"  # Never substitute a mutable Item when the publication lacks a verified version number.
    number = int(item["versionNumber"])
    view = published_spime_version({**row, "versionNumber": number}, media={})
    # The native publisher retained these exact image references before committing. A direct write supplies no such proof.
    metadata = row.get("metadata") or {}
    metadata = json.loads(metadata) if isinstance(metadata, str) else metadata
    verified_media = verified_media and item.get("contentHash") and item["contentHash"] == metadata.get("sourceContentHash")
    images = retained_images({**row, "tenantId": tenant, "lineageId": lineage, "id": version_id}) if verified_media else {}
    document = {"number": number, "title": view.title, "deck": view.deck, "body": view.body_markus, "cover": view.cover_src,
                "coverDark": view.cover_dark_src, "media": {source: image.asset_id for source, image in images.items()}}
    data = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(data).hexdigest()
    bucket, s3 = _bucket_client()
    try:
        s3.put_object(Bucket=bucket, Key=_key(tenant, lineage, version_id, digest), Body=data, ContentType="application/json", IfNoneMatch="*")
    except ClientError as error:
        if error.response["Error"]["Code"] != "PreconditionFailed":
            raise
    return digest


def load_snapshot(tenant, lineage, version, digest):
    if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
        return None
    bucket, s3 = _bucket_client()
    obj = _get(s3, bucket, _key(tenant, lineage, version, digest))
    if not obj:
        return None
    with obj["Body"] as stream:
        data = stream.read()
    if hashlib.sha256(data).hexdigest() != digest:
        return None
    snapshot = json.loads(data)
    images = {}
    for source, expected in snapshot["media"].items():
        row = {"tenantId": tenant, "lineageId": lineage, "id": version}
        obj = _get(s3, bucket, _object_key(row, source))
        if obj:
            with obj["Body"] as stream:
                if obj.get("Metadata", {}).get("source-sha256") == expected:
                    images[source] = SpimeMedia.from_webp(expected, stream.read())
    return SpimeVersion(snapshot["number"], snapshot["title"], snapshot["body"], images, snapshot["cover"], snapshot["deck"], snapshot["coverDark"])
