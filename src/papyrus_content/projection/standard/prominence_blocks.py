"""Story prominence in a block of cards: choosing what a block features, the rows it is laid out in, and the markup of those rows (epic PPY-3c4b68, tasks 5 to 7).

``prominence.py`` is the pure rule (tiers, dwell windows, slots, the row packer). This module is the glue every block shares, so an ``::include``, a section
front, the home page and a site's own ``page.prominent(...)`` hook all make the same plan for the same selection:

* :func:`place` takes the ranked Stories of a block and returns a :class:`Placed`: the Stories shown (in the ranking order), the lead and feature Stories among
  them, and what is needed to pack them. A block where nothing is featured (no ratings, ``mode: "position"``, no Story in its dwell window) comes back **plain**:
  ``entries`` is the ranked list cut to the limit, nothing else, and the caller renders the block exactly as it did before prominence.
* :func:`build_rows` packs a lead, a feature and a stream into rows. A block that is not capped (``stream_rows`` None) places every stream card: the cards the
  packer trims to keep the grid even come last as short rows, so nothing the block selected is dropped.
* :func:`front_html` draws a block as a newspaper front: the lead and the features in a main column, the minimum Stories as briefs in a side column beside it
  (a grid of briefs when nothing is featured). The markup names layouts only (``papyrus-front-main``, ``data-tier="feature"``); it carries no star value and no
  dwell. The rows stay the plan a hook reads through ``page.prominent`` (:class:`Placement`).

The tier names (``lead``, ``feature``, ``minimum``) are layout names: they say how large a card is drawn, never what rating earned it.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .prominence import MINIMUM, Row, RowPlan, choose_featured, plan_rows
from .prominence_config import BlockSlots, ProminenceSettings

CSS_PATH = Path(__file__).parent / "assets" / "papyrus-prominence.css"
SCRIPT_PATH = Path(__file__).parent / "assets" / "papyrus-front.js"
ROW_PATTERNS = ("lead", "feature", "solo", "stream")
_STYLE: str | None = None


def style_html() -> str:
    """The newspaper front's layout rules as one ``<style>`` element and the small script that fills its side column as one ``<script>``. The layout rules ride
    with the page that draws them: a page that draws a front carries both (once); a page that does not carries nothing, so a site with no ratings has exactly
    the stylesheets, scripts and markup it had before. The layout works with no script; the script only shows a brief's blurb whole where room is left."""
    global _STYLE
    if _STYLE is None:
        _STYLE = (
            '<style data-papyrus="prominence">' + CSS_PATH.read_text(encoding="utf-8").strip() + "</style>"
            '<script data-papyrus="prominence">' + SCRIPT_PATH.read_text(encoding="utf-8").strip() + "</script>"
        )
    return _STYLE


def build_rows(lead: Sequence, feature: Sequence, stream: Sequence, *, stream_rows: int | None = None, max_columns: int = 3) -> RowPlan:
    """:func:`prominence.plan_rows`, except that with no cap every stream card is placed: the cards the packer leaves out (it trims the stream to whole rows) are
    appended as short stream rows of at most ``max_columns`` across."""
    plan = plan_rows(lead, feature, stream, stream_rows=stream_rows, max_columns=max_columns)
    if stream_rows is not None or not plan.unplaced:
        return plan
    columns = plan.max_columns
    rest = list(plan.unplaced)
    rows = list(plan.rows)
    for at in range(0, len(rest), columns):
        chunk = tuple(rest[at:at + columns])
        rows.append(Row("stream", chunk, len(chunk)))
    return RowPlan(rows=tuple(rows), unplaced=(), max_columns=columns)


@dataclass(frozen=True)
class Placed:
    """What a block shows. ``entries`` is every shown Story in the ranking order (the order a Markdown twin, a fingerprint and a hook that ignores prominence
    read); ``lead`` and ``feature`` are the featured ones among them. ``plain`` means nothing is featured, so the block is drawn as it always was."""

    entries: tuple = ()
    lead: tuple = ()
    feature: tuple = ()
    stream_rows: int | None = None
    max_columns: int = 3

    @property
    def plain(self) -> bool:
        return not self.lead and not self.feature

    @property
    def stream(self) -> tuple:
        featured = {id(entry) for entry in (*self.lead, *self.feature)}
        return tuple(entry for entry in self.entries if id(entry) not in featured)

    @property
    def rows(self) -> RowPlan:
        return build_rows(self.lead, self.feature, self.stream, stream_rows=self.stream_rows, max_columns=self.max_columns)

    @property
    def tiers(self) -> list | None:
        """The featured Stories by item id, for the digest of a page that shows them: it changes when the featured set changes, though the order does not.
        ``None`` for a plain block, so a page where nothing is featured keeps the digest it had."""
        return None if self.plain else tiers_of(self.lead, self.feature)


