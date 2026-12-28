"""The roundup email's cover pictures (the behaviour is features_backend/announcements/roundup-email.feature)."""
from __future__ import annotations

import pytest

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


@pytest.mark.parametrize("stars", [3, 4, 5])
def test_the_block_ends_with_the_cover_whatever_the_rating(stars):
    picture = '![x](https://m.example/c.png "10x10")'
    assert assembler.blurb_of(_story(stars, picture)).endswith("\n" + picture)
    assert assembler.pick_of(_story(stars, picture)).shows_picture


def test_a_story_with_no_picture_is_text():
    assert assembler.blurb_of(_story(5, "")) == "[Tides](https://machines.example/tides) About tides."


def _site():
    from papyrus_content.list_cadence.story_issue_test import Site
    return Site()


def test_the_real_blurb_with_its_cover_goes_through_the_real_fill_and_an_edit_keeps_the_cover():
    """PPY-fc-roundup-covers: ``fill`` refused every Story with a cover ("its link is not allowed") because the cover's address is neither the Story's page nor in the Story."""
    from papyrus_content.announcements.assembly import AssemblyRefused

    picture = '![x](https://m.example/assets/responsive/assets/a/cover-1366.png "1366x768")'
    site = _site()
    pick = assembler.pick_of(_story(5, picture))
    filled = site.assembly.fill(site.lineage, [pick], by="assembler", now="2026-11-20T09:00:00Z")
    assert filled.added == ["tides"] and filled.left_out == {}
    held = site.assembly.versions.text(site.assembly.versions.row(site.lineage))
    assert held.endswith(picture)
    version = int(site.assembly.versions.row(site.lineage)["version"])
    rewritten = f"[Tides](https://machines.example/tides) New words.\n{picture}"
    site.assembly.rewrite(site.lineage, "tides", rewritten, replaces=version, by="ada", url=pick.url, now="2026-11-20T09:05:00Z")   # the cover stays
    other = rewritten.replace("cover-1366", "someone-elses-1366")
    with pytest.raises(AssemblyRefused):
        site.assembly.rewrite(site.lineage, "tides", other, replaces=version + 1, by="ada", url=pick.url, now="2026-11-20T09:06:00Z")


def test_an_invented_link_or_another_picture_is_still_refused():
    from papyrus_content.newsletter import slot_links

    cover = "https://m.example/c.png"
    block = f'[T](https://m.example/t) words\n![x]({cover} "10x10")'
    assert slot_links.link_problems(block, story_url="https://m.example/t", story_picture=cover) == []
    assert len(slot_links.link_problems(block, story_url="https://m.example/t")) == 1
    assert len(slot_links.link_problems(block.replace("c.png", "d.png"), story_url="https://m.example/t", story_picture=cover)) == 1
    assert len(slot_links.link_problems(block + " https://evil.example/x", story_url="https://m.example/t", story_picture=cover)) == 1


WEBP_ONLY = {"renditions": [item for item in META["renditions"] if item["format"] == "webp"]}


class _MemoryStore:
    def __init__(self, held):
        self.held = dict(held)
        self.written = []

    def get(self, key):
        return self.held.get(key)

    def put(self, key, body, *, cache_control):
        self.held[key] = body
        self.written.append(key)


def _webp_of(width, height, color=(200, 30, 30, 255)):
    from io import BytesIO

    from PIL import Image
    written = BytesIO()
    Image.new("RGBA", (width, height), color).save(written, format="WEBP")
    return written.getvalue()


def test_a_cover_with_only_webp_renditions_is_converted_once_to_a_jpeg_the_email_uses():
    store = _MemoryStore({"assets/responsive/assets/a/cover-1366.webp": _webp_of(1366, 768)})
    convert = roundup_picture.email_copy_of(store)
    first = roundup_picture.picture_result("assets/a/cover.webp", "Tides", "T", ORIGIN, fetch=lambda url: WEBP_ONLY, convert=convert)
    assert first.problem == ""
    assert first.line == '![Tides](https://m.example/assets/responsive/assets/a/cover-email-1366.jpg "1366x768")'
    assert store.written == ["assets/responsive/assets/a/cover-email-1366.jpg"]
    from io import BytesIO

    from PIL import Image
    with Image.open(BytesIO(store.held[store.written[0]])) as converted:
        assert converted.format == "JPEG" and converted.size == (1366, 768)
    again = roundup_picture.picture_result("assets/a/cover.webp", "Tides", "T", ORIGIN, fetch=lambda url: WEBP_ONLY, convert=convert)
    assert again == first and store.written == ["assets/responsive/assets/a/cover-email-1366.jpg"]


def test_a_webp_only_cover_whose_picture_cannot_be_read_says_why():
    convert = roundup_picture.email_copy_of(_MemoryStore({"assets/responsive/assets/a/cover-1366.webp": b"not a picture"}))
    result = roundup_picture.picture_result("assets/a/cover.webp", "x", "T", ORIGIN, fetch=lambda url: WEBP_ONLY, convert=convert)
    assert result.line == "" and "WebP or AVIF" in result.problem
    assert "WebP or AVIF" in roundup_picture.picture_result("assets/a/cover.webp", "x", "T", ORIGIN, fetch=lambda url: WEBP_ONLY).problem


def test_every_reason_for_no_picture_is_said_in_words():
    assert "no cover" in roundup_picture.picture_result("", "x", "T", ORIGIN).problem
    assert "no renditions" in roundup_picture.picture_result("assets/a/cover.png", "x", "T", ORIGIN, fetch=lambda url: None).problem
    assert "own address" in roundup_picture.picture_result("https://other.example/c.png", "x", "T", ORIGIN).problem


def test_a_store_that_fails_to_read_or_write_gives_no_picture_and_does_not_raise():
    class BrokenStore(_MemoryStore):
        def get(self, key):
            raise TimeoutError("the store did not answer")

    class RefusingStore(_MemoryStore):
        def put(self, key, body, *, cache_control):
            raise PermissionError("the store refused the write")

    for store in (BrokenStore({}), RefusingStore({"assets/responsive/assets/a/cover-1366.webp": _webp_of(1366, 768)})):
        result = roundup_picture.picture_result("assets/a/cover.webp", "x", "T", ORIGIN, fetch=lambda url: WEBP_ONLY, convert=roundup_picture.email_copy_of(store))
        assert result.line == "" and "WebP or AVIF" in result.problem
