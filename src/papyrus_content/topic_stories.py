"""Topics joined to our own Stories: what we have not covered, and new evidence for a Story (PPY-1d205c).

For each topic of a stored analysis, the Stories linked to its member References through the existing story-reference links (``uses_evidence`` relations, whose role is
``consulted``, ``cited`` or ``based_on``; ``story_reporting.link_reference_to_story``). Read by the relation index on the Reference for the topic's members only (25 Reference
keys to a request), then each linked Story's versions without their text (25 Story keys to a request): the reads grow with the members, never with the site. No model call, no new
record. A Story of any stage and status counts, a spiked one included: the topic shows the Story and its stage and is not uncovered.

New evidence: a member whose source date is after the day the linked Story last changed. (A member's arrival in the newsroom is not stored in the analysis, so the source date is the
stand-in; a Reference imported late with an old source date does not show here.)
"""
from __future__ import annotations

import json
from typing import Any, Mapping, Sequence

from .item_stars import item_stars
from .reference_feed_keys import source_day
from .story_reporting import STORY_REFERENCE_PREDICATE

RELATIONS = "semanticRelationsByObjectState"
VERSIONS = "itemVersionsLightByLineage"


def reference_links(client: Any, lineage_ids: Sequence[str]) -> dict[str, list[dict[str, Any]]]:
    """``{reference lineage id: [{"storyLineageId", "role"}]}`` for the References that have Story links (those with none are absent)."""
    keys = {f"reference#{lineage}#current": lineage for lineage in dict.fromkeys(lineage_ids)}
    found: dict[str, list[dict[str, Any]]] = {}
    for key, rows in client.index_many(RELATIONS, list(keys)).items():
        for row in rows:
            if row.get("predicate") != STORY_REFERENCE_PREDICATE or row.get("subjectKind") != "item" or not row.get("subjectLineageId"):
                continue
            metadata = row.get("metadata")
            if isinstance(metadata, str):
                try:
                    metadata = json.loads(metadata or "{}")
                except ValueError:
                    metadata = {}
            found.setdefault(keys[key], []).append({"storyLineageId": str(row["subjectLineageId"]), "role": (metadata or {}).get("role", "consulted")})
    return found


def story_states(client: Any, story_lineage_ids: Sequence[str]) -> dict[str, dict[str, Any]]:
    """``{story lineage id: {"title", "stage", "status", "stars", "published", "lastChangedAt"}}`` from each Story's newest version; ``published`` is true when any version was published, ``stars`` the newest version's rating (1 to 5) or None."""
    out: dict[str, dict[str, Any]] = {}
    if not story_lineage_ids:
        return out
    for lineage, rows in client.index_many(VERSIONS, list(dict.fromkeys(story_lineage_ids))).items():
        versions = [row for row in rows if row]
        if not versions:
            continue
        newest = max(versions, key=lambda row: int(row.get("versionNumber") or 0))
        out[lineage] = {"title": newest.get("headline") or newest.get("title"), "stage": newest.get("stage"), "status": newest.get("status"),
                        "stars": item_stars(newest), "published": any(row.get("status") == "published" for row in versions), "lastChangedAt": newest.get("versionCreatedAt") or newest.get("updatedAt")}
    return out


def join_topics(client: Any, topics: Sequence[Mapping[str, Any]]) -> dict[int, dict[str, Any]]:
    """``{topic id: {"stories": [...], "newEvidence": [...]}}`` for the topics given."""
    members = {str(member["lineageId"]) for topic in topics for member in topic["members"] if member.get("lineageId")}
    links = reference_links(client, sorted(members))
    states = story_states(client, sorted({link["storyLineageId"] for rows in links.values() for link in rows}))
    result: dict[int, dict[str, Any]] = {}
    for topic in topics:
        stories: dict[str, dict[str, Any]] = {}
        for member in topic["members"]:
            for link in links.get(str(member.get("lineageId")), []):
                state = states.get(link["storyLineageId"], {})
                story = stories.setdefault(link["storyLineageId"], {"storyLineageId": link["storyLineageId"], "title": state.get("title"), "stage": state.get("stage"),
                                                                   "status": state.get("status"), "stars": state.get("stars"), "published": bool(state.get("published")), "lastChangedAt": state.get("lastChangedAt"), "roles": [], "linkedMembers": []})
                if link["role"] not in story["roles"]:
                    story["roles"].append(link["role"])
                story["linkedMembers"].append(member["lineageId"])
        evidence = []
        for story in stories.values():
            changed = source_day(story.get("lastChangedAt"))
            for member in topic["members"]:
                day = source_day(member.get("topicDate"))
                if changed and day and day > changed and member["lineageId"] not in story["linkedMembers"]:
                    evidence.append({"storyLineageId": story["storyLineageId"], "referenceLineageId": member["lineageId"], "sourcePublishedAt": member.get("sourcePublishedAt"), "topicDate": member["topicDate"], "datedBy": member.get("datedBy")})
        result[int(topic["topicId"])] = {"stories": sorted(stories.values(), key=lambda row: str(row["storyLineageId"])), "newEvidence": evidence}
    return result
