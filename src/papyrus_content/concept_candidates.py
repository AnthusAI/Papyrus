"""The Concepts a merge, a change of kind or a create has to look at, found through the indexes (never a table scan).

The plans in ``knowledge_snapshot`` (``merge_plan``, ``retype_plan``, ``add_plan``) take "the rows to check names against". Those are not every Concept: they are the
Concepts that could answer to one of the names in question, and a name is a label row (``entity_labels``) found by one query on the name index. A Concept is found
by its node key, id or lineage id with the node-key and lineage indexes. The cost of a change follows the names it touches, not the size of the catalogue.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .entity_labels.keys import CONCEPT, fold
from .entity_labels.lookup import current_nodes, lookup_languages
from .entity_labels.store import LabelStore
from .knowledge_snapshot.entity_duplicates import default_rules
from .knowledge_snapshot.entity_review import EntityReviewError
from .knowledge_snapshot.keys import entity_key, kind_key
from .knowledge_snapshot.registry import alias_identity


def find_current_node(client: Any, identifier: str) -> dict:
    """The one current Concept whose node key, id or lineage id is ``identifier``: a record read and two index queries."""
    wanted = identifier.strip()
    found: dict[str, dict] = {}
    row = client.get_record("SemanticNode", wanted) if wanted else None
    for candidate in ([row] if row else []) + (list(client.list_by_index("semanticNodesByNodeKey", wanted)) + list(client.list_by_index("semanticNodesByLineage", wanted)) if wanted else []):
        if candidate.get("versionState", "current") == "current":
            found[candidate["id"]] = dict(candidate)
    if not found:
        raise EntityReviewError(f"No entity {identifier!r} (give a node key, id or lineage id).")
    if len(found) > 1:
        raise EntityReviewError(f"{identifier!r} names {len(found)} entities: " + ", ".join(sorted(found)))
    return next(iter(found.values()))


def _spellings(name: str) -> list[str]:
    """The ways one name can be filed as a label: as folded, with punctuation read as spaces, and with each leading article or conjunction added or taken off
    (the duplicate rules treat ``The NTSB`` and ``NTSB`` as one name)."""
    leading = sorted(default_rules().leading_words)
    spaced = alias_identity(name)
    words = spaced.split()
    bare = " ".join(words[1:]) if len(words) > 1 and words[0] in leading else spaced
    return list(dict.fromkeys(text for text in [fold(name), spaced, bare, *(f"{word} {bare}" for word in leading)] if text))


def nodes_named(client: Any, names: Iterable[str], *, languages: Iterable[str | None] = ()) -> list[dict]:
    """The current Concepts with a name, another name or a hashtag that is one of ``names`` (any spelling ``_spellings`` lists), in the languages asked and the
    site's primary language: one query per spelling and language, then one lineage read per Concept found. Callers check the names themselves."""
    labels = LabelStore(client)
    wanted_languages = list(dict.fromkeys([*(tag for tag in languages if tag), *lookup_languages(client, None)]))
    lineages: list[str] = []
    for name in names:
        for spelling in _spellings(str(name)):
            for language in wanted_languages:
                lineages.extend(str(row["entityId"]) for row in labels.named(language, spelling, CONCEPT))
    return list(current_nodes(client, lineages).values())


def clash_candidates(client: Any, kind: str, names: Iterable[str], *, languages: Iterable[str | None] = ()) -> list[dict]:
    """The Concepts a create or a merge compares names with: those that answer to one of ``names``, and the Concept whose node key is the one the name makes
    (the key is what two names with one identity share)."""
    names = [name for name in names if str(name or "").strip()]
    found = {row["id"]: row for row in nodes_named(client, names, languages=languages)}
    for name in names:
        key = entity_key(kind, name)
        for row in client.list_by_index("semanticNodesByNodeKey", key) if key else ():
            if row.get("versionState", "current") == "current":
                found.setdefault(row["id"], dict(row))
    return list(found.values())


def candidates_for_create(client: Any, kind: str, name: str, names: Iterable[str], *, languages: Iterable[str | None] = ()) -> list[dict]:
    """Every Concept ``add_plan`` has to look at to create ``name`` (with the other ``names`` it will carry): those that answer to a name or share its key
    (``clash_candidates``), and those the fuzzy rules could match (``concept_match_keys.fuzzy_candidates``), all through the indexes."""
    from .concept_match_keys import fuzzy_candidates

    found = {row["id"]: row for row in clash_candidates(client, kind_key(kind), names, languages=languages)}
    for row in fuzzy_candidates(client, kind, [name]):
        found.setdefault(row["id"], row)
    return list(found.values())
