import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber

from .spime_media import _get


@pytest.mark.parametrize("present", [True, False])
def test_a_forbidden_historical_picture_is_unavailable_only_if_its_key_is_missing(present):
    client = boto3.client("s3", region_name="us-east-1", aws_access_key_id="test", aws_secret_access_key="test")
    bucket, key = "publication-media", "newsroom/spimes/media/old.webp"
    with Stubber(client) as s3:
        s3.add_client_error("get_object", "AccessDenied", http_status_code=403, expected_params={"Bucket": bucket, "Key": key})
        contents = [{"Key": key if present else key + ".another"}]
        s3.add_response("list_objects_v2", {"Contents": contents}, {"Bucket": bucket, "Prefix": key, "MaxKeys": 1})
        if present:
            with pytest.raises(ClientError, match="AccessDenied"):
                _get(client, bucket, key)
        else:
            assert _get(client, bucket, key) is None


def test_published_snapshot_preserves_public_cover_evidence(monkeypatch):
    import json
    from io import BytesIO
    from types import SimpleNamespace

    from . import spime_snapshots
    from .spime_publication_feed import public_change_kind

    stored = {}

    def put_object(*, Key, Body, **options):
        stored[Key] = Body

    def get_object(bucket, key):
        return {"Body": BytesIO(stored[key])}

    client = SimpleNamespace(
        tenant_id="site", get_record=lambda model, key: {"tenantId": "site", "lineageId": "story"},
    )
    monkeypatch.setattr(spime_snapshots, "_bucket_client", lambda: ("site", SimpleNamespace(put_object=put_object)))
    monkeypatch.setattr(spime_snapshots, "_get", lambda _client, bucket, key: get_object(bucket, key))
    cover = {"srcPath": "picture.webp", "credit": "Photo by L. Doe", "approvedBy": "internal-id", "approvedAt": "2026-12-10"}

    def publication(cover_record):
        return {"itemLineageId": "story", "sourceItemId": "version", "versionNumber": 2,
                "metadata": {"projection": {"frontMatter": {"cover": "/picture.webp", "coverImage": cover_record}}}}

    earlier = publication(cover)
    row = publication({**cover, "publicApprovalLabel": "J. Editor"})
    assert public_change_kind(earlier, row, {}, {}) == "public_metadata_changed"
    assert public_change_kind(earlier, publication({**cover, "approvedBy": "different-internal-id"}), {}, {}) is None
    digest = spime_snapshots.capture_snapshot(client, row, images={})
    document, = stored.values()
    assert "internal-id" not in json.dumps(json.loads(document))
    snapshot = spime_snapshots.load_snapshot("site", "story", "version", digest)
    assert snapshot.cover_credit == "Photo by L. Doe"
    assert snapshot.cover_approval == "J. Editor"
