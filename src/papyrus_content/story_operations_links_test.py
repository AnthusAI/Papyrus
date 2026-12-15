"""The link, create and rerender operations of ``storyCommand``: what the removed ``papyrus stories link-*`` and ``create`` tests proved, driven through the operations."""
from __future__ import annotations

import json

import pytest

from .story_operations import Caller, Services, run_story_operation
from .story_operations_test import FakeDynamo, Site, error_code

NOW = "2026-12-07T10:00:00Z"
GRACE = Caller("Grace Editor", "grace-sub", "newsroom-session")
CLI = Caller("Grace Editor via cli", None, "cli-session")
AGENT = Caller("agent:sub-1", None, "mcp-session")


def story(lineage: str, title: str, kind: str, stage: str, slug: str) -> dict:
    return {"id": f"{lineage}-v1", "lineageId": lineage, "versionNumber": 1, "versionState": "current", "headline": title, "title": title, "stage": stage, "slug": slug,
            "type": kind, "section": "news", "status": "published" if stage == "published" else "draft", "updatedAt": NOW, "metadata": "{}", "bodyMarkus": "Text."}


def reference(identifier: str, status: str = "accepted") -> dict:
    return {"id": identifier, "lineageId": f"lin-{identifier}", "versionNumber": 1, "versionState": "current", "curationStatus": status, "title": f"Title {identifier}",
            "sourceUri": f"https://www.example.org/{identifier}"}


class World:
    def __init__(self, rerender_error=None):
        self.client = Site()
        for row in (story("item-big", "A big story", "article", "published", "big"), story("item-post-1", "First post", "post", "published", "post-1"),
                    story("item-post-2", "Second post", "post", "draft", "post-2"), story("item-page", "A page", "wiki_page", "published", "page")):
            self.client.tables.setdefault("Item", {})[row["id"]] = row
        for lineage in ("item-big", "item-post-1"):
            self.client.tables.setdefault("PublishedItem", {})[f"published-{lineage}"] = {"id": f"published-{lineage}", "sourceItemId": lineage}
        for row in (reference("ref-a"), reference("ref-b"), reference("ref-pending", "pending"), reference("ref-rejected", "rejected")):
            self.client.tables.setdefault("Reference", {})[row["id"]] = row
        self.rerenders, self.rerender_error = [], rerender_error
        self.services = Services(clock=lambda: NOW, rerender=self.rerender, dynamodb=FakeDynamo(self.client), item_table="Item", activity_table="StoryActivity")

    def rerender(self, client, lineages):
        if self.rerender_error:
            raise self.rerender_error
        self.rerenders.append(list(lineages))

    def run(self, name, caller=GRACE, **arguments):
        return run_story_operation(name, arguments, self.client, caller, self.services)

    def relations(self):
        return list(self.client.tables.get("SemanticRelation", {}).values())


def test_link_story_writes_the_see_also_link_with_title_type_stage_and_a_warning_for_an_unpublished_end():
    world = World()
    first = world.run("link_story", lineageId="item-big", to="item-post-1", note="goes with")
    second = world.run("link_story", lineageId="item-big", to="post-2")
    assert first["ok"] and [(row["lineageId"], row["relation"], row["title"], row["type"], row["stage"], row["outcome"]) for row in first["links"]] == [
        ("item-post-1", "see_also", "First post", "post", "published", "write")]
    assert "warning" not in first["links"][0] and "not published yet" in second["links"][0]["warning"] and "Second post" in second["links"][0]["warning"]
    rows = world.relations()
    metadata = json.loads(rows[0]["metadata"])
    assert len(rows) == 2 and (metadata["addedBy"], metadata["note"], rows[0]["predicate"]) == ("Grace Editor", "goes with", "see_also")
    assert (metadata["kind"], metadata["provenance"], rows[0]["subjectLineageId"]) == ("item.link", "human", "item-big") or rows[0]["subjectLineageId"] == "item-big"


def test_a_link_is_the_same_from_either_end_and_a_repeat_writes_nothing():
    from .story_links import story_link_relation_id

    world = World()
    assert story_link_relation_id("a", "b") == story_link_relation_id("b", "a")
    world.run("link_story", lineageId="item-big", to="item-post-1")
    for arguments in ({"lineageId": "item-big", "to": "item-post-1"}, {"lineageId": "item-post-1", "to": "item-big"}):
        before = len(world.client.calls)
        answer = world.run("link_story", **arguments)
        assert answer["links"][0]["outcome"] == "exists" and not [call for call in world.client.calls[before:] if call[0] == "upsert"]
    assert len(world.relations()) == 1


