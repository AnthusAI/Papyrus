"""The standard front layout (front_layout.py) and what it adds to the standard card (components.card)."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from papyrus_content.projection.standard import components, front_layout

CSS = front_layout.CSS_PATH.read_text(encoding="utf-8")


def entry(image: str | None = None, author: str = "") -> SimpleNamespace:
    details = (SimpleNamespace(name=author, url=None),) if author else ()
    return SimpleNamespace(
        title="A headline", url="/a/", link=None, summary_text="A blurb.", date="2026-12-01", updated="", image=image, image_dark=None, authors=(), author_details=details,
    )


def test_a_top_is_a_lead_listing_and_a_posts_listing_that_claim_their_stories():
    lead, posts = front_layout.top_listings({"kind": "top", "type": "article", "fallback": "post", "section": "ai", "side": "about", "posts": "post", "postsCount": "4"})
    assert lead == {"kind": "listing", "count": "1", "card": "lead", "layout": "bare", "unique": "true", "type": "article", "fallback": "post", "section": "ai"}
    assert posts == {"kind": "listing", "type": "post", "count": "4", "bucket": "none", "card": "cover", "layout": "bare", "unique": "true", "section": "ai"}


def test_a_top_with_no_posts_type_is_the_lead_alone():
    assert len(front_layout.top_listings({"kind": "top", "type": "article"})) == 1


@pytest.mark.parametrize(("lead", "side", "posts", "shape"), [("L", "S", "P", "lead-side"), ("L", "", "", "lead"), ("", "S", "", "side"), ("", "S", "P", "side")])
def test_only_the_parts_with_something_to_show_are_drawn(lead, side, posts, shape):
    html = front_layout.top_html({"heading": "Top"}, lead, side, posts, 1)
    assert f'data-shape="{shape}"' in html
    assert ("papyrus-top-lead" in html, "papyrus-top-side" in html, "papyrus-top-posts-list" in html) == (bool(lead), bool(side), bool(posts))
    assert (">Top</h2>" in html) == bool(lead)   # a heading over nothing is not drawn


def test_a_top_with_nothing_is_nothing():
    assert front_layout.top_html({"heading": "Top"}, "", "", "") == ""


def test_the_words_of_a_page_file_are_escaped():
    html = front_layout.top_html({"heading": "A & B", "more": '/x/"', "moreLabel": "<all>"}, "L", "", "")
    assert "A &amp; B" in html and "&lt;all&gt;" in html and '/x/&quot;' in html


def test_the_leads_headline_is_under_the_tops_heading_or_takes_its_level():
    assert front_layout.lead_card({"heading": "Top"}).heading_level == 3 and front_layout.lead_card({}).heading_level == 2


def test_a_section_with_no_page_has_a_plain_name_and_no_link_on():
    assert front_layout.group_head_html("AI", "") == '<header class="papyrus-group-head"><h2 class="papyrus-group-title">AI</h2></header>'
    assert front_layout.group_more_html("More AI", "") == ""


@pytest.mark.parametrize("options", [{"tier": "lead"}, {"tier": "feature"}, {"tier": "minimum"}, {"variant": "cover"}, {"variant": "featured"}, {"variant": "brief"}, {"variant": "post"}])
def test_a_sites_drawing_stands_in_only_for_a_missing_picture(options):
    drawing = "<svg></svg>"
    drawn = components.card(entry(), drawing=drawing, **options)
    assert '<span class="markus-card-image papyrus-card-drawing" aria-hidden="true"><svg></svg></span>' in drawn
    stored = components.card(entry(image="/a.png"), drawing=drawing, **options)
    assert 'src="/a.png"' in stored and "papyrus-card-drawing" not in stored


def test_a_kicker_is_over_the_headline_and_escaped():
    html = components.card(entry(), tier="lead", kicker="Law & policy")
    assert html.index('<p class="papyrus-card-kicker">Law &amp; policy</p>') < html.index("markus-card-title")


def test_a_card_can_leave_the_names_out_of_its_date_line():
    assert "An Author" in components.card(entry(author="An Author"), tier="lead")
    without = components.card(entry(author="An Author"), tier="lead", authors=False)
    assert "An Author" not in without and "<time" in without


def test_a_post_nothing_enlarges_keeps_its_picture_in_the_front_layout():
    assert "markus-brief" in components.card(entry(), variant="post", tier="minimum", post_shapes=front_layout.POST_TIER_SHAPES)
    assert "markus-card--line" in components.card(entry(), variant="post", tier="minimum")


def test_the_rules_name_no_site_and_set_no_colour_of_their_own():
    rules = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bmom\b|rh-", rules)


def test_every_documented_property_is_in_the_rules():
    for name in ("gap", "section-gap", "heading-font", "heading-size", "heading-weight", "panel-heading-size", "top-size", "lead-size", "feature-size", "brief-size", "picture-ratio",
                 "picture-radius", "brief-picture", "brief-ratio", "quiet", "kicker"):
        assert f"--papyrus-layout-{name}," in CSS, name