def tiers_of(lead: Iterable, feature: Iterable) -> list | None:
    lead_ids, feature_ids = [entry.item_id for entry in lead], [entry.item_id for entry in feature]
    return [["lead", lead_ids], ["feature", feature_ids]] if lead_ids or feature_ids else None


def slots_with(settings: ProminenceSettings, kind: str, lead: int | None = None, feature: int | None = None) -> ProminenceSettings:
    """``settings`` with the slot counts of one block kind overridden (an include's ``lead`` and ``feature`` attributes)."""
    if lead is None and feature is None:
        return settings
    base = settings.slots_for(kind)
    slots = dict(settings.slots)
    slots[kind] = BlockSlots(
        lead=base.lead if lead is None else lead, feature=base.feature if feature is None else feature, stream_rows=base.stream_rows, briefs=base.briefs,
    )
    return dataclasses.replace(settings, slots=slots)


def place(
    ranked: Iterable,
    kind: str,
    stars: Mapping[str, int] | None,
    settings: ProminenceSettings,
    as_of: date | None,
    *,
    limit: int | None = None,
    lead: int | None = None,
    feature: int | None = None,
    stream_rows: int | None = None,
    capped: bool = False,
    briefs: int | None = None,
) -> Placed:
    """The Stories a block shows, and which of them are featured.

    ``ranked`` is the block's selection in the existing ranking order and ``limit`` how many cards the block may show (``count``, ``per``; None for all).
    ``capped`` takes the stream-row cap (``stream_rows``, else the block kind's ``streamRows``); an uncapped block places every card. ``briefs`` (an uncapped
    block only) is how many minimum Stories a block that features a Story sends to its newspaper front's side column, best first (:func:`brief_cap`).
    Featured Stories come from the whole selection, so a five-star Story the ranking put past ``limit`` is still shown, and they count toward ``limit``: the
    block never shows more cards than it was asked for (lead first, then features, are trimmed when ``limit`` is smaller than the slots).

    A plain result (no rating, ``mode: "position"``, nothing in its dwell window, ``as_of`` unknown) is ``ranked[:limit]``, nothing else."""
    chosen = tuple(ranked)
    plain = Placed(entries=chosen if limit is None else chosen[:limit])
    if as_of is None or not stars:
        return plain
    prominence = slots_with(settings, kind, lead, feature)
    fill = choose_featured(chosen, stars, prominence, kind, as_of)
    if fill.plain:
        return plain
    lead_taken, feature_taken = fill.lead, fill.feature
    if limit is not None:
        lead_taken = lead_taken[:max(0, limit)]
        feature_taken = feature_taken[:max(0, limit - len(lead_taken))]
        if not lead_taken and not feature_taken:
            return plain
    featured = {id(entry) for entry in (*lead_taken, *feature_taken)}
    waiting = [entry for entry in chosen if id(entry) not in featured]
    if limit is not None:
        waiting = waiting[:max(0, limit - len(featured))]
    if briefs is not None and not capped:
        waiting = waiting[:max(0, briefs)]
    cap = (stream_rows if stream_rows is not None else prominence.slots_for(kind).stream_rows) if capped else None
    plan = build_rows(lead_taken, feature_taken, waiting, stream_rows=cap, max_columns=prominence.max_columns)
    shown = {id(entry) for entry in plan.entries}
    return Placed(
        entries=tuple(entry for entry in chosen if id(entry) in shown), lead=tuple(lead_taken), feature=tuple(feature_taken),
        stream_rows=cap, max_columns=prominence.max_columns,
    )


