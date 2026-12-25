"""Periods of a periodic list: when the period an issue covers began, and when the next one starts (counted on the list's own local calendar).

A reader may hold any of a site's lists, the daily and the weekly together (Ryan, 2026-12-14), so each list is its own audience. A periodic Delivery goes to the
members at the start of its period (``period_start``, passed as the event's ``audienceAsOf``), so a reader who has since left still gets the summary they were due, and a
reader who joined after the period started does not get that period's summary.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from .settings import PERIODIC, WEEKDAYS


def period_start(entry: Mapping[str, Any], scheduled_time: datetime) -> datetime:
    """When the period an issue covers began: one period before its scheduled time, counted on the list's own local calendar so a clock change does not move it.

    ``scheduled_time`` is an aware moment. A daily list's period is the day before, a weekly list's the week before."""
    if entry["cadence"] not in PERIODIC:
        raise ValueError(f"A {entry['cadence']} list has no period; it goes to the members at the moment of the send.")
    zone = ZoneInfo(entry["timeZone"])
    local = scheduled_time.astimezone(zone)
    step = timedelta(days=7 if entry["cadence"] == "weekly" else 1)
    return (local.replace(tzinfo=None) - step).replace(tzinfo=zone).astimezone(scheduled_time.tzinfo)


def _local_time(entry: Mapping[str, Any]) -> time:
    hour, minute = entry["sendAt"]["time"].split(":")
    return time(int(hour), int(minute))


def next_period_start(entry: Mapping[str, Any], now: datetime) -> datetime:
    """The first scheduled time of a periodic list that is after ``now``: when the period that ends there is over and the next one begins.

    Counted on the list's own local calendar (``timeZone``), so a clock change does not move the local time of day. Returned as an aware moment in ``now``'s zone."""
    if entry["cadence"] not in PERIODIC:
        raise ValueError(f"A {entry['cadence']} list has no period; there is no next period start.")
    zone = ZoneInfo(entry["timeZone"])
    local = now.astimezone(zone).replace(tzinfo=None)
    candidate = datetime.combine(local.date(), _local_time(entry))
    if entry["cadence"] == "weekly":
        # datetime.weekday(): Monday is 0; WEEKDAYS starts at Sunday.
        wanted = (WEEKDAYS.index(entry["sendAt"]["day"]) - 1) % 7
        candidate += timedelta(days=(wanted - candidate.weekday()) % 7)
    while candidate <= local:
        candidate += timedelta(days=7 if entry["cadence"] == "weekly" else 1)
    return candidate.replace(tzinfo=zone).astimezone(now.tzinfo)
