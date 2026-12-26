"""papyrus knowledge on the grammar (features_backend/knowledge/knowledge-curation-grammar.feature). The handlers run against the in-memory graph the unit tests
use, with the site's review mutation checking every revision; the command line runs through the grammar front end. No network, login or AWS."""
from __future__ import annotations

from features_backend.fixtures.tool_session import call_tool as configured_tool
import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content import command_runner, signed_in_concepts  # noqa: E402
from papyrus_content.knowledge_snapshot.actors import decode_review  # noqa: E402
from papyrus_content.mcp_knowledge_test import AGENT, EDITOR, OPERATOR, REVISION, Site, section  # noqa: E402
from papyrus_content.command_runner import InvalidArgument, StaffReads, StaleRevision, ToolForbidden  # noqa: E402

FIRST_CLUSTER = "cluster:steering-proposal-cluster-tc-1"


def staff(context) -> StaffReads:
    return StaffReads(context.site)


def on_the_signed_in_lane(context):
    original = signed_in_concepts.on_signed_in_lane
    signed_in_concepts.on_signed_in_lane = lambda client: True
    context.add_cleanup(lambda: setattr(signed_in_concepts, "on_signed_in_lane", original))


@given("an editor signed in to a site with two proposed Concepts and two proposed topic clusters")
def _site(context):
    context.site = Site()
    on_the_signed_in_lane(context)


@given('an editor signed in to a site with the section "{slug}"')
def _sections(context, slug):
    context.site = Site()
    context.site.rows["NewsroomSection"] = {row["id"]: row for row in (section(slug),)}
    on_the_signed_in_lane(context)


@when("the editor lists the proposals")
def _list(context):
    context.listed = staff(context).knowledge_proposals_list(EDITOR)


@then("both proposed Concepts are listed with a proposal id and a revision")
def _listed(context):
    assert {row["id"] for row in context.listed["proposals"]} == {"concept:task--voice", "concept:model--tern"}
    assert all(row["revision"] == REVISION for row in context.listed["proposals"])


@then("the topic clusters are listed when the editor asks for that kind")
def _clusters(context):
    clusters = staff(context).knowledge_proposals_list(EDITOR, kind="cluster")
    assert [row["id"] for row in clusters["proposals"]] == [FIRST_CLUSTER, "cluster:steering-proposal-cluster-tc-2"]


@when('the editor shows the proposal "{identifier}"')
def _show(context, identifier):
    context.shown = staff(context).knowledge_proposal_get(EDITOR, id=identifier)


@then("it counts one confirmed and one unconfirmed mention and names the two Stories that mention it")
def _evidence(context):
    evidence = context.shown["evidence"]
    assert (evidence["confirmedMentions"], evidence["unconfirmedMentions"]) == (1, 1)
    assert {entry["lineageId"] for entry in evidence["affected"]} == {"item-a", "item-b"}


@when('the editor approves "{identifier}" at the revision they read')
def _approve(context, identifier):
    context.answer = staff(context).knowledge_proposal_approve(EDITOR, id=identifier, expectedRevision=REVISION)


@then("the Concept is accepted and its unconfirmed mention is confirmed")
def _accepted(context):
    assert context.site.rows["SemanticNode"]["voice-v1"]["status"] == "accepted"
    assert json.loads(context.site.rows["SemanticRelation"]["m2"]["metadata"])["confirmed"] is True


@then("the site was asked to write both changes conditional on that revision")
def _conditional(context):
    patches = context.site.reviews[0]
    assert {patch["modelName"] for patch in patches} == {"SemanticNode", "SemanticRelation"}
    assert next(patch for patch in patches if patch["modelName"] == "SemanticNode")["expected"]["expectedUpdatedAt"] == REVISION


@when('the editor rejects "{identifier}" at the revision they read because "{reason}"')
def _reject(context, identifier, reason):
    staff(context).knowledge_proposal_reject(EDITOR, id=identifier, expectedRevision=REVISION, reason=reason)


@then("the Concept is rejected and the decision keeps the reason")
def _rejected(context):
    row = context.site.rows["SemanticNode"]["voice-v1"]
    assert row["status"] == "rejected" and decode_review(row["changeReason"]).rejected_by.reason == "Not a topic we cover"


