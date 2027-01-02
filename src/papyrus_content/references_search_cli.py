"""Search References by meaning and words through the site's `searchReferences` query (the one the newsroom References page uses).

This is library code. `papyrus references search` no longer calls it: that command reads the site's search document (`papyrus_content.search_document`, PPY-388a28),
which has words but no meaning search. It stays here for `references search --by-meaning` (a follow-up, Ryan 12-08). It asks with the `papyrus login`
session; words and meaning run together on the site, and the answer is a page of References, rated or not, with how each was matched. Read-only: the only request is that one query. There
is no AWS lane: this module never imports boto3, reads an AWS profile or falls back to IAM, and every refusal is one line and a non-zero exit.
"""
from __future__ import annotations

import json
from typing import Any

from . import signed_in_lane as lane
from .signed_in_lane import Refusal

SEARCH_QUERY = "query SearchReferences($input: AWSJSON!) { searchReferences(input: $input) }"
SHOW_CHOICES = ["unrated", "rated", "accepted", "rejected", "all"]
DEFAULT_PAGE_SIZE = 24
FIELD_LABELS = {"title": "title", "authors": "author", "sourceUri": "link", "externalItemId": "id"}


def matched_text(item: dict[str, Any]) -> str:
    """'title, author', 'meaning', or 'title and meaning': the same words the page puts on a card."""
    fields = [FIELD_LABELS.get(name, name) for name in item.get("matchedFields") or []]
    meaning = "meaning" in (item.get("matchedBy") or [])
    text = ", ".join(fields)
    if meaning:
        text = f"{text} and meaning" if text else "meaning"
    return text or "-"


def _clip(value: Any, width: int = 70) -> str:
    text = " ".join(str(value if value not in (None, "") else "-").split())
    return text if len(text) <= width else text[: width - 1] + "..."


def summarize(data: dict[str, Any]) -> str:
    items = data.get("items") or []
    lanes = data.get("lanes") or {}
    out = [f"{len(items)} References"]
    for name, label in (("keyword", "Word search"), ("meaning", "Meaning search")):
        lane_state = lanes.get(name) or {}
        if lane_state.get("status") == "failed":
            out.append(f"{label} unavailable: {lane_state.get('message') or 'no reason given'}")
    for item in items:
        reference = item.get("reference") or {}
        state = str(reference.get("feedStateKey") or "").rsplit("#", 1)[-1] or "-"
        out.append("  " + "  ".join([_clip(reference.get("lineageId"), 36), _clip(state, 7).ljust(7), f"Matched: {matched_text(item)}".ljust(32), _clip(reference.get("title"))]))
    cursor = data.get("nextCursor")
    out.append(f"Next page: --cursor {cursor}" if cursor else "End of results.")
    return "\n".join(out)


def operator_reference_search(client, *, query: str, show: str | None, limit: int | None, cursor: str | None) -> dict[str, Any]:
    text = query.strip()
    if not text:
        raise Refusal("Say what to look for: papyrus references search \"agent memory\".")
    payload: dict[str, Any] = {"query": text, "show": show or "all", "limit": limit or DEFAULT_PAGE_SIZE}
    if cursor:
        payload["cursor"] = cursor
    data = lane.fetch(client, SEARCH_QUERY, "searchReferences", {"input": json.dumps(payload)}, noun="Reference search",
                      forbidden=lambda: Refusal("Refused: searching References is for editors and admins; your signed-in account does not have that access."))
    lanes = data.get("lanes") or {}
    if all((lanes.get(name) or {}).get("status") == "failed" for name in ("keyword", "meaning")):
        raise Refusal("Reference search is unavailable: neither word search nor meaning search could run.")
    return data
