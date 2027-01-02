from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from types import SimpleNamespace

import pytest

from papyrus_content.projection.standard import includes
from papyrus_content.projection.standard.config import standard_settings_from_mapping
from papyrus_content.projection.standard import components
from papyrus_content.projection.standard.prominence_blocks import (
    CSS_PATH, SCRIPT_PATH, Placed, brief_cap, build_rows, front_html, place, placements, slots_with, style_html, tiers_of,
)
from papyrus_content.projection.standard.prominence_config import ProminenceSettings, prominence_settings_from_mapping

AS_OF = date(2026, 12, 9)


@dataclass(frozen=True)
class Card:
    slug: str
    date: str
    updated: str = ""

    @property
    def item_id(self) -> str:
        return f"id-{self.slug}"

    @property
    def summary(self):
        return SimpleNamespace(lineage_id=f"lineage-{self.slug}")


def card(slug: str, days_old: int = 1) -> Card:
    return Card(slug, date.fromordinal(AS_OF.toordinal() - days_old).isoformat())


def stars_of(**ratings: int) -> dict[str, int]:
    return {f"lineage-{slug}": count for slug, count in ratings.items()}


def slugs(entries) -> list[str]:
    return [entry.slug for entry in entries]


SETTINGS = ProminenceSettings()


def ranked(count: int) -> list[Card]:
    return [card(f"s{number}", number) for number in range(1, count + 1)]


def test_nothing_rated_is_the_ranked_list_cut_to_the_limit_and_plain():
    placed = place(ranked(8), "home", {}, SETTINGS, AS_OF, limit=5)
    assert placed.plain and slugs(placed.entries) == ["s1", "s2", "s3", "s4", "s5"] and placed.tiers is None


def test_an_unknown_day_features_nothing():
    assert place(ranked(4), "home", stars_of(s3=5), SETTINGS, None).plain


def test_position_mode_features_nothing_even_with_ratings():
    position = prominence_settings_from_mapping({"mode": "position"})
    assert place(ranked(4), "home", stars_of(s3=5), position, AS_OF).plain


def test_a_five_star_story_in_its_window_is_the_lead_wherever_the_ranking_put_it_and_shows_once():
    placed = place(ranked(8), "listing", stars_of(s7=5), SETTINGS, AS_OF)
    assert slugs(placed.lead) == ["s7"] and slugs(placed.feature) == []
    assert slugs(placed.entries) == ["s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8"], "the shown Stories stay in the ranking order"
    assert slugs(placed.stream) == ["s1", "s2", "s3", "s4", "s5", "s6", "s8"]
    assert placed.tiers == [["lead", ["id-s7"]], ["feature", []]]


def test_the_limit_counts_the_featured_stories_and_keeps_the_block_to_the_size_it_was_asked_for():
    placed = place(ranked(10), "home", stars_of(s9=5, s3=4, s2=4), SETTINGS, AS_OF, limit=4)
    assert slugs(placed.lead) == ["s9"] and slugs(placed.feature) == ["s2", "s3"]
    assert slugs(placed.entries) == ["s1", "s2", "s3", "s9"], "four cards: the three featured Stories and the first Story of the stream, in the ranking order"


def test_a_limit_smaller_than_the_slots_keeps_the_lead_first_and_gives_the_rest_back_to_the_stream():
    placed = place(ranked(10), "home", stars_of(s9=5, s3=4, s2=4), SETTINGS, AS_OF, limit=2)
    assert slugs(placed.lead) == ["s9"] and slugs(placed.feature) == ["s2"] and slugs(placed.entries) == ["s2", "s9"]


def test_a_limit_of_zero_shows_nothing_featured():
    placed = place(ranked(5), "home", stars_of(s3=5), SETTINGS, AS_OF, limit=0)
    assert placed.plain and placed.entries == ()


def test_the_slot_attributes_of_an_include_override_the_settings():
    placed = place(ranked(6), "listing", stars_of(s2=4, s3=4, s4=4), SETTINGS, AS_OF, feature=1)
    assert len(placed.feature) == 1
    assert slots_with(SETTINGS, "listing", lead=0).slots_for("listing").lead == 0
    assert place(ranked(6), "listing", stars_of(s2=5), SETTINGS, AS_OF, lead=0, feature=0).plain


def test_a_story_outside_its_dwell_window_is_never_featured():
    assert place([card("old", 30), card("new", 1)], "home", stars_of(old=5, new=3), SETTINGS, AS_OF).plain


def test_uncapped_rows_place_every_card_and_a_cap_keeps_whole_rows():
    stream = ranked(7)
    everything = build_rows([], [], stream)
    assert [len(row.entries) for row in everything.rows] == [3, 3, 1] and everything.unplaced == ()
    capped = build_rows([], [], stream, stream_rows=1)
    assert [len(row.entries) for row in capped.rows] == [3] and len(capped.unplaced) == 4


def test_a_capped_block_shows_only_the_cards_its_rows_hold():
    placed = place(ranked(12), "group", stars_of(s5=5), SETTINGS, AS_OF, capped=True)
    assert slugs(placed.lead) == ["s5"] and len(placed.entries) == 1 + 2 + 3, "the lead, the two cards beside it and one row of three"
    assert placed.stream_rows == 1


