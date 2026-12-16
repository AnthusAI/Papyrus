"""An agent signed in as an editor finishes a Story by itself (features_backend/stories/agent-finishes-story-alone.feature)."""
from __future__ import annotations

import json

from behave import given, then, when

from papyrus_content import concept_structure, reference_links, story_links
from papyrus_content import assignments_workflow
from papyrus_content.story_operations_test import AGENT, LINEAGE, World


def _world(context):
    context.world = World()
    context.seen = []
    return context.world


@given("an Assignment of research on a Story")
def an_assignment(context):
    world = _world(context)
    world.client.tables["Assignment"] = {"assignment-1": {"id": "assignment-1", "itemLineageId": LINEAGE}, "assignment-2": {"id": "assignment-2", "itemLineageId": "another-story"}}
    context.original = assignments_workflow.apply_research_packet
    assignments_workflow.apply_research_packet = lambda client, options: context.seen.append(options) or {"assignmentId": options["assignment"], "messageId": "message-1"}
    context.add_cleanup(lambda: setattr(assignments_workflow, "apply_research_packet", context.original))


@when("an agent in an editor's session applies the research packet to the Assignment")
def apply_packet(context):
    context.packet = json.dumps({"summary": "What was found."})
    context.answer = context.world.run("apply_research_packet", AGENT, lineageId=LINEAGE, assignment="assignment-1", research=context.packet)


@then("the packet is applied through the Assignment's own handler with the agent's name")
def packet_applied(context):
    assert context.answer["ok"] is True and context.seen[0]["actor-label"] == AGENT.actor and json.loads(context.seen[0]["research-json"]) == json.loads(context.packet)


@then("a packet for an Assignment of another Story is refused")
def packet_refused(context):
    answer = context.world.run("apply_research_packet", AGENT, lineageId=LINEAGE, assignment="assignment-2", research=context.packet)
    assert answer["ok"] is False and answer["errors"][0]["code"] == "refused" and len(context.seen) == 1


@given("two Concepts that are one thing")
def two_concepts(context):
    _world(context)
    context.originals = (concept_structure.merge_concepts, concept_structure.change_concept_kind)
    concept_structure.merge_concepts = lambda client, duplicate, into, revision, **kw: context.seen.append(("merge", kw["actor_kind"])) or {"duplicate": duplicate, "into": into, "changes": {}, "dryRun": False, "next": "x"}
    concept_structure.change_concept_kind = lambda client, concept, kind, **kw: context.seen.append(("kind", kw["actor_kind"])) or {"concept": concept, "newKey": "maker--x", "kind": kind, "changes": {}, "dryRun": False}
    context.add_cleanup(lambda: [setattr(concept_structure, name, value) for name, value in zip(("merge_concepts", "change_concept_kind"), context.originals)])


@when("an agent in an editor's session merges the duplicate into the one that stays")
def merge(context):
    context.merged = context.world.run("merge_concepts", AGENT, duplicate="a--b", into="a--c", expectedRevision="r1")


@when("an agent in an editor's session changes a Concept's kind")
def change_kind(context):
    context.retyped = context.world.run("change_concept_kind", AGENT, concept="a--b", kind="maker")


@then("both run as the site's function and record the editor's decision")
def both_ran(context):
    assert context.merged["ok"] is True and context.retyped["ok"] is True and context.seen == [("merge", "human"), ("kind", "human")]


@given("a Story link that a person rejected")
def rejected_link(context):
    context.seen = []
    context.decided = []
    originals = (story_links.story_summary, story_links.existing_link, story_links.link_stories, reference_links.decide)
    story_links.story_summary = lambda client, other: {"lineageId": "other", "title": "Other", "type": "article", "stage": "published", "published": True}
    story_links.existing_link = lambda client, a, b: None
    story_links.link_stories = lambda client, story, other, **kw: {"outcome": "rejected", "relationId": "rel-1", "decidedAt": "2026-12-01T00:00:00Z"}
    reference_links.decide = lambda client, relation_id, decision, reason, note, actor, **kw: context.decided.append((relation_id, decision, actor))
    context.add_cleanup(lambda: [setattr(module, name, value) for module, name, value in zip((story_links, story_links, story_links, reference_links), ("story_summary", "existing_link", "link_stories", "decide"), originals)])


def _link(context, **kwargs):
    context.rows = story_links.link_story_set(object(), {"lineageId": LINEAGE}, [{"lineageId": "other"}], actor=AGENT.actor, provenance="human", **kwargs)


@when("an agent in an editor's session links the Stories again")
def link_again(context):
    _link(context)


@then("the link stays rejected and the answer says to pass reinstate")
def stays_rejected(context):
    assert context.rows[0]["outcome"] == "rejected" and "--reinstate" in context.rows[0]["warning"] and context.decided == []


@when("an agent in an editor's session links the Stories again with reinstate")
def link_reinstate(context):
    _link(context, reinstate=True)


@then("the link is accepted again and the answer says it was reinstated")
def reinstated(context):
    assert context.rows[0]["outcome"] == "write" and context.rows[0]["reinstated"] is True and context.decided == [("rel-1", "accepted", AGENT.actor)]
