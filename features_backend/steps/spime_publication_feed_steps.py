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
