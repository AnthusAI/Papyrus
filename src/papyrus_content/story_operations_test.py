"""The Stories operations the site runs for ``storyCommand``: who may approve, what is conditional, what a delete removes and records."""
from __future__ import annotations

import copy
import json
import re

import pytest
import yaml
from boto3.dynamodb.types import TypeDeserializer

from procedures.newsroom.tests.fake_client import FakeAuthoringClient
from procedures.newsroom.tests.schedule_support import LINEAGE, Clock, FakeScheduler, new_story, service_for

from . import story_operations
from .command_runner import _revision
from .publishing import PublishError
from .story_operations import Caller, Services, retract_relation, run_story_operation

NOW = "2026-12-07T10:00:00Z"
EDITOR = Caller("Sam via cli", None, "cli-session")
AGENT = Caller("agent:sub-1", None, "mcp-session")
NEWSROOM = Caller("Sam", "sam-sub", "newsroom-session")
_decode = TypeDeserializer().deserialize


class Site(FakeAuthoringClient):
    """The authoring client of a site with a ``_prepared_payload`` as the real one has."""

    def _prepared_payload(self, model, record):
        return dict(record)


class FakeDynamo:
    """DynamoDB's TransactWriteItems over the fake client's Item table: each Update, Put and Delete checks its condition, and any failure cancels the whole transaction."""

    def __init__(self, client):
        self.client, self.requests = client, []

    def transact_write_items(self, TransactItems):  # noqa: N803 - boto3's name
        from botocore.exceptions import ClientError

        self.requests.append(copy.deepcopy(TransactItems))
        table = self.client.tables["Item"]
        staged = copy.deepcopy(table)
        events = dict(self.client.tables.get("StoryActivity", {}))
        media = copy.deepcopy(self.client.tables.get("MediaAsset", {}))
        for item in TransactItems:
            kind, body = next(iter(item.items()))
            if body["TableName"] == "MediaAsset":
                row = {key: _decode(value) for key, value in body["Item"].items()}
                if row["id"] in media:
                    raise ClientError({"Error": {"Code": "TransactionCanceledException", "Message": "cancelled"}, "CancellationReasons": [{"Code": "ConditionalCheckFailed"}]}, "TransactWriteItems")
                if isinstance(row.get("metadata"), (dict, list)):
                    row["metadata"] = json.dumps(row["metadata"], default=float)
                media[row["id"]] = row
                continue
            if body["TableName"] == "StoryActivity":
                event = {key: _decode(value) for key, value in body["Item"].items()}
                event_key = (event["storyKey"], event["eventKey"])
                assert event_key not in events
                events[event_key] = event
                continue
            values = {name: _decode(value) for name, value in (body.get("ExpressionAttributeValues") or {}).items()}
            names = body.get("ExpressionAttributeNames") or {}
            key = _decode(body["Key"]["id"]) if "Key" in body else None
            row = staged.get(key)
            condition = body.get("ConditionExpression") or ""
            ok = True
            if kind in ("Update", "Delete"):
                ok = row is not None
                if ok and "#state = :current" in condition:
                    ok = row.get("versionState") in ((values[":current"], values[":draft"]) if "#state = :draft" in condition else (values[":current"],))
                if ok and "#updated = :updated" in condition:
                    ok = row.get("updatedAt") == values[":updated"]
                if ok and "#updated = :expected" in condition:
                    ok = row.get("updatedAt") == values[":expected"]
            elif kind == "Put":
                put = {name: _decode(value) for name, value in body["Item"].items()}
                ok = put["id"] not in staged
            if not ok:
                raise ClientError({"Error": {"Code": "TransactionCanceledException", "Message": "cancelled"}, "CancellationReasons": [{"Code": "ConditionalCheckFailed"}]}, "TransactWriteItems")
            if kind == "Put":
                # GraphQL serializes native DynamoDB JSON values back to AWSJSON strings.
                for key in ("bodyIr", "metadata", "layout", "editorial"):
                    if isinstance(put.get(key), (dict, list)):
                        put[key] = json.dumps(put[key], default=float)
                staged[put["id"]] = put
            elif kind == "Delete":
                del staged[key]
            else:
                expression = body["UpdateExpression"]
                sets = re.search(r"SET (.*?)(?: REMOVE |$)", expression)
                for assignment in (sets.group(1).split(", ") if sets else []):
                    name, value = assignment.split(" = ")
                    field, stored = names[name], values[value]
                    # AppSync answers a JSON field as JSON text of what is stored: a map as its text, and text written there by mistake as text inside text.
                    row[field] = json.dumps(stored, default=float) if field in ("bodyIr", "metadata", "layout", "editorial") else stored
                removes = re.search(r"REMOVE (.*)$", expression)
                for name in (removes.group(1).split(", ") if removes else []):
                    row.pop(names[name], None)
        self.client.tables["StoryActivity"] = events
        self.client.tables["MediaAsset"] = media
        table.clear()
        table.update(staged)


class FakeS3:
    def __init__(self, fail=False):
        self.objects, self.deleted, self.fail = {}, [], fail

    def put_object(self, Bucket, Key, Body, ContentType=None):  # noqa: N803
        if self.fail:
            raise OSError("the bucket is unreachable")
        self.objects[Key] = Body

    def list_objects_v2(self, Bucket, Prefix, **_):  # noqa: N803
        return {"Contents": [{"Key": key} for key in self.objects if key.startswith(Prefix)], "IsTruncated": False}

    def delete_objects(self, Bucket, Delete):  # noqa: N803
        keys = [entry["Key"] for entry in Delete["Objects"]]
        for key in keys:
            self.objects.pop(key, None)
        self.deleted += keys
        return {"Deleted": [{"Key": key} for key in keys]}