@then("a reason with an email address is refused")
def _email(context):
    try:
        staff(context).knowledge_proposal_reject(EDITOR, id="concept:model--tern", expectedRevision=REVISION, reason="ask ada@example.org")
    except InvalidArgument:
        return
    raise AssertionError("a reason with an email address was accepted")


@when('the editor approves "{identifier}" at a revision that is not the current one')
def _stale(context, identifier):
    context.error = None
    try:
        staff(context).knowledge_proposal_approve(EDITOR, id=identifier, expectedRevision="2020-01-01T00:00:00Z")
    except StaleRevision as error:
        context.error = error


@then("the decision is refused as a stale revision and nothing is written")
def _refused(context):
    assert isinstance(context.error, StaleRevision) and context.site.reviews == []


@when('an agent approves "{identifier}" at the revision it read')
def _agent(context, identifier):
    staff(context).knowledge_proposal_approve(AGENT, id=identifier, expectedRevision=REVISION)


@then("the Concept records the decision as made by ai")
def _ai(context):
    assert decode_review(context.site.rows["SemanticNode"]["voice-v1"]["changeReason"]).accepted_by.actor == "ai"


@then("an agent that asks to record a human decision is refused")
def _human(context):
    try:
        staff(context).knowledge_proposal_approve(AGENT, id="concept:model--tern", expectedRevision=REVISION, actor="human")
    except InvalidArgument as error:
        assert "ai" in error.message
        return
    raise AssertionError("an agent recorded a human decision")


@when('the editor approves the first topic cluster with the name "{name}"')
def _name_cluster(context, name):
    context.answer = staff(context).knowledge_proposal_approve(EDITOR, id=FIRST_CLUSTER, expectedRevision=REVISION, name=name)


@then("the cluster is accepted and named, and the figures of its run are unchanged")
def _cluster_named(context):
    row = context.site.rows["SteeringProposal"]["steering-proposal-cluster-tc-1"]
    summary = json.loads(row["summary"])
    assert (row["status"], row["displayName"], summary["memberCount"], summary["topTerms"]) == ("accepted", "Voice cloning", 4, ["voice", "clone"])


@when("the editor lists relation proposals without naming a Concept")
def _relations(context):
    context.error = None
    try:
        staff(context).knowledge_proposals_list(EDITOR, kind="relation")
    except InvalidArgument as error:
        context.error = error


@then("the answer asks for a Concept")
def _asks(context):
    assert context.error is not None and "--concept" in context.error.message


@then("listing the relations of one Concept works")
def _one(context):
    assert [row["id"] for row in staff(context).knowledge_proposals_list(EDITOR, kind="relation", concept="task--voice")["proposals"]] == ["relation:rel-1"]


@when("the editor merges a Concept through the hosted tools")
def _merge(context):
    handlers = staff(context)
    context.asked = []
    handlers._story_operation = lambda principal, operation, arguments: context.asked.append((operation, arguments)) or {"ok": True}
    signed_in_concepts.on_signed_in_lane = lambda client: True
    context.answer = handlers.knowledge_concept_merge(EDITOR, duplicate="model--tern", into="maker--lab", expectedRevision=REVISION)


@then("the site's own function is asked to merge it, which checks the editor")
def _site_function(context):
    assert context.asked == [("merge_concepts", {"duplicate": "model--tern", "into": "maker--lab", "expectedRevision": REVISION, "dryRun": False})], context.asked


@then("with operator credentials a merge on a stale revision of the duplicate is refused")
def _cli_merge(context):
    signed_in_concepts.on_signed_in_lane = lambda client: False
    try:
        staff(context).knowledge_concept_merge(OPERATOR, duplicate="model--tern", into="maker--lab", expectedRevision="old")
    except StaleRevision:
        return
    raise AssertionError("a merge ran on a stale revision")


@when('the editor creates the section "{slug}" with a title, a mission and a policy')
def _create(context, slug):
    context.answer = staff(context).knowledge_section_create(EDITOR, id=slug, title=slug.title(), editorialMission="Cover it.", editorialPolicy="Name sources.")


