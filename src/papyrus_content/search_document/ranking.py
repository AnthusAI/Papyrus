"""How a list is ordered (PPY-388a28). The same rules serve Stories and References.

The default order, ``quality``, multiplies what people and the Cyclotron think of an item by how fresh it is::

    score = quality x (0.35 + 0.65 x 0.5 ** (age_days / 7))

A fresh unrated Story scores 0.40, a 14-day-old 5-star one 0.51 and a 28-day-old 5-star one 0.39. Items rated 1 or 2 stars come after every unrated
item, whatever their score. An unrated Reference takes its quality from the Cyclotron's predicted accept probability ``p``: 0.15 + 0.5 x p, so a
prediction of 0.5 equals the neutral 0.40. Age is counted from when the item arrived or was published, never from a rating or a vote, so rating
something never makes it look newer.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

HALF_LIFE_DAYS = 7.0
RECENCY_FLOOR = 0.35
STAR_QUALITY = {5: 1.0, 4: 0.8, 3: 0.6, 2: 0.2, 1: 0.1}
UNRATED_QUALITY = 0.4
PREDICTION_BASE, PREDICTION_SPAN = 0.15, 0.5
TITLE_BOOST = 1.5
LOW_STARS = (1, 2)

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def parse_time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def moment(entry: Mapping[str, Any]) -> datetime:
    """When the item counts as having appeared: a Story's publication (else its version's creation, else its last change); a Reference's arrival in
    the feed (else its source's publication, else its last change)."""
    names = ("feedArrivalAt", "sourcePublishedAt", "updatedAt") if "corpusId" in entry else ("publishedAt", "versionCreatedAt", "updatedAt")
    for name in names:
        found = parse_time(entry.get(name))
        if found is not None:
            return found
    return _EPOCH


def quality(entry: Mapping[str, Any]) -> float:
    stars = entry.get("starRating")
    if stars in STAR_QUALITY:
        return STAR_QUALITY[stars]
    prediction = entry.get("prediction")
    if isinstance(prediction, (int, float)) and not isinstance(prediction, bool):
        return PREDICTION_BASE + PREDICTION_SPAN * min(1.0, max(0.0, float(prediction)))
    return UNRATED_QUALITY


def freshness(entry: Mapping[str, Any], as_of: datetime) -> float:
    age_days = max(0.0, (as_of - moment(entry)).total_seconds() / 86400)
    return RECENCY_FLOOR + (1 - RECENCY_FLOOR) * 0.5 ** (age_days / HALF_LIFE_DAYS)


def score(entry: Mapping[str, Any], as_of: datetime, *, in_fields: bool = False) -> float:
    """The quality score; in a search, ``in_fields`` (every term is in the title-like fields) multiplies it by 1.5."""
    value = quality(entry) * freshness(entry, as_of)
    return value * TITLE_BOOST if in_fields else value


def _seconds(entry: Mapping[str, Any]) -> float:
    return moment(entry).timestamp()


def order(rows: list[tuple[Mapping[str, Any], float]], sort: str) -> list[tuple[Mapping[str, Any], float]]:
    """``rows`` is ``(entry, score)`` pairs. Every order breaks ties the same way (newest, then lineage id), so a page is the same each time."""
    if sort == "quality":
        # Tier 1 (rated 1 or 2 stars) sits below every item with a higher or no rating.
        key = lambda pair: (1 if pair[0].get("starRating") in LOW_STARS else 0, -pair[1], -_seconds(pair[0]), str(pair[0]["lineageId"]))
    elif sort == "recent":
        key = lambda pair: (-_seconds(pair[0]), str(pair[0]["lineageId"]))
    elif sort == "stars":
        key = lambda pair: (pair[0].get("starRating") is None, -(pair[0].get("starRating") or 0), -_seconds(pair[0]), str(pair[0]["lineageId"]))
    elif sort == "prediction":
        key = lambda pair: (pair[0].get("prediction") is None, -(pair[0].get("prediction") or 0.0), -_seconds(pair[0]), str(pair[0]["lineageId"]))
    else:
        raise ValueError(f"Unknown sort {sort!r}.")
    return sorted(rows, key=key)
