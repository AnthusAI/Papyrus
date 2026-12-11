"""Read and write the search document's shards in S3 (PPY-388a28).

A shard is gzipped JSON, ``{"schema": 1, "kind": "stories", "shard": 3, "entries": {lineageId: entry}}``. The writer changes a shard with a conditional
put (``IfMatch`` the ETag it read, ``IfNoneMatch: *`` for a new object) and, on a conflict, reads and merges again, so two writers never lose each
other's entries. The reader keeps every shard for a short time and asks S3 whether it changed (``IfNoneMatch``), so a repeat read downloads nothing.
"""
from __future__ import annotations

import gzip
import json
import logging
import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from . import BUCKET_ENV, KINDS, PREFIX, SHARDS, call_tenant, document_prefix
from .entries import SCHEMA, shard_of

STORAGE_BUCKET_ENV = "PAPYRUS_MEDIA_BUCKET_NAME"   # the site storage bucket's name in the content-actions function

LOGGER = logging.getLogger(__name__)
LOGGER.setLevel(logging.INFO)

MAX_SHARD_BYTES = 8 * 1024 * 1024   # uncompressed; a shard over it is refused so the record fails visibly
MAX_ATTEMPTS = 8
READ_TTL_SECONDS = 20.0
BUILT_FILE = "built.json"
BUILT_KEY = f"{PREFIX}{BUILT_FILE}"   # a dedicated stack's marker; a shared stack's tenant has its own under its prefix


class ShardTooLarge(RuntimeError):
    pass


def shard_key(kind: str, shard: int, prefix: str = PREFIX) -> str:
    return f"{prefix}{kind}/{shard:02d}.json.gz"


def _code(error: Exception) -> str:
    return str(((getattr(error, "response", None) or {}).get("Error") or {}).get("Code") or "")


def _is_missing(error: Exception) -> bool:
    return _code(error) in ("NoSuchKey", "404", "NotFound")


def _is_not_modified(error: Exception) -> bool:
    return _code(error) in ("304", "NotModified")


def _is_conflict(error: Exception) -> bool:
    return _code(error) in ("412", "409", "PreconditionFailed", "ConditionalRequestConflict")


