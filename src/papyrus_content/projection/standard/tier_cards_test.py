"""The built-in prominence tier cards (components.card): what a site with no ``card`` hook draws for ``::include card="..."`` and for each tier of a front."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from papyrus_content.projection.standard import components


def entry(image: str | None = "/a.png", dark: str | None = None, summary: str = "A blurb.") -> SimpleNamespace:
    return SimpleNamespace(
        title="A headline", url="/a/", link=None, summary_text=summary, date="2026-12-01", updated="", image=image, image_dark=dark, authors=(), author_details=(),
    )


def drawn(**kwargs) -> str:
    return components.card(entry(**{key: kwargs.pop(key) for key in ("image", "dark", "summary") if key in kwargs}), **kwargs)


def test_a_lead_has_the_lead_class_and_an_eager_picture():
    html = drawn(tier="lead", index=0)
    assert 'class="markus-card markus-card--lead" data-tier="lead"' in html
    assert 'loading="eager" fetchpriority="high"' in html


def test_only_the_first_lead_picture_is_eager():
    assert 'loading="eager"' not in drawn(tier="lead", index=1)
    assert 'loading="eager"' not in drawn(tier="feature", index=0)


def test_a_night_picture_is_eager_too_on_the_lead():
    assert drawn(tier="lead", index=0, dark="/b.png").count('loading="eager" fetchpriority="high"') == 2


def test_a_feature_is_a_large_card_with_its_blurb():
    html = drawn(tier="feature")
    assert 'markus-card--feature" data-tier="feature"' in html and "markus-card-summary" in html and 'loading="lazy"' in html


def test_a_minimum_story_is_a_brief_with_picture_headline_date_and_blurb():
    html = drawn(tier="minimum")
    assert 'markus-brief" data-tier="minimum"' in html and "markus-brief-media" in html and "<time" in html and "papyrus-brief-blurb" in html


@pytest.mark.parametrize("tier", ["lead", "feature", "minimum"])
def test_no_picture_means_no_picture_box(tier):
    html = drawn(tier=tier, image=None)
    assert "markus-card-image" not in html and "markus-brief-media" not in html and "<img" not in html


@pytest.mark.parametrize("variant", ["lead", "large", "small", "post", "cover", "featured", "brief", "line"])
def test_every_built_in_variant_draws_without_a_picture_box_when_there_is_no_picture(variant):
    html = drawn(variant=variant, image=None)
    assert "<img" not in html and "markus-brief-media" not in html and "A headline" in html


def test_a_lead_variant_is_the_lead_card_and_a_large_group_card_says_its_place():
    assert 'markus-card--lead" data-tier="lead"' in drawn(variant="lead")
    assert "markus-card--large markus-card--first" in drawn(variant="large", index=0, count=4)
    assert "markus-card--first" not in drawn(variant="large", index=1, count=4)
    assert "markus-card--solo" in drawn(variant="large", index=0, count=1)


def test_a_tier_wins_over_a_story_variant():
    assert 'data-tier="feature"' in drawn(variant="large", tier="feature") and "markus-card--large" not in drawn(variant="large", tier="feature")


def test_a_post_is_the_shape_its_tier_asks_for():
    assert "markus-card--cover" in drawn(variant="post", tier="lead")
    assert "markus-card--featured" in drawn(variant="post", tier="feature")
    assert "markus-card--line" in drawn(variant="post", tier="minimum")


@pytest.mark.parametrize("variant", ["post", "cover", "featured", "brief", "line"])
def test_a_post_has_no_blurb(variant):
    assert "markus-card-summary" not in drawn(variant=variant)


def test_a_line_is_a_headline_and_a_date_only():
    html = drawn(variant="line")
    assert "<img" not in html and "<time" in html and 'href="/a/"' in html


@pytest.mark.parametrize("variant", [None, *components.CARD_VARIANTS])
@pytest.mark.parametrize("tier", [None, "lead", "feature", "minimum"])
def test_no_card_prints_a_star_value_or_a_review_label(variant, tier):
    html = drawn(variant=variant, tier=tier)
    assert not re.search(r"\bstars?\b|rating|accepted automatically|\u2605", html, re.I)


def test_a_card_with_no_variant_or_tier_is_what_it_always_was():
    assert drawn().startswith('<article class="markus-card"><img class="markus-card-image" src="/a.png" alt="" loading="lazy">')
