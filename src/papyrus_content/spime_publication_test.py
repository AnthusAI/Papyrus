from __future__ import annotations

import pytest
from boto3.dynamodb.types import TypeDeserializer


@pytest.fixture(autouse=True)
def snapshots_stored_separately(monkeypatch):
    monkeypatch.setattr("papyrus_content.spime_snapshots.capture_snapshot", lambda client, row, **options: None)
from papyrus_content.spime_publication import PublicationActivity


class Client:
    tenant_id = "example"
    def get_record(self, model, key):
        return {"id": key, "tenantId": self.tenant_id, "lineageId": "story", "versionNumber": 2}

    def get_record_with_fields(self, *args):
        return {}

    def _prepared_payload(self, model, row):
        assert model == "PublishedItem"
        return {**row, "tenantId": self.tenant_id}


class Dynamo:
    def transact_write_items(self, **kwargs):
        self.writes = kwargs["TransactItems"]


def test_publication_commits_dated_correction_with_the_matching_published_version():
    db = Dynamo()
    activity = PublicationActivity(db, "PublishedItem", "Activity")
    previous = {"id": "published-story", "itemLineageId": "story", "sourceItemId": "v2", "versionNumber": 6, "tenantId": "example",
                "versionPublishedAt": "2026-11-29T10:00:00Z", "createdAt": "2026-11-29T10:00:00Z"}
    following = {**previous, "sourceItemId": "v4", "versionPublishedAt": "2026-12-08T18:00:00Z"}
    activity.commit(Client(), previous, following, at=following["versionPublishedAt"],
                    correction={"publicReason": "We misread the town budget."}, approved_label=None)
    written, event, receipt = [request["Put"] for request in db.writes]
    assert receipt["TableName"] == "Activity"
    assert written["TableName"] == "PublishedItem" and ":previous" in written["ConditionExpression"]
    decoded = {k: TypeDeserializer().deserialize(v) for k,v in event["Item"].items()}
    assert event["TableName"] == "Activity" and decoded["kind"] == "correction"
    assert decoded["affectedVersionIds"] == ["v2"] and decoded["publishedVersionId"] == "v4"
    assert decoded["affectedPublishedVersionNumbers"] == [6]
    assert decoded["previousPublishedVersionId"] == "v2" and decoded["publicReason"] == "We misread the town budget."
    assert "publicApprovalLabel" not in decoded


def test_withdrawal_commits_public_removal_and_history_in_one_transaction():
    db = Dynamo()
    activity = PublicationActivity(db, "PublishedItem", "Activity")
    existing = {"id": "published-story", "itemLineageId": "story", "tenantId": "example", "sourceItemId": "v2", "versionPublishedAt": "2026-11-29T10:00:00Z"}
    activity.commit(Client(), existing, None, at="2026-12-09T10:00:00Z")
    remove, event, receipt = db.writes
    assert remove["Delete"]["Key"] == {"id": {"S":"published-story"}}
    assert event["Put"]["Item"]["kind"] == {"S":"withdrawal"}
