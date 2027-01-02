"""The published-dates backfill gives the published record its publisher by the label rule of its reviewer, and the Story's own row the label as recorded."""
from __future__ import annotations

from papyrus_content.story_published_dates import plan_story


def writes_for(recorded_label: str, *, already_on_the_published_record: str | None = None) -> dict[str, dict]:
    published = {"id": "published-story-one", "itemLineageId": "story-one", "sourceItemId": "story-one-v1", "publishedAt": "2026-11-02T00:00:00Z",
                 "versionPublishedBy": already_on_the_published_record}
    served = {"id": "story-one-v1", "versionState": "current", "changeReason": "publish", "versionCreatedBy": recorded_label, "versionCreatedAt": "2026-11-02T00:00:00Z"}
    writes, _ = plan_story(published, [served])
    return {write["model"]: write["fields"] for write in writes}


def test_a_label_shaped_like_an_address_reaches_the_storys_own_row_and_not_the_published_record():
    fields = writes_for("ada@example.test")
    assert fields["Item"]["versionPublishedBy"] == "ada@example.test"
    assert "versionPublishedBy" not in fields.get("PublishedItem", {})


def test_a_persons_name_reaches_both():
    fields = writes_for("Ada Editor")
    assert fields["Item"]["versionPublishedBy"] == "Ada Editor" and fields["PublishedItem"]["versionPublishedBy"] == "Ada Editor"


def test_a_label_already_on_the_published_record_is_left_as_it_is():
    assert "versionPublishedBy" not in writes_for("ada@example.test", already_on_the_published_record="ada@example.test").get("PublishedItem", {})