class Recorder:
    """Stands in for the publish and unpublish the content-actions function passes."""

    def __init__(self, publish_error=None):
        self.published, self.unpublished, self.publish_error = [], [], publish_error

    def publish(self, arguments, actor, approved_by):
        self.published.append((arguments, actor, approved_by))
        if self.publish_error:
            raise self.publish_error
        return {"ok": True, "changed": True}

    def unpublish(self, arguments, actor):
        self.unpublished.append((arguments, actor))
        return {"ok": True, "changed": True}


class World:
    def __init__(self, **services):
        self.client = Site()
        new_story(self.client)
        self.client.tables["Item"][LINEAGE]["updatedAt"] = NOW
        self.recorder = Recorder()
        self.s3 = FakeS3()
        self.dynamo = FakeDynamo(self.client)
        self.services = Services(publish=self.recorder.publish, unpublish=self.recorder.unpublish, dynamodb=self.dynamo, item_table="Item", activity_table="StoryActivity", media_table="MediaAsset", media_bucket="media", s3=self.s3,
                                 project=lambda client, item_id: {"projected": True, "item": item_id}, clock=lambda: NOW, **services)

    @property
    def current(self):
        return next(row for row in self.client.tables["Item"].values() if row.get("lineageId") == LINEAGE and row.get("versionState") == "current")

    def quote(self):
        return {"lineageId": LINEAGE, "expectedCurrentVersionId": self.current["id"], "expectedRevision": _revision(self.current)}

    def run(self, name, caller=EDITOR, **arguments):
        return run_story_operation(name, arguments, self.client, caller, self.services)


def error_code(answer):
    assert answer["ok"] is False, answer
    return answer["errors"][0]["code"]


def test_update_dek_writes_the_dek_the_page_draws_and_drops_the_older_deck_key():
    """Gherkin: Given a Story whose front matter has a deck and a title; When an editor updates its dek; Then front matter has `dek` and no `deck` or `subtitle`, and `--subtitle` is not an option."""
    world = World()
    row = world.current
    metadata = json.loads(row["metadata"])
    metadata["frontMatterYaml"] = "title: T\ndeck: Old deck\n"
    row["metadata"] = json.dumps(metadata)
    answer = world.run("update", **world.quote(), dek="The new dek")
    assert answer["ok"] is True and answer["changed"] is True
    assert yaml.safe_load(json.loads(world.current["metadata"])["frontMatterYaml"]) == {"title": "T", "dek": "The new dek"}
    refused = world.run("update", **world.quote(), subtitle="Nope")
    assert refused["ok"] is False


def test_update_saves_a_conditional_version_with_merged_front_matter():
    world = World()
    old = world.current
    answer = world.run("update", **world.quote(), title="A better title", dek="Sub", reason="Rename")
    assert answer["ok"] is True and answer["changed"] is True and answer["versionNumber"] == 2
    new = world.current
    assert new["id"] == answer["versionId"] != old["id"] and yaml.safe_load(json.loads(new["metadata"])["frontMatterYaml"]) == {"title": "A better title", "dek": "Sub"}
    assert world.client.tables["Item"][old["id"]]["versionState"] == "superseded" and new["versionCreatedBy"] == "Sam via cli" and new["changeReason"] == "Rename"
    update, put, activity = world.dynamo.requests[0]
    assert activity["Put"]["TableName"] == "StoryActivity"
    assert "#updated = :updated" in update["Update"]["ConditionExpression"] and put["Put"]["ConditionExpression"] == "attribute_not_exists(id)"
    stale = world.run("update", lineageId=LINEAGE, expectedCurrentVersionId=old["id"], expectedRevision=_revision(old), title="Again")
    assert error_code(stale) == "stale_version"
    assert world.run("update", **world.quote(), title="A better title")["changed"] is False


def test_update_refuses_a_taken_slug():
    world = World()
    other = dict(world.current, id="other-1", lineageId="other", slug="taken")
    world.client.tables["Item"]["other-1"] = other
    assert error_code(world.run("update", **world.quote(), slug="taken")) == "slug-taken"
    assert error_code(world.run("update", **world.quote(), slug="Not A Slug")) == "invalid-slug"
    assert error_code(world.run("update", **world.quote(), section="no-such-section")) == "unknown-section"
    assert world.run("update", **world.quote(), slug="free-slug")["ok"] is True and world.current["slug"] == "free-slug"


def test_move_stage_is_conditional_and_refuses_lifecycle_stages():
    world = World()
    for stage, verb in (("published", "stories publish"), ("spiked", "stories spike"), ("retired", "stories retire")):
        refused = world.run("move_stage", **world.quote(), stage=stage)
        assert error_code(refused) == "use-verb" and verb in refused["errors"][0]["message"]
    quote = world.quote()
    answer = world.run("move_stage", **quote, stage="held", reason="Waiting on the source")
    assert answer["ok"] is True and answer["from"] == "reporting" and world.current["stage"] == "held"
    assert json.loads(world.current["metadata"])["stageMoves"][-1]["by"] == "Sam via cli"
    assert "#updated = :expected" in world.dynamo.requests[-1][0]["Update"]["ConditionExpression"]
    assert error_code(world.run("move_stage", **quote, stage="reporting")) == "stale_version"   # the revision the first move changed
    assert world.current["stage"] == "held"


