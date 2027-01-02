"""Where an embedded post's pictures are stored: the site's own media, through the image pipeline (docs/embedded-posts.md).

The avatar and the thumbnails of a post are written as the site's renditions (the responsive sizes ``::image`` is drawn from) in the site bucket the
pages are served from, and the original goes to the media store when the environment names one, so a later rendition rebuild finds it. The page never
asks X's image host for anything. ``None`` when this environment serves no site (a local save without a bucket)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Mapping

from .renditions import (
    PrefixedRenditionStore,
    S3RenditionStore,
    base_path_from_static_directory,
    make_renditions,
    media_key_for_source,
    settings_from_static_directory,
)

SITE_BUCKET_ENV = "PAPYRUS_SITE_BUCKET"
SITE_STATIC_DIRECTORY_ENV = "PAPYRUS_SITE_STATIC_DIR"
MEDIA_BUCKET_ENVS = ("PAPYRUS_MEDIA_BUCKET", "PAPYRUS_STORAGE_BUCKET")


def site_rehoster(environ: Mapping[str, str] | None = None, *, s3_client=None) -> Callable[[str, bytes], None] | None:
    environment = os.environ if environ is None else environ
    bucket = (environment.get(SITE_BUCKET_ENV) or "").strip()
    if not bucket:
        return None
    static = (environment.get(SITE_STATIC_DIRECTORY_ENV) or "").strip()
    static_directory = Path(static) if static else None
    settings = settings_from_static_directory(static_directory)
    if settings is None:   # the site turned images off
        return None
    store = PrefixedRenditionStore(S3RenditionStore(bucket, s3_client), base_path_from_static_directory(static_directory))
    media_bucket = next((environment[name].strip() for name in MEDIA_BUCKET_ENVS if (environment.get(name) or "").strip()), None)

    def rehost(source: str, data: bytes) -> None:
        make_renditions(settings, store, source, data)
        if media_bucket:
            client = s3_client
            if client is None:
                import boto3

                client = boto3.client("s3")
            client.put_object(Bucket=media_bucket, Key=media_key_for_source(source), Body=data)

    return rehost
