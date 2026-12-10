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
        outcome = intake(item, provenance, _trusted_selection=True)
        if outcome["createdAccepted"]:
            created.append({"referenceId": outcome["referenceId"], "sourceUri": url, "title": url})
    return created


def run_bookmark_intake(event, config, make_client, queue_predictions):
    """``queue_predictions(endpoint, references)`` asks the router's prediction lane to enrich (capture, title, summary, preview) and predict each new
    Reference, exactly as the other creation paths do (reference_prediction_queue.py). Without it a saved link kept its address as its title."""
    monitor_id = event.get("monitorId")
    raw = (json.loads(config) or {}).get(monitor_id)
    if not isinstance(raw, dict):
        raise ValueError("Bookmark intake destination is not configured.")
    binding = BookmarkBinding(monitor_id=monitor_id, **raw["binding"])
    client = make_client(binding.endpoint, binding.tenant_id)
    created = deliver_bookmark_urls(client, binding, event.get("urls"), event.get("observedAt"))
    queued = queue_predictions(binding.endpoint, created) if created else {"queued": 0, "alreadyQueued": 0}
    return {"new": len(created), "predictionsQueued": queued["queued"] + queued["alreadyQueued"]}
