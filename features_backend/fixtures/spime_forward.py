"""Build a forward-only, private QA capture from local authoring, DynamoDB Streams and S3.

PYTHONPATH=src:. python -m features_backend.fixtures.spime_forward --output /tmp/papyrus-spime-forward
"""

from __future__ import annotations

import argparse
import base64
from contextlib import ExitStack
from datetime import datetime
from importlib.util import module_from_spec, spec_from_file_location
from itertools import count
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

import boto3
from moto import mock_aws
from moto.moto_api._internal import mock_random
from PIL import Image, ImageDraw, ImageFont
import yaml

from papyrus_content.localize.dispatch import decode_image
from papyrus_content.markus_renderer.convert import convert_text_in_process
from papyrus_content.projection.standard.spimes import SpimePresentation
from papyrus_content.media_store import S3MediaStore
from papyrus_content.newsroom_process import procedure_from_document
from papyrus_content.projection.source import PublishedContentSource
from papyrus_content.publishing import ItemFields, PublishError, publish_item, save_item
from papyrus_content.review_requests import answer_review
from papyrus_content.spime_editorial_sources import capture
from papyrus_content.spime_item_feed import capture_item_activity
from papyrus_content.spime_publication import PublicationActivity
from papyrus_content.spime_query import _JsonDeserializer
from papyrus_content.spime_snapshots import load_snapshot
from papyrus_content.story_operations import _encode
from papyrus_content.story_operations_test import Site
from papyrus_content.story_provenance import editing_as, verified_declaration
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

SLUG = "reading-the-calibration-chart"
LINEAGE = "calibration-bench"
BUCKET = "local-calibration-media"
TITLE = "Reading the calibration chart"
SENTINEL = "CALIBRATION-PRIVATE-37"
INITIAL = "An optical sensor on the test bench recorded a slow rise in temperature during warm-up."
REVISED = INITIAL + "\n\nAt the one-minute mark the probe read 22 °C. By minute five, it had reached 26 °C."
AGENT = {
    "actorKind": "agent",
    "executionMode": "interactive",
    "agentVendor": "Local QA",
    "agentProduct": "Bench notebook",
    "modelName": "Calibration assistant",
    "modelVersionStatus": "unavailable",
}


def instant(minute):
    day = {0: 1, 1: 1, 5: 1, 8: 2, 10: 2, 13: 3, 15: 3, 18: 4, 20: 4, 23: 5, 25: 5, 28: 7, 30: 7, 33: 8}[minute]
    return f"2026-12-{day:02}T09:{minute:02}:00Z"


def chart(path, include_reference):
    image = Image.new("RGB", (720, 360), "white")
    draw = ImageDraw.Draw(image)
    draw.text((32, 16), "Sensor warm-up", font=ImageFont.load_default(size=30), fill="#182a38")
    draw.text((32, 59), "Temperature (°C)", font=ImageFont.load_default(size=16), fill="#243540")
    for tick in range(20, 29, 2):
        y = 286 - (tick - 20) * 24
        draw.line((80, y, 658, y), fill="#d4dce0")
        draw.text((42, y - 8), str(tick), fill="#243540", font=ImageFont.load_default(size=16))
    for minute in range(1, 6):
        x = 100 + (minute - 1) * 132
        draw.text((x, 297), str(minute), fill="#243540", font=ImageFont.load_default(size=16))
    draw.text((280, 322), "Elapsed minutes", fill="#243540", font=ImageFont.load_default(size=18))
    series = [([22, 23, 24, 25, 26], "#915023", "Probe")]
    if include_reference:
        series.append(([21, 21, 21, 21, 21], "#21566b", "Reference"))
    for readings, color, label in series:
        points = [(100 + i * 132, 286 - (temp - 20) * 24) for i, temp in enumerate(readings)]
        draw.line(points, fill=color, width=4)
        for x, y in points:
            draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=color)
        draw.text((points[-1][0] + 12, points[-1][1] - 10), label, fill=color, font=ImageFont.load_default(size=16))
    image.save(path, "PNG")


