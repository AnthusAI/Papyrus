"""One public X post read through the site's connected X account, for a card in a Story (``::tweet``, docs/embedded-posts.md).

``x_post_read`` is the connection function's ``x-post-read`` task. It is the paid way to a post, used when X's keyless embed service refuses or gives only the
start of a long post. The connection's token never leaves this function: the answer holds the post in the shape the keyless service uses, so a snapshot is
made in one way. A site with no connected X account answers ``x_not_connected`` and embeds work as they do without this module.

The most a read can cost (one post and its author) is reserved in the spend ledger before X is asked, against an allowance of its own (``embeddedPosts`` in
the announcement settings), so embeds never use up what the site may spend on announcing its Stories. X is asked once; nothing is retried.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from .. import spend_ledger
from ..opportunities import NoRedirects
from .budget import cycle_start
from .opportunity_search import amount
from .x_account import CONNECTED, AnnouncementError

TASK = "x-post-read"
POST_ID = re.compile(r"[0-9]{1,20}")
REQUIRED_SCOPES = frozenset({"tweet.read", "users.read"})
MAXIMUM_BODY_BYTES = 1_000_000
CALENDAR_MONTH_START_DAY = 1
PICTURE_LINK_PREFIXES = ("pic.x.com/", "pic.twitter.com/")
READ_FIELDS = {
    "expansions": "author_id,attachments.media_keys",
    "post.fields": "attachments,created_at,entities,lang,note_post,withheld",
    "user.fields": "profile_image_url,protected,withheld",
    "media.fields": "alt_text,preview_image_url,type,url",
}
REFUSAL_BY_STATUS = {
    401: ("x_post_not_authorized", "X did not authorize the connected account"),
    402: ("x_post_billing", "X declined the read for billing"),
    403: ("x_post_forbidden", "X did not allow the connected account to read the post"),
    404: ("x_post_unavailable", "the post is deleted, protected or not available"),
    429: ("x_post_rate_limited", "X is rate limiting the connected account"),
}


def allowance(settings: Mapping[str, Any]) -> dict[str, str]:
    """The checked ``embeddedPosts`` settings: the allowance for one billing cycle and the two prices, each a dollar amount."""
    value = settings.get("embeddedPosts")
    if not isinstance(value, dict) or set(value) != {"budget", "postPrice", "userPrice"}:
        raise AnnouncementError("embedded_posts_settings_invalid", "The embedded post settings are a budget, a post price and a user price.")
    return {
        "budget": str(amount(value["budget"], "The embedded post budget")),
        "postPrice": str(amount(value["postPrice"], "The X post-read price")),
        "userPrice": str(amount(value["userPrice"], "The X user-read price")),
    }


def fetch_post(post_id: str, token: str) -> Any:
    request = Request(f"https://api.x.com/2/tweets/{post_id}?{urlencode(READ_FIELDS)}", method="GET",
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    try:
        with build_opener(NoRedirects()).open(request, timeout=10) as response:
            body = response.read(MAXIMUM_BODY_BYTES + 1)
            if len(body) > MAXIMUM_BODY_BYTES:
                raise ValueError("oversized")
            return json.loads(body)
    except HTTPError as error:
        status = error.code
        error.close()
        code, message = REFUSAL_BY_STATUS.get(status, ("x_post_refused", f"X answered {status} for the post"))
        raise AnnouncementError(code, message) from None
    except (URLError, OSError, ValueError):
        raise AnnouncementError("x_post_unreachable", "X did not return a usable answer for the post") from None


def _rows(value: Any) -> list[dict]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _links(*entities: Any) -> list[dict[str, str]]:
    """Each shortened link with the address to show for it; the link X adds for the post's own pictures shows as nothing."""
    links = []
    for link in (link for holder in entities if isinstance(holder, dict) for link in _rows(holder.get("urls"))):
        if not link.get("url"):
            continue
        shown = str(link.get("display_url") or link.get("expanded_url") or "")
        is_own_picture = bool(link.get("media_key")) or shown.startswith(PICTURE_LINK_PREFIXES)
        links.append({"url": str(link["url"]), "display_url": "" if is_own_picture else shown})
    return links


