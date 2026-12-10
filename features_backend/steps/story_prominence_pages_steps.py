"""Story prominence on index pages: includes, section fronts, the home, the hook API, re-rendering and privacy (features_backend/site/story-prominence-pages.feature)."""

from __future__ import annotations

import json
import re
import sys
from datetime import timedelta
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.standard.config import standard_settings_from_mapping  # noqa: E402
from papyrus_content.projection.story_stars_task import run_story_stars_task  # noqa: E402
from procedures.newsroom.tests import story_prominence_support as sp  # noqa: E402
from procedures.newsroom.tests.standard_frontend_content_support import settings  # noqa: E402

TIER_CARD_HOOK = '''
def card(entry, page, tier=None):
    return ('<article class="hook-card" data-slug="' + entry.slug + '" data-hook-tier="' + str(tier) + '">'
            '<h2 class="markus-card-title"><a href="' + entry.url + '">' + entry.title + '</a></h2></article>')
'''
TIERLESS_CARD_HOOK = '''
def card(entry, page):
    return ('<article class="hook-card" data-slug="' + entry.slug + '">'
            '<h2 class="markus-card-title"><a href="' + entry.url + '">' + entry.title + '</a></h2></article>')
'''
PROMINENT_HOOK = '''
def main(page):
    if page.custom_id != "hooked":
        return None
    ranked = page.ranked([entry for entry in page.entries if entry.type == "article"])
    parts = []
    for place in page.prominent(ranked, block="listing"):
        parts.append('<li data-slug="%s" data-tier="%s" data-pattern="%s" data-row="%d" data-slot="%d" data-mirrored="%s"></li>' % (
            place.entry.slug, place.tier, place.pattern, place.row, place.slot, "yes" if place.mirrored else "no"))
    return '<main><ol>' + ''.join(parts) + '</ol></main>'
'''
BAD_BLOCK_HOOK = '''
def main(page):
    if page.custom_id != "hooked":
        return None
    page.prominent(list(page.entries), block="huge")
    return None
'''


def pairs(text: str) -> list[tuple[str, int]]:
    return [(slug, int(count)) for slug, count in re.findall(r'"([^"]+)"\s+(\d)', text)]


def names(text: str) -> list[str]:
    return re.findall(r'"([^"]+)"', text)


def started(context, site) -> None:
    context.site = site
    context.add_cleanup(site.cleanup)


def hooked_settings(**extra) -> dict:
    return {**sp.SETTINGS, "hooks": "hooks.py", "pages": [*sp.PAGES, sp.HOOK_PAGE], **extra}


@given("a prominence site of seven essays and five notes, the newest published on the day of the projection")
def the_site(context) -> None:
    started(context, sp.build())


@given("a prominence site of the same Stories with no section fronts")
def flat_site(context) -> None:
    started(context, sp.build(sp.FLAT_SETTINGS))


@given("a prominence site whose listings.prominence is")
def configured_site(context) -> None:
    started(context, sp.build(prominence=json.loads(context.text)))


@given("a prominence site whose card hook takes tier")
def tier_hook_site(context) -> None:
    started(context, sp.build(hooked_settings(), {"hooks.py": TIER_CARD_HOOK}))


@given("a prominence site whose card hook does not take tier")
def tierless_hook_site(context) -> None:
    started(context, sp.build(hooked_settings(), {"hooks.py": TIERLESS_CARD_HOOK}))


@given("a prominence site whose hook page asks page.prominent for its listing")
def prominent_hook_site(context) -> None:
    started(context, sp.build(hooked_settings(), {"hooks.py": PROMINENT_HOOK}))


@given("a prominence site whose hook page asks page.prominent for a block that does not exist")
def bad_hook_site(context) -> None:
    context.bad_hook = (hooked_settings(), {"hooks.py": BAD_BLOCK_HOOK})


@given("the prominence ratings {ratings}")
def ratings(context, ratings: str) -> None:
    for slug, count in pairs(ratings):
        sp.rate(context.site, slug, count)


@given("the prominence site is projected")
@when("the prominence site is projected")
def projected(context) -> None:
    sp.reproject(context.site)
    context.site.writer.operations.clear()
    context.before = dict(context.site.tree)


@when("the prominence site is projected on the same day again")
def projected_again(context) -> None:
    sp.reproject(context.site)


@when("the prominence site is projected {days:d} days later")
def projected_later(context, days: int) -> None:
    sp.set_day(context.site, sp.AS_OF + timedelta(days=days))
    sp.reproject(context.site)