def _front(placed, block="home"):
    return front_html(placed.rows, lambda entry, tier, index, count: f'<article data-index="{index}" data-count="{count}">{entry.slug}</article>', block=block)


def _column(html: str, name: str) -> list[str]:
    body = html.split(f'<div class="{name}">', 1)[1]
    for stop in ('<div class="papyrus-front-rail">', "</div></div></div>"):
        body = body.split(stop, 1)[0]
    return re.findall(r"<article[^>]*>([^<]+)</article>", body)


def test_the_markup_names_layouts_and_never_a_rating():
    html = _front(place(ranked(8), "home", stars_of(s5=5, s2=4), SETTINGS, AS_OF))
    assert html.startswith('<div class="papyrus-rows papyrus-front" data-block="home"><div class="papyrus-front-top"><div class="papyrus-front-main">')
    assert re.findall(r'data-tier="([a-z]+)"', html) == ["lead", "feature", "minimum", "minimum", "minimum", "minimum", "minimum", "minimum"]
    assert not re.search(r"star|dwell|rating", html)
    assert re.findall(r'data-index="(\d+)"', html) == [str(number) for number in range(8)], "the markup lists the cards in reading order"
    assert set(re.findall(r'data-count="(\d+)"', html)) == {"8"}


def test_a_front_puts_the_lead_and_features_in_the_main_column_and_every_minimum_story_beside_it_in_the_ranked_order():
    html = _front(place(ranked(8), "listing", stars_of(s5=5, s2=4), SETTINGS, AS_OF))
    assert _column(html, "papyrus-front-main") == ["s5", "s2"]
    assert _column(html, "papyrus-front-rail") == ["s1", "s3", "s4", "s6", "s7", "s8"]
    assert "papyrus-front-grid" not in html and "papyrus-row " not in html, "nothing is set below the main column"


def test_a_block_with_nothing_featured_is_a_grid_of_briefs():
    plan = build_rows([], [], ranked(3))
    html = front_html(plan, lambda entry, tier, index, count: f"<article>{entry.slug}</article>", block="group")
    assert '<div class="papyrus-front-grid">' in html and "papyrus-front-main" not in html and "papyrus-front-rail" not in html
    assert re.findall(r'data-tier="([a-z]+)"><article>([^<]+)', html) == [("minimum", "s1"), ("minimum", "s2"), ("minimum", "s3")]


def test_a_block_kind_sends_its_briefs_setting_and_an_include_overrides_it():
    assert [brief_cap(SETTINGS, kind) for kind in ("home", "group", "sectionFront", "listing")] == [12, 15, 8, 8]
    assert brief_cap(SETTINGS, "group", briefs=4) == 4
    assert brief_cap(SETTINGS, "group", stream_rows=2) is None, "an include that caps by rows keeps its rows cap"
    tuned = prominence_settings_from_mapping({"slots": {"group": {"briefs": 6}}})
    assert brief_cap(tuned, "group") == 6 and tuned.slots_for("group").stream_rows == 1


def test_a_front_sends_at_most_its_briefs_best_first_and_the_featured_stories_too():
    placed = place(ranked(30), "group", stars_of(s20=5), SETTINGS, AS_OF, briefs=15)
    assert slugs(placed.lead) == ["s20"] and len(placed.stream) == 15
    assert slugs(placed.stream) == [f"s{number}" for number in range(1, 16)]
    assert len(placed.entries) == 16


def test_the_briefs_setting_is_checked():
    with pytest.raises(ValueError, match="listings.prominence.slots.group.briefs"):
        prominence_settings_from_mapping({"slots": {"group": {"briefs": -1}}})


def test_the_default_minimum_card_is_a_brief_with_its_picture_headline_date_and_blurb():
    entry = SimpleNamespace(
        title="Brief story", url="/essays/brief-story/", link=None, image="/img/a.jpg", image_dark=None, date="2026-12-01",
        summary_text="One sentence about it.", author_details=(),
    )
    brief = components.card(entry, tier="minimum")
    assert brief.startswith('<article class="markus-card markus-card--minimum markus-brief" data-tier="minimum">')
    assert '<span class="markus-brief-media"><img class="markus-card-image" src="/img/a.jpg"' in brief
    assert '<h2 class="markus-card-title"><a href="/essays/brief-story/">Brief story</a></h2>' in brief
    assert "<time" in brief and '<p class="markus-card-summary papyrus-brief-blurb">One sentence about it.</p>' in brief
    assert "markus-brief" not in components.card(entry, tier="lead") and "markus-brief" not in components.card(entry)


def test_placements_say_the_tier_the_row_pattern_and_the_slot():
    placed = place(ranked(8), "home", stars_of(s5=5, s2=4), SETTINGS, AS_OF)
    found = placements(placed.rows)
    first = found[0]
    assert (first.entry.slug, first.tier, first.pattern, first.row, first.slot) == ("s5", "lead", "lead", 0, 0)
    assert [(each.tier, each.slot) for each in found[1:3]] == [("minimum", 1), ("minimum", 2)]
    assert next(each for each in found if each.entry.slug == "s2").tier == "feature"
    assert {each.pattern for each in found} <= {"lead", "feature", "solo", "stream"}


