"""The two X calls an X news monitor makes, inside the existing connection boundary (the announcements function); a token never leaves it (PPY-596f35).

``news_search`` is GET /2/news/search and ``personalized_trends`` is GET /2/users/personalized_trends. ``x_news_read`` is the connection function's ``x-news-read`` task: it
checks the connected account, makes one call with its token and returns only the stories or trend names. A refusal from X comes back with X's own reason, in plain words, and
nothing is retried or replaced by another call.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from ..opportunities import NoRedirects
from .x_account import AnnouncementError

API = "https://api.x.com/2"
NEWS_FIELDS = "id,name,summary,hook,category,contexts,keywords,cluster_posts_results,disclaimer,updated_at"
REQUIRED_SCOPES = {"tweet.read", "users.read"}
MAX_BODY = 2_000_000


def _reason(error: HTTPError) -> str:
    """What X said, in a sentence: its ``detail`` (or ``title``, or error message), never a token or a header."""
    try:
        body = json.loads(error.read(20_000) or b"{}")
    except (ValueError, OSError):
        body = {}
    if isinstance(body, dict):
        for key in ("detail", "title", "error_description", "error", "message"):
            if isinstance(body.get(key), str) and body[key].strip():
                return " ".join(body[key].split())[:300]
        errors = body.get("errors")
        if isinstance(errors, list) and errors and isinstance(errors[0], dict) and errors[0].get("message"):
            return " ".join(str(errors[0]["message"]).split())[:300]
    return "X gave no reason."


def _get(path: str, params: dict, token: str, what: str) -> Any:
    request = Request(f"{API}/{path}" + (f"?{urlencode(params)}" if params else ""), method="GET",
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    try:
        with build_opener(NoRedirects()).open(request, timeout=20) as response:
            body = response.read(MAX_BODY + 1)
            if len(body) > MAX_BODY:
                raise ValueError("oversized")
            return json.loads(body)
    except HTTPError as error:
        status, reason = error.code, _reason(error)
        error.close()
        code = {401: "x_news_not_authorized", 402: "x_news_billing", 403: "x_news_forbidden", 429: "x_news_rate_limited"}.get(status, "x_news_refused")
        raise AnnouncementError(code, f"X refused the {what} (HTTP {status}): {reason} Nothing was retried.") from None
    except (URLError, OSError, ValueError):
        raise AnnouncementError("x_news_unreachable", f"X did not return a usable answer to the {what}. Nothing was retried.") from None


def news_search(query: str, max_results: int, max_age_hours: int, token: str) -> list[dict]:
    if not 1 <= len(query) <= 2048 or not 1 <= max_results <= 100 or not 1 <= max_age_hours <= 720:
        raise AnnouncementError("x_news_invalid", "A news search needs a query of 1 to 2048 characters, 1 to 100 results and a window of 1 to 720 hours.")
    page = _get("news/search", {"query": query, "max_results": max_results, "max_age_hours": max_age_hours, "news.fields": NEWS_FIELDS}, token, "news search")
    if not isinstance(page, dict) or (page.get("errors") and not page.get("data")):
        raise AnnouncementError("x_news_bad_response", "X returned an error in place of news stories. Nothing was retried.")
    rows = page.get("data") or []
    if not isinstance(rows, list):
        raise AnnouncementError("x_news_bad_response", "X returned news in a shape this monitor does not read. Nothing was retried.")
    return [row for row in rows if isinstance(row, dict)]


def personalized_trends(token: str) -> list[dict]:
    page = _get("users/personalized_trends", {}, token, "personalized trends request (it needs an X Premium account)")
    rows = page.get("data") if isinstance(page, dict) else None
    if not isinstance(rows, list):
        raise AnnouncementError("x_news_bad_response", "X returned trends in a shape this monitor does not read. Nothing was retried.")
    return [{"trend_name": row["trend_name"], "tweet_count": row.get("tweet_count")} for row in rows if isinstance(row, dict) and isinstance(row.get("trend_name"), str)]


def x_news_read(event: dict, accounts: Any, *, search: Callable = news_search, trends: Callable = personalized_trends) -> dict:
    """The connection function's ``x-news-read`` task: ``{"task", "siteId", "accountId", "call": "news"|"trends", "query", "maxResults", "windowHours"}``."""
    account, call = event.get("accountId"), event.get("call")
    if (event.get("siteId") != accounts.site_id or call not in ("news", "trends") or not isinstance(account, str) or not re.fullmatch(r"[0-9]{1,19}", account)
            or any(key in event for key in ("identity", "fieldName", "arguments", "token"))):
        return {"error": "forbidden", "message": "This connection cannot read that X news source."}
    connection = accounts.connection.get() or {}
    if connection.get("accountId") != account or connection.get("status") != "connected" or not REQUIRED_SCOPES <= set(connection.get("scopes") or ()):
        return {"error": "x_connection_changed", "message": "The X account is not connected with permission to read posts and users."}
    try:
        token = accounts.access_token(expected_account_id=account)
    except AnnouncementError:
        return {"error": "x_read_unavailable", "message": "The X connection could not be refreshed for this read."}
    try:
        if call == "trends":
            return {"trends": trends(token)}
        return {"stories": search(str(event.get("query") or ""), event.get("maxResults"), event.get("windowHours"), token)}
    except AnnouncementError as error:
        return {"error": error.code, "message": error.message}