class Newsroom(Site):
    """The fixture's GraphQL storage adapter mirrors committed Item/MediaAsset rows into real local DynamoDB streams."""

    def __init__(self, db, streams):
        super().__init__()
        self.db, self.streams, self.iterators = db, streams, {}
        self.at = instant(0)
        for table, keys in (
            ("History", ("storyKey", "eventKey")),
            ("Published", ("id",)),
            ("Item", ("id",)),
            ("MediaAsset", ("id",)),
        ):
            streamed = table in ("Item", "MediaAsset")
            result = db.create_table(
                TableName=table,
                BillingMode="PAY_PER_REQUEST",
                KeySchema=[{"AttributeName": key, "KeyType": "HASH" if i == 0 else "RANGE"} for i, key in enumerate(keys)],
                AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"} for key in keys],
                **({"StreamSpecification": {"StreamEnabled": True, "StreamViewType": "NEW_AND_OLD_IMAGES"}} if streamed else {}),
            )
            if streamed:
                arn = result["TableDescription"]["LatestStreamArn"]
                (shard,) = streams.describe_stream(StreamArn=arn)["StreamDescription"]["Shards"]
                self.iterators[table] = streams.get_shard_iterator(
                    StreamArn=arn, ShardId=shard["ShardId"], ShardIteratorType="TRIM_HORIZON"
                )["ShardIterator"]
        self._papyrus_story_procedure = (time.monotonic(), procedure_from_document({"steps": [{"key": "publish"}]}))

    def mirror(self, model, key):
        if model in self.iterators:
            row = super().get_record(model, key)
            self.db.put_item(TableName=model, Item=_encode({k: v for k, v in row.items() if v is not None}))

    def create_record(self, model, row):
        super().create_record(model, row)
        self.mirror(model, row["id"])

    def upsert(self, model, row):
        result = super().upsert(model, row)
        self.mirror(model, row["id"])
        return result

    def update_record(self, model, row):
        super().update_record(model, row)
        self.mirror(model, row["id"])

    def get_record(self, model, key):
        if model != "PublishedItem":
            return super().get_record(model, key)
        row = self.db.get_item(TableName="Published", Key={"id": {"S": key}}, ConsistentRead=True).get("Item")
        return {k: _JsonDeserializer().deserialize(v) for k, v in row.items()} if row else None

    def consume_streams(self):
        for model, iterator in self.iterators.items():
            while True:
                page = self.streams.get_records(ShardIterator=iterator)
                iterator = page["NextShardIterator"]
                for record in page["Records"]:
                    image = record["dynamodb"]
                    # boto3 returns a datetime; the Lambda event adapter delivers a numeric epoch.
                    image["ApproximateCreationDateTime"] = datetime.fromisoformat(self.at).timestamp()
                    if model == "Item":
                        capture_item_activity(
                            record,
                            decode_image(image.get("OldImage")),
                            decode_image(image.get("NewImage")),
                            tenant_id=self.tenant_id,
                            table="History",
                            db=self.db,
                        )
                    else:
                        capture(
                            record,
                            model,
                            tenant_id=self.tenant_id,
                            thread_of=None,
                            item_of=lambda key: self.get_record("Item", key),
                            dynamo=self.db,
                            activity_table="History",
                            trusted_at=self.at,
                        )
                if len(page["Records"]) < 1000:
                    break
            self.iterators[model] = iterator


def staff_rows(handler):
    cursor = None
    rows = []
    while True:
        page = handler.handler(
            {
                "fieldName": "storyActivityPage",
                "arguments": {"lineageId": LINEAGE, "limit": 2, "cursor": cursor},
                "identity": {
                    "issuer": "https://newsroom.test",
                    "sub": SENTINEL,
                    "claims": {"sub": SENTINEL, "cognito:groups": ["editor"], "aud": "web"},
                },
            }
        )
        rows.extend(page["items"])
        cursor = page["cursor"]
        if not cursor:
            return rows