def test_moving_a_story_keeps_everything_its_version_carries():
    """A move wrote the metadata as text where the row holds a map; the checklist, refreshed right after, could not read it, took it for empty and saved the empty one over it:
    the front matter (sources, cover, authorship), the citation check and the outline were gone (PPY-3147e8)."""
    world = World()
    row = world.client.tables["Item"][world.current["id"]]
    kept = {**json.loads(row.get("metadata") or "{}"), "citationCheck": {"by": "agent"}, "outline": {"versionNumber": 1}}
    row["metadata"] = json.dumps(kept)
    assert kept["frontMatterYaml"]
    world.run("move_stage", **world.quote(), stage="held", reason="Waiting on the source")
    after = json.loads(world.current["metadata"])
    assert isinstance(after, dict) and {key: after.get(key) for key in kept} == kept and after["stageMoves"][-1]["to"] == "held"
    world.run("spike", **world.quote(), reason="Not enough sources")
    assert json.loads(world.current["metadata"])["frontMatterYaml"] == kept["frontMatterYaml"]


def test_metadata_that_cannot_be_read_is_refused_never_replaced():
    from .item_front_matter import UnreadableMetadata, metadata_to_change
    from .story_checklist import sync_quietly

    assert metadata_to_change({"id": "s-1"}) == {} and metadata_to_change({"id": "s-1", "metadata": '{"a": 1}'}) == {"a": 1}
    for unreadable in (json.dumps(json.dumps({"frontMatterYaml": "title: T"})), "not json", "[1]"):
        with pytest.raises(UnreadableMetadata, match="nothing was changed"):
            metadata_to_change({"id": "s-1", "metadata": unreadable})
    world = World()
    row = world.client.tables["Item"][world.current["id"]]
    row["metadata"] = stored = json.dumps(row["metadata"])   # the text inside text a move used to leave
    sync_quietly(world.client, LINEAGE)
    assert world.client.tables["Item"][row["id"]]["metadata"] == stored, "the checklist refresh leaves it for a repair"


def test_spike_refuses_a_published_story():
    world = World()
    world.client.tables["PublishedItem"] = {f"published-{LINEAGE}": {"id": f"published-{LINEAGE}", "sourceItemId": LINEAGE}}
    refused = world.run("spike", **world.quote(), reason="No")
    assert error_code(refused) == "story-published" and "stories unpublish" in refused["errors"][0]["message"]
    world.client.tables["PublishedItem"].clear()
    assert world.run("spike", **world.quote(), reason="Not enough sources")["stage"] == "spiked"


def test_publish_from_a_signed_in_cli_or_mcp_session_approves_as_that_session():
    for caller in (EDITOR, AGENT):
        world = World()
        assert world.run("publish", caller, lineageId=LINEAGE, expectedCurrentVersionId=world.current["id"])["ok"] is True
        arguments, actor, approver = world.recorder.published[0]
        assert approver == caller.actor and actor == caller.actor and arguments == {"id": world.current["id"], "async": True}


def test_publish_with_no_signed_in_session_approves_nothing():
    for caller in (Caller("Sam", "sam-sub", "direct-session"), Caller("papyrus-run", None, "iam")):
        world = World()
        assert world.run("publish", caller, lineageId=LINEAGE, expectedCurrentVersionId=world.current["id"])["ok"] is True
        assert world.recorder.published[0][2] is None


def test_publish_from_the_newsroom_passes_the_person():
    world = World()
    world.run("publish", NEWSROOM, lineageId=LINEAGE, expectedCurrentVersionId=world.current["id"])
    assert world.recorder.published[0][2] == "sam-sub"


def test_publish_needing_approval_answers_with_the_request_the_gate_filed():
    world = World()
    world.recorder.publish_error = PublishError("approval-required", "Review request rr-publish-1 was filed.", details={"reviewRequestId": "rr-publish-1"})
    refused = world.run("publish", lineageId=LINEAGE, expectedCurrentVersionId=world.current["id"])
    assert error_code(refused) == "approval-required" and "rr-publish-1" in refused["errors"][0]["message"]
    assert refused["details"] == {"reviewRequestId": "rr-publish-1"}
    world.recorder.publish_error = PublishError("checklist-open", "Steps are open.", details={"openSteps": [{"key": "draft"}]})
    other = world.run("publish", lineageId=LINEAGE, expectedCurrentVersionId=world.current["id"])
    assert error_code(other) == "checklist-open" and other["details"] == {"openSteps": [{"key": "draft"}]}
    assert error_code(world.run("publish", lineageId=LINEAGE, expectedCurrentVersionId="an-older-one")) == "stale_version"


def test_unpublish_requires_the_published_version_and_a_reason():
    world = World()
    assert error_code(world.run("unpublish", lineageId=LINEAGE, expectedCurrentVersionId=world.current["id"], reason="Correction")) == "not-published"
    world.client.tables["Item"][LINEAGE].update(status="published", versionState="current")
    world.client.tables["PublishedItem"] = {f"published-{LINEAGE}": {"id": f"published-{LINEAGE}", "sourceItemId": LINEAGE}}
    assert error_code(world.run("unpublish", lineageId=LINEAGE, expectedCurrentVersionId="not-the-published-one", reason="Correction")) == "stale_version"
    assert error_code(world.run("unpublish", lineageId=LINEAGE, expectedCurrentVersionId=LINEAGE, reason="  ")) == "invalid-input"
    assert world.run("unpublish", lineageId=LINEAGE, expectedCurrentVersionId=LINEAGE, reason="Correction")["ok"] is True
    assert world.recorder.unpublished == [({"id": LINEAGE, "async": True}, "Sam via cli")]


class Serving:
    primary, enabled, public = "en", ("en", "es-419"), ("en",)

    def __init__(self, automation="SITE.story-localize"):
        from .language_serving import AutoTranslation

        self.auto = AutoTranslation(automation) if automation else None


