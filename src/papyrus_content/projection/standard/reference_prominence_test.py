from __future__ import annotations

from datetime import date, timedelta

import pytest

from papyrus_content.projection.standard import home_page_blocks, home_page_components
from papyrus_content.projection.standard import reference_prominence as rp
from papyrus_content.projection.standard.page_ledger import PageLedger
from papyrus_content.projection.standard.prominence_config import ProminenceSettings, prominence_settings_from_mapping

AS_OF = date(2026, 12, 10)
SETTINGS = ProminenceSettings()


def ref(key: str, days: int, stars=None, status: str = "accepted", **extra) -> dict:
    when = (AS_OF - timedelta(days=days)).isoformat() + "T12:00:00.000Z"
    return {"key": key, "status": status, "title": key.upper(), "url": f"https://example.org/{key}", "acceptedAt": when if status == "accepted" else None,
            "arrivedAt": when, "stars": stars, "summary": f"About {key}.", **extra}


def test_five_star_in_window_leads_and_four_star_features() -> None:
    records = [ref("a", 0), ref("b", 2, 4), ref("c", 3, 5), ref("d", 1, 4)]
    fill = rp.fill_references(records, SETTINGS, "listing", AS_OF)
    assert [record["key"] for record in fill.lead] == ["c"]
    assert [record["key"] for record in fill.feature] == ["d", "b"]   # newest accepted first
    assert [record["key"] for record in fill.minimum] == ["a"]


def test_window_counts_from_accepted_at_not_source_date() -> None:
    old_source = ref("a", 0, 5, sourceDate="2020-01-01")
    late = ref("b", 22, 5, sourceDate=AS_OF.isoformat())
    fill = rp.fill_references([old_source, late], SETTINGS, "listing", AS_OF)
    assert [record["key"] for record in fill.lead] == ["a"]
    assert fill.feature == ()


@pytest.mark.parametrize("days,stars,tier", [(21, 5, "lead"), (22, 5, "minimum"), (7, 4, "feature"), (8, 4, "minimum"), (0, 3, "minimum"), (0, None, "minimum")])
def test_window_edges(days: int, stars, tier: str) -> None:
    assert rp.tier_in_window(ref("a", days, stars), SETTINGS, AS_OF) == tier


def test_pending_reference_is_never_featured_and_missing_date_is_never_in_a_window() -> None:
    assert rp.reference_stars(ref("a", 0, 5, status="recommended")) is None
    assert rp.tier_in_window({"key": "x", "status": "accepted", "stars": 5}, SETTINGS, AS_OF) == "minimum"


def test_four_star_never_leads_and_leftover_five_star_features() -> None:
    fill = rp.fill_references([ref("a", 0, 5), ref("b", 1, 5), ref("c", 0, 4)], SETTINGS, "group", AS_OF)
    assert [record["key"] for record in fill.lead] == ["a"]
    assert [record["key"] for record in fill.feature] == ["b"]
    assert [record["key"] for record in fill.minimum] == ["c"]


def test_position_mode_unrated_and_no_day_feature_nothing() -> None:
    records = [ref("a", 0, 5)]
    assert rp.fill_references(records, prominence_settings_from_mapping({"mode": "position"}), "listing", AS_OF).plain
    assert rp.fill_references([ref("a", 0)], SETTINGS, "listing", AS_OF).plain
    assert rp.fill_references(records, SETTINGS, "listing", None).plain


def test_place_caps_briefs_only_when_something_is_featured() -> None:
    records = [ref("a", 0, 5), *[ref(f"m{number}", number) for number in range(1, 6)]]
    placed = rp.place_references(records, "listing", SETTINGS, AS_OF, briefs=2)
    assert [record["key"] for record in placed.entries] == ["a", "m1", "m2"]
    plain = rp.place_references([ref(f"m{number}", number, 3) for number in range(5)], "listing", SETTINGS, AS_OF, briefs=2)
    assert plain.plain and len(plain.entries) == 5


def test_window_pool_names_keys_and_tiers_only() -> None:
    pool = rp.window_pool([ref("a", 0, 5), ref("b", 1, 4), ref("c", 1, 3), ref("d", 30, 5)], SETTINGS, AS_OF)
    assert pool == [["a", "lead"], ["b", "feature"]]
    assert rp.window_pool([ref("a", 0, 5)], prominence_settings_from_mapping({"mode": "position"}), AS_OF) == []


def test_front_card_sizes_and_privacy() -> None:
    lead = home_page_components.front_card(ref("a", 0, 5), "lead")
    assert lead.startswith('<article class="home-page-tile home-page-tile--lead" data-tier="lead" data-status="accepted"')
    assert '<p class="home-page-summary">About a.</p>' in lead and 'data-key="a"' in lead
    brief = home_page_components.front_card(ref("b", 0, 3), "minimum")
    assert brief.startswith('<article class="home-page-brief" data-status="accepted" data-tier="minimum" data-key="b">')
    assert 'class="home-page-summary papyrus-brief-blurb"' in brief
    for card in (lead, brief):
        assert "dwell" not in card and "window" not in card
    with pytest.raises(ValueError):
        home_page_components.front_card(ref("a", 0), "huge")


def test_include_checks_prominence_attributes() -> None:
    home_page_blocks.check({"kind": "references", "select": "recent", "prominence": "group", "feature": "1"}, "page.md")
    with pytest.raises(ValueError, match="prominence must be one of"):
        home_page_blocks.check({"kind": "references", "select": "recent", "prominence": "huge"}, "page.md")
    with pytest.raises(ValueError, match="cannot be paged"):
        home_page_blocks.check({"kind": "references", "select": "recent", "prominence": "group", "paged": "true"}, "page.md")
    with pytest.raises(ValueError, match="goes with prominence"):
        home_page_blocks.check({"kind": "references", "select": "recent", "lead": "1"}, "page.md")


def test_include_draws_front_only_on_a_rated_site() -> None:
    from papyrus_content.home_page.settings import home_page_settings_from_mapping

    settings = home_page_settings_from_mapping({"references": {"corpus": "c"}})
    attributes = {"kind": "references", "select": "recent", "count": "4", "prominence": "listing"}
    rated = {"references": [ref("a", 0, 5), ref("b", 1), ref("c", 2)]}
    html = home_page_blocks.render(attributes, rated, PageLedger(), settings, as_of=AS_OF, prominence=SETTINGS)
    assert 'data-card="front"' in html and '<div class="papyrus-slot" data-tier="lead">' in html and '<style data-papyrus="prominence">' in html
    unrated = {"references": [ref("a", 0), ref("b", 1)]}
    plain = home_page_blocks.render(attributes, unrated, PageLedger(), settings, as_of=AS_OF, prominence=SETTINGS)
    assert "papyrus-front" not in plain and 'data-card="tile"' in plain
