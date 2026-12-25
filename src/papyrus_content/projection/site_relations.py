"""What the published Stories say about other things, read once per projection so a page can keep readers on the site.

Three facts about a Story live in ``SemanticRelation`` rows, not in its front matter, and a page wants them:

* **Which References are linked to it.** The ``uses_evidence`` relations from the Story (an item) to an accepted Reference, in any role (``consulted``, ``cited``,
  ``based_on``, ``see_also`` or any label, or none): the one story-to-Reference link that ``papyrus stories references link`` writes from the command line and the
  connector alike. ``SiteRelations.references`` holds them with their role; the projector drops those the Story's own citations list already has and orders the rest.

* **Which Reference a Story is based on.** A ``uses_evidence`` relation whose metadata ``role`` is ``based_on`` points from the Story to an
  accepted Reference. A citation in another Story's list whose address matches that Reference's ``sourceUri`` links to our Story instead of the
  outside page (``markus_renderer/citations.py``, the ``internalUrl`` field).
* **Which concepts a Story is about.** ``mentions`` and ``related_to`` relations point from the Story to a ``SemanticNode`` whose ``nodeKey`` is
  ``editor_concept--<slug>``. When a published wiki page has that slug as its ``entityKey`` the Story page links to it.

* **Which Stories and References a concept page lists** (the Concept index, ``SiteRelations.concept_stories`` and ``concept_references``). The Stories are the
  inverse of ``concepts``: no new read. The References are one more indexed read: the concept nodes that have a public page by ``semanticNodesByNodeKey``
  (25 to a request) and the edges that point at them by ``semanticRelationsByObjectState`` (25 to a request). Only ``tagged_with`` and its legacy name
  ``related_to`` count there: ``mentions`` is text an extractor found, not an editor's association. Only keys are read, never a Reference row.

The read is bounded and goes through indexes only: the relations of the published Stories by ``semanticRelationsBySubjectState`` (25 Stories to a
request), the Reference rows of the ``based_on`` and ``see_also`` relations, one fetch for their union (25 to a request), and the SemanticNode rows of the concepts that have a public page
(25 to a request, to skip a rejected one). Machines on Machines (122 published Stories) costs about ten requests. The Concept index adds ``2 * ceil(Concepts with a
page / 25)`` requests. No table is scanned.

The result rides on the :class:`~papyrus_content.projection.model.SiteIndex` and is part of the projector's shared inputs, so a Story published
or withdrawn, a Reference accepted, or a concept page added changes the digest and the item pages are rendered again; a page whose bytes do not
change is not written.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..batched_reads import references_by_id
from ..concept_link_predicates import CONCEPT_KIND, CONCEPT_LINK_PREDICATES, REFERENCE_KIND
from ..reference_links import CONCEPT_TAG_PREDICATES
from ..story_from_reference import url_key
from ..story_reporting import BASED_ON, STORY_REFERENCE_PREDICATE

CONCEPT_NODE_PREFIX = "editor_concept--"
STATE_REJECTED = "rejected"
ACCEPTED = "accepted"


@dataclass(frozen=True)
class SiteRelations:
    """``based_on``: ``{url_key: item ids}`` of the published Stories based on the accepted Reference at that address.
    ``concepts``: ``{item id: concept slugs}`` of the concepts each published Story mentions or is related to, for slugs that have a published page."""

    based_on: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    concepts: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    #: ``{item id: item ids}`` of the published Stories each published Story is related to (``see_also`` between two Stories, read in both directions).
    related: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    #: ``{item id: references}`` of the accepted References linked to each published Story with a current ``uses_evidence`` edge (any role), newest linked first, each a
    #: plain mapping (:func:`_reference_entry`): never the captured text, never a Reference that is not accepted.
    references: Mapping[str, tuple[Mapping[str, Any], ...]] = field(default_factory=dict)
    #: ``{Reference row id: stars}`` of those References: the editors' private rating (the default three for one a person chose), read to order the rail and never put in a
    #: page's mapping. Only rated References are listed.
    reference_stars: Mapping[str, int] = field(default_factory=dict)
    #: ``{concept slug: item ids}`` of the published Stories each concept page lists: the inverse of ``concepts``, the item ids in the order of the published Stories.
    #: Derived from ``concepts``, so it is not part of :meth:`digest_input`.
    concept_stories: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    #: ``{concept slug: public Reference keys}`` of the References an editor tagged with each concept that has a page (``tagged_with``, or the legacy ``related_to``). Keys only
    #: (:func:`papyrus_content.home_page.export.public_key`): the records come from the public snapshot, so a Reference that is not public is simply not found there.
    concept_references: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def digest_input(self) -> list:
        return [
            sorted((key, list(ids)) for key, ids in self.based_on.items()),
            sorted((item, list(slugs)) for item, slugs in self.concepts.items()),
            sorted((item, list(ids)) for item, ids in self.related.items()),
            sorted((item, [sorted(entry.items()) for entry in found]) for item, found in self.references.items()),
            *([sorted(self.reference_stars.items())] if self.reference_stars else []),
            *([sorted((slug, sorted(keys)) for slug, keys in self.concept_references.items())] if self.concept_references else []),
        ]


EMPTY = SiteRelations()


def concept_slug(node_key_or_lineage: Any) -> str | None:
    """The slug of a concept node: what follows ``--`` in ``editor_concept--<slug>`` (or in the node's lineage id)."""
    text = str(node_key_or_lineage or "")
    marker = text.find(CONCEPT_NODE_PREFIX)
    return text[marker + len(CONCEPT_NODE_PREFIX):] or None if marker >= 0 else None


def concept_entity_key(node_key_or_lineage: Any) -> str | None:
    """The ``entityKey`` the wiki page of a concept carries: the bare slug of an editor Concept, the whole node key (``organization--google``) of any other kind.
    Read from a node key or from a lineage id (``semantic-node-<node key>``, with a tenant prefix on a shared stack)."""
    text = str(node_key_or_lineage or "")
    slug = concept_slug(text)
    if slug:
        return slug
    key = text.rsplit("semantic-node-", 1)[-1]
    return key if "--" in key and not key.startswith("--") else None


def _metadata(relation: Mapping[str, Any]) -> dict:
    value = relation.get("metadata")
    if isinstance(value, str) and value:
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def can_read_relations(client: Any) -> bool:
    """True for a client that answers the relation indexes (the authoring client, a test double). A snapshot, a fixture or an offline build has none:
    it gets no relations, and no error."""
    return hasattr(client, "index_many") or (
        hasattr(client, "list_semantic_relations_by_subject_state") and hasattr(client, "list_semantic_relations_by_object_state")
    )


def _relations_of(client: Any, keys: list[str]) -> dict[str, list[dict[str, Any]]]:
    if hasattr(client, "index_many"):
        return client.index_many("semanticRelationsBySubjectState", keys)
    return {key: list(client.list_semantic_relations_by_subject_state(key)) for key in keys}


def _rows_by_id(client: Any, model: str, ids: list[str]) -> dict[str, dict[str, Any]]:
    """The rows of ``ids`` (`get_many`, else one `get_record` each); none for a client that reads neither."""
    wanted = [value for value in dict.fromkeys(ids) if value]
    if hasattr(client, "get_many"):
        return client.get_many(model, wanted)
    if hasattr(client, "get_record"):
        return {value: row for value in wanted if (row := client.get_record(model, value))}
    return {}


def read_site_relations(client: Any, stories: Iterable[tuple], page_slugs: Iterable[str]) -> SiteRelations:
    """``stories`` are ``(item id, lineage id, published at)`` of the published Stories, each with a fourth member, the lineage of its language group, when it is a
    translation (see below); ``page_slugs`` the ``entityKey`` of every published wiki page.

    A translation has no relations of its own: the edges that say what a Story is about are written on the original. A translation's concepts are read through its
    language group, so the Spanish page of a Story shows the concepts the English one has. Its other relations (the sources it is based on, its related Stories) stay
    the original's: a translation is never the page a citation links to, and a related Story is linked from the original only.

    Stories are ordered newest first inside each address, so the first item id is the one a citation links to.
    """
    stories = [tuple(story) for story in stories]
    published = {story[1]: (story[0], story[2] or "") for story in stories if story[1]}
    through_group = {story[1]: story[3] for story in stories if story[1] and len(story) > 3 and story[3] and story[3] != story[1]}   # translation -> group lineage
    wanted = set(page_slugs)
    if not published or not can_read_relations(client):
        return EMPTY
    rows = _relations_of(client, [f"item#{lineage}#current" for lineage in (*published, *dict.fromkeys(through_group.values()))])
    based_pairs: list[tuple[str, str]] = []
    concept_pairs: list[tuple[str, str, str]] = []   # (story lineage, slug, node row id)
    linked: list[tuple[str, str, str, str, str]] = []   # (story lineage, reference row id, linked at, note, role)
    for lineage, (item_id, _) in published.items():
        read = through_group.get(lineage, lineage)
        for relation in rows.get(f"item#{read}#current") or []:
            if relation.get("relationState") not in (None, "current"):
                continue
            predicate = relation.get("predicate")
            if read != lineage and not (predicate in CONCEPT_LINK_PREDICATES and relation.get("objectKind") == CONCEPT_KIND):
                continue   # a translation takes its group's concepts and nothing else (docstring)
            if predicate == STORY_REFERENCE_PREDICATE and relation.get("objectKind") == "reference" and relation.get("objectId"):
                metadata = _metadata(relation)
                role = str(metadata.get("role") or "")
                if role == BASED_ON:
                    based_pairs.append((lineage, str(relation["objectId"])))
                linked.append((lineage, str(relation["objectId"]), str(metadata.get("addedAt") or ""), str(metadata.get("note") or ""), role))
            elif predicate in CONCEPT_LINK_PREDICATES and relation.get("objectKind") == CONCEPT_KIND:
                slug = concept_entity_key(relation.get("objectLineageId"))   # every kind of concept shows when its page is published, not only the editor's own
                if slug and slug in wanted and relation.get("objectId"):
                    concept_pairs.append((lineage, slug, str(relation["objectId"])))

    by_address: dict[str, list[tuple[str, str]]] = {}
    references: dict[str, dict[str, Any]] = {}
    if linked:   # one fetch for every linked Reference (the based-on ones are among them), 25 to a request
        references = references_by_id(client, [reference_id for _, reference_id, _, _, _ in linked])
    if based_pairs:
        for lineage, reference_id in based_pairs:
            reference = references.get(reference_id) or {}
            if str(reference.get("curationStatus") or "") != ACCEPTED:
                continue
            key = url_key(str(reference.get("sourceUri") or ""))
            if key:
                item_id, published_at = published[lineage]
                by_address.setdefault(key, []).append((published_at, item_id))
    based_on = {key: tuple(item_id for _, item_id in sorted(set(found), reverse=True)) for key, found in by_address.items()}

    concepts: dict[str, list[str]] = {}
    if concept_pairs:
        nodes = _nodes_by_id(client, [node_id for _, _, node_id in concept_pairs])
        for lineage, slug, node_id in concept_pairs:
            if str((nodes.get(node_id) or {}).get("status") or "") == STATE_REJECTED:
                continue
            slugs = concepts.setdefault(published[lineage][0], [])
            if slug not in slugs:
                slugs.append(slug)
    return SiteRelations(
        based_on=based_on,
        concepts={item: tuple(slugs) for item, slugs in concepts.items()},
        related=_related_stories(client, published, rows),
        references=_linked_references(published, linked, references),
        reference_stars=_reference_stars(published, linked, references),
        concept_stories=_concept_stories(published, concepts),
        concept_references=_concept_references(client, wanted),
    )


def _concept_stories(published: Mapping[str, tuple[str, str]], concepts: Mapping[str, list[str]]) -> dict[str, tuple[str, ...]]:
    """The inverse of ``concepts``: ``{slug: item ids}``, item ids in the order of ``published`` (the order the caller gave the Stories), so the result is stable."""
    found: dict[str, list[str]] = {}
    for item_id, _published_at in published.values():
        for slug in concepts.get(item_id, ()):
            found.setdefault(slug, []).append(item_id)
    return {slug: tuple(ids) for slug, ids in found.items()}


NODE_KEY_INDEX = "semanticNodesByNodeKey"
BATCH = 25


def _batches(values: list[str]) -> Iterable[list[str]]:
    for start in range(0, len(values), BATCH):
        yield values[start:start + BATCH]


def _index_rows(client: Any, index: str, keys: list[str]) -> dict[str, list[dict[str, Any]]]:
    """``{key: rows}`` of an index read, batched 25 to a request through ``index_many`` when the client has it, else one ``list_by_index`` call per key."""
    found: dict[str, list[dict[str, Any]]] = {}
    for batch in _batches(keys):
        if hasattr(client, "index_many"):
            found.update(client.index_many(index, batch))
        else:
            found.update({key: list(client.list_by_index(index, key)) for key in batch})
    return found


def _concept_references(client: Any, slugs: set[str]) -> dict[str, tuple[str, ...]]:
    """``{slug: public Reference keys}`` of the References tagged with each concept that has a page.

    Two index reads, 25 keys a request: the concept node of each slug (``semanticNodesByNodeKey``, ``editor_concept--<slug>``; a rejected node is skipped) and the edges that point at it
    (``semanticRelationsByObjectState``, ``semanticNode#<lineage>#current``). A row counts when it is current (or has no state), goes from a Reference to the node and is a concept tag
    (``tagged_with``, legacy ``related_to``); ``related_to`` between two References is a different edge and its object is a Reference, so it never matches. Only the keys are
    read: nothing of a Reference row is fetched here. A client with neither index method has none (the offline build)."""
    if not slugs or not can_read_relations(client) or not (hasattr(client, "index_many") or hasattr(client, "list_by_index")):
        return {}
    from ..home_page.export import public_key

    node_keys = {f"{CONCEPT_NODE_PREFIX}{slug}": slug for slug in sorted(slugs)}
    lineage_of: dict[str, str] = {}   # node state key -> slug
    for key, rows in _index_rows(client, NODE_KEY_INDEX, list(node_keys)).items():
        for node in rows:
            if node.get("versionState", "current") != "current" or str(node.get("status") or "") == STATE_REJECTED:
                continue
            lineage = str(node.get("lineageId") or node.get("id") or "")
            if lineage and key in node_keys:
                lineage_of[f"semanticNode#{lineage}#current"] = node_keys[key]
    found: dict[str, dict[str, None]] = {}
    for state_key, rows in _index_rows(client, "semanticRelationsByObjectState", list(lineage_of)).items():
        for relation in rows:
            if (relation.get("relationState") in (None, "current") and relation.get("subjectKind") == REFERENCE_KIND and relation.get("objectKind") == CONCEPT_KIND
                    and relation.get("predicate") in CONCEPT_TAG_PREDICATES and relation.get("subjectLineageId")):
                found.setdefault(lineage_of[state_key], {})[public_key(str(relation["subjectLineageId"]))] = None
    return {slug: tuple(keys) for slug, keys in found.items()}


def _linked_references(published: Mapping[str, tuple[str, str]], links: list[tuple[str, str, str, str, str]], rows: Mapping[str, Mapping[str, Any]]) -> dict[str, tuple[dict, ...]]:
    """The accepted References linked to each published Story in any role, newest linked first (ties by Reference id), once per Reference."""
    found: dict[str, dict[str, tuple[str, str, str, Mapping[str, Any]]]] = {}
    for lineage, reference_id, linked_at, note, role in links:
        row = rows.get(reference_id)
        if row is not None and str(row.get("curationStatus") or "") == ACCEPTED:
            found.setdefault(published[lineage][0], {})[reference_id] = (linked_at, note, role, row)
    return {
        item: entries
        for item, entries in (
            (item, tuple(_public_reference_entries((at, ref, note, role, row) for ref, (at, note, role, row) in found_entries.items())))
            for item, found_entries in found.items()
        )
        if entries
    }


def _public_reference_entries(linked: Iterable[tuple[str, str, str, str, Mapping[str, Any]]]) -> Iterable[dict[str, Any]]:
    """The page entry of each linked Reference, newest linked first (ties by Reference id). A Reference whose address carries identity is withheld, the way the home page withholds it:
    it is left out, and the Story's other References and the render go on."""
    from ..public_text import WithheldReference

    for _at, _ref, note, role, row in sorted(linked, key=lambda e: (e[0], e[1]), reverse=True):
        try:
            yield _reference_entry(row, note, role)
        except WithheldReference:
            continue


def _reference_stars(published: Mapping[str, tuple[str, str]], links: list[tuple[str, str, str, str, str]], rows: Mapping[str, Mapping[str, Any]]) -> dict[str, int]:
    """``{Reference row id: stars}`` for the linked, accepted References that have a rating (``home_page.export.ranking_stars``, the one rule every Reference list orders by)."""
    from ..home_page.export import ranking_stars

    stars: dict[str, int] = {}
    for lineage, reference_id, _, _, _ in links:
        row = rows.get(reference_id)
        if lineage in published and row is not None and str(row.get("curationStatus") or "") == ACCEPTED and (value := ranking_stars(row, None)) is not None:
            stars[reference_id] = value
    return stars


def _reference_entry(row: Mapping[str, Any], note: str, role: str = "") -> dict[str, Any]:
    """One Reference as a page shows it: public card fields only, never the captured text."""
    from ..home_page.export import displayed_title, host_of
    from ..public_text import public_url

    address = public_url(row.get("sourceUri"))
    return {
        "referenceId": row.get("id"),
        "lineageId": row.get("lineageId"),
        "title": displayed_title(row, address, None),
        "url": address,
        "host": row.get("cardSiteName") or host_of(address),
        "image": row.get("cardImage") or None,
        "summary": row.get("cardSummary") or None,
        "medium": row.get("medium") or None,
        "acceptedAt": row.get("curationStatusUpdatedAt"),
        "note": note or None,
        "role": role or None,
    }


ITEM_KIND = "item"
SEE_ALSO = "see_also"  # the one story-to-story relation: symmetric, written by `papyrus stories related link`


def _related_stories(client: Any, published: Mapping[str, tuple[str, str]], outgoing: Mapping[str, list[dict[str, Any]]]) -> dict[str, tuple[str, ...]]:
    """``see_also`` between two published Stories, symmetric: the rows from each Story (already read) and the rows that point at it (one more index query per 25 Stories)."""
    pairs: dict[str, dict[str, None]] = {}

    def link(lineage: str, other: str) -> None:
        if other in published and other != lineage:
            pairs.setdefault(published[lineage][0], {})[published[other][0]] = None
            pairs.setdefault(published[other][0], {})[published[lineage][0]] = None

    for lineage in published:
        for relation in outgoing.get(f"item#{lineage}#current") or []:
            if relation.get("predicate") == SEE_ALSO and relation.get("objectKind") == ITEM_KIND and relation.get("relationState") in (None, "current"):
                link(lineage, str(relation.get("objectLineageId") or ""))
    keys = [f"item#{lineage}#current" for lineage in published]
    if hasattr(client, "index_many"):
        incoming = client.index_many("semanticRelationsByObjectState", keys)
    else:
        incoming = {key: list(client.list_semantic_relations_by_object_state(key)) for key in keys}
    for lineage in published:
        for relation in incoming.get(f"item#{lineage}#current") or []:
            if relation.get("predicate") == SEE_ALSO and relation.get("subjectKind") == ITEM_KIND and relation.get("relationState") in (None, "current"):
                link(lineage, str(relation.get("subjectLineageId") or ""))
    return {item: tuple(others) for item, others in pairs.items()}


def _nodes_by_id(client: Any, node_ids: list[str]) -> dict[str, dict[str, Any]]:
    return _rows_by_id(client, "SemanticNode", node_ids)
