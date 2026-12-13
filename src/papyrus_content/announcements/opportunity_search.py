"""One explicitly requested X search using the dedicated site's existing OAuth connection."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from .. import spend_ledger
from ..actor_identity import credential_is_signed_in_cli
from ..opportunities import NoRedirects
from ..tenant_context import TenantContextRefusal, build_tenant_context
from . import budget
from .x_account import CONNECTED, AnnouncementError


GRANT_SUBJECT = "opportunityCliGrantSubject"
#: A Reference is searched for only while it is recent: accepted within this many days, and rated at least this many stars (PPY-676294).
RECENT_REFERENCE_DAYS = 30
MIN_REFERENCE_STARS = 4
REQUEST_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
CLI_KEYS = {"query", "maxResults", "referenceId", "requestId"}


def authorize(identity: Mapping[str, Any], person: bool, settings: Any = None) -> Mapping[str, Any] | None:
    """Who may spend the site's search allowance. A person in the newsroom, always. A signed-in command-line session only when an admin granted it from the newsroom
    (``opportunities.allowCliSearch``, bound to that admin's own subject and revoked by turning it off), on the site's separate CLI app client, as an editor or admin of this
    site. A CLI token is never a person: the grant names one subject, and the settings document read here is the one the search then uses. An agent's hosted-tool session
    (a different app client) and every other credential is refused."""
    subject = identity.get("sub")
    if not isinstance(subject, str) or not subject or identity.get("userArn"):
        raise AnnouncementError("person_only", "Use the newsroom, or a command-line session an admin granted X search access.")
    try:
        tenant = build_tenant_context(identity)
    except TenantContextRefusal:
        raise AnnouncementError("forbidden", "This credential cannot search for this site.") from None
    if tenant.mode != "dedicated" or not tenant.tenant_id:
        raise AnnouncementError("not_configured", "Search needs a dedicated site with a configured tenant and spend ledger.")
    if person:
        return None
    if settings is None or not credential_is_signed_in_cli(identity) or not {"editor", "admin"}.intersection(tenant.roles):
        raise AnnouncementError("person_only", "Use the newsroom, or a command-line session an admin granted X search access.")
    document = settings.read()
    if not (document.get("opportunities", {}).get("allowCliSearch") is True and document.get(GRANT_SUBJECT) == subject):
        raise AnnouncementError("search_cli_not_granted", "A newsroom admin must grant X search to their own signed-in command line first (Administration, Announcements).")
    return document


def amount(value: Any, label: str) -> Decimal:
    try:
        if not isinstance(value, (int, float, str, Decimal)) or isinstance(value, bool):
            raise ValueError()
        result = Decimal(str(value))
        if not result.is_finite() or result <= 0 or result >= Decimal(10**12) or result.as_tuple().exponent < -6:
            raise ValueError()
        return result
    except (ValueError, InvalidOperation):
        raise AnnouncementError("search_price_invalid", f"{label} must be a positive dollar amount with at most six decimal places.") from None


def validated_settings(value: Any) -> dict:
    if value is None:
        return {"enabled": False, "budget": None, "postPrice": None, "userPrice": None}
    if not isinstance(value, dict) or set(value) - {"enabled", "budget", "postPrice", "userPrice", "allowCliSearch"} or not isinstance(value.get("enabled"), bool):
        raise AnnouncementError("search_settings_invalid", "Search settings must specify whether search is enabled.")
    if "allowCliSearch" in value and type(value["allowCliSearch"]) is not bool:
        raise AnnouncementError("search_settings_invalid", "Command-line search access is on or off.")
    normalized = {"enabled": value["enabled"], "budget": None, "postPrice": None, "userPrice": None}
    for field, label in (("budget", "The search budget"), ("postPrice", "The X post-read price"), ("userPrice", "The X user-read price")):
        if value.get(field) is not None or value["enabled"]:
            normalized[field] = str(amount(value.get(field), label))
    if "allowCliSearch" in value:
        normalized["allowCliSearch"] = value["enabled"] and value["allowCliSearch"]
    return normalized


def x_page(query: str, count: int, token: str) -> Any:
    params = urlencode({"query": query, "max_results": count, "expansions": "author_id",
                        "user.fields": "protected,withheld", "post.fields": "author_id,conversation_id,created_at,entities,withheld"})
    request = Request(f"https://api.x.com/2/tweets/search/recent?{params}", method="GET",
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    try:
        with build_opener(NoRedirects()).open(request, timeout=10) as response:
            return json.load(response)
    except HTTPError as error:
        error.close()
        code, message = {
            400: ("search_provider_query", "X did not accept the query."),
            401: ("search_permission", "X did not authorize the connected account."),
            402: ("search_provider_billing", "X declined the search for billing."),
            403: ("search_permission", "X did not allow the connected account to search."),
            429: ("search_provider_rate_limited", "X is rate limiting searches."),
        }.get(error.code, ("search_refused", "X refused the search."))
        raise AnnouncementError(code, f"{message} No retry was sent.") from None
    except (URLError, OSError, ValueError):
        raise AnnouncementError("search_unreachable", "X search did not return a usable response. No retry was sent.") from None


def _id(value: Any) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9]{1,20}", value))


def public_page(page: Any, count: int) -> tuple[dict, int, int]:
    if not isinstance(page, dict) or page.get("errors"):
        raise AnnouncementError("search_bad_response", "X search returned an error. No retry was sent.")
    posts = page.get("data", [])
    includes = page.get("includes", {})
    users = includes.get("users", []) if isinstance(includes, dict) else None
    if not isinstance(posts, list) or not isinstance(users, list) or len(posts) > count or len(users) > count:
        raise AnnouncementError("search_bad_response", "X search returned an unexpected page. No retry was sent.")
    public = {u["id"] for u in users if isinstance(u, dict) and _id(u.get("id")) and u.get("protected") is False and not u.get("withheld")}
    blocked = {u["id"] for u in users if isinstance(u, dict) and _id(u.get("id")) and (u.get("protected") is not False or u.get("withheld"))}
    public -= blocked
    allowed = []
    for post in posts:
        if not isinstance(post, dict) or not _id(post.get("id")) or post.get("withheld") or not isinstance(post.get("text"), str):
            continue
        author = post.get("author_id")
        if not _id(author) or author not in public:
            continue
        # Do not return full post/author records or expansions, only the matcher input.
        row = {key: post[key] for key in ("id", "text") }
        if _id(post.get("conversation_id")):
            row["conversation_id"] = post["conversation_id"]
        if isinstance(post.get("created_at"), str):
            row["created_at"] = post["created_at"]
        entities = post.get("entities")
        urls = entities.get("urls") if isinstance(entities, dict) else None
        if isinstance(urls, list):
            row["entities"] = {"urls": [
                {key: url[key] for key in ("expanded_url", "unwound_url") if isinstance(url.get(key), str)}
                for url in urls if isinstance(url, dict)
            ]}
        allowed.append(row)
    meta = page.get("meta")
    # Never send an opaque provider cursor through the frontend or keep post/user text server-side.
    return {"data": allowed, "meta": {"result_count": len(allowed), "more_available": bool(meta.get("next_token")) if isinstance(meta, dict) else False}}, len(posts), len(users)


def validated_query(payload: dict) -> tuple[str, int]:
    if set(payload) != {"query", "maxResults"}:
        raise AnnouncementError("search_invalid_input", "Search input is only a query and maxResults.")
    query, count = payload["query"], payload["maxResults"]
    if not isinstance(query, str) or not query.strip() or len(query) > 4096 or type(count) is not int or not 10 <= count <= 100:
        raise AnnouncementError("search_invalid_input", "Enter an X query and a result limit between 10 and 100.")
    return query.strip(), count


def cli_request(payload: dict) -> tuple[dict, str, str]:
    """A command-line search is one query for one Reference, with the caller's own request id: ``(the search input, the Reference id, the request id)``. The id is what makes
    a repeat of the same request harmless (it is admitted once), so it is required here and is a UUID."""
    if set(payload) != CLI_KEYS:
        raise AnnouncementError("search_invalid_input", "A command-line search is a query, a result limit, one Reference and a request id.")
    request_id = payload["requestId"]
    if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
        raise AnnouncementError("search_invalid_input", "The request id is a UUID.")
    return {"query": payload["query"], "maxResults": payload["maxResults"]}, payload["referenceId"], request_id


def check_reference(row: Mapping[str, Any], now: datetime) -> None:
    """The Reference a search is for: accepted (the caller already checked), rated four or five stars, and accepted recently."""
    stars = row.get("starRating")
    accepted = row.get("curationStatusUpdatedAt")
    try:
        when = datetime.fromisoformat(accepted.replace("Z", "+00:00")) if isinstance(accepted, str) else None
    except ValueError:
        when = None
    if type(stars) is not int and not (isinstance(stars, Decimal) and stars == int(stars)):
        stars = None
    if stars is None or int(stars) < MIN_REFERENCE_STARS or when is None or now - when.astimezone(timezone.utc) > timedelta(days=RECENT_REFERENCE_DAYS):
        raise AnnouncementError("opportunity_reference_unavailable",
                                f"Search for an accepted Reference rated {MIN_REFERENCE_STARS} or {MIN_REFERENCE_STARS + 1} stars and accepted in the last {RECENT_REFERENCE_DAYS} days.")


def search(payload: dict, accounts: Any, settings: Any, ledger_factory: Any, *, fetch=x_page,
           clock=lambda: datetime.now(timezone.utc), on_reserved=lambda _amount: None, authorized_settings: Mapping[str, Any] | None = None) -> dict:
    query, count = validated_query(payload)
    document = settings.read() if authorized_settings is None else authorized_settings
    options = validated_settings(document.get("opportunities"))
    if not options["enabled"]:
        raise AnnouncementError("search_disabled", "X opportunity searches are off until an admin enables them.")
    start_day = document.get("billingCycleDay")
    if ledger_factory is None or type(start_day) is not int or not 1 <= start_day <= 31:
        raise AnnouncementError("search_not_configured", "An X billing cycle and site spend ledger are required before searching.")
    post_price = amount(options["postPrice"], "The X post-read price")
    user_price = amount(options["userPrice"], "The X user-read price")
    cap = amount(options["budget"], "The search budget")
    worst_case = (post_price + user_price) * count
    status = accounts.status()
    account = status.get("accountId")
    if status.get("connection") != CONNECTED or not _id(account) or not {"tweet.read", "users.read"}.issubset(status.get("scopes", [])):
        raise AnnouncementError("search_connection_unavailable", "This site needs a connected X account with post and user read permissions.")
    moment = clock()
    try:
        reserved = ledger_factory().reserve_search(account, budget.cycle_start(moment, start_day), worst_case, cap, moment)
    except spend_ledger.SpendError:
        raise AnnouncementError("search_ledger_unavailable", "The site could not reserve the X search budget. Nothing was searched.") from None
    if reserved is None:
        raise AnnouncementError("search_budget_exhausted", "This search would exceed the site's X read budget. Nothing was searched.")
    on_reserved(str(worst_case))
    try:
        token = accounts.access_token(expected_account_id=account)
    except AnnouncementError:
        raise AnnouncementError("search_connection_unavailable", "The existing X connection could not authorize the search.") from None
    page, posts, users = public_page(fetch(query.strip(), count, token), count)
    return {"capture": {query.strip(): page}, "receipt": {
        "postsReturnedByX": posts, "usersReturnedByX": users, "publicPosts": len(page["data"]),
        "reservedUsd": str(worst_case), "reservedThisCycleUsd": reserved,
        "estimatedUsd": str(posts * post_price + users * user_price),
    }}
