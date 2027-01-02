"""The captured text of a Reference, for the search document (PPY-388a28)."""
from __future__ import annotations

import logging
from typing import Any

LOGGER = logging.getLogger(__name__)
TEXT_LIMIT = 60_000


def reference_text(client: Any, s3: Any, bucket: str, reference: dict[str, Any], limit: int = TEXT_LIMIT) -> str | None:
    """The first ``limit`` characters of a Reference's current text, ``""`` when it has none yet, or None when it could not be read (logged).

    It finds the text the way the curation pipeline does (the curation card names the text's sort key; ``AttachmentStore.find`` finds the body), then
    reads the object directly with this function's own role. It does not use a download slot, because the slot's resolver is limited to signed-in groups."""
    from ..reference_curation_store import AttachmentStore, read_card

    try:
        card = read_card(client, reference)
        sort_key = ((card or {}).get("current") or {}).get("textSortKey")
        if not sort_key:
            return ""
        attachment = AttachmentStore(client).find(reference, sort_key)
        if not attachment:
            return ""
        body = s3.get_object(Bucket=bucket, Key=attachment["storagePath"])["Body"].read(limit * 4)
        return body.decode("utf-8", errors="replace")[:limit]
    except Exception:   # noqa: BLE001 - one Reference's text must not fail the batch; the entry says its text is not indexed
        LOGGER.exception("search document: could not read the text of Reference %s", reference.get("id"))
        return None
