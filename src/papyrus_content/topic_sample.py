"""The period and the time-even sample of a topic analysis (PPY-5e07e7, plan of record PPY-2bb2a9).

A Reference is placed on its topic date (``topicDate``: the source publication date, else the arrival date: Ryan 2026-12-12, PPY-2bb2a9), and the sample document and the answers say how
many were placed by each. A period is a preset that ends today in the publication's time zone (week: the last 7 days, month: the last calendar month, quarter: 3 months, year: 12 months, each
counting today) or a custom range of days. The sample keeps the SAME fraction of every day's References: when the scope holds no more ready References than the sample, all
are taken (fraction 1); otherwise a day with ``t`` References keeps ``t * sample / total`` of them (whole numbers by largest remainder, so the days add up to the sample
exactly), and within a day the References kept are those with the lowest hash of the lineage id and the run's seed. Keeping each day's share leaves every topic's share over
time unchanged in expectation, so the trend test reads the same signal as the full set: newest-first would manufacture a rise and an equal count per day would flatten a
real surge. Stars, predictions and recency play no part. The same seed and an unchanged scope draw the same References.
"""
from __future__ import annotations

import hashlib
import json
from calendar import monthrange
from datetime import date, timedelta
from typing import Any, Iterable, Mapping, Sequence

from .reference_feed_keys import source_day, topic_date_basis

DEFAULT_SAMPLE = 2000
PERIODS = ("week", "month", "quarter", "year")
MONTHS = {"month": 1, "quarter": 3, "year": 12}


def months_back(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 - months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def period_bounds(period: str, today: date) -> tuple[str, str]:
    """``(first day, last day)`` of a preset that ends ``today``: a week is 7 days counting today, a month the days after the same date a month ago, and so on."""
    if period == "week":
        return (today - timedelta(days=6)).isoformat(), today.isoformat()
    if period in MONTHS:
        return (months_back(today, MONTHS[period]) + timedelta(days=1)).isoformat(), today.isoformat()
    raise ValueError(f"period must be one of {', '.join(PERIODS)}, not {period!r}.")


def resolve_period(period: str | None, first: str | None, last: str | None, today: date) -> tuple[str, str, str]:
    """``(first, last, label)``: a preset, or a custom range (both ends), never both and never neither."""
    if period and (first or last):
        raise ValueError("Give --period or --from and --to, not both.")
    if period:
        low, high = period_bounds(period, today)
        return low, high, period
    if first and last:
        return first, last, "custom"
    if first or last:
        raise ValueError("A custom period needs both --from and --to.")
    raise ValueError("Name the period: --period week|month|quarter|year, or --from DATE --to DATE.")


def default_seed(*parts: str) -> str:
    """A seed that follows from the request, so asking twice draws the same sample."""
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:16]


def rank_of(seed: str, lineage_id: str) -> str:
    return hashlib.sha256(f"{seed}|{lineage_id}".encode("utf-8")).hexdigest()


def share_per_day(totals: Mapping[str, int], sample: int, seed: str) -> dict[str, int]:
    """How many References each day keeps: ``total * sample / grand total`` by largest remainder (ties broken by the seeded hash of the day), summing to ``sample``."""
    grand = sum(totals.values())
    if grand <= sample:
        return dict(totals)
    exact = {day: total * sample / grand for day, total in totals.items()}
    kept = {day: int(value) for day, value in exact.items()}
    spare = sample - sum(kept.values())
    order = sorted(totals, key=lambda day: (-(exact[day] - kept[day]), rank_of(seed, day)))
    for day in order[:spare]:
        kept[day] += 1
    return {day: min(count, totals[day]) for day, count in kept.items()}


def draw(rows: Iterable[Mapping[str, Any]], sample: int, seed: str) -> dict[str, Any]:
    """The sample of ``rows`` (each with ``id``, ``lineageId`` and ``topicDate``): ``{"rows", "fraction", "perDay", "total"}``. ``perDay`` is
    ``[{"day", "total", "sampled"}]`` in day order, by topic date. A row with no ISO topic day is not in a period and is ignored."""
    if not isinstance(sample, int) or isinstance(sample, bool) or sample < 1:
        raise ValueError("The sample size must be a whole number of at least 1.")
    by_day: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        day = source_day(row.get("topicDate"))
        if day is not None:
            by_day.setdefault(day, []).append(row)
    totals = {day: len(found) for day, found in by_day.items()}
    total = sum(totals.values())
    kept = share_per_day(totals, sample, seed)
    chosen: list[Mapping[str, Any]] = []
    for day in sorted(by_day):
        ranked = sorted(by_day[day], key=lambda row: (rank_of(seed, str(row.get("lineageId") or row["id"])), str(row["id"])))
        chosen.extend(ranked[:kept[day]])
    return {"rows": chosen, "total": total, "fraction": (len(chosen) / total) if total else 1.0,
            "perDay": [{"day": day, "total": totals[day], "sampled": kept[day]} for day in sorted(by_day)]}


def placed_by(rows: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """``{"source": n, "arrival": m}`` for scope or sample rows: how many were placed by their source date and how many by the date they arrived."""
    found = {"source": 0, "arrival": 0}
    for row in rows:
        found[topic_date_basis(row)] += 1
    return found


def placement_text(placed: Mapping[str, int], sampled: int) -> str:
    """What an analysis and a dry run say about the dates that placed the sampled References (Ryan 2026-12-12: a Reference with no source publication date is placed by its arrival)."""
    return (f"Placed by source publication date: {placed['source']} of the {sampled} sampled. "
            f"Placed by arrival date (no source publication date): {placed['arrival']} of the {sampled} sampled.")


def sample_document(drawn: Mapping[str, Any], *, site: str, scope: str, first: str, last: str, period: str, requested: int, seed: str) -> dict[str, Any]:
    """What is saved with a run so that it replays: the scope, the period, the seed, the fraction, the totals per day and the version id of every sampled Reference."""
    return {"version": 2, "site": site, "scope": scope, "period": {"label": period, "from": first, "to": last}, "requestedSample": requested, "seed": seed,
            "fraction": round(float(drawn["fraction"]), 6), "readyInScope": drawn["total"], "perDay": list(drawn["perDay"]), "placedBy": placed_by(drawn["rows"]),
            "versions": [{"id": row["id"], "lineageId": row.get("lineageId"), "versionNumber": row.get("versionNumber"), "sourcePublishedAt": row.get("sourcePublishedAt"),
                          "topicDate": row.get("topicDate"), "datedBy": topic_date_basis(row)} for row in drawn["rows"]]}


def replay(document: Mapping[str, Any]) -> list[str]:
    """The Reference version ids a saved sample holds, exactly as drawn: later revisions and later imports change nothing in it."""
    return [str(version["id"]) for version in document["versions"]]


def canonical(document: Mapping[str, Any]) -> str:
    return json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
