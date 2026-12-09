"""Set ``Reference.evidenceLevel`` on existing References from what curation already stored (``papyrus references backfill-source-kind --site KEY [--write]``).

Reads each current Reference of a corpus by curation status (the read ``backfill-medium`` uses), takes the two numbers its curation card holds (the text's
word count and the count of content links; a Reference never curated has none) and the address, applies the rule (``reference_source_kind``) and writes
**only** ``evidenceLevel``, **only** where it is empty and **only** with ``aggregation``. It changes no vote, no card, no other field, and never replaces a
value. No network and no model: a Reference captured before the links were recorded has no content-link count and stays empty until it is curated again
(``papyrus references curate --force``). Safe by default: without ``--write`` it prints one line per Reference it would change, and the counts. Running it
again writes nothing.
"""
from __future__ import annotations

from typing import Any, Callable

from .reference_curation_store import read_card
from .reference_medium_backfill import STATUSES
from .reference_source_kind import source_kind_fields, source_kind_of_card


def backfill_source_kind(client: Any, *, corpus_id: str, dry_run: bool = True, progress: Callable[[str], None] = lambda line: None) -> dict[str, Any]:
    counts = {"corpusId": corpus_id, "dryRun": dry_run, "scanned": 0, "changed": 0, "byAddress": 0, "byStructure": 0, "alreadySet": 0, "noCard": 0,
              "noLinkCount": 0, "notAggregation": 0, "written": 0}
    for status in STATUSES:
        for reference in client.list_by_index("referencesByCurationStatusKey", f"{corpus_id}#{status}"):
            if not reference or reference.get("versionState", "current") != "current":
                continue
            counts["scanned"] += 1
            card = read_card(client, reference)
            counts["noCard"] += card is None
            counts["noLinkCount"] += card is not None and (card.get("links") or {}).get("content") is None
            found = source_kind_of_card(reference.get("sourceUri"), card)
            if found is None:
                counts["notAggregation"] += 1
                continue
            fields = source_kind_fields(reference, found)
            if not fields:
                counts["alreadySet"] += 1
                continue
            counts["changed"] += 1
            counts["byAddress" if found.basis == "address" else "byStructure"] += 1
            progress(f"{'would write' if dry_run else 'write'}\t{reference['id']}\t{reference.get('sourceUri')}\t{found.basis}\t"
                     + ", ".join(f"{key}={value}" for key, value in found.features.items() if value is not None))
            if not dry_run:
                client.update_record("Reference", {"id": reference["id"], **fields})
                counts["written"] += 1
    return counts
