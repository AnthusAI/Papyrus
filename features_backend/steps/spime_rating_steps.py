"""Exercise both deployed rating handlers offline, then project their real event rows."""
import json
import os
from pathlib import Path
import subprocess

from behave import given, then


@given("a published story receives rating changes through the newsroom and protected rating actions")
def receive_ratings(context):
    root = Path(__file__).resolve().parents[2]
    response = subprocess.run(
        ["node", "--import", "tsx", "scripts/test-story-stars-api.ts"], cwd=root, check=True,
        env={**os.environ, "PAPYRUS_SHOW_RATING_HISTORY": "1"}, capture_output=True, text=True,
    )
    events = json.loads(next(line for line in response.stdout.splitlines() if line.startswith("{")))
    from boto3 import client
    from boto3.dynamodb.types import TypeDeserializer
    from botocore.exceptions import ClientError
    from moto import mock_aws

    context.protected_ratings = events["protectedHistory"]
    with mock_aws():
        db = client("dynamodb", region_name="us-east-1")
        for name, keys in (("Item", ("id",)), ("StoryActivity", ("storyKey", "eventKey"))):
            db.create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
                            AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"} for key in keys],
                            KeySchema=[{"AttributeName": key, "KeyType": kind} for key, kind in zip(keys, ("HASH", "RANGE"))])
        db.put_item(TableName="Item", Item={key: {"S": value} for key, value in {
            "id": "story-v2", "lineageId": "story", "versionState": "current", "updatedAt": "2026-11-01T10:00:00Z"
        }.items()})
        replay_conflicts = []
        for transaction in events["ratingTransactions"]:
            try:
                db.transact_write_items(**transaction)
            except ClientError as error:
                if error.response["Error"]["Code"] != "TransactionCanceledException":
                    raise
                replay_conflicts.append(error.response["CancellationReasons"])
        assert len(replay_conflicts) == 1 and replay_conflicts[0][-1]["Code"] == "ConditionalCheckFailed"
        stored = db.query(TableName="StoryActivity", KeyConditionExpression="storyKey = :story",
                          ExpressionAttributeValues={":story": {"S": '[null,"story"]'}}, ConsistentRead=True)["Items"]
        decode = TypeDeserializer().deserialize
        by_id = {row["operationId"]["S"]: {key: decode(value) for key, value in row.items()} for row in stored}
        assert len(by_id) == 5
        context.spime_rows = [by_id[row["operationId"]] for row in events["history"] if row["operationId"] in by_id]


@then("the private story history retains the old and new rating including the clearing editor")
def private_ratings(context):
    assert any(row["provenance"].get("agentProduct") == "Claude"
               and row["provenance"].get("onBehalfOfSub") == "fixture-editor" for row in context.protected_ratings)
    events = context.spime_rows
    assert [(event["before"]["stars"], event["after"]["stars"]) for event in events[:5]] == [
        (None, 4), (4, 2), (2, None), (None, 3), (3, 2)
    ]
    assert all(row["visibility"] == "private" and row["versionId"] == "story-v2" for row in events)
    assert events[2]["before"]["actor"] and events[2]["after"]["actor"] is None
    assert events[2]["provenance"]["actorSub"] == "fixture-editor"
    assert sum(row["operationId"] == "stable-rating-request" for row in events) == 1


@then("private rating actors and values stay off the published page")
def public_rating_privacy(context):
    assert "fixture-editor" not in context.public_html
    assert "fixture@example.test" not in context.public_html
    assert not context.spime_page.xpath('//*[@id="spime-stable-rating-request"]')
