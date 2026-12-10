"""Reference prominence: which References a block of Reference cards features, by the editors' star ratings (epic "Star-sized Reference lists").

The rule is the Stories' rule (``prominence.py``, Ryan 2026-12-09): **ranking only sorts; star ratings set prominence and dwell**.

* An accepted five-star Reference is a **lead**, and only while ``age_days <= dwellDays[5]``.
* An accepted four-star Reference is a **feature**, and only while ``age_days <= dwellDays[4]``.
* Every other Reference (three stars, two, one, no rating, and every pending one, whatever its stars) is a **minimum** card, a brief, always.

The display window counts from the Reference's ``acceptedAt``: the moment it was accepted, which is when it reached the public lists. A Reference's own
publication date (``sourceDate``) is missing on most References and is the source's date, not ours; on Machines on Machines (2026-12-10) 9 of 448 five-star
and 24 of 553 four-star References carried one, and none of them fell inside a window, so a window from it would feature nothing. A person's star on a pending
Reference, or on one a machine accepted, accepts it as theirs, so ``acceptedAt`` is then the day a person vouched for it. The slots, the windows and the
settings are the Stories' (``listings.prominence``): the same block kinds (``home``, ``group``, ``sectionFront``, ``listing``) and the same ``dwellDays``.

Slots take the in-window five-star References first (newest accepted first), then the five-star ones that found no lead slot and the in-window four-star ones;
whatever finds no slot stays in the stream in the order it was given. Ties go to the newest acceptance, the newest arrival and the key.

Like the Stories' rule this is pure and deterministic. The tier names are layout names: a block drawn from it says ``data-tier="lead"``, never a star
count or a window. (A Reference card shows its stars by an earlier decision, Ryan 2026-11-04, ``home-page-reference-stars.feature``; nothing here adds to it.)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from ...quality_ranking import valid_stars
from .prominence import FEATURE, LEAD, MINIMUM, Fill, fill_slots, in_dwell, tier_of
from .prominence_blocks import Placed, build_rows, slots_with
from .prominence_config import ProminenceSettings

ACCEPTED = "accepted"


def reference_stars(record: Mapping[str, Any]) -> int | None:
    """The rating that can feature a Reference: an accepted Reference's stars (1 to 5), else None. A pending Reference is never featured, whatever its stars."""
    if not isinstance(record, Mapping) or record.get("status") != ACCEPTED:
        return None
    return valid_stars(record.get("stars"))


@dataclass(frozen=True)
class _Dated:
    """A Reference record seen through the four fields ``prominence.fill_slots`` reads: its window date is ``acceptedAt``."""

    record: Mapping[str, Any]
    date: object
    updated: object
    slug: str
    item_id: str


def _dated(record: Mapping[str, Any]) -> _Dated:
    key = str(record.get("key") or "")
    return _Dated(record, record.get("acceptedAt"), record.get("arrivedAt"), key, key)


def rated(records: Iterable[Mapping[str, Any]]) -> bool:
    """True when any of ``records`` is an accepted Reference with a rating: a block of them is then drawn as a front, even with nothing in a window."""
    return any(reference_stars(record) is not None for record in records)


def tier_in_window(record: Mapping[str, Any], settings: ProminenceSettings, as_of: date) -> str:
    """``lead``, ``feature`` or ``minimum``: the slot the Reference's rating earns today, before slots run out."""
    stars = reference_stars(record)
    return tier_of(stars) if in_dwell(_dated(record), stars, as_of, settings.dwell_days) else MINIMUM


def fill_references(
    records: Iterable[Mapping[str, Any]], settings: ProminenceSettings, kind: str, as_of: date | None, *, lead: int | None = None, feature: int | None = None,
) -> Fill[Mapping[str, Any]]:
    """The lead and feature References of a block of ``records`` (in the block's ranked order) and the stream of the rest, in that order. Nothing featured
    in ``position`` mode or without a day."""
    chosen = tuple(records)
    if not settings.signals or as_of is None or not rated(chosen):
        return Fill(minimum=chosen)
    slots = slots_with(settings, kind, lead, feature).slots_for(kind)
    fill = fill_slots(
        [_dated(record) for record in chosen], lambda dated: reference_stars(dated.record), as_of=as_of,
        lead_slots=slots.lead, feature_slots=slots.feature, dwell=settings.dwell_days,
    )
    return Fill(
        lead=tuple(dated.record for dated in fill.lead), feature=tuple(dated.record for dated in fill.feature),
        minimum=tuple(dated.record for dated in fill.minimum),
    )


def place_references(
    records: Iterable[Mapping[str, Any]], kind: str, settings: ProminenceSettings, as_of: date | None, *, lead: int | None = None,
    feature: int | None = None, briefs: int | None = None,
) -> Placed:
    """What a block of References shows: every record it is given, in their order, with the featured ones marked. When something is featured, ``briefs`` (else
    the block kind's ``listings.prominence.slots.<kind>.briefs``) caps the minimum References sent to the side column, best first; a block with nothing
    featured keeps every record (the caller draws it as a grid of briefs, or as it always did)."""
    chosen = tuple(records)
    fill = fill_references(chosen, settings, kind, as_of, lead=lead, feature=feature)
    if fill.plain:
        return Placed(entries=chosen, max_columns=settings.max_columns)
    cap = briefs if briefs is not None else settings.slots_for(kind).briefs
    stream = fill.minimum if cap is None else fill.minimum[:max(0, cap)]
    shown = {id(record) for record in (*fill.lead, *fill.feature, *stream)}
    return Placed(
        entries=tuple(record for record in chosen if id(record) in shown), lead=fill.lead, feature=fill.feature, max_columns=settings.max_columns,
    )


def plan_of(placed: Placed):
    """The rows of a placed block, every card placed (``prominence_blocks.build_rows``)."""
    return build_rows(placed.lead, placed.feature, placed.stream, max_columns=placed.max_columns)


def window_pool(records: Iterable[Mapping[str, Any]], settings: ProminenceSettings, as_of: date) -> list[list[str]]:
    """``[[key, tier], ...]`` of the References among ``records`` inside a display window today, sorted: what a page's digest carries so the page is drawn again
    the day a window ends or a rating moves a Reference into one. Empty (and so no change to any digest) when none is, or in ``position`` mode."""
    if not settings.signals:
        return []
    pool = {str(record.get("key")): tier_in_window(record, settings, as_of) for record in records if isinstance(record, Mapping) and record.get("key")}
    return sorted([key, tier] for key, tier in pool.items() if tier in (LEAD, FEATURE))
