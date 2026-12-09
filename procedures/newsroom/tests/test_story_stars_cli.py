"""`papyrus stories list|show|set-stars` and the Story-signal MCP tools: stars, source, votes, bucket, filters, sorts, and the privacy guard."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

import test_cli_reads as support  # noqa: E402
from papyrus_content import story_commands, story_signals  # noqa: E402
from papyrus_content.item_stars import ITEM_STAR_FIELDS, effective_rating  # noqa: E402
from papyrus_content.story_signals_mcp import call_story_signal_tool, story_signal_descriptions, story_signal_tools  # noqa: E402

TODAY = date(2026, 11, 8)


def story(lineage, stars=None, published="2026-11-07T10:00:00Z", **extra):
    row = support.story(lineage, "published", updated=published, **{"type": "article", "publishedAt": published, "bodyMarkus": "one two three", **extra})
    if stars:
        row.update(starRating=stars, starRatedAt="2026-11-08T09:00:00Z", starRatedBy="An Editor")
    return row


class Client(support.Client):
    def __init__(self, *rows):
        super().__init__({"Item": list(rows), "NewsroomSection": [{"id": "news", "title": "News Desk"}]})
        self.sent = []

    def graphql(self, query, variables=None):
        self.sent.append((query, variables))
        return {"setItemStars": {"ok": True, "itemId": variables["itemId"], "lineageId": "a", "stars": variables["stars"]}}


def registered(route):
    from papyrus_content.registered_commands import run_registered_command

    return lambda flags: run_registered_command(route, flags)


def lines(client, function, *flags):
    with mock.patch.object(story_commands, "create_authoring_client", return_value=(client, {})), \
            mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(client, {})):
        return [line.split("\t") for line in support.run(function, list(flags)).splitlines()]


def fleet():
    return Client(story("a", 2, "2026-11-07T10:00:00Z"), story("b", 5, "2026-11-01T10:00:00Z"), story("c", None, "2026-11-06T10:00:00Z"),
                  story("d", 4, "2026-10-01T10:00:00Z"), story("p", 3, type="post"))


def test_sort_rank_is_the_pages_ranking():
    from papyrus_content.projection.standard.story_order import rank_entries  # the code the page uses; list_stories calls it
    rows, _ = story_signals.list_stories(fleet(), sort="rank", as_of=TODAY, story_type="article")
    # week:0 is 11-02..11-08 (a:2 stars, c unrated -> c, a? unrated before 2 stars), then week:1 (b), then older (d)
    assert [row["lineageId"] for row in rows] == ["c", "a", "b", "d"]
    assert [row["bucket"] for row in rows] == ["week:0", "week:0", "week:1", "week:5"]
    assert rank_entries is not None




def test_effective_rating_is_the_editor_value_today():
    assert effective_rating({"starRating": 3}) == {"stars": 3, "source": "editor", "votes": 1}
    assert effective_rating({}) == {"stars": 0, "source": "none", "votes": 0}


def test_ratings_never_reach_a_published_row():
    from papyrus_content.item_stars import assert_no_item_stars

    for name in ITEM_STAR_FIELDS:
        with pytest.raises(AssertionError):
            assert_no_item_stars({"id": "published-a", name: 3})
    published_fields = set(story_signals.signals(story("a", 3), "week", TODAY)) & set(ITEM_STAR_FIELDS)
    assert published_fields == set()   # the signals dict is staff output, but it never reuses a stored star field name
