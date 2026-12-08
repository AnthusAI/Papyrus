from types import SimpleNamespace
from unittest.mock import MagicMock

from behave import given, when, then
from papyrus_content.projection.source import PublishedContentSource


@given("a published story with a cross-publication version reference in its correction")
def spime_bad_ref(context):
    context.spime_cms = MagicMock()
    context.spime_cms.tenant_id = "north"
    base = {"tenantId": "north", "lineageId": "local", "type": "article", "status": "published",
            "publishedAt": "2026-12-03T15:00:00Z", "versionPublishedAt": "2026-12-05T15:00:00Z",
            "language": "en", "languageGroupId": "local", "headline": "The correction", "versionNumber": 3}
    from papyrus_content.publishing import published_item_id_for
    context.spime_source_rows = {
        ("EditorialCheckSettings", "settings"): {"spimesRolloutAt": "2026-12-01T00:00:00Z"},
        ("Item", "version-3"): {**base, "id": "version-3"},
        ("Item", "foreign"): {**base, "id": "foreign", "tenantId": "south", "bodyMarkus": "confidential"},
        ("PublishedItem", published_item_id_for("local")): {**base, "itemLineageId": "local", "sourceItemId": "version-3"},
    }
    context.spime_cms.get_record.side_effect = lambda model, key: context.spime_source_rows.get((model, key))
    context.spime_cms.graphql.return_value = {"storyActivityPage": {"items": [{
        "kind": "correction", "operationId": "fix-3", "visibility": "public", "occurredAt": base["versionPublishedAt"],
        "previousPublishedVersionId": "foreign", "publishedVersionId": "version-3", "affectedVersionNumbers": [12],
    }], "cursor": None}}
    context.spime_source = PublishedContentSource(context.spime_cms)
    context.spime_summary = SimpleNamespace(lineage_id="local", item_id="version-3", published_at=base["publishedAt"], type="article")


@when("the CMS projection loads the story's public spime")
def load_spime_source(context):
    context.spime_view = context.spime_source.load_spime(context.spime_summary)


@then("both unverified comparisons and their version labels are withheld")
def assert_scoped_spime(context):
    event = context.spime_view.events[0]
    assert event.after is None and event.before is None and event.affected_versions == ()
    assert all(call.args != ("Item", "foreign") for call in context.spime_cms.get_record.call_args_list)


@then("a withdrawn story no longer has a public spime")
def assert_withdrawn_spime(context):
    from papyrus_content.publishing import published_item_id_for
    del context.spime_source_rows[("PublishedItem", published_item_id_for("local"))]
    assert context.spime_source.load_spime(context.spime_summary) is None


@given("a story with a stored photo and an active spime rollout")
def retained_photo(context):
    import hashlib
    import io
    import os
    from contextlib import ExitStack
    from unittest.mock import patch

    import boto3
    from moto import mock_aws
    from PIL import Image

    from procedures.newsroom.tests.fake_client import FakeAuthoringClient
    stack = ExitStack()
    context.add_cleanup(stack.close)
    stack.enter_context(mock_aws())
    bucket = "spime-pictures"
    stack.enter_context(patch.dict(os.environ, {"AWS_DEFAULT_REGION": "us-east-1", "PAPYRUS_MEDIA_BUCKET_NAME": bucket}))
    context.spime_s3 = boto3.client("s3", region_name="us-east-1")
    context.spime_s3.create_bucket(Bucket=bucket)
    content = io.BytesIO()
    Image.new("RGB", (16, 16), "red").save(content, "PNG")
    context.photo_source = "assets/story/photo.png"
    context.spime_s3.put_object(Bucket=bucket, Key="media/" + context.photo_source, Body=content.getvalue())
    context.archive_client = FakeAuthoringClient()
    context.archive_client.create_record("EditorialCheckSettings", {"id": "settings", "spimesRolloutAt": "2026-12-01T00:00:00Z"})
    context.archive_client.create_record("Item", {"id": "local-v1", "type": "article", "lineageId": "local", "versionState": "current",
                                          "versionNumber": 1, "language": "en", "languageGroupId": "local",
                                          "title": "A picture", "slug": "local", "status": "draft", "contentHash": "version-content",
                                          "bodyMarkus": f'::image{{src="{context.photo_source}" alt="Red square"}}',
                                          "metadata": {"frontMatterYaml": "title: A picture\nimage: " + context.photo_source}})
    context.archive_client.create_record("MediaAsset", {"id": "media-pic", "itemId": "local-v1", "type": "image", "role":"body",
                                         "sortKey": "1", "alt": "Red square", "storagePath": "media/" + context.photo_source,
                                         "metadata": {"srcPath": context.photo_source, "sha256": hashlib.sha256(content.getvalue()).hexdigest()}})


@when("the newsroom publishes its version and the source image bytes are replaced")
def publish_archive(context):
    from papyrus_content.publishing import publish_item
    publish_item(context.archive_client, "local-v1", actor="Editor", now="2026-12-05T00:00:00.000Z")
    context.spime_s3.put_object(Bucket="spime-pictures", Key="media/" + context.photo_source, Body=b"changed")


@then("the published version's spime still renders the original photo from private storage")
def read_archive(context):
    import base64
    import io
    from PIL import Image
    from papyrus_content.spime_media import retained_images
    row = context.archive_client.get_record("Item", "local-v1")
    image = retained_images(row)[context.photo_source]
    assert image.url.startswith("data:image/webp;base64,")
    with Image.open(io.BytesIO(base64.b64decode(image.url.split(",", 1)[1]))) as picture:
        red, green, blue = picture.convert("RGB").getpixel((0, 0))
        assert red > 200 and green < 30 and blue < 30
    assert len(context.spime_s3.list_objects_v2(Bucket="spime-pictures", Prefix="newsroom/spimes/")["Contents"]) == 1


@given("a legacy snapshot with an editorial number and a mutable copy of its story")
def unnumbered_source(context):
    import hashlib
    import json
    from contextlib import ExitStack
    from unittest.mock import patch

    import boto3
    from moto import mock_aws
    from papyrus_content.spime_snapshots import _key

    spime_bad_ref(context)
    stack = ExitStack()
    context.add_cleanup(stack.close)
    stack.enter_context(mock_aws())
    stack.enter_context(patch.dict("os.environ", {"AWS_DEFAULT_REGION": "us-east-1", "PAPYRUS_STORY_ACTIVITY_TABLE": "",
                                                 "PAPYRUS_MEDIA_BUCKET_NAME": "legacy-archive"}))
    s3 = boto3.client("s3")
    s3.create_bucket(Bucket="legacy-archive")
    source = context.spime_source_rows[("Item", "version-3")]
    source.update(versionNumber=12, bodyMarkus="A later private draft.")
    old = {"number": 12, "title": "Budget", "body": "Exactly as it appeared.", "cover": "", "deck": "", "coverDark": "", "media": {}}
    archive = json.dumps(old).encode()
    digest = hashlib.sha256(archive).hexdigest()
    s3.put_object(Bucket="legacy-archive", Key=_key("north", "local", "version-3", digest), Body=archive)
    event = context.spime_cms.graphql.return_value["storyActivityPage"]["items"][0]
    event.update(previousPublishedVersionId="foreign", publishedSnapshotId=digest, previousSnapshotId=digest)


@when("the CMS prepares the older comparison from its retained bytes")
def older_comparison(context):
    load_spime_source(context)


@then("the original words are available without an editorial version label")
def verify_older_snapshot(context):
    event = context.spime_view.events[0]
    assert event.after.body_markus == "Exactly as it appeared." and event.after.number is None
    assert event.before is None and not event.affected_versions
