"""Quiet hours of an every-item list (slice N6, PPY-769d1b). Pure: no I/O, no clock of its own.

An every-item list may name local hours in which nothing is sent to it (``settings.py``, ``quietHours``). A message that is ready inside them waits and goes when they end.
The hours are counted on the list's own local calendar, so a clock change moves neither the local start nor the local end: the same wall-clock hours hold on the day the
clocks move, whatever that day's length in UTC.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any, Mapping
from zoneinfo import ZoneInfo


def _clock(text: str) -> time:
    hour, minute = text.split(":")
    return time(int(hour), int(minute))


def quiet_until(quiet: Mapping[str, str] | None, moment: datetime) -> datetime | None:
    """When the quiet hours that ``moment`` is inside end, as an aware moment in ``moment``'s zone; ``None`` when there are none or ``moment`` is outside them.

    The window runs from ``from`` to ``until`` on the local clock and may cross midnight (``22:00`` to ``07:00``). It includes its start and excludes its end."""
    if not quiet:
        return None
    zone = ZoneInfo(quiet["timeZone"])
    local = moment.astimezone(zone)
    start, end, now = _clock(quiet["from"]), _clock(quiet["until"]), local.time()
    if start < end:
        inside = start <= now < end
        end_day = local.date()
    else:   # crosses midnight
        inside = now >= start or now < end
        end_day = local.date() + timedelta(days=1) if now >= start else local.date()
    if not inside:
        return None
    return datetime.combine(end_day, end, tzinfo=zone).astimezone(moment.tzinfo)


def latest_quiet_end(lists: Mapping[str, Mapping[str, Any]], list_ids: Any, moment: datetime) -> datetime | None:
    """The latest end among the quiet hours of the named lists that ``moment`` is inside, or ``None`` when none is: one message is one Delivery for every list that carries
    the Story, so it waits for the longest of its lists' quiet hours rather than reach a reader inside theirs. A list the settings do not know (a plugin's own) has none."""
    ends = [end for list_id in list_ids if list_id in lists and (end := quiet_until(lists[list_id].get("quietHours"), moment)) is not None]
    return max(ends, default=None)