def publish_the_story(world):
    world.client.tables["Item"][LINEAGE].update(status="published", versionNumber=1)
    world.client.tables["PublishedItem"] = {f"published-{LINEAGE}": {"id": f"published-{LINEAGE}", "sourceItemId": LINEAGE}}


def test_localize_requires_a_published_story_and_an_enabled_language(monkeypatch):
    world = World()
    monkeypatch.setattr(story_operations, "_serving", lambda client: ({"languages": {}}, Serving()))
    assert error_code(world.run("localize", lineageId=LINEAGE, language="es-419")) == "not-published"
    publish_the_story(world)
    refused = world.run("localize", lineageId=LINEAGE, language="fr")
    assert error_code(refused) == "language-not-enabled" and "es-419" in refused["errors"][0]["message"]
    assert error_code(world.run("localize", lineageId=LINEAGE, language="en")) == "language-not-enabled"
    monkeypatch.setattr(story_operations, "_serving", lambda client: ({"languages": {}}, Serving(automation=None)))
    assert error_code(world.run("localize", lineageId=LINEAGE, language="es-419")) == "no-translation-automation"


def test_localize_writes_the_desired_state_record(monkeypatch):
    world = World()
    publish_the_story(world)
    monkeypatch.setattr(story_operations, "_serving", lambda client: ({"languages": {}}, Serving()))
    answer = world.run("localize", lineageId=LINEAGE, language="es-419")
    request = world.client.tables["LocalizationRequest"][f"{LINEAGE}#es-419"]
    assert answer["request"]["state"] == "wanted" and request["sourceVersionId"] == LINEAGE and request["requestedBy"] == "Sam via cli" and request["automationId"] == "SITE.story-localize"
    assert request["publish"] is True   # the site publishes clean translations (languages.auto.publish), whoever asked for this one


def test_localize_leaves_the_translation_unpublished_only_when_the_site_does_not_publish_them(monkeypatch):
    from .language_serving import AutoTranslation

    world = World()
    publish_the_story(world)
    serving = Serving()
    serving.auto = AutoTranslation("SITE.story-localize", publish=False)
    monkeypatch.setattr(story_operations, "_serving", lambda client: ({"languages": {}}, serving))
    world.run("localize", lineageId=LINEAGE, language="es-419")
    assert world.client.tables["LocalizationRequest"][f"{LINEAGE}#es-419"]["publish"] is False


def test_list_localizations_reports_each_enabled_language(monkeypatch):
    world = World()
    publish_the_story(world)
    monkeypatch.setattr(story_operations, "_serving", lambda client: ({"languages": {}}, Serving()))
    first = world.run("list_localizations", lineageId=LINEAGE)
    assert [(row["language"], row["request"], row["translation"], row["upToDate"]) for row in first["languages"]] == [("es-419", None, None, False)]
    world.run("localize", lineageId=LINEAGE, language="es-419")
    wanted = world.run("list_localizations", lineageId=LINEAGE)["languages"][0]
    assert wanted["request"]["state"] == "wanted" and wanted["upToDate"] is False
    world.client.tables["LocalizationRequest"][f"{LINEAGE}#es-419"]["state"] = "saved"
    assert world.run("list_localizations", lineageId=LINEAGE)["languages"][0]["upToDate"] is True


def current_relation(client, relation_id, state="current", **fields):
    row = {"id": relation_id, "relationState": state, "predicate": "uses_evidence", "subjectKind": "item", "subjectLineageId": LINEAGE, "objectKind": "reference", "objectLineageId": "ref-1",
           "subjectStateKey": f"item#{LINEAGE}#{state}", "objectStateKey": f"reference#ref-1#{state}", "metadata": "{}", **fields}
    client.tables.setdefault("SemanticRelation", {})[relation_id] = row
    return row


def test_unlink_retracts_and_is_idempotent():
    world = World()
    world.client.tables["Reference"] = {"ref-1": {"id": "ref-1", "lineageId": "ref-1", "versionState": "current", "curationStatus": "accepted"}}
    row = current_relation(world.client, "rel-1", objectId="ref-1")
    first = world.run("unlink_reference", lineageId=LINEAGE, reference="ref-1")
    assert first["ok"] is True and first["outcome"] == "retracted"
    stored = world.client.tables["SemanticRelation"]["rel-1"]
    assert stored["relationState"] == "superseded" and stored["subjectStateKey"] == f"item#{LINEAGE}#superseded" and json.loads(stored["metadata"])["retractedBy"] == "Sam via cli"
    assert world.run("unlink_reference", lineageId=LINEAGE, reference="ref-1")["outcome"] == "absent"
    assert retract_relation(world.client, None, actor="x") == {"outcome": "absent"} and row["id"] == "rel-1"


def test_retire_undo_that_republishes_publishes_in_the_same_call_as_the_signed_in_session(monkeypatch):
    from . import story_retire

    world = World(projector=lambda client: None, schedule=lambda client: None)
    plan = story_retire.RetirePlan(LINEAGE, LINEAGE, LINEAGE, "robots", "article", undo=True, republish=True)
    monkeypatch.setattr(story_retire, "plan_retire", lambda *args, **kwargs: plan)
    applied = []
    monkeypatch.setattr(story_retire, "apply_retire", lambda client, plan, **kwargs: applied.append(plan.republish))
    answer = world.run("retire", AGENT, **world.quote(), undo=True)
    assert answer["ok"] is True and answer["republished"] is True and answer["versionId"] == LINEAGE
    assert applied == [False]   # the bare publish inside apply_retire is not used
    arguments, actor, approver = world.recorder.published[0]
    assert arguments == {"id": LINEAGE, "async": True} and actor == AGENT.actor and approver == AGENT.actor
    monkeypatch.setattr(story_retire, "plan_retire", lambda *args, **kwargs: (_ for _ in ()).throw(story_retire.RetireRefused("t is not published")))
    assert error_code(world.run("retire", **world.quote())) == "retire-refused"