@then("the new section is hidden and takes the site's id prefix")
def _hidden(context):
    stored = context.site.rows["NewsroomSection"]["site#trust"]
    assert (stored["enabled"], stored["enabledStatus"]) == (False, "disabled") and "hidden" in context.answer["note"]


@then("creating a section that already exists is refused")
def _exists(context):
    try:
        staff(context).knowledge_section_create(EDITOR, id="security", title="Security", editorialMission="m", editorialPolicy="p")
    except InvalidArgument as error:
        assert "already exists" in error.message
        return
    raise AssertionError("an existing section was created again")


# --- an MCP session edits a section (the hosted papyrus and papyrus_write tools, with the commands the site offers) ---
def _mcp(context, tool: str, command: str) -> dict:
    from papyrus_content.hosted_commands import hosted_commands

    handlers = StaffReads(context.site)
    handlers.available_commands = hosted_commands({}, tenant=None, single_publication=False, shared_stack=False)
    return configured_tool(command_runner.Principal("staff", "sub-1", is_agent=True), tool, {"command": command}, staff=handlers)


@given('the site has a hidden section "{slug}"')
def _hidden_section(context, slug):
    context.site.rows["NewsroomSection"][f"site#{slug}"] = section(slug, enabled=False, order=2)


@when('the MCP session writes "{command}"')
def _mcp_writes(context, command):
    context.mcp = _mcp(context, "papyrus_write", command)


@then('the MCP answer succeeds and the section "{slug}" is shown')
def _shown(context, slug):
    assert context.mcp["ok"] is True, context.mcp
    assert context.site.rows["NewsroomSection"][f"site#{slug}"]["enabledStatus"] == "enabled"


@then('the section "{slug}" is hidden again when the MCP session writes "{command}"')
def _hidden_again(context, slug, command):
    answer = _mcp(context, "papyrus_write", command)
    assert answer["ok"] is True, answer
    assert context.site.rows["NewsroomSection"][f"site#{slug}"]["enabledStatus"] == "disabled"


@then('the MCP answer succeeds and the section "{slug}" keeps its mission')
def _keeps_mission(context, slug):
    assert context.mcp["ok"] is True and context.mcp["result"]["dryRun"] is True, context.mcp
    assert context.site.rows["NewsroomSection"][f"site#{slug}"]["editorialMission"] == "m"


@then('the section "{slug}" has the mission "{mission}" when the MCP session writes "{command}"')
def _new_mission(context, slug, mission, command):
    answer = _mcp(context, "papyrus_write", command)
    assert answer["ok"] is True, answer
    assert context.site.rows["NewsroomSection"][f"site#{slug}"]["editorialMission"] == mission


@then('the MCP answer succeeds and the MCP session reads "{command}" naming "{name}"')
def _lists_concept(context, command, name):
    assert context.mcp["ok"] is True, context.mcp
    listed = _mcp(context, "papyrus", command)
    assert listed["ok"] is True and [row["concept"] for row in listed["result"]["concepts"]] == [name], listed


@then('the section "{slug}" has no core concepts when the MCP session writes "{command}"')
def _no_core(context, slug, command):
    assert _mcp(context, "papyrus_write", command)["ok"] is True
    assert _mcp(context, "papyrus", f"knowledge sections list-concepts --section {slug}")["result"]["concepts"] == []


@then('the hosted tools offer "{commands}"')
def _offered(context, commands):
    from papyrus_content.hosted_commands import hosted_commands

    offered = hosted_commands({}, tenant=None, single_publication=False, shared_stack=False)
    assert set(commands.split(", ")) <= offered, set(commands.split(", ")) - offered


@then('the hosted tools take the text of the file for "{command}" and no path')
def _takes_the_text_of_the_file(context, command):
    from papyrus_content.command_registry import BY_PATH

    verb = BY_PATH[tuple(command.split())]
    accepted = verb.command.schema_for(False)["properties"]
    assert verb.local_inputs and all(f"{name}Text" in accepted and name not in accepted for name in verb.local_inputs), accepted
# --- end an MCP session edits a section ---
