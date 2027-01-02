"""The roundup issue commands as a signed-in session runs them (PPY-e490d0).

``issues list`` and ``issues show`` read the announcement records on any site (``announcements/roundup_issues.py``). ``deliveries test-send`` asks the site's mailer through AppSync, with the
caller's own token: ``notificationsTestSend`` on a site that sends through the ``notifications`` plugin (``notifications/ops_proxy.py``), or, where the schema has only the older
``newsletter`` plugin, its ``newsletterTestSend`` (``newsletter/ops_proxy.py``). The test copy goes to the address of the account that is signed in, which the service reads from the verified
token claims and never from the input.
"""
from __future__ import annotations

from typing import Any, Mapping

TEST_SEND_MUTATION = "mutation NotificationsTestSend($input: AWSJSON) { notificationsTestSend(input: $input) }"
NEWSLETTER_TEST_SEND_MUTATION = "mutation NewsletterTestSend($input: AWSJSON) { newsletterTestSend(input: $input) }"
DEFAULT_LIMIT = 50
NO_CONSOLE = "The console address of this site is not known, so there is no link: pass --console-url or set PAPYRUS_CONSOLE_URL."


def issue_row(issue: Mapping[str, Any], base: str | None) -> dict[str, Any]:
    """One issue as the commands show it: its id, list, status, times and counts, and its console link (the Delivery's draft editor) when the console's address is known."""
    from ..console_links import delivery_url

    row = {"id": issue["issueId"], "list": issue.get("listId") or "", "status": issue.get("status") or ""}
    for name in ("listName", "subject", "sendAt", "sentAt", "counts", "note", "approvedBy", "approvedAt", "editedSinceApproval", "archiveUrl"):
        if issue.get(name) not in (None, ""):
            row[name] = issue[name]
    row["console"] = delivery_url(base, str(issue["issueId"])) if base else None
    return row


def refusal_words(answer: Mapping[str, Any], what: str) -> tuple[str, str]:
    """``(kind, words)`` for a service answer of ``{ok: false, error, message}``: ``kind`` is forbidden, not_found or invalid, and the words are the service's own, or ours when it gave none."""
    code = str(answer.get("error") or "unavailable")
    words = str(answer.get("message") or "")
    if code == "forbidden":
        return "forbidden", f"{what} is for editors and admins."
    if code == "not_found":
        return "not_found", words or "No such issue."
    if code == "sender_failed":
        return "unavailable", words or f"{what} failed: the site's sending function crashed."
    if code in ("unavailable", "unknown_operation"):
        return "unavailable", words or f"{what} is unavailable: this site has neither the notifications nor the newsletter plugin."
    return "invalid", words or f"{what} was refused: {code}."