def test_retire_dry_run_answers_the_plan_and_writes_nothing(monkeypatch):
    from . import story_retire

    world = World(projector=lambda client: None, schedule=lambda client: None)
    plan = story_retire.RetirePlan(LINEAGE, LINEAGE, LINEAGE, "robots", "article", changes=[("unpublish", "the page comes down")])
    monkeypatch.setattr(story_retire, "plan_retire", lambda *args, **kwargs: plan)
    monkeypatch.setattr(story_retire, "apply_retire", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("a dry run wrote")))
    monkeypatch.setattr(story_retire, "withdraw_announcements", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("a dry run withdrew")))
    answer = world.run("retire", **world.quote(), dryRun=True)
    assert answer["ok"] and answer["applied"] is False
    assert answer["changes"] == [{"label": "unpublish", "text": "the page comes down"}]
    assert "redirects" not in answer and "redirectTo" not in answer


def add_everything_a_story_owns(world):
    client = world.client
    versions = [row["id"] for row in client.tables["Item"].values() if row.get("lineageId") == LINEAGE]
    newer = world.run("update", **world.quote(), title="Version two")["versionId"]
    client.tables["Item"]["step-1"] = {"id": "step-1", "lineageId": "step-1", "type": "sub-task", "parentLineageId": LINEAGE, "versionState": "current"}
    client.tables["MediaAsset"] = {"media-1": {"id": "media-1", "itemId": newer}}
    client.tables["ModelAttachment"] = {"att-1": {"id": "att-1", "ownerId": newer}, "att-2": {"id": "att-2", "ownerId": LINEAGE}}
    world.s3.objects[f"newsroom/payloads/item/{newer}/body.json"] = b"{}"
    for state in ("current", "superseded", "rejected"):
        current_relation(client, f"rel-{state}", state)
    current_relation(client, "rel-in", "current", subjectLineageId="other", objectKind="item", objectLineageId=LINEAGE, subjectStateKey="item#other#current", objectStateKey=f"item#{LINEAGE}#current")
    client.tables["LocalizationRequest"] = {f"{LINEAGE}#es-419": {"id": f"{LINEAGE}#es-419", "state": "saved"}}
    return [*versions, newer]


def deletable(monkeypatch, **services):
    world = World(schedule=lambda client: service_for(client, FakeScheduler(), Clock(NOW)), **services)
    monkeypatch.setattr(story_operations, "_serving", lambda client: ({"languages": {}}, Serving()))
    return world


def test_delete_refuses_while_published(monkeypatch):
    world = deletable(monkeypatch)
    publish_the_story(world)
    refused = world.run("delete", **world.quote(), reason="Duplicate")
    assert error_code(refused) == "story-published" and "stories unpublish" in refused["errors"][0]["message"] and not world.s3.objects and not world.dynamo.requests


def test_delete_refuses_without_a_reason(monkeypatch):
    world = deletable(monkeypatch)
    assert error_code(world.run("delete", **world.quote(), reason="   ")) == "invalid-input"
    assert error_code(run_story_operation("delete", {**world.quote(), "reason": ""}, world.client, EDITOR, world.services)) == "invalid-input"
    assert world.current["id"] == LINEAGE and not world.s3.objects


def test_delete_refuses_a_story_with_translations(monkeypatch):
    world = deletable(monkeypatch)
    world.client.tables["Item"]["item-articles-robots--es-419"] = {"id": "item-articles-robots--es-419", "lineageId": "item-articles-robots--es-419", "versionState": "current", "versionNumber": 1}
    refused = world.run("delete", **world.quote(), reason="Duplicate")
    assert error_code(refused) == "has-translations" and "es-419" in refused["errors"][0]["message"] and not world.s3.objects


def test_delete_writes_the_audit_first_and_stops_if_it_fails(monkeypatch):
    world = deletable(monkeypatch)
    world.s3.fail = True
    refused = world.run("delete", **world.quote(), reason="Duplicate")
    assert error_code(refused) == "audit-failed" and "nothing was deleted" in refused["errors"][0]["message"] and world.current["id"] == LINEAGE and not world.dynamo.requests
    world.s3.fail = False
    world.run("delete", **world.quote(), reason="Duplicate")
    (key, body), = [(key, json.loads(value)) for key, value in world.s3.objects.items() if key.startswith("audit/story-deletions/")]
    assert key == f"audit/story-deletions/{LINEAGE}/{NOW}.json"
    assert body == {"lineageId": LINEAGE, "title": body["title"], "actor": "Sam via cli", "person": None, "lane": "cli-session", "reason": "Duplicate", "at": NOW, "versionIds": [LINEAGE]}
    assert world.dynamo.requests and "Delete" in world.dynamo.requests[0][0]


def test_delete_commit_is_conditional_on_the_revision(monkeypatch):
    world = deletable(monkeypatch)
    quote = world.quote()
    world.client.tables["Item"][LINEAGE]["updatedAt"] = "2026-12-07T11:00:00Z"   # someone saved in between
    assert error_code(world.run("delete", **quote, reason="Duplicate")) == "stale_version" and LINEAGE in world.client.tables["Item"] and not world.s3.objects
    quote = world.quote()
    stale_row = dict(world.current)

    class Racing(FakeDynamo):
        def transact_write_items(self, TransactItems):   # noqa: N803 - the revision changes after the check and before the write
            world.client.tables["Item"][LINEAGE]["updatedAt"] = "2026-12-07T12:00:00Z"
            super().transact_write_items(TransactItems)

    world.services.dynamodb = Racing(world.client)
    raced = world.run("delete", **quote, reason="Duplicate")
    assert error_code(raced) == "stale_version" and LINEAGE in world.client.tables["Item"] and stale_row["id"] == LINEAGE


