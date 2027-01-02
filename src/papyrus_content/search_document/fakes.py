"""An in-memory S3 for the search document's tests and Gherkin steps: ETags, ``IfMatch``, ``IfNoneMatch`` and the 304, 404 and 412 answers."""
from __future__ import annotations

import hashlib
import io
from datetime import datetime, timezone
from typing import Any


class FakeClientError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], tuple[bytes, str, datetime]] = {}
        self.puts: list[str] = []
        self.gets: list[tuple[str, bool]] = []   # (key, sent IfNoneMatch)
        self.fail_next_put: list[str] = []        # error codes to raise on the next puts
        self.denied = False
        self._clock = 0

    def get_object(self, *, Bucket: str, Key: str, IfNoneMatch: str | None = None, **_: Any) -> dict[str, Any]:
        if self.denied:
            raise FakeClientError("AccessDenied")
        self.gets.append((Key, IfNoneMatch is not None))
        found = self.objects.get((Bucket, Key))
        if found is None:
            raise FakeClientError("NoSuchKey")
        body, etag, modified = found
        if IfNoneMatch is not None and IfNoneMatch == etag:
            raise FakeClientError("304")
        return {"Body": io.BytesIO(body), "ETag": etag, "LastModified": modified}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, IfMatch: str | None = None, IfNoneMatch: str | None = None, **_: Any) -> dict[str, Any]:
        if self.fail_next_put:
            raise FakeClientError(self.fail_next_put.pop(0))
        found = self.objects.get((Bucket, Key))
        if IfNoneMatch == "*" and found is not None:
            raise FakeClientError("412")
        if IfMatch is not None and (found is None or found[1] != IfMatch):
            raise FakeClientError("412")
        self._clock += 1
        etag = '"' + hashlib.md5(Body).hexdigest() + '"'
        self.objects[(Bucket, Key)] = (Body, etag, datetime(2026, 12, 7, 12, 0, self._clock % 60, tzinfo=timezone.utc))
        self.puts.append(Key)
        return {"ETag": etag}


def story_row(lineage: str = "story-1", *, version: int = 1, stage: str = "published", head: bool = True, **fields: Any) -> dict[str, Any]:
    """A stored Story row as the Item stream carries it."""
    row = {"id": f"{lineage}-v{version}", "lineageId": lineage, "versionNumber": version, "type": "article", "stage": stage, "status": "draft", "title": f"Title of {lineage}",
           "bodyMarkus": "Body text.", "updatedAt": f"2026-12-0{min(version, 9)}T10:00:00Z", "versionCreatedAt": f"2026-12-0{min(version, 9)}T10:00:00Z"}
    if head:
        row["headStageKey"] = stage
    return {**row, **fields}


def reference_row(lineage: str = "ref-1", *, version: int = 1, **fields: Any) -> dict[str, Any]:
    """A stored Reference row that is current and in a feed."""
    row = {"id": f"{lineage}-v{version}", "lineageId": lineage, "versionNumber": version, "versionState": "current", "feedStateKey": "feed#pending", "corpusId": "knowledge-corpus-x",
           "title": f"Title of {lineage}", "sourceUri": f"https://example.org/{lineage}", "curationStatus": "pending", "captureState": "captured", "contentHash": "h1",
           "feedArrivalAt": "2026-12-05T10:00:00Z", "updatedAt": "2026-12-05T10:00:00Z"}
    return {**row, **fields}


def image(row: dict[str, Any]) -> dict[str, Any]:
    """A DynamoDB stream image of a plain row."""
    from boto3.dynamodb.types import TypeSerializer

    from decimal import Decimal

    serializer = TypeSerializer()
    return {key: serializer.serialize(Decimal(str(value)) if isinstance(value, float) else value) for key, value in row.items() if value is not None}


def record(table: str, old: dict | None, new: dict | None, sequence: str) -> dict[str, Any]:
    """A stream record for ``Item`` or ``Reference``: INSERT, MODIFY or REMOVE by which images are given."""
    name = "REMOVE" if new is None else ("INSERT" if old is None else "MODIFY")
    body: dict[str, Any] = {"SequenceNumber": sequence}
    if old is not None:
        body["OldImage"] = image(old)
    if new is not None:
        body["NewImage"] = image(new)
    return {"eventName": name, "eventSourceARN": f"arn:aws:dynamodb:us-east-1:000000000000:table/{table}-abc/stream/2026", "dynamodb": body}
