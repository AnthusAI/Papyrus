from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import boto3
from boto3.dynamodb.types import TypeSerializer
from behave import given, when, then
from moto import mock_aws

from papyrus_content.spime_publication import PublicationActivity
from papyrus_content.spime_query import story_activity_page
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE


def encoded(row):
    return {k: TypeSerializer().serialize(v) for k,v in row.items()}


@given("a publication ledger and a published town budget story")
def town_budget_ledger(context):
    aws = mock_aws()
    aws.start()
    context.add_cleanup(aws.stop)
    env = patch.dict("os.environ", {TENANCY_MODE_ENVIRONMENT_VARIABLE: "dedicated", "PAPYRUS_TENANT_ID": "town",
                                    "AWS_DEFAULT_REGION": "us-east-1", "PAPYRUS_STORY_ACTIVITY_TABLE": "Activity",
                                    "PAPYRUS_PUBLISHED_ITEM_TABLE": "Published", "PAPYRUS_MEDIA_BUCKET_NAME": "town-media-fixture"})
    env.start()
    context.add_cleanup(env.stop)
    boto3.client("s3").create_bucket(Bucket="town-media-fixture")
    db = boto3.client("dynamodb")
    for table, keys in [("Activity", ["storyKey", "eventKey"]), ("Published", ["id"])]:
        db.create_table(TableName=table, KeySchema=[{"AttributeName": k, "KeyType": "RANGE" if i else "HASH"} for i,k in enumerate(keys)],
                        AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k in keys], BillingMode="PAY_PER_REQUEST")
    spec = spec_from_file_location("publisher_feed", Path(__file__).resolve().parents[2] / "amplify/functions/content-actions/handler.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    state = context.published_spime = SimpleNamespace(db=db, handler=module, refreshes=[])
    state.client = SimpleNamespace(tenant_id="town",
        get_record=lambda model, key: {"spimesRolloutAt": "2026-12-01T00:00:00Z"} if model == "EditorialCheckSettings"
            else {"id": key, "lineageId": "budget", "versionNumber": 12, "tenantId": "town"},
        get_record_with_fields=lambda *a: {}, _prepared_payload=lambda model, row: dict(row))
    state.original = {"id": "published-budget", "itemLineageId": "budget", "sourceItemId": "v1", "versionNumber": 1, "bodyMarkus": "The council meets.",
                      "tenantId": "town", "publishedAt": "2026-12-01T12:00:00Z", "createdAt": "2026-12-01T12:00:00Z",
                      "updatedAt": "2026-12-01T12:00:00Z", "versionPublishedAt": "2026-12-01T12:00:00Z"}
    state.revision = {**state.original, "sourceItemId": "v2", "versionNumber": 2, "bodyMarkus": "The council approved $1.5 million.",
                      "updatedAt": "2026-12-02T12:00:00Z", "versionPublishedAt": "2026-12-02T12:00:00Z"}
    db.put_item(TableName="Published", Item=encoded(state.revision))


def deliver(state, before, after, id_):
    images = {"OldImage": before, "NewImage": after, "SequenceNumber": "1"}
    record = {"eventID": id_, "eventSource": "aws:dynamodb", "eventName": "MODIFY", "dynamodb": images,
              "eventSourceARN": "arn:aws:dynamodb:us-east-1:123456789012:table/Published/stream/2026-12-01"}
    with patch.object(state.handler, "authoring_client", return_value=state.client), patch.object(state.handler, "projection_configured", return_value=True), \
            patch.object(state.handler, "schedule_projection_task", side_effect=lambda task, why: not state.refreshes.append(task)):
        assert state.handler.handler({"Records": [record]}, None) == {"batchItemFailures": []}


@when("the publication stream delivers a direct revision twice")
def repeated_revision(context):
    s = context.published_spime
    for _ in range(2):
        deliver(s, encoded(s.original), encoded(s.revision), "direct-event")


def events(state):
    return story_activity_page("town", "budget", table_name="Activity", dynamodb=state.db)["items"]


@then("the public timeline records the direct revision just once and queues its page refresh")
def one_direct_revision(context):
    s = context.published_spime
    row, = events(s)
    assert row["kind"] == "revision_published" and row["previousPublishedVersionId"] == "v1" and row["publishedVersionId"] == "v2"
    assert all(task["itemId"] == "v2" for task in s.refreshes) and s.refreshes


@when("a protected publisher corrects the amount and the stream delivers its transaction")
def protected_correction(context):
    s = context.published_spime
    time = "2026-12-03T12:00:00Z"
    after = {**s.revision, "sourceItemId": "v3", "versionNumber": 3, "versionPublishedAt": time, "bodyMarkus": "The council approved $150,000."}
    writer = PublicationActivity(s.db, "Published", "Activity")
    s.correction_id = writer.commit(s.client, s.revision, after, at=time,
                                    correction={"publicReason": "The council minutes give $150,000.",
                                                "publicEvidence": [{"label": "Minutes", "url": "/minutes/"}]})
    stored = s.db.get_item(TableName="Published", Key={"id": {"S": after["id"]}})["Item"]
    deliver(s, encoded(s.revision), stored, "native-event")


@then("the correction keeps its evidence and the stream adds no second event")
def one_protected_correction(context):
    s = context.published_spime
    correction, earlier = events(s)
    assert correction["operationId"] == s.correction_id and correction["affectedPublishedVersionNumbers"] == [2]
    assert correction["publicEvidence"] == [{"label": "Minutes", "url": "/minutes/"}]
    assert earlier["operationId"] == "direct-event" and all(task["itemId"] == "v2" for task in s.refreshes)


@when("two direct public changes use the very same item ID")
def mutable_direct_updates(context):
    s = context.published_spime
    before = s.revision
    for day, text in [(3, "The council approved $150,000."), (4, "The council published the final minutes.")]:
        now = f"2026-12-0{day}T12:00:00Z"
        after = {**before, "bodyMarkus": text, "updatedAt": now, "versionPublishedAt": now}
        deliver(s, encoded(before), encoded(after), f"changed-{day}")
        before = after


@then("each change resolves to the exact public text it showed")
def immutable_direct_snapshots(context):
    from papyrus_content.spime_snapshots import load_snapshot
    latest, earlier = events(context.published_spime)
    assert earlier["publishedVersionId"] == latest["publishedVersionId"] == "v2"
    assert earlier["publishedSnapshotId"] == latest["previousSnapshotId"]
    assert load_snapshot("town", "budget", "v2", earlier["publishedSnapshotId"]).number == 2
    assert load_snapshot("town", "budget", "v2", earlier["previousSnapshotId"]).body_markus == "The council approved $1.5 million."
    assert load_snapshot("town", "budget", "v2", earlier["publishedSnapshotId"]).body_markus == "The council approved $150,000."
    assert load_snapshot("town", "budget", "v2", latest["publishedSnapshotId"]).body_markus == "The council published the final minutes."


@then("another tenant and another story cannot open its snapshots")
def scope_snapshots_to_town(context):
    from papyrus_content.spime_snapshots import load_snapshot
    latest, _ = events(context.published_spime)
    digest = latest["publishedSnapshotId"]
    assert load_snapshot("other", "budget", "v2", digest) is None
    assert load_snapshot("town", "another-story", "v2", digest) is None


@when("a signed-in editor withdraws the old budget text from the public history")
def withdraw_budget_text(context):
    from papyrus_content.story_operations import Services
    s = context.published_spime
    editor = {"issuer": "site", "sub": "editor", "claims": {"aud": "web", "sub": "editor", "cognito:groups": ["editor"]}}
    s.client.list_by_index = lambda *args: []
    services = Services(dynamodb=s.db, activity_table="Activity", suppression_refresh=lambda _: {"ok": False})
    with patch.dict("os.environ", {"PAPYRUS_USER_POOL_ISSUER": "site", "CURATION_WEB_CLIENT_ID": "web", "CURATION_CLI_CLIENT_ID": "cli"}):
        s.result = s.handler.story_command_action({"operation": "suppress_history", "arguments": {"lineageId": "budget", "correctionId": s.correction_id}},
            {"identity": editor}, client=s.client, services=services)


@then("the withdrawal records the old paragraph fingerprint and exact snapshot IDs")
def removed_budget_wording(context):
    import hashlib
    s = context.published_spime
    hold, = [event for event in events(s) if event["kind"] == "suppression"]
    assert not hold["withholdFutureComparisons"]
    assert hashlib.sha256("the council approved $1.5 million.".encode()).hexdigest() in hold["suppressedTextHashes"]
    assert len(hold["suppressedSnapshotIds"]) == 2


@when("another publisher reintroduces the withdrawn paragraph on that story")
def restore_withdrawn_paragraph(context):
    s = context.published_spime
    stored = s.db.get_item(TableName="Published", Key={"id": {"S": s.revision["id"]}})["Item"]
    from boto3.dynamodb.types import TypeDeserializer
    before = {k: TypeDeserializer().deserialize(v) for k,v in stored.items()}
    after = {**before, "sourceItemId": "v4", "updatedAt": "2026-12-09T12:00:00Z", "versionPublishedAt": "2026-12-09T12:00:00Z",
             "bodyMarkus": "More details.\n\nThe council approved $1.5 million."}
    deliver(s, stored, encoded(after), "newer-draft-now-public")


@then("a reader can still find the dated correction and neither affected comparison can reveal the paragraph")
def check_dated_correction_and_reinstated_text(context):
    from papyrus_content.projection.spimes import build_public_spime
    from papyrus_content.spime_snapshots import load_snapshot
    s = context.published_spime
    history = build_public_spime(SimpleNamespace(published_at="2026-12-01T12:00:00Z"), events(s), rollout_at="2026-12-01T00:00:00Z",
                                 load_snapshot=lambda version, digest: load_snapshot("town", "budget", version, digest))
    for identifier in (s.correction_id, "newer-draft-now-public"):
        entry, = [event for event in history.events if event.identifier == identifier]
        assert entry.withheld and entry.before is None and entry.after is None


@when("its {field} changes directly before the dated correction commits")
def concurrent_publication(context, field):
    from botocore.exceptions import ClientError
    state = context.published_spime
    changed = {"reader version": {"versionNumber": 6}, "public body": {"bodyMarkus": "Published more recently."}}[field]
    state.db.put_item(TableName="Published", Item=encoded({**state.revision, **changed}))
    revised = {**state.revision, "sourceItemId": "next", "versionNumber": 3, "bodyMarkus": "The corrected amount."}
    writer = PublicationActivity(state.db, "Published", "Activity")
    try:
        writer.commit(state.client, state.revision, revised, at="2026-12-06T12:00:00Z", correction={"publicReason": "Council minutes"})
    except ClientError as error:
        assert error.response["Error"]["Code"] == "TransactionCanceledException"
        assert error.response["CancellationReasons"][0]["Code"] == "ConditionalCheckFailed"
    else:
        raise AssertionError("The publication changed before this correction committed.")


@then("the stale correction is refused and no correction entry is published")
def no_stale_correction(context):
    state = context.published_spime
    assert not events(state)
    row = state.db.get_item(TableName="Published", Key={"id": {"S": state.revision["id"]}})["Item"]
    assert row["sourceItemId"] == {"S": state.revision["sourceItemId"]}


@when("a publisher changes the public headline, deck, desk, byline and tags without changing the body")
def direct_metadata(context):
    import json
    s = context.published_spime
    def details(headline, deck, section, byline, tags):
        return {**s.revision, "headline": headline, "deck": deck, "section": section, "byline": byline,
                "metadata": {"projection": {"frontMatter": {"tags": tags, "privateKey": "red-folder"}}}}
    before = details("Town plan", "First estimate", "news", "Jordan Pine", ["Civic", "Planning"])
    after = details("Council plan", "Approved estimate", "council", "", ["Civic", "Finance", {"secret":"unpublished-tag"}])
    deliver(s, encoded(before), encoded(after), "public-metadata")
    private = json.loads(json.dumps(after))
    private["metadata"]["projection"]["frontMatter"]["privateKey"] = "sealed-case"
    private["metadata"]["reviewedBy"] = "malformed-private-label"
    deliver(s, encoded(after), encoded(private), "internal-only")


@then("the reader sees both published metadata states and the removed byline without any private fields")
def direct_metadata_reader(context):
    from papyrus_content.projection.spimes import build_public_spime
    from papyrus_content.projection.standard.spimes import SpimePresentation
    from papyrus_content.markus_renderer.convert import convert_text_in_process
    from papyrus_content.spime_snapshots import load_snapshot
    from types import SimpleNamespace
    from lxml import html
    s = context.published_spime
    rows = events(s)
    assert [r["operationId"] for r in rows] == ["public-metadata"]
    history = build_public_spime(SimpleNamespace(published_at="2026-12-01T00:00:00Z"), rows, rollout_at="2026-12-01T00:00:00Z",
                                 load_snapshot=lambda version, digest: load_snapshot("town", "budget", version, digest))
    event = history.events[0]
    assert event.kind == "public_metadata_changed"
    output = SpimePresentation(lambda: history, convert_text_in_process, {}, "en", "iso", "en").comparison(event)
    for side, expected in (("before", ["Town plan", "First estimate", "news", "Jordan Pine", "Planning"]),
                           ("after", ["Council plan", "Approved estimate", "council", "Finance"])):
        text = " ".join(node.text_content() for node in html.fragments_fromstring("<div>"+output+"</div>")[0].xpath(f'.//section[@class="spime-{side}"]'))
        assert all(value in text for value in expected), text
        if side == "after":
            assert "Jordan Pine" not in text and "Absent" in text
    assert all(secret not in output for secret in ("red-folder", "sealed-case", "unpublished-tag", "privateKey", "The council approved"))


@when("the native publisher replaces an illustration without changing its markup or byline")
def unchanged_image_path(context):
    import hashlib
    import io
    from PIL import Image
    from papyrus_content.spime_media import archive_published_images
    from papyrus_content.spime_publication import PublicationActivity
    s = context.published_spime
    path = "assets/town/budget.png"
    read = s.client.get_record
    s.client.get_record = lambda model, key: dict(read(model, key), contentHash=key) if model == "Item" else read(model, key)
    rows = []
    for source, color in (("v2", "green"), ("v3", "blue")):
        data = io.BytesIO()
        Image.new("RGB", (12, 12), color).save(data, "PNG")
        blob = data.getvalue()
        boto3.client("s3").put_object(Bucket="town-media-fixture", Key=f"media/{path}", Body=blob)
        row = {**s.revision, "sourceItemId": source, "versionNumber": int(source[1]), "bodyMarkus": "The plan.",
               "metadata": {"frontMatterYaml": f"image: {path}", "sourceContentHash": source}}
        archive_published_images({**row, "id": source, "lineageId": "budget"}, [
            {"itemId": source, "tenantId": "town", "storagePath": f"media/{path}",
             "metadata": {"srcPath": path, "sha256": hashlib.sha256(blob).hexdigest()}}])
        rows.append(row)
    before, after = rows
    s.picture_publications = rows
    s.db.put_item(TableName="Published", Item=encoded(before))
    PublicationActivity(s.db, "Published", "Activity").commit(s.client, before, after, at="2026-12-03T12:00:00Z")


@then("the public revision compares the two different retained images")
def verify_changed_media(context):
    from papyrus_content.spime_snapshots import load_snapshot
    from papyrus_content.projection.spimes import build_public_spime
    from papyrus_content.projection.standard.spimes import SpimePresentation
    from papyrus_content.markus_renderer.convert import convert_text_in_process
    from lxml import html
    row, = events(context.published_spime)
    assert row["kind"] == "revision_published" and row["visibility"] == "public"
    view = build_public_spime(SimpleNamespace(published_at="2026-12-01T00:00:00Z"), [row], rollout_at="2026-12-01T00:00:00Z",
                              load_snapshot=lambda version, digest: load_snapshot("town", "budget", version, digest))
    result = SpimePresentation(lambda: view, convert_text_in_process, {}, "en", "iso", "en").comparison(view.events[0])
    images = html.fromstring(result).xpath(".//img/@src")
    assert len(set(images)) == 2 and all(src.startswith("data:image/webp;base64,") for src in images)


@when("a direct correction removes a source's {field} and a later byline reuses it")
def sensitive_metadata(context, field):
    from papyrus_content.spime_suppression import suppression_evidence
    from papyrus_content.spime_snapshots import load_snapshot
    from papyrus_content.projection.spimes import build_public_spime
    s = context.published_spime
    name = "Rae Gray"
    before = dict(s.revision)
    if field == "tag":
        before["metadata"] = {"projection": {"frontMatter": {"tags": [name]}}}
    elif field == "byline":
        before["byline"] = name
    else:
        before["bodyMarkus"] = f'::image{{src="assets/unavailable.png" {field}="{name}"}}'
    after = dict(s.revision, sourceItemId="v3", updatedAt="2026-12-03T12:00:00Z")
    deliver(s, encoded(before), encoded(after), "withdraw")
    correction, = events(s)
    correction.update(kind="correction", affectedVersionIds=["v2"])
    hold = suppression_evidence("town", "budget", [correction], correction, None)
    assert not hold["withholdFutureComparisons"]
    new = dict(after, sourceItemId="v4", byline="A. Lopez, Rae Gray", updatedAt="2026-12-04T12:00:00Z")
    deliver(s, encoded(after), encoded(new), "later")
    latest = next(e for e in events(s) if e["operationId"] == "later")
    assert latest["kind"] == "public_metadata_changed"
    s.held_view = build_public_spime(SimpleNamespace(published_at="2026-12-01T00:00:00Z"), [correction, latest, dict(hold, kind="suppression")],
                                      rollout_at="2026-12-01T00:00:00Z", load_snapshot=lambda version, digest: load_snapshot("town", "budget", version, digest))


@then("the later metadata comparison withholds the source's identity")
def verify_hidden_metadata(context):
    from papyrus_content.projection.standard.spimes import SpimePresentation
    from papyrus_content.markus_renderer.convert import convert_text_in_process
    public = context.published_spime.held_view
    event = public.events[0]
    assert event.kind == "public_metadata_changed" and event.withheld
    result = SpimePresentation(lambda: public, convert_text_in_process, {}, "en", "iso", "en").comparison(event)
    assert "withheld" in result and "Rae Gray" not in result


@when("an independent publisher switches back to the previously verified illustration")
def switch_picture(context):
    s = context.published_spime
    native_before, native_after = s.picture_publications
    following = dict(native_before, updatedAt="2026-12-05T13:00:00Z")
    deliver(s, encoded(native_after), encoded(following), "direct-picture-change")


@then("its stream revision also compares the retained images in the order published")
def verify_direct_picture(context):
    from papyrus_content.spime_snapshots import load_snapshot
    s = context.published_spime
    direct, native = events(s)
    assert direct["kind"] == "revision_published" and direct["operationId"] == "direct-picture-change"
    def images(event, version, digest):
        view = load_snapshot("town", "budget", event[version], event[digest])
        return [image.asset_id for image in view.media.values()]
    earlier = images(native, "previousPublishedVersionId", "previousSnapshotId")
    later = images(native, "publishedVersionId", "publishedSnapshotId")
    assert earlier and later and earlier != later
    assert images(direct, "previousPublishedVersionId", "previousSnapshotId") == later
    assert images(direct, "publishedVersionId", "publishedSnapshotId") == earlier


@then("a suppression without historical metadata evidence withholds later comparisons")
def metadata_evidence_gap(context):
    from papyrus_content.projection.spimes import build_public_spime
    older_hold = {"kind": "suppression", "visibility": "private", "withholdFutureComparisons": False,
                  "suppressedVersionIds": ["old"], "suppressedTextHashes": []}
    history = build_public_spime(SimpleNamespace(published_at="2026-12-01T00:00:00Z"),
                                 [older_hold, *events(context.published_spime)], rollout_at="2026-12-01T00:00:00Z")
    entry = history.events[0]
    assert entry.kind == "public_metadata_changed" and entry.withheld and entry.before is None and entry.after is None
