"""Read saved X links inside the existing connection boundary; never export tokens."""
from __future__ import annotations

from .x_account import AnnouncementError
from .x_saved_signals import SCOPE_BY_SOURCE, bookmark_page, read_page


def saved_reference_read(event, accounts, *, fetch=bookmark_page):
    source, account = event.get("source"), event.get("accountId")
    required = SCOPE_BY_SOURCE.get(source) if isinstance(source, str) else None
    if (not required or event.get("siteId") != accounts.site_id
            or any(key in event for key in ("identity", "fieldName", "arguments"))):
        return {"error": "forbidden", "message": "This connection cannot read that X source."}

    def consent():
        connection = accounts.connection.get() or {}
        if (connection.get("accountId") != account or connection.get("status") != "connected"
                or not {required, "tweet.read", "users.read"} <= set(connection.get("scopes") or ())):
            return None
        return connection.get("connectedAt")

    grant = consent()
    if "consentId" not in event:
        return {"consentId": grant}
    if not grant or event["consentId"] != grant:
        return {"error": "x_connection_changed", "message": "The X permission or account changed."}
    try:
        token = accounts.access_token(expected_account_id=account)
        if consent() != grant:
            return {"error": "x_connection_changed", "message": "The X permission or account changed."}
        urls, cursor, posts = read_page(fetch(account, token, event.get("cursor"), source=source))
        return {"urls": list(urls), "nextCursor": cursor, "postsRead": posts}
    except AnnouncementError as error:
        # Only provider read errors are already sanitized. OAuth refresh errors
        # from the shared writer can include provider details: don't relay them.
        if error.code.startswith("bookmark_"):
            return {"error": error.code, "message": error.message}
        return {"error": "x_read_unavailable", "message": "The X connection could not be refreshed for this read."}
