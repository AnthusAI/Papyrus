"""The one story-to-Reference link: its role label, the re-render a link asks for, the retired see-also path, and the migration that moves old links (PPY-dd24cc)."""
from __future__ import annotations

import json

import pytest

from .reference_link_migration import apply, evidence_roles, legacy_edges, plan, report_of
from .story_operations_links_test import AGENT, CLI, GRACE, World
from .story_reporting import MAXIMUM_ROLE_LENGTH, normalize_role


@pytest.mark.parametrize("given, stored", [(None, None), ("", None), ("  ", None), ("cited", "cited"), ("See also", "see_also"), ("see-also", "see_also"), (" Background  Reading ", "background_reading"),
                                           ("BASED_ON", "based_on")])
def test_a_role_is_stored_as_one_lower_case_label_or_none(given, stored):
    assert normalize_role(given) == stored


@pytest.mark.parametrize("bad", ["not a label!", "x" * (MAXIMUM_ROLE_LENGTH + 1), "é", "a/b"])
def test_a_role_that_is_not_a_short_label_is_refused(bad):
    with pytest.raises(ValueError, match="short label"):
        normalize_role(bad)


def metadata(row):
    return json.loads(row["metadata"])


def test_the_command_line_and_the_connector_write_the_same_relation_and_both_ask_for_a_render():
    world = World()
    world.run("link_reference", CLI, lineageId="item-big", reference="ref-a", role="cited", note="n", citationKey="k")
    world.run("link_reference", AGENT, lineageId="item-big", reference="ref-b", role="cited", note="n", citationKey="k")
    first, second = sorted(world.relations(), key=lambda row: row["objectId"])
    ignored = {"id", "operationId", "objectId", "objectLineageId", "objectStateKey", "objectSubjectStateKey", "predicateObjectStateKey", "objectVersionKey", "metadata"}
    assert {k: v for k, v in first.items() if k not in ignored} == {k: v for k, v in second.items() if k not in ignored}
    assert metadata(first)["role"] == metadata(second)["role"] == "cited" and metadata(first)["citationKey"] == "k"
    assert world.rerenders == [["item-big"], ["item-big"]]


def test_linking_again_with_nothing_new_writes_and_renders_nothing_and_a_changed_role_does():
    world = World()
    world.run("link_reference", GRACE, lineageId="item-big", reference="ref-a", role="consulted")
    before = world.client.calls[:]
    again = world.run("link_reference", GRACE, lineageId="item-big", reference="ref-a", role="consulted")
    assert again["outcome"] == "exists" and not [call for call in world.client.calls[len(before):] if call[0] == "upsert"] and len(world.rerenders) == 1
    assert world.run("link_reference", GRACE, lineageId="item-big", reference="ref-a", role="cited")["outcome"] == "updated" and len(world.rerenders) == 2
    assert world.run("link_reference", GRACE, lineageId="item-big", reference="ref-a")["outcome"] == "exists"   # no role keeps the one it has
    assert metadata(world.relations()[0])["role"] == "cited"


def test_an_unlinked_pair_is_written_again_when_linked_again():
    world = World()
    world.run("link_reference", GRACE, lineageId="item-big", reference="ref-a")
    assert world.run("unlink_reference", GRACE, lineageId="item-big", reference="ref-a")["outcome"] == "retracted"
    assert world.relations()[0]["relationState"] == "superseded"
    world.run("link_reference", GRACE, lineageId="item-big", reference="ref-a")
    assert world.relations()[0]["relationState"] == "current"


def test_the_link_operation_takes_no_role_it_does_not_define_and_a_missing_one_is_fine():
    world = World()
    assert world.run("link_reference", GRACE, lineageId="item-big", reference="ref-a")["ok"]
    refused = world.run("link_reference", GRACE, lineageId="item-big", reference="ref-b", role="a role that is not a label!")
    assert not refused["ok"] and len(world.relations()) == 1


