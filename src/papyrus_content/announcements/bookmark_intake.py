"""Destination-only handoff to the existing monitor intake worker."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ..email_submission import safe_editorial_url
from ..ids import hash_short
from ..monitoring import Monitor, SourceItem, canonical_url
from ..monitoring_intake import ReferenceIntake, ReferenceListing
from ..tenant_knowledge_keys import corpus_key_of
from .bookmark_monitor import BookmarkBinding


#: The vote's reason: the publication's own X account saved the post that links here, so a person chose it.
SELECTED_HOW = {"x-bookmarks": "Bookmarked on X by the publication's account.", "x-likes": "Liked on X by the publication's account."}


def deliver_bookmark_urls(client, binding: BookmarkBinding, urls, now: str) -> list[dict]:
    """Accept each saved destination into the publication's library; returns the References this batch created (an existing one is left alone)."""
    if not isinstance(urls, (list, tuple)) or len(urls) > 1000 or datetime.fromisoformat(now).tzinfo is None:
        raise ValueError("Invalid bookmark intake batch.")
    if not all(safe_editorial_url(url) == url and canonical_url(url) == url for url in urls):
        raise ValueError("Invalid bookmark destination.")
    destination = Monitor("editor-selection", binding.publication, binding.corpus_id,
                          binding.endpoint, Path("."), source_url="", source_name="Editor selection")
    intake = ReferenceIntake(client, destination, auth_mode="iam", tenant_id=binding.tenant_id,
                             listing=ReferenceListing(client), canonical_corpus_key=corpus_key_of(binding.corpus_id))
    created = []
    for url in dict.fromkeys(urls):
        item = SourceItem(hash_short([url]), url, url, url, None)
        provenance = {**destination.binding, "sourceId": item.source_id, "fingerprint": item.fingerprint,
                      "sourceItemUrl": url, "observedAt": now}
        outcome = intake(item, provenance, _trusted_selection=True, selected_by=f"x:{binding.account_id}",
                         selected_how=SELECTED_HOW[binding.source])
        if outcome["createdAccepted"]:
            created.append({"referenceId": outcome["referenceId"], "sourceUri": url, "title": url, "enrichOnly": True})
    return created


def run_bookmark_intake(event, config, make_client, queue_predictions):
    """``config`` is the monitor's own record (its binding says which site's library the links are accepted into)."""
    return _run_bookmark_intake(event, config, make_client, queue_predictions)


def _run_bookmark_intake(event, config, make_client, queue_predictions):
    """``queue_predictions(endpoint, references)`` asks the router's lane to enrich each new Reference (capture, title, summary, preview) with an
    enrich-only request (reference_prediction_queue.py): a person chose it, so no Cyclotron prediction is asked for (Ryan, 2026-12-10)."""
    from .bookmark_monitor_runtime import binding_of

    monitor_id = event.get("monitorId")
    binding, _ = binding_of(monitor_id, config)
    client = make_client(binding.endpoint, binding.tenant_id)
    created = deliver_bookmark_urls(client, binding, event.get("urls"), event.get("observedAt"))
    queued = queue_predictions(binding.endpoint, created) if created else {"queued": 0, "alreadyQueued": 0}
    return {"new": len(created), "predictionsQueued": queued["queued"] + queued["alreadyQueued"]}
