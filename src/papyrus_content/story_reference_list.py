"""``stories list`` and ``references list``: one page of rows read from an existing table index, newest first (PPY-27f8fb).

A list names a partition and pages its sort key with the cursor the index returns. It never reads the search document and never scans a table, so it
works on a site that has no search document. A sort or a filter is offered only where one existing index serves it; ranked discovery and filters that
combine several fields belong to ``stories search`` and ``references search``.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from .content_item_lifecycle import is_story_item_type
from .item_stars import item_stars
from .search_document import query as search_query

SEARCH_POINTER = "Ranked or multi-field discovery is `search`."
STORY_LIST_HELP = ("Newest change first. Name nothing for every current Story, --stage for the Stories in one stage, or --type with --status for one kind of Story in one "
                   "status (article#published, post#draft), newest published first. " + SEARCH_POINTER)
REFERENCE_LIST_HELP = ("Newest arrival first. Name nothing for every Reference, --status for the References in one status (newest change first), or --sort prediction for "
                       "the pending References the Cyclotron thinks likeliest to be accepted first. --since keeps the newer ones (not with --sort prediction). " + SEARCH_POINTER)
STORY_INDEX_NAMES = ("itemsByVersionStateForList", "itemsByStageForList", "itemsByTypeStatusForList")
REFERENCE_INDEX_NAMES = ("referencesByNewsroomFeedForList", "referencesByCurationStatusKeyForList", "referencesByFeedStateAndPredictionForList")


def _invalid(message: str, field: str | None = None) -> Exception:
    from .command_runner import InvalidArgument

    return InvalidArgument(message, field=field)


def _is_today(since: str | None) -> bool:
    return bool(since) and str(since).strip().lower() == "today"


def list_time_zone(client: Any, since: str | None, *, hosted: bool) -> str | None:
    """The site's own time zone (its publication.timeZone) for ``--since today``, or None when ``since`` is not ``today`` or the site names no zone.

    The hosted tools function carries the setting in its environment. The command line has none, so it asks the site: ``schedule_settings`` is the site's one read of
    its publication time zone (the source scheduling uses), a single read that touches no table (PPY-5efa87)."""
    if not _is_today(since):
        return None
    if hosted:
        from .today_attention import site_time_zone

        return site_time_zone(os.environ)
    from .story_schedule import call_remote

    return (call_remote(client, "schedule_settings", {}).get("timeZone") or "").strip() or None


def _since_value(since: str | None, time_zone: str | None = None) -> str | None:
    if not since:
        return None
    if _is_today(since):   # the start of the site's day, in the zone `papyrus today` uses (the publication's time zone, else UTC)
        from .today import day_bounds

        return day_bounds(None, time_zone, datetime.now(timezone.utc))["start"]
    moment = search_query.since_moment(str(since), datetime.now(timezone.utc))
    return search_query.iso(moment).replace("Z", ".000Z")


def _page(client: Any, index_name: str, key_value: str, keep: Callable[[Mapping[str, Any]], bool], *, limit: int, next_token: str | None,
          sort_at_least: str | None = None) -> tuple[list[dict[str, Any]], str | None]:
    """Reads the index until ``limit`` rows pass ``keep`` or the partition ends. Each read asks only for the rows still missing, so the page never holds more than
    ``limit`` and the cursor the index returns always sits after the last row read: rows ``keep`` drops (pages, other tenants) never shorten a page."""
    kept: list[dict[str, Any]] = []
    while True:
        rows, next_token = client.index_page_newest_first(index_name, key_value, limit=limit - len(kept), next_token=next_token, sort_at_least=sort_at_least)
        kept.extend(row for row in rows if keep(row))
        if len(kept) >= limit or not next_token:
            return kept, next_token


def _story_is_listed(client: Any):
    tenant = getattr(client, "tenant_id", None)
    return lambda row: (row.get("versionState") in (None, "current") and is_story_item_type(row.get("type")) and (not tenant or row.get("tenantId") in (None, tenant)))


def story_list_page(client: Any, *, stage: str | None, status: str | None, type: str | None, since: str | None, limit: int | None, next_token: str | None,
                    time_zone: str | None = None) -> dict:
    sort_at_least = _since_value(since, time_zone)
    if stage and (type or status):
        raise _invalid(f"Invalid argument: stage. Name a stage alone, or a type with a status. {SEARCH_POINTER}", field="stage")
    if bool(type) != bool(status):
        raise _invalid(f"Invalid argument: {'status' if type else 'type'}. A type and a status come together (article published). {SEARCH_POINTER}",
                       field="status" if type else "type")
    if stage:
        index_name, key_value = "itemsByStageForList", stage
    elif type:
        index_name, key_value = "itemsByTypeStatusForList", f"{type}#{status}"
    else:
        index_name, key_value = "itemsByVersionStateForList", "current"
    rows, token = _page(client, index_name, key_value, _story_is_listed(client), limit=limit or 20, next_token=next_token, sort_at_least=sort_at_least)
    stories = [search_query.story_row({**row, "starRating": item_stars(row), "dek": row.get("deck"), "lineageId": row.get("lineageId")}, 0.0, None) for row in rows]
    return {"stories": [{key: value for key, value in story.items() if key != "score"} for story in stories], "nextToken": token, "sort": "recent", "index": index_name}


def _reference_is_listed(client: Any):
    tenant = getattr(client, "tenant_id", None)
    return lambda row: (row.get("versionState") in (None, "current") and (not tenant or row.get("tenantId") in (None, tenant)))


def _reference_entry(row: Mapping[str, Any]) -> dict[str, Any]:
    prediction = row.get("predictedAcceptProbability")
    return {**row, "section": row.get("curationSectionId"), "type": row.get("medium") or "reference", "starRating": item_stars(row), "summary": row.get("cardSummary"),
            "prediction": float(prediction) if isinstance(prediction, (int, float)) and not isinstance(prediction, bool) else None}


def reference_list_page(client: Any, *, status: str | None, since: str | None, sort: str | None, limit: int | None, next_token: str | None,
                        time_zone: str | None = None) -> dict:
    from .editorial_context import hosted_publication
    from .tenant_knowledge_keys import REFERENCE_FEED_KEY, global_key

    sort = sort or "recent"
    sort_at_least = _since_value(since, time_zone)
    if sort == "prediction":
        if status not in (None, "pending"):
            raise _invalid(f"Invalid argument: status. Sorted by prediction a list holds the pending References. {SEARCH_POINTER}", field="status")
        if since:
            raise _invalid(f"Invalid argument: since. A list sorted by prediction cannot be narrowed by date. {SEARCH_POINTER}", field="since")
        index_name, key_value = "referencesByFeedStateAndPredictionForList", f"{hosted_publication(client)['corpusId']}#unrated"
    elif status:
        index_name, key_value = "referencesByCurationStatusKeyForList", f"{hosted_publication(client)['corpusId']}#{status}"
    else:
        index_name, key_value = "referencesByNewsroomFeedForList", global_key(REFERENCE_FEED_KEY, getattr(client, "tenant_id", None))
    rows, token = _page(client, index_name, key_value, _reference_is_listed(client), limit=limit or 20, next_token=next_token, sort_at_least=sort_at_least)
    references = [search_query.reference_row(_reference_entry(row), 0.0, None) for row in rows]
    return {"references": [{key: value for key, value in reference.items() if key != "score"} for reference in references], "nextToken": token, "sort": sort,
            "index": index_name}
