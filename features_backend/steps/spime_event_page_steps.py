"""Read the AppSync field through the deployed function entrypoint, backed by moto DynamoDB."""
import importlib.util
import json
import os
import types
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import boto3
import pytest
from behave import given, then, when
from moto import mock_aws

from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

ISSUER = "https://example.test/pool"


def _read(context, tenant="north", lineage="same", role="editor", **kwargs):
    identity = {"issuer": ISSUER, "sub": "local-reader", "claims": {
        "cognito:groups": [role], f"papyrus_tenant_{role}": tenant,
    }}
    event = {"fieldName": "storyActivityPage", "identity": identity,
             "arguments": {"lineageId": lineage, "limit": 2, **kwargs}}
    return context.spime_handler.handler(event)


@given("two publications with interleaved spime events and matching story names")
def event_store(context):
    stack = ExitStack()
    context.add_cleanup(stack.close)
    stack.enter_context(mock_aws())
    stack.enter_context(patch.dict(os.environ, {
        "AWS_DEFAULT_REGION": "us-east-1", TENANCY_MODE_ENVIRONMENT_VARIABLE: "shared",
        "PAPYRUS_USER_POOL_ISSUER": ISSUER, "PAPYRUS_STORY_ACTIVITY_TABLE": "StoryActivity",
    }))
    dynamo = boto3.client("dynamodb", region_name="us-east-1")
    dynamo.create_table(TableName="StoryActivity", BillingMode="PAY_PER_REQUEST",
                        KeySchema=[{"AttributeName": name, "KeyType": kind} for name, kind in (("storyKey", "HASH"), ("eventKey", "RANGE"))],
                        AttributeDefinitions=[{"AttributeName": name, "AttributeType": "S"} for name in ("storyKey", "eventKey")])
    for tenant, lineage, count in (("north", "same", 4), ("north", "different", 100), ("south", "same", 100)):
        for n in range(count):
            partition = json.dumps([tenant, lineage], separators=(",", ":"))
            dynamo.put_item(TableName="StoryActivity", Item={
                "storyKey": {"S": partition}, "eventKey": {"S": f"2026-12-08T12:00:00.000Z#{n:03}"},
                "operationId": {"S": f"{tenant}-{lineage}-{n}"},
            })
    context.spime_calls = []
    def record_read(model, parsed, **kwargs):
        context.spime_calls.append((model.name, parsed.get("ScannedCount")))
    dynamo.meta.events.register("after-call.dynamodb.*", record_read)
    stack.enter_context(patch("boto3.client", return_value=dynamo))
    path = Path(__file__).resolve().parents[2] / "amplify/functions/content-actions/handler.py"
    spec = importlib.util.spec_from_file_location("spime_page_handler_test", path)
    context.spime_handler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(context.spime_handler)


@when("an editor reads two consecutive pages of the first story's spime")
def read_pages(context):
    first = _read(context)
    context.spime_cursor = first["cursor"]
    second = _read(context, cursor=context.spime_cursor)
    context.spime_items = first["items"] + second["items"]


@then("both pages contain its events newest first, including every event tied on time")
def check_events(context):
    assert [row["operationId"] for row in context.spime_items] == [f"north-same-{n}" for n in (3, 2, 1, 0)]


@then("the storage read evaluates only the requested story's events")
def check_reads(context):
    assert context.spime_calls == [("Query", 2), ("Query", 2)], context.spime_calls


@then("the page cursor cannot be used for another story or publication")
def check_cursor(context):
    for tenant, lineage in (("north", "different"), ("south", "same")):
        with pytest.raises(ValueError, match="cursor"):
            _read(context, tenant=tenant, lineage=lineage, cursor=context.spime_cursor)
    assert len(context.spime_calls) == 2


@then("an ordinary member cannot read private story events")
def check_access(context):
    with pytest.raises(PermissionError):
        _read(context, role="member")
    assert len(context.spime_calls) == 2


ACCOUNT = "1" * 12
FUNCTION = types.SimpleNamespace(invoked_function_arn=f"arn:aws:lambda:us-east-1:{ACCOUNT}:function:content-actions")


def _iam_read(context, account=ACCOUNT, **arguments):
    identity = {"userArn": f"arn:aws:iam::{account}:role/operator", "accountId": account}
    return context.spime_handler.handler({"fieldName": "storyActivityPage", "identity": identity, "arguments": {"lineageId": "same", "limit": 10, **arguments}}, FUNCTION)


@when("the platform operator's IAM profile reads the first story's spime naming its publication")
def operator_reads(context):
    context.spime_items = _iam_read(context, tenantId="north")["items"]


@then("the page holds that story's events and nothing of the other publication")
def check_operator_page(context):
    assert [row["operationId"] for row in context.spime_items] == [f"north-same-{n}" for n in (3, 2, 1, 0)]


@then("an IAM principal of another account, or one that names no publication, is refused")
def check_operator_refusals(context):
    with pytest.raises(PermissionError):
        _iam_read(context, account="2" * 12, tenantId="north")
    with pytest.raises(Exception, match="tenant"):
        _iam_read(context)
