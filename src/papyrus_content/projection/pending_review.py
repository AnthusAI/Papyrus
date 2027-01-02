"""Select and pin the exact pair behind a private pending-revision review."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import urlsplit

from ..public_id_claims import CLAIM_MODEL, claim_id
from ..publishing import published_item_id_for
from ..story_operations import Refused, _versions
from ..story_public_id import story_public_id


def _identity(row: dict) -> list:
    return [row.get(key) for key in ("id", "sourceItemId", "versionNumber", "bodyMarkus", "title", "headline", "deck", "metadata", "contentHash")]


@dataclass(frozen=True)
class PendingReview:
    draft: dict
    live: dict

    @property
    def revision(self) -> str:
        value = json.dumps([_identity(self.draft), _identity(self.live)], sort_keys=True, default=str)
        return hashlib.sha256(value.encode()).hexdigest()

    def changes(self) -> list[dict]:
        def blocks(row):
            return [text for text in (row.get("headline") or row.get("title"), row.get("deck"),
                                      *re.split(r"\n[ \t]*\n", row.get("bodyMarkus") or "")) if text]
        old, new = blocks(self.live), blocks(self.draft)
        return [{"removed": old[a:b], "added": new[c:d]} for kind, a, b, c, d in SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
                if kind != "equal"]


def find_pending_review(client: Any, arguments: dict) -> PendingReview:
    public_id, number = arguments["publicId"], arguments["version"]
    if not re.fullmatch(r"[0-9a-f]{8}", public_id) or not re.fullmatch(r"[1-9][0-9]{0,8}", number):
        raise Refused("not-found", "No pending review at this address.")
    if arguments.get("mode") not in (None, "changes"):
        raise Refused("invalid-input", "Unknown preview mode.")
    claim = client.get_record(CLAIM_MODEL, claim_id(client, public_id))
    lineage = claim and claim.get("itemLineageId")
    if not lineage:
        raise Refused("not-found", "No pending review at this address.")
    tenant = getattr(client, "tenant_id", None) or None
    row = next((row for row in _versions(client, lineage)
                if (row.get("tenantId") or None) == tenant and str(row.get("versionNumber")) == number), None)
    live = client.get_record("PublishedItem", published_item_id_for(lineage))
    if (not row or row.get("status") != "draft" or not live or (live.get("tenantId") or None) != tenant
            or live.get("status") != "published" or live.get("itemLineageId") != lineage or not live.get("sourceItemId")
            or live.get("sourceItemId") == row["id"]):
        raise Refused("not-found", "No pending review at this address.")
    review = PendingReview(row, live)
    revision = arguments.get("revision")
    if revision and (not re.fullmatch(r"[0-9a-f]{64}", revision) or not hmac.compare_digest(revision, review.revision)):
        raise Refused("stale_version", "The review pair changed. Open a new preview link.")
    return review

def pending_review_link(client: Any, row: dict, origin: str | None) -> dict:
    """Pin through the same stable-id and tenant checks as the browser renderer, without drawing."""
    origin = (origin or "").strip().rstrip("/")
    try:
        parts = urlsplit(origin)
        valid = (parts.scheme == "https" and parts.hostname and not parts.username and not parts.password
                 and origin == f"https://{parts.netloc}" and not re.search(r"[\s\\]", origin))
    except ValueError:
        valid = False
    if not valid:
        raise Refused("unavailable", "This site has no configured editorial review address.")
    public_id, version = story_public_id(row, getattr(client, "tenant_id", None)), str(row["versionNumber"])
    review = find_pending_review(client, {"publicId": public_id, "version": version})
    if review.draft["id"] != row["id"]:
        raise Refused("not-found", "No pending review at this address.")
    return {"state": "pending-review", "versionNumber": int(version), "publishedVersion": review.live["versionNumber"],
            "url": f"{origin}/api/story-preview/{public_id}/{version}?revision={review.revision}",
            "note": "Only a signed-in editor can open this exact unpublished review. It is not the live page."}
