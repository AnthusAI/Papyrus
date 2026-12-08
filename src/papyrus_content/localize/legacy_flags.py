"""Closes the flag review requests an older release raised for held translations (PPY-ca4f1e).

No translation is held any more, so a ``localize-*`` flag has no purpose and nobody can answer it. A save closes the ones on its own lineage
(``record.close_superseded_flags``); this closes every one that is still open on the site, once: it reads the open partition of the review state index once (an
index, not a scan of the table), keeps the requests the translation procedure raised (the id starts with ``localize-``, raised by ``papyrus.story.localize`` or by
``papyrus.story.import-translation``), and withdraws each as superseded, so its state (``withdrawn``) and its reason are recorded in its history. Like the other
post-deploy migrations (``item_language_backfill``) a clean run leaves a marker in the site store, and a later deploy reads the marker and nothing else.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from ..review_requests import list_reviews, withdraw_review
from .record import LEGACY_HOLD_PREFIX

RAISERS = ("papyrus.story.localize", "papyrus.story.import-translation")
NOTE = "Superseded: no translation is held for a person any more (the translator agent revises it until it declares it done), so this flag has no purpose."
DEPLOY_MARKER_KEY = "_papyrus/migrations/localize-flags.json"


def open_flags(client) -> list[dict[str, Any]]:
    """The open flag review requests the translation procedure raised, from one read of the open partition."""
    return [request for request in list_reviews(client, state="open") if str(request["id"]).startswith(LEGACY_HOLD_PREFIX) and request["raisedBy"] in RAISERS]


def close_all(client, *, dry_run: bool = False, echo: Callable[[str], None] = print) -> dict[str, Any]:
    """Withdraws every open ``localize-*`` flag as superseded. Returns the ids closed (or found, for a dry run)."""
    found = open_flags(client)
    for request in found:
        if not dry_run:
            withdraw_review(client, request["id"], by="papyrus.story.localize", note=NOTE)
        echo(f"reviews\tlocalize-flags\t{request['id']}\t{'dry run' if dry_run else 'closed as superseded'}")
    return {"localizeFlags": "found" if dry_run else "closed", "closed": [request["id"] for request in found]}


def ensure_localize_flags_closed(client, store, *, now: Callable[[], str], echo: Callable[[str], None] = print) -> dict[str, Any]:
    """The deploy's step: close every open ``localize-*`` flag, once per site. ``store`` is the site store; its marker says the site is done. A failure raises and
    the next deploy finishes it."""
    if store.get(DEPLOY_MARKER_KEY) is not None:
        return {"localizeFlags": "already closed"}
    result = close_all(client, echo=echo)
    summary = {"localizeFlags": "closed", "count": len(result["closed"])}
    store.put(DEPLOY_MARKER_KEY, json.dumps({**summary, "at": now()}).encode("utf-8"))
    return summary