def _rule(css: str, selector: str) -> str:
    found = re.findall(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert found, selector
    return " ".join(found)


def test_the_side_column_fits_whole_briefs_to_the_main_columns_height():
    css = CSS_PATH.read_text(encoding="utf-8")
    assert "align-items: stretch" in _rule(css, ".papyrus-front-top")
    rail = _rule(css, ".papyrus-front-rail")
    assert "contain: size" in rail and "flex-wrap: wrap" in rail and "overflow: hidden" in rail
    assert "width: 100%" in _rule(css, ".papyrus-front-rail > .papyrus-slot")
    assert "line-clamp: 3" in _rule(css, ".papyrus-brief-blurb") and "line-clamp: none" in _rule(css, ".papyrus-brief-blurb[data-whole]")
    assert "color" not in _rule(css, ".papyrus-brief-blurb").replace("line-clamp", ""), "a brief's blurb is the same colour as a featured card's"
    assert "background" in _rule(css, ".papyrus-front-main > .papyrus-slot[data-tier=\"feature\"] > .markus-card"), "a feature sits on a panel"


def test_no_text_on_a_front_is_set_below_fourteen_pixels():
    css = CSS_PATH.read_text(encoding="utf-8")
    sizes = [float(value) for value in re.findall(r"font-size:\s*([\d.]+)rem", css)]
    assert sizes and min(sizes) * 16 >= 14, sizes
    assert not re.search(r"font-size:\s*[\d.]+px", css)


def test_every_index_page_blurb_is_set_at_the_article_body_size():
    assets = CSS_PATH.parent
    blurb_rules = re.compile(r"[^{}]*(?:card-summary|brief-blurb|home-page-summary|home-page-excerpt)[^{}]*\{[^{}]*\}")
    sized = [
        (name, rule)
        for name in ("papyrus-prominence.css", "papyrus-front-layout.css", "papyrus-home-page.css", "papyrus-publication.css")
        for rule in blurb_rules.findall(re.sub(r"/\*.*?\*/", "", (assets / name).read_text(encoding="utf-8"), flags=re.S))
        if "font-size" in rule
    ]
    assert {name for name, _ in sized} == {"papyrus-prominence.css", "papyrus-front-layout.css", "papyrus-home-page.css", "papyrus-publication.css"}
    for name, rule in sized:
        assert "font-size: var(--papyrus-text-body-size" in rule and "line-height: var(--papyrus-text-body-line" in rule, (name, rule)


def test_the_layout_rules_and_the_side_column_script_ride_together():
    html = style_html()
    assert html.startswith('<style data-papyrus="prominence">') and '</style><script data-papyrus="prominence">' in html and html.endswith("</script>")
    script = SCRIPT_PATH.read_text(encoding="utf-8")
    assert ".papyrus-front-rail" in script and ".papyrus-brief-blurb" in script and "</script" not in script
    assert 'setAttribute("data-whole"' in script and 'removeAttribute("data-whole")' in script and "ResizeObserver" in script


def test_tiers_are_none_for_a_block_with_nothing_featured():
    assert tiers_of([], []) is None and Placed(entries=(card("a"),)).tiers is None


@pytest.mark.parametrize("attributes, message", [
    ('prominence="huge"', "prominence must be one of home, group, sectionFront, listing, none"),
    ('prominence="listing" layout="bare"', "takes the default grid"),
    ('prominence="listing" tag="ul" layout="bare"', "takes the default grid"),
    ('lead="1"', "go with prominence"),
    ('prominence="none" feature="1"', 'need a prominence block kind'),
    ('prominence="listing" streamRows="x"', "streamRows must be a whole number"),
    ('prominence="group" briefs="x"', "briefs must be a whole number"),
    ('prominence="group" briefs="4" streamRows="2"', "briefs and streamRows both cap"),
    ('briefs="4"', "go with prominence"),
])
def test_an_include_that_cannot_draw_its_prominence_is_refused(attributes, message):
    from papyrus_content.projection.standard.blocks import includes_in

    settings = standard_settings_from_mapping({"site": {"name": "Example"}})
    found = includes_in(f'::include{{kind="listing" {attributes}}}\n')[0]
    with pytest.raises(ValueError, match=message):
        includes.check(found, settings, "page.md")


def test_prominence_with_groups_and_the_default_grid_is_accepted():
    from papyrus_content.projection.standard.blocks import includes_in

    settings = standard_settings_from_mapping({"site": {"name": "Example"}})
    for text in ('::include{kind="listing" prominence="listing" count="4" lead="1" feature="2" streamRows="2"}', '::include{kind="listing" sections="2" per="3" prominence="group" tag="div"}'):
        assert includes.check(includes_in(text + "\n")[0], settings, "page.md") == "listing"
