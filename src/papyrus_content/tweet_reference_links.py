"""An embedded X post that is also a Reference: the Story is linked to it (docs/embedded-posts.md, "A post filed as a Reference").

A Reference filed from a URL has the item id ``url-<sha256 of publication, corpus and canonical address>`` (``reference_intake``), so the lookup is a key
read on the corpus index for each address form of the post (x.com and twitter.com), never a scan. A save that embeds a post calls this once; it adds the
same ``cited`` link ``papyrus stories references link`` makes, with the citation key ``tweet-<id>``, and changes nothing when the link is there."""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from .markus_renderer.tweet import TweetRequest

LOGGER = logging.getLogger(__name__)
ADDRESS_FORMS = ("https://x.com/{handle}/status/{id}", "https://twitter.com/{handle}/status/{id}", "https://x.com/i/web/status/{id}")


def reference_item_ids(request: TweetRequest, publication: str, corpus_id: str) -> list[str]:
    from .reference_intake_validation import canonical_source_url

    handles = [request.handle] if request.handle else []
    addresses = [form.format(handle=handle, id=request.post_id) for handle in handles for form in ADDRESS_FORMS[:2]] + [ADDRESS_FORMS[2].format(handle="", id=request.post_id)]
    ids = []
    for address in addresses:
        try:
            canonical = canonical_source_url(address)
        except Exception:  # noqa: BLE001 - an address form the intake would not make
            continue
        ids.append("url-" + hashlib.sha256(f"{publication}\n{corpus_id}\n{canonical}".encode()).hexdigest())
    return list(dict.fromkeys(ids))


def link_embedded_references(client: Any, story: dict, requests: list[TweetRequest], *, actor: str) -> list[dict[str, Any]]:
    """Link ``story`` (a saved version row) to the Reference of each embedded post that has one. Never raises: a save does not fail over a link."""
    if not requests:
        return []
    linked: list[dict[str, Any]] = []
    try:
        from .editorial_context import hosted_publication
        from .reference_reads import references_for_external_items
        from .story_reporting import link_reference_to_story

        publication = hosted_publication(client)
        for request in requests:
            rows = references_for_external_items(client, publication["corpusId"], reference_item_ids(request, publication["key"], publication["corpusId"]))
            current = [row for row in rows if row.get("versionState") == "current"]
            if not current:
                continue
            reference = max(current, key=lambda row: int(row.get("versionNumber") or 0))
            link_reference_to_story(client, story.get("lineageId") or story["id"], reference["id"], role="cited", actor=actor, citation_key=request.citation_key, story=story)
            linked.append({"post": request.post_id, "reference": reference.get("lineageId") or reference["id"]})
    except Exception as error:  # noqa: BLE001 - reported in the log; the save has happened
        LOGGER.warning("tweet-reference-link: %s: %s", type(error).__name__, error)
    return linked
