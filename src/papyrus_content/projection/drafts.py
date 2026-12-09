"""The reserved place a shared draft lives on a site: ``<root>drafts/<token>/`` (docs/story-share-links.md).

A link for anyone is a static page the content-actions function writes under this prefix, with its own copies of its pictures, and removes again. The prefix is reserved:
the projector's reconcile and cleanup never see it (a page there is not an orphan), no listing, feed, sitemap, search index or Markdown twin is built from it, and the only
writer is ``DraftStore``, which refuses any key outside ``<root>drafts/<token>/`` for a well-formed token. A laptop never gets a ``DraftStore``: the function builds one from its own environment.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

DRAFTS_DIRECTORY = "drafts"
DRAFT_CACHE_CONTROL = "no-store"
MAX_EDGE_PATHS = 10  # the invalidation helper turns more than this into a whole-site "/*"; a draft never asks for that (edge_invalidation.WILDCARD_THRESHOLD)
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")  # 256 bits, URL-safe
_KEY_TAIL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*$")


class DraftStoreRefused(ValueError):
    """A write or delete outside a draft's own prefix was asked for; nothing was done."""


def reserved_prefixes(root: str = "") -> tuple[str, ...]:
    """Every key prefix the projector must treat as not its own: the bucket root's and, for a site under ``urls.basePath``, the base path's."""
    return tuple(dict.fromkeys((f"{DRAFTS_DIRECTORY}/", f"{root}{DRAFTS_DIRECTORY}/")))


def is_draft_key(key: str, root: str = "") -> bool:
    return key.startswith(reserved_prefixes(root))


def draft_prefix(root: str, token: str) -> str:
    if not TOKEN_PATTERN.fullmatch(token):
        raise DraftStoreRefused("A draft's folder is named by its 43-character token.")
    return f"{root}{DRAFTS_DIRECTORY}/{token}/"


def public_path(root: str, token: str) -> str:
    return "/" + draft_prefix(root, token)


class DraftStore:
    """Writes, reads and deletes the objects of shared drafts, and nothing else in the site's bucket.

    ``s3`` is a boto3 S3 client (or a stand-in), ``invalidate`` the site's CloudFront invalidation (keys in, paths out) or None."""

    def __init__(self, s3: Any, bucket: str, root: str = "", invalidate: Callable[[list[str]], list[str]] | None = None) -> None:
        self._s3, self._bucket, self._root, self._invalidate = s3, bucket, root, invalidate

    @property
    def root(self) -> str:
        return self._root

    def _checked(self, key: str, token: str) -> str:
        prefix = draft_prefix(self._root, token)
        tail = key[len(prefix):] if key.startswith(prefix) else ""
        if not tail or ".." in tail.split("/") or not _KEY_TAIL.fullmatch(tail):
            raise DraftStoreRefused(f"{key!r} is not inside the draft folder {prefix!r}.")
        return key

    def put(self, token: str, name: str, body: bytes, content_type: str) -> str:
        key = self._checked(draft_prefix(self._root, token) + name, token)
        self._s3.put_object(Bucket=self._bucket, Key=key, Body=body, ContentType=content_type, CacheControl=DRAFT_CACHE_CONTROL)
        return key

    def keys(self, token: str) -> list[str]:
        prefix = draft_prefix(self._root, token)
        found: list[str] = []
        continuation = None
        while True:
            arguments: dict[str, Any] = {"Bucket": self._bucket, "Prefix": prefix}
            if continuation:
                arguments["ContinuationToken"] = continuation
            page = self._s3.list_objects_v2(**arguments)
            found.extend(entry["Key"] for entry in page.get("Contents", []))
            if not page.get("IsTruncated"):
                return found
            continuation = page.get("NextContinuationToken")

    def delete_all(self, token: str) -> list[str]:
        """Deletes everything under this draft's folder and invalidates those paths at the edge. Returns the keys deleted. An edge failure raises after the delete."""
        keys = self.keys(token)
        for key in keys:
            self._s3.delete_object(Bucket=self._bucket, Key=self._checked(key, token))
        self.invalidate(token, keys)
        return keys

    def invalidate(self, token: str, keys: list[str] | None = None) -> None:
        """Asks the edge to forget this draft: its page first (two paths), then as many pictures as fit under the whole-site threshold, because past that threshold
        the invalidation helper widens to ``/*``, which a draft must never cause. Everything a draft stores is ``no-store`` in any case."""
        if self._invalidate is None:
            return
        prefix = draft_prefix(self._root, token)
        keys = [f"{prefix}index.html"] + sorted(key for key in (keys if keys is not None else self.keys(token)) if key != f"{prefix}index.html")
        self._invalidate(keys[: 1 + MAX_EDGE_PATHS - 2])