def old_edge(reference: str, state: str = "current", note: str = "n") -> dict:
    lineage = f"lin-{reference}"
    return {"id": f"old-{reference}", "relationState": state, "predicate": "see_also", "subjectKind": "item", "subjectId": "item-big-v1", "subjectLineageId": "item-big",
            "objectKind": "reference", "objectId": reference, "objectLineageId": lineage, "subjectStateKey": f"item#item-big#{state}", "objectStateKey": f"reference#{lineage}#{state}",
            "newsroomFeedKey": "reference-links",
            "metadata": json.dumps({"kind": "item.reference-link", "addedBy": "Grace Editor", "addedAt": "2026-11-01T00:00:00Z", "note": note})}


def test_the_migration_reads_only_current_story_to_reference_see_also_edges_and_counts_them():
    world = World()
    table = world.client.tables.setdefault("SemanticRelation", {})
    for row in (old_edge("ref-a"), old_edge("ref-b", state="rejected"),
                {**old_edge("ref-c"), "id": "story-story", "objectKind": "item"}, {**old_edge("ref-d"), "id": "tag", "predicate": "tagged_with"}):
        table[row["id"]] = row
    world.run("link_reference", GRACE, lineageId="item-big", reference="ref-b", role="cited")
    assert [row["id"] for row in legacy_edges(world.client)] == ["old-ref-a"]
    report = report_of(plan(world.client, legacy_edges(world.client)), evidence_roles(world.client))
    assert report == {"seeAlsoEdges": 1, "toLink": 1, "alreadyLinked": 0, "referenceMissing": 0, "stories": 1, "evidenceLinksByRole": {"cited": 1}}


def test_the_migration_links_with_the_old_note_keeps_an_existing_role_retires_the_old_edge_and_is_idempotent():
    world = World()
    table = world.client.tables.setdefault("SemanticRelation", {})
    table["old-ref-a"], table["old-ref-b"] = old_edge("ref-a", note="Start here"), old_edge("ref-b")
    world.run("link_reference", GRACE, lineageId="item-big", reference="ref-b", role="based_on")
    assert apply(world.client, plan(world.client, legacy_edges(world.client))) == {"linked": 1, "retired": 2, "failed": 0}
    linked = {row["objectId"]: metadata(row) for row in world.relations() if row["predicate"] == "uses_evidence"}
    assert (linked["ref-a"]["role"], linked["ref-a"]["note"], linked["ref-a"]["addedBy"], linked["ref-a"]["addedAt"]) == ("see_also", "Start here", "Grace Editor", "2026-11-01T00:00:00Z")
    assert linked["ref-b"]["role"] == "based_on"
    assert {row["id"]: row["relationState"] for row in world.relations() if row["predicate"] == "see_also"} == {"old-ref-a": "superseded", "old-ref-b": "superseded"}
    snapshot = json.dumps(world.client.tables["SemanticRelation"], sort_keys=True)
    assert legacy_edges(world.client) == [] and apply(world.client, plan(world.client, legacy_edges(world.client))) == {"linked": 0, "retired": 0, "failed": 0}
    assert json.dumps(world.client.tables["SemanticRelation"], sort_keys=True) == snapshot


def test_an_old_edge_to_a_reference_that_cannot_be_read_is_left_as_it_is():
    world = World()
    world.client.tables.setdefault("SemanticRelation", {})["old-gone"] = old_edge("ref-gone")
    rows = plan(world.client, legacy_edges(world.client))
    assert [row["action"] for row in rows] == ["missing"]
    assert apply(world.client, rows) == {"linked": 0, "retired": 0, "failed": 0} and world.client.tables["SemanticRelation"]["old-gone"]["relationState"] == "current"


def test_a_pair_whose_link_was_written_before_a_crash_only_has_its_old_edge_retired():
    world = World()
    world.client.tables.setdefault("SemanticRelation", {})["old-ref-a"] = old_edge("ref-a")
    world.run("link_reference", GRACE, lineageId="item-big", reference="ref-a", role="see_also")
    rows = plan(world.client, legacy_edges(world.client))
    assert [row["action"] for row in rows] == ["retire"]
    assert apply(world.client, rows) == {"linked": 0, "retired": 1, "failed": 0}