def encode(kind: str, shard: int, entries: Mapping[str, Any]) -> bytes:
    raw = json.dumps({"schema": SCHEMA, "kind": kind, "shard": shard, "entries": entries}, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode("utf-8")
    if len(raw) > MAX_SHARD_BYTES:
        raise ShardTooLarge(f"search shard {kind}/{shard:02d} would be {len(raw)} bytes; the limit is {MAX_SHARD_BYTES}.")
    return gzip.compress(raw, mtime=0)


def decode(body: bytes) -> dict[str, dict]:
    document = json.loads(gzip.decompress(body))
    return dict(document.get("entries") or {})


def _stamp(entry: Mapping[str, Any]) -> tuple[int, str]:
    return int(entry.get("versionNumber") or 0), str(entry.get("updatedAt") or "")


def merge(entries: dict[str, dict], change: Mapping[str, Any]) -> bool:
    """Apply one change to a shard's entries in place; True when something changed.

    An upsert wins only when its ``(versionNumber, updatedAt)`` is at least the stored entry's, so an older event never replaces a newer one. A removal
    takes effect only while the stored entry still names the row that is going away (``removeIfRowId``); with no row named it is unconditional."""
    lineage_id, entry = change["lineageId"], change.get("entry")
    stored = entries.get(lineage_id)
    if entry is None:
        wanted = change.get("removeIfRowId")
        if stored is None or (wanted is not None and stored.get("id") != wanted):
            return False
        del entries[lineage_id]
        return True
    if stored is not None and _stamp(entry) < _stamp(stored):
        return False
    if stored == entry:
        return False
    entries[lineage_id] = entry
    return True


class SearchDocumentWriter:
    """Writes one search document: the site's on a dedicated stack, ``tenant``'s on a shared stack. The key is resolved at every read and write
    (``document_prefix``), so a shared-stack writer that names no tenant raises at its first read or write and never touches another tenant's document."""

    def __init__(self, s3: Any, bucket: str, *, sleep: Callable[[float], None] = time.sleep, rng: random.Random | None = None, tenant: str | None = None):
        self.s3, self.bucket, self._sleep, self._rng, self.tenant = s3, bucket, sleep, rng or random.Random(), tenant
        self._assert_conditional_writes()

    @property
    def prefix(self) -> str:
        return document_prefix(self.tenant)

    def for_tenant(self, tenant: str) -> "SearchDocumentWriter":
        """The same bucket and client, writing ``tenant``'s document (a shared stack's stream consumer, which serves every tenant)."""
        return SearchDocumentWriter(self.s3, self.bucket, sleep=self._sleep, rng=self._rng, tenant=tenant)

    def _assert_conditional_writes(self) -> None:
        """Fail at startup, not at the first conflict, when this boto3 cannot make a conditional put."""
        try:
            members = self.s3.meta.service_model.operation_model("PutObject").input_shape.members
        except AttributeError:
            return   # a stand-in client in a test
        if "IfMatch" not in members or "IfNoneMatch" not in members:
            raise RuntimeError("This boto3 cannot put an S3 object conditionally (IfMatch); the search document needs a newer boto3.")

    @classmethod
    def from_environment(cls, tenant: str | None = None) -> "SearchDocumentWriter":
        import boto3

        bucket = os.environ.get(BUCKET_ENV, "")
        if not bucket:
            raise RuntimeError(f"{BUCKET_ENV} is not set; the search document is not deployed to this site.")
        return cls(boto3.client("s3"), bucket, tenant=tenant)

    @classmethod
    def in_storage_bucket(cls) -> "SearchDocumentWriter":
        """The content-actions function's writer: the document lives in the site's storage bucket, which that function names once, as
        ``PAPYRUS_MEDIA_BUCKET_NAME`` (its environment is near Lambda's 4 KB cap, so it carries no second copy of the name)."""
        import boto3

        bucket = (os.environ.get(STORAGE_BUCKET_ENV) or "").strip()
        if not bucket:
            raise RuntimeError(f"{STORAGE_BUCKET_ENV} is not set; this function does not know the site's storage bucket, where the search document lives.")
        return cls(boto3.client("s3"), bucket)

    @classmethod
    def available(cls, tenant: str | None = None) -> "SearchDocumentWriter | None":
        """A writer where this process has credentials that may write the document: the deployed function (its bucket is in the environment) or an
        operator on the AWS lane. The signed-in editor lane's storage rule is read-only, so it has none. On a shared stack the document is ``tenant``'s,
        or the call's tenant's when none is named (``call_tenant``)."""
        tenant = tenant or call_tenant()
        bucket = os.environ.get(BUCKET_ENV, "")
        if not bucket:
            from ..env import storage_bucket_from_amplify_outputs
            from ..user_auth_mode import user_auth_requested

            if user_auth_requested():
                return None
            bucket = storage_bucket_from_amplify_outputs() or ""
        if not bucket:
            return None
        import boto3

        return cls(boto3.client("s3"), bucket, tenant=tenant)

    def _read(self, key: str) -> tuple[bytes | None, str | None]:
        try:
            answer = self.s3.get_object(Bucket=self.bucket, Key=key)
        except Exception as error:   # noqa: BLE001 - botocore's ClientError, told apart by its code
            if _is_missing(error):
                return None, None
            raise
        return answer["Body"].read(), answer.get("ETag")

    def _write(self, key: str, body: bytes, etag: str | None) -> None:
        condition = {"IfMatch": etag} if etag else {"IfNoneMatch": "*"}
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=body, ContentType="application/gzip", **condition)

    def _apply_shard(self, kind: str, shard: int, changes: list[Mapping[str, Any]], prefix: str) -> int:
        """Merge ``changes`` into one shard and write it. Returns how many entries changed. Retries a conflicting write after reading again."""
        key = shard_key(kind, shard, prefix)
        for attempt in range(MAX_ATTEMPTS):
            body, etag = self._read(key)
            entries = decode(body) if body is not None else {}
            changed = sum(1 for change in changes if merge(entries, change))
            if not changed:
                return 0
            try:
                self._write(key, encode(kind, shard, entries), etag)
                return changed
            except ShardTooLarge:
                raise
            except Exception as error:   # noqa: BLE001
                if not _is_conflict(error) or attempt == MAX_ATTEMPTS - 1:
                    raise
                self._sleep(self._rng.uniform(0, 0.05 * (2 ** attempt)))
        return 0

    def apply(self, kind: str, changes: list[Mapping[str, Any]]) -> dict[int, list[str]]:
        """Write ``changes`` (``{lineageId, entry | None, rowId, versionNumber, updatedAt, removeIfRowId, sequence}``), one write per shard.

        Returns the shards that failed, each with the ``sequence`` numbers of its changes, which the caller reports for a retry. The writes are idempotent."""
        prefix = self.prefix   # a shared-stack writer with no tenant raises here, before any shard is read or written
        by_shard: dict[int, list[Mapping[str, Any]]] = {}
        for change in changes:
            by_shard.setdefault(shard_of(kind, change["lineageId"]), []).append(change)
        failed: dict[int, list[str]] = {}
        for shard, group in sorted(by_shard.items()):
            try:
                self._apply_shard(kind, shard, group, prefix)
            except Exception:   # noqa: BLE001 - the shard's records are retried; the others are not held up
                LOGGER.exception("search document: shard %s/%02d failed", kind, shard)
                failed[shard] = [str(change["sequence"]) for change in group if change.get("sequence") is not None]
        return failed

    def remove(self, kind: str, lineage_id: str) -> bool:
        """Take one lineage out of its shard, whatever row the entry names. True when it was there."""
        key = shard_key(kind, shard_of(kind, lineage_id), self.prefix)
        for attempt in range(MAX_ATTEMPTS):
            body, etag = self._read(key)
            entries = decode(body) if body is not None else {}
            if lineage_id not in entries:
                return False
            del entries[lineage_id]
            try:
                self._write(key, encode(kind, shard_of(kind, lineage_id), entries), etag)
                return True
            except Exception as error:   # noqa: BLE001
                if not _is_conflict(error) or attempt == MAX_ATTEMPTS - 1:
                    raise
                self._sleep(self._rng.uniform(0, 0.05 * (2 ** attempt)))
        return False

    def stored(self, kind: str, shard: int) -> dict[str, dict]:
        """The entries a shard holds now (for the rebuild's preview and for tests)."""
        body, _ = self._read(shard_key(kind, shard, self.prefix))
        return decode(body) if body is not None else {}

    def is_built(self) -> bool:
        """Whether the rebuild's marker is there: one read, no scan."""
        body, _ = self._read(f"{self.prefix}{BUILT_FILE}")
        return body is not None

    def write_built_marker(self, counts: Mapping[str, int], *, by: str = "rebuild") -> None:
        marker = {"schema": SCHEMA, "builtAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"), "counts": dict(counts), "by": by}
        self.s3.put_object(Bucket=self.bucket, Key=f"{self.prefix}{BUILT_FILE}", Body=json.dumps(marker).encode("utf-8"), ContentType="application/json")


