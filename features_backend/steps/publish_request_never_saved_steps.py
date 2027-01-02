import sys
from pathlib import Path

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from papyrus_content import publish_gate  # noqa: E402
from papyrus_content.mcp_publish_request import request_publish  # noqa: E402
from papyrus_content.publishing import ItemFields, save_item  # noqa: E402
from procedures.newsroom.tests.fake_client import FakeAuthoringClient  # noqa: E402


class _Client(FakeAuthoringClient):
    tenant_id = None

    def _prepared_payload(self, model, payload):
        return payload


class _Dynamo:
    def __init__(self, client):
        self.client = client

    def transact_write_items(self, **request):
        from boto3.dynamodb.types import TypeDeserializer

        raw = request["TransactItems"][1]["Put"]["Item"]
        row = {key: TypeDeserializer().deserialize(value) for key, value in raw.items()}
        self.client.tables.setdefault("ReviewRequest", {})[row["id"]] = row


def _ask(context, expected):
    try:
        context.answer, context.error = request_publish(context.client, context.dynamo, "item-table", "review-table", lineage="story", expected=expected, actor="agent:person"), None
    except ValueError as error:
        context.answer, context.error = None, str(error)


@given("a Story that was created and never saved, on a site that needs a person's approval to publish")
def never_saved(context):
    client = _Client()
    save_item(client, ItemFields(id="story-v1", type="article", slug="story", section="articles", body_markus="Draft.\n", front_matter_yaml="title: Story\n", aliases=[]),
              actor="AI", now="2026-01-01T00:00:00Z")
    client.update_record("Item", {"id": "story-v1", "lineageId": "story", "versionState": "draft", "updatedAt": "revision"})   # create_story writes the first version as a draft
    publish_gate.set_publish_approval(client, "required", by="admin")
    context.client, context.dynamo = client, _Dynamo(client)


@given("the Story is saved once, so its first version is no longer the working one")
def saved_once(context):
    from papyrus_content.story_reporting import superseding_update

    context.client.update_record("Item", superseding_update(context.client.get_record("Item", "story-v1")))
    context.client.create_record("Item", {"id": "story-v2", "lineageId": "story", "versionNumber": 2, "versionState": "current", "status": "draft", "updatedAt": "revision-2", "contentHash": "h2"})


@when("an agent requests approval to publish its first version")
def request_first(context):
    _ask(context, "story-v1")


@then("the request is pending for that version")
def pending(context):
    assert context.error is None and context.answer["status"] == "pending" and context.answer["versionId"] == "story-v1", (context.answer, context.error)


@then("asking again for an older version is refused as stale")
def older_stale(context):
    _ask(context, "old")
    assert context.error and context.error.startswith("stale_version"), context.error


@then("the request is refused as stale")
def refused_stale(context):
    assert context.answer is None and context.error.startswith("stale_version"), (context.answer, context.error)