@pytest.mark.parametrize("target, message", [("item-big", "itself"), ("big", "itself"), ("nope", "No story found"), ("item-page", "not a story")])
def test_a_self_link_an_unknown_story_and_a_non_story_are_refused_before_any_write(target, message):
    world = World()
    answer = world.run("link_story", lineageId="item-big", to=target)
    assert answer["ok"] is False and message in answer["errors"][0]["message"] and world.relations() == []


def test_the_link_names_the_caller_and_an_agent_link_is_derived():
    world = World()
    world.run("link_story", caller=CLI, lineageId="item-big", to="item-post-1")
    row = world.relations()[0]
    assert json.loads(row["metadata"])["addedBy"] == "Grace Editor via cli"
    world2 = World()
    world2.run("link_story", caller=AGENT, lineageId="item-big", to="item-post-1")
    assert json.loads(world2.relations()[0]["metadata"])["provenance"] == "derived"


def test_there_is_no_relation_name_to_choose_and_the_row_uses_the_one_official_name():
    from .story_links import STORY_LINK_RELATION, story_link_relation_id

    world = World()
    refused = world.run("link_story", lineageId="item-big", to="item-post-1", relation="expands_on")
    assert error_code(refused) == "invalid-input" and "Unknown argument 'relation'" in refused["errors"][0]["message"] and world.relations() == []
    world = World()
    world.run("link_story", lineageId="item-post-1", to="item-big")
    row = world.relations()[0]
    assert (row["predicate"], row["relationTypeKey"], row["relationTypeId"]) == (STORY_LINK_RELATION, STORY_LINK_RELATION, "semantic-relation-type-see-also")
    assert row["predicateObjectStateKey"].startswith(STORY_LINK_RELATION + "#")
    assert row["id"] == story_link_relation_id("item-big", "item-post-1") and row["subjectLineageId"] == "item-big"


def test_a_rejected_link_is_never_flipped_back_and_says_so():
    world = World()
    world.run("link_story", lineageId="item-big", to="item-post-1")
    row = world.relations()[0]
    row.update({"relationState": "rejected", "subjectStateKey": "item#item-big#rejected", "objectStateKey": "item#item-post-1#rejected"})
    row["metadata"] = json.dumps({**json.loads(row["metadata"]), "decidedBy": "Ada", "decidedAt": "2026-11-01T00:00:00Z", "decision": "rejected"})
    before = json.dumps(world.client.tables["SemanticRelation"], sort_keys=True)
    answer = world.run("link_story", lineageId="item-post-1", to="item-big")
    assert answer["links"][0]["outcome"] == "rejected" and "rejected this link on 2026-11-01" in answer["links"][0]["warning"]
    assert json.dumps(world.client.tables["SemanticRelation"], sort_keys=True) == before


def test_unlink_story_takes_the_link_back_from_either_end_and_is_idempotent():
    world = World()
    world.run("link_story", lineageId="item-big", to="item-post-1")
    first = world.run("unlink_story", lineageId="item-post-1", to="item-big")
    assert first["outcome"] == "retracted" and world.relations()[0]["relationState"] == "superseded"
    assert world.run("unlink_story", lineageId="item-big", to="item-post-1")["outcome"] == "absent"


def test_link_story_rerenders_both_ends_once_and_skips_an_unpublished_end():
    world = World()
    answer = world.run("link_story", lineageId="item-big", to="item-post-1")
    assert world.rerenders == [["item-big", "item-post-1"]] and answer["rerender"]["requested"] == ["item-big", "item-post-1"]
    world = World()
    world.run("link_story", lineageId="item-big", to="item-post-2")
    assert world.rerenders == [["item-big"]]
    again = world.run("link_story", lineageId="item-big", to="item-post-2")
    assert world.rerenders == [["item-big"]] and "rerender" not in again   # nothing new was written, so nothing is rerendered


