"""The source-kind rule: aggregation by address or by the page's link density, certain only (src/papyrus_content/reference_source_kind.py)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from .reference_source_kind import (MIN_CONTENT_LINKS, WORDS_PER_CONTENT_LINK, classify_source_kind, is_link_list, source_kind_fields,
                                    source_kind_of_card, structure_features)

TABLE = json.loads((Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests" / "fixtures" / "source-kind-measurements.json").read_text())
PAGES = TABLE["pages"]
PLAYLIST = "https://www.youtube.com/playlist?list=PLJkNSeYcYBlCaamscxip0l2LGYCZ2TIom"


def ratio(page):
    return structure_features(page["words"], page["contentLinks"])["wordsPerContentLink"]


def test_the_limit_sits_in_the_gap_the_measurements_leave_between_hubs_and_articles():
    hubs = [ratio(p) for p in PAGES if p["label"] == "hub"]
    articles = [ratio(p) for p in PAGES if p["label"] == "article" and ratio(p) is not None]
    assert len(hubs) >= 8 and len(articles) >= 15
    assert max(hubs) < WORDS_PER_CONTENT_LINK < min(articles)


def test_every_measured_hub_is_found_and_no_measured_article_is():
    for page in PAGES:
        found = classify_source_kind(page["url"], word_count=page["words"], content_links=page["contentLinks"])
        if page["label"] == "hub":
            assert found is not None and found.basis == "structure", page["url"]
        if page["label"] == "article":
            assert found is None, page["url"]


def test_the_acceptance_hub_page_is_an_aggregation_by_structure():
    page = next(p for p in PAGES if "a-deep-dive-into-memorization" in p["url"])
    found = classify_source_kind(page["url"], word_count=page["words"], content_links=page["contentLinks"])
    assert found.evidence_level == "aggregation" and found.basis == "structure"
    assert found.features == {"words": 346, "contentLinks": 19, "wordsPerContentLink": 18.21}
    assert found.as_card()["rule"] == "source-kind-rule-v1"


def test_a_playlist_address_is_an_aggregation_with_no_page_numbers_at_all():
    found = classify_source_kind(PLAYLIST)
    assert (found.evidence_level, found.basis) == ("aggregation", "address")


def test_one_video_is_a_source_even_when_its_page_links_a_lot():
    assert classify_source_kind("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLJkNSeYcYBlCaamscxip0l2LGYCZ2TIom", word_count=100, content_links=40) is None


@pytest.mark.parametrize("words,links", [(None, None), (500, None), (500, 0), (0, 0), (10, 1), (100, 1)])
def test_missing_or_too_few_numbers_say_nothing(words, links):
    assert classify_source_kind("https://example.org/a", word_count=words, content_links=links) is None


def test_two_links_are_the_least_a_compilation_can_have():
    assert MIN_CONTENT_LINKS == 2
    assert is_link_list(structure_features(20, 2))
    assert not is_link_list(structure_features(20, 1))


def test_the_limit_is_exclusive_and_a_page_just_over_it_is_not_a_link_list():
    assert is_link_list(structure_features(WORDS_PER_CONTENT_LINK * 10 - 1, 10))
    assert not is_link_list(structure_features(WORDS_PER_CONTENT_LINK * 10, 10))


def test_booleans_and_negative_numbers_are_not_counts():
    assert structure_features(True, True) == {"words": None, "contentLinks": None, "wordsPerContentLink": None}
    assert structure_features(-5, 3)["words"] is None


def test_the_card_numbers_are_what_capture_stores():
    card = {"capture": {"wordCount": 346}, "links": {"total": 34, "content": 19}}
    assert source_kind_of_card("https://example.org/hub", card).evidence_level == "aggregation"
    assert source_kind_of_card("https://example.org/hub", {"capture": {"wordCount": 346}}) is None
    assert source_kind_of_card("https://example.org/hub", None) is None


def test_an_existing_value_is_never_replaced_and_unknown_is_a_value():
    found = classify_source_kind(PLAYLIST)
    assert source_kind_fields({}, found) == {"evidenceLevel": "aggregation"}
    assert source_kind_fields({"evidenceLevel": "secondary"}, found) == {}
    assert source_kind_fields({"evidenceLevel": "unknown"}, found) == {}
    assert source_kind_fields({}, None) == {}