class _Cached:
    __slots__ = ("etag", "entries", "modified")

    def __init__(self, etag: str | None, entries: dict[str, dict], modified: Any):
        self.etag, self.entries, self.modified = etag, entries, modified


class SearchDocumentReader:
    """Every entry of a kind, kept for ``ttl`` seconds. After that each shard is asked for again with ``IfNoneMatch``, and a shard that did not change
    costs a 304 and no download."""

    def __init__(self, s3: Any, bucket: str, ttl: float = READ_TTL_SECONDS, clock: Callable[[], float] = time.monotonic, tenant: str | None = None):
        self.s3, self.bucket, self.ttl, self._clock, self.tenant = s3, bucket, ttl, clock, tenant
        self._shards: dict[str, dict[int, _Cached]] = {}
        self._flat: dict[str, list[dict]] = {}
        self._loaded: dict[str, float] = {}
        self._built: tuple[float, dict | None] | None = None
        self._lock = threading.Lock()

    @property
    def prefix(self) -> str:
        """The document this reader reads (``document_prefix``): a shared-stack reader that names no tenant raises at its first read."""
        return document_prefix(self.tenant)

    def _fetch(self, kind: str, shard: int) -> tuple[int, _Cached | None]:
        """One shard: the cached copy when S3 says it did not change (None), else the new one. A missing shard is empty."""
        cached = (self._shards.get(kind) or {}).get(shard)
        extra = {"IfNoneMatch": cached.etag} if cached and cached.etag else {}
        try:
            answer = self.s3.get_object(Bucket=self.bucket, Key=shard_key(kind, shard, self.prefix), **extra)
        except Exception as error:   # noqa: BLE001
            if _is_not_modified(error):
                return shard, None
            if _is_missing(error):
                return shard, _Cached(None, {}, None)
            raise
        return shard, _Cached(answer.get("ETag"), decode(answer["Body"].read()), answer.get("LastModified"))

    def entries(self, kind: str) -> list[dict]:
        with self._lock:
            now = self._clock()
            if kind in self._flat and now - self._loaded[kind] < self.ttl:
                return self._flat[kind]
            held = self._shards.setdefault(kind, {})
            with ThreadPoolExecutor(min(16, SHARDS[kind])) as pool:
                fetched = list(pool.map(lambda shard: self._fetch(kind, shard), range(SHARDS[kind])))
            changed = False
            for shard, found in fetched:
                if found is not None:
                    held[shard] = found
                    changed = True
            if changed or kind not in self._flat:
                self._flat[kind] = [entry for shard in sorted(held) for entry in held[shard].entries.values()]
            self._loaded[kind] = now
            return self._flat[kind]

    def built(self) -> dict | None:
        """The marker the rebuild writes, or None when the document was never built. Kept for the same time as the shards."""
        with self._lock:
            now = self._clock()
            if self._built is not None and now - self._built[0] < self.ttl and self._built[1] is not None:
                return self._built[1]
            try:
                marker = json.loads(self.s3.get_object(Bucket=self.bucket, Key=f"{self.prefix}{BUILT_FILE}")["Body"].read())
            except Exception as error:   # noqa: BLE001
                if not _is_missing(error):
                    raise
                marker = None
            self._built = (now, marker if isinstance(marker, dict) else None)
            return self._built[1]

    def document_updated_at(self, kind: str) -> str | None:
        """When the newest shard of this kind was written (an ISO time), from what the last read saw."""
        self.entries(kind)
        stamps = [cached.modified for cached in (self._shards.get(kind) or {}).values() if cached.modified is not None]
        if not stamps:
            return None
        newest = max(stamps)
        if isinstance(newest, datetime):
            return newest.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        return str(newest)

    def forget(self, kind: str, lineage_id: str) -> None:
        """Drop one lineage from what this reader holds, so a removal is seen before the next refresh."""
        with self._lock:
            held = (self._shards.get(kind) or {}).get(shard_of(kind, lineage_id))
            if held is not None and lineage_id in held.entries:
                del held.entries[lineage_id]
                self._flat[kind] = [entry for shard in sorted(self._shards[kind]) for entry in self._shards[kind][shard].entries.values()]


