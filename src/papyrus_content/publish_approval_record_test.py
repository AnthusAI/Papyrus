"""Every published version says who approved it, or plainly that nobody was asked (publish_gate.approval_record)."""
from __future__ import annotations

import json

import pytest

from papyrus_content import publish_gate
from papyrus_content.publishing import ItemFields, PublishError, publish_item, save_item
from procedures.newsroom.tests.fake_client import FakeAuthoringClient

LINEAGE = "story-one"


def site_with_one_story() -> FakeAuthoringClient:
    client = FakeAuthoringClient()
    save_item(client, ItemFields(id=LINEAGE, type="article", slug="one", section="articles", front_matter_yaml="title: One\n", body_markus="Body.\n", aliases=[]),
              actor="a", now="2026-11-01T00:00:00Z")
    return client


def approval_on_the_published_version(client: FakeAuthoringClient) -> dict:
    published = next(iter(client.tables["PublishedItem"].values()))
    return json.loads(published["metadata"])[publish_gate.PUBLISH_APPROVAL_KEY]


def record_signed_in_editors_read(client: FakeAuthoringClient) -> dict:
    return json.loads(client.tables["Item"][LINEAGE]["metadata"])[publish_gate.PUBLISH_RECORD_FOR_EDITORS_KEY]


def test_an_agent_publishing_where_no_approval_is_required_is_recorded_as_nobody_asked():
    client = site_with_one_story()
    publish_item(client, LINEAGE, actor="automation:finish", now="2026-11-02T00:00:00Z")
    assert approval_on_the_published_version(client) == {"siteRule": "not_required", "approval": "nobody_asked", "at": "2026-11-02T00:00:00Z"}


def test_the_public_record_says_a_person_approved_and_when_and_only_editors_read_who():
    for site_rule in (publish_gate.NOT_REQUIRED, publish_gate.REQUIRED):
        client = site_with_one_story()
        publish_gate.set_publish_approval(client, site_rule, by="Ada Editor")
        publish_item(client, LINEAGE, actor="ada@example.test", approved_by="ada@example.test", now="2026-11-02T00:00:00Z")
        assert approval_on_the_published_version(client) == {"siteRule": site_rule, "approval": "person", "at": "2026-11-02T00:00:00Z"}
        assert record_signed_in_editors_read(client)["approval"]["approvedBy"] == "ada@example.test"


def test_a_publish_let_through_by_an_approved_request_keeps_the_request_and_its_approver_for_editors_only():
    client = site_with_one_story()
    publish_gate.set_publish_approval(client, publish_gate.REQUIRED, by="Ada Editor")
    with pytest.raises(PublishError) as refused:
        publish_item(client, LINEAGE, actor="automation:finish", now="2026-11-02T00:00:00Z")
    request_id = refused.value.details["reviewRequestId"]
    publish_gate.rr.answer_review(client, request_id, decision="approve", by="Ada Editor")
    publish_item(client, LINEAGE, actor="automation:finish", now="2026-11-02T01:00:00Z")
    assert approval_on_the_published_version(client) == {"siteRule": "required", "approval": "person", "at": "2026-11-02T01:00:00Z"}
    assert record_signed_in_editors_read(client)["approval"] == {"siteRule": "required", "approval": "person", "approvedBy": "Ada Editor", "reviewRequestId": request_id}


IDENTITIES = ("ada@example.test", "Ada Editor", "3f1c2a9e-7b64-4c1d-9e2a-5d8f0b6a1c23", "agent:ada-assistant", "rr-publish-story-one-v1")


def test_the_public_forms_carry_no_identity_whoever_approved_or_declared():
    for identity in IDENTITIES:
        for approver_kind in (publish_gate.APPROVER_PERSON, publish_gate.APPROVER_AGENT):
            whole = publish_gate.approval_record(publish_gate.REQUIRED, approved_by=identity, approver_kind=approver_kind, review_request_id=identity)
            public = publish_gate.public_approval(whole, at="2026-11-02T00:00:00Z")
            assert set(public) == {"siteRule", "approval", "at"} and identity not in json.dumps(public)
        for kind in (publish_gate.NO_FACTUAL_CHANGE, publish_gate.PUBLIC_CORRECTION):
            public = publish_gate.public_live_change({"kind": kind, "declaredBy": identity})
            assert public == {"kind": kind}


def test_the_published_record_of_a_publish_carries_none_of_the_identities_its_editors_record_holds():
    client = site_with_one_story()
    publish_item(client, LINEAGE, actor="ada@example.test", approved_by="ada@example.test", now="2026-11-02T00:00:00Z")
    save_item(client, ItemFields(id=LINEAGE, type="article", slug="one", section="articles", front_matter_yaml="title: One\n", body_markus="Changed body.\n", aliases=[]),
              actor="a", now="2026-11-03T00:00:00Z")
    publish_item(client, LINEAGE, actor="ada@example.test", approved_by="ada@example.test", no_factual_change=True, now="2026-11-03T00:00:00Z")
    public_metadata = json.loads(next(iter(client.tables["PublishedItem"].values()))["metadata"])
    assert publish_gate.PUBLISH_RECORD_FOR_EDITORS_KEY not in public_metadata
    assert "ada@example.test" not in json.dumps([public_metadata[publish_gate.PUBLISH_APPROVAL_KEY], public_metadata.get(publish_gate.LIVE_CHANGE_KEY)])
    assert public_metadata[publish_gate.LIVE_CHANGE_KEY] == {"kind": "no_factual_change"}
    assert record_signed_in_editors_read(client)["liveChange"] == {"kind": "no_factual_change", "declaredBy": "ada@example.test"}


def test_the_gate_answers_with_the_record_of_the_approval_it_let_through():
    client = site_with_one_story()
    item = client.tables["Item"][LINEAGE]
    assert publish_gate.ensure_publish_approval(client, item, approved_by=None, actor="automation:finish") == {
        "siteRule": "not_required", "approval": "nobody_asked", "approvedBy": None, "reviewRequestId": None}
    assert publish_gate.ensure_publish_approval(client, item, approved_by="Ada Editor", actor="Ada Editor")["approval"] == "person"
    publish_gate.set_publish_approval(client, publish_gate.REQUIRED, by="Ada Editor")
    with pytest.raises(PublishError) as refused:
        publish_gate.ensure_publish_approval(client, item, approved_by=None, actor="automation:finish")
    request_id = refused.value.details["reviewRequestId"]
    publish_gate.rr.answer_review(client, request_id, decision="approve", by="agent:ada-assistant")
    assert publish_gate.ensure_publish_approval(client, item, approved_by=None, actor="automation:finish") == {
        "siteRule": "required", "approval": "agent", "approvedBy": "agent:ada-assistant", "reviewRequestId": request_id}


def test_the_published_record_names_its_publisher_by_the_label_rule_of_its_reviewer_and_editors_keep_the_label_as_recorded():
    for recorded_label, public_label in (("Ada Editor", "Ada Editor"), ("ada@example.test", None), ("3f1c2a9e-7b64-4c1d-9e2a-5d8f0b6a1c23", None), ("papyrus-cli", None)):
        client = site_with_one_story()
        publish_item(client, LINEAGE, actor=recorded_label, now="2026-11-02T00:00:00Z")
        published = next(iter(client.tables["PublishedItem"].values()))
        assert published.get("versionPublishedBy") == public_label   # a label the rule refuses is left off the record, not stored as null
        assert client.tables["Item"][LINEAGE]["versionPublishedBy"] == recorded_label
        assert record_signed_in_editors_read(client)["publishedBy"] == recorded_label
