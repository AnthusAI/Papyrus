"""An editor's star rating of a Reference, where the pages that size and order by it read it.

``references.json`` is readable by anyone, so it carries no star count (``export.py``). The count is kept with the private state the home-page task keeps
(``state_store.py``: one ``Standing`` per public key, in the projection lock table). When the projection reads the file to build pages it puts the counts back
on the records it holds in memory, by key (``with_ratings``), so the sizes, the ``minStars`` filter, the order inside a bucket and the digests of the pages
are what they were when the file held them.

There is no stand-in. A site that lists ``stars`` and cannot find its ratings, or finds ratings that do not hold a record of the file, stops with
``ReferenceRatingsUnavailable``: drawing every Reference as unrated would write wrong pages. A file written before the count left it still names ``stars``
in its ``fields``; it holds the ratings itself and is read as it is (``projection/standard/home_page.py``) until the next snapshot replaces it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ..quality_ranking import valid_stars
from .export import PUBLIC_REFERENCE_FIELDS, RATING_BEFORE, RATING_FIELD, STATUS_ACCEPTED, Standing

Ratings = Mapping[str, "int | None"]
RatingsReader = Callable[[], Ratings]
REBUILD = "run `papyrus system pages write-home-page-snapshot` (or let the home-page-snapshot task run) to rebuild it"


class ReferenceRatingsUnavailable(ValueError):
    """The site sizes and orders its References by stars, and the private ratings are not there to read."""


def ratings_of(entries: Mapping[str, Standing]) -> dict[str, int | None]:
    """``{public key: the rating an accepted Reference shows}`` of the private state's entries; None for a Reference nobody rated and for a pending one."""
    return {key: standing.rating for key, standing in entries.items()}


def with_ratings(document: dict[str, Any], ratings: Ratings | None, where: str) -> None:
    """Put ``stars`` on every record of ``document`` (in place), where the file used to carry it: just before ``confidence``, None unless the Reference is accepted and rated."""
    accepted = [record for record in document["references"] if isinstance(record, dict) and record.get("key") and record.get("status") == STATUS_ACCEPTED]
    if ratings is None and accepted:
        raise ReferenceRatingsUnavailable(
            f"{where} lists References and this site sizes and orders them by stars (homePage.references.fields), but there are no private ratings to read here. "
            f"They are kept in the site's projection lock table; a run that cannot reach it (a local build) must not write pages. Run it where the site's backend is reachable, or {REBUILD}."
        )
    ratings = ratings or {}   # no accepted Reference: nothing to look up, and every record is drawn as it always was, with ``stars`` None
    missing = sorted(str(record["key"]) for record in accepted if str(record["key"]) not in ratings)
    if missing:
        raise ReferenceRatingsUnavailable(
            f"The private ratings do not match {where}: {len(missing)} of its {len(accepted)} accepted References have no entry ({', '.join(missing[:3])}{', ...' if len(missing) > 3 else ''}). "
            f"The ratings were written for another version of the file; {REBUILD}."
        )
    position = PUBLIC_REFERENCE_FIELDS.index(RATING_BEFORE)
    for index, record in enumerate(document["references"]):
        if not isinstance(record, dict) or not record.get("key"):
            continue
        rating = valid_stars(ratings[str(record["key"])]) if record.get("status") == STATUS_ACCEPTED else None   # a pending one is never rated
        rated: dict[str, Any] = {}
        for name, value in record.items():
            if name == RATING_FIELD:
                continue   # a file written before the count left it: the private rating is the one the pages use
            if RATING_FIELD not in rated and (name in PUBLIC_REFERENCE_FIELDS[position:] or name not in PUBLIC_REFERENCE_FIELDS):
                rated[RATING_FIELD] = rating
            rated[name] = value
        rated.setdefault(RATING_FIELD, rating)
        document["references"][index] = rated
