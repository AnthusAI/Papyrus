"""The newsletter issue operations as a signed-in session asks them (PPY-e490d0).

The console's Newsletter panel asks the site's newsletter service through AppSync operations: ``newsletterIssues``, ``newsletterIssue`` and ``newsletterTestSend`` (``ops_proxy.py`` forwards
each to the ``newsletter`` function with the verified identity). The command line and the hosted tools ask the same three, with the caller's own token, so they do what the person does in
the panel and nothing more: the test copy goes to the address of the account that is signed in, which the service reads from the token and never from the input.
"""
from __future__ import annotations

from typing import Any, Mapping

ISSUES_QUERY = "query NewsletterIssues($input: AWSJSON) { newsletterIssues(input: $input) }"
ISSUE_QUERY = "query NewsletterIssue($input: AWSJSON) { newsletterIssue(input: $input) }"
TEST_SEND_MUTATION = "mutation NewsletterTestSend($input: AWSJSON) { newsletterTestSend(input: $input) }"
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
    if code in ("unavailable", "unknown_operation"):
        return "unavailable", f"{what} is unavailable: this site does not have the newsletter service."
    return "invalid", words or f"{what} was refused: {code}."
