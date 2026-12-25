"""The headline picture in a story history comparison: a side with none says so when the other side has one (PPY-716252)."""
from __future__ import annotations

import re

import pytest

from ...markus_renderer.convert import convert_text_in_process
from ..spimes import PublicActor, PublicEvent, SpimeMedia, SpimeVersion
from .spimes import DEFAULTS, IMAGE_LABELS, SpimePresentation

COVER = "assets/story/cover.png"


def version(cover: bool, title: str = "A story") -> SpimeVersion:
    media = {COVER: SpimeMedia("digest", "/_story-history/story/cover.webp")} if cover else {}
    return SpimeVersion(None, title, "The text.", media, COVER if cover else "")


def sides(before: SpimeVersion, after: SpimeVersion, language: str = "en") -> dict[str, str]:
    event = PublicEvent("revision_saved", "2026-12-11T21:51:27Z", "development-op", PublicActor("interactive"), before=before, after=after)
    # A site in another language supplies its own spime labels; the picture labels come with Papyrus.
    strings = {} if language == "en" else {f"spime.{key}": text for key, text in DEFAULTS.items() if key not in IMAGE_LABELS["es"]}
    markup = SpimePresentation(lambda: None, convert_text_in_process, strings, language, "iso", language).comparison(event)
    return dict(re.findall(r'<section class="spime-(before|after)">(.*?)</section>', markup, re.S))


@pytest.mark.parametrize(("before", "after", "empty"), [(False, True, "before"), (True, False, "after")])
def test_the_side_without_a_headline_picture_says_so_and_the_other_shows_its_picture(before, after, empty):
    shown = sides(version(before), version(after))
    pictured = "after" if empty == "before" else "before"
    assert "No headline image." in shown[empty] and "<img" not in shown[empty]
    assert '<img src="/_story-history/story/cover.webp"' in shown[pictured] and "No headline image." not in shown[pictured]


def test_versions_that_both_have_no_headline_picture_say_nothing_about_one():
    shown = sides(version(False, "Before"), version(False, "After"))
    assert "No headline image." not in "".join(shown.values())


def test_the_note_is_in_the_sites_language():
    assert "Sin imagen de portada." in sides(version(False), version(True), "es")["before"]
    assert "无头图。" in sides(version(False), version(True), "zh-Hans")["before"]


# Ryan, 2026-12-14: no "Updated" date when it is the published date's own calendar day, read in the site's time zone.
UPDATED_WORDS = {"en": ("Updated", {}), "es-419": ("Actualizado", {"spime.updated": "Actualizado {date}"}), "zh-Hans": ("更新于", {"spime.updated": "更新于 {date}"})}


def updated_markup(published: str, updated: str | None, *, language: str = "en", time_zone: str = "") -> str:
    from ..spimes import PublicStorySpime

    history = PublicStorySpime(published, None, (), updated)
    strings = UPDATED_WORDS[language][1]
    presentation = SpimePresentation(lambda: history, convert_text_in_process, strings, language, "iso", language if language != "en" else "", time_zone=time_zone)
    return presentation.updated()


@pytest.mark.parametrize("language", sorted(UPDATED_WORDS))
def test_an_update_on_the_published_day_is_not_shown(language):
    assert updated_markup("2026-12-15T09:00:00Z", "2026-12-15T21:30:00Z", language=language) == ""


@pytest.mark.parametrize("language", sorted(UPDATED_WORDS))
def test_an_update_on_another_day_is_shown_in_the_sites_language(language):
    markup = updated_markup("2026-12-15T09:00:00Z", "2026-12-17T01:00:00Z", language=language)
    assert UPDATED_WORDS[language][0] in markup and 'datetime="2026-12-17T01:00:00Z"' in markup


def test_no_update_means_no_updated_date():
    assert updated_markup("2026-12-15T09:00:00Z", None) == ""


def test_days_that_differ_in_utc_but_match_in_the_sites_zone_are_hidden():
    # 23:30 on the 15th and 02:00 on the 16th UTC are 18:30 and 21:00 on the 15th in New York.
    assert updated_markup("2026-12-15T23:30:00Z", "2026-12-16T02:00:00Z") != ""
    assert updated_markup("2026-12-15T23:30:00Z", "2026-12-16T02:00:00Z", time_zone="America/New_York") == ""


def test_days_that_match_in_utc_but_differ_in_the_sites_zone_are_shown_on_the_zones_day():
    # 02:00 and 06:00 UTC on the 16th are the evening of the 15th and the morning of the 16th in New York.
    assert updated_markup("2026-12-16T02:00:00Z", "2026-12-16T06:00:00Z") == ""
    markup = updated_markup("2026-12-16T02:00:00Z", "2026-12-16T06:00:00Z", time_zone="America/New_York")
    assert ">December 16, 2026<" in markup


def test_the_shown_day_is_the_one_in_the_sites_zone():
    markup = updated_markup("2026-12-10T09:00:00Z", "2026-12-16T02:00:00Z", time_zone="America/New_York")
    assert ">December 15, 2026<" in markup


def test_a_time_zone_that_is_not_an_iana_name_fails_the_site_settings():
    from .config import standard_settings_from_mapping

    with pytest.raises(ValueError, match="site.timeZone"):
        standard_settings_from_mapping({"site": {"name": "Site", "timeZone": "Mars/Olympus"}})


POST = "https://x.com/example/status/1234567890123456789"


def test_an_embedded_post_in_an_earlier_version_is_its_address():
    """The post's snapshot is private front matter, so the history names the post and never fails the page on it."""
    earlier = SpimeVersion(None, "Before", f'The lead.\n\n::tweet{{url="{POST}"}}\n\nThe rest.')
    shown = sides(earlier, SpimeVersion(None, "After", "The lead.\n\nThe rest."))
    assert f'<a href="{POST}">{POST}</a>' in shown["before"]
    assert "::tweet" not in shown["before"] and POST not in shown["after"]
