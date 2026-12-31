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


def test_an_agent_publishing_where_no_approval_is_required_is_recorded_as_nobody_asked():
    client = site_with_one_story()
    publish_item(client, LINEAGE, actor="automation:finish", now="2026-11-02T00:00:00Z")
    assert approval_on_the_published_version(client) == {
        "siteRule": "not_required", "approval": "nobody_asked", "approvedBy": None, "reviewRequestId": None}


def test_a_person_pressing_publish_is_recorded_as_the_approver_under_either_rule():
    for site_rule in (publish_gate.NOT_REQUIRED, publish_gate.REQUIRED):
        client = site_with_one_story()
        publish_gate.set_publish_approval(client, site_rule, by="Ada Editor")
        publish_item(client, LINEAGE, actor="Ada Editor", approved_by="Ada Editor", now="2026-11-02T00:00:00Z")
        recorded = approval_on_the_published_version(client)
        assert (recorded["siteRule"], recorded["approval"], recorded["approvedBy"]) == (site_rule, "person", "Ada Editor")


def test_a_publish_let_through_by_an_approved_request_names_the_request_and_its_approver():
    client = site_with_one_story()
    publish_gate.set_publish_approval(client, publish_gate.REQUIRED, by="Ada Editor")
    with pytest.raises(PublishError) as refused:
        publish_item(client, LINEAGE, actor="automation:finish", now="2026-11-02T00:00:00Z")
    request_id = refused.value.details["reviewRequestId"]
    publish_gate.rr.answer_review(client, request_id, decision="approve", by="Ada Editor")
    publish_item(client, LINEAGE, actor="automation:finish", now="2026-11-02T01:00:00Z")
    recorded = approval_on_the_published_version(client)
    assert recorded == {"siteRule": "required", "approval": "person", "approvedBy": "Ada Editor", "reviewRequestId": request_id}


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
