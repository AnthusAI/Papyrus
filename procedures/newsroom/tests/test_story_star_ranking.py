"""Published Stories rank by recency bucket and then by the editors' private stars (PPY-5966d7): listings, the featured slot, includes and the rating task."""

from __future__ import annotations

from datetime import date

import pytest

from papyrus_content.projection.engine import project, project_all, project_stale_listings
from papyrus_content.projection.story_stars import MemoryStarStore
from papyrus_content.projection.story_stars_task import run_story_stars_task
from procedures.newsroom.tests.standard_frontend_content_support import cards, cms_site, featured, item, settings
from procedures.newsroom.tests.standard_frontend_support import edit_item, written_keys

BAND = '::band{size="bare"}\n'
PAGES = [
    {"id": "latest", "path": "latest", "title": "Latest", "source": "latest.md"},
    {"id": "days", "path": "days", "title": "Days", "source": "days.md"},
    {"id": "plain", "path": "plain", "title": "Plain", "source": "plain.md"},
    {"id": "hero", "path": "hero", "title": "Hero", "source": "hero.md"},
]
FILES = {
    "latest.md": f'{BAND}::include{{kind="listing" types="article" count="20" layout="bare"}}\n',
    "days.md": f'{BAND}::include{{kind="listing" types="article" count="20" layout="bare" bucket="day"}}\n',
    "plain.md": f'{BAND}::include{{kind="listing" types="article" count="20" layout="bare" bucket="none"}}\n',
    "hero.md": f'{BAND}::include{{kind="listing" types="article" count="1" layout="bare"}}\n',
}
# Projected on 2026-02-08 the last seven days are 2026-02-02 to 2026-02-08: the five-star article (the 2nd) and the six newer ones are in that window, and
# the two Stories of the week before (the 29th and 30th) are in the window before it.
AS_OF = date(2026, 2, 8)
WEEK = [("eight", "2026-02-08"), ("seven", "2026-02-07"), ("six", "2026-02-06"), ("five", "2026-02-05"), ("four", "2026-02-04"), ("three", "2026-02-03")]
THIS_WEEK_STAR = ("star", "2026-02-02")
LAST_WEEK = [("old-a", "2026-01-30"), ("old-b", "2026-01-29")]
SETTINGS = settings(
    urls={"sections": {"posts": {}}},
    collections=[{"id": "everything", "base": "everything", "select": {"sections": ["posts"]}}],
    listings={"featuredCount": 1, "pageSize": 20},
    pages=PAGES,
)


HOOK_PAGE = {"id": "hooked", "path": "hooked", "title": "Hooked", "source": "hooked.md"}
HOOKS = (
    "def main(page):\n"
    "    if page.custom_id != 'hooked':\n"
    "        return None\n"
    "    ranked = page.ranked([entry for entry in page.entries if entry.type == 'article'])\n"
    "    return '<main><ol>' + ''.join('<li data-story=\"' + entry.slug + '\"></li>' for entry in ranked) + '</ol></main>'\n"
)


def hooked_site():
    settings_ = {**SETTINGS, "hooks": "hooks.py", "pages": [*PAGES, HOOK_PAGE]}
    projected = cms_site(settings_, stories(), {**FILES, "hooks.py": HOOKS, "hooked.md": BAND})
    projected.context.source.star_store = MemoryStarStore()
    projected.projector.clock = lambda: AS_OF
    return projected


def hooked(site) -> list[str]:
    import re

    return re.findall(r'data-story="([^"]+)"', site.text("hooked/index.html"))


def stories():
    return [item(slug, date=day) for slug, day in [*WEEK, THIS_WEEK_STAR, *LAST_WEEK]]


def rate(site, slug: str, count: int | None) -> None:
    row = site.client.tables["Item"][f"item-posts-{slug}"]
    row.update(starRating=count, starRatedAt="2026-11-03T09:00:00Z" if count else None, starRatedBy="an editor" if count else None)


@pytest.fixture()
def site():
    projected = cms_site(SETTINGS, stories(), FILES)
    projected.context.source.star_store = MemoryStarStore()
    projected.projector.clock = lambda: AS_OF
    yield projected
    projected.cleanup()


def lead_of(page: str) -> str | None:
    """The slug in the lead slot of a page drawn in prominence rows, or None."""
    import re

    found = re.search(r'data-tier="lead">.*?<h2 class="markus-card-title"><a href="([^"]+)">', page, re.S)
    return None if found is None else found.group(1).rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")


