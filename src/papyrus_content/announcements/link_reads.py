"""The read side of the two relations (``links.py`` writes them): a Story's Announcements and an Announcement's Stories, each one indexed query.

It holds nothing that needs PyYAML, so the image service function, which does not carry it, can read where a Story was announced (``lines.py``). ``links.py`` writes the rows
and re-exports these names."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .records import ANNOUNCEMENT_KIND, ANNOUNCES, STORY_KIND

CURRENT = "current"
BY_OBJECT = "semanticRelationsByObjectState"
BY_SUBJECT = "semanticRelationsBySubjectState"


@dataclass(frozen=True)
class StoryRef:
    """A Story as an Announcement saw it: the lineage, the version row that was read and its number."""

    lineage_id: str
    item_id: str
    version_number: int


def announcements_of_story(client, lineage_id: str) -> list[dict[str, Any]]:
    """The ``announces`` links that point at a Story, from the object-state index: one indexed query, never a list of the table."""
    return client.list_by_index(BY_OBJECT, f"{STORY_KIND}#{lineage_id}#{CURRENT}", sort_eq=ANNOUNCES)


def stories_of_announcement(client, announcement_id: str) -> list[dict[str, Any]]:
    """The Stories an Announcement is about, from the subject-state index."""
    rows = client.list_by_index(BY_SUBJECT, _subject_key(announcement_id))
    return [row for row in rows if row.get("predicate") == ANNOUNCES]


def stories_of_announcements(client, announcement_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """``stories_of_announcement`` for a page of Announcements, read in batched requests (``index_many``: 25 partitions to one request), not one request each."""
    found = client.index_many(BY_SUBJECT, [_subject_key(announcement_id) for announcement_id in announcement_ids])
    return {announcement_id: [row for row in found.get(_subject_key(announcement_id), []) if row.get("predicate") == ANNOUNCES] for announcement_id in announcement_ids}


def _subject_key(announcement_id: str) -> str:
    return f"{ANNOUNCEMENT_KIND}#{announcement_id}#{CURRENT}"
