"""``papyrus topics model`` (PPY-5e07e7): the dry run that says exactly what an analysis would read. Mixed into ``command_runner.StaffReads`` so the hosted tools and the
command line run the same handler. The fit itself arrives with PPY-db5dfc; until then a call without ``--dry-run`` says so.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Callable, Mapping


def _today(time_zone: str | None):
    from zoneinfo import ZoneInfo

    try:
        zone = ZoneInfo(time_zone) if time_zone else timezone.utc
    except Exception:   # noqa: BLE001 - an unknown zone name falls to UTC, the zone `papyrus today` also uses
        zone = timezone.utc
    return datetime.now(zone).date()


def default_vector_reader() -> Callable[[list[str]], Mapping[str, Mapping[str, Any]]]:
    """The vector index's metadata read: the site's index from the environment (the hosted tools function) or from amplify_outputs.json (the command line)."""
    from papyrus_knowledge_query import vector_index

    arn = (os.environ.get("PAPYRUS_S3_VECTOR_INDEX_ARN") or vector_index._vector_index_from_outputs() or "").strip()
    if not arn:
        from .command_runner import Unavailable

        raise Unavailable("This site's vector index is not known here; sign in to the site with papyrus login.")
    return lambda keys: vector_index._get_vector_metadata(arn, keys)


class StaffTopics:
    #: A stand-in for the vector metadata read (tests); None reads the site's index.
    vector_metadata_reader: Callable[[list[str]], Mapping[str, Mapping[str, Any]]] | None = None

    def topics_model(self, principal, *, section=None, period=None, fromDay=None, toDay=None, sample=None, seed=None, dryRun=False) -> dict:
        from . import topic_dry_run, topic_sample
        from .command_runner import InvalidArgument, NotFound
        from .editorial_context import find_section
        from .story_reference_list import list_time_zone

        self._require_staff(principal)
        self._reference_scope()
        if not dryRun:
            raise InvalidArgument("Fitting an analysis is not available yet: give --dry-run to see what it would read.", field="dryRun")
        size = topic_sample.DEFAULT_SAMPLE if sample is None else sample
        if not isinstance(size, int) or isinstance(size, bool) or size < 1:
            raise InvalidArgument("Invalid argument: sample. Give a whole number of at least 1.", field="sample")
        today = _today(list_time_zone(self.client, "today", hosted=self.groups is not None))
        try:
            first, last, label = topic_sample.resolve_period(period, fromDay, toDay, today)
            topic_dry_run.topic_scope.range_of(first, last)
        except ValueError as error:
            raise InvalidArgument(str(error), field="period") from None
        section_id = None
        if section:
            found = find_section(self.client, section)
            if not found:
                raise NotFound(f"No Section is named {' '.join(str(section).split())[:80]!r}.")
            section_id = str(found["id"])
        from .editorial_context import hosted_publication

        publication = hosted_publication(self.client)
        answer, _saved = topic_dry_run.dry_run(
            self.client, site=publication["key"], corpus_id=publication["corpusId"], section_id=section_id, first=first, last=last, period=label, sample=size, seed=seed,
            read_vectors=self.vector_metadata_reader or default_vector_reader())
        return answer