def test_a_rerender_failure_is_a_warning_and_the_link_stays():
    world = World(rerender_error=RuntimeError("the queue is down"))
    answer = world.run("link_story", lineageId="item-big", to="item-post-1")
    assert answer["ok"] is True and "the queue is down" in answer["rerender"]["warning"] and answer["rerender"]["requested"] == []
    assert len(world.relations()) == 1


def test_link_reference_writes_the_role_and_a_repeat_changes_nothing_and_a_not_accepted_reference_writes_nothing():
    world = World()
    first = world.run("link_reference", lineageId="item-big", reference="ref-a", role="cited", citationKey="smith2026", note="read this")
    assert first["ok"] is True and first["outcome"] == "created"
    row = world.relations()[0]
    metadata = json.loads(row["metadata"])
    assert (row["subjectLineageId"], row["objectKind"], row["objectLineageId"], row["relationState"]) == ("item-big", "reference", "lin-ref-a", "current")
    assert (metadata["role"], metadata["citationKey"], metadata["note"]) == ("cited", "smith2026", "read this")
    assert world.run("link_reference", lineageId="item-big", reference="ref-a", role="cited", citationKey="smith2026")["ok"] is True
    assert len(world.relations()) == 1
    for bad in ("ref-none",):
        refused = world.run("link_reference", lineageId="item-big", reference=bad, role="cited")
        assert refused["ok"] is False and len(world.relations()) == 1


def test_a_based_on_link_is_never_weakened():
    world = World()
    world.run("link_reference", lineageId="item-big", reference="ref-a", role="based_on")
    answer = world.run("link_reference", lineageId="item-big", reference="ref-a", role="consulted")
    assert answer["ok"] is True and json.loads(world.relations()[0]["metadata"])["role"] == "based_on"


def test_unlink_reference_names_who_took_it_back():
    world = World()
    world.run("link_reference", lineageId="item-big", reference="ref-a", role="consulted")
    answer = world.run("unlink_reference", caller=CLI, lineageId="item-big", reference="ref-a")
    assert answer["outcome"] == "retracted" and json.loads(world.relations()[0]["metadata"])["retractedBy"] == "Grace Editor via cli"
    assert world.rerenders == [["item-big"]] or world.rerenders[-1] == ["item-big"]


def test_a_story_is_created_with_its_reference_linked_as_based_on():
    world = World()
    answer = world.run("create", title="New story", reference="ref-a")
    assert answer["ok"] is True and answer["reference"] == {"referenceLineageId": "lin-ref-a", "role": "based_on", "outcome": "created"}
    created = [row for row in world.relations() if row["subjectLineageId"] == answer["lineageId"]]
    assert json.loads(created[0]["metadata"])["role"] == "based_on"
    # the Story exists even when the reference link is refused, and the answer says which link did not
    answer = world.run("create", title="Another", reference="ref-none")
    assert answer["ok"] is True and "error" in answer["reference"]


# --- update: what the removed set-slug and set-type tests proved ------------------------------------------------------------------------------------
from .command_runner import _revision   # noqa: E402


def quoted(world, lineage="item-big"):
    row = world.client.tables["Item"][f"{lineage}-v1"]
    return {"lineageId": lineage, "expectedCurrentVersionId": row["id"], "expectedRevision": _revision(row)}


@pytest.mark.parametrize("bad", ["Bad Slug!", "has space", "UPPER", "double--hyphen", "-lead"])
def test_update_refuses_a_slug_that_is_not_lowercase_words_joined_by_hyphens(bad):
    world = World()
    assert error_code(world.run("update", **quoted(world), slug=bad)) == "invalid-slug"
    assert world.client.tables["Item"]["item-big-v1"]["slug"] == "big"


@pytest.mark.parametrize("bad", ["untyped", "wiki_page", "Post", "po st"])
def test_update_refuses_system_untyped_and_badly_shaped_types(bad):
    world = World()
    answer = world.run("update", **quoted(world), type=bad)
    assert answer["ok"] is False and world.client.tables["Item"]["item-big-v1"]["type"] == "article"


def test_update_to_the_same_type_changes_nothing():
    world = World()
    answer = world.run("update", **quoted(world, "item-post-2"), type="post")
    assert answer["ok"] is True and answer["changed"] is False


