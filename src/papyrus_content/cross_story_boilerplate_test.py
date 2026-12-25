from __future__ import annotations

import json

from .cross_story_boilerplate import ShingleIndex, Story, is_newsletter_issue, latest_stories

SHARED_OPENING = "The agency said on Monday that the new scheme would cover every household in the region by the end of next year"


def row(lineage: str, body: str, *, metadata: object = None, state: str = "current") -> dict:
    return {"id": lineage, "lineageId": lineage, "versionNumber": 1, "versionState": state, "slug": lineage, "bodyMarkus": body, "metadata": metadata}


def test_a_newsletter_issue_is_recognised_by_its_once_only_key_whatever_its_type() -> None:
    assert is_newsletter_issue(row("issue", "", metadata=json.dumps({"issueKey": "roundup:daily:2026-12-25"})))
    assert is_newsletter_issue(row("issue", "", metadata={"issueKey": "roundup:daily:2026-12-25"}))
    assert not is_newsletter_issue(row("story", "", metadata=json.dumps({"frontMatterYaml": "title: x"})))
    assert not is_newsletter_issue(row("story", "", metadata="not json"))
    assert not is_newsletter_issue(row("story", ""))


def test_a_story_is_not_flagged_for_sharing_its_opening_with_a_newsletter_issue() -> None:
    rows = [row("issue", SHARED_OPENING, metadata=json.dumps({"issueKey": "roundup:daily:2026-12-25"})), row("other", "A different text that shares nothing at all with the opening above.")]
    others = latest_stories(rows)
    assert [story.lineage_id for story in others] == ["other"]
    assert ShingleIndex(others).passages(SHARED_OPENING, own_lineage="mine") == []


def test_a_story_is_still_flagged_for_sharing_text_with_another_story() -> None:
    others = latest_stories([row("other", SHARED_OPENING)])
    passages = ShingleIndex(others).passages(SHARED_OPENING, own_lineage="mine")
    assert len(passages) == 1 and passages[0]["stories"] == [Story("other", "other", SHARED_OPENING)]