def brief_cap(settings: ProminenceSettings, kind: str, briefs: int | None = None, stream_rows: int | None = None) -> int | None:
    """How many briefs a block of ``kind`` sends to its side column: an include's own ``briefs``, else, unless the include caps its stream by rows
    (``streamRows``), the block kind's ``listings.prominence.slots.<kind>.briefs``. None: every Story the block selects."""
    if briefs is not None:
        return briefs
    return None if stream_rows is not None else settings.slots_for(kind).briefs


# --- placements for a hook that draws its own page ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Placement:
    """One card of a block as ``page.prominent`` hands it to a hook: ``tier`` is ``lead``, ``feature`` or ``minimum``; ``pattern`` the kind of row it sits in
    (``lead``, ``feature``, ``solo`` or ``stream``); ``row`` the row's place (from 0) and ``slot`` the card's place inside it (0 is the featured card of a lead,
    feature or solo row); ``mirrored`` is true for a feature drawn on the right; ``columns`` how many columns the row is across."""

    entry: object
    tier: str
    pattern: str
    row: int
    slot: int
    columns: int
    mirrored: bool = False

    @property
    def featured(self) -> bool:
        return self.tier != MINIMUM


def tier_in_row(row: Row, slot: int) -> str:
    if slot == 0 and row.kind in ("lead", "feature", "solo"):
        return row.tier or MINIMUM
    return MINIMUM


def placements(plan: RowPlan) -> tuple[Placement, ...]:
    """Every card of ``plan`` in reading order."""
    found = []
    for number, row in enumerate(plan.rows):
        for slot, entry in enumerate(row.entries):
            found.append(Placement(entry, tier_in_row(row, slot), row.kind, number, slot, row.columns, row.mirrored))
    return tuple(found)


# --- markup ---------------------------------------------------------------------------------------------------------------------------------------------

#: ``render(entry, tier, index, count) -> str``: one card. ``index`` is its place in the block's reading order and ``count`` how many cards the block holds.
RenderTier = Callable[[object, str, int, int], str]

FRONT_CLASS = "papyrus-front"          # with ``papyrus-rows``: the wrapper of a block drawn as a newspaper front
FRONT_TOP_CLASS = "papyrus-front-top"   # the main column and the side column, side by side from a tablet up
FRONT_MAIN_CLASS = "papyrus-front-main"  # the lead and the features, two thirds wide
FRONT_RAIL_CLASS = "papyrus-front-rail"  # the briefs, best first: as tall as the main column, showing as many whole briefs as fit
FRONT_GRID_CLASS = "papyrus-front-grid"  # a block with nothing featured: a grid of briefs


def _slot(tier: str, card: str) -> str:
    return f'<div class="papyrus-slot" data-tier="{tier}">{card}</div>'


def front_html(plan: RowPlan, render: RenderTier, *, block: str) -> str:
    """A block drawn as a newspaper front (Ryan, 2026-12-10). The stars chose the sizes; this arranges them: the lead and the features in a main column two
    thirds wide, every minimum Story as a brief in a side column beside it, in the ranked order, and nothing below the main column (small items under large ones
    read as part of them). Copy lengths vary, so the server does not decide how many briefs fit: the side column is exactly as tall as the main column and
    shows as many whole briefs as fit, hiding the rest whole (``papyrus-prominence.css``, ``papyrus-front.js``). A block with no lead and no feature is a grid of
    briefs.

    ``block`` is the block kind (a layout name). The markup is in reading order (main column, then the side column), so a screen reader and the Markdown twin
    read the sequence the layout draws; it names layouts only (``data-tier="feature"``) and carries no star value and no dwell."""
    shown = placements(plan)
    main = [place for place in shown if place.featured]
    briefs = [place for place in shown if not place.featured]
    count = len(shown)
    ordered = [*main, *briefs]
    cards = [_slot(place.tier, render(place.entry, place.tier, index, count)) for index, place in enumerate(ordered)]
    head = f'<div class="papyrus-rows {FRONT_CLASS}" data-block="{block}">'
    if not main:
        return head + f'<div class="{FRONT_GRID_CLASS}">' + "".join(cards) + "</div></div>"
    return (
        head + f'<div class="{FRONT_TOP_CLASS}"><div class="{FRONT_MAIN_CLASS}">' + "".join(cards[:len(main)]) + "</div>"
        f'<div class="{FRONT_RAIL_CLASS}">' + "".join(cards[len(main):]) + "</div></div></div>"
    )