@when('a prominence editor rates "{slug}" {count:d} stars and the story-stars task runs')
def rate_and_run(context, slug: str, count: int) -> None:
    sp.rate(context.site, slug, count)
    context.site.writer.operations.clear()
    context.result = run_story_stars_task(context.site.context, context.site.client, {"task": "story-stars", "itemId": sp.item_id(slug)})


@when('the story-stars task runs again for the prominence Story "{slug}"')
def run_again(context, slug: str) -> None:
    context.result = run_story_stars_task(context.site.context, context.site.client, {"task": "story-stars", "itemId": sp.item_id(slug)})


def main_of(context, key: str) -> str:
    return sp.main_of(context.site, key)


@given('the page "{key}" shows "{slug}" as {tier}')
@then('the page "{key}" shows "{slug}" as {tier}')
def shows_as(context, key: str, slug: str, tier: str) -> None:
    assert (tier, slug) in sp.tiers(main_of(context, key)), (key, sp.tiers(main_of(context, key)))


@then('the page "{key}" shows "{slug}" only as a minimum card')
def shows_as_minimum(context, key: str, slug: str) -> None:
    found = [tier for tier, name in sp.tiers(main_of(context, key)) if name == slug]
    assert found in ([], ["minimum"]) and slug in sp.slugs(main_of(context, key)), (key, found)


@then('every Story on the page "{key}" is a minimum card in prominence rows')
def every_story_minimum(context, key: str) -> None:
    main = main_of(context, key)
    placed = sp.tiers(main)
    assert placed and {tier for tier, _ in placed} == {"minimum"}, (key, placed)
    assert sorted(name for _, name in placed) == sorted(sp.slugs(main)), (key, placed)


@then('the page "{key}" shows no prominence rows')
def no_rows(context, key: str) -> None:
    text = context.site.text(key)
    assert "papyrus-row" not in text and "data-tier" not in text and 'data-papyrus="prominence"' not in text, key


@then('the page "{key}" shows prominence rows')
def has_rows(context, key: str) -> None:
    assert sp.fronts(main_of(context, key)), key


@then("no page of the site carries prominence rows, a tier or the layout rules")
def no_page_has_rows(context) -> None:
    for key, body in context.site.tree.items():
        text = body.decode("utf-8", "ignore")
        for word in ("papyrus-row", "papyrus-slot", "data-tier", "markus-card--", 'data-papyrus="prominence"'):
            assert word not in text, f"{key} carries {word}"


@then("the site publishes no prominence stylesheet")
def no_stylesheet(context) -> None:
    assert not [key for key in context.site.tree if "prominence" in key], [key for key in context.site.tree if "prominence" in key]


def front_of(context, key: str) -> dict:
    found = sp.fronts(main_of(context, key))
    assert len(found) == 1, (key, len(found))
    return found[0]


@then('the page "{key}" is a newspaper front with {main} in its main column and {first} first in its side column')
def front_columns(context, key: str, main: str, first: str) -> None:
    block = front_of(context, key)
    assert [slug for _tier, slug in block["main"]] == names(main), block["main"]
    assert [slug for _tier, slug in block["rail"][:len(names(first))]] == names(first), block["rail"]
    assert {tier for tier, _slug in block["main"]} <= {"lead", "feature"} and {tier for tier, _slug in block["rail"]} == {"minimum"}, block


@then('nothing is set below the main column of the page "{key}"')
def nothing_below(context, key: str) -> None:
    block = front_of(context, key)
    assert not block["grid"] and "papyrus-slot" not in block["after"], block["after"][:300]


@then('the side column of the page "{key}" holds every minimum Story of the block in the ranked order')
def rail_in_order(context, key: str) -> None:
    block = front_of(context, key)
    featured = {slug for _tier, slug in block["main"]}
    shown = [slug for slug in sp.slugs(main_of(context, key)) if slug not in featured]
    assert [slug for _tier, slug in block["rail"]] == shown, (block["rail"], shown)


@then('the side column of the page "{key}" holds {count:d} briefs')
def rail_count(context, key: str, count: int) -> None:
    block = front_of(context, key)
    assert len(block["rail"]) == count, block["rail"]


@then('every Story on the page "{key}" is a brief in a grid of briefs')
def grid_of_briefs(context, key: str) -> None:
    main = main_of(context, key)
    blocks = sp.fronts(main)
    assert blocks and all(not block["main"] and not block["rail"] and block["grid"] for block in blocks), blocks
    drawn = re.sub(r"<(style|script)[^>]*>.*?</\1>", "", main, flags=re.S)
    assert '<div class="papyrus-front-main">' not in drawn and drawn.count('class="markus-card markus-card--minimum markus-brief"') == len(sp.slugs(main)), key


