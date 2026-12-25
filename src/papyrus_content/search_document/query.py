"""Filter, search, rank and page the entries of one kind (PPY-388a28). Pure: it reads nothing but the entries it is given."""
from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence

from papyrus_knowledge_query.reference_search import query_terms

from ..content_item_lifecycle import CONTENT_ITEM_STAGES, RETIRED_STAGE
from . import ranking

STORY_SORTS = ("quality", "recent", "stars")
REFERENCE_SORTS = ("quality", "recent", "stars", "prediction")
REFERENCE_STATUSES = ("pending", "accepted", "rejected")
STORY_STAGES = (*CONTENT_ITEM_STAGES, RETIRED_STAGE)
ARCHIVED_STAGES = ("spiked", RETIRED_STAGE)
PREFIX_FROM_LENGTH = 3   # a typed word of three or more letters also matches the start of a longer word (the word index's rule)
SINCE_HELP = "--since takes a date (2026-12-01) or a span (7d, 36h, 2w)."
DATE_ONLY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _invalid(message: str, field: str | None = None) -> Exception:
    from ..command_runner import InvalidArgument

    return InvalidArgument(message, field=field)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def since_moment(value: str, now: datetime) -> datetime:
    """The earliest moment a ``since`` value allows: a span back from ``now`` (7d, 36h, 2w) or a date or time."""
    from ..ideas.digest import parse_window

    try:
        return now - parse_window(value)
    except ValueError:
        pass
    parsed = ranking.parse_time(value) if not DATE_ONLY.fullmatch(value.strip()) else datetime.fromisoformat(value.strip()).replace(tzinfo=timezone.utc)
    if parsed is None:
        raise _invalid(SINCE_HELP, field="since")
    return parsed


def _matches_term(term: str, tokens: str) -> bool:
    return f" {term} " in tokens or (len(term) >= PREFIX_FROM_LENGTH and f" {term}" in tokens)


def _story_passes(entry: Mapping[str, Any], filters: Mapping[str, Any], primary_language: str, cutoff: datetime | None) -> bool:
    stage = filters.get("stage")
    if stage and entry.get("stage") != stage:
        return False
    if not stage and not filters.get("includeArchived") and entry.get("stage") in ARCHIVED_STAGES:
        return False
    if filters.get("status") and str(entry.get("status") or "").casefold() != str(filters["status"]).casefold():
        return False
    if filters.get("type") and entry.get("type") != filters["type"]:
        return False
    if filters.get("section") and entry.get("section") != filters["section"]:
        return False
    if filters.get("minStars") and (entry.get("starRating") or 0) < filters["minStars"]:
        return False
    language = filters.get("language")
    if language is None:
        if entry.get("sourceLineageId") or str(entry.get("language") or "").casefold() not in ("", primary_language.casefold()):
            return False
    elif language != "all" and str(entry.get("language") or "").casefold() != str(language).casefold():
        return False
    return cutoff is None or ranking.moment(entry) >= cutoff


def _reference_passes(entry: Mapping[str, Any], filters: Mapping[str, Any], cutoff: datetime | None) -> bool:
    if filters.get("status") and entry.get("curationStatus") != filters["status"]:
        return False
    if filters.get("section") and entry.get("section") != filters["section"]:
        return False
    if filters.get("minStars") and (entry.get("starRating") or 0) < filters["minStars"]:
        return False
    if filters.get("minPrediction") is not None and (entry.get("prediction") is None or entry["prediction"] < filters["minPrediction"]):
        return False
    return cutoff is None or ranking.moment(entry) >= cutoff


def listable_story(entry: Mapping[str, Any], primary_language: str) -> bool:
    """Whether ``stories search`` with no filter would list the Story: not spiked or retired, an original in the site's main language."""
    return _story_passes(entry, {}, primary_language, None)


def accepted_reference(entry: Mapping[str, Any]) -> bool:
    return _reference_passes(entry, {"status": "accepted"}, None)


def story_row(entry: Mapping[str, Any], score: float, matched: list[str] | None) -> dict[str, Any]:
    row = {"kind": "story", **{name: entry.get(name) for name in ("lineageId", "id", "title", "headline", "dek", "blurb", "slug", "section", "type", "stage",
                                                                     "status", "language", "sourceLineageId", "starRating")},
           "prediction": None, **{name: entry.get(name) for name in ("updatedAt", "publishedAt")}, "score": round(score, 4)}
    from ..story_public_mapping import public_id_of

    row["publicId"] = public_id_of(entry)   # the id in the Story's public address, beside its lineage id (a pinned id shows once the search document is rebuilt)
    if matched is not None:
        row["matchedIn"] = matched
    return row