def export_snapshots(client, events, directory):
    versions = {}
    for event in events:
        for ref, snapshot in (
            ("publishedVersionId", "publishedSnapshotId"),
            ("previousPublishedVersionId", "previousSnapshotId"),
        ):
            key = (event.get(ref), event.get(snapshot))
            if None in key or key in versions:
                continue
            view = load_snapshot(client.tenant_id, LINEAGE, *key)
            assert view, key
            media = {}
            for source, image in view.media.items():
                filename = f"retained/{image.asset_id}.webp"
                target = directory / filename
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(base64.b64decode(image.url.split(",", 1)[1], validate=True))
                media[source] = {"file": filename, "assetId": image.asset_id}
            versions[key] = {
                "versionId": key[0],
                "snapshotId": key[1],
                "number": view.number,
                "title": view.title,
                "bodyMarkus": view.body_markus,
                "byline": view.byline,
                "section": view.section,
                "tags": view.tags,
                "cover": view.cover_src,
                "coverDark": view.cover_dark_src,
                "deck": view.deck,
                "media": media,
            }
    return sorted(versions.values(), key=lambda view: view["number"])


def staff_report(data):
    story = data["story"]
    lines = [
        "Private local QA record",
        story["title"],
        f"Story {story['lineageId']} · {story['versionNumber']} published versions",
        f"Coverage began {story['rolloutAt']} · First published {story['publishedAt']}",
        "",
        "Editorial checkpoints, December 2026, UTC",
        "Date and time       Staff   Public   Reader Updated       Action",
    ]
    for step in data["checkpoints"]:
        updated = step["readerUpdatedAt"][:16].replace("T", " ") if step["readerUpdatedAt"] else "—"
        lines.append(
            f"{step['at'][:16].replace('T', ' ')}  {step['staffEvents']:>5}   {step['publicEvents']:>6}   {updated:<18}   {step['step']}"
        )
    lines.extend(
        ["", "Private staff query, newest events first", "Date and time       Visibility  Event                    Source"]
    )
    for row in data["events"]:
        lines.append(f"{row['occurredAt'][:16].replace('T', ' ')}  {row['visibility']:<10}  {row['kind']:<23}  {row['sourceId']}")
    lines.extend(["", "Private working copies", "staff/unpublished-draft.md", "staff/probe.png", "staff/probe-reference.png"])
    return "\n".join(lines) + "\n"


def save_draft(client, media, lineage, *, expected, body, reason, author, front_matter, images=None):
    """The next draft as the newsroom editor's Insert image leaves it: each picture the body names from ``images`` in the media bucket, its MediaAsset rows on the new version, and the
    body pointing at the stored paths. This builds the capture's history; it is not a command, so it writes straight to the local emulator."""
    from papyrus_content.story_images import existing_assets, plan_story_images, upload_planned_images
    from papyrus_content.story_reporting import current_story_version, save_story_version, story_versions

    latest = current_story_version(client, lineage)
    assert latest["id"] == expected, (latest["id"], expected)
    plan = None
    if images:
        stored = [row for version in story_versions(client, lineage) for row in client.list_by_index("mediaAssetsByItemAndSortKey", version["id"])]
        plan = plan_story_images(body, Path(images), slug=latest["slug"], existing=existing_assets(stored), front_matter=front_matter)
        plan.retain_uploaders(stored)
        body = plan.body
        front_matter = plan.front_matter if plan.front_matter is not None else front_matter
        upload_planned_images(plan, media)
    record = save_story_version(client, lineage, front_matter_yaml=front_matter, body_markus=body, actor=author, change_reason=reason,
                                media_rows=plan.media_rows if plan is not None else None)
    return {"versionId": record["id"]}


