"""A block of Stories drawn as a newspaper front (features_backend/site/standard-newspaper-fronts.feature): the include settings, the layout rules and the script.

The pages themselves are read with the steps of story_prominence_pages_steps.py (the same prominence site)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from behave import given, then

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.standard.prominence_blocks import CSS_PATH, SCRIPT_PATH  # noqa: E402
from procedures.newsroom.tests import story_prominence_support as sp  # noqa: E402

CSS = CSS_PATH.read_text(encoding="utf-8")
SCRIPT = SCRIPT_PATH.read_text(encoding="utf-8")


def _rule(selector: str) -> str:
    found = re.findall(re.escape(selector) + r"\s*\{([^}]*)\}", CSS)
    assert found, selector
    return " ".join(found)


@given("a prominence site with the pages")
def site_with_pages(context) -> None:
    pages = [{"id": row["page"], "path": row["page"], "title": row["page"].title(), "source": f'{row["page"]}.md'} for row in context.table]
    files = {f'{row["page"]}.md': f'{sp.BAND}::include{{{row["include"]}}}\n' for row in context.table}
    site = sp.build({**sp.SETTINGS, "pages": [*sp.PAGES, *pages]}, files)
    context.site = site
    context.add_cleanup(site.cleanup)


@given("a prominence site whose Stories have pictures and blurbs")
def dressed_site(context) -> None:
    site = sp.build(dressed=True)
    context.site = site
    context.add_cleanup(site.cleanup)


@then("from a tablet up the side column of a front is as tall as the main column and adds no height of its own")
def rail_height(context) -> None:
    assert "align-items: stretch" in _rule(".papyrus-front-top")
    assert "grid-template-columns: minmax(0, 2fr) minmax(0, 1fr)" in _rule(".papyrus-front-top"), "the main column is two thirds wide"
    assert "contain: size" in _rule(".papyrus-front-rail")


@then("the side column wraps the briefs that do not fit into a column that is clipped, so none is cut")
def rail_wraps(context) -> None:
    rule = _rule(".papyrus-front-rail")
    assert "flex-wrap: wrap" in rule and "overflow: hidden" in rule, rule
    assert "width: 100%" in _rule(".papyrus-front-rail > .papyrus-slot")


@then("a brief's blurb shows three lines at most unless the page marks it whole")
def blurb_clamp(context) -> None:
    assert "line-clamp: 3" in _rule(".papyrus-brief-blurb")
    assert "line-clamp: none" in _rule(".papyrus-brief-blurb[data-whole]")


@then("the front's script marks a shown brief's blurb whole only while every shown brief still fits")
def script_fills(context) -> None:
    body = SCRIPT.split("function fillRail(rail)", 1)[1].split("function fillRails()", 1)[0]
    assert 'setAttribute("data-whole"' in body and 'removeAttribute("data-whole")' in body and "fits(rail, last)" in body, body
    assert 'var RAIL = ".papyrus-front-rail"' in SCRIPT and 'var BLURB = ".papyrus-brief-blurb"' in SCRIPT


@then("a feature in the main column sits on a panel")
def feature_panel(context) -> None:
    assert "background:" in _rule('.papyrus-front-main > .papyrus-slot[data-tier="feature"] > .markus-card')


@then("a brief's blurb sets no colour of its own")
def blurb_colour(context) -> None:
    assert "color" not in _rule(".papyrus-brief-blurb").replace("line-clamp", "")


@then("every font size in the front's layout rules is at least 14px")
def font_floor(context) -> None:
    assert not re.search(r"font-size:\s*[\d.]+px", CSS), "sizes are in rem"
    sizes = [float(value) * 16 for value in re.findall(r"font-size:\s*([\d.]+)rem", CSS)]
    assert sizes and min(sizes) >= 14, sizes


@then("a blurb is set at the size and line height of an article's own text in every tier, and a brief's headline is no smaller")
def blurb_is_body_text(context) -> None:
    body_size, body_line = "font-size: var(--papyrus-text-body-size", "line-height: var(--papyrus-text-body-line"
    article = (CSS_PATH.parent / "papyrus-publication.css").read_text(encoding="utf-8")
    assert body_size in article.split("body.markus-body {")[1].split("}")[0], "an article's text inherits the shared size from the page"
    for selector in ('.papyrus-slot[data-tier="lead"] .markus-card-summary', '.papyrus-slot[data-tier="feature"] .markus-card-summary', ".papyrus-brief-blurb"):
        assert body_size in _rule(selector) and body_line in _rule(selector), _rule(selector)
    assert body_size in _rule(".markus-brief .markus-card-title")


@then("no page of the site carries the front's script")
def no_script(context) -> None:
    for key, body in context.site.tree.items():
        text = body.decode("utf-8", "ignore")
        assert "papyrus-front-rail" not in text and '<script data-papyrus="prominence">' not in text, key
