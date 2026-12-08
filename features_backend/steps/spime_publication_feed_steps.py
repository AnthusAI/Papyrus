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
                                    "PAPYRUS_PUBLISHED_ITEM_TABLE": "Published"})
    env.start()
    context.add_cleanup(env.stop)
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
            else {"lineageId": "budget", "versionNumber": 2, "tenantId": "town"},
        get_record_with_fields=lambda *a: {}, _prepared_payload=lambda model, row: dict(row))
    state.original = {"id": "published-budget", "itemLineageId": "budget", "sourceItemId": "v1", "bodyMarkus": "The council meets.",
                      "tenantId": "town", "publishedAt": "2026-12-01T12:00:00Z", "createdAt": "2026-12-01T12:00:00Z",
                      "updatedAt": "2026-12-01T12:00:00Z", "versionPublishedAt": "2026-12-01T12:00:00Z"}
    state.revision = {**state.original, "sourceItemId": "v2", "bodyMarkus": "The council approved $1.5 million.",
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
    after = {**s.revision, "sourceItemId": "v3", "versionPublishedAt": time, "bodyMarkus": "The council approved $150,000."}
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
    assert correction["operationId"] == s.correction_id and correction["affectedVersionNumbers"] == [2]
    assert correction["publicEvidence"] == [{"label": "Minutes", "url": "/minutes/"}]
    assert earlier["operationId"] == "direct-event" and all(task["itemId"] == "v2" for task in s.refreshes)
