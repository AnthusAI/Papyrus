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


def deliver_bookmark_urls(client, binding: BookmarkBinding, urls, now: str) -> int:
    if not isinstance(urls, (list, tuple)) or len(urls) > 1000 or datetime.fromisoformat(now).tzinfo is None:
        raise ValueError("Invalid bookmark intake batch.")
    if not all(safe_editorial_url(url) == url and canonical_url(url) == url for url in urls):
        raise ValueError("Invalid bookmark destination.")
    destination = Monitor("editor-selection", binding.publication, binding.corpus_id,
                          binding.endpoint, Path("."), source_url="", source_name="Editor selection")
    intake = ReferenceIntake(client, destination, auth_mode="iam", tenant_id=binding.tenant_id,
                             listing=ReferenceListing(client), canonical_corpus_key=corpus_key_of(binding.corpus_id))
    accepted = 0
    for url in dict.fromkeys(urls):
        item = SourceItem(hash_short([url]), url, url, url, None)
        provenance = {**destination.binding, "sourceId": item.source_id, "fingerprint": item.fingerprint,
                      "sourceItemUrl": url, "observedAt": now}
        accepted += intake(item, provenance, _trusted_selection=True)["createdAccepted"]
    return accepted


def run_bookmark_intake(event, config, make_client):
    monitor_id = event.get("monitorId")
    raw = (json.loads(config) or {}).get(monitor_id)
    if not isinstance(raw, dict):
        raise ValueError("Bookmark intake destination is not configured.")
    binding = BookmarkBinding(monitor_id=monitor_id, **raw["binding"])
    client = make_client(binding.endpoint, binding.tenant_id)
    return {"new": deliver_bookmark_urls(client, binding, event.get("urls"), event.get("observedAt"))}
