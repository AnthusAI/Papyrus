"""The standard front layout: ``::include{kind="top"}``, ``layout="front"`` and the card_picture and card_kicker hooks (features_backend/site/standard-front-layout.feature)."""

from __future__ import annotations

import re
import sys
from datetime import timedelta
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.standard import blocks, includes  # noqa: E402
from papyrus_content.projection.standard.config import standard_settings_from_mapping  # noqa: E402
from procedures.newsroom.tests import story_prominence_support as sp  # noqa: E402

BEATS = {"e2": "river", "e4": "river", "n3": "harbour"}
BLOCK_HOOK = '''
def block(name, attributes, page):
    return '<p class="site-about">About us</p>' if name == "about" else ""
'''
PICTURE_HOOKS = BLOCK_HOOK + '''
def card_picture(entry, page):
    return f'<svg data-drawing="{entry.slug}"></svg>'


def card_kicker(entry, page):
    return "Desk & " + entry.topic
'''
CARD_HOOK = BLOCK_HOOK + '''
def card(entry, page, tier=None, variant=None):
    return '<article class="site-card">' + entry.slug + "</article>" if entry.slug == "e1" else None
'''


def _build(context, hooks: str, pictures) -> None:
    pages, files = context.layout_pages
    original = sp.stories

    def stories(extra=(), dressed=False):
        rows = []
        for slug, _age in (*sp.ESSAYS, *sp.NOTES):
            age = dict((*sp.ESSAYS, *sp.NOTES))[slug]
            fields = {"summary": f"One sentence about {slug}."}
            if slug in pictures:
                fields["image"] = f"/media/{slug}.png"
            if slug in BEATS:
                fields["beat"] = BEATS[slug]
            rows.append(sp.item(slug, section=sp.section_of(slug), date=(sp.AS_OF - timedelta(days=age)).isoformat(), **fields))
        return rows

    sp.stories = stories
    try:
        site = sp.build({**sp.SETTINGS, "pages": [*sp.PAGES, *pages], "hooks": "hooks.py"}, {**files, "hooks.py": hooks})
    finally:
        sp.stories = original
    context.site = site
    context.add_cleanup(site.cleanup)


ALL_SLUGS = {slug for slug, _age in (*sp.ESSAYS, *sp.NOTES)}


@given("a front layout site whose Stories have pictures, with the pages")
def with_pages(context) -> None:
    pages = [{"id": row["page"], "path": row["page"], "title": row["page"].title(), "source": f'{row["page"]}.md'} for row in context.table]
    files = {f'{row["page"]}.md': f'{sp.BAND}::include{{{row["include"]}}}\n' for row in context.table}
    context.layout_pages = (pages, files)
    _build(context, BLOCK_HOOK, ALL_SLUGS)


@given('a front layout site with card_picture and card_kicker hooks whose Story "{slug}" alone has a stored cover')
def with_picture_hooks(context, slug: str) -> None:
    _build(context, PICTURE_HOOKS, {slug})


@given('a front layout site whose card hook draws only "e1" and returns nothing for the rest')
def with_partial_card_hook(context) -> None:
    _build(context, CARD_HOOK, ALL_SLUGS)


@given("the front layout ratings {ratings}")
def rated(context, ratings: str) -> None:
    for slug, stars in re.findall(r'"([^"]+)" (\d)', ratings):
        sp.rate(context.site, slug, int(stars))


@given("it is {days:d} days later")
def later(context, days: int) -> None:
    sp.set_day(context.site, sp.AS_OF + timedelta(days=days))


@when("the front layout site is projected")
def projected(context) -> None:
    sp.reproject(context.site)


def _main(context, key: str) -> str:
    return re.sub(r"<(style|script)\b.*?</\1>", "", sp.main_of(context.site, key), flags=re.S)


PARTS = {'<header class="papyrus-group-head">': "head", '<div class="papyrus-top-lead">': "lead", '<div class="papyrus-top-side">': "side", '<section class="papyrus-top-posts"': "posts"}


@then('the top of "{key}" has the parts "{parts}" in that order')
def top_parts(context, key: str, parts: str) -> None:
    top = _main(context, key).split('papyrus-top" data-shape=', 1)[1]
    found = sorted((top.index(marker), name) for marker, name in PARTS.items() if marker in top)
    assert [name for _at, name in found] == [part.strip() for part in parts.split(",")], found


@then('the top of "{key}" has the shape "{shape}"')
def top_shape(context, key: str, shape: str) -> None:
    assert f'papyrus-top" data-shape="{shape}"' in _main(context, key)


@then('"{key}" has no top at all')
def no_top(context, key: str) -> None:
    assert "papyrus-top" not in _main(context, key) and "papyrus-layout" not in _main(context, key)


def _lead(context, key: str) -> str:
    return re.search(r'<div class="papyrus-top-lead">(<article.*?</article>)</div>', _main(context, key), re.S).group(1)


@then('the lead of "{key}" is "{slug}" with an eager picture, the label "{label}", a date and a blurb')
def lead_is(context, key: str, slug: str, label: str) -> None:
    lead = _lead(context, key)
    assert f"One sentence about {slug}." in lead, lead
    assert 'loading="eager" fetchpriority="high"' in lead and f'<p class="papyrus-card-kicker">{label}</p>' in lead and "<time" in lead, lead
    assert "markus-byline-authors" not in lead, lead


