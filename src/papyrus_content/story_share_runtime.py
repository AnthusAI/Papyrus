"""Builds the static draft pages of a site from the function's own environment (docs/story-share-links.md).

Only the content-actions function calls this: it holds the site bucket, the media bucket, the CloudFront invalidation and the projection lease. A laptop has none of those through
this path, so a shared draft is never written from one.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from .projection.drafts import DraftStore
from .projection.runtime import SITE_BUCKET_ENV, context_from_environment
from .story_share_pages import DraftPages

MEDIA_BUCKET_ENV = "PAPYRUS_MEDIA_BUCKET_NAME"


def _reader(s3: Any, bucket: str):
    def fetch(key: str):
        if not bucket or not key:
            return None
        try:
            found = s3.get_object(Bucket=bucket, Key=key)
        except Exception as error:  # noqa: BLE001 - only "not there" is an expected answer
            if str(getattr(error, "response", {}).get("Error", {}).get("Code", "")) in ("NoSuchKey", "404", "NotFound", "AccessDenied", "403"):
                return None
            raise
        return found["Body"].read(), str(found.get("ContentType") or "application/octet-stream")

    return fetch


def draft_pages_from_environment(client: Any, environ: Mapping[str, str] | None = None, *, s3_client: Any = None, context: Any = None):
    """``(context, pages)``: the projection context (for the lease) and the draft pages writer. Raises ValueError when the site has no s3-projection publication."""
    environment = os.environ if environ is None else environ
    context = context or context_from_environment(client, environment)
    if s3_client is None:
        import boto3

        s3_client = boto3.client("s3")
    bucket = (environment.get(SITE_BUCKET_ENV) or "").strip()
    root = getattr(getattr(context.projector, "policy", None), "root", "")
    store = DraftStore(s3_client, bucket, root, context.invalidate)
    pages = DraftPages(
        client, context.projector, store,
        fetch_site=_reader(s3_client, bucket), fetch_media=_reader(s3_client, (environment.get(MEDIA_BUCKET_ENV) or "").strip()),
        site_index=context.source.site_index,
    )
    return context, pages
