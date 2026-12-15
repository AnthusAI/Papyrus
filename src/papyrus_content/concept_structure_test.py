"""Merging Concepts and changing a Concept's kind read through the indexes: a client that refuses every whole-table read proves it."""
from __future__ import annotations

import pytest

from papyrus_content import concept_structure
from papyrus_content.entity_labels.fakes import FakeSite
from papyrus_content.entity_labels.primary import sync_node

NOW = "2026-12-15T12:00:00Z"


class IndexOnlySite(FakeSite):
    """The label site, with the relation indexes, and every whole-table read refused."""

    def __init__(self) -> None:
        super().__init__()
        self.relations: list[dict] = []

    def list_records(self, model: str, **_):
        raise AssertionError(f"a whole-table read of {model}")

    safe_list_records = list_records

    def list_semantic_relations_by_object_state(self, state: str) -> list[dict]:
        return [row for row in self.relations if row.get("objectState") == state]

    def list_semantic_relations_by_subject_state(self, state: str) -> list[dict]:
        return [row for row in self.relations if row.get("subjectState") == state]


def site_with_nodes(*nodes) -> IndexOnlySite:
    site = IndexOnlySite()
    for lineage, key, name, extra in nodes:
        row = site.add_node(lineage, key, name, **extra)
        row["updatedAt"] = "rev-" + lineage
        row["importRunId"] = "run"
        sync_node(site, row, primary_language="en", now=NOW)
    site.queries.clear()
    return site


def test_merge_plans_without_reading_the_concept_table():
    site = site_with_nodes(("d", "person--ada", "Ada L.", {"aliases": ["Countess"]}), ("s", "person--ada-lovelace", "Ada Lovelace", {}))
    result = concept_structure.merge_concepts(site, "person--ada", "person--ada-lovelace", "rev-d", dry_run=True)
    assert result["into"] == "person--ada-lovelace" and result["changes"]["SemanticNode update"] == 2
    assert {index for index, _ in site.queries} <= {"semanticNodesByLineage", "semanticNodesByNodeKey", "entityLabelsByName"}


def test_merge_refuses_a_name_another_concept_already_holds():
    site = site_with_nodes(("d", "person--ada", "Ada L.", {"aliases": ["Countess"]}), ("s", "person--ada-lovelace", "Ada Lovelace", {}),
                           ("o", "person--augusta", "Augusta", {"aliases": ["countess"]}))
    with pytest.raises(concept_structure.ConceptStructureError, match="already has the name"):
        concept_structure.merge_concepts(site, "person--ada", "person--ada-lovelace", "rev-d", dry_run=True)


def test_merge_refuses_a_stale_revision_and_an_unknown_concept():
    site = site_with_nodes(("d", "person--ada", "Ada L.", {}), ("s", "person--ada-lovelace", "Ada Lovelace", {}))
    with pytest.raises(concept_structure.ConceptStructureError, match="changed since"):
        concept_structure.merge_concepts(site, "person--ada", "person--ada-lovelace", "old", dry_run=True)
    with pytest.raises(concept_structure.ConceptStructureError, match="No entity"):
        concept_structure.merge_concepts(site, "person--nobody", "person--ada-lovelace", "rev-d", dry_run=True)


def test_change_kind_plans_without_reading_the_concept_table():
    site = site_with_nodes(("n", "organization--mistral", "Mistral", {}))
    result = concept_structure.change_concept_kind(site, "organization--mistral", "model", dry_run=True)
    assert result["newKey"] == "model--mistral" and result["kind"] == "model"


def test_change_kind_refuses_when_the_new_key_is_taken():
    site = site_with_nodes(("n", "organization--mistral", "Mistral", {}), ("m", "model--mistral", "Mistral", {}))
    with pytest.raises(concept_structure.ConceptStructureError, match="already holds the key"):
        concept_structure.change_concept_kind(site, "organization--mistral", "model", dry_run=True)


def test_create_checks_names_through_the_indexes():
    from papyrus_content.concept_candidates import clash_candidates
    from papyrus_content.knowledge_snapshot.actors import make_actor
    from papyrus_content.knowledge_snapshot.entity_add import add_plan
    from papyrus_content.knowledge_snapshot.entity_review import EntityReviewError

    site = site_with_nodes(("o", "organization--ntsb", "NTSB", {"aliases": ["National Transportation Safety Board"]}))
    rows = clash_candidates(site, "organization", ["The NTSB"])
    assert [row["nodeKey"] for row in rows] == ["organization--ntsb"]
    with pytest.raises(EntityReviewError, match="looks like"):
        add_plan("organization", "The NTSB", [], rows, actor=make_actor("ai", None, "2026-12-15"), now=NOW)
    assert clash_candidates(site, "organization", ["Unrelated Name"]) == []