def test_delete_removes_versions_steps_media_attachments_payloads_relations_requests_and_schedules(monkeypatch):
    world = deletable(monkeypatch)
    version_ids = add_everything_a_story_owns(world)
    answer = world.run("delete", **world.quote(), reason="Duplicate")
    assert answer["ok"] is True
    assert answer["deleted"] == {"versions": 2, "checklistSteps": 1, "mediaAssets": 1, "attachments": 2, "payloadFiles": 1, "relations": 4, "localizationRequests": 1, "schedules": 0}
    items = world.client.tables["Item"]
    assert not [row for row in items.values() if row.get("lineageId") == LINEAGE] and "step-1" not in items and len(version_ids) == 2
    for table in ("MediaAsset", "ModelAttachment", "SemanticRelation", "LocalizationRequest"):
        assert not world.client.tables.get(table), table
    assert not [key for key in world.s3.objects if key.startswith("newsroom/payloads/")]


def test_delete_projects_pages_away_and_calls_the_search_hook(monkeypatch):
    world = deletable(monkeypatch)
    calls = []
    monkeypatch.setattr("papyrus_content.search_document_hooks.story_removed", lambda client, lineage: calls.append(lineage) or {"state": "removed"})
    quote = world.quote()
    answer = world.run("delete", **quote, reason="Duplicate")
    assert answer["projection"] == {"projected": True, "item": quote["expectedCurrentVersionId"]}
    assert calls == [LINEAGE] and answer["searchDocument"] == {"state": "removed"} and answer["audit"]["key"].startswith("audit/story-deletions/")


def test_search_hook_reports_no_search_document_when_absent(monkeypatch):
    import sys

    from . import search_document_hooks

    monkeypatch.setitem(sys.modules, "papyrus_content.search_document", None)   # not importable
    monkeypatch.setattr(search_document_hooks.importlib, "import_module", lambda name: (_ for _ in ()).throw(ModuleNotFoundError(name=name)))
    assert search_document_hooks.story_removed(object(), LINEAGE) == {"state": "no-search-document"}


def test_search_hook_calls_the_search_slice_when_it_exists(monkeypatch):
    from types import SimpleNamespace

    from . import search_document_hooks

    seen = []
    monkeypatch.setattr(search_document_hooks.importlib, "import_module", lambda name: SimpleNamespace(remove_story=lambda client, lineage: seen.append((name, lineage)) or {"state": "removed"}))
    assert search_document_hooks.story_removed("client", "s1") == {"state": "removed"} and seen == [("papyrus_content.search_document", "s1")]


def test_an_unknown_operation_and_bad_arguments_are_refusals_not_errors():
    world = World()
    assert error_code(world.run("nonsense")) == "unknown-operation"
    assert error_code(world.run("publish", lineageId=LINEAGE)) == "invalid-input"
    assert error_code(world.run("publish", lineageId=LINEAGE, expectedCurrentVersionId="v", extra="x")) == "invalid-input"
    assert error_code(world.run("publish", lineageId="no-such-story", expectedCurrentVersionId="v")) == "not-found"


def test_a_conditional_update_removes_fields_set_to_none_and_needs_a_revision():
    world = World()
    row = world.current
    services = world.services
    story_operations.conditional_update_current(services, row, {"id": row["id"], "stage": "idea", "scheduledPublishAt": None, "updatedAt": "2026-12-03T17:01:00Z"})
    expression = world.dynamo.requests[0][0]["Update"]["UpdateExpression"]
    assert expression.startswith("SET #f0 = :f0") and "REMOVE #f1" in expression
    with pytest.raises(ValueError, match="revision"):
        story_operations.conditional_update_current(services, {"id": "x"}, {"stage": "idea"})


# --- a Story that was created and never saved, and what a write leaves to say ----------------------------------------------------------------------

def never_saved(world, *, covered=True):
    """A Story as ``stories create`` leaves it: its one version is a draft, no save has made a current one. ``covered`` records the coverage step, which an idea needs before it moves on."""
    created = world.run("create", title="Fresh idea", stage="idea")
    assert created["ok"] is True, created
    if covered:
        from .story_checklist import set_step

        # Use a different second from the create clock so this write invalidates the creation revision.
        set_step(world.client, created["lineageId"], "coverage", "done", actor={"kind": "person", "label": "Editor"}, note="Checked the archive.", now="2026-12-07T10:00:01Z")
    row = world.client.tables["Item"][created["versionId"]]
    assert row["versionState"] == "draft"
    return created, row


def test_a_story_never_saved_is_updated_and_moved_by_the_verbs_that_quote_it():
    world = World()
    created, row = never_saved(world)
    quote = {"lineageId": created["lineageId"], "expectedCurrentVersionId": row["id"], "expectedRevision": created["revision"]}
    assert error_code(world.run("move_stage", **quote, stage="reporting")) == "stale_version"
    quote = {**quote, "expectedRevision": _revision(row)}
    moved = world.run("move_stage", **quote, stage="reporting")
    assert moved["ok"] is True and moved["changed"] is True and world.client.tables["Item"][row["id"]]["stage"] == "reporting", moved
    again = {**quote, "expectedRevision": moved["revision"]}
    updated = world.run("update", **again, title="Fresh idea, retitled")
    assert updated["ok"] is True and updated["changed"] is True and updated["versionNumber"] == 2, updated
    assert world.client.tables["Item"][row["id"]]["versionState"] == "superseded" and world.client.tables["Item"][updated["versionId"]]["versionState"] == "current"
    stale = world.run("update", **again, title="Third")   # the old draft is superseded: quoting it is stale, as for any superseded version
    assert error_code(stale) == "stale_version"


