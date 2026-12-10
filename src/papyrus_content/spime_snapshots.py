"""Content-addressed private copies of the publication view, independent of mutable Item rows."""
from __future__ import annotations

import hashlib
import json
import re

from botocore.exceptions import ClientError

from .projection.spimes import SpimeMedia, SpimeVersion, publication_number, published_spime_version
from .spime_media import _bucket_client, _get, _object_key, archived_uploader, retained_images


def _identity(tenant, lineage, version):
    return hashlib.sha256(json.dumps([tenant, lineage, version], ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _key(tenant, lineage, version, digest):
    return f"newsroom/spimes/snapshots/{_identity(tenant, lineage, version)}/{digest}.json"


def native_images(client, row):
    """Images retained at this publication operation, for this exact authored version."""
    from .spime_media import _sources
    if not row or not _sources(row):
        return {}
    version = row["sourceItemId"]
    item = client.get_record("Item", version)
    metadata = row.get("metadata") or {}
    metadata = json.loads(metadata) if isinstance(metadata, str) else metadata
    if (not item or item.get("tenantId") != client.tenant_id or item.get("lineageId") != row["itemLineageId"]
            or not item.get("contentHash") or item["contentHash"] != metadata.get("sourceContentHash")):
        return {}
    return retained_images({**row, "tenantId": client.tenant_id, "lineageId": row["itemLineageId"], "id": version})


def previously_published_images(client, db, table, row, at):
    """A direct write carries no image proof itself. Match its version and exact media-bearing markup to an earlier verified publication."""
    from .spime_query import story_activity_page
    from .spime_events import event_time
    from .spime_media import _sources
    if not row or not _sources(row):
        return {}
    tenant, lineage, version = client.tenant_id, row["itemLineageId"], row["sourceItemId"]
    expected = published_spime_version(row, media={})
    cursor = None
    seen = set()
    while True:
        page = story_activity_page(tenant, lineage, cursor=cursor, dynamodb=db, table_name=table)
        for event in page["items"]:
            if (event.get("sourceKind") != "PublishedItem" or event.get("visibility") != "public"
                    or event_time(event["occurredAt"])[:19] >= event_time(at)[:19]):
                continue
            # Only the synchronous publishing transaction can attest to a capture of the bytes when this version went live.
            for side in ("published", "previous"):
                ref = event.get("publishedVersionId" if side == "published" else "previousPublishedVersionId")
                digest = event.get(side + "SnapshotId")
                if ref != version or not digest or digest in seen or not event.get("verifiedMediaCapture"):
                    continue
                seen.add(digest)
                saved = load_snapshot(tenant, lineage, version, digest)
                if (saved and saved.media and saved.body_markus == expected.body_markus
                        and (saved.cover_src, saved.cover_dark_src) == (expected.cover_src, expected.cover_dark_src)):
                    return saved.media
        cursor = page["cursor"]
        if not cursor:
            return {}


def capture_snapshot(client, row, *, images):
    if not row:
        return None
    tenant, lineage, version_id = client.tenant_id, row["itemLineageId"], row["sourceItemId"]
    if row.get("tenantId") not in (None, tenant):
        raise ValueError("The published snapshot belongs to a different tenant.")
    item = client.get_record("Item", version_id)
    if not item or item.get("tenantId") != tenant or item.get("lineageId") != lineage:
        return "unavailable"
    view = published_spime_version(row, media={})
    document = {"publishedVersionNumber": view.number, "title": view.title, "deck": view.deck, "body": view.body_markus, "cover": view.cover_src,
                "coverDark": view.cover_dark_src, "byline": view.byline, "section": view.section, "tags": view.tags,
                "media": {source: image.asset_id for source, image in images.items()}}
    if view.cover_credit:
        document["coverCredit"] = view.cover_credit
    if view.cover_approval:
        document["coverApproval"] = view.cover_approval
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
                    images[source] = SpimeMedia.from_webp(expected, stream.read(), uploader=archived_uploader(obj["Metadata"]))
    return SpimeVersion(publication_number(snapshot.get("publishedVersionNumber")), snapshot["title"], snapshot["body"], images, snapshot["cover"], snapshot["deck"], snapshot["coverDark"],
                        snapshot.get("byline"), snapshot.get("section"), tuple(snapshot["tags"]) if "tags" in snapshot else None,
                        snapshot.get("coverCredit", ""), snapshot.get("coverApproval", ""))
