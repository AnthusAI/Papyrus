"""The keys the References page reads through (docs/reference-feed-indexes.md).

The page asks two indexes on ``Reference`` for a page at a time instead of loading every Reference:

* ``listReferencesByFeedStateAndPrediction``: partition ``feedStateKey``, sort ``predictionSortKey``. Read newest-key-first it is
  "Predictions": the Cyclotron's ORIGINAL P(accept) highest first, ties newest first.
* ``listReferencesByFeedStateAndArrival``: partition ``feedStateKey``, sort ``feedArrivalAt``. Read descending it is "Newest".
* ``listReferencesByStarFeedAndArrival``: partition ``starFeedKey`` (``<corpusId>#stars#<n>``, one per star level), sort ``feedArrivalAt``.
  The Quality sort and the minimum-stars filter merge the levels they want.
* ``listReferencesByMediumFeedAndArrival``: partition ``mediumFeedKey`` (``<corpusId>#<medium>#<status>``, for example ``corpus#video#accepted``),
  sort ``feedArrivalAt``. Sparse: only a current, not archived Reference with a medium has the key. A public page reads the ``accepted``
  partition and gets nothing else.
* ``listReferencesByContentNeededAndArrival``: partition ``contentNeededKey`` (``<corpusId>#<medium>#needs_content#<status>``, for example
  ``corpus#video#needs_content#accepted``), sort ``feedArrivalAt``. Sparse: a current, not archived Reference with a medium whose content the newsroom
  does not hold yet and that nothing else will capture. The transcript worker (``papyrus references capture-transcripts``) reads it; nothing is filtered after reading.

* ``listReferencesByTopicScopeAndTopicDate``: partition ``topicScopeKey`` (``<corpusId>#<sectionId>``, ``<corpusId>#none`` for a Reference with no Section), sort
  ``topicDate`` (``topic_date``: the source publication date when it begins with an ISO day, else the arrival instant). Sparse: only a current, accepted, not archived
  Reference has the key. A topic analysis reads a Section and a period as one range query (docs/topic-scope-index.md, PPY-bbb4d0, PPY-2bb2a9).
  ``listReferencesByTopicScopeAndSourcePublishedAt`` (sort ``sourcePublishedAt``) is the earlier index, kept until the readers have moved and the backfill has run.
* ``publicFeedKey`` / ``publicOrderKey`` (``public_feed_keys``): the attributes of the index a public block will read (docs/plans/public-blocks-from-indexes.md).
  Plain attributes only for now: the index itself is a later, separate deploy. Sparse: a row that cannot be public carries neither.

``feedStateKey`` is ``<corpusId>#unrated`` for a pending Reference and ``<corpusId>#rated`` for an accepted or rejected one. A Reference
that is not the current version, or is archived, has no key and is in neither feed. The prediction is a value on the Reference, written
once when the Cyclotron first decides it and never rewritten: a vote moves the Reference between feeds and leaves the prediction alone.
A Reference nobody has predicted sorts as 0.5, between a predicted Accept and a predicted Reject.

The TypeScript twin is lib/reference-feed-keys.ts; scripts/fixtures/reference-feed-key-vectors.json holds the vectors both test.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Mapping

from .reference_capture_state import normalize_capture_state
from .reference_medium import medium_of
from .reference_policy import normalize_reference_curation_status

UNDECIDED_PROBABILITY = 0.5
UNRECORDED_CONFIDENCE = 0.6   # a label with no recorded confidence is a mild lean (lib/reference-feed-ranking.ts)
EPOCH = "1970-01-01T00:00:00.000Z"
ARRIVAL_FIELDS = ("createdAt", "importedAt", "retrievedAt", "sourcePublishedAt", "versionCreatedAt")
FEED_KEY_FIELDS = ("feedStateKey", "feedArrivalAt", "predictionSortKey")
MEDIUM_FEED_KEY_FIELD = "mediumFeedKey"
CONTENT_NEEDED_KEY_FIELD = "contentNeededKey"
CAPTURE_REASON_FIELD = "captureReason"
NEEDS_CONTENT = "needs_content"
# Verdicts after which no further automatic attempt can change the outcome: the Reference stays in the "To capture" queue for a person, and leaves
# the worker's partition so that it is not read and skipped on every run.
SETTLED_CAPTURE_REASONS = ("no_transcript", "unavailable", "unsupported_platform")
PREDICTION_FIELDS = ("predictedAcceptProbability", "predictionDecidedAt")
PUBLIC_FEED_KEY_FIELD = "publicFeedKey"
PUBLIC_ORDER_KEY_FIELD = "publicOrderKey"
PUBLIC_KEY_FIELDS = (PUBLIC_FEED_KEY_FIELD, PUBLIC_ORDER_KEY_FIELD)
CARD_FIELDS = ("cardImage", "cardSummary", "cardSiteName", "cardPageTitle")   # what a card shows besides the row's own fields (reference_public_fields.py)
TOPIC_SCOPE_KEY_FIELD = "topicScopeKey"
TOPIC_DATE_FIELD = "topicDate"
TOPIC_DATE_BASES = ("source", "arrival")
NO_SECTION = "none"   # the Section part of a topic scope key for an accepted Reference that has no Section
# Every attribute of a Reference that is the partition or sort key of a secondary index (amplify/data/schema.ts, ``Reference`` ``secondaryIndexes``), plus
# the two public keys and ``versionNumber`` (a number, but a NULL there fails the same way). DynamoDB rejects a write that gives an index key attribute
# any type but the one the index declares, and a stored NULL makes every later update of that row fail ("attempted to update the secondary index key to
# unsupported type"). So a writer never sends ``None`` for one on a new row (absent is how a sparse key is empty), and ``backfill-feed-keys`` removes a
# NULL it finds. ``reference_index_key_fields_test.py`` keeps this list covering the schema's indexes; ``lib/reference-feed-keys.ts`` has the twin.
REFERENCE_INDEX_KEY_FIELDS = (
    "newsroomFeedKey", "createdAt", "importedAt", "lineageId", "versionNumber", "corpusId", "externalItemId", "versionState", "updatedAt", "importRunId",
    "curationStatus", "curationStatusUpdatedAt", "curationStatusKey", "reviewedFeedKey", "discoveredByMonitorId", "feedStateKey", "predictionSortKey",
    "feedArrivalAt", "starFeedKey", "mediumFeedKey", "contentNeededKey", "topicScopeKey", "topicDate", "sourcePublishedAt", "publicFeedKey", "publicOrderKey",
)


def without_null_index_keys(row: Mapping[str, Any]) -> dict[str, Any]:
    """``row`` for a Reference being created: an index key attribute that is ``None`` is left out, never sent as a null (a null is stored as the NULL type,
    which is not a missing attribute and breaks every later update of the row). An update keeps its ``None``: there it asks for the attribute to be removed."""
    return {name: value for name, value in row.items() if not (value is None and name in REFERENCE_INDEX_KEY_FIELDS)}


PUBLIC_ACCEPTED = "accepted"
PUBLIC_RECOMMENDED = "recommended"
RECOMMENDED_FLOOR = 0.5   # a pending row is in the public index only with a stored prediction at or above this; the index cannot serve a lower threshold


def accept_probability(label: str | None, positive_label: str | None, confidence: Any) -> float:
    """P(the editor accepts) from a decision: its confidence is in the label it chose."""
    chosen = float(confidence) if confidence is not None else UNRECORDED_CONFIDENCE
    return chosen if label == (positive_label or "include") else 1 - chosen


def _instant(value: Any) -> str | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    parsed = (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    return parsed.strftime("%Y-%m-%dT%H:%M:%S") + f".{parsed.microsecond // 1000:03d}Z"


def arrival_at(reference: Mapping[str, Any]) -> str:
    """When the Reference reached the newsroom, as a sortable UTC instant with milliseconds."""
    for field in ARRIVAL_FIELDS:
        instant = _instant(reference.get(field))
        if instant:
            return instant
    return EPOCH


def feed_state_key(reference: Mapping[str, Any]) -> str | None:
    if reference.get("versionState") not in (None, "current") or not reference.get("corpusId"):
        return None
    status = normalize_reference_curation_status(reference.get("curationStatus"))
    if status == "archived":
        return None
    return f"{reference['corpusId']}#{'unrated' if status == 'pending' else 'rated'}"


def _medium_parts(reference: Mapping[str, Any]) -> tuple[str, str, str] | None:
    """``(corpusId, medium, status)`` of a current, not archived Reference that has a medium (the stored one, or what the address says)."""
    if reference.get("versionState") not in (None, "current") or not reference.get("corpusId"):
        return None
    status = normalize_reference_curation_status(reference.get("curationStatus"))
    medium = reference.get("medium") or medium_of(reference.get("sourceUri"))
    if status == "archived" or not medium:
        return None
    return str(reference["corpusId"]), str(medium), status


def medium_feed_key(reference: Mapping[str, Any]) -> str | None:
    """The medium partition a Reference is in: ``<corpusId>#<medium>#<pending|accepted|rejected>``, None when it has no medium, no corpus, is not the
    current version or is archived. The medium is the stored one, or what the address says when none is stored yet (the rule is a pure function of the
    address, so a vote written before the backfill still lands in the right partition)."""
    parts = _medium_parts(reference)
    return None if parts is None else "#".join(parts)


def content_needed_key(reference: Mapping[str, Any]) -> str | None:
    """The partition of the content-needed index: ``<corpusId>#<medium>#needs_content#<pending|accepted|rejected>`` while the Reference has a medium, is
    current and not archived, its content is not captured in full (``captureState`` empty, ``none`` or ``thin``; a capture ``running`` will finish by
    itself) and no settled verdict (``captureReason``: no transcript, unavailable, unsupported platform) says that nothing automatic can capture it. None otherwise, so the
    key leaves the index when the content arrives. The status is in the key so that rejected videos are never read when the worker asks for the rest."""
    parts = _medium_parts(reference)
    if parts is None or normalize_capture_state(reference.get("captureState")) in ("full", "running"):
        return None
    if reference.get(CAPTURE_REASON_FIELD) in SETTLED_CAPTURE_REASONS:
        return None
    corpus_id, medium, status = parts
    return f"{corpus_id}#{medium}#{NEEDS_CONTENT}#{status}"


def moved_content_key(held: str, reference: Mapping[str, Any]) -> str | None:
    """A held content-needed key after a vote or an archive: the same key with the new status, None when the Reference left every list. It needs no
    capture state, so a writer that read only part of a Reference cannot get it wrong."""
    parts = _medium_parts(reference)
    return None if parts is None else f"{held.rsplit('#', 1)[0]}#{parts[2]}"


def medium_key_patch(reference: Mapping[str, Any], **changes: Any) -> dict[str, Any]:
    """``{"mediumFeedKey": ...}`` (and ``contentNeededKey`` when the Reference holds one) for a vote or an archive written as a patch (``changes``
    overrides the Reference's fields, for example the next ``curationStatus``). {} for a Reference with no medium (stored, by its address, or an index
    key it still holds), so a patch for an ordinary page names no new field and works on a backend that does not have the index yet."""
    if not (reference.get("medium") or medium_of(reference.get("sourceUri")) or reference.get(MEDIUM_FEED_KEY_FIELD)):
        return {}
    merged = {**reference, **changes}
    patch = {MEDIUM_FEED_KEY_FIELD: medium_feed_key(merged)}
    held = reference.get(CONTENT_NEEDED_KEY_FIELD)
    if held:
        patch[CONTENT_NEEDED_KEY_FIELD] = moved_content_key(str(held), merged)
    return patch


def source_day(value: Any) -> str | None:
    """The ISO day (``YYYY-MM-DD``) a stored ``sourcePublishedAt`` begins with, or None. Only a value that starts with a real calendar day sorts correctly as text,
    so only such a Reference is in the topic scope index; a value in any other form (a prose date, a bare year) is in no period."""
    text = str(value or "").strip()
    if len(text) < 10 or not (text[:4].isdigit() and text[4] == "-" and text[5:7].isdigit() and text[7] == "-" and text[8:10].isdigit()) or (len(text) > 10 and text[10] not in "T "):
        return None
    try:
        datetime.strptime(text[:10], "%Y-%m-%d")
    except ValueError:
        return None
    return text[:10]


def topic_date_basis(reference: Mapping[str, Any]) -> str:
    """``"source"`` when the Reference's ``sourcePublishedAt`` begins with an ISO day (it is placed by the date it was published), else ``"arrival"`` (placed by the
    date it reached the newsroom). Ryan 2026-12-12: a Reference with no source publication date is placed by its arrival, and an analysis says so."""
    return "source" if source_day(reference.get("sourcePublishedAt")) is not None else "arrival"


def topic_date(reference: Mapping[str, Any]) -> str:
    """The sort value of the topic scope index: the stored ``sourcePublishedAt`` when it begins with an ISO day (kept as stored, time of day included, so it sorts
    where the source date always sorted), otherwise the arrival instant (``public_arrival``: the stored ``feedArrivalAt``, else the derived arrival). Both begin with
    an ISO day, so a period is one range of days whichever placed the Reference."""
    if topic_date_basis(reference) == "source":
        return str(reference["sourcePublishedAt"]).strip()
    return public_arrival(reference)


def topic_scope_key(reference: Mapping[str, Any]) -> str | None:
    """The partition of the topic scope index: ``<corpusId>#<sectionId>`` (``<corpusId>#none`` without a Section) for a current, accepted, not archived Reference;
    None otherwise, so a rejected, pending, archived or superseded Reference is in no scope. Every such Reference has a ``topic_date``, so none is left out for want of
    a source date."""
    if reference.get("versionState") not in (None, "current") or not reference.get("corpusId"):
        return None
    if normalize_reference_curation_status(reference.get("curationStatus")) != "accepted":
        return None
    section = str(reference.get("curationSectionId") or "").strip() or NO_SECTION
    return f"{reference['corpusId']}#{section}"


def topic_scope_fields(reference: Mapping[str, Any]) -> dict[str, str | None]:
    """``{"topicScopeKey": ..., "topicDate": ...}`` for a Reference, both None when it is in no scope. The two are written together by every writer of the key."""
    key = topic_scope_key(reference)
    return {TOPIC_SCOPE_KEY_FIELD: key, TOPIC_DATE_FIELD: topic_date(reference) if key else None}


def topic_scope_patch(reference: Mapping[str, Any], **changes: Any) -> dict[str, Any]:
    """``{"topicScopeKey": ..., "topicDate": ...}`` for a vote, a Section change or an archive written as a patch (``changes`` overrides the Reference's fields). {} for a
    Reference that neither has the key nor will, so a patch for an ordinary row names no new field and works on a backend that does not have the attribute yet."""
    wanted = topic_scope_fields({**reference, **changes})
    held = reference.get(TOPIC_SCOPE_KEY_FIELD) or reference.get(TOPIC_DATE_FIELD)
    return wanted if wanted[TOPIC_SCOPE_KEY_FIELD] or held else {}


def stored_probability(value: Any) -> float | None:
    """The stored original prediction as a number in 0..1, or None when the row has none. Only a finite number counts: a missing prediction is never a number
    (the rule ``home_page/export.stored_prediction`` publishes by, which cannot be imported here)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return min(1.0, max(0.0, float(value)))


def public_arrival(reference: Mapping[str, Any]) -> str:
    """The arrival a public key sorts by: the stored ``feedArrivalAt`` (fixed when the row first arrived, and carried to later versions), else the derived one."""
    return _instant(reference.get("feedArrivalAt")) or arrival_at(reference)


def public_feed_keys(reference: Mapping[str, Any], *, probability: float | None = None) -> dict[str, str | None]:
    """``{"publicFeedKey", "publicOrderKey"}``: the sparse index a public block reads (docs/plans/public-blocks-from-indexes.md). Both None when the row cannot be public.

    * not the current version, no corpus, rejected or archived: no keys.
    * accepted: partition ``<corpusId>#accepted``, sort ``p<P to six places>#<arrival>#<id>`` (``n#...`` when it was never scored, so the scored sort first).
    * pending with a stored prediction of at least 0.5: partition ``<corpusId>#recommended#<UTC day of arrival>``, sort ``p<P>#<arrival>#<id>``.
    * pending with no prediction or a prediction below 0.5: no keys. An unpredicted row is never treated as 0.5.

    The sort uses the Cyclotron's ORIGINAL prediction (``probability`` overrides the stored one), which a vote and a re-delivery never rewrite, so a pending
    row's keys are written once. Star ratings are private and change often: they are in no key.
    """
    empty: dict[str, str | None] = {PUBLIC_FEED_KEY_FIELD: None, PUBLIC_ORDER_KEY_FIELD: None}
    if reference.get("versionState") not in (None, "current") or not reference.get("corpusId"):
        return empty
    status = normalize_reference_curation_status(reference.get("curationStatus"))
    stored = stored_probability(probability if probability is not None else reference.get("predictedAcceptProbability"))
    arrival = public_arrival(reference)
    identifier = str(reference["id"])
    corpus_id = str(reference["corpusId"])
    if status == "accepted":
        order = f"n#{arrival}#{identifier}" if stored is None else f"p{stored:.6f}#{arrival}#{identifier}"
        return {PUBLIC_FEED_KEY_FIELD: f"{corpus_id}#{PUBLIC_ACCEPTED}", PUBLIC_ORDER_KEY_FIELD: order}
    if status == "pending" and stored is not None and stored >= RECOMMENDED_FLOOR:
        return {PUBLIC_FEED_KEY_FIELD: f"{corpus_id}#{PUBLIC_RECOMMENDED}#{arrival[:10]}", PUBLIC_ORDER_KEY_FIELD: f"p{stored:.6f}#{arrival}#{identifier}"}
    return empty


def public_key_patch(reference: Mapping[str, Any], **changes: Any) -> dict[str, Any]:
    """The public keys for a vote or an archive written as a patch (``changes`` overrides the Reference's fields, for example the next ``curationStatus``).

    {} for a row that neither has keys nor will have them, so a patch for an ordinary row names no new field and works on a backend that does not have the
    attributes yet. The Reference must be read whole enough to carry its prediction and arrival: a vote that moves a row into or out of the index needs
    them, and a writer that read only part of a row would write the wrong key (the chat tool's query selects them for that reason).
    """
    merged = {**reference, **changes}
    wanted = public_feed_keys(merged)
    if not (wanted[PUBLIC_FEED_KEY_FIELD] or reference.get(PUBLIC_FEED_KEY_FIELD)):
        return {}
    return wanted


def star_feed_key(corpus_id: Any, stars: Any) -> str | None:
    """The star partition a Reference is in: ``<corpusId>#stars#<n>`` for a whole star rating of 1 to 5, None when it has none or no corpus.

    Not part of ``feed_keys``: callers spread those keys on partial patches whose input may lack ``starRating``, which would wrongly clear it.
    A star write sets it; the index is sparse, so an unstarred Reference is in no star partition. It ignores the feed state: the reader drops
    a row with no ``feedStateKey`` (archived or superseded) instead.
    """
    if not corpus_id or isinstance(stars, bool) or not isinstance(stars, (int, float)) or not math.isfinite(stars) or stars != int(stars) or not 1 <= stars <= 5:
        return None
    return f"{corpus_id}#stars#{int(stars)}"


def prediction_sort_key(probability: float | None, arrival: str, reference_id: str) -> str:
    chosen = UNDECIDED_PROBABILITY if probability is None else min(1.0, max(0.0, float(probability)))
    return f"{chosen:.6f}#{arrival}#{reference_id}"


def feed_keys(reference: Mapping[str, Any], *, probability: float | None = None) -> dict[str, Any]:
    """The three feed keys for a Reference as it stands. ``probability`` overrides the one stored on the Reference."""
    arrival = arrival_at(reference)
    stored = probability if probability is not None else reference.get("predictedAcceptProbability")
    keys = {"feedStateKey": feed_state_key(reference), "feedArrivalAt": arrival,
            "predictionSortKey": prediction_sort_key(stored, arrival, str(reference["id"]))}
    # The medium key is sparse: written when the Reference has one, cleared only when it is currently set. Never an explicit null on a Reference
    # that has none, because a null on an index key attribute of a new row is not a missing attribute.
    wanted = medium_feed_key(reference)
    if wanted or reference.get("mediumFeedKey"):
        keys["mediumFeedKey"] = wanted
    needed = content_needed_key(reference)
    if needed or reference.get(CONTENT_NEEDED_KEY_FIELD):
        keys[CONTENT_NEEDED_KEY_FIELD] = needed
    scope = topic_scope_fields({**reference, "feedArrivalAt": reference.get("feedArrivalAt") or arrival})   # sparse like the medium key: set when it applies, cleared only when held, never a null on a row that has none
    if scope[TOPIC_SCOPE_KEY_FIELD] or reference.get(TOPIC_SCOPE_KEY_FIELD) or reference.get(TOPIC_DATE_FIELD):
        keys.update(scope)
    # The public keys are sparse too: set when the row can be public, cleared only when it currently holds them, never a null on a row that has none.
    public = public_feed_keys({**reference, "feedArrivalAt": reference.get("feedArrivalAt") or arrival}, probability=probability)
    if public[PUBLIC_FEED_KEY_FIELD] or reference.get(PUBLIC_FEED_KEY_FIELD):
        keys.update(public)
    return keys


def original_prediction_fields(reference: Mapping[str, Any], *, label: str | None, positive_label: str | None, confidence: Any,
                               decided_at: str) -> dict[str, Any]:
    """The fields that record a Reference's first prediction, or {} when it already has one (the original is never rewritten)."""
    if reference.get("predictionDecidedAt"):
        return {}
    probability = accept_probability(label, positive_label, confidence)
    return {"predictedAcceptProbability": probability, "predictionDecidedAt": _instant(decided_at) or decided_at,
            **feed_keys(reference, probability=probability)}


def stale_star_feed_key(reference: Mapping[str, Any]) -> dict[str, Any]:
    """``{"starFeedKey": wanted}`` when the stored star partition differs from what the Reference's stars and corpus say, else empty."""
    wanted = star_feed_key(reference.get("corpusId"), reference.get("starRating"))
    return {} if reference.get("starFeedKey") == wanted else {"starFeedKey": wanted}


def stale_feed_keys(reference: Mapping[str, Any]) -> dict[str, Any]:
    """The feed keys that differ from what ``feed_keys`` says now (empty when they are right)."""
    wanted = feed_keys(reference)
    wanted.pop(MEDIUM_FEED_KEY_FIELD, None)   # the medium key belongs to `papyrus references backfill-medium`, which writes medium and key together
    wanted.pop(CONTENT_NEEDED_KEY_FIELD, None)   # so does the content-needed key
    for field in PUBLIC_KEY_FIELDS:   # and the public keys belong to `papyrus references backfill-public-fields`, which writes them with the card fields
        wanted.pop(field, None)
    return {key: value for key, value in wanted.items() if reference.get(key) != value}