def generate(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        stack.enter_context(
            patch.dict(
                "os.environ",
                {
                    TENANCY_MODE_ENVIRONMENT_VARIABLE: "dedicated",
                    "PAPYRUS_TENANT_ID": "",
                    "AWS_DEFAULT_REGION": "us-east-1",
                    "AWS_ACCESS_KEY_ID": "testing",
                    "AWS_SECRET_ACCESS_KEY": "testing",
                    "PAPYRUS_MEDIA_BUCKET_NAME": BUCKET,
                    "PAPYRUS_PUBLISHED_ITEM_TABLE": "Published",
                    "PAPYRUS_STORY_ACTIVITY_TABLE": "History",
                    "PAPYRUS_USER_POOL_ISSUER": "https://newsroom.test",
                    "CURATION_WEB_CLIENT_ID": "web",
                },
                clear=True,
            )
        )
        stack.enter_context(mock_aws())
        # Seed the emulator so a native DynamoDB Streams event ID is repeatable as well.
        stack.callback(mock_random.setstate, mock_random.getstate())
        mock_random.seed(37)
        s3 = boto3.client("s3")
        s3.create_bucket(Bucket=BUCKET)
        client = Newsroom(boto3.client("dynamodb"), boto3.client("dynamodbstreams"))
        handler_path = Path(__file__).resolve().parents[2] / "amplify/functions/content-actions/handler.py"
        spec = spec_from_file_location("calibration_editor", handler_path)
        handler = module_from_spec(spec)
        spec.loader.exec_module(handler)
        counter = count()

        def next_id():
            return uuid5(NAMESPACE_URL, f"papyrus-qa-calibration/{next(counter)}")

        stack.enter_context(patch("papyrus_content.spime_publication.uuid4", side_effect=next_id))
        # Isolate optional post-save checks from external services. Actual media and publish checks run.
        media = S3MediaStore(BUCKET, client=s3)
        stack.enter_context(
            patch("papyrus_content.editorial_commands.check_saved_version_best_effort", return_value={"skipped": "offline QA"})
        )
        stack.enter_context(patch("papyrus_content.story_reporting.utc_now_iso", side_effect=lambda: client.at))
        stack.enter_context(patch("papyrus_content.story_checklist.utc_now", side_effect=lambda: client.at))
        client.create_record("EditorialCheckSettings", {"id": "settings", "spimesRolloutAt": instant(0)})
        fixture_actor = verified_declaration(AGENT, lane="mcp-session", subject=SENTINEL, client=client)
        person = verified_declaration(None, lane="newsroom-session", subject=SENTINEL, client=client)
        source = PublishedContentSource(client)
        front = {
            "title": TITLE,
            "author": "Bench team",
            "dek": "What five minutes of measurements reveal about a warming sensor.",
        }
        source_files = Path(stack.enter_context(TemporaryDirectory()))
        chart(source_files / "probe.png", False)
        chart(source_files / "probe-reference.png", True)
        client.at = instant(1)
        with editing_as(person), patch("uuid.uuid4", side_effect=next_id):
            head = save_item(
                client,
                ItemFields("article", SLUG, "articles", yaml.safe_dump(front), INITIAL, [], id=LINEAGE),
                actor="Bench team",
                now=client.at,
            )["id"]
        client.consume_streams()
        live = None
        checkpoints = []

        def publish(minute, actor):
            nonlocal live
            client.at = instant(minute)

            def attempt():
                with editing_as(actor):
                    return publish_item(
                        client,
                        head,
                        actor="Bench team",
                        now=client.at,
                        publication_activity=PublicationActivity.for_site(client),
                    )

            try:
                result = attempt()
            except PublishError as error:
                # The agent's change to the live story waits for a person (publish_gate.py): the editor approves it, and the agent publishes it.
                assert error.code == "approval-required" and actor is fixture_actor, error
                with editing_as(person):
                    answer_review(client, error.details["reviewRequestId"], decision="approve", by=SENTINEL, roles=["editor"])
                result = attempt()
            assert result.changed
            live = client.get_record("PublishedItem", result.published_item_id)
            client.consume_streams()

        def save(minute, body, actor, *, images=None):
            nonlocal head
            client.at = instant(minute)
            with editing_as(actor), patch("uuid.uuid4", side_effect=next_id):
                result = save_draft(
                    client,
                    media,
                    LINEAGE,
                    expected=head,
                    body=body,
                    reason=SENTINEL,
                    author="Bench team",
                    front_matter=yaml.safe_dump(front),
                    images=images,
                )
            head = result["versionId"]
            client.consume_streams()
            return result

        def checkpoint(label):
            timeline = source.load_spime(source.item_summary(live["sourceItemId"]))
            assert timeline is not None
            rows = staff_rows(handler)
            checkpoints.append(
                {
                    "step": label,
                    "at": client.at,
                    "readerUpdatedAt": timeline.updated_at,
                    "publicEvents": len(timeline.events),
                    "staffEvents": len(rows),
                }
            )
            return timeline

        publish(5, person)
        checkpoint("First publication")
        save(8, REVISED, fixture_actor)
        publish(10, fixture_actor)
        checkpoint("Text revision published")
        front["author"] = "Calibration team"
        save(13, REVISED, person)
        publish(15, person)
        checkpoint("Byline revision published")

        def with_chart(file, alt, caption):
            return REVISED + f'\n\n::image{{src="{file}" alt="{alt}" caption="{caption}"}}'

        first_image = with_chart(
            "probe.png", "The probe rises from 22 to 26 degrees.", "Probe temperature during the five-minute warm-up."
        )
        save(18, first_image, fixture_actor, images=str(source_files))
        checkpoint("First figure uploaded privately")
        publish(20, fixture_actor)
        checkpoint("First figure published")
        replacement = with_chart(
            "probe-reference.png",
            "The probe warms while the reference holds at 21 degrees.",
            "Probe and reference measurements from the same five minutes.",
        )
        save(23, replacement, fixture_actor, images=str(source_files))
        checkpoint("Replacement figure uploaded privately")
        publish(25, fixture_actor)
        checkpoint("Replacement figure published")
        latest_body = live["bodyMarkus"].replace(
            "Probe and reference measurements from the same five minutes.",
            "The reference sensor stayed at 21 °C throughout the warm-up.",
        )
        save(28, latest_body, person)
        publish(30, person)
        checkpoint("Figure caption revision published")
        save(33, latest_body + f"\n\n{SENTINEL}", person)
        timeline = checkpoint("Unpublished working draft")

        events = staff_rows(handler)
        # Keep staff evidence separate from the public asset mapping. Read the actual last draft and uploaded originals.
        private = directory / "staff"
        private.mkdir(exist_ok=True)
        (private / "unpublished-draft.md").write_text(client.get_record("Item", head)["bodyMarkus"])
        uploads = {row["after"]["storagePath"] for row in events if row["kind"] == "image_changed"}
        for key in uploads:
            with s3.get_object(Bucket=BUCKET, Key=key)["Body"] as uploaded:
                (private / Path(key).name).write_bytes(uploaded.read())
        snapshots = export_snapshots(client, events, directory)
        assets = {}
        for source_path in snapshots[-1]["media"]:
            data = s3.get_object(Bucket=BUCKET, Key="media/" + source_path)["Body"].read()
            filename = directory / source_path
            filename.parent.mkdir(parents=True, exist_ok=True)
            filename.write_bytes(data)
            assets[source_path] = source_path
        presentation = SpimePresentation(lambda: timeline, convert_text_in_process, {}, "en", "", "en", "_story-history/fixture/")
        (directory / "reader-spime.html").write_text(presentation.render())
        for key, payload in presentation.files.items():
            target = directory / key
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
        story = {
            "slug": live["slug"],
            "lineageId": LINEAGE,
            "versionNumber": live["versionNumber"],
            "sourceItemId": live["sourceItemId"],
            "title": live["headline"],
            "frontMatterYaml": live["metadata"]["frontMatterYaml"],
            "bodyMarkus": live["bodyMarkus"],
            "publishedAt": live["publishedAt"],
            "rolloutAt": instant(0),
            "updatedAt": timeline.updated_at,
        }
        data = {"story": story, "events": events, "snapshots": snapshots, "assets": assets, "checkpoints": checkpoints}
        (directory / "fixture.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        (directory / "staff-history.txt").write_text(staff_report(data))
        return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    generate(args.output)
    print(args.output / "fixture.json")