@then('a minimum card on the page "{key}" is a brief with its picture, headline, date and blurb')
def brief_markup(context, key: str) -> None:
    rail = main_of(context, key).split('<div class="papyrus-front-rail">', 1)[1]
    brief = re.search(r'<article class="markus-card markus-card--minimum markus-brief" data-tier="minimum">.*?</article>', rail, re.S).group(0)
    assert '<span class="markus-brief-media"><img class="markus-card-image"' in brief, brief
    assert re.search(r'<h2 class="markus-card-title"><a href="[^"]+">[^<]+</a></h2>', brief) and "<time" in brief, brief
    assert re.search(r'<p class="markus-card-summary papyrus-brief-blurb">[^<]+</p>', brief), brief
    assert "markus-byline-authors" not in brief, "a brief names no author"


@then('the hook cards on the page "{key}" are drawn in the newspaper front, minimum ones in its side column')
def hook_cards_in_front(context, key: str) -> None:
    rail = main_of(context, key).split('<div class="papyrus-front-rail">', 1)[1]
    assert 'data-hook-tier="minimum"' in rail and 'data-hook-tier="lead"' not in rail and "markus-brief" not in rail, rail[:300]


@then('no Story is shown twice on the page "{key}"')
def nothing_twice(context, key: str) -> None:
    shown = sp.slugs(main_of(context, key))
    assert len(shown) == len(set(shown)), shown


@then('every Story of the "{section}" section is on exactly one of its listing pages')
def one_page_each(context, section: str) -> None:
    found = []
    keys = [f"{section}/index.html", *sorted(key for key in context.site.tree if re.fullmatch(rf"{section}/page/\d+/index\.html", key))]
    for key in keys:
        found.extend(sp.slugs(main_of(context, key)))
    expected = [slug for slug, _age in (sp.ESSAYS if section == "essays" else sp.NOTES)]
    assert sorted(found) == sorted(expected), found


@then('the page "{key}" is a plain grid')
def plain_grid(context, key: str) -> None:
    text = main_of(context, key)
    assert "papyrus-row" not in text and "data-tier" not in text and "markus-card-grid" in text, key


def groups_of(markup: str) -> dict[str, str]:
    return {name: chunk for name, chunk in re.findall(r'<section class="papyrus-group[^"]*" data-section="([^"]+)"(.*?)(?=<section class="papyrus-group|$)', markup, re.S)}


@then('the "{section}" group of the page "{key}" shows "{slug}" as {tier}')
def group_shows(context, section: str, key: str, slug: str, tier: str) -> None:
    group = groups_of(main_of(context, key))[section]
    assert (tier, slug) in sp.tiers(group), sp.tiers(group)


@then('the "{section}" group of the page "{key}" shows only Stories of its own section')
def group_own(context, section: str, key: str) -> None:
    group = groups_of(main_of(context, key))[section]
    assert all(sp.section_of(slug) == section for slug in sp.slugs(group)), sp.slugs(group)


@then('the page "{key}" carries the layout rules once')
def rules_once(context, key: str) -> None:
    assert context.site.text(key).count('<style data-papyrus="prominence">') == 1, key


@then('the hook card of "{slug}" on the page "{key}" was given tier {tier}')
def hook_tier(context, slug: str, key: str, tier: str) -> None:
    assert f'data-slug="{slug}" data-hook-tier="{tier}"' in context.site.text(key), key


@then('the hook cards on the page "{key}" are drawn in the newspaper front without a tier')
def tierless_cards(context, key: str) -> None:
    text = context.site.text(key)
    assert "data-hook-tier" not in text and 'class="hook-card"' in text and '<div class="papyrus-front-main"><div class="papyrus-slot" data-tier="lead"><article class="hook-card"' in text, key


@then('the site refuses the page.prominent block saying "{message}"')
def refused_block(context, message: str) -> None:
    settings_, files = context.bad_hook
    try:
        sp.build(settings_, files)
    except Exception as error:   # noqa: BLE001 - the first projection reports the hook's own ValueError
        assert message in str(error), str(error)
    else:
        raise AssertionError("the bad block was accepted")


def hook_placements(context) -> list[tuple[str, str, str]]:
    found = re.findall(r'<li data-slug="([^"]+)" data-tier="([^"]+)" data-pattern="([^"]+)"', context.site.text("hooked/index.html"))
    return [(pattern, tier, slug) for slug, tier, pattern in found]


