"""An in-memory S3 client for the draft page tests: just the calls DraftStore and the picture readers make, with every write recorded."""

from __future__ import annotations


class NoSuchKey(Exception):
    def __init__(self) -> None:
        self.response = {"Error": {"Code": "NoSuchKey"}}


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], dict] = {}
        self.writes: list[tuple[str, str, str]] = []  # (operation, bucket, key)

    def seed(self, bucket: str, key: str, body: bytes, content_type: str) -> None:
        self.objects[(bucket, key)] = {"Body": body, "ContentType": content_type}

    def put_object(self, *, Bucket, Key, Body, ContentType=None, CacheControl=None, **_):
        self.writes.append(("put", Bucket, Key))
        self.objects[(Bucket, Key)] = {"Body": Body, "ContentType": ContentType, "CacheControl": CacheControl}

    def delete_object(self, *, Bucket, Key):
        self.writes.append(("delete", Bucket, Key))
        self.objects.pop((Bucket, Key), None)

    def get_object(self, *, Bucket, Key):
        found = self.objects.get((Bucket, Key))
        if found is None:
            raise NoSuchKey()

        class Body:
            def read(self_inner):
                return found["Body"]

        return {"Body": Body(), "ContentType": found.get("ContentType")}

    def list_objects_v2(self, *, Bucket, Prefix="", ContinuationToken=None):
        return {"Contents": [{"Key": key} for (bucket, key) in sorted(self.objects) if bucket == Bucket and key.startswith(Prefix)], "IsTruncated": False}

    def keys(self, bucket: str, prefix: str = "") -> list[str]:
        return sorted(key for (b, key) in self.objects if b == bucket and key.startswith(prefix))