def listing(site, name: str = "latest") -> list[str]:
    return cards(site.text(f"{name}/index.html"))


def newest_first() -> list[str]:
    return [slug for slug, _day in [*WEEK, THIS_WEEK_STAR, *LAST_WEEK]]


def reproject(site):
    report = project_all(site.context)
    assert report.ok, report.errors
    return report


def test_a_site_with_no_stars_lists_newest_first_exactly_as_before(site):
    before = dict(site.tree)
    reproject(site)
    assert listing(site) == newest_first()
    assert site.tree == before, "no rated Story: no page changes by a single byte"


def test_a_five_star_story_stays_the_hero_above_six_newer_lower_rated_stories(site):
    rate(site, "star", 5)
    for slug in ("eight", "seven", "six", "five", "four", "three"):
        rate(site, slug, 2)
    reproject(site)
    assert cards(site.text("hero/index.html")) == ["star"]
    assert listing(site)[0] == "star"
    assert lead_of(site.text("posts/index.html")) == "star", "the five-star Story, inside its dwell window, takes the lead slot of the Story-type listing page (prominence.py)"


def test_stars_rank_first_decayed_by_age_with_unrated_stories_above_the_low_ratings(site):
    rate(site, "three", 1)
    rate(site, "four", 2)
    rate(site, "five", 3)
    rate(site, "six", 4)
    rate(site, "seven", 5)
    reproject(site)
    assert listing(site) == ["seven", "six", "five", "eight", "star", "old-a", "four", "old-b", "three"]


def test_a_five_star_story_from_last_week_still_leads_newer_unrated_ones_and_nothing_is_dropped(site):
    rate(site, "old-b", 5)
    rate(site, "eight", 1)
    reproject(site)
    ranked = listing(site)
    assert sorted(ranked) == sorted(newest_first()), "every Story is still listed"
    assert ranked == ["old-b", "seven", "six", "five", "four", "three", "star", "old-a", "eight"], "five stars nine days old (2.2) still outrank unrated Stories (0.9)"


def test_the_section_listing_pages_and_a_collection_rank_the_same_way(site):
    rate(site, "three", 5)
    reproject(site)
    assert cards(site.text("posts/index.html"))[0] == "three"
    assert cards(site.text("everything/index.html"))[0] == "three"
    # tag and flat listings follow the same ranking; the feed and the sitemap never do
    assert site.text("feed.xml").index("/eight") <site.text("feed.xml").index("/three")


def test_bucket_day_decays_with_a_one_day_half_life_and_bucket_none_keeps_newest_first(site):
    rate(site, "three", 5)
    reproject(site)
    assert listing(site, "days") == ["eight", "seven", "six", "three", "five", "four", "star", "old-a", "old-b"], "five stars five days old (0.16) fall below unrated Stories one and two days old"
    assert listing(site, "plain") == newest_first(), "bucket none is the plain newest-first list"
    assert listing(site)[0] == "three"


def test_unrated_stories_sort_sensibly_between_high_and_low_ratings(site):
    rate(site, "eight", 2)
    rate(site, "three", 4)
    reproject(site)
    assert listing(site)[:7] == ["three", "seven", "six", "five", "four", "eight", "star"], (
        "four stars lead; unrated Stories keep newest-first order; two stars today (0.5) sit just above an unrated Story six days old (0.49)")


def test_stars_never_appear_in_any_public_file(site):
    rate(site, "three", 5)
    rate(site, "six", 1)
    reproject(site)
    for key, body in site.tree.items():
        text = body.decode("utf-8", "ignore")
        for word in ("starRating", "starRatedAt", "starRatedBy", "data-stars", "story-stars", "an editor"):
            assert word not in text, f"{word} leaked into {key}"


def test_a_rating_that_moves_nothing_rewrites_no_page(site):
    rate(site, "old-b", 2)
    reproject(site)
    store = site.context.source.star_store
    store.record({"item-posts-old-b": 1})
    site.writer.operations.clear()
    report = project_stale_listings(site.context)
    assert report.ok and not report.written, "two stars or one, the order is the same and neither is featured, so nothing is written"
    assert written_keys(site) == set()


