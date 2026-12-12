"""``papyrus topics model --dry-run``: exactly what an analysis would read, without a fit (PPY-5e07e7).

It reads the scope through the topic scope index (``topic_scope.read_scope``), asks the vector index for the metadata of each Reference's summary vector (a batched read by key,
no vector data), draws the time-even sample (``topic_sample``) and answers with the counts. It reads no Reference text, lists no table and calls no model.

What "ready" means HERE (Ryan's decision on PPY-5e07e7, option A): the Reference is in the scope index (accepted, current; one with no source date is placed by its arrival, Ryan 2026-12-12) and has a summary vector that
carries summary text, the same definition the fit uses (``summary_text``). The vector writer stores a ``referenceSummaryMessageId`` only when the summary is a canonical summary Message; a
curation or preview summary (every Reference with no extracted text) has none, so that field is not the test. A Reference with no vector is left out as ``no vector``, one whose vector carries no text as ``no text``. Whether the vector is stale or the text is missing is NOT
checked here: the fit checks the sampled summaries, drops those, and records the counts and reasons on the run, and that record is the authority.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Callable, Mapping, Sequence

from . import topic_sample, topic_scope
from .topic_scope import INDEX

BATCH = 100   # vector keys per metadata read, the service's own limit
TEXT_FIELDS = ("referenceSummary", "summary", "text")   # the vector metadata fields that hold the summary text, in order of preference


def summary_text(metadata: Mapping[str, Any] | None) -> str:
    """The summary text a stored summary vector carries, or ``""``. The one definition of "has a usable summary": the dry run counts with it and the fit reads with it."""
    return next((str(metadata[field]) for field in TEXT_FIELDS if metadata and metadata.get(field) and str(metadata[field]).strip()), "")


CHECKED_AT_FIT = ("The dry run counts a Reference as ready when it is in the scope and has a summary vector. A stale vector or missing text is found when the fit reads the "
                  "sampled summaries; it drops those and records the counts and reasons on the run, and that record is the authority.")


def vector_key(lineage_id: str) -> str:
    from papyrus_knowledge_query.vector_index import reference_summary_vector_key

    return reference_summary_vector_key(lineage_id)


def vector_metadata(read: Callable[[list[str]], Mapping[str, Mapping[str, Any]]], rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    """The metadata of the summary vectors of ``rows``' Reference lineages, keyed by lineage id, ``BATCH`` keys to a request."""
    keys = {vector_key(str(row.get("lineageId") or row["id"])): str(row.get("lineageId") or row["id"]) for row in rows}
    ordered = sorted(keys)
    found: dict[str, Mapping[str, Any]] = {}
    for start in range(0, len(ordered), BATCH):
        for key, metadata in read(ordered[start:start + BATCH]).items():
            if key in keys:
                found[keys[key]] = metadata
    return found


def dry_run(client: Any, *, site: str, corpus_id: str | None = None, section_id: str | None, first: str, last: str, period: str, sample: int, seed: str | None,
            read_vectors: Callable[[list[str]], Mapping[str, Mapping[str, Any]]], section_ids: Sequence[str] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(answer, saved sample)``: the answer is what a person reads; the saved sample (every sampled version id) is what a run keeps in S3."""
    scope_rows = topic_scope.read_scope(client, site=site, corpus_id=corpus_id, section_id=section_id, from_day=first, to_day=last, section_ids=section_ids)
    metadata = vector_metadata(read_vectors, scope_rows)
    ready, no_vector, no_text = [], 0, 0
    for row in scope_rows:
        held = metadata.get(str(row.get("lineageId") or row["id"]))
        if held is None:
            no_vector += 1
        elif summary_text(held):
            ready.append(row)
        else:
            no_text += 1
    chosen_seed = seed or topic_sample.default_seed(site, section_id or "*", first, last)
    drawn = topic_sample.draw(ready, sample, chosen_seed)
    scope = "the whole publication" if section_id is None else f"Section {section_id}"
    sampled = len(drawn["rows"])
    document = topic_sample.sample_document(drawn, site=site, scope=scope, first=first, last=last, period=period, requested=sample, seed=chosen_seed)
    return {
        "dryRun": True, "site": site, "scope": scope, "sectionId": section_id,
        "period": {"label": period, "from": first, "to": last}, "requestedSample": sample, "seed": chosen_seed,
        "inScope": len(scope_rows), "ready": len(ready), "placedBy": {"inScope": topic_sample.placed_by(scope_rows), "ready": topic_sample.placed_by(ready), "sampled": topic_sample.placed_by(drawn["rows"])}, "leftOut": {reason: count for reason, count in (("no vector", no_vector), ("no text", no_text)) if count},
        "sampled": sampled, "fraction": round(drawn["fraction"], 6), "perDay": drawn["perDay"],
        "counts": f"of the {sampled} sampled (fraction {drawn['fraction']:.4g} of {len(ready)} ready in scope)",
        "datePlacement": topic_sample.placement_text(topic_sample.placed_by(drawn["rows"]), sampled),
        "note": CHECKED_AT_FIT + (" The scope holds no more ready References than the sample, so all are taken." if len(ready) <= sample else ""),
    }, document
