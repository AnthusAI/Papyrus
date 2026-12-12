"""Story prominence: which Stories an index page features, and how the featured and the plain cards are laid out in rows (epic PPY-3c4b68).

Ryan's rule (2026-12-09): **ranking only sorts; star ratings set prominence and dwell**, like a department-store display window.

* A five-star Story is a **lead** (the largest slot), and only while ``age_days <= dwellDays[5]``.
* A four-star Story is a **feature** (the middle slot), and only while ``age_days <= dwellDays[4]``.
* Three stars, no rating, two stars and one star are a **minimum** card, always. A missing rating is never a number (not 3, not 0): it is a minimum card.
* ``age_days`` is the whole UTC days from the entry's publish date to the projection's ``as_of`` day (a date after ``as_of`` is age 0; no usable date is never
  in a window).

Slots are per block. Lead slots take in-dwell five-star Stories, newest first. Feature slots take the leftover in-dwell five-star Stories and then the in-dwell
four-star ones. A Story that finds no slot is a minimum card; a four-star Story never takes a lead slot. Ties go to the newest date, the newest update, the
slug and the item id, so the choice is deterministic. The **stream** is everything else, the minimum cards, in the order the existing ranking
(``quality_ranking.rank_in_buckets``) gave them, with the featured Stories removed so nothing shows twice.

:func:`plan_rows` then packs the lead, feature and stream cards into rows of at most ``maxColumns`` (three) across; see its docstring. Everything here is pure,
runs on the server and is deterministic, so the output is asserted in Gherkin (``features_backend/site/story-prominence.feature``).

The stars are private (``item_stars.py``). They come in as a mapping the caller reads at projection time, decide the choice and appear in no result: a
:class:`Fill` and a :class:`Row` hold entries, never a star count, and a card only learns its slot.

**A site with no ratings renders as it does today.** :func:`choose_featured` returns no lead and no feature when nothing is rated (and in ``position`` mode),
so the caller has nothing to feature: ``Fill.plain`` is true and its ``minimum`` list is the ranked list unchanged. Callers take that branch and run today's code.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timezone
from math import lcm
from typing import Generic, TypeVar

from ...quality_ranking import instant_of, valid_stars
from .entries import StandardEntry
from .prominence_config import ProminenceSettings

LEAD = "lead"
FEATURE = "feature"
MINIMUM = "minimum"

E = TypeVar("E")
#: The tie-break and the age read only these four fields of an entry, so any object with them works (the unit tests use plain records).
OLDEST = float("-inf")


def tier_of(stars: object) -> str:
    """The tier a Story's rating earns: five stars ``lead``, four ``feature``, everything else ``minimum``.

    Three stars, one, two, no rating and a value that is not a rating (a string, a bool, a float, 0, 6) are all ``minimum``: a missing rating is never turned into a
    number, so it can never rank itself into a slot."""
    rating = valid_stars(stars)
    if rating == 5:
        return LEAD
    if rating == 4:
        return FEATURE
    return MINIMUM


def published_day(entry) -> date | None:
    """The UTC calendar day the entry was last published (its ``recency``: an update counts as new), or None when it has no usable date."""
    instant = instant_of(getattr(entry, "recency", None) or entry.date)
    return None if instant is None else instant.astimezone(timezone.utc).date()


def age_days(entry, as_of: date) -> int | None:
    """Whole UTC days from the publish date to ``as_of`` (never negative: a date after ``as_of`` is today), or None without a usable date."""
    day = published_day(entry)
    return None if day is None else max(0, (as_of - day).days)


def in_dwell(entry, stars: object, as_of: date, dwell: Mapping[int, int]) -> bool:
    """True when the Story is rated five or four and ``age_days <= dwell[stars]``. Other ratings and Stories without a date are never in a dwell window.

    ``dwell`` maps the star count to whole days, such as ``{5: 21, 4: 7}`` (``ProminenceSettings.dwell_days``). A window of 0 days is the publish day only."""
    rating = valid_stars(stars)
    if tier_of(rating) == MINIMUM:
        return False
    age = age_days(entry, as_of)
    return age is not None and age <= dwell[rating]


def _stamp(value: object) -> float:
    instant = instant_of(value)
    return OLDEST if instant is None else instant.timestamp()


def tie_break_key(entry) -> tuple:
    """Smaller first: the most recent day (``recency``: the last update, else the publish date), the newest update, then the slug and the item id (both
    ascending)."""
    return (-_stamp(getattr(entry, "recency", None) or entry.date), -_stamp(entry.updated), entry.slug, entry.item_id)


@dataclass(frozen=True)
class Fill(Generic[E]):
    """What the slots took. ``lead`` and ``feature`` are in slot order; ``minimum`` is every other entry in the order it was given (the stream)."""

    lead: tuple[E, ...] = ()
    feature: tuple[E, ...] = ()
    minimum: tuple[E, ...] = ()

    @property
    def plain(self) -> bool:
        """Nothing is featured: the block renders exactly as it did before prominence."""
        return not self.lead and not self.feature


def fill_slots(
    entries: Iterable[E],
    stars: Callable[[E], object],
    *,
    as_of: date,
    lead_slots: int,
    feature_slots: int,
    dwell: Mapping[int, int],
) -> Fill[E]:
    """Give the lead and feature slots to the Stories that earned them; every other Story stays in the stream in its given order.

    ``entries`` come in the existing ranking order; ``stars(entry)`` is that entry's rating (anything that is not 1 to 5 is no rating).

    1. Lead slots take the in-dwell five-star Stories, tie-break order (newest date first).
    2. Feature slots take the five-star Stories that found no lead slot (still in dwell), then the in-dwell four-star Stories, each group in tie-break order.
       A four-star Story never takes a lead slot.
    3. Overflow (more candidates than slots) is a minimum card and keeps its ranked place in the stream.
    """
    chosen = list(entries)
    rated = [(entry, valid_stars(stars(entry))) for entry in chosen]
    fives = sorted((entry for entry, rating in rated if rating == 5 and in_dwell(entry, 5, as_of, dwell)), key=tie_break_key)
    fours = sorted((entry for entry, rating in rated if rating == 4 and in_dwell(entry, 4, as_of, dwell)), key=tie_break_key)
    lead = fives[:max(0, lead_slots)]
    feature = [*fives[len(lead):], *fours][:max(0, feature_slots)]
    taken = {id(entry) for entry in (*lead, *feature)}
    return Fill(lead=tuple(lead), feature=tuple(feature), minimum=tuple(entry for entry in chosen if id(entry) not in taken))


def choose_featured(
    ranked: Iterable[StandardEntry],
    stars: Mapping[str, int],
    settings: ProminenceSettings,
    kind: str,
    as_of: date,
) -> Fill[StandardEntry]:
    """The one call a block makes: ``ranked`` (the existing Story ranking, ``story_order.rank_entries``), the private ``stars`` keyed by lineage id, the site's
    ``listings.prominence`` and the block ``kind`` (``home``, ``group``, ``sectionFront`` or ``listing``).

    With no stars at all, or in ``position`` mode, nothing is featured and ``minimum`` is ``ranked`` unchanged: the site renders as it did before."""
    chosen = tuple(ranked)
    if not settings.signals or not stars:
        return Fill(minimum=chosen)
    slots = settings.slots_for(kind)
    return fill_slots(
        chosen,
        lambda entry: stars.get(entry.summary.lineage_id or ""),
        as_of=as_of,
        lead_slots=slots.lead,
        feature_slots=slots.feature,
        dwell=settings.dwell_days,
    )


# --- the row packer -------------------------------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Row(Generic[E]):
    """One row of the layout. ``entries`` are in reading order (the order the markup lists them), whatever side the featured card is drawn on.

    * ``lead``: ``entries[0]`` spans two columns and two rows; ``entries[1:]`` are the stream cards stacked in the remaining column (none with two columns).
    * ``feature``: ``entries[0]`` spans two columns; ``entries[1:]`` is the one stream card beside it. ``mirrored`` draws the feature on the right.
    * ``solo``: a featured card (``tier`` says which) alone across the whole row, because no stream card was left to fill beside it.
    * ``stream``: ``columns`` equal cards, or fewer in a short last row.
    """

    kind: str
    entries: tuple[E, ...]
    columns: int
    tier: str | None = None
    mirrored: bool = False

    @property
    def main(self) -> E:
        return self.entries[0]

    @property
    def side(self) -> tuple[E, ...]:
        return self.entries[1:]


@dataclass(frozen=True)
class RowPlan(Generic[E]):
    rows: tuple[Row[E], ...] = ()
    #: Stream cards the plan did not place (past ``stream_rows`` or trimmed to keep the grid even); the caller keeps them for the next page or drops them.
    unplaced: tuple[E, ...] = ()
    max_columns: int = 3

    @property
    def entries(self) -> tuple[E, ...]:
        """Every placed entry in the planned (reading) order."""
        return tuple(entry for row in self.rows for entry in row.entries)


def stream_row_sizes(count: int, columns: int) -> list[int]:
    """The sizes of the stream rows for ``count`` cards across ``columns`` (2 or 3), and so how many cards are placed (their sum).

    Whole rows first, trimmed to a multiple of ``lcm(2, columns)`` (six across three) so the last row is whole at two and three across, where that is possible
    without placing nothing. When fewer cards are left than that: a single row of up to ``columns``; four cards are 2+2 and five are 3+2 (nothing is dropped
    short of the multiple)."""
    unit = lcm(2, columns)
    if count >= unit:
        return [columns] * (count // unit * unit // columns)
    if count <= columns:
        return [count] if count else []
    if count == 4:
        return [2, 2]
    return [columns, count - columns]


def plan_rows(
    lead: Sequence[E],
    feature: Sequence[E],
    stream: Sequence[E],
    *,
    stream_rows: int | None = None,
    max_columns: int = 3,
) -> RowPlan[E]:
    """Pack the featured and the plain cards into rows, in this order, never more than ``max_columns`` (three) across.

    1. **Lead rows**, one per lead Story: the lead spans two columns and two rows and the next two stream cards stack in the third column (none beside it with
       two columns). With fewer stream cards left than the lead needs it goes **solo** and takes none.
    2. **Feature rows**, one per feature Story: it spans two columns with the next stream card beside it, **mirrored** on every second feature row so the page
       does not read as a column; **solo** when no stream card is left.
    3. **The stream**: what is left, capped at ``stream_rows`` rows when given, in whole rows (see :func:`stream_row_sizes`).

    ``lead``, ``feature`` and ``stream`` are already chosen and ordered (``fill_slots``); the planner only places them, so it never reads a rating. Reading
    order is the planned order: ``RowPlan.entries`` lists the entries row by row, lead and feature first within a row.
    """
    columns = max(2, min(3, max_columns))
    waiting = list(stream)
    rows: list[Row] = []

    for entry in lead:
        beside = (columns - 2) * 2
        if beside and len(waiting) >= beside:
            rows.append(Row("lead", (entry, *waiting[:beside]), columns, tier=LEAD))
            del waiting[:beside]
        else:
            rows.append(Row("solo", (entry,), columns, tier=LEAD))

    for index, entry in enumerate(feature):
        beside = columns - 2
        if beside and len(waiting) >= beside:
            rows.append(Row("feature", (entry, *waiting[:beside]), columns, tier=FEATURE, mirrored=index % 2 == 1))
            del waiting[:beside]
        else:
            rows.append(Row("solo", (entry,), columns, tier=FEATURE))

    if stream_rows is not None:
        capped, rest = waiting[:max(0, stream_rows) * columns], waiting[max(0, stream_rows) * columns:]
    else:
        capped, rest = waiting, []
    at = 0
    for size in stream_row_sizes(len(capped), columns):
        rows.append(Row("stream", tuple(capped[at:at + size]), size))
        at += size
    return RowPlan(rows=tuple(rows), unplaced=tuple([*capped[at:], *rest]), max_columns=columns)