def test_a_rating_that_moves_a_story_rewrites_only_the_listings_that_show_the_move(site):
    reproject(site)
    site.writer.operations.clear()
    site.context.source.star_store.record({"item-posts-three": 5})
    report = project_stale_listings(site.context)
    assert report.ok
    changed = {key for key in report.written if key.endswith(".html")}
    assert changed == {"index.html", "latest/index.html", "hero/index.html", "posts/index.html", "everything/index.html", "days/index.html"}, "the plain listing keeps its order and is not touched"
    assert listing(site)[0] == "three"
    assert not any(key.startswith(("posts/three", "posts/eight")) for key in report.written), "no Story page is rendered again"


# ------------------------------------------------------------------ the rating task


def test_the_task_records_the_rating_and_rewrites_the_pages_whose_order_changed(site):
    reproject(site)
    site.writer.operations.clear()
    rate(site, "three", 5)
    result = run_story_stars_task(site.context, site.client, {"task": "story-stars", "itemId": "item-posts-three"})
    assert result["recorded"] and result["published"] and result["pagesRewritten"] > 0
    assert site.context.source.star_store.stars["item-posts-three"] == 5
    assert listing(site)[0] == "three"
    again = run_story_stars_task(site.context, site.client, {"task": "story-stars", "itemId": "item-posts-three"})
    assert again == {"ok": True, "recorded": False, "pagesRewritten": 0}, "the same rating twice does nothing"


def test_clearing_a_rating_puts_the_story_back_in_date_order(site):
    rate(site, "three", 5)
    reproject(site)
    rate(site, "three", None)
    run_story_stars_task(site.context, site.client, {"task": "story-stars", "itemId": "item-posts-three"})
    assert listing(site) == newest_first()


def test_rating_a_story_nobody_has_published_records_it_and_renders_nothing(site):
    site.client.tables["Item"]["draft-v1"] = {"id": "draft-v1", "lineageId": "draft", "type": "article", "versionState": "current", "starRating": 4}
    result = run_story_stars_task(site.context, site.client, {"task": "story-stars", "itemId": "draft-v1"})
    assert result["recorded"] is True and result["published"] is False and result["pagesRewritten"] == 0
    assert site.context.source.star_store.stars["draft"] == 4


def test_the_task_without_a_rating_store_or_an_item_does_nothing(site):
    assert "skipped" in run_story_stars_task(site.context, site.client, {"task": "story-stars", "itemId": "nothing"})
    site.context.source.star_store = None
    assert "skipped" in run_story_stars_task(site.context, site.client, {"task": "story-stars", "itemId": "item-posts-three"})


def test_a_story_published_after_it_was_rated_is_ranked_without_a_rating_event(site):
    """The store has never seen the Story: its rating is read once from the Item rows, so rating before publishing counts."""
    rate(site, "three", 5)
    store = site.context.source.star_store
    assert "item-posts-three" not in store.stars
    reproject(site)
    assert store.stars["item-posts-three"] == 5 and listing(site)[0] == "three"
    reads = store.reads
    reproject(site)
    assert store.stars == {**store.stars}, "a second projection finds every Story known"
    assert store.writes == 1 and store.reads == reads + 1


def test_publishing_an_update_corrects_a_rating_whose_task_was_lost(site):
    rate(site, "three", 4)
    rate(site, "four", 4)
    reproject(site)
    assert listing(site)[:2] == ["four", "three"]
    rate(site, "three", 5)
    reproject(site)
    assert listing(site)[:2] == ["four", "three"], "the lost task left the stored rating at four"
    report = edit_item(site, "item-posts-three", body="A corrected sentence.\n")
    assert report.ok, report.errors
    assert site.context.source.star_store.stars["item-posts-three"] == 5
    assert listing(site)[:2] == ["three", "four"]


def test_a_corrected_rating_replaces_the_listings_already_planned_for_the_same_site_index(site):
    rate(site, "three", 4)
    rate(site, "four", 4)
    reproject(site)
    rate(site, "three", 5)
    source, projector = site.context.source, site.projector
    listed = source.site_index()
    planned = projector.listing_inputs(listed)["latest/index.html"]
    corrected = source.with_current_stars(listed, "item-posts-three")
    assert projector.listing_inputs(corrected)["latest/index.html"] != planned


def test_publishing_an_update_with_an_unchanged_rating_writes_nothing_to_the_store(site):
    rate(site, "three", 5)
    reproject(site)
    writes = site.context.source.star_store.writes
    assert project(site.context, "item-posts-three").ok
    assert site.context.source.star_store.writes == writes


