"""The Stories and References each Concept page lists, read by index (``site_relations.py``): the inverse of the Story concepts and the tagged References."""

from __future__ import annotations

import json

from papyrus_content.home_page.export import public_key
from papyrus_content.projection.site_relations import SiteRelations, read_site_relations
from procedures.newsroom.tests.fake_client import FakeAuthoringClient
from procedures.newsroom.tests.test_surfable_site import relation


def node(slug: str, status: str = "accepted", **extra) -> dict:
    return {"id": f"node-{slug}", "lineageId": f"semantic-node-editor_concept--{slug}", "nodeKey": f"editor_concept--{slug}", "status": status, "versionState": "current", **extra}


def tag(reference: str, slug: str, predicate: str = "tagged_with", **extra) -> dict:
    return {
        "id": f"{reference}-{slug}-{predicate}", "relationState": "current", "predicate": predicate, "subjectKind": "reference", "subjectLineageId": reference,
        "subjectStateKey": f"reference#{reference}#current", "objectKind": "semanticNode", "objectId": f"node-{slug}", "objectLineageId": f"semantic-node-editor_concept--{slug}",
        "objectStateKey": f"semanticNode#semantic-node-editor_concept--{slug}#current", **extra,
    }


def story_edge(story: str, slug: str, predicate: str = "tagged_with") -> dict:
    return relation(story, predicate, "semanticNode", f"semantic-node-editor_concept--{slug}", f"node-{slug}")


STORIES = [("item-1", "L1", "2026-11-01"), ("item-2", "L2", "2026-11-02"), ("item-3", "L3", "2026-11-03"), ("item-es", "L1-es", "2026-11-04", "L1")]


def client(relations: list[dict], nodes: list[dict]) -> FakeAuthoringClient:
    return FakeAuthoringClient({"SemanticRelation": relations, "SemanticNode": nodes})


def test_a_concept_lists_the_stories_that_mention_tag_or_relate_to_it_in_the_order_given_and_a_translation_takes_its_groups_concepts():
    rows = [story_edge("L2", "alpha", "mentions"), story_edge("L1", "alpha", "tagged_with"), story_edge("L3", "alpha", "related_to"), story_edge("L3", "beta")]
    found = read_site_relations(client(rows, [node("alpha"), node("beta")]), STORIES, ["alpha", "beta"])
    assert dict(found.concept_stories) == {"alpha": ("item-1", "item-2", "item-3", "item-es"), "beta": ("item-3",)}


def test_a_rejected_concept_and_a_concept_with_no_page_list_no_stories():
    rows = [story_edge("L1", "alpha"), story_edge("L1", "spam"), story_edge("L1", "nopage")]
    found = read_site_relations(client(rows, [node("alpha"), node("spam", "rejected"), node("nopage")]), STORIES[:1], ["alpha", "spam"])
    assert dict(found.concept_stories) == {"alpha": ("item-1",)}


def test_the_stories_map_is_derived_so_it_is_not_in_the_digest_but_the_references_are():
    base = SiteRelations(concepts={"item-1": ("alpha",)}, concept_stories={"alpha": ("item-1",)})
    assert base.digest_input() == SiteRelations(concepts={"item-1": ("alpha",)}).digest_input()
    tagged = SiteRelations(concepts={"item-1": ("alpha",)}, concept_references={"alpha": ("k1",)})
    assert tagged.digest_input() != base.digest_input()
    assert SiteRelations(concept_references={"alpha": ("k2", "k1")}).digest_input() == SiteRelations(concept_references={"alpha": ("k1", "k2")}).digest_input()


def test_a_reference_tagged_with_a_concept_is_listed_by_its_public_key_through_either_tag_name_and_never_through_mentions():
    rows = [tag("R1", "alpha"), tag("R2", "alpha", "related_to"), tag("R3", "alpha", "mentions"), tag("R4", "alpha", relationState="rejected"), tag("R5", "nopage")]
    found = read_site_relations(client(rows + [story_edge("L1", "alpha")], [node("alpha"), node("nopage")]), STORIES[:1], ["alpha"])
    assert dict(found.concept_references) == {"alpha": (public_key("R1"), public_key("R2"))}


def test_related_to_between_two_references_is_not_a_concept_tag():
    between = {**tag("R1", "alpha", "related_to"), "objectKind": "reference", "objectLineageId": "R2", "objectStateKey": "reference#R2#current"}
    found = read_site_relations(client([between, story_edge("L1", "alpha")], [node("alpha")]), STORIES[:1], ["alpha"])
    assert not found.concept_references


def test_a_rejected_concept_node_lists_no_references():
    found = read_site_relations(client([tag("R1", "alpha"), story_edge("L1", "alpha")], [node("alpha", "rejected")]), STORIES[:1], ["alpha"])
    assert not found.concept_references


def test_the_reference_read_is_two_batched_index_reads_of_25_keys_and_never_reads_a_reference_row():
    slugs = [f"c{number:02d}" for number in range(30)]
    fake = client([tag("R1", "c00"), tag("R2", "c29"), story_edge("L1", "c00")], [node(slug) for slug in slugs])
    found = read_site_relations(fake, STORIES[:1], slugs)
    assert dict(found.concept_references) == {"c00": (public_key("R1"),), "c29": (public_key("R2"),)}
    nodes = [call for call in fake.calls if call[0] == "index_many" and call[1] == "semanticNodesByNodeKey"]
    objects = [call for call in fake.calls if call[0] == "index_many" and call[1] == "semanticRelationsByObjectState" and any(key.startswith("semanticNode#") for key in call[2])]
    assert [len(call[2]) for call in nodes] == [25, 5]
    assert sum(len(call[2]) for call in objects) == 30 and max(len(call[2]) for call in objects) <= 25
    assert not [call for call in fake.calls if call[0] in ("get", "get_many", "list") and call[1] == "Reference"]


class PerKey:
    """A client that answers the indexes one key at a time (no ``index_many``), as the authoring client does without batching."""

    def __init__(self, inner: FakeAuthoringClient) -> None:
        self.inner = inner

    def list_by_index(self, index: str, key: str, **_kwargs) -> list[dict]:
        return self.inner.list_by_index(index, key)

    def list_semantic_relations_by_subject_state(self, key: str) -> list[dict]:
        return self.inner.list_by_index("semanticRelationsBySubjectState", key)

    def list_semantic_relations_by_object_state(self, key: str) -> list[dict]:
        return self.inner.list_by_index("semanticRelationsByObjectState", key)

    def get_many(self, model: str, ids: list[str], extra: str = "") -> dict:
        return self.inner.get_records_by_id(model, ids)


def test_a_client_without_index_many_reads_each_key_with_list_by_index():
    fake = FakeAuthoringClient({"SemanticRelation": [tag("R1", "alpha"), story_edge("L1", "alpha")], "SemanticNode": [node("alpha")]})
    found = read_site_relations(PerKey(fake), STORIES[:1], ["alpha"])
    assert dict(found.concept_references) == {"alpha": (public_key("R1"),)} and dict(found.concept_stories) == {"alpha": ("item-1",)}


def test_a_client_with_no_relation_index_has_no_concept_lists_and_no_error():
    from papyrus_content.projection.url_compare import SnapshotClient

    found = read_site_relations(SnapshotClient([{"id": "p1", "sourceItemId": "i1"}]), [("i1", "L1", None)], ["alpha"])
    assert not found.concept_stories and not found.concept_references
    assert json.dumps(found.digest_input())
