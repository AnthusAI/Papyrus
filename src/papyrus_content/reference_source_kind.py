"""A Reference's evidence level, read by a plain decision rule: is this page an aggregation of other sources? (PPY-3dcc04, epic PPY-f8ff49)

``Reference.evidenceLevel`` is ``primary``, ``secondary``, ``aggregation`` or ``unknown``. This module writes **only ``aggregation``**, and only where the
page itself shows it; every other page stays empty ("not known"), which is a real answer. No model decides: there is no feedback in this loop to train
one, and a measured rule on what capture already reads is enough (see "What was measured" below). Two bases, both certain enough to act on:

* ``address``: the address names a collection of videos (a YouTube playlist, a Vimeo showcase, a TED playlist ...), ``reference_medium.classify_address``.
* ``structure``: the page's main content has a content link at least every ``WORDS_PER_CONTENT_LINK`` words and at least ``MIN_CONTENT_LINKS`` of
  them. A page that is mostly a list of links to other sources is a compilation of them, whatever it is called. The inputs are two numbers capture
  already stores on the curation card (the text's word count, and how many of the page's links are content links, ``reference_outbound_links``),
  so the rule needs no network and no page text.

What was measured (2026-11-04, pages fetched once from the public web and reduced to those two numbers; the table is in
``procedures/newsroom/tests/fixtures/source-kind-measurements.json`` and a test asserts the limit stays inside the gap): words per content link ran
from 1.7 to 20.2 on the eight pages a person would call a hub or reading list (a series index, a course syllabus, two awesome-lists, a link roundup, a
newsletter front page, a link board), 21.6 and 24.9 on two indexes of one site's own posts, and from 36.9 upward on all seventeen ordinary articles
with a readable link count, including the most link-dense one. ``WORDS_PER_CONTENT_LINK`` is the middle of that gap. The
limit is not a tuned constant; it moves only when the table gains rows that say otherwise.

What the rule cannot see, said plainly: a page whose content links the extractor files elsewhere (it keys on ``<article>``/``<main>``; a few sites file every
link as navigation) has too few content links and stays empty; a hub whose entries carry long descriptions (an index with excerpts) is sparser than the
limit and stays empty; an article with a very long reference list in the body could cross it. A false "aggregation" costs more than a miss, because the
page is then followed and kept out of knowledge searches, so the rule errs towards empty. A value an editor or anything else already wrote on the
Reference is never replaced (``source_kind_fields``).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .reference_medium import EVIDENCE_AGGREGATION, classify_address

RULE_VERSION = "source-kind-rule-v1"
BASIS_ADDRESS, BASIS_STRUCTURE = "address", "structure"
MIN_CONTENT_LINKS = 2          # fewer than two sources is not a compilation of sources
WORDS_PER_CONTENT_LINK = 30.0  # the middle of the measured gap (24.9 .. 36.9); see the module docstring


@dataclass(frozen=True)
class SourceKind:
    """What the rule found. ``evidence_level`` is ``aggregation``; anything else is no result (``None`` from ``classify_source_kind``)."""

    evidence_level: str
    basis: str
    features: Mapping[str, Any]

    def as_card(self) -> dict[str, Any]:
        return {"evidenceLevel": self.evidence_level, "basis": self.basis, "rule": RULE_VERSION, "features": dict(self.features)}


def structure_features(word_count: Any, content_links: Any) -> dict[str, Any]:
    """The two numbers the structural rule reads, and their ratio (``wordsPerContentLink``, None when there are no content links)."""
    words = int(word_count) if isinstance(word_count, (int, float)) and not isinstance(word_count, bool) and word_count >= 0 else None
    links = int(content_links) if isinstance(content_links, (int, float)) and not isinstance(content_links, bool) and content_links >= 0 else None
    ratio = round(words / links, 2) if words is not None and links else None
    return {"words": words, "contentLinks": links, "wordsPerContentLink": ratio}


def is_link_list(features: Mapping[str, Any]) -> bool:
    """True when the page is mostly a list of links to other sources."""
    ratio, links = features.get("wordsPerContentLink"), features.get("contentLinks")
    return bool(links is not None and links >= MIN_CONTENT_LINKS and ratio is not None and ratio < WORDS_PER_CONTENT_LINK)


def classify_source_kind(address: Any, *, word_count: Any = None, content_links: Any = None) -> SourceKind | None:
    """The address first (certain), then the page's structure. ``None`` means "not known", never "not an aggregation"."""
    found = classify_address(address)
    features = structure_features(word_count, content_links)
    if found.evidence_level == EVIDENCE_AGGREGATION:
        return SourceKind(EVIDENCE_AGGREGATION, BASIS_ADDRESS, features)
    if found.medium:
        return None    # one video (or other single medium) is a source, whatever else its page links
    if is_link_list(features):
        return SourceKind(EVIDENCE_AGGREGATION, BASIS_STRUCTURE, features)
    return None


def card_numbers(card: Mapping[str, Any] | None) -> tuple[Any, Any]:
    """``(word count, content links)`` from a curation card (``capture.wordCount``, ``links.content``), or ``(None, None)``."""
    if not card:
        return None, None
    return (card.get("capture") or {}).get("wordCount"), (card.get("links") or {}).get("content")


def source_kind_of_card(address: Any, card: Mapping[str, Any] | None) -> SourceKind | None:
    words, links = card_numbers(card)
    return classify_source_kind(address, word_count=words, content_links=links)


def source_kind_fields(reference: Mapping[str, Any], kind: SourceKind | None) -> dict[str, Any]:
    """The Reference fields to write for a finding: ``evidenceLevel`` only when the Reference has none. A value already there (an editor's, or an
    earlier finding) is never replaced."""
    if kind is None or reference.get("evidenceLevel"):
        return {}
    return {"evidenceLevel": kind.evidence_level}
