"""Drive the deployed multi-source stream handler with DynamoDB wire-format records."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

from behave import given, then, when
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError


AT = "2026-12-08T16:15:00Z"


def record(table, number, *, old=None, new=None):
    def image(row):
        return {key: TypeSerializer().serialize(value) for key, value in (row or {}).items()}
    return {"eventSourceARN": table, "eventName": "REMOVE" if new is None else "MODIFY" if old else "INSERT",
            "eventID": f"change-{number}", "dynamodb": {"SequenceNumber": str(number), "ApproximateCreationDateTime": 1796740200,
            "OldImage": image(old), "NewImage": image(new)}}


@given("committed notes, an approval and a second tenant's records on the newsroom streams")
def notes(context):
    message = dict(id="m", threadId="thread", messageKind="editor_note", authorKind="staff", authorSub="123", content="private phrase")
    attachment = dict(id="att", ownerKind="item", ownerId="v1", ownerLineageId="a", status="active", role="agent_note", sha256="hash")
    review = dict(id="rr", subject=json.dumps({"type": "story", "id": "a"}), state="open")
    answer = dict(review, state="answered", answer=json.dumps({"decision": "approve", "feedback": "private phrase", "by": "editor", "at": AT}))
    context.source_records = [record("Message", 1, new=message), record("ModelAttachment", 2, new=attachment),
                              record("ReviewRequest", 3, old=review, new=answer),
                              record("Message", 4, new=dict(message, tenantId="other")),
                              record("ModelAttachment", 5, old=attachment, new=dict(attachment, updatedAt=AT)),
                              record("ReviewRequest", 6, old=answer, new=dict(answer, updatedAt=AT)),
                              record("Message", 7, new=dict(message, id="operator", authorSub=None, authorKind="operator"))]


@given("a related story link, its removal and reinstatement, and a tag and picture replacement")
def relations(context):
    relation = dict(id="r", subjectKind="item", subjectLineageId="a", objectKind="item", objectLineageId="b",
                    relationState="current", predicate="see_also")
    stored = dict(relation, relationState="superseded")
    photo = dict(id="photo", itemId="v1", storagePath="media/old.webp")
    tag = dict(id="t", itemId="v1", tagId="tag", tagSlug="food")
    context.source_records = [record("SemanticRelation", 1, new=relation), record("SemanticRelation", 2, old=relation, new=stored),
                              record("SemanticRelation", 3, old=stored, new=relation), record("ItemTag", 4, new=tag),
                              record("MediaAsset", 5, old=photo, new=dict(photo, storagePath="media/new.webp")),
                              record("ItemTag", 6, old=tag, new=dict(tag, updatedAt=AT))]


@when("the site's change feed receives the same batch twice")
def receive(context):
    path = Path(__file__).resolve().parents[2] / "amplify/functions/change-feed/handler.py"
    spec = importlib.util.spec_from_file_location("story_sources_change_feed", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    stored = {}
    def put(**request):
        assert request["ConditionExpression"] == "attribute_not_exists(storyKey)"
        row = {k: TypeDeserializer().deserialize(v) for k, v in request["Item"].items()}
        key = row["storyKey"], row["eventKey"]
        if key in stored:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        stored[key] = row
    env = {"PAPYRUS_STORY_ACTIVITY_TABLE": "history", "PAPYRUS_TENANT_ID": "tenant",
           "PAPYRUS_CHANGE_FEED_STREAMS": json.dumps([{"table": t, "stream": t} for t in ("Message", "ReviewRequest")]),
           "PAPYRUS_STORY_SOURCE_STREAMS": json.dumps([{"table": t, "stream": t} for t in ("ModelAttachment", "SemanticRelation", "ItemTag", "MediaAsset")])}
    for _ in range(2):
        result = module.handler({"Records": context.source_records}, index=SimpleNamespace(document=lambda: {}), send=lambda _: None,
                             environment=env, dynamo=SimpleNamespace(put_item=put), item_of=lambda _: {"id": "v1", "lineageId": "a"},
                             thread_of=lambda _: {"primaryAnchorKind": "item", "primaryAnchorLineageId": "a", "threadKind": "story_reporting"})
        assert result == {"batchItemFailures": []}, result
    context.source_rows = list(stored.values())


@then("private history points to each note and decision once and omits their text")
def distinct(context):
    rows = context.source_rows
    assert len(rows) == 4
    assert {(row["kind"], row["sourceId"]) for row in rows} == {
        ("story_note", "m"), ("agent_note", "att"), ("review_answered", "rr"), ("operator_note", "operator")}
    assert all(row["visibility"] == "private" and row["storyKey"] == '["tenant","a"]' for row in rows)
    assert next(row for row in rows if row["kind"] == "review_answered")["decision"] == "approve"
    assert "private phrase" not in json.dumps(rows) and "publicApprovalLabel" not in json.dumps(rows)


@then("both stories keep all link transitions and the tagged story keeps its changed metadata")
def changed(context):
    rows = context.source_rows
    assert len(rows) == 8
    for story in ("a", "b"):
        entries = [row for row in rows if row["lineageId"] == story and row["kind"] == "relation_changed"]
        assert [row["after"] for row in entries] == ["current", "superseded", "current"]
    change = next(row for row in rows if row["kind"] == "image_changed")
    assert (change["before"]["storagePath"], change["after"]["storagePath"]) == ("media/old.webp", "media/new.webp")
    assert len([row for row in rows if row["kind"] == "tag_changed"]) == 1


@given("its related story was {status} at the instant the two were linked")
def related_publication(context, status):
    from unittest.mock import patch
    from papyrus_content.publishing import published_item_id_for
    from papyrus_content.spime_events import make_event, event_put
    s = context.published_spime
    s.client.tenant_id = "town"
    live = {published_item_id_for(name): {"itemLineageId": name, "sourceItemId": name+"-item", "tenantId": "town",
                                        "versionPublishedAt": "2026-12-02T12:00:00Z"} for name in ("a", "b")}
    if status == "still a draft":
        live[published_item_id_for("b")]["versionPublishedAt"] = "2026-12-11T12:00:00Z"  # It is public by the replay.
    if status == "withdrawn":
        for kind, day in (("withdrawal", 7), ("revision_published", 9)):
            row = make_event(tenant_id="town", lineage_id="b", operation_id=kind, at=f"2026-12-{day:02}T12:00:00Z", kind=kind,
                             source_id="live", source_kind="PublishedItem", provenance=None, visibility="public")
            s.db.put_item(**event_put("Activity", row)["Put"])
        live[published_item_id_for("b")]["versionPublishedAt"] = "2026-12-09T12:00:00Z"
    def get_record(model, key):
        if model == "EditorialCheckSettings":
            return {"spimesRolloutAt": "2026-12-01T00:00:00Z"}
        if model == "Reference":
            return {"tenantId": "town", "id": "ref", "sourceUri": "https://town.example/item", "title": "Town budget",
                    "curationStatus": getattr(context, "reference_status", "pending"), "curationStatusUpdatedAt": "2026-12-02T12:00:00Z"}
        return live.get(key)
    s.client.get_record = get_record
    env = patch.dict("os.environ", {"PAPYRUS_STORY_RELATION_TABLE": "Relations"})
    env.start()
    context.add_cleanup(env.stop)


@when("the trusted relation stream delivers the same symmetric link twice")
def deliver_link(context):
    from datetime import datetime
    from unittest.mock import patch
    s = context.published_spime
    data = record("Relations", 21, new={"id": "link", "predicate": "see_also", "subjectKind": "item", "objectKind": "item", "tenantId": "town",
                                        "subjectLineageId": "a", "objectLineageId": "b", "relationState": "current", "createdAt": "2030-12-31T23:59:59Z"})
    if hasattr(context, "reference_status"):
        data["dynamodb"]["NewImage"].update(objectKind={"S": "reference"}, objectId={"S": "ref"})
    data.update(eventSource="aws:dynamodb", eventSourceARN="arn:aws:dynamodb:us-east-1:123456789012:table/Relations/stream/2026-01-01")
    data["dynamodb"]["ApproximateCreationDateTime"] = datetime.fromisoformat(AT).timestamp()
    with patch.object(s.handler, "authoring_client", return_value=s.client), patch.object(s.handler, "projection_configured", return_value=True), \
            patch.object(s.handler, "schedule_projection_task", side_effect=lambda task, why: not s.refreshes.append(task)):
        for _ in range(2):
            assert s.handler.handler({"Records": [data]}, None) == {"batchItemFailures": []}


@then("both activity partitions keep one {visibility} link change with the original date")
def two_changes(context, visibility):
    from papyrus_content.projection.spimes import build_public_spime
    from papyrus_content.spime_query import story_activity_page
    s = context.published_spime
    for story in ("a", "b"):
        events = story_activity_page("town", story, dynamodb=s.db, table_name="Activity")["items"]
        row, = [r for r in events if r.get("sourceId") == "link"]
        assert row["visibility"] == visibility and row["occurredAt"] == "2026-12-08T16:15:00.000Z"
        history = build_public_spime(SimpleNamespace(published_at="2026-11-02T10:00:00Z"), [row],
                                    rollout_at="2026-12-01T00:00:00Z", load_version=lambda _: None)
        assert history.updated_at == (row["occurredAt"] if visibility == "public" else None)
    assert {task["itemId"] for task in s.refreshes} == ({"a-item", "b-item"} if visibility == "public" else set())

@given("the related external source has {status} curation")
def source_curation(context, status):
    context.reference_status = status


@then("only the story partition keeps one {visibility} source change")
def source_changed(context, visibility):
    from papyrus_content.spime_query import story_activity_page
    s = context.published_spime
    row, = story_activity_page("town", "a", dynamodb=s.db, table_name="Activity")["items"]
    assert row["visibility"] == visibility and row["sourceId"] == "link"
    assert "publicEvidence" not in row and "https://town.example/item" not in json.dumps(row)
    assert {task["itemId"] for task in s.refreshes} == ({"a-item"} if visibility == "public" else set())
