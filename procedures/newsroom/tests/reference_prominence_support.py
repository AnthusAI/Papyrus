"""A small site of accepted References for the Reference prominence scenarios (features_backend/site/reference-prominence.feature): a snapshot whose
References were accepted a known number of days before the projection day, the pages that list them, and readers of the newspaper fronts they draw."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

from procedures.newsroom.tests.standard_frontend_support import FIXTURES, ProjectedSite

SNAPSHOT_KEY = "_data/home-page/references.json"
SITE_DIRECTORY = FIXTURES / "home-page"
AS_OF = date(2026, 12, 10)
BAND = '::band{size="bare"}\n'
#: (key, days since it was accepted). r1 was accepted on the projection day, r8 seven days earlier; r9 and r10 long ago.
ACCEPTED = [("r1", 0), ("r2", 1), ("r3", 2), ("r4", 3), ("r5", 4), ("r6", 5), ("r7", 6), ("r8", 7), ("r9", 30), ("r10", 40)]
PAGES = {
    "front": f'{BAND}::include{{kind="references" select="recent" count="10" prominence="listing"}}\n',
    "plain": f'{BAND}::include{{kind="references" select="recent" count="10"}}\n',
    "off": f'{BAND}::include{{kind="references" select="recent" count="10" prominence="none"}}\n',
    "one-feature": f'{BAND}::include{{kind="references" select="recent" count="10" prominence="listing" feature="1"}}\n',
    "hooked": BAND,
}
PROMINENT_REFERENCES_HOOK = '''
import re

def page_finish(html, page):
    if page.custom_id != "hooked":
        return html
    keys = ["r10", "r9", "https://example.org/r8", "r8", "r7", "r6", "r5", "r4", "r3", "r2", "r1", "nobody"]
    parts = []
    for place in page.prominent_references(keys, block="group", briefs=3):
        parts.append('<li data-key="%s" data-tier="%s" data-title="%s"></li>' % (place.entry["key"], place.tier, place.entry["title"]))
    return html.replace("</main>", '<ol class="hooked">' + "".join(parts) + "</ol></main>", 1)
'''


def record(key: str, days: int, *, stars: int | None = None, status: str = "accepted") -> dict:
    accepted = (AS_OF - timedelta(days=days)).isoformat() + "T12:00:00.000Z"
    return {
        "key": key, "status": status, "title": f"Reference {key}", "url": f"https://example.org/{key}", "host": "example.org", "sourceDate": None,
        "arrivedAt": accepted, "acceptedAt": accepted if status == "accepted" else None, "decidedAt": accepted, "section": None, "actor": "human",
        "stars": stars if status == "accepted" else None, "confidence": None if status == "accepted" else 0.9, "image": f"https://images.example.org/{key}.jpg",
        "summary": f"One sentence about {key}.", "medium": None,
    }


def snapshot(stars: dict[str, int], *, pending: dict[str, int] | None = None) -> bytes:
    """The public file: no record carries stars (``build`` gives them to the site as its private ratings)."""
    records = [record(key, days) for key, days in ACCEPTED]
    records += [record(key, 0, status="recommended") for key in (pending or {})]
    records = [{name: value for name, value in found.items() if name != "stars"} for found in records]
    return json.dumps({"generatedAt": f"{AS_OF.isoformat()}T12:00:00.000Z", "corpus": "c", "fields": [], "references": records}).encode("utf-8")


def settings(prominence: dict | None = None, hooks: bool = False) -> dict:
    chosen = json.loads((SITE_DIRECTORY / "projection.json").read_text(encoding="utf-8"))
    chosen["pages"] = [{"id": name, "path": name, "title": name.title(), "description": name, "dependsOn": [], "source": f"pages/{name}.md"} for name in PAGES]
    if prominence is not None:
        chosen["listings"] = {**chosen.get("listings", {}), "prominence": prominence}
    if hooks:
        chosen["hooks"] = "hooks.py"
    return chosen


def build(stars: dict[str, int], *, prominence: dict | None = None, hooks: bool = False, day: date = AS_OF) -> ProjectedSite:
    files = {f"pages/{name}.md": text.encode("utf-8") for name, text in PAGES.items()}
    if hooks:
        files["hooks.py"] = PROMINENT_REFERENCES_HOOK.encode("utf-8")
    return ProjectedSite(settings=settings(prominence, hooks), content=SITE_DIRECTORY / "content", extra_files=files, seed={SNAPSHOT_KEY: snapshot(stars)}, clock=lambda: day, ratings=dict(stars))


# ------------------------------------------------------------------ readers of the markup

SLOT = re.compile(r'<div class="papyrus-slot" data-tier="([a-z]+)">(<article.*?</article>)', re.S)
KEY = re.compile(r'data-key="([^"]+)"')


def main_of(site, key: str) -> str:
    text = site.text(key)
    return text[text.index("<main"):text.index("</main>")]


def _cards(markup: str) -> list[tuple[str, str]]:
    return [(tier, KEY.search(card).group(1)) for tier, card in SLOT.findall(markup)]


def front(markup: str) -> dict[str, list[tuple[str, str]]]:
    """The first newspaper front of ``markup``: ``{"main": [(tier, key), ...], "rail": [...], "grid": [...]}``."""
    block = {"main": [], "rail": [], "grid": []}
    chunk = markup.split('<div class="papyrus-rows papyrus-front"', 1)[1]
    if '<div class="papyrus-front-main">' in chunk:
        main, rest = chunk.split('<div class="papyrus-front-main">', 1)[1].split('<div class="papyrus-front-rail">', 1)
        block.update(main=_cards(main), rail=_cards(rest))
    else:
        block["grid"] = _cards(chunk)
    return block