_READERS: dict[tuple[str, str | None], SearchDocumentReader] = {}


def reader_from_environment() -> SearchDocumentReader | None:
    """The tools function's reader, held for the life of the container; None when the site has no search document bucket. On a shared stack it is the
    reader of the call's tenant's document (``call_tenant``), one per tenant the container has served, so one tenant's cached shards never answer another."""
    bucket = os.environ.get(BUCKET_ENV, "")
    if not bucket:
        return None
    key = (bucket, call_tenant())
    if key not in _READERS:
        import boto3

        _READERS[key] = SearchDocumentReader(boto3.client("s3"), bucket, tenant=key[1])
    return _READERS[key]


def reader_for_cli() -> SearchDocumentReader:
    """The command line's reader: the site's storage bucket, read with the signed-in person's identity-pool credentials (or AWS credentials on the operator lane)."""
    from ..env import storage_bucket_from_amplify_outputs
    from ..user_auth_mode import user_auth_requested

    from ..tenancy import configured_tenant_id, is_shared_stack

    bucket = os.environ.get(BUCKET_ENV, "") or storage_bucket_from_amplify_outputs() or ""
    if not bucket:
        from ..command_runner import Unavailable

        raise Unavailable("This site's storage bucket is not known here; sign in to the site with papyrus login.")
    tenant = configured_tenant_id() if is_shared_stack() else None   # the command line's tenant (--tenant, PAPYRUS_TENANT_ID or the site's own)
    if user_auth_requested():
        from ..story_images import user_lane_s3_client

        return _AccessChecked(SearchDocumentReader(user_lane_s3_client(), bucket, tenant=tenant))
    import boto3

    return _AccessChecked(SearchDocumentReader(boto3.client("s3"), bucket, tenant=tenant))


class _AccessChecked:
    """Turns S3's refusal into the sentence a person should read."""

    def __init__(self, reader: SearchDocumentReader):
        self._reader = reader

    def __getattr__(self, name: str) -> Any:
        target = getattr(self._reader, name)
        if not callable(target):
            return target

        def call(*args: Any, **kwargs: Any) -> Any:
            try:
                return target(*args, **kwargs)
            except Exception as error:   # noqa: BLE001
                if _code(error) in ("AccessDenied", "403", "Forbidden"):
                    from ..command_runner import ToolForbidden

                    raise ToolForbidden("Finding Stories and References is for editors and admins.") from None
                raise
        return call
