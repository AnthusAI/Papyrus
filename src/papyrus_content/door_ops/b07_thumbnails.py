"""Work item B07 on the staff door: fetching one video's thumbnail and keeping our own copy, for a hosted call that has no connection or storage right of its own.

The caller names a video, never a picture: the picture's address is built from the video id or asked of the platform's own oEmbed endpoint, and every request goes through the
one safe fetch. The function may only put an object in the folder of these copies, and the object's name is made here from the Reference's lineage and the picture's own hash.
It cannot read the Reference, so it records nothing on it: the caller does that with its own token, through ``correctReferenceCapture``.

A platform may refuse a cloud address. That is never read as "this video has no thumbnail": only a missing picture or a stand-in is, and everything else answers ``not_reachable``.
"""
from __future__ import annotations

import os
from typing import Any

from ..images.safe_fetch import FetchRefused, HostAnsweredWithStatus, SafeFetcher
from ..reference_thumbnails import MAXIMUM_BYTES, NoThumbnail, Response, Thumbnail, Unreachable, checked_thumbnail, media_key, none_request, platform_of, stored_request, thumbnail_address
from ..share_image_check import dimensions, sniff_format
from .door import AUDIT_BUCKET_ENVIRONMENT_VARIABLE, EDITOR, STAFF_DOOR, DeclaredGrant, DoorCall, DoorOperation, DoorRefusal, TextField

OPERATION = "reference.capture_thumbnail"
NOT_REACHABLE = "not_reachable"
MISSING_STATUSES = (404, 410)
SECONDS_FOR_ONE_FETCH = 8.0
SECONDS_FOR_ONE_READ = 4.0
OEMBED_ACCEPT_HEADER = "application/json"


def safe_fetcher() -> SafeFetcher:
    return SafeFetcher(max_bytes=MAXIMUM_BYTES, socket_seconds=SECONDS_FOR_ONE_READ, deadline_seconds=SECONDS_FOR_ONE_FETCH)


def put_in_site_bucket(key: str, body: bytes, media_type: str, sha256: str) -> None:
    import boto3

    boto3.client("s3").put_object(Bucket=os.environ[AUDIT_BUCKET_ENVIRONMENT_VARIABLE], Key=key, Body=body, ContentType=media_type, Metadata={"sha256": sha256})


def fetch_video_thumbnail(video_address: str, platform: str, fetcher: Any) -> Thumbnail:
    def refused_by_platform(error: FetchRefused) -> Unreachable:
        answered = f"answered {error.status}" if isinstance(error, HostAnsweredWithStatus) else "could not be fetched from"
        return Unreachable(f"{platform} {answered} (asked by the site's server)")

    def ask_oembed(address: str) -> Response:
        try:
            body, _final_address = fetcher.fetch_bytes(address, accept=OEMBED_ACCEPT_HEADER)
            return Response(200, OEMBED_ACCEPT_HEADER, body)
        except FetchRefused as error:
            if isinstance(error, HostAnsweredWithStatus) and error.status in MISSING_STATUSES:
                return Response(error.status, "", b"")
            raise refused_by_platform(error) from None

    _platform, picture_address = thumbnail_address(video_address, ask_oembed)
    try:
        picture = fetcher.fetch(picture_address)
    except FetchRefused as error:
        if isinstance(error, HostAnsweredWithStatus) and error.status in MISSING_STATUSES:
            raise NoThumbnail(f"{platform} answered {error.status} for the picture") from None
        raise refused_by_platform(error) from None
    picture_format = sniff_format(picture.data)
    size = dimensions(picture.data, picture_format)
    if size is None:
        raise Unreachable(f"{platform} sent a picture whose size cannot be read")
    return checked_thumbnail(picture.data, (picture_format or "").upper(), *size, platform, picture_address)


def capture_thumbnail(call: DoorCall) -> dict[str, Any]:
    video_address = call.input["videoAddress"]
    platform = platform_of(video_address)
    if platform is None:
        raise DoorRefusal("not_a_video", "The address is not a video on a known platform.")
    try:
        thumbnail = fetch_video_thumbnail(video_address, platform, safe_fetcher())
    except NoThumbnail as reason:
        return none_request(str(reason))
    except Unreachable as reason:
        raise DoorRefusal(NOT_REACHABLE, str(reason)) from None
    request = stored_request({"id": call.input["lineageId"]}, thumbnail)
    put_in_site_bucket(media_key(request["path"]), thumbnail.data, thumbnail.media_type, thumbnail.sha256)
    return request


OPERATIONS = (
    DoorOperation(
        name=OPERATION,
        door=STAFF_DOOR,
        summary="Fetch one video Reference's thumbnail and keep the site's own copy.",
        handler=capture_thumbnail,
        input_rule={"lineageId": TextField(required=True, max_length=300), "videoAddress": TextField(required=True, max_length=2000)},
        least_role=EDITOR,
        grants=(DeclaredGrant("s3:PutObject", "reference-thumbnails"),),
    ),
)
