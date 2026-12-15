import json
from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from behave import given, then, when

from papyrus_content.announcements.bookmark_intake import run_bookmark_intake
from papyrus_content.announcements.bookmark_monitor_runtime import source_from_config
from papyrus_content.announcements.x_account import AnnouncementError
from papyrus_content.reference_creation_paths_test import Memory
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE


def set_destination(context, corpus_id):
    context.bookmark_client = Memory("knowledge-corpus-news-research")
    context.bookmark_client.tenant_id = "example-site"
    context.bookmark_binding = {"site_id": "example-site", "account_id": "123", "publication": "example-site",
                                "corpus_id": corpus_id, "endpoint": context.bookmark_client.endpoint,
                                "tenant_id": "example-site", "source": "x-bookmarks"}
    context.bookmark_calls = []
    context.bookmark_queued = []


@given("a saved-X monitor with a verified canonical library that differs from the publication name")
def correct_destination(context):
    set_destination(context, "knowledge-corpus-news-research")


@given("a saved-X monitor with the wrong configured library")
def wrong_destination(context):
    set_destination(context, "knowledge-corpus-unrelated")


@when("the shared saved-X worker runs once")
def run_worker(context):
    record = context.bookmark_binding
    config = {"sourceType": "x-bookmarks", "siteId": "example-site", "accountId": "123",
              "binding": {"publication": record["publication"], "corpusId": record["corpus_id"], "endpoint": record["endpoint"], "tenantId": record["tenant_id"],
                          "siteId": record["site_id"], "accountId": record["account_id"]},
              "xRead": {"connectionFunction": "connection", "postPrice": "0.005", "userPrice": "0.010", "cycleDay": 1, "cycleCap": "0.30"}}
    context.bookmark_config = config
    now = datetime(2026, 12, 7, tzinfo=timezone.utc)

    def make_client(endpoint, tenant):
        assert endpoint == context.bookmark_client.endpoint
        assert tenant == context.bookmark_client.tenant_id
        return context.bookmark_client

    def invoke(FunctionName, InvocationType, Payload):
        event = json.loads(Payload)
        if FunctionName == "router":
            context.bookmark_calls.append("preflight" if not event["urls"] else "intake")
            try:
                outcome = run_bookmark_intake(event, config, make_client, queue)
            except ValueError:
                return {"FunctionError": "Unhandled", "Payload": BytesIO(b"{}")}
        elif "consentId" in event:
            context.bookmark_calls.append("read X")
            outcome = {"urls": ["https://example.net/source"], "postsRead": 1, "nextCursor": None}
        else:
            outcome = {"consentId": "approved"}
        return {"Payload": BytesIO(json.dumps(outcome).encode())}

    def queue(endpoint, references):
        context.bookmark_queued.append((endpoint, references))
        return {"queued": len(references), "alreadyQueued": 0}

    def reserve(*args, **kwargs):
        context.bookmark_calls.append("reserve")
        return "0.15"

    context.bookmark_error = None
    with (patch.dict("os.environ", {TENANCY_MODE_ENVIRONMENT_VARIABLE: "dedicated"}),
          patch("boto3.client", return_value=SimpleNamespace(invoke=invoke)),
          patch("papyrus_content.announcements.bookmark_monitor_runtime.RunStore",
                return_value=SimpleNamespace(clock=lambda: now)),
          patch("papyrus_content.announcements.bookmark_monitor_runtime.SpendLedger",
                return_value=SimpleNamespace(reserve_search=reserve))):
        worker = source_from_config({"PAPYRUS_BOOKMARK_INTAKE_FUNCTION": "router"}, None, "example", config)
        try:
            context.bookmark_result, _ = worker({"siteId": "example-site", "accountId": "123",
                                                 "sourceType": "x-bookmarks"}, {}, now.isoformat(), lambda: True)
        except AnnouncementError as error:
            context.bookmark_error = error.code


@then("the public link is accepted into the configured library")
def accepted(context):
    assert context.bookmark_error is None
    assert context.bookmark_result["new"] == 1
    assert context.bookmark_calls == ["preflight", "reserve", "read X", "intake"]
    ref, = context.bookmark_client.references()
    assert ref["corpusId"] == "knowledge-corpus-news-research"
    assert ref["sourceUri"] == "https://example.net/source"
    assert ref["curationStatus"] == "accepted"


@then("the worker refuses the destination before reserving or reading from X")
def rejected(context):
    assert context.bookmark_error == "bookmark_destination_unavailable"
    assert context.bookmark_calls == ["preflight"]
    assert not context.bookmark_client.references()


@then("the new Reference is queued once for its enrichment and never for a prediction")
def queued_for_enrichment(context):
    ref, = context.bookmark_client.references()
    assert context.bookmark_queued == [(context.bookmark_client.endpoint, [
        {"referenceId": ref["id"], "sourceUri": "https://example.net/source", "title": "https://example.net/source", "enrichOnly": True}])]


@then("the new Reference records that a person chose it")
def person_chose(context):
    ref, = context.bookmark_client.references()
    assert ref["curationActorKind"] == "human"
    assert ref["curationStatusUpdatedBy"] == "x:123"
    assert ref["curationStatusReason"] == "Bookmarked on X by the publication's account."


@then("nothing is queued for enrichment")
def nothing_queued(context):
    assert context.bookmark_queued == []
