"""Hashtags for an X announcement: concepts as input, hashtags chosen by their activity on X (PPY-d40025, PPY-ab68be).

A hashtag is only worth posting if people use it. The drafting model proposes up to ``MAX_CANDIDATES`` short hashtags readers would search for, grounded in the Story's text and its
concepts; each candidate is counted on X (the posts that used it in the last seven days, through Caducus's X channel); and ``choose_by_activity`` keeps at most ``MAX_HASHTAGS``
whose count reaches ``MIN_RECENT_POSTS``. No candidate clearing it means no hashtag, and a count that cannot be had (X refused, the budget is reached, the channel is paused or not wired)
means no hashtag too: the post is never held for it.

``story_hashtags`` reads the Story's accepted concepts (the name part of each tagged concept's node key, in CamelCase, most-used concept first). They are an input to the model, not a menu:
Ryan, 2026-12-04: the CamelCased concept names looked dumb and drove no traffic. It writes nothing.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

ACCEPTED = "accepted"
#: The predicate of a concept tag (``reference_links.TAGGED_WITH``, repeated here for the same reason: that module pulls in PyYAML).
TAGGED_WITH = "tagged_with"
#: A node key is ``<kind>--<name>``. Read here, not through ``knowledge_snapshot.keys``: the image service function that serves the door carries no PyYAML, which that package pulls in.
KEY_SEPARATOR = "--"
#: X reads a hashtag as letters, digits and underscores that are not all digits.
VALID = re.compile(r"^(?=.*[A-Za-z_])[A-Za-z0-9_]{2,40}$")

#: How many hashtags the model may propose for the activity check. Each costs one count request, so this bounds the spend per draft (8 x the counts price).
MAX_CANDIDATES = 8
#: How many hashtags a post may carry. Derived from practice on X (more than two reads as spam), not from the API.
MAX_HASHTAGS = 2
#: The longest hashtag proposed. A hashtag people search for is short, and a short bound lets the draft reserve room for it.
MAX_TAG_LENGTH = 24
#: The fewest posts a hashtag must have had on X in the last seven days to be used: a tag below it is a tag nobody is reading. Chosen, not derived from X: about seven posts a day is
#: the line between a tag with a live audience and one that is only ever our own post. Raise it if the tags chosen are still quiet; the count is the evidence, recorded on every Delivery.
MIN_RECENT_POSTS = 50
CANDIDATE = re.compile(rf"^(?=.*[A-Za-z_])[A-Za-z0-9_]{{2,{MAX_TAG_LENGTH}}}$")


def camel_case(name: str) -> str:
    """``voice-cloning`` gives ``VoiceCloning``; a part that is already capitalised or an acronym (``AI``) keeps its letters."""
    parts = [part for part in re.split(r"[^A-Za-z0-9]+", name) if part]
    return "".join(part if part[:1].isupper() else part[:1].upper() + part[1:] for part in parts)


def concept_name_part(node_key: str) -> str:
    kind_part, separator, name_part = str(node_key or "").partition(KEY_SEPARATOR)
    return name_part if kind_part and separator else ""


def hashtag_for(node_key: str) -> str:
    """``#VoiceCloning`` for ``concept--voice-cloning``, or ``""`` when the name cannot be a hashtag."""
    word = camel_case(concept_name_part(node_key))
    return f"#{word}" if VALID.match(word) else ""


def _uses(client: Any, node_lineage: str) -> int:
    """How many Stories carry this concept as a current tag."""
    rows = client.list_by_index("semanticRelationsByObjectState", f"semanticNode#{node_lineage}#current")
    return len({row.get("subjectLineageId") for row in rows if row.get("predicate") == TAGGED_WITH and row.get("subjectKind") == "item"})


def story_hashtags(client: Any, lineage_id: str) -> list[str]:
    """The Story's hashtags, most-used concept first, each once. Empty when it carries no accepted concept."""
    rows = [row for row in client.list_by_index("semanticRelationsBySubjectState", f"item#{lineage_id}#current")
            if row.get("predicate") == TAGGED_WITH and row.get("objectKind") == "semanticNode" and row.get("objectId")]
    nodes = client.get_records_by_id("SemanticNode", [str(row["objectId"]) for row in rows]) if rows else {}
    found: dict[str, tuple[int, str]] = {}
    for row in rows:
        node = nodes.get(str(row["objectId"])) or {}
        if node.get("status") != ACCEPTED:
            continue
        tag = hashtag_for(str(node.get("nodeKey") or ""))
        if tag and tag.lower() not in {key.lower() for key in found}:
            found[tag] = (_uses(client, str(node.get("lineageId") or row.get("objectLineageId") or "")), tag)
    return [tag for _count, tag in sorted(found.values(), key=lambda pair: (-pair[0], pair[1].lower()))]


def candidates_from(values: Any) -> list[str]:
    """The model's proposed hashtags as ``#Tag`` each once (case aside), at most ``MAX_CANDIDATES``. A value that X would not read as one hashtag (a space, a symbol, all digits, too long) is dropped."""
    found: list[str] = []
    for value in values if isinstance(values, list) else []:
        tag = "#" + str(value).strip().lstrip("#")
        if CANDIDATE.match(tag[1:]) and tag.lower() not in {other.lower() for other in found}:
            found.append(tag)
    return found[:MAX_CANDIDATES]


class Activity:
    """Counts hashtags on X through ``count`` (``query -> posts in the last seven days``; raises when it cannot). Each hashtag is counted once however many drafts ask. The first failure stops
    the lookups (a pause, a budget or an outage will not lift between two requests), keeps its reason in ``error`` and leaves the rest uncounted."""

    def __init__(self, count: Callable[[str], int]):
        self._count = count
        self._seen: dict[str, int] = {}
        self.error: str | None = None

    def counts(self, tags: list[str]) -> dict[str, int]:
        for tag in tags:
            if self.error is not None:
                break
            if tag.lower() not in self._seen:
                try:
                    self._seen[tag.lower()] = int(self._count(tag))
                except Exception as error:  # noqa: BLE001 - a hashtag is optional: whatever went wrong, the post goes without
                    self.error = str(error) or type(error).__name__
        return {tag: self._seen[tag.lower()] for tag in tags if tag.lower() in self._seen}


def choose_by_activity(counts: Mapping[str, int]) -> list[str]:
    """At most ``MAX_HASHTAGS`` of the counted hashtags that reach ``MIN_RECENT_POSTS``: the more specific first (fewer posts, so a niche people look in rather than a crowd that scrolls past), then the
    shorter, then alphabetical so the choice is stable. Empty when none reaches it."""
    active = [tag for tag, posts in counts.items() if posts >= MIN_RECENT_POSTS]
    return sorted(active, key=lambda tag: (counts[tag], len(tag), tag.lower()))[:MAX_HASHTAGS]


def hashtag_check(candidates: list[str], counts: Mapping[str, int], chosen: list[str], error: str | None) -> dict[str, Any]:
    """The Delivery's record of the choice: every candidate with its count (``None`` when it was never counted), the threshold and the choice, and why counting stopped if it did. It never fails the draft."""
    return {"name": "hashtags", "passed": True, "problems": [], "threshold": MIN_RECENT_POSTS, "chosen": list(chosen),
            "candidates": [{"tag": tag, "posts": counts.get(tag)} for tag in candidates], **({"lookupError": error} if error else {})}