def test_a_story_never_saved_is_read_by_show_and_next_steps():
    from .command_runner import Principal, StaffReads

    world = World()
    created, row = never_saved(world)
    class Reading(StaffReads):
        def _story_versions(self, lineage_id):
            return self.client.list_by_index("itemsByLineageAndVersion", lineage_id)

    staff = Reading(world.client)
    principal = Principal("staff", "cli")
    shown = staff._story_current(principal, lineageId=created["lineageId"])
    assert shown["story"]["id"] == row["id"]
    assert staff.story_procedure_show(principal, lineageId=created["lineageId"])["procedure"]["steps"]


def test_a_draft_beside_a_current_version_is_never_the_working_record():
    from .story_reporting import working_rows

    rows = [{"id": "a", "versionState": "superseded"}, {"id": "b", "versionState": "current"}, {"id": "c", "versionState": "draft"}]
    assert [row["id"] for row in working_rows(rows)] == ["b"]
    assert [row["id"] for row in working_rows(rows[:1] + rows[2:])] == ["c"]
    assert working_rows(rows[:1]) == []


def test_create_and_move_stage_bring_the_checklist_up_to_date_and_name_the_next_step():
    from .story_checklist import read_steps

    world = World()
    created, row = never_saved(world)
    lineage = created["lineageId"]
    assert read_steps(world.client, lineage), "create makes the Story's checklist"
    steps = created["nextSteps"]
    from .hints import Facts, select

    assert steps["stage"] == "idea" and steps["next"]["key"] and steps["versionId"] and "suggest" not in steps, steps
    assert all(hint["command"].startswith("papyrus ") for hint in select(Facts("stories create", result=created)))
    seen = []
    from . import story_checklist

    original = story_checklist.sync_quietly
    story_checklist.sync_quietly = lambda *args, **kwargs: (seen.append(args[1]), original(*args, **kwargs))[1]
    try:
        moved = world.run("move_stage", lineageId=lineage, expectedCurrentVersionId=row["id"], expectedRevision=_revision(row), stage="reporting")
    finally:
        story_checklist.sync_quietly = original
    assert moved["ok"] is True, moved
    assert seen and set(seen) == {lineage}, "a move brings the stored checklist up to date"
    from .hints.conditions import next_stage_named

    move = next_stage_named(Facts("stories set-stage", result=moved))   # the facts of the set-stage hint (an answer shows at most three hints, required and recommended first)
    assert moved["nextSteps"]["stage"] == "reporting" and move is None, moved["nextSteps"]   # development steps are open, so the move into review is not offered yet


def test_a_failing_reminder_never_fails_the_write(monkeypatch):
    from . import story_next_commands

    def broken(client, lineage):
        raise RuntimeError("no procedure")

    monkeypatch.setattr(story_next_commands, "follow_up", broken)
    world = World()
    created = world.run("create", title="Fresh idea")
    assert created["ok"] is True and created["nextSteps"]["error"].startswith("RuntimeError")


def test_apply_research_packet_runs_the_assignments_own_handler_as_the_signed_in_session(monkeypatch):
    from . import assignments_workflow

    world = World()
    world.client.tables["Assignment"] = {"assignment-1": {"id": "assignment-1", "itemLineageId": LINEAGE}, "assignment-2": {"id": "assignment-2", "itemLineageId": "another-story"}}
    seen = []
    monkeypatch.setattr(assignments_workflow, "apply_research_packet", lambda client, options: seen.append(options) or {"assignmentId": options["assignment"], "messageId": "message-1"})
    packet = json.dumps({"summary": "What was found.", "sources": [{"url": "https://example.com/a"}]})
    answer = world.run("apply_research_packet", AGENT, lineageId=LINEAGE, assignment="assignment-1", research=packet, researchMode="source_discovery")
    assert answer["ok"] is True and answer["messageId"] == "message-1" and answer["lineageId"] == LINEAGE
    assert seen[0]["assignment"] == "assignment-1" and seen[0]["actor-label"] == AGENT.actor and seen[0]["research-mode"] == "source_discovery"
    assert json.loads(seen[0]["research-json"]) == json.loads(packet)   # JSON text: a path is never read on the site
    assert error_code(world.run("apply_research_packet", AGENT, lineageId=LINEAGE, assignment="assignment-2", research=packet)) == "refused"
    assert error_code(world.run("apply_research_packet", AGENT, lineageId=LINEAGE, assignment="assignment-9", research=packet)) == "not-found"
    assert error_code(world.run("apply_research_packet", AGENT, lineageId=LINEAGE, assignment="assignment-1", research="/etc/passwd")) == "invalid-input"
    assert len(seen) == 1


