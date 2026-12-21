"""Prominence tier cards drawn by the standard front end with no site hook (features_backend/site/standard-tier-cards.feature)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from behave import given, then

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.standard.prominence_blocks import CSS_PATH  # noqa: E402
from procedures.newsroom.tests import story_prominence_support as sp  # noqa: E402

CSS = CSS_PATH.read_text(encoding="utf-8")


def _pages(context) -> tuple[list, dict]:
    pages = [{"id": row["page"], "path": row["page"], "title": row["page"].title(), "source": f'{row["page"]}.md'} for row in context.table]
    files = {f'{row["page"]}.md': f'{sp.BAND}::include{{{row["include"]}}}\n' for row in context.table}
    return pages, files


def _start(context, dressed: bool) -> None:
    pages, files = context.tier_pages
    site = sp.build({**sp.SETTINGS, "pages": [*sp.PAGES, *pages]}, files, dressed=dressed)
    context.site = site
    context.add_cleanup(site.cleanup)


@given("a dressed prominence site with the pages")
def dressed_with_pages(context) -> None:
    context.tier_pages = _pages(context)
    _start(context, dressed=True)


@given("a prominence site whose Stories have no pictures, with the same pages")
def bare_with_pages(context) -> None:
    _start(context, dressed=False)


def _main(context, key: str) -> str:
    return re.sub(r"<(style|script)\b.*?</\1>", "", sp.main_of(context.site, key), flags=re.S)  # the layout rules name the classes; the markup is what is read


def _articles(markup: str) -> list[str]:
    return re.findall(r"<article\b.*?</article>", markup, re.S)


@then('the page "{key}" draws a lead card with an eager picture, a feature card and minimum briefs')
def lead_feature_minimum(context, key: str) -> None:
    articles = _articles(_main(context, key))
    lead = [a for a in articles if 'markus-card--lead" data-tier="lead"' in a]
    feature = [a for a in articles if 'markus-card--feature" data-tier="feature"' in a]
    minimum = [a for a in articles if 'markus-card--minimum markus-brief" data-tier="minimum"' in a]
    assert lead and feature and minimum, (len(lead), len(feature), len(minimum))
    assert 'loading="eager" fetchpriority="high"' in lead[0], lead[0]
    assert all('loading="lazy"' in a for a in feature), feature[0]
    assert '<span class="markus-brief-media"><img' in minimum[0] and "papyrus-brief-blurb" in minimum[0], minimum[0]
    assert "hook-card" not in _main(context, key)


@then('the page "{key}" draws one lead card with an eager picture')
def one_lead(context, key: str) -> None:
    articles = _articles(_main(context, key))
    assert len(articles) == 1 and 'markus-card--lead" data-tier="lead"' in articles[0], articles
    assert 'loading="eager" fetchpriority="high"' in articles[0]
    assert context.site.text(key).count('<style data-papyrus="prominence">') == 1


@then("the page \"{key}\" draws a cover for the lead, a featured card for a feature and lines for the rest")
def post_shapes(context, key: str) -> None:
    main = _main(context, key)
    assert re.search(r'<div class="papyrus-slot" data-tier="lead"><article class="markus-card markus-card--cover" data-tier="lead">', main), main[:600]
    assert re.search(r'<div class="papyrus-slot" data-tier="feature"><article class="markus-card markus-card--featured" data-tier="feature">', main)
    assert re.search(r'<div class="papyrus-slot" data-tier="minimum"><article class="markus-card markus-card--line" data-tier="minimum">', main)


@then('the page "{key}" draws {count:d} covers with no blurb')
def covers(context, key: str, count: int) -> None:
    articles = _articles(_main(context, key))
    assert len(articles) == count and all('markus-card--cover"' in a and "markus-card-summary" not in a for a in articles), articles
    assert all('<span class="markus-brief-media"><img' in a for a in articles)


@then('the page "{key}" draws {count:d} lines with a headline and a date and no picture')
def lines(context, key: str, count: int) -> None:
    articles = _articles(_main(context, key))
    assert len(articles) == count and all("markus-card--line" in a and "<time" in a and "<img" not in a for a in articles), articles


@then('the page "{key}" draws a lead, a feature and briefs, none with a picture box')
def no_picture_box(context, key: str) -> None:
    main = _main(context, key)
    articles = _articles(main)
    assert any('data-tier="lead"' in a for a in articles) and any('data-tier="feature"' in a for a in articles) and any("markus-brief" in a for a in articles), main[:500]
    assert "markus-card-image" not in main and "markus-brief-media" not in main, "an empty picture box was drawn"


@then("a feature with no picture is not drawn in two columns by the layout rules")
def feature_columns_need_a_picture(context) -> None:
    panel = re.search(r'\.papyrus-front-main > \.papyrus-slot\[data-tier="feature"\] > \.markus-card \{([^}]*)\}', CSS).group(1)
    assert "grid-template-columns" not in panel and "background:" in panel, panel
    two = re.search(r'\.papyrus-front-main > \.papyrus-slot\[data-tier="feature"\] > \.markus-card:has\(\.markus-card-image\) \{([^}]*)\}', CSS).group(1)
    assert "grid-template-columns: repeat(2" in two, two


@then('the page "{key}" has no built-in card')
def no_built_in(context, key: str) -> None:
    main = _main(context, key)
    assert "hook-card" in main and not re.search(r'<article class="markus-card[ "]', main), main[:400]


@then('no public page of the site prints a star value, a rating or "accepted automatically"')
def no_stars(context) -> None:
    checked = 0
    for key, body in context.site.tree.items():
        if not key.endswith(".html"):
            continue
        text = re.sub(r"<(style|script)\b.*?</\1>", "", body.decode("utf-8", "ignore"), flags=re.S)
        checked += 1
        for pattern in (r"data-stars", r"starRating", r"\bstars?\b", r"\brating\b", r"accepted automatically", "\u2605", "\u2606"):
            assert not re.search(pattern, text, re.I), f"{key} matches {pattern}"
    assert checked > 5
