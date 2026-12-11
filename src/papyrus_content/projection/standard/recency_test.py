"""Listings order and bucket Stories by their last update, so an updated Story counts as new (Ryan, 2026-12-11)."""

from datetime import date

from ..item_state import summary_from_json, summary_to_json
from ..model import ItemSummary
from ..source import summary_from_row
from .entries import StandardEntry, newest_first, sorted_by, updated_day
from .prominence import age_days, tie_break_key
from .story_order import rank_entries

AS_OF = date(2026, 12, 11)


def summary(slug: str, published: str, version_published: str | None = None, lineage: str | None = None) -> ItemSummary:
    return ItemSummary(item_id=f"{slug}-v2", type="post", section="posts", slug=slug, output_path=f"posts/{slug}.md", version_number=2, title=slug,
                       page_title=None, front_matter={}, aliases=(), published_at=published, lineage_id=lineage or slug,
                       version_published_at=version_published)


def entry(slug: str, published: str, version_published: str | None = None) -> StandardEntry:
    found = summary(slug, published, version_published)
    day = published[:10]
    return StandardEntry(summary=found, section=None, key=f"posts/{slug}", url=f"/posts/{slug}/", title=slug, summary_text="", date=day,
                         updated=updated_day({}, found, day), image=None, authors=(), type="post", canonical=None, feed_eligible=True, noindex=False,
                         listed=True, tags=(), link=None, derived={})


def test_the_updated_day_is_the_live_version_publish_day():
    assert updated_day({}, summary("a", "2026-12-01T09:00:00Z", "2026-12-11T08:00:00Z"), "2026-12-01") == "2026-12-11"


def test_an_updated_day_the_author_wrote_wins():
    assert updated_day({"updated": "2026-12-05"}, summary("a", "2026-12-01T09:00:00Z", "2026-12-11T08:00:00Z"), "2026-12-01") == "2026-12-05"


def test_a_story_never_updated_keeps_its_publish_day():
    assert updated_day({}, summary("a", "2026-12-01T09:00:00Z"), "2026-12-01") == "2026-12-01"


def test_an_updated_story_lists_before_stories_published_since():
    old_updated = entry("old-updated", "2026-11-20T09:00:00Z", "2026-12-11T08:00:00Z")
    newer = entry("newer", "2026-12-09T09:00:00Z")
    assert [found.slug for found in newest_first([newer, old_updated])] == ["old-updated", "newer"]
    assert [found.slug for found in sorted_by([newer, old_updated], ties="slug-asc")] == ["old-updated", "newer"]


def test_an_updated_story_is_bucketed_by_its_update():
    old_updated = entry("old-updated", "2026-11-20T09:00:00Z", "2026-12-11T08:00:00Z")
    five_star_this_week = entry("five-star", "2026-12-08T09:00:00Z")
    stars = {"old-updated": 4, "five-star": 5}
    assert [found.slug for found in rank_entries([five_star_this_week, old_updated], stars, "week", AS_OF)] == ["five-star", "old-updated"]
    assert [found.slug for found in rank_entries([five_star_this_week, old_updated], stars, "day", AS_OF)] == ["old-updated", "five-star"]


def test_prominence_counts_the_dwell_from_the_update():
    old_updated = entry("old-updated", "2026-11-20T09:00:00Z", "2026-12-11T08:00:00Z")
    newer = entry("newer", "2026-12-09T09:00:00Z")
    assert age_days(old_updated, AS_OF) == 0
    assert sorted([newer, old_updated], key=tie_break_key)[0].slug == "old-updated"


def test_the_live_version_publish_time_is_read_from_the_row_and_kept_in_the_state():
    row = {"id": "x-v2", "type": "post", "slug": "x", "section": "posts", "versionNumber": 2, "title": "X", "publishedAt": "2026-12-01T09:00:00Z",
           "versionPublishedAt": "2026-12-11T08:00:00Z", "metadata": "{}"}
    found = summary_from_row(row)
    assert found.version_published_at == "2026-12-11T08:00:00Z"
    assert summary_from_json(summary_to_json(found)).version_published_at == "2026-12-11T08:00:00Z"
    unchanged = summary("y", "2026-12-01T09:00:00Z")
    assert "versionPublishedAt" not in summary_to_json(unchanged)
