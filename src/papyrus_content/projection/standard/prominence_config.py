"""``listings.prominence``: how Stories are given display prominence on index pages (epic PPY-3c4b68).

Ranking only sorts. The editors' star ratings set how prominently a Story is shown and for how long, like a department-store display window: a five-star
Story takes the lead slot and a four-star one a feature slot, each only while it is inside its dwell window counted from the publish date; every other Story
is a minimum card, always. The rule is in ``prominence.py``; this module is the setting that tunes it and the check that refuses a bad one.

``projection.json``::

    "listings": {"prominence": {
        "mode": "signals",                      # or "position": the layout a site had before this setting (no slot is prominent)
        "dwellDays": {"5": 21, "4": 7},         # whole days a rated Story stays featured, from its publish date
        "slots": {"home": {"lead": 1, "feature": 2, "briefs": 12},
                  "group": {"lead": 1, "feature": 1, "streamRows": 1, "briefs": 15},
                  "sectionFront": {"lead": 1, "feature": 2, "streamRows": 3, "briefs": 12},
                  "listing": {"lead": 1, "feature": 2, "streamRows": 4, "briefs": 12}},
        "maxColumns": 3}}

A block that features a Story is drawn as a newspaper front (``prominence_blocks.front_html``): the lead and the features in a main column, the minimum Stories
as briefs in a side column beside it. ``briefs`` is how many brief candidates a block of that kind sends, best first: copy lengths vary, so the server does not
decide how many fit; the browser shows as many whole briefs as fit beside the main column and hides the rest whole (Ryan, 2026-12-10). An include's own
``briefs`` overrides it, and an include that sets ``streamRows`` keeps its rows cap instead (``streamRows`` rows of ``maxColumns``, after the cards beside the
lead and the features).

Every key is optional and a missing key takes the value above; a key written is checked and an error names it. The stars themselves stay private: nothing here
reads or prints them.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

SIGNALS = "signals"
POSITION = "position"
MODES = (SIGNALS, POSITION)
BLOCK_KINDS = ("home", "group", "sectionFront", "listing")
SLOT_KEYS = ("lead", "feature", "streamRows", "briefs")
DWELL_STARS = (5, 4)
MAX_COLUMNS = 3
MIN_COLUMNS = 2


@dataclass(frozen=True)
class BlockSlots:
    """The slots of one kind of block: how many lead and feature slots, how many rows of plain cards follow when an include caps it by rows (None: as many as
    the block has), and how many briefs (minimum Stories) a newspaper front sends to its side column (None: every one the block selects)."""

    lead: int = 1
    feature: int = 2
    stream_rows: int | None = None
    briefs: int | None = None


DEFAULT_SLOTS = {
    "home": BlockSlots(1, 2, None, 12),
    "group": BlockSlots(1, 1, 1, 15),
    "sectionFront": BlockSlots(1, 2, 3, 12),
    "listing": BlockSlots(1, 2, 4, 12),
}


@dataclass(frozen=True)
class ProminenceSettings:
    mode: str = SIGNALS
    dwell_five: int = 21
    dwell_four: int = 7
    slots: Mapping[str, BlockSlots] = field(default_factory=lambda: dict(DEFAULT_SLOTS))
    max_columns: int = MAX_COLUMNS

    @property
    def dwell_days(self) -> dict[int, int]:
        """Dwell days by star count, the shape ``prominence.in_dwell`` reads."""
        return {5: self.dwell_five, 4: self.dwell_four}

    @property
    def signals(self) -> bool:
        return self.mode == SIGNALS

    def slots_for(self, kind: str) -> BlockSlots:
        return self.slots[kind]


def _only(raw: Mapping, allowed: tuple[str, ...], where: str) -> None:
    unknown = sorted(set(map(str, raw)) - set(allowed))
    if unknown:
        raise ValueError(f"Unknown {where} setting(s): {', '.join(unknown)}; allowed: {', '.join(allowed)}")


def _object(value: object, where: str) -> Mapping:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{where} must be an object")
    return value


def _whole(value: object, where: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{where} must be a whole number of at least {minimum}, got {value!r}")
    return value


def prominence_settings_from_mapping(value: object) -> ProminenceSettings:
    """The ``listings.prominence`` object, checked; ``None`` or ``{}`` is the defaults."""
    raw = _object(value, "listings.prominence")
    _only(raw, ("mode", "dwellDays", "slots", "maxColumns"), "listings.prominence")
    defaults = ProminenceSettings()

    mode = raw.get("mode", defaults.mode)
    if mode not in MODES:
        raise ValueError(f"listings.prominence.mode must be one of {', '.join(MODES)}, got {mode!r}")

    dwell = {str(key): item for key, item in _object(raw.get("dwellDays"), "listings.prominence.dwellDays").items()}
    _only(dwell, tuple(str(stars) for stars in DWELL_STARS), "listings.prominence.dwellDays")
    five = _whole(dwell["5"], "listings.prominence.dwellDays.5") if "5" in dwell else defaults.dwell_five
    four = _whole(dwell["4"], "listings.prominence.dwellDays.4") if "4" in dwell else defaults.dwell_four
    if five < four:
        raise ValueError(f"listings.prominence.dwellDays.5 ({five}) must be at least dwellDays.4 ({four}): a five-star Story never leaves the display before a four-star one")

    slots = dict(DEFAULT_SLOTS)
    given = _object(raw.get("slots"), "listings.prominence.slots")
    _only(given, BLOCK_KINDS, "listings.prominence.slots")
    for kind, entry in given.items():
        where = f"listings.prominence.slots.{kind}"
        block = _object(entry, where)
        _only(block, SLOT_KEYS, where)
        base = DEFAULT_SLOTS[kind]
        slots[kind] = BlockSlots(
            lead=_whole(block["lead"], f"{where}.lead") if "lead" in block else base.lead,
            feature=_whole(block["feature"], f"{where}.feature") if "feature" in block else base.feature,
            stream_rows=_whole(block["streamRows"], f"{where}.streamRows") if block.get("streamRows") is not None else base.stream_rows,
            briefs=_whole(block["briefs"], f"{where}.briefs") if block.get("briefs") is not None else base.briefs,
        )

    columns = _whole(raw["maxColumns"], "listings.prominence.maxColumns") if "maxColumns" in raw else defaults.max_columns
    if not MIN_COLUMNS <= columns <= MAX_COLUMNS:
        raise ValueError(f"listings.prominence.maxColumns must be {MIN_COLUMNS} or {MAX_COLUMNS}, got {columns}")

    return ProminenceSettings(mode=mode, dwell_five=five, dwell_four=four, slots=slots, max_columns=columns)