@then("the hook page places the Stories exactly as the include of the same selection does")
def hook_matches_include(context) -> None:
    drawn = sp.tiers(main_of(context, "all/index.html"))
    placed = [(tier, slug) for _pattern, tier, slug in hook_placements(context)]
    featured = [card for card in placed if card[0] != "minimum"]
    briefs = [card for card in placed if card[0] == "minimum"]
    sent = sum(1 for card in drawn if card[0] == "minimum")
    assert drawn and featured + briefs[:sent] == drawn, (placed, drawn)  # the hook gets every brief; the include sends the block kind's briefs


@then('the hook page places "{slug}" as {tier} in a {pattern} row')
def hook_places(context, slug: str, tier: str, pattern: str) -> None:
    assert (pattern, tier, slug) in hook_placements(context), hook_placements(context)


@then("the hook page places every Story as a minimum card in the order the ranking gave")
def hook_all_minimum(context) -> None:
    found = hook_placements(context)
    assert found and {(pattern, tier) for pattern, tier, _slug in found} == {("stream", "minimum")}, found
    assert [slug for _pattern, _tier, slug in found] == sp.slugs(main_of(context, "all/index.html")), found


@then("an include with {attributes} is refused saying \"{message}\"")
def include_refused(context, attributes: str, message: str) -> None:
    try:
        sp.build(files={"plain.md": f'{sp.BAND}::include{{kind="listing" types="article" {attributes}}}\n'})
    except ValueError as error:
        assert message in str(error), str(error)
    else:
        raise AssertionError("the include was accepted")


@then('a listings.prominence of {raw} is refused saying "{message}"')
def settings_refused(context, raw: str, message: str) -> None:
    try:
        standard_settings_from_mapping(settings(listings={"prominence": json.loads(raw)}))
    except ValueError as error:
        assert message in str(error), str(error)
    else:
        raise AssertionError("the setting was accepted")


@then("the task records the rating and rewrote listing pages and no Story page")
def rewrote_listings(context) -> None:
    result = context.result
    assert result["recorded"] is True and result["published"] is True and result["pagesRewritten"] > 0, result
    story_pages = [key for key in result["rewritten"] if re.fullmatch(r"(essays|notes)/[en]\d\.(html|md)", key)]
    assert not story_pages, story_pages


@then('the task rewrote the pages {pages}')
def rewrote_named(context, pages: str) -> None:
    missing = [page for page in names(pages) if page not in context.result["rewritten"]]
    assert not missing, (missing, context.result["rewritten"])


@then('the task did not rewrite the pages {pages}')
def did_not_rewrite(context, pages: str) -> None:
    touched = [page for page in names(pages) if page in context.result["rewritten"]]
    assert not touched, touched


@then("the listing order of the home page is the same as before")
def same_order(context) -> None:
    assert sp.slugs(main_of(context, "index.html")) == context.order_before, sp.slugs(main_of(context, "index.html"))


@given("the order of the home page is remembered")
def remember_order(context) -> None:
    context.order_before = sp.slugs(main_of(context, "index.html"))


PUBLIC_WORDS = ("data-tier", "markus-card--", "papyrus-row", "papyrus-slot", "dwell", "tier", "starRating", "stars", "star rating")


@then("no data file, Markdown twin, llms.txt, feed or sitemap carries a tier, a star value or a dwell window")
def nothing_private_public(context) -> None:
    checked = 0
    for key, body in context.site.tree.items():
        if key.endswith((".html", ".css", ".js")):
            continue
        checked += 1
        text = body.decode("utf-8", "ignore").lower()
        for word in PUBLIC_WORDS:
            assert word.lower() not in text, f"{key} carries {word}"
    assert checked > 10 and any(key.endswith(".md") for key in context.site.tree) and "llms.txt" in context.site.tree and "feed.xml" in context.site.tree


@then("the pages name layouts only: every tier is lead, feature or minimum and no page prints a rating")
def layouts_only(context) -> None:
    seen = set()
    for key, body in context.site.tree.items():
        if not key.endswith(".html"):
            continue
        text = re.sub(r"<style.*?</style>", "", body.decode("utf-8", "ignore"), flags=re.S)
        seen.update(re.findall(r'data-tier="([^"]*)"', text))
        for word in ("data-stars", "starRating", "dwell", "stars"):
            assert word not in text, f"{key} mentions {word}"
    assert seen == {"lead", "feature", "minimum"}, seen
