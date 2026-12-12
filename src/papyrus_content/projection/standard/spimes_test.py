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
