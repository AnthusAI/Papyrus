"""The roundup email's cover pictures (the behaviour is features_backend/announcements/roundup-email.feature)."""
from __future__ import annotations

from papyrus_content.list_cadence import assembler, roundup_picture

ORIGIN = "https://m.example"
META = {"renditions": [{"format": fmt, "width": width, "height": round(width * 9 / 16), "href": f"assets/responsive/assets/a/cover-{width}.{fmt}"}
                       for fmt in ("webp", "png") for width in (480, 768, 1024, 1366, 1920)]}


def _fetch(seen):
    def fetch(url):
        seen.append(url)
        return META
    return fetch


def test_the_picture_is_the_smallest_png_or_jpeg_rendition_wide_enough_for_a_screen_with_twice_the_pixels():
    seen: list[str] = []
    line = roundup_picture.picture_of("assets/a/cover.png", "A tide gauge", "Tides", ORIGIN, fetch=_fetch(seen))
    assert line == '![A tide gauge](https://m.example/assets/responsive/assets/a/cover-1366.png "1366x768")'   # not the webp, not 1024 (under 1072)
    assert seen == ["https://m.example/assets/responsive/assets/a/cover.meta.json"]


def test_the_widest_rendition_is_used_when_none_is_wide_enough_and_the_title_is_the_alt_when_there_is_no_alt():
    meta = {"renditions": [item for item in META["renditions"] if item["format"] == "png" and item["width"] <= 768]}
    line = roundup_picture.picture_of("assets/a/cover.png", "", "Tides [live]", ORIGIN, fetch=lambda url: meta)
    assert line.startswith("![Tides live](https://m.example/assets/responsive/assets/a/cover-768.png ")


def test_a_cover_the_site_has_no_email_safe_rendition_of_gives_no_picture():
    webp = {"renditions": [item for item in META["renditions"] if item["format"] == "webp"]}
    assert roundup_picture.picture_of("assets/a/cover.png", "x", "T", ORIGIN, fetch=lambda url: webp) == ""
    assert roundup_picture.picture_of("assets/a/cover.png", "x", "T", ORIGIN, fetch=lambda url: None) == ""


def test_only_a_cover_on_the_sites_own_domain_over_https_counts():
    fetch = lambda url: META   # noqa: E731
    assert roundup_picture.picture_of("https://other.example/cover.png", "x", "T", ORIGIN, fetch=fetch) == ""
    assert roundup_picture.picture_of("assets/a/cover.png", "x", "T", "http://m.example", fetch=fetch) == ""
    assert roundup_picture.picture_of("", "x", "T", ORIGIN, fetch=fetch) == ""
    assert roundup_picture.picture_of("https://m.example/assets/a/cover.png", "x", "T", ORIGIN, fetch=fetch).startswith("![x](https://m.example/")


def _story(stars, picture):
    from dataclasses import replace

    from papyrus_content.list_cadence.assembler_test import story
    return replace(story("tides", stars=stars), picture=picture)


def test_the_block_ends_with_the_cover_for_four_stars_and_up_and_a_three_star_story_is_text():
    picture = '![x](https://m.example/c.png "10x10")'
    assert assembler.blurb_of(_story(5, picture)).endswith("\n" + picture) and assembler.blurb_of(_story(4, picture)).endswith("\n" + picture)
    assert assembler.blurb_of(_story(3, picture)) == "[Tides](https://machines.example/tides) About tides."
    assert assembler.blurb_of(_story(5, "")) == "[Tides](https://machines.example/tides) About tides."
