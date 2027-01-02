"""What synthesis reads besides the digest: the site's mission and policy, its sections, and its recent and in-flight stories."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

from ..content_item_lifecycle import is_story_item_type
from ..newsroom_doctrine import DOCTRINE_DEFINITION_BY_KIND
from ..section_ids import is_type_shaped
from ..tenancy import rows_for_tenant
from ..tenant_knowledge_keys import is_corpus_id
from .digest import corpus_key, parse_time

IN_FLIGHT_STATUSES = {"draft", "review", "in_review", "scheduled"}
STORY_FIELDS = "id lineageId versionState type status stage section title deck headline publishedAt updatedAt tenantId"
STORIES_QUERY = f"""
query ListStories($limit: Int, $nextToken: String) {{
  listItems(limit: $limit, nextToken: $nextToken) {{
    items {{ {STORY_FIELDS} }}
    nextToken
  }}
}}
"""


def hosted_corpora(client: Any) -> list[dict[str, Any]]:
    return [row for row in client.list_records("KnowledgeCorpus") if is_corpus_id(str(row.get("id") or ""))]


def corpus_ids_for(corpora: list[dict[str, Any]], publication: str) -> list[str]:
    """The corpus ids of the asked-for publication; an operator error that lists the real keys when none matches."""
    matching = [row["id"] for row in corpora if corpus_key(row["id"]) == publication]
    if not matching:
        keys = ", ".join(sorted(corpus_key(row["id"]) for row in corpora)) or "none"
        raise ValueError(f"This backend has no publication {publication!r}. Its knowledge corpora are: {keys}.")
    return matching


def _text(record: dict[str, Any]) -> str:
    if record.get("bodyMarkus"):
        return str(record["bodyMarkus"]).strip()
    body = record.get("body") or []
    if isinstance(body, str):
        return body.strip()
    return "\n\n".join(str(part).strip() for part in body if str(part).strip())


def doctrine_texts(client: Any) -> dict[str, str | None]:
    """The current private mission and policy, or None for a kind the site has not written."""
    found: dict[str, str | None] = {}
    for kind, definition in DOCTRINE_DEFINITION_BY_KIND.items():
        rows = [
            row for row in client.list_by_index("itemBySlug", definition["slug"])
            if row.get("type") == "doctrine" and row.get("status") == "private" and row.get("versionState") == "current"
        ]
        found[kind] = _text(rows[0]) or None if rows else None
    return found


def list_stories(client: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    token = None
    while True:
        page = client.graphql(STORIES_QUERY, {"limit": 100, "nextToken": token}).get("listItems") or {}
        items.extend(row for row in page.get("items") or [] if row)
        token = page.get("nextToken")
        if not token:
            break
    return rows_for_tenant("Item", getattr(client, "tenant_id", None), items)


def current_story_rows(client: Any) -> list[dict[str, Any]]:
    """The current version of every story, from the version-state index: the rows ``list_stories`` reads out of the whole Item table and its callers keep."""
    rows: list[dict[str, Any]] = []
    token = None
    while True:
        page, token = client.index_page_newest_first("itemsByVersionStateForList", "current", limit=100, next_token=token)
        rows.extend(page)
        if not token:
            return rows_for_tenant("Item", getattr(client, "tenant_id", None), rows)


def story_entry(row: dict[str, Any]) -> dict[str, Any]:
    published = row.get("status") == "published"
    moment = row.get("publishedAt") if published else row.get("updatedAt")
    return {
        "id": row.get("lineageId") or row["id"],
        "title": str(row.get("title") or row.get("headline") or "").strip(),
        "summary": str(row.get("deck") or "").strip() or None,
        "section": row.get("section"),
        "state": "published" if published else (row.get("stage") or row.get("status") or "draft"),
        "date": (moment or "")[:10] or None,
    }


def sections_for(client: Any, stories: list[dict[str, Any]]) -> list[dict[str, str]]:
    """The site's enabled newsroom sections; a site with none uses the sections its stories already sit in."""
    rows = [row for row in client.list_records("NewsroomSection") if row.get("enabled") is not False]
    if rows:
        return sorted(({"id": row["id"], "title": str(row.get("title") or row["id"])} for row in rows), key=lambda row: row["title"])
    names = sorted({str(story["section"]) for story in stories if story.get("section") and not is_type_shaped(story["section"], "article")})
    return [{"id": name, "title": name} for name in names]


def load_context(client: Any, *, now: datetime, story_days: int | None = None, story_rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """``story_rows`` are the site's story rows when the caller has read them already (``current_story_rows``)."""
    rows = [row for row in (list_stories(client) if story_rows is None else story_rows) if row.get("versionState") == "current" and is_story_item_type(row.get("type"))]
    all_stories = [story_entry(row) for row in rows]
    cutoff = None if story_days is None else now - timedelta(days=story_days)
    stories = [
        story for story in all_stories
        if story["title"]
        and (cutoff is None or story["state"] != "published" or (parse_time(story["date"]) or cutoff) >= cutoff)
    ]
    stories.sort(key=lambda story: (story["date"] or "", story["title"]), reverse=True)
    doctrine = doctrine_texts(client)
    dates = [moment for story in stories for moment in [parse_time(story["date"])] if moment is not None]
    window_days = story_days if story_days is not None else (max(1, math.ceil((now - min(dates)).total_seconds() / 86400)) if dates else None)
    return {
        "mission": doctrine.get("mission"),
        "policy": doctrine.get("policy"),
        "sections": sections_for(client, all_stories),
        "stories": stories,
        "storyDays": window_days,
    }
