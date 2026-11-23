"""A paid X read on the signed-in lane; no X token ever reaches this process."""
from __future__ import annotations

import argparse
import json
import re
import sys
from typing import TextIO

from ..graphql_authoring import GraphQLRequestError, create_authoring_client
from ..operator_errors import OperatorError
from ..site_selection import choose
from ..user_auth_mode import user_auth_requested
from .actions import PAID_SEARCH

DOCUMENT = "mutation SearchXOpportunities($input: AWSJSON) { opportunitiesXSearch(input: $input) }"
ERRORS = {
    "search_cli_not_granted": "Have a newsroom admin grant their own signed-in CLI access from Announcements.",
    "person_only": "Sign in with the opted-in site's supported CLI and try again only after checking the allowance.",
    "forbidden": "This credential cannot search for this site.",
    "not_configured": "This site has not configured the signed-in CLI for X search.",
    "search_disabled": "X search is off. A newsroom admin can enable it.",
    "search_budget_exhausted": "Not enough X search allowance remains this cycle; no request was sent to X.",
    "search_connection_unavailable": "Ask a newsroom admin to check the existing X connection.",
    "search_permission": "Ask a newsroom admin to check the connected X account's search permissions.",
    "search_provider_billing": "Ask a newsroom admin to check the X account's credits.",
    "search_provider_rate_limited": "X is rate limiting searches. Wait and check the remaining allowance before trying again.",
    "search_provider_query": "X rejected the query. Check the query and search operators.",
    "search_ledger_unavailable": "The site could not reserve funds; no request was sent to X.",
    "search_not_configured": "A newsroom admin needs to check the site's X billing cycle and search setup.",
    "search_invalid_input": "Enter an X search query between 1 and 4096 characters.",
}


def command(argv: list[str], *, stdout: TextIO | None = None) -> int:
    parser = argparse.ArgumentParser(prog="papyrus announcements search-x", description="Request one page of public X search results. Nothing posts.")
    parser.add_argument("--query", required=True, help="The X Recent Search query.")
    parser.add_argument("--accept-search-cost", required=True, action="store_true",
                        help="Authorize one reservation within the site's X search allowance. No automatic retry.")
    args = parser.parse_args(argv)
    query = args.query.strip()
    if not query or len(query) > 4096:
        raise OperatorError(ERRORS["search_invalid_input"])
    if not user_auth_requested() or choose() is None:
        raise OperatorError("X search requires a signed-in Papyrus site. Run papyrus login for the site, then name it with papyrus --site.")
    client, _ = create_authoring_client()
    try:
        data = client.graphql(DOCUMENT, {"input": json.dumps({"query": query, "maxResults": 10})})
        answer = data.get(PAID_SEARCH)
        if isinstance(answer, str):
            answer = json.loads(answer)
    except (GraphQLRequestError, OSError, ValueError):
        raise OperatorError("The site did not confirm the search outcome. Check the allowance before retrying. No automatic retry was sent.") from None
    if not isinstance(answer, dict) or not isinstance(answer.get("ok"), bool):
        raise OperatorError("The site did not confirm the search outcome. Check the allowance before retrying.")
    if not answer["ok"]:
        code = answer.get("error")
        message = ERRORS.get(code) if isinstance(code, str) else None
        raise OperatorError(message or "X search failed. Check the connection and remaining allowance before retrying.")
    try:
        page = answer["capture"][query]
        if not isinstance(page["data"], list):
            raise ValueError()
        posts = [{"id": post["id"], "text": post["text"], "url": f"https://x.com/i/web/status/{post['id']}"}
                 for post in page["data"] if re.fullmatch(r"[0-9]{1,20}", post["id"]) and isinstance(post["text"], str)]
        receipt = {key: answer["receipt"][key] for key in (
            "publicPosts", "postsReturnedByX", "usersReturnedByX", "estimatedUsd", "reservedUsd", "reservedThisCycleUsd",
        )}
        more = page["meta"]["more_available"] is True
    except (KeyError, TypeError, ValueError):
        raise OperatorError("The site returned an unreadable search result. Check the allowance before retrying.") from None
    print(json.dumps({"query": query, "posts": posts, "receipt": receipt, "more_available": more,
                      "message": None if posts else "No public posts matched."}, ensure_ascii=False), file=stdout or sys.stdout)
    return 0
