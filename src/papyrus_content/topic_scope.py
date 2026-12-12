"""Read the References a topic analysis would look at: a Section (or the whole publication) over a period on the source publication date (PPY-bbb4d0).

One range query per partition of the topic scope index (``listReferencesByTopicScopeAndTopicDate``, partition ``<corpusId>#<sectionId>``, sort ``topicDate``: the source publication date,
else the arrival date; Ryan 2026-12-12, PPY-2bb2a9):
a Section and a period is one query; the whole publication is one query per Section and one for the References with no Section, merged. The index is sparse and holds only
current, accepted, not archived References (one with no source date is placed by its arrival), and a scope read asks for the index's projected fields only (``graphql_authoring.TOPIC_DATE_FIELDS``),
so it reads index pages in proportion to the scope and never lists the Reference table. A Reference whose Section was deleted is not read by a publication read: the
Section list is the set of partitions.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Iterable, Mapping

from .reference_feed_keys import NO_SECTION, source_day
from .tenant_knowledge_keys import corpus_id_for_key

INDEX = "referencesByTopicScopeAndTopicDate"
PAST_THE_DAY = "~"   # sorts after every time of day that follows an ISO day ("T", " "), so a range that ends on a day includes the whole day


def day_of(value: str | date, name: str) -> str:
    """``YYYY-MM-DD`` for a date or an ISO day string; anything else is refused with the flag it came from."""
    text = value.isoformat() if isinstance(value, date) else str(value or "").strip()
    day = source_day(text) if len(text) == 10 else None
    if day is None:
        raise ValueError(f"{name} must be a calendar day written YYYY-MM-DD, not {text!r}.")
    return day


def range_of(first_day: str | date, last_day: str | date) -> tuple[str, str]:
    """The inclusive sort-key range of the days ``first_day`` to ``last_day``."""
    low, high = day_of(first_day, "from"), day_of(last_day, "to")
    if low > high:
        raise ValueError(f"The period starts after it ends: {low} to {high}.")
    return low, f"{high}{PAST_THE_DAY}"


def partitions(corpus_id: str, section_ids: Iterable[str] | None, publication_section_ids: Iterable[str] = ()) -> list[str]:
    """The index partitions a read covers: the named Sections, or (``section_ids`` None) every Section of the publication and the References with no Section."""
    if section_ids is None:
        section_ids = [*publication_section_ids, NO_SECTION]
    return [f"{corpus_id}#{section}" for section in dict.fromkeys(str(section) for section in section_ids)]


def read_scope(client: Any, *, site: str | None = None, corpus_id: str | None = None, section_id: str | None = None, from_day: str | date, to_day: str | date,
               section_ids: Iterable[str] | None = None) -> list[Mapping[str, Any]]:
    """The projected rows (``id lineageId versionNumber contentHash topicScopeKey topicDate sourcePublishedAt``) of the References in the scope, oldest topic date first.

    ``section_id`` names one Section (``"none"`` for the References with no Section); leave it out for the whole publication. ``section_ids`` is the publication's
    Section list when the caller already holds it (otherwise it is read: two partition reads of the Section status index)."""
    if not (corpus_id or site):
        raise ValueError("A scope read needs the publication (site) or its corpus id.")
    corpus = corpus_id or corpus_id_for_key(str(site))
    low, high = range_of(from_day, to_day)
    if section_id is not None:
        wanted = partitions(corpus, [section_id])
    else:
        if section_ids is None:
            from .reference_section import sections_of

            section_ids = [str(row["id"]) for row in sections_of(client) if row.get("id")]
        wanted = partitions(corpus, None, section_ids)
    found: dict[str, Mapping[str, Any]] = {}
    for key in wanted:
        for row in client.list_by_index(INDEX, key, sort_condition={"between": [low, high]}):
            found.setdefault(str(row["id"]), row)
    return sorted(found.values(), key=lambda row: (str(row.get("topicDate") or ""), str(row["id"])))
