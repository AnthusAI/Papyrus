from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import boto3
from behave import given, when, then
from moto import mock_aws
from papyrus_content.spime_events import event_put, make_event
from papyrus_content.spime_query import story_activity_page
from papyrus_content.story_operations import Services


@given("an authenticated editor and a story with two earlier public versions and a dated correction")
def correction_for_editor(context):
    spec = spec_from_file_location("spime_editor", Path(__file__).resolve().parents[2] / "amplify/functions/content-actions/handler.py")
    handler = module_from_spec(spec)
    spec.loader.exec_module(handler)
    aws = mock_aws()
    aws.start()
    context.add_cleanup(aws.stop)
    db = boto3.client("dynamodb", region_name="us-east-1")
    db.create_table(TableName="Activity", KeySchema=[{"AttributeName": "storyKey", "KeyType": "HASH"},
                                                     {"AttributeName": "eventKey", "KeyType": "RANGE"}],
                    AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k in ("storyKey", "eventKey")],
                    BillingMode="PAY_PER_REQUEST")
    for day, kind, published, earlier in [(1, "first_publication", "one", None), (2, "revision_published", "two", "one"),
                                           (3, "correction", "three", "two")]:
        row = make_event(tenant_id="test", lineage_id="town-budget", operation_id=f"event-{day}", at=f"2026-12-0{day}T12:00:00Z",
                         kind=kind, source_kind="PublishedItem", source_id="town-budget", provenance=None, visibility="public",
                         publishedVersionId=published, previousPublishedVersionId=earlier, affectedVersionIds=[earlier] if earlier else [])
        db.put_item(**event_put("Activity", row)["Put"])
    state = SimpleNamespace(db=db, handler=handler, attempt=0, complete=False)
    context.suppression = state
    def refresh(lineage):
        assert lineage == "town-budget"
        state.attempt += 1
        if state.attempt == 1:
            return {"ok": False, "invalidation": {"status": "failed"}}
        return {"ok": True, "rendered": {"ok": True},
                "invalidation": {"status": "invalidated", "distributionId": "site", "requests": [{"id": "req"}]}}
    state.services = Services(dynamodb=db, activity_table="Activity", suppression_refresh=refresh,
                              invalidation_complete=lambda distribution, request: state.complete and (distribution, request) == ("site", "req"))
    state.client = SimpleNamespace(tenant_id="test", list_by_index=lambda *a: [])
    state.identity = {"issuer": "example", "sub": "editor-sub", "claims": {"sub": "editor-sub", "cognito:groups": ["editor"], "aud": "web"}}


@when("the editor suppresses history for that correction and a story refresh fails")
@when("the editor repeats the request while a successful purge is still running")
def suppress_dated_correction(context):
    state = context.suppression
    with patch.dict("os.environ", {"PAPYRUS_USER_POOL_ISSUER": "example", "CURATION_WEB_CLIENT_ID": "web", "CURATION_CLI_CLIENT_ID": "cli"}):
        state.result = state.handler.story_command_action({"operation": "suppress_history", "arguments": {
            "lineageId": "town-budget", "correctionId": "event-3", "assetSha256": "d" * 64}}, {"identity": state.identity},
            client=state.client, services=state.services)


def decisions(context):
    rows = story_activity_page("test", "town-budget", dynamodb=context.suppression.db, table_name="Activity")
    return [r for r in rows["items"] if r["kind"] == "suppression"]


@then("a single private decision withholds both versions and records the reused picture digest")
def holds_both_versions(context):
    row, = decisions(context)
    assert row["visibility"] == "private" and row["suppressedVersionIds"] == ["one", "two"]
    assert row["suppressedAssetIds"] == ["d" * 64] and row["provenance"]["actorSub"] == "editor-sub"


@then("the editor sees that the decision was saved and the refresh needs a retry")
def needs_retry(context):
    assert context.suppression.result["errors"][0]["code"] == "refresh-failed"


@then("the editor sees the purge is in progress")
def pending_purge(context):
    assert context.suppression.result["edgeStatus"] == "in-progress"


@when("the editor checks again after invalidation completes")
def check_again(context):
    context.suppression.complete = True
    suppress_dated_correction(context)


@then("there is one suppression decision, one successful refresh and a completed purge")
def purge_finished(context):
    state = context.suppression
    assert len(decisions(context)) == 1 and state.attempt == 2
    assert state.result["edgeStatus"] == "completed" and state.result["requestIds"] == ["req"]
