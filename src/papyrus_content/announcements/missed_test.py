"""``announcements missed list`` finds Stories that meet a rule and have no Delivery after the quiet period, and never acts."""
from __future__ import annotations

from datetime import datetime, timezone

from papyrus_content.announcements.eligibility import StoryFacts
from papyrus_content.announcements.missed import missed_announcements

NOW = datetime(2026, 12, 25, 21, 0, tzinfo=timezone.utc)


def story(lineage, *, published="2026-12-15T15:18:00Z", rated="2026-12-15T14:29:00Z", title="A Story", stars=4):
    return StoryFacts(lineage_id=lineage, item_id=lineage, version_number=1, story_type="post", section=None, published=True, retired=False, stars=stars, title=title, dek="", summary="",
                      body="", path="", first_published_at=published, rated_at=rated)


def channels(*answers):
    return {"channels": [{"channel": channel, "rule": rule, "words": f"{channel}: {rule}"} for channel, rule in answers]}


def answered(by_lineage):
    return lambda lineage: by_lineage[lineage]


def test_a_story_that_would_be_announced_a_day_after_it_could_be_is_listed_with_the_command_that_explains_it():
    by_lineage = {"llmorphism": (story("llmorphism", title="LLMorphism"), channels(("email", "announced"), ("x", "would_announce")))}
    found = missed_announcements([{"lineageId": "llmorphism"}], read_answer=answered(by_lineage), now=NOW)
    assert [(line["story"], line["channel"], line["becameAnnounceableAt"]) for line in found] == [("llmorphism", "x", "2026-12-15T15:18:00Z")]
    assert found[0]["command"] == "papyrus announcements explain --story llmorphism"


def test_a_story_announced_or_below_the_bar_is_not_listed():
    by_lineage = {"sent": (story("sent"), channels(("x", "announced"))), "low": (story("low", stars=3), channels(("x", "below_bar")))}
    assert missed_announcements([{"lineageId": "sent"}, {"lineageId": "low"}], read_answer=answered(by_lineage), now=NOW) == []


def test_a_story_that_became_announceable_inside_the_quiet_period_is_not_yet_listed():
    fresh = story("fresh", published="2026-12-25T20:00:00Z", rated="2026-12-25T19:30:00Z")
    assert missed_announcements([{"lineageId": "fresh"}], read_answer=answered({"fresh": (fresh, channels(("x", "would_announce")))}), now=NOW) == []


def test_a_story_whose_time_is_not_on_record_is_listed_with_no_time_and_the_oldest_come_first():
    unknown = story("unknown", published="", rated="")
    older = story("older", published="2026-12-10T10:00:00Z", rated="2026-12-10T09:00:00Z")
    by_lineage = {"unknown": (unknown, channels(("x", "would_announce"))), "older": (older, channels(("x", "would_announce")))}
    found = missed_announcements([{"lineageId": "unknown"}, {"lineageId": "older"}], read_answer=answered(by_lineage), now=NOW)
    assert [(line["story"], line["becameAnnounceableAt"]) for line in found] == [("unknown", None), ("older", "2026-12-10T10:00:00Z")]
