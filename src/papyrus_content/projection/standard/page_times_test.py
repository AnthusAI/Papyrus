"""A page's machine-readable dates: the time its newest public version went live, with a zone (Ryan's standing rule that machines are told the truth)."""

import dataclasses

from ..model import ItemSummary
from .entries import page_times
from .config import standard_settings_from_mapping
from .entries import entry_for_summary
from .environment import SiteEnvironment
from .head import HeadBuilder
from .share_preview import item_share_preview
from .urls import UrlPolicy


def summary(published: str, version: int = 1, live: str | None = None) -> ItemSummary:
    return ItemSummary(item_id="a-v1", type="article", section="articles", slug="a", output_path="articles/a.md", version_number=version, title="a",
                       page_title=None, front_matter={}, aliases=(), published_at=published, version_published_at=live or published)


def test_a_story_corrected_on_a_later_day_is_modified_at_the_time_its_newest_version_went_live():
    found = summary("2026-11-10T14:03:22Z", version=3, live="2026-12-15T12:04:13Z")
    assert page_times(found, {}, "2026-11-10") == ("2026-11-10T14:03:22Z", "2026-12-15T12:04:13Z")


def test_a_story_never_changed_has_equal_published_and_modified_times():
    found = summary("2026-11-10T14:03:22Z", version=1)
    published, modified = page_times(found, {}, "2026-11-10")
    assert published == modified == "2026-11-10T14:03:22Z"


def test_a_time_with_a_zone_offset_is_written_in_utc():
    found = summary("2026-11-10T09:03:22-05:00")
    assert page_times(found, {}, "2026-11-10")[0] == "2026-11-10T14:03:22Z"


def test_an_editors_own_updated_wins_but_is_never_earlier_than_published():
    found = summary("2026-11-10T14:03:22Z", version=2, live="2026-12-15T12:04:13Z")
    assert page_times(found, {"updated": "2026-12-20"}, "2026-11-10")[1] == "2026-12-20"
    assert page_times(found, {"updated": "2026-10-01"}, "2026-11-10")[1] == "2026-11-10T14:03:22Z"


def test_a_story_that_only_ever_had_a_date_keeps_the_date():
    found = summary("", version=1)
    assert page_times(found, {}, "2026-11-10") == ("2026-11-10", "2026-11-10")
    assert page_times(found, {"updated": "2026-11-12"}, "2026-11-10") == ("2026-11-10", "2026-11-12")


def test_a_publication_time_far_from_the_front_matter_date_is_not_mixed_with_it():
    found = summary("2026-11-20T14:03:22Z")
    assert page_times(found, {}, "2026-11-10")[0] == "2026-11-10"


def test_a_translation_follows_its_own_versions_not_its_originals():
    original = summary("2026-11-10T14:03:22Z", version=4, live="2026-12-20T09:00:00Z")
    translation = dataclasses.replace(summary("2026-11-12T08:30:00Z", version=2, live="2026-12-15T12:04:13Z"),
                                      published_at=original.published_at, own_published_at="2026-11-12T08:30:00Z")   # as the edition view builds it
    assert page_times(translation, {}, "2026-11-10") == ("2026-11-12T08:30:00Z", "2026-12-15T12:04:13Z")
    untouched = dataclasses.replace(translation, version_number=1, version_published_at="2026-11-12T08:30:00Z")
    assert page_times(untouched, {}, "2026-11-10") == ("2026-11-12T08:30:00Z", "2026-11-12T08:30:00Z")   # the original's later corrections are not its own


def test_the_head_carries_the_full_times_in_both_places():
    settings = standard_settings_from_mapping({"site": {"name": "T", "language": "en", "productionUrl": "https://t.example.org"}})
    policy = UrlPolicy(settings)
    found = summary("2026-11-10T14:03:22Z", version=3, live="2026-12-15T12:04:13Z")
    entry = entry_for_summary(found, settings, policy)
    assert (entry.published_time, entry.modified_time) == ("2026-11-10T14:03:22Z", "2026-12-15T12:04:13Z")
    head = item_share_preview(entry, settings, policy, opening="", body_image=None).head
    html = HeadBuilder(settings, SiteEnvironment(production=True, origin="https://t.example.org")).build(head)
    assert '<meta property="article:published_time" content="2026-11-10T14:03:22Z">' in html
    assert '<meta property="article:modified_time" content="2026-12-15T12:04:13Z">' in html
    assert '"datePublished":"2026-11-10T14:03:22Z"' in html and '"dateModified":"2026-12-15T12:04:13Z"' in html