def reference_row(entry: Mapping[str, Any], score: float, matched: list[str] | None) -> dict[str, Any]:
    row = {"kind": "reference", "lineageId": entry.get("lineageId"), "id": entry.get("id"), "title": entry.get("title"), "sourceUri": entry.get("sourceUri"),
           "summary": entry.get("summary"), "section": entry.get("section"), "type": entry.get("type"), "stage": None, "status": entry.get("curationStatus"),
           "starRating": entry.get("starRating"), "prediction": entry.get("prediction"), "predictionDecidedAt": entry.get("predictionDecidedAt"),
           "arrivedAt": entry.get("feedArrivalAt"), "publishedAt": entry.get("sourcePublishedAt"), "updatedAt": entry.get("updatedAt"),
           "captureState": entry.get("captureState"), "score": round(score, 4)}
    if matched is not None:
        row["matchedIn"] = matched
    return row


def _token(offset: int, as_of: str, digest: str) -> str:
    return base64.urlsafe_b64encode(json.dumps({"v": 1, "o": offset, "a": as_of, "h": digest}, separators=(",", ":")).encode()).decode().rstrip("=")


def _read_token(token: str) -> dict[str, Any]:
    try:
        data = json.loads(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)))
        if data["v"] == 1 and isinstance(data["o"], int) and data["o"] >= 0 and isinstance(data["a"], str) and isinstance(data["h"], str):
            return data
    except (ValueError, KeyError, TypeError):
        pass
    raise _invalid("Invalid argument: nextToken.", field="nextToken")


def discover(entries: Sequence[Mapping[str, Any]], *, kind: str, query: str | None = None, filters: Mapping[str, Any] | None = None, sort: str = "quality",
             limit: int = 20, next_token: str | None = None, as_of: datetime | str | None = None, primary_language: str = "en",
             document_updated_at: str | None = None) -> dict[str, Any]:
    """One page of a list or a search. ``kind`` is ``stories`` or ``references``; ``filters`` are the handler's arguments (``stage``, ``status``,
    ``type``, ``section`` as a resolved id, ``minStars``, ``minPrediction``, ``since``, ``includeArchived``, ``language``)."""
    filters = {name: value for name, value in (filters or {}).items() if value is not None and value is not False}
    sorts = STORY_SORTS if kind == "stories" else REFERENCE_SORTS
    if sort not in sorts:
        raise _invalid(f"Invalid argument: sort. Use {', '.join(sorts)}.", field="sort")
    terms: list[str] = []
    if query is not None:
        terms = query_terms(query)
        if not terms:
            raise _invalid("Give at least one word to search for.", field="query")
    digest = hashlib.sha256(json.dumps([kind, query, filters, sort], sort_keys=True, default=str).encode()).hexdigest()[:16]
    offset = 0
    stamp = ranking.parse_time(as_of) or datetime.now(timezone.utc)
    if next_token:
        token = _read_token(next_token)
        if token["h"] != digest:
            raise _invalid("This next-token belongs to a different list.", field="nextToken")
        offset, stamp = token["o"], ranking.parse_time(token["a"]) or stamp
    cutoff = since_moment(str(filters["since"]), stamp) if filters.get("since") else None
    scored: list[tuple[Mapping[str, Any], float]] = []
    matched_in: dict[str, list[str]] = {}
    for entry in entries:
        if not (_story_passes(entry, filters, primary_language, cutoff) if kind == "stories" else _reference_passes(entry, filters, cutoff)):
            continue
        in_fields = False
        if terms:
            found, in_fields = [], True
            for term in terms:
                if _matches_term(term, entry.get("fieldTokens") or ""):
                    found.append("title")
                elif _matches_term(term, entry.get("textTokens") or ""):
                    found.append("text")
                    in_fields = False
                else:
                    break
            else:
                matched_in[entry["lineageId"]] = [name for name in ("title", "text") if name in found]
            if entry["lineageId"] not in matched_in:
                continue
        scored.append((entry, ranking.score(entry, stamp, in_fields=in_fields)))
    ranked = ranking.order(scored, sort)
    build = story_row if kind == "stories" else reference_row
    page = ranked[offset:offset + limit]
    total = len(ranked)
    shown = {name: value for name, value in filters.items()}
    if kind == "stories":
        shown["language"] = filters.get("language") or primary_language
        shown["originalsOnly"] = filters.get("language") is None
    return {kind: [build(entry, value, matched_in.get(entry["lineageId"]) if terms else None) for entry, value in page],
            "total": total, "nextToken": _token(offset + limit, iso(stamp), digest) if offset + limit < total else None,
            "sort": sort, "asOf": iso(stamp), "filters": shown, "documentUpdatedAt": document_updated_at}
