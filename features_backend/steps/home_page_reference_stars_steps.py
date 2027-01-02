"""No Reference card prints a star rating (features_backend/site/home-page-reference-stars.feature)."""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

from behave import then

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from features_backend.steps.home_page_references_steps import STYLESHEET, one_grid, titles_of  # noqa: E402

STAR_ICON = 'data-icon="star"'


def card_of(context, select: str, path: str, title: str) -> str:
    cards = one_grid(context, path, select)["cards"]
    found = [card for card, name in zip(cards, titles_of(cards)) if name == title]
    assert len(found) == 1, (title, titles_of(cards))
    return found[0]


@then('the "{select}" grid on "{path}" shows "{title}" with no stars')
def shows_no_stars(context, select: str, path: str, title: str) -> None:
    card = card_of(context, select, path, title)
    assert "home-page-stars" not in card and "data-stars" not in card and STAR_ICON not in card and "stars" not in html.unescape(re.sub(r"<[^>]+>", " ", card)), card


@then('the "{select}" grid on "{path}" shows "{title}" with its confidence')
def shows_confidence(context, select: str, path: str, title: str) -> None:
    card = card_of(context, select, path, title)
    assert 'data-icon="gauge"' in card and "% confidence" in card, card


@then("the home-page stylesheet has no star rules")
def stylesheet_has_no_stars(context) -> None:
    assert not [line for line in STYLESHEET.read_text(encoding="utf-8").splitlines() if line.startswith(".home-page-star")]