@then('the lead of "{key}" has a picture')
def lead_has_picture(context, key: str) -> None:
    assert '<img class="markus-card-image"' in _lead(context, key)


HREF = re.compile(r'<h\d class="markus-card-title"><a href="([^"]+)">')


@then('the posts panel of "{key}" lists {count:d} Stories, newest first, and not "{slug}"')
def posts_panel(context, key: str, count: int, slug: str) -> None:
    panel = _main(context, key).split('<section class="papyrus-top-posts"', 1)[1]
    found = [sp.slug_of(href) for href in HREF.findall(panel)]
    ages = dict((*sp.ESSAYS, *sp.NOTES))
    assert len(found) == count and slug not in found, found
    assert [ages[name] for name in found] == sorted(ages[name] for name in found), found
    assert f'data-count="{count}"' in panel and "markus-card-summary" not in panel


@then('the page "{key}" carries the front layout rules once, after the prominence rules')
def rules_once(context, key: str) -> None:
    text = context.site.text(key)
    assert text.count('<style data-papyrus="front-layout">') == 1 and text.count('<style data-papyrus="prominence">') == 1
    assert text.index('data-papyrus="prominence"') < text.index('data-papyrus="front-layout"')


def _sections(context, key: str) -> list[str]:
    return re.findall(r'<section id="section-[^"]*" class="papyrus-layout papyrus-group.*?</section>', _main(context, key), re.S)


@then('the sections of "{key}" are grids of briefs with pictures')
def grids_of_briefs(context, key: str) -> None:
    sections = _sections(context, key)
    assert len(sections) == 2, len(sections)
    for section in sections:
        assert '<div class="papyrus-front-grid">' in section and "papyrus-front-main" not in section
        cards = re.findall(r"<article\b.*?</article>", section, re.S)
        assert cards and all("markus-brief-media" in card for card in cards), section[:400]


@then('the sections of "{key}" are "{names}"')
def section_names(context, key: str, names: str) -> None:
    found = [re.search(r'data-label="([^"]*)"', section).group(1) for section in _sections(context, key)]
    assert found == [name.strip() for name in names.split(",")], found


@then('each section of "{key}" links its name and "More" to its own page')
def section_links(context, key: str) -> None:
    for section in _sections(context, key):
        name, label = re.search(r'data-section="([^"]*)" data-label="([^"]*)"', section).groups()
        assert f'<h2 class="papyrus-group-title"><a href="/{name}/">{label}</a></h2>' in section, section[:300]
        assert re.search(rf'<p class="papyrus-group-onward"><a href="/{name}/">More {label} <svg', section), section[-400:]


@then('the page "{key}" draws "{lead}" as a lead and "{feature}" as a feature')
def tiers(context, key: str, lead: str, feature: str) -> None:
    main = _main(context, key)
    for tier, slug in (("lead", lead), ("feature", feature)):
        found = re.findall(rf'<div class="papyrus-slot" data-tier="{tier}">(<article.*?</article>)', main, re.S)
        assert [sp.slug_of(HREF.search(card).group(1)) for card in found] == [slug], (tier, found)


@then('the lead of "{key}" shows the site\'s drawing of "{slug}", hidden from assistive technology, under the site\'s label')
def lead_drawing(context, key: str, slug: str) -> None:
    lead = _lead(context, key)
    assert f'<span class="markus-card-image papyrus-card-drawing" aria-hidden="true"><svg data-drawing="{slug}"></svg></span>' in lead, lead
    assert '<p class="papyrus-card-kicker">Desk &amp; essays</p>' in lead, lead


@then('"{slug}" shows its stored cover and no drawing')
def stored_cover_wins(context, slug: str) -> None:
    main = _main(context, "groups/index.html")
    assert f'src="/media/{slug}.png"' in main and f'data-drawing="{slug}"' not in main and 'data-drawing="e3"' in main


@then('on "{key}" "{slug}" is the site\'s own card and every other Story is a standard card')
def partial_hook(context, key: str, slug: str) -> None:
    main = _main(context, key)
    assert main.count(f'<article class="site-card">{slug}</article>') == 1 and main.count('<article class="markus-card') == main.count('<div class="papyrus-slot"') - 1


@then('the twin of the top at "{key}" lists {count:d} Stories with "{slug}" first and the side column\'s words after it')
def twin(context, key: str, count: int, slug: str) -> None:
    lines = [line for line in context.site.text(key).splitlines() if line.startswith("- [")]
    assert len(lines) == count and slug in lines[0], lines
    text = context.site.text(key)
    assert text.index(lines[0]) < text.index("About us") < text.index(lines[1]), text


@then('a front layout include with {attributes} is refused saying "{message}"')
def refused(context, attributes: str, message: str) -> None:
    found = blocks.includes_in(f"::include{{{attributes}}}\n")
    settings = standard_settings_from_mapping(sp.SETTINGS)
    try:
        includes.check(found[0], settings, "front.md")
    except ValueError as error:
        assert message in str(error), str(error)
    else:
        raise AssertionError(f"{attributes} was accepted")


@then('the pages "{first}" and "{second}" carry no front layout rules or markup')
def unchanged(context, first: str, second: str) -> None:
    for key in (first, second):
        text = context.site.text(key)
        assert "front-layout" not in text and "papyrus-layout" not in text, key