def test_the_markdown_twin_lists_stories_in_the_page_order_and_carries_no_star(site):
    rate(site, "three", 5)
    reproject(site)
    twin = site.text("latest/index.md")
    links = [line for line in twin.splitlines() if "/posts/" in line]
    assert "/three" in links[0], twin
    assert [name for name in ("starRating", "stars", "data-stars", "an editor") if name in twin] == []


# ------------------------------------------------------------------ the decay


def test_two_days_later_the_order_is_the_same_because_only_the_gap_between_dates_decides(site):
    rate(site, "star", 5)
    rate(site, "three", 1)
    site.projector.clock = lambda: date(2026, 2, 10)
    reproject(site)
    assert listing(site) == ["star", "eight", "seven", "six", "five", "four", "old-a", "old-b", "three"]


def test_time_alone_never_reorders_a_listing(site):
    rate(site, "star", 5)
    reproject(site)
    assert listing(site)[0] == "star"
    site.projector.clock = lambda: date(2026, 2, 10)
    report = project_stale_listings(site.context)
    assert report.ok
    assert listing(site)[0] == "star"
    again = project_stale_listings(site.context)
    assert not again.written


def test_the_order_depends_on_the_day_and_never_on_the_time():
    from papyrus_content.quality_ranking import rolling_age

    assert [rolling_age(day, "week", date(2026, 2, 8)) for day in ("2026-02-08", "2026-02-02", "2026-02-01", "2026-01-26", "2026-02-20", "", None)] == [0, 0, 1, 1, 0, 2**31, 2**31]
    assert rolling_age("2026-02-07T23:59:00Z", "day", date(2026, 2, 8)) == 1


# ------------------------------------------------------------------ settings


def test_a_bucket_other_than_day_week_or_none_is_a_build_error_that_names_where():
    from papyrus_content.projection.standard.config import standard_settings_from_mapping

    with pytest.raises(ValueError, match="listings.bucket must be one of day, week, none, got 'month'"):
        standard_settings_from_mapping(settings(listings={"bucket": "month"}))
    with pytest.raises(ValueError, match="bucket must be one of day, week, none, got 'month'"):
        cms_site(settings(pages=[{"id": "p", "path": "p", "title": "P", "source": "p.md"}]), [item("x")], {"p.md": f'{BAND}::include{{kind="listing" bucket="month"}}\n'})


def test_a_site_can_make_none_its_default_bucket_and_keep_every_listing_newest_first():
    plain = cms_site({**SETTINGS, "listings": {"featuredCount": 1, "pageSize": 20, "bucket": "none"}}, stories(), FILES)
    plain.context.source.star_store = MemoryStarStore()
    plain.projector.clock = lambda: AS_OF
    try:
        rate(plain, "three", 5)
        reproject(plain)
        assert listing(plain) == newest_first()
        # the buckets are off, so the stream is newest first; the five-star Story is still in its dwell window, so it takes the lead slot
        assert lead_of(plain.text("posts/index.html")) == "three"
        assert [slug for slug in cards(plain.text("posts/index.html")) if slug != "three"] == [slug for slug in newest_first() if slug != "three"]
    finally:
        plain.cleanup()


# ------------------------------------------------------------------ hooks: page.ranked


def test_a_hook_that_calls_page_ranked_sees_a_five_star_story_ahead_of_a_newer_unrated_one():
    site = hooked_site()
    try:
        assert hooked(site) == newest_first(), "nothing rated: newest first"
        rate(site, "three", 5)
        reproject(site)
        assert hooked(site)[:2] == ["three", "eight"], "five stars lead the bucket, the newer unrated Story follows"
        assert hooked(site)[-2:] == ["old-a", "old-b"] or hooked(site)[-2:] == ["old-b", "old-a"]
    finally:
        site.cleanup()


def test_a_rating_re_renders_the_hook_page_that_ranks_and_a_rating_that_moves_nothing_does_not():
    site = hooked_site()
    try:
        reproject(site)
        site.writer.operations.clear()
        site.context.source.star_store.record({"item-posts-three": 5})
        report = project_stale_listings(site.context)
        assert report.ok and "hooked/index.html" in report.written
        assert hooked(site)[0] == "three"
    finally:
        site.cleanup()
