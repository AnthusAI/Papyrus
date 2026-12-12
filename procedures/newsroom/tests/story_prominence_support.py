"""A two-section site for the prominence scenarios (PPY-3c4b68 tasks 5 to 9): content, settings, rating, and readers of the pages' newspaper fronts."""

from __future__ import annotations

import re
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

from papyrus_content.projection.engine import project_all
from papyrus_content.projection.story_stars import MemoryStarStore
from procedures.newsroom.tests.standard_frontend_content_support import item, settings, write_items
from procedures.newsroom.tests.standard_frontend_support import ProjectedSite

BAND = '::band{size="bare"}\n'
#: The day the site is projected. Story dates below are written as days old, counted back from it.
AS_OF = date(2026, 2, 8)
ESSAYS = [(f"e{number}", number - 1) for number in range(1, 8)]    # e1 is today, e7 is six days old
NOTES = [(f"n{number}", number - 1) for number in range(1, 6)]     # n1 is today, n5 is four days old
PAGES = [
    {"id": "groups", "path": "groups", "title": "Groups", "source": "groups.md"},
    {"id": "plain", "path": "plain", "title": "Plain", "source": "plain.md"},
    {"id": "off", "path": "off", "title": "Off", "source": "off.md"},
    {"id": "latest", "path": "latest", "title": "Latest", "source": "latest.md"},
    {"id": "all", "path": "all", "title": "All", "source": "all.md"},
]
HOOK_PAGE = {"id": "hooked", "path": "hooked", "title": "Hooked", "source": "hooked.md"}
FILES = {
    "groups.md": f'{BAND}::include{{kind="listing" sections="2" per="3" prominence="group" heading="true"}}\n',
    "plain.md": f'{BAND}::include{{kind="listing" types="article" count="6"}}\n',
    "off.md": f'{BAND}::include{{kind="listing" types="article" count="6" prominence="none"}}\n',
    "latest.md": f'{BAND}::include{{kind="listing" types="article" count="6" prominence="listing"}}\n',
    "all.md": f'{BAND}::include{{kind="listing" types="article" count="12" prominence="listing"}}\n',
    "hooked.md": BAND,
}
SETTINGS = settings(
    urls={"sections": {
        "essays": {"base": "essays", "label": "Essays", "description": "Long reads.", "index": {"lead": True, "latest": 4}},
        "notes": {"base": "notes", "label": "Notes"},
    }},
    collections=[{"id": "everything", "base": "everything", "label": "Everything", "select": {"sections": ["essays", "notes"]}}],
    listings={"pageSize": 3, "featuredCount": 1, "homeCount": 6},
    homePage={"layout": "sections", "perSection": 4},
    pages=PAGES,
)
FLAT_SETTINGS = settings(
    urls={"sections": {"essays": {"base": "essays", "label": "Essays"}, "notes": {"base": "notes", "label": "Notes"}}},
    listings={"pageSize": 3, "featuredCount": 1, "homeCount": 6},
    pages=PAGES,
)


def stories(extra=(), dressed: bool = False):
    """The Stories; ``dressed`` gives each a picture and a blurb."""
    found = []

    def dress(slug: str) -> dict:
        return {"image": f"/media/{slug}.png", "summary": f"One sentence about {slug}."} if dressed else {}

    for slug, age in ESSAYS:
        found.append(item(slug, section="essays", date=(AS_OF - timedelta(days=age)).isoformat(), tags=["river"] if slug in ("e2", "e3", "e5") else [], **dress(slug)))
    for slug, age in NOTES:
        found.append(item(slug, section="notes", date=(AS_OF - timedelta(days=age)).isoformat(), **dress(slug)))
    for slug, section, age in extra:
        found.append(item(slug, section=section, date=(AS_OF - timedelta(days=age)).isoformat()))
    return found


def section_of(slug: str) -> str:
    return "notes" if slug.startswith("n") else "essays"


def build(settings_: dict | None = None, files: dict | None = None, *, extra=(), prominence: dict | None = None, dressed: bool = False) -> ProjectedSite:
    """The site published into a fake CMS with a rating store and the clock set to ``AS_OF``. Its first projection (before the store and the clock) is not the one the scenarios read:
    rate the Stories, then :func:`reproject`."""
    chosen = dict(settings_ or SETTINGS)
    if prominence is not None:
        chosen["listings"] = {**chosen.get("listings", {}), "prominence": prominence}
    scratch = Path(tempfile.mkdtemp(prefix="std-prominence-"))
    try:
        site = ProjectedSite(settings=chosen, content=write_items(scratch / "content", stories(extra, dressed)), extra_files={**FILES, **(files or {})}, clock=lambda: AS_OF)
    except BaseException:
        shutil.rmtree(scratch, ignore_errors=True)
        raise
    original = site.cleanup
    site.cleanup = lambda: (original(), shutil.rmtree(scratch, ignore_errors=True))[0]
    site.context.source.star_store = MemoryStarStore()
    return site


def item_id(slug: str) -> str:
    return f"item-{section_of(slug)}-{slug}"


def rate(site, slug: str, count: int | None) -> None:
    site.client.tables["Item"][item_id(slug)].update(
        starRating=count, starRatedAt="2026-11-03T09:00:00Z" if count else None, starRatedBy="an editor" if count else None,
    )


def reproject(site):
    report = project_all(site.context)
    assert report.ok, report.errors
    return report


def set_day(site, day: date) -> None:
    site.projector.clock = lambda: day


# ------------------------------------------------------------------ readers of the markup

LINK = re.compile(r'<h2 class="markus-card-title"><a href="([^"]+)">')


def slug_of(href: str) -> str:
    return href.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")


def slugs(markup: str) -> list[str]:
    return [slug_of(href) for href in LINK.findall(markup)]


def main_of(site, key: str) -> str:
    text = site.text(key)
    return text[text.index("<main"):text.index("</main>")]


SLOT = re.compile(r'<div class="papyrus-slot" data-tier="([a-z]+)">(<article.*?</article>)', re.S)


def _cards(markup: str) -> list[tuple[str, str]]:
    return [(tier, slug_of(LINK.search(card).group(1))) for tier, card in SLOT.findall(markup)]


def fronts(markup: str) -> list[dict[str, list[tuple[str, str]]]]:
    """Every block of ``markup`` drawn as a newspaper front, in order: ``{"main": [(tier, slug), ...], "rail": [...], "grid": [...]}`` (the main column, the
    side column, and the grid of briefs of a block with nothing featured)."""
    found = []
    for chunk in re.split(r'(?=<div class="papyrus-rows papyrus-front")', markup)[1:]:
        block = {"main": [], "rail": [], "grid": [], "after": ""}
        if '<div class="papyrus-front-main">' in chunk:
            main, rest = chunk.split('<div class="papyrus-front-main">', 1)[1].split('<div class="papyrus-front-rail">', 1)
            rail, after = rest.split("</div></div></div>", 1) if "</div></div></div>" in rest else (rest, "")
            block.update(main=_cards(main), rail=_cards(rail), after=after)
        elif '<div class="papyrus-front-grid">' in chunk:
            block["grid"] = _cards(chunk)
        found.append(block)
    return found


def tiers(markup: str) -> list[tuple[str, str]]:
    """Every card drawn in a newspaper front, as ``(tier, slug)``, in reading order."""
    return [card for block in fronts(markup) for part in ("main", "rail", "grid") for card in block[part]]
