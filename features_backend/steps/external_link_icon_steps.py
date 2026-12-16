from __future__ import annotations

import re
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.markus_renderer.external_links import site_hosts, own_hosts  # noqa: E402
from papyrus_content.projection.projector import MarkusSiteProjector, read_static_files, settings_from_mapping  # noqa: E402
from papyrus_content.projection.standard import home_page_components as cards  # noqa: E402
from papyrus_content.projection.standard.projector import LINKS_CSS_PATH, StandardMarkusProjector  # noqa: E402

ICON = 'data-icon="external-link"'


class FragmentSite(MarkusSiteProjector):
    """The projector as it draws one article's HTML for a site at an address."""

    def __init__(self, origin: str, language: str = "en") -> None:
        super().__init__(settings_from_mapping({}), read_static_files(None, None))
        self.origin, self.language = origin, language

    def _own_hosts(self):
        return own_hosts(self.origin)

    def _link_words(self):
        from papyrus_content.markus_renderer.external_links import LinkWords

        return LinkWords(language=self.language)


@given('a Papyrus site at "{origin}"')
def site_at(context, origin: str) -> None:
    context.origin, context.language = origin, "en"


@given('a Papyrus site whose address is "{origin}" and whose language is "{language}"')
def site_in(context, origin: str, language: str) -> None:
    context.origin, context.language = origin, language


@when('the site renders an article with the text "{text}"')
def renders(context, text: str) -> None:
    body = text.replace("\\n", "\n")
    front = "title: T\ncitations:\n  fuente:\n    type: webpage\n    title: La fuente\n    URL: https://otro.example/fuente\n"
    context.page = FragmentSite(context.origin, context.language)._fragment(f"---\n{front}---\n{body}\n", 1)


def link(page: str, words: str) -> str:
    for anchor in re.finditer(r"<a\b[^>]*>.*?</a>", page, re.S):
        if words in re.sub(r"<svg.*?</svg>|<[^>]+>", "", anchor.group(0), flags=re.S):   # the words as a reader sees them, whatever tags split them
            return anchor.group(0)
    raise AssertionError(f"no link reads {words!r}: {page}")


@then('the link "{words}" ends with the external-link icon')
def ends_with_icon(context, words: str) -> None:
    anchor = link(context.page, words)
    assert re.search(rf"{re.escape(words[:-1])}<span class=\"papyrus-external-tail\">{re.escape(words[-1])}<svg[^>]*{ICON}", anchor), anchor


@then("the icon is hidden from screen readers")
def hidden(context) -> None:
    assert 'aria-hidden="true"' in context.page and 'focusable="false"' in context.page


@then('the link "{words}" has no icon')
def no_icon(context, words: str) -> None:
    assert ICON not in link(context.page, words), link(context.page, words)


@then("the page has no external-link icon")
def page_has_none(context) -> None:
    assert ICON not in context.page, context.page


def reference(title: str, url: str, **extra) -> dict:
    return {"key": "r1", "title": title, "url": url, "host": "arxiv.org", "status": "accepted", **extra}


@given('a Reference card for "{title}" going to "{url}"')
def card_for(context, title: str, url: str) -> None:
    context.card = cards.tile(reference(title, url))


@given('a Reference card with its own page at "{path}" titled "{title}" going to "{url}"')
def card_with_page(context, path: str, title: str, url: str) -> None:
    context.card = cards.front_card(reference(title, url, **{cards.PAGE_PATH: path}), "lead")


@given('a Reference card on that site titled "{title}" going to "{url}"')
def card_for_site(context, title: str, url: str) -> None:
    with site_hosts(own_hosts(context.origin)):
        context.card = cards.tile(reference(title, url))


@then('the card headline "{title}" ends with the external-link icon')
def headline_icon(context, title: str) -> None:
    assert re.search(rf'<h3 class="home-page-title"><a [^>]*>{re.escape(title[:-1])}<span class="papyrus-external-tail">{re.escape(title[-1])}<svg[^>]*{ICON}', context.card), context.card


@then('the card headline "{title}" has no icon')
def headline_plain(context, title: str) -> None:
    assert re.search(rf'<h3 class="home-page-title"><a [^>]*>{re.escape(title)}</a></h3>', context.card), context.card


@then('the card\'s "Read the original" link ends with the icon and says it opens in a new tab')
def read_original(context) -> None:
    anchor = re.search(r'<p class="home-page-original">(.*?)</p>', context.card, re.S).group(1)
    assert 'target="_blank"' in anchor and ICON in anchor and "(opens in a new tab)" in anchor, anchor


@then('the page\'s References heading is "{words}"')
def references_heading(context, words: str) -> None:
    assert f'<h2 id="references">{words}</h2>' in context.page, context.page


@then('the page\'s bibliography link says "{words}"')
def note_words(context, words: str) -> None:
    assert re.search(rf'<span class="papyrus-external-note"> {re.escape(words)}</span>', context.page), context.page


@then('the standard front end publishes "{path}" and links it before the site\'s stylesheets')
def stylesheet(context, path: str) -> None:
    assert LINKS_CSS_PATH == path
    text = (REPO_ROOT / "src/papyrus_content/projection/standard/assets/papyrus-links.css").read_text(encoding="utf-8")
    assert ".citation {" in text and ".papyrus-external-icon" in text and ".papyrus-external-note" in text


@then('the last character of the link "{words}" and its icon are one unbreakable group')
def tail_group(context, words: str) -> None:
    anchor = link(context.page, words)
    assert re.search(rf'<span class="papyrus-external-tail">{re.escape(words[-1])}<svg[^>]*{ICON}', anchor), anchor


@then("the stylesheet keeps that group on one line")
def tail_style(context) -> None:
    text = (REPO_ROOT / "src/papyrus_content/projection/standard/assets/papyrus-links.css").read_text(encoding="utf-8")
    assert re.search(r"\.papyrus-external-tail \{ white-space: nowrap; \}", text)
