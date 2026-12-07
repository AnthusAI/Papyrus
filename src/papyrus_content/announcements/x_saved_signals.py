"""Read one bounded page from the signed-in account's X bookmark feed."""
from __future__ import annotations

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

from ..email_submission import safe_editorial_url
from ..opportunities import NoRedirects
from .opportunity_search import public_page
from .x_account import AnnouncementError

CURSOR = r"[A-Za-z0-9_-]{1,256}"
SCOPE_BY_SOURCE = {"x-bookmarks": "bookmark.read", "x-likes": "like.read"}
PATH_BY_SOURCE = {"x-bookmarks": "bookmarks", "x-likes": "liked_tweets"}


def bookmark_page(account_id: str, token: str, cursor: str | None, count: int = 10, *, source: str = "x-bookmarks") -> dict:
    if not re.fullmatch(r"[0-9]{1,19}", account_id) or not 1 <= count <= 100:
        raise ValueError("Invalid bookmark account or page size.")
    params = {"max_results": count, "expansions": "author_id", "user.fields": "protected,withheld",
              "post.fields": "entities,note_post,withheld"}
    if cursor is not None:
        if not re.fullmatch(CURSOR, cursor):
            raise ValueError("Invalid bookmark cursor.")
        params["pagination_token"] = cursor
    request = Request(f"https://api.x.com/2/users/{account_id}/{PATH_BY_SOURCE[source]}?{urlencode(params)}",
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    try:
        with build_opener(NoRedirects()).open(request, timeout=10) as response:
            body = response.read(1_000_001)
            if len(body) > 1_000_000:
                raise ValueError("Oversized bookmark response.")
            return json.loads(body)
    except HTTPError as error:
        code = error.code
        error.close()
        if cursor and code in (400, 422):
            raise AnnouncementError("bookmark_cursor_invalid", "X rejected the bookmark continuation.") from None
        raise AnnouncementError("bookmark_read_refused", f"X returned HTTP {code} while reading bookmarks.") from None
    except (URLError, OSError, ValueError):
        raise AnnouncementError("bookmark_read_failed", "X did not return a usable bookmark page.") from None


def read_page(raw: dict, count: int = 10) -> tuple[tuple[str, ...], str | None, int]:
    def urls(entities):
        links = entities.get("urls") if isinstance(entities, dict) else None
        return links if isinstance(links, list) else []

    if not isinstance(raw, dict) or raw.get("errors"):
        raise AnnouncementError("bookmark_read_failed", "X returned incomplete bookmark data.")
    rows = raw.get("data", [])
    if isinstance(rows, list):
        rows = list(rows)
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            note = row.get("note_post") or row.get("note_tweet")
            long_links = urls(note.get("entities")) if isinstance(note, dict) else []
            links = urls(row.get("entities")) + long_links
            rows[index] = {**row, "entities": {"urls": [link for link in links
                                                       if isinstance(link, dict) and not link.get("media_key")]}}
    page, posts, _ = public_page({**raw, "data": rows}, count)
    destinations: dict[str, None] = {}
    for post in page["data"]:
        for entity in post.get("entities", {}).get("urls", []):
            url = safe_editorial_url(entity.get("unwound_url") or entity.get("expanded_url"))
            if url and urlsplit(url).hostname not in {"t.co", "pic.twitter.com"}:
                destinations[url] = None
    cursor = (raw.get("meta") or {}).get("next_token")
    if cursor is not None and (not isinstance(cursor, str) or not re.fullmatch(CURSOR, cursor)):
        raise AnnouncementError("bookmark_cursor_invalid", "X returned an unusable bookmark cursor.")
    return tuple(destinations), cursor, posts