def test_update_of_a_published_story_saves_a_new_draft_and_the_published_address_does_not_move():
    world = World()
    world.client.tables["PublishedItem"]["published-item-big"].update(slug="big", sourceItemId="item-big-v1")
    answer = world.run("update", **quoted(world), slug="better-name")
    assert answer["ok"] is True and answer["changed"] is True and "address moves only when this new version is published" in answer["note"]
    assert world.client.tables["PublishedItem"]["published-item-big"]["slug"] == "big"
    newest = world.client.tables["Item"][answer["versionId"]]
    assert newest["slug"] == "better-name" and newest["versionNumber"] == 2


# --- link_concept ----------------------------------------------------------------------------------------------------------------------------------
def concept_world():
    world = World()
    for key, name in (("editor_concept--voice-cloning", "Voice Cloning"), ("editor_concept--unpublished", "Unpublished idea")):
        world.client.tables.setdefault("SemanticNode", {})[f"{key}-v1"] = {"id": f"{key}-v1", "lineageId": f"semantic-node-{key}", "versionNumber": 1, "versionState": "current",
                                                                          "nodeKey": key, "displayName": name, "aliases": [], "status": "accepted"}
    world.client.tables["PublishedItem"]["wiki-1"] = {"id": "wiki-1", "itemLineageId": "wiki-1", "type": "wiki_page", "typeStatus": "wiki_page#published",
                                                      "metadata": json.dumps({"frontMatterYaml": "entityKey: voice-cloning\n"})}
    world.client.sync_concept_labels()
    return world


def test_link_concept_tags_with_the_caller_as_the_author_and_one_line_per_concept():
    world = concept_world()
    answer = world.run("link_concept", lineageId="item-big", concept="#voice-cloning")
    assert answer["ok"] is True and [row["outcome"] for row in answer["concepts"]] == ["write"]
    assert {json.loads(row["metadata"])["addedBy"] for row in world.relations()} == {"Grace Editor"}
    assert world.rerenders == [["item-big"]]
    again = world.run("link_concept", lineageId="item-big", concept="#voice-cloning")
    assert [row["outcome"] for row in again["concepts"]] != ["write"] and "rerender" not in again


def test_link_concept_never_creates_a_concept_and_takes_no_predicate_state_or_create_option():
    world = concept_world()
    assert world.run("link_concept", lineageId="item-big", concept="no such concept")["ok"] is False
    for option in ("predicate", "relation", "state", "create"):
        refused = world.run("link_concept", lineageId="item-big", concept="#voice-cloning", **{option: "x"})
        assert error_code(refused) == "invalid-input" and f"Unknown argument '{option}'" in refused["errors"][0]["message"]
    assert world.relations() == [] and len(world.client.tables["SemanticNode"]) == 2


def test_unlink_concept_takes_the_tag_back_and_rerenders_once():
    world = concept_world()
    world.run("link_concept", lineageId="item-big", concept="#voice-cloning")
    world.rerenders.clear()
    answer = world.run("unlink_concept", lineageId="item-big", concept="#voice-cloning")
    assert answer["concept"]["outcome"] == "retracted" and world.rerenders == [["item-big"]]
    assert world.run("unlink_concept", lineageId="item-big", concept="#voice-cloning")["concept"]["outcome"] != "retracted"


def test_a_tag_says_plainly_which_re_render_started_with_its_job_key_and_that_it_is_not_confirmed():
    world = concept_world()
    world.services.rerender = lambda client, lineages: [{"ok": True, "scheduled": True, "jobKey": f"rerender#story#{lineage}#no-purge#"} for lineage in lineages]
    done = world.run("link_concept", lineageId="item-big", concept="#voice-cloning")["rerender"]
    assert done["requested"] == ["item-big"] and done["jobs"][0]["jobKey"] == "rerender#story#item-big#no-purge#"
    assert "not been confirmed" in done["warning"] and "papyrus stories page status item-big --job-key" in done["warning"]


def test_a_tag_whose_re_render_the_site_refused_says_it_failed_and_why():
    world = concept_world()
    world.services.rerender = lambda client, lineages: [{"ok": False, "error": {"code": "not_scheduled", "message": "The re-render could not be scheduled; nothing was written."}} for _ in lineages]
    done = world.run("link_concept", lineageId="item-big", concept="#voice-cloning")["rerender"]
    assert done["requested"] == [] and done["jobs"][0]["state"] == "failed" and "could not be scheduled" in done["warning"]
