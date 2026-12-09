"""Drive the deployed multi-source stream handler with DynamoDB wire-format records."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

from behave import given, then, when
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE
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
    review = dict(id="rr", tenantId="tenant", subject=json.dumps({"type": "story", "id": "a"}), state="open")
    answer = dict(review, state="answered", answer=json.dumps({"decision": "approve", "feedback": "private phrase", "by": "editor", "at": AT}))
    context.source_records = [record("Message", 1, new=message), record("ModelAttachment", 2, new=attachment),
                              record("ReviewRequest", 3, old=review, new=answer),
                              record("Message", 4, new=dict(message, tenantId="other")),
                              record("ModelAttachment", 5, old=attachment, new=dict(attachment, updatedAt=AT)),
                              record("ReviewRequest", 6, old=answer, new=dict(answer, updatedAt=AT)),
                              record("Message", 7, new=dict(message, id="operator", authorSub=None, authorKind="operator"))]


@given("a tag and picture replacement on the same story")
def relations(context):
    photo = dict(id="photo", itemId="v1", storagePath="media/old.webp")
    tag = dict(id="t", itemId="v1", tagId="tag", tagSlug="food")
    context.source_records = [record("ItemTag", 4, new=tag),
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
           "PAPYRUS_STORY_SOURCE_STREAMS": json.dumps([{"table": t, "stream": t} for t in ("ModelAttachment", "ItemTag", "MediaAsset")])}
    for _ in range(2):
        result = module.handler({"Records": context.source_records}, index=SimpleNamespace(document=lambda: {}), send=lambda _: None,
                             environment=env, dynamo=SimpleNamespace(put_item=put), item_of=lambda _: {"id": "v1", "lineageId": "a", "tenantId": "tenant"},
                             thread_of=lambda _: {"tenantId": "tenant", "primaryAnchorKind": "item", "primaryAnchorLineageId": "a", "threadKind": "story_reporting"})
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


@then("the tagged story keeps its changed metadata once")
def changed(context):
    rows = context.source_rows
    assert len(rows) == 2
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
    records = [data]
    if getattr(context, "restore_link", False):
        row = data["dynamodb"]["NewImage"]
        retired = dict(row, relationState={"S":"superseded"})
        for event_id, before, after in (("removed", row, retired), ("reinstated", retired, row)):
            records.append({**data, "eventID": event_id, "eventName": "MODIFY", "dynamodb": {**data["dynamodb"], "OldImage": before, "NewImage": after}})
    with patch.object(s.handler, "authoring_client", return_value=s.client), patch.object(s.handler, "projection_configured", return_value=True), \
            patch.object(s.handler, "schedule_projection_task", side_effect=lambda task, why: not s.refreshes.append(task)):
        for _ in range(2):
            assert s.handler.handler({"Records": records}, None) == {"batchItemFailures": []}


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
                                    rollout_at="2026-12-01T00:00:00Z")
        assert history.updated_at == (row["occurredAt"] if visibility == "public" else None)
        if visibility == "public":
            from papyrus_content.projection.standard.spimes import SpimePresentation
            from papyrus_content.markus_renderer.convert import convert_text_in_process
            changes = SpimePresentation(lambda: history, convert_text_in_process, {}, "en", "iso", "en").comparison(history.events[0])
            assert "Related link" in changes and "Absent" in changes and "Present" in changes
            assert "subjectLineageId" not in changes and "a-item" not in changes and "b-item" not in changes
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

@given("the link was later removed and reinstated")
def reinstate_link(context):
    context.restore_link = True


@then("both stories preserve all three public changes in their own partitions")
def three_changes(context):
    from papyrus_content.spime_query import story_activity_page
    s = context.published_spime
    for story in ("a", "b"):
        rows = story_activity_page("town", story, dynamodb=s.db, table_name="Activity")["items"]
        assert [(r["operationId"], r["after"]) for r in rows if r["visibility"] == "public"] == [
            ("removed", "superseded"), ("reinstated", "current"), ("change-21", "current")]


@when("its shared backend receives the parent deletion {order} the tag and image")
def shared_source_order(context, order):
    from unittest.mock import patch
    from papyrus_content.tenant_context import current_tenant_context
    s = context.published_spime
    source_names = ["Item", "MediaAsset", "ItemTag", "Message"]
    env = {TENANCY_MODE_ENVIRONMENT_VARIABLE: "shared", "PAPYRUS_PRIVATE_SOURCE_TABLES": json.dumps([{"name": name, "model": name} for name in source_names])}
    tenant = "news-a"
    old = {"tenantId": tenant, "id": "lost", "lineageId": "story", "type": "article"}
    parent = record("Item", 1, old=old)
    foreign = record("Item", 2, old={**old, "tenantId": "news-b"})
    photo = record("MediaAsset", 3, old={"id":"photo", "tenantId": tenant, "itemId": "lost", "storagePath": "media/removed"})
    tag = record("ItemTag", 4, old={"id":"tag", "tenantId": tenant, "itemId": "lost", "tagSlug": "economy"})
    anonymous = record("ItemTag", 5, old={"id":"untagged", "itemId":"lost", "tagSlug": "secret"})
    switched = record("MediaAsset", 6, old={"id": "photo", "itemId": "lost", "tenantId": "news-b"},
                      new={"id": "photo", "itemId": "lost", "tenantId": tenant, "storagePath": "media/foreign"})
    records = [foreign, anonymous, switched] + ([parent, photo, tag] if order == "before" else [photo, tag, parent])
    for data in records:
        data.update(eventSource="aws:dynamodb", eventSourceARN=f'arn:aws:dynamodb:us-east-1:123456789012:table/{data["eventSourceARN"]}/stream/2026-12-01')
    with patch.dict("os.environ", env), patch.object(s.handler, "authoring_client", side_effect=lambda: SimpleNamespace(
            tenant_id=current_tenant_context().tenant_id, get_record=lambda model, key: None)):
        for _ in range(2):
            assert s.handler.handler({"Records": records}, None) == {"batchItemFailures": []}


@then("the original tenant keeps exactly one tag change and one picture change")
def recovered_children(context):
    from papyrus_content.spime_query import story_activity_page
    db = context.published_spime.db
    rows = story_activity_page("news-a", "story", dynamodb=db, table_name="Activity")["items"]
    assert {(r["kind"], r["sourceId"]) for r in rows} == {("image_changed", "photo"), ("tag_changed", "tag")}
    assert len(rows) == 2 and all(r["versionId"] == "lost" and r["visibility"] == "private" for r in rows)


@then("a different tenant and a tenantless legacy row cannot claim those changes")
def unrelated_owner(context):
    from papyrus_content.spime_query import story_activity_page
    db = context.published_spime.db
    assert not story_activity_page("news-b", "story", dynamodb=db, table_name="Activity")["items"]
    assert not story_activity_page(None, "story", dynamodb=db, table_name="Activity")["items"]


def trusted_record(model, number, row):
    data = record(model, number, new=row)
    data.update(eventSource="aws:dynamodb", eventSourceARN=f"arn:aws:dynamodb:us-east-1:123456789012:table/{model}/stream/2026-12-01")
    return data


def source_client(context):
    from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient
    from papyrus_content.tenant_context import current_tenant_context
    client = PapyrusGraphQLAuthoringClient(endpoint="https://news.example/graphql", tenant_id=current_tenant_context().tenant_id)
    def graphql(query, variables):
        assert "tenantId" in query
        if "getMessageThread" in query:
            thread = variables["id"]
            return {"getMessageThread": {"id": thread, "tenantId": "town" if thread == "local" else "other", "threadKind": "story_reporting",
                                         "primaryAnchorKind": "item", "primaryAnchorLineageId": "a"}}
        assert "listItemsByLineageAndVersion" in query
        lineage = variables["lineageId"]
        return {"listItemsByLineageAndVersion": {"items": [{"lineageId": lineage, "tenantId": "town" if lineage == "a" else "other"}]}}
    client.graphql = graphql
    return client


def deliver_source(context, model, records, mode):
    from unittest.mock import patch
    env = {TENANCY_MODE_ENVIRONMENT_VARIABLE: mode, "PAPYRUS_TENANT_ID": "town",
           "PAPYRUS_PRIVATE_SOURCE_TABLES": json.dumps([{"name": model, "model": model}])}
    handler = context.published_spime.handler
    with patch.dict("os.environ", env), patch.object(handler, "authoring_client", side_effect=lambda: source_client(context)):
        assert handler.handler({"Records": records}, None) == {"batchItemFailures": []}


@when("a shared editor posts one note in their own thread and another names a foreign thread")
def shared_notes(context):
    deliver_source(context, "Message", [
        trusted_record("Message", n, {"id": thread, "tenantId": "town", "threadId": thread, "authorSub": "editor", "authorKind": "staff"})
        for n, thread in enumerate(("local", "foreign"), 1)], "shared")


@when("a dedicated feed receives legacy review requests about an owned and a foreign lineage")
def dedicated_reviews(context):
    deliver_source(context, "ReviewRequest", [
        trusted_record("ReviewRequest", n, {"id": lineage, "state": "open", "subject": {"type": "story", "id": lineage}})
        for n, lineage in enumerate(("a", "b"), 1)], "dedicated")


def private_sources(context, lineage):
    from papyrus_content.spime_query import story_activity_page
    return [(r["kind"], r["sourceId"]) for r in story_activity_page("town", lineage, dynamodb=context.published_spime.db, table_name="Activity")["items"]]


@then("the owned story keeps just the note posted in its thread")
def shared_owned_note(context):
    assert private_sources(context, "a") == [("story_note", "local")]


@then("the owned story keeps just its private review request")
def dedicated_owned_review(context):
    assert private_sources(context, "a") == [("review_requested", "a")]
    assert not private_sources(context, "b")