def as_syndicated_post(answer: Any, post_id: str) -> dict:
    """X's answer in the shape of its keyless embed service. A protected or withheld post is refused even when the connected account may read it."""
    unavailable = AnnouncementError("x_post_unavailable", "the post is deleted, protected or not available")
    post = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(post, dict) or str(post.get("id")) != post_id:
        raise unavailable
    includes = answer.get("includes") if isinstance(answer.get("includes"), dict) else {}
    author = next((user for user in _rows(includes.get("users")) if user.get("id") == post.get("author_id")), None)
    if author is None or author.get("protected") is not False or author.get("withheld") or post.get("withheld"):
        raise unavailable
    long_form = post.get("note_post") or post.get("note_tweet")
    long_form = long_form if isinstance(long_form, dict) and long_form.get("text") else {}
    text = str(long_form.get("text") or post.get("text") or "")
    if not text:
        raise unavailable
    media_by_key = {media.get("media_key"): media for media in _rows(includes.get("media"))}
    attachments = post.get("attachments") if isinstance(post.get("attachments"), dict) else {}
    pictures = []
    for media in (media_by_key.get(key) for key in attachments.get("media_keys") or []):
        address = media and (media.get("url") if media.get("type") == "photo" else media.get("preview_image_url"))
        if address:
            pictures.append({"media_url_https": address, "type": media.get("type"), "ext_alt_text": media.get("alt_text")})
    return {
        "text": text,
        "lang": post.get("lang"),
        "created_at": post.get("created_at"),
        "entities": {"urls": _links(long_form.get("entities"), post.get("entities"))},
        "user": {"name": author.get("name"), "screen_name": author.get("username"), "profile_image_url_https": author.get("profile_image_url")},
        "mediaDetails": pictures,
    }


def _read(event: Mapping[str, Any], accounts: Any, settings: Any, ledger_factory: Callable[[], Any], fetch: Callable[[str, str], Any], clock: Callable[[], datetime]) -> dict:
    connection = accounts.connection.get() or {}
    account = connection.get("accountId")
    if not account or connection.get("status") != CONNECTED:
        raise AnnouncementError("x_not_connected", "the site has no connected X account")
    if not REQUIRED_SCOPES <= set(connection.get("scopes") or ()):
        raise AnnouncementError("x_permission_missing", "the connected X account has no permission to read posts and users")
    document = settings.read()
    allowed = allowance(document)
    most_it_can_cost = amount(allowed["postPrice"], "The X post-read price") + amount(allowed["userPrice"], "The X user-read price")
    moment = clock()
    billing_cycle = cycle_start(moment, document.get("billingCycleDay") or CALENDAR_MONTH_START_DAY)
    try:
        reserved = ledger_factory().reserve_search(account, billing_cycle, most_it_can_cost, amount(allowed["budget"], "The embedded post budget"), moment, purpose="embeds")
    except spend_ledger.SpendError:
        raise AnnouncementError("x_post_ledger_unavailable", "the site could not count the cost of the read, so X was not asked") from None
    if reserved is None:
        raise AnnouncementError("x_post_budget_reached", "the site's allowance for embedded X posts is used up for this billing cycle, so X was not asked")
    try:
        token = accounts.access_token(expected_account_id=account)
    except AnnouncementError:
        raise AnnouncementError("x_read_unavailable", "the site's X connection could not be refreshed") from None
    return {"post": as_syndicated_post(fetch(event["postId"], token), event["postId"])}


def x_post_read(event: Mapping[str, Any], accounts: Any, settings: Any, ledger_factory: Callable[[], Any], *, fetch: Callable[[str, str], Any] = fetch_post,
                clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> dict:
    """``{"task": "x-post-read", "postId"}`` answered with ``{"post"}``, or with ``{"error", "message"}`` in words a save can repeat."""
    post_id = event.get("postId")
    if set(event) != {"task", "postId"} or not isinstance(post_id, str) or not POST_ID.fullmatch(post_id):
        return {"error": "forbidden", "message": "this connection reads one X post by its id"}
    try:
        return _read(event, accounts, settings, ledger_factory, fetch, clock)
    except AnnouncementError as error:
        return {"error": error.code, "message": error.message}
