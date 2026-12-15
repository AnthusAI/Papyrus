"""Steps for features_backend/site/spime-headline-image.feature.

The site is ``PictureSite`` (features_backend/fixtures/picture_site.py), shared with image-apply-signed-in.feature: ``images apply`` runs the image function through the
hosted tools and writes the version and its MediaAsset rows in the site's DynamoDB transaction, and its media bucket keeps the copied files. The history side is the
projector's own: each version is loaded the way ``spime_source.load_public_spime`` loads a development version (``development_images`` reading the rows and the
original bytes from an S3 bucket, here moto's, holding the site's files) and rendered by ``SpimePresentation``.
"""
from __future__ import annotations

import copy
import hashlib
import os
import re
from pathlib import Path
from unittest.mock import patch

import boto3
from behave import given, then, when
from moto import mock_aws

from features_backend.fixtures.picture_site import PictureSite
from features_backend.steps.image_apply_signed_in_steps import front_matter_of, main_world, picture, rows_of, versions
from papyrus_content.tenancy import tenant_stamped_payload

BUCKET = "media-bucket"


class NoTenantClient(PictureSite):
    """The site as a client with no tenant scope sees it: like the real authoring client, it stamps a tenant only when it has one, so a row keeps the tenant it
    was given (the new Item copies its predecessor's) and gets none otherwise."""

    def _prepared_payload(self, model, record):
        return tenant_stamped_payload(model, self.tenant_id, record)

    def create_record(self, model, record):
        assert model == "Item"
        self.writes.append(("create", model, copy.deepcopy(record)))
        self.items.append(self._prepared_payload(model, copy.deepcopy(record)))

    def upsert(self, model, record):
        return super().upsert(model, self._prepared_payload(model, record))


@given("the command line saving story-1 has no tenant scope of its own")
def command_line_without_tenant(context):
    world = main_world(context)
    site = world.backend
    client = NoTenantClient("ours", tenant_id=None)
    client.items, client.media_assets, client.placer = site.items, site.media_assets, site.placer
    world.command_line = client
    assert all(row.get("tenantId") == "ours" for row in versions(world)), "the Story's versions carry the site's tenant"


@when('it saves a version whose front matter names the cover file "{name}" from a local folder')
def save_cover_from_folder(context, name):
    from papyrus_content.story_images import plan_story_images
    from papyrus_content.story_public_id import story_asset_folder
    from papyrus_content.story_reporting import save_story_version

    world = main_world(context)
    client = world.command_line
    folder = world.directory / "pictures"
    folder.mkdir(exist_ok=True)
    data = picture(11)
    (folder / name).write_bytes(data)
    latest = client.current("story-1")
    plan = plan_story_images(latest["bodyMarkus"], folder, asset_folder=story_asset_folder(latest), front_matter=f"title: Budget\nimage: {name}\n")
    assert plan.front_matter and len(plan.images) == 1, plan
    image = plan.images[0]
    # What upload_planned_images puts in the media bucket under the picture's stored path.
    client.placer.objects[image.storage_path] = (data, image.content_type, hashlib.sha256(data).hexdigest())
    world.saved_cover = (image.src_path, data)
    save_story_version(client, "story-1", front_matter_yaml=plan.front_matter, body_markus=plan.body, actor="papyrus-cli",
                       change_reason="Add the cover", media_rows=plan.media_rows)
    world.backend.media_assets = client.media_assets


@then('the new version and its cover\'s MediaAsset row both carry the Story\'s tenant "{tenant}"')
def version_and_row_carry_tenant(context, tenant):
    world = main_world(context)
    version = versions(world)[-1]
    assert front_matter_of(version).get("image") == world.saved_cover[0], front_matter_of(version)
    assert version.get("tenantId") == tenant, version.get("tenantId")
    rows = rows_of(world, version)
    assert rows and all(row.get("tenantId") == tenant for row in rows), [(row["id"], row.get("tenantId")) for row in rows]


def _load_version(client, row):
    """A development version exactly as the projector loads one for the full history."""
    from papyrus_content.projection.spimes import published_spime_version
    from papyrus_content.spime_media import development_images

    return published_spime_version({**row, "versionNumber": None}, media=development_images(client, row))


@when("a reader opens the story history entry for that version")
def open_history_entry(context):
    from papyrus_content.markus_renderer.convert import convert_text_in_process
    from papyrus_content.projection.spimes import PublicActor, PublicEvent
    from papyrus_content.projection.standard.spimes import SpimePresentation

    world = main_world(context)
    before_row, after_row = versions(world)[-2:]
    with mock_aws(), patch.dict(os.environ, {"PAPYRUS_MEDIA_BUCKET_NAME": BUCKET, "AWS_DEFAULT_REGION": "us-east-1"}):
        s3 = boto3.client("s3")
        s3.create_bucket(Bucket=BUCKET)
        for key, (data, media_type, _sha) in world.backend.placer.objects.items():
            s3.put_object(Bucket=BUCKET, Key=key, Body=data, ContentType=media_type)
        before, after = _load_version(world.backend, before_row), _load_version(world.backend, after_row)
    event = PublicEvent("revision_saved", "2026-12-11T21:51:27Z", "development-op", PublicActor("interactive"), before=before, after=after)
    presentation = SpimePresentation(lambda: None, convert_text_in_process, {}, "en", "iso", "en", "_story-history/story-1/")
    world.history = {"versions": (before, after), "entry": presentation.entry(event, detailed=True), "comparison": presentation.comparison(event)}


def _sides(world) -> dict[str, str]:
    comparison = world.history["comparison"]
    sections = dict(re.findall(r'<section class="spime-(before|after)">(.*?)</section>', comparison, re.S))
    assert set(sections) == {"before", "after"}, comparison
    return sections


def _rendition(data: bytes) -> str:
    """The reader's rendition of an original, made as spime_media makes it (same steps, same encoder), so equal text means these exact bytes."""
    import base64
    import io

    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as original:
        shown = ImageOps.exif_transpose(original).convert("RGBA")
    shown.thumbnail((960, 960), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    shown.save(output, "WEBP", method=4)
    return base64.b64encode(output.getvalue()).decode("ascii")


def _shows(side: str, data: bytes) -> bool:
    """The side shows the picture made from exactly these original bytes."""
    return _rendition(data) in re.findall(r'<img src="data:image/webp;base64,([^"]+)"', side)


@then('the entry is labeled "{label}"')
def entry_labeled(context, label):
    entry = main_world(context).history["entry"]
    summary = re.search(r"<summary>(.*?)</summary>", entry, re.S).group(1)
    assert label in summary, summary


@then('the Before side says "{text}"')
def before_says(context, text):
    side = _sides(main_world(context))["before"]
    assert text in side and "<img" not in side, side


@then('the {which} side shows the cover picture of "{alias}"')
def side_shows_candidate(context, which, alias):
    world = main_world(context)
    side = _sides(world)[which.lower()]
    assert _shows(side, world.files[alias][0]), side[:400]


@then("the After side shows the saved cover file")
def after_shows_saved_file(context):
    world = main_world(context)
    assert _shows(_sides(world)["after"], world.saved_cover[1]), _sides(world)["after"][:400]


@then('neither side says "{text}"')
def neither_side_says(context, text):
    comparison = main_world(context).history["comparison"]
    assert text not in comparison, comparison[:600]
