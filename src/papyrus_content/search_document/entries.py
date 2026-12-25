"""Turn a stored Story or Reference row into its search-document entry. Pure functions: no I/O (PPY-388a28)."""
from __future__ import annotations

import hashlib
from typing import Any, Iterable, Mapping

from papyrus_knowledge_query.reference_search import STOP_WORDS
from papyrus_knowledge_query.reference_words import ADDRESS_NOISE, is_indexed, tokenize

from ..content_item_lifecycle import is_story_item_type
from ..item_front_matter import dek_from_front_matter, front_matter
from ..item_stars import item_stars
from . import SHARDS

SCHEMA = 1
MIN_WORD, MAX_WORD, MAX_DIGITS = 2, 40, 4
FIELD_WORDS = 120
STORY_TEXT_WORDS, STORY_TEXT_CHARACTERS = 400, 60_000
REFERENCE_TEXT_WORDS, REFERENCE_TEXT_CHARACTERS = 250, 60_000
BLURB_CHARACTERS = 240


def shard_of(kind: str, lineage_id: str) -> int:
    """The shard one lineage lives in: stable, so one change rewrites one shard."""
    return int(hashlib.sha1(lineage_id.encode("utf-8")).hexdigest()[:8], 16) % SHARDS[kind]


def tokens(text: Any, cap: int, exclude: Iterable[str] = frozenset()) -> str:
    """The distinct searchable words of ``text``, in order of first appearance, as ``" word word "`` (a space at both ends, so a whole-word test is a
    substring test). Dropped: stop words, words shorter than 2 or longer than 40 characters, digit strings longer than 4 digits, and ``exclude``."""
    skip = exclude if isinstance(exclude, (set, frozenset)) else frozenset(exclude)
    kept: dict[str, None] = {}
    for word in tokenize(text):
        if (word in kept or word in skip or word in STOP_WORDS or not MIN_WORD <= len(word) <= MAX_WORD or (word.isdigit() and len(word) > MAX_DIGITS)):
            continue
        kept[word] = None
        if len(kept) >= cap:
            break
    return f" {' '.join(kept)} " if kept else ""


def _clip(value: Any, limit: int) -> str | None:
    text = " ".join(str(value).split()) if isinstance(value, str) else ""
    if not text:
        return None
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _words(field_tokens: str) -> frozenset[str]:
    return frozenset(field_tokens.split())


def story_entry(row: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The entry for a Story's head row (the row that carries ``headStageKey``), or None for any other row."""
    if not row or not row.get("headStageKey") or not row.get("lineageId") or not is_story_item_type(row.get("type")):
        return None
    front = front_matter(row)
    dek = row.get("deck") or dek_from_front_matter(front)
    blurb = _clip(front.get("blurb"), BLURB_CHARACTERS)
    fields = tokens(" ".join(str(part) for part in (row.get("title"), row.get("headline"), dek, blurb, row.get("slug")) if isinstance(part, str)), FIELD_WORDS)
    body = row.get("bodyMarkus")
    from ..story_public_id import PUBLIC_ID_KEY, _metadata_of

    pinned = _metadata_of(row).get(PUBLIC_ID_KEY)   # only a pinned id is stored: every other public id is the hash of the language group, which the entry's lineage names
    return {
        **({PUBLIC_ID_KEY: pinned} if isinstance(pinned, str) and pinned else {}),
        "id": row.get("id"), "lineageId": row["lineageId"], "versionNumber": int(row.get("versionNumber") or 0),
        "title": row.get("title"), "headline": row.get("headline"), "dek": dek if isinstance(dek, str) else None,
        "blurb": blurb,
        "slug": row.get("slug"), "section": row.get("section"), "type": row.get("type"), "stage": row.get("stage"), "status": row.get("status"),
        "language": row.get("language"), "sourceLineageId": row.get("sourceLineageId"), "starRating": item_stars(row),
        "updatedAt": row.get("updatedAt"), "versionCreatedAt": row.get("versionCreatedAt"), "publishedAt": row.get("publishedAt"),
        "prediction": None, "curationStatus": None,
        "fieldTokens": fields,
        "textTokens": tokens(body[:STORY_TEXT_CHARACTERS], STORY_TEXT_WORDS, _words(fields)) if isinstance(body, str) else "",
    }


def _prediction(row: Mapping[str, Any]) -> float | None:
    value = row.get("predictedAcceptProbability")
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _authors(row: Mapping[str, Any]) -> str:
    authors = row.get("authors")
    return " ".join(str(author) for author in authors) if isinstance(authors, list) else str(authors or "")


def reference_entry(row: Mapping[str, Any] | None, *, text: str | None, previous: Mapping[str, Any] | None = None, text_read: bool = True) -> dict[str, Any] | None:
    """The entry for a current Reference that is in a feed, or None. ``text`` is its captured text; ``text_read`` says whether anyone tried to read it:
    False keeps ``previous``'s text words (a change that left the capture alone), and a read that failed is ``text=None`` with ``text_read`` true, which
    leaves ``textIndexed`` false so the gap shows in the entry."""
    if not is_indexed(dict(row) if row else None):
        return None
    assert row is not None
    address = " ".join(word for word in tokenize(row.get("sourceUri")) if word not in ADDRESS_NOISE)
    fields = tokens(" ".join((str(row.get("title") or ""), _authors(row), address, str(row.get("cardPageTitle") or ""), str(row.get("cardSiteName") or ""))), FIELD_WORDS)
    summary = row.get("cardSummary")
    if text_read:
        pieces = [summary if isinstance(summary, str) else "", text[:REFERENCE_TEXT_CHARACTERS] if isinstance(text, str) else ""]
        text_tokens, indexed = tokens(" ".join(pieces), REFERENCE_TEXT_WORDS, _words(fields)), isinstance(text, str)
    else:
        previous = previous or {}
        text_tokens, indexed = previous.get("textTokens") or "", bool(previous.get("textIndexed"))
    return {
        "id": row.get("id"), "lineageId": row["lineageId"], "versionNumber": int(row.get("versionNumber") or 0), "corpusId": row.get("corpusId"),
        "title": row.get("title"), "sourceUri": row.get("sourceUri"), "summary": _clip(summary, BLURB_CHARACTERS),
        "section": row.get("curationSectionId"), "type": row.get("medium") or "reference", "curationStatus": row.get("curationStatus"),
        "starRating": item_stars(row), "prediction": _prediction(row), "predictionDecidedAt": row.get("predictionDecidedAt"),
        "feedArrivalAt": row.get("feedArrivalAt"), "sourcePublishedAt": row.get("sourcePublishedAt"), "updatedAt": row.get("updatedAt"),
        "captureState": row.get("captureState"), "fieldTokens": fields, "textTokens": text_tokens, "textIndexed": indexed,
    }


def needs_text(old_row: Mapping[str, Any] | None, new_row: Mapping[str, Any]) -> bool:
    """Whether the Reference's captured text must be read again: it is new to the document, or its capture state, content hash or version changed."""
    if not old_row or not is_indexed(dict(old_row)):
        return True
    return any(old_row.get(name) != new_row.get(name) for name in ("captureState", "contentHash", "versionNumber"))