def test_merge_and_change_kind_run_the_concept_plan_as_the_signed_in_session(monkeypatch):
    from . import concept_structure

    world = World()
    seen = []
    monkeypatch.setattr(concept_structure, "merge_concepts", lambda client, duplicate, into, revision, **kwargs: seen.append(("merge", duplicate, into, revision, kwargs)) or
                        {"duplicate": duplicate, "into": into, "changes": {}, "dryRun": kwargs["dry_run"], "next": "x"})
    monkeypatch.setattr(concept_structure, "change_concept_kind", lambda client, concept, kind, **kwargs: seen.append(("kind", concept, kind, kwargs)) or
                        {"concept": concept, "newKey": "maker--x", "kind": kind, "changes": {}, "dryRun": kwargs["dry_run"]})
    merged = world.run("merge_concepts", AGENT, duplicate="a--b", into="a--c", expectedRevision="r1", dryRun=True)
    assert merged["ok"] is True and merged["dryRun"] is True
    assert world.run("change_concept_kind", AGENT, concept="a--b", kind="maker")["newKey"] == "maker--x"
    assert seen[0][:4] == ("merge", "a--b", "a--c", "r1") and seen[0][4]["dry_run"] is True and seen[1][3]["dry_run"] is False

    def refuse(*args, **kwargs):
        raise concept_structure.ConceptStructureError("The Concept changed since you read it. Read it again.")

    monkeypatch.setattr(concept_structure, "merge_concepts", refuse)
    assert error_code(world.run("merge_concepts", AGENT, duplicate="a--b", into="a--c", expectedRevision="old")) == "stale_version"


def test_link_story_and_link_concept_pass_reinstate_to_the_link_sets(monkeypatch):
    from . import concept_tags, story_links

    world = World()
    seen = []
    monkeypatch.setattr(story_links, "resolve_link_targets", lambda client, story, targets: ({"lineageId": LINEAGE}, [{"lineageId": "other"}]))
    monkeypatch.setattr(story_links, "link_story_set", lambda client, story, others, **kwargs: seen.append(("story", kwargs["reinstate"])) or
                        [{"lineageId": "other", "outcome": "write", "reinstated": True}])
    monkeypatch.setattr(concept_tags, "tag_with_concepts", lambda client, kind, lineage, concepts, **kwargs: seen.append(("concept", kwargs["reinstate"])) or
                        {"concepts": [{"outcome": "write", "reinstated": True}]})
    assert world.run("link_story", AGENT, lineageId=LINEAGE, to="other", reinstate=True)["links"][0]["reinstated"] is True
    assert world.run("link_concept", AGENT, lineageId=LINEAGE, concept="x", reinstate=True)["concepts"][0]["reinstated"] is True
    world.run("link_story", AGENT, lineageId=LINEAGE, to="other")
    assert seen == [("story", True), ("concept", True), ("story", False)]


def test_a_rejected_story_link_is_accepted_again_only_when_the_editor_says_reinstate(monkeypatch):
    from . import reference_links, story_links

    monkeypatch.setattr(story_links, "story_summary", lambda client, other: {"lineageId": "other", "title": "Other", "type": "article", "stage": "published", "published": True})
    monkeypatch.setattr(story_links, "existing_link", lambda client, a, b: None)
    monkeypatch.setattr(story_links, "link_stories", lambda client, story, other, **kwargs: {"outcome": "rejected", "relationId": "rel-1", "decidedAt": "2026-12-01T00:00:00Z"})
    decided = []
    monkeypatch.setattr(reference_links, "decide", lambda client, relation_id, decision, reason, note, actor, **kw: decided.append((relation_id, decision, note, actor)))
    held = story_links.link_story_set(object(), {"lineageId": LINEAGE}, [{"lineageId": "other"}], actor="user:sub", provenance="human")
    assert held[0]["outcome"] == "rejected" and "--reinstate" in held[0]["warning"] and decided == []
    done = story_links.link_story_set(object(), {"lineageId": LINEAGE}, [{"lineageId": "other"}], actor="user:sub", provenance="human", note="Back", reinstate=True)
    assert done[0]["outcome"] == "write" and done[0]["reinstated"] is True and "warning" not in done[0] and decided == [("rel-1", "accepted", "Back", "user:sub")]


def test_preparing_a_revision_of_a_live_story_leaves_the_published_version_serving():
    world = World()
    publish_the_story(world)
    live_id = LINEAGE
    world.client.tables["Item"][live_id].update(versionState="current", publishedAt="2026-12-17T02:43:00Z")
    world.run("update", **world.quote(), slug="a-permanent-url-slug", reason="Replace premature draft slug")
    world.run("move_stage", **world.quote(), stage="review", reason="Ready for review")
    live_row = world.client.tables["Item"][live_id]
    assert world.client.tables["PublishedItem"][f"published-{LINEAGE}"]["sourceItemId"] == live_id
    assert live_row["status"] == "published"
    assert world.recorder.unpublished == []


def test_unpublish_records_who_and_why_and_says_what_it_took_down_when_newer_drafts_exist():
    world = World()
    world.client.tables["Item"][LINEAGE].update(status="published", versionState="superseded", versionNumber=4)
    world.client.tables["PublishedItem"] = {f"published-{LINEAGE}": {"id": f"published-{LINEAGE}", "sourceItemId": LINEAGE}}
    world.client.tables["Item"][f"{LINEAGE}-v5"] = {"id": f"{LINEAGE}-v5", "lineageId": LINEAGE, "versionNumber": 5, "versionState": "current", "status": "draft", "stage": "review", "updatedAt": NOW,
                                                    "type": "article", "section": "news", "slug": "s", "title": "T"}
    answer = world.run("unpublish", lineageId=LINEAGE, expectedCurrentVersionId=LINEAGE, reason="Correction")
    assert answer["ok"] is True and answer["tookDownVersionNumber"] == 4 and answer["takedownRecorded"] is True
    assert "draft preview" in answer["publicPage"]
    assert "never needs an unpublish" in answer["note"] and "version 5" in answer["note"]
    takedown = json.loads(world.client.tables["Item"][LINEAGE]["metadata"])["takedown"]
    assert takedown["by"] == "Sam via cli" and takedown["reason"] == "Correction" and takedown["lane"] == "cli-session" and takedown["at"] == NOW
