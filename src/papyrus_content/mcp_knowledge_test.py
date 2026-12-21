"""The knowledge commands (PPY-08bb30): proposals, Concepts, sections and relations."""
from __future__ import annotations

import copy
import json
import subprocess
import sys

import pytest

from .knowledge_snapshot.actors import decode_review
from .knowledge_snapshot.cluster_records import METADATA_MARKER
from .command_runner import InvalidArgument, NotFound, Principal, StaffReads, StaleRevision, ToolForbidden

EDITOR = Principal("staff", "sub-1")
AGENT = Principal("staff", "sub-1", is_agent=True)
OPERATOR = Principal("staff", "operator", is_operator=True)
REVISION = "2026-12-01T00:00:00Z"


def node(key, name, status="generated", kind="task", **extra):
    return {"id": f"{key}-v1", "lineageId": key, "nodeKey": f"{kind}--{key}", "nodeKind": kind, "displayName": name, "aliases": [], "status": status, "versionState": "current",
            "versionNumber": 1, "updatedAt": REVISION, "changeReason": None, **extra}


def mention(row_id, subject, target, confirmed=False):
    return {"id": row_id, "predicate": "mentions", "subjectKind": "item", "subjectLineageId": subject, "subjectId": f"{subject}-v1", "objectKind": "semanticNode",
            "objectLineageId": target, "objectId": f"{target}-v1", "relationState": "current", "metadata": json.dumps({"confirmed": confirmed, "linkSource": "extractor"}),
            "objectStateKey": f"semanticNode#{target}#current", "subjectStateKey": f"item#{subject}#current", "updatedAt": REVISION}


def relation(row_id, subject, target, predicate="uses", metadata=None):
    return {"id": row_id, "predicate": predicate, "subjectKind": "semanticNode", "subjectLineageId": subject, "subjectId": f"{subject}-v1", "objectKind": "semanticNode",
            "objectLineageId": target, "objectId": f"{target}-v1", "relationState": "current", "metadata": json.dumps(metadata or {"evidence": "Both appear together."}),
            "objectStateKey": f"semanticNode#{target}#current", "subjectStateKey": f"semanticNode#{subject}#current", "updatedAt": REVISION}


def cluster(uid, status="proposed", name=None):
    summary = {"kind": METADATA_MARKER, "clusterUid": uid, "topTerms": ["voice", "clone"], "memberCount": 4, "event": "new", "runId": "run-1", "weeklySeries": {"2026-W44": 4}}
    return {"id": f"steering-proposal-cluster-{uid}", "proposalKind": "topic_cluster", "status": status, "summary": json.dumps(summary, sort_keys=True), "displayName": name,
            "title": "voice, clone", "description": "A cluster.", "updatedAt": REVISION}


class Site:
    """A knowledge graph in memory that answers the reads the handlers make and the site's review mutation, which refuses a stale patch the way the site does."""

    INDEXES = {"semanticNodesByNodeKey": "nodeKey", "semanticNodesByLineage": "lineageId"}

    def __init__(self):
        self.rows = {
            "SemanticNode": {row["id"]: row for row in (node("voice", "Voice cloning"), node("tern", "Tern-3", kind="model"), node("lab", "Some Lab", "accepted", "maker"))},
            "SemanticRelation": {row["id"]: row for row in (mention("m1", "item-a", "voice", True), mention("m2", "item-b", "voice"), relation("rel-1", "voice", "lab"))},
            "SteeringProposal": {row["id"]: row for row in (cluster("tc-1"), cluster("tc-2"))},
            "NewsroomSection": {},
        }
        self.reviews: list[list[dict]] = []
        self.tenant_id = None

    def primary_language(self):
        return "en"

    def get_record(self, model, record_id):
        return copy.deepcopy(self.rows.get(model, {}).get(record_id))

    def list_records(self, model, **_):
        return copy.deepcopy(list(self.rows.get(model, {}).values()))

    def list_by_index(self, index, key, **_):
        if index == "newsroomSectionsByEnabledStatus":
            return copy.deepcopy([row for row in self.rows["NewsroomSection"].values() if row.get("enabledStatus") == key])
        if index == "entityLabelsByName":
            return []   # no other Concept answers to a name here
        field = self.INDEXES[index]
        return copy.deepcopy([row for row in self.rows["SemanticNode"].values() if row.get(field) == key])

    def list_semantic_relations_by_object_state(self, state):
        return copy.deepcopy([row for row in self.rows["SemanticRelation"].values() if row.get("objectStateKey") == state])

    def list_semantic_relations_by_subject_state(self, state):
        return copy.deepcopy([row for row in self.rows["SemanticRelation"].values() if row.get("subjectStateKey") == state])

    def create_record(self, model, payload):
        if payload["id"] in self.rows[model]:
            raise RuntimeError("The conditional request failed")
        self.rows[model][payload["id"]] = copy.deepcopy(payload)

    def update_record(self, model, payload):
        self.rows[model][payload["id"]].update(copy.deepcopy(payload))

    def upsert(self, model, payload):
        (self.update_record if payload["id"] in self.rows[model] else self.create_record)(model, payload)

    def graphql(self, query, variables=None):
        assert "applyKnowledgeReview" in query
        patches = json.loads(variables["patches"])
        self.reviews.append(patches)
        for patch in patches:   # the site checks every patch before it writes any
            expected = dict(patch["expected"])
            row = self.rows[{"SemanticNode": "SemanticNode", "SemanticRelation": "SemanticRelation", "SteeringProposal": "SteeringProposal"}[patch["modelName"]]][expected["id"]]
            if expected.get("expectedUpdatedAt") not in (None, row.get("updatedAt")):
                raise ValueError("stale_revision: The row changed.")
        for patch in patches:
            expected = {key: value for key, value in patch["expected"].items() if key != "expectedUpdatedAt"}
            self.rows[patch["modelName"]][expected["id"]].update(expected)
        return {"applyKnowledgeReview": {"ok": True, "applied": len(patches), "origin": "cli"}}


@pytest.fixture
def site(monkeypatch):
    fake = Site()
    monkeypatch.setattr("papyrus_content.signed_in_concepts.on_signed_in_lane", lambda client: True)   # the editor's token: the site's review mutation writes
    return fake


def staff(site):
    return StaffReads(site)


def test_proposals_list_concepts_clusters_and_relations(site):
    handlers = staff(site)
    concepts = handlers.knowledge_proposals_list(EDITOR)
    assert [(row["id"], row["status"], row["revision"]) for row in concepts["proposals"]] == [("concept:task--voice", "generated", REVISION), ("concept:model--tern", "generated", REVISION)] \
        or {row["id"] for row in concepts["proposals"]} == {"concept:task--voice", "concept:model--tern"}
    clusters = handlers.knowledge_proposals_list(EDITOR, kind="cluster")
    assert [row["id"] for row in clusters["proposals"]] == ["cluster:steering-proposal-cluster-tc-1", "cluster:steering-proposal-cluster-tc-2"]
    assert clusters["proposals"][0]["topTerms"] == ["voice", "clone"]
    relations = handlers.knowledge_proposals_list(EDITOR, kind="relation", concept="task--voice")
    assert [row["id"] for row in relations["proposals"]] == ["relation:rel-1"] and relations["proposals"][0]["state"] == "proposed"
    accepted = handlers.knowledge_proposals_list(EDITOR, status="accepted")
    assert [row["id"] for row in accepted["proposals"]] == ["concept:maker--lab"]


def test_proposals_list_pages(site):
    first = staff(site).knowledge_proposals_list(EDITOR, limit=1)
    assert len(first["proposals"]) == 1 and first["nextToken"] == "1" and first["total"] == 2
    second = staff(site).knowledge_proposals_list(EDITOR, limit=1, nextToken=first["nextToken"])
    assert second["nextToken"] is None and second["proposals"][0]["id"] != first["proposals"][0]["id"]
    with pytest.raises(InvalidArgument):
        staff(site).knowledge_proposals_list(EDITOR, nextToken="x")


def test_relation_proposals_need_a_concept_over_mcp_but_not_on_the_command_line(site, monkeypatch):
    with pytest.raises(InvalidArgument, match="--concept"):
        staff(site).knowledge_proposals_list(EDITOR, kind="relation")
    with pytest.raises(InvalidArgument, match="--concept"):
        staff(site).knowledge_relations_list(EDITOR)
    monkeypatch.setattr("papyrus_content.knowledge_snapshot.commands._node_relations", lambda client: [row for row in client.list_records("SemanticRelation") if row["subjectKind"] == "semanticNode"])
    everything = staff(site).knowledge_relations_list(OPERATOR, all=True)
    assert [row["id"] for row in everything["relations"]] == ["relation:rel-1"]
    with pytest.raises(InvalidArgument, match="--concept"):   # --all is the command line's: an editor's session cannot list every Concept's relations
        staff(site).knowledge_relations_list(EDITOR, all=True)


def test_proposal_ids_must_name_their_kind(site):
    for bad in ("voice", "thing:voice", "concept:"):
        with pytest.raises(InvalidArgument, match="concept:<node key>"):
            staff(site).knowledge_proposal_get(EDITOR, id=bad)
    with pytest.raises(NotFound):
        staff(site).knowledge_proposal_get(EDITOR, id="concept:task--nope")
    with pytest.raises(NotFound):
        staff(site).knowledge_proposal_get(EDITOR, id="cluster:rel-1")


def test_a_proposal_shows_its_evidence(site):
    shown = staff(site).knowledge_proposal_get(EDITOR, id="concept:task--voice")
    assert shown["evidence"]["confirmedMentions"] == 1 and shown["evidence"]["unconfirmedMentions"] == 1
    assert {entry["lineageId"] for entry in shown["evidence"]["affected"]} == {"item-a", "item-b"}
    related = staff(site).knowledge_proposal_get(EDITOR, id="relation:rel-1")
    assert related["evidence"]["explanation"] == "Both appear together." and related["proposal"]["subjectLineageId"] == "voice"
    grouped = staff(site).knowledge_proposal_get(EDITOR, id="cluster:steering-proposal-cluster-tc-1")
    assert grouped["evidence"]["memberCount"] == 4 and grouped["evidence"]["topTerms"] == ["voice", "clone"]


def test_approve_concept_sends_accept_patches_with_the_expected_revision(site):
    answer = staff(site).knowledge_proposal_approve(EDITOR, id="concept:task--voice", expectedRevision=REVISION)
    assert answer["applied"] == 2   # the node and the one unconfirmed mention
    patches = site.reviews[0]
    node_patch = next(patch for patch in patches if patch["modelName"] == "SemanticNode")["expected"]
    assert node_patch["status"] == "accepted" and node_patch["expectedUpdatedAt"] == REVISION
    assert next(patch for patch in patches if patch["modelName"] == "SemanticRelation")["expected"]["id"] == "m2"
    assert site.rows["SemanticNode"]["voice-v1"]["status"] == "accepted"
    assert json.loads(site.rows["SemanticRelation"]["m2"]["metadata"])["confirmed"] is True
    assert answer["proposal"]["status"] == "accepted"


def test_reject_records_the_reason_in_rejected_by(site):
    staff(site).knowledge_proposal_reject(EDITOR, id="concept:task--voice", expectedRevision=REVISION, reason="Not a topic we cover")
    marks = decode_review(site.rows["SemanticNode"]["voice-v1"]["changeReason"])
    assert marks.rejected_by.reason == "Not a topic we cover" and marks.rejected_by.actor == "human"
    staff(site).knowledge_proposal_reject(EDITOR, id="relation:rel-1", expectedRevision=REVISION, reason="Wrong direction")
    assert json.loads(site.rows["SemanticRelation"]["rel-1"]["metadata"])["rejectedBy"]["reason"] == "Wrong direction"
    staff(site).knowledge_proposal_reject(EDITOR, id="cluster:steering-proposal-cluster-tc-2", expectedRevision=REVISION, reason="Too broad")
    rejected = site.rows["SteeringProposal"]["steering-proposal-cluster-tc-2"]
    assert rejected["status"] == "rejected" and json.loads(rejected["summary"])["rejectedBy"]["reason"] == "Too broad"
    assert json.loads(rejected["summary"])["topTerms"] == ["voice", "clone"]   # the run's figures stay


def test_a_reason_must_be_plain_words(site):
    with pytest.raises(InvalidArgument, match="email"):
        staff(site).knowledge_proposal_reject(EDITOR, id="concept:task--voice", expectedRevision=REVISION, reason="ask ada@example.org")
    with pytest.raises(InvalidArgument):
        staff(site).knowledge_proposal_reject(EDITOR, id="concept:task--voice", expectedRevision=REVISION, reason="x" * 501)


def test_stale_revision_is_refused(site):
    for method, identifier in ((staff(site).knowledge_proposal_approve, "concept:task--voice"), (staff(site).knowledge_proposal_reject, "relation:rel-1"),
                               (staff(site).knowledge_proposal_approve, "cluster:steering-proposal-cluster-tc-1")):
        with pytest.raises(StaleRevision, match="Read it again"):
            method(EDITOR, id=identifier, expectedRevision="2020-01-01T00:00:00Z")
    assert site.reviews == []
    site.rows["SemanticNode"]["voice-v1"]["updatedAt"] = "2026-12-02T00:00:00Z"   # moved after the revision was read, but before the site check: the site refuses it too
    original = staff(site)._check_revision
    staff(site)._check_revision = lambda row, expected: None
    try:
        with pytest.raises(StaleRevision):
            StaffReads.knowledge_proposal_approve.__get__(staff(site))(EDITOR, id="concept:task--voice", expectedRevision=REVISION)
    finally:
        staff(site)._check_revision = original


def test_an_agent_cannot_record_a_human_decision(site):
    with pytest.raises(InvalidArgument, match="records its decisions as ai"):
        staff(site).knowledge_proposal_approve(AGENT, id="concept:task--voice", expectedRevision=REVISION, actor="human")
    staff(site).knowledge_proposal_approve(AGENT, id="concept:task--voice", expectedRevision=REVISION)
    assert decode_review(site.rows["SemanticNode"]["voice-v1"]["changeReason"]).accepted_by.actor == "ai"
    staff(site).knowledge_proposal_approve(EDITOR, id="concept:model--tern", expectedRevision=REVISION, actor="ai")
    assert decode_review(site.rows["SemanticNode"]["tern-v1"]["changeReason"]).accepted_by.actor == "ai"


def test_cluster_approve_can_name_the_cluster(site):
    answer = staff(site).knowledge_proposal_approve(EDITOR, id="cluster:steering-proposal-cluster-tc-1", expectedRevision=REVISION, name="Voice cloning")
    row = site.rows["SteeringProposal"]["steering-proposal-cluster-tc-1"]
    assert (row["status"], row["displayName"]) == ("accepted", "Voice cloning") and json.loads(row["summary"])["acceptedBy"]["actor"] == "human"
    assert answer["proposal"]["title"] == "Voice cloning"
    with pytest.raises(InvalidArgument, match="name"):
        staff(site).knowledge_proposal_approve(EDITOR, id="concept:model--tern", expectedRevision=REVISION, name="Tern")


def test_adopt_and_approve_concept_run_the_same_review(site):
    other = copy.deepcopy(site)
    staff(site).knowledge_concept_adopt(EDITOR, concept="task--voice", expectedRevision=REVISION)
    staff(other).knowledge_proposal_approve(EDITOR, id="concept:task--voice", expectedRevision=REVISION)
    def without_clock(patches):
        return [{**patch, "expected": {key: value for key, value in patch["expected"].items() if key != "updatedAt"}} for patch in patches]

    assert without_clock(site.reviews[0]) == without_clock(other.reviews[0])
    by_id = copy.deepcopy(Site())
    staff(by_id).knowledge_concept_adopt(EDITOR, concept="voice-v1", expectedRevision=REVISION)   # a node id works as well as a node key


def test_merge_and_change_kind_ask_the_sites_function_for_an_editors_session_and_write_directly_with_operator_credentials(site, monkeypatch):
    arguments = {"duplicate": "model--tern", "into": "maker--lab", "expectedRevision": REVISION}
    asked = []
    monkeypatch.setattr("papyrus_content.story_operations.call_story_operation", lambda client, operation, args: asked.append((operation, args)) or {"ok": True, "changes": {}})
    staff(site).knowledge_concept_merge(EDITOR, **arguments)   # an agent in an editor's session: the site's function does it
    staff(site).knowledge_concept_change_kind(EDITOR, concept="task--voice", kind="maker", dryRun=True)
    assert asked == [("merge_concepts", {**arguments, "dryRun": False}), ("change_concept_kind", {"concept": "task--voice", "kind": "maker", "dryRun": True})]
    monkeypatch.setattr("papyrus_content.signed_in_concepts.on_signed_in_lane", lambda client: True)
    staff(site).knowledge_concept_merge(OPERATOR, **arguments)   # an operator principal on a signed-in session is no different
    assert len(asked) == 3
    monkeypatch.setattr("papyrus_content.signed_in_concepts.on_signed_in_lane", lambda client: False)
    asked.clear()
    site.rows["SemanticNode"]["tern-v1"]["nodeKind"] = "maker"
    site.rows["SemanticNode"]["tern-v1"]["nodeKey"] = "maker--tern"
    with pytest.raises(StaleRevision):
        staff(site).knowledge_concept_merge(OPERATOR, duplicate="maker--tern", into="maker--lab", expectedRevision="old")
    dry = staff(site).knowledge_concept_merge(OPERATOR, duplicate="maker--tern", into="maker--lab", expectedRevision=REVISION, dryRun=True)
    assert dry["dryRun"] is True and dry["changes"] and site.rows["SemanticNode"]["tern-v1"]["status"] == "generated"
    done = staff(site).knowledge_concept_merge(OPERATOR, duplicate="maker--tern", into="maker--lab", expectedRevision=REVISION)
    assert done["duplicate"] == "maker--tern" and done["into"] == "maker--lab" and "wiki sync" in done["next"]
    assert site.rows["SemanticNode"]["tern-v1"]["status"] == "superseded" and "Tern-3" in site.rows["SemanticNode"]["lab-v1"]["aliases"]


def section(slug, enabled=True, order=1):
    return {"id": f"site#{slug}", "title": slug.title(), "shortTitle": slug.title(), "type": "canonical", "enabled": enabled, "enabledStatus": "enabled" if enabled else "disabled",
            "sortOrder": order, "editorialMission": "m", "editorialPolicy": "p", "updatedAt": REVISION}


def test_sections_list_show_create(site):
    site.rows["NewsroomSection"] = {row["id"]: row for row in (section("security"), section("culture", order=2), section("drafts", enabled=False, order=3))}
    listed = staff(site).knowledge_sections_list(EDITOR)
    assert [row["slug"] for row in listed["sections"]] == ["security", "culture"]
    assert [row["slug"] for row in staff(site).knowledge_sections_list(EDITOR, includeDisabled=True)["sections"]] == ["security", "culture", "drafts"]
    shown = staff(site).knowledge_section_get(EDITOR, section="Security")
    assert shown["section"]["id"] == "site#security" and shown["section"]["revision"] == REVISION
    with pytest.raises(NotFound, match="Available sections"):
        staff(site).knowledge_section_get(EDITOR, section="nope")
    created = staff(site).knowledge_section_create(EDITOR, id="trust", title="Trust", editorialMission="Cover trust.", editorialPolicy="Name sources.")
    assert created["section"]["id"] == "site#trust"


def test_create_section_starts_disabled_and_uses_the_sites_id_prefix(site):
    site.rows["NewsroomSection"] = {row["id"]: row for row in (section("security"),)}
    created = staff(site).knowledge_section_create(EDITOR, id="trust", title="Trust", editorialMission="Cover trust.", editorialPolicy="Name sources.", sortOrder=7)
    stored = site.rows["NewsroomSection"]["site#trust"]
    assert (stored["enabled"], stored["enabledStatus"], stored["sortOrder"], stored["shortTitle"]) == (False, "disabled", 7, "Trust") and "hidden" in created["note"]
    enabled = staff(site).knowledge_section_create(EDITOR, id="bright", title="Bright", editorialMission="m", editorialPolicy="p", enabled=True)
    assert site.rows["NewsroomSection"]["site#bright"]["enabledStatus"] == "enabled" and enabled["note"] == ""
    assert site.rows["NewsroomSection"]["site#bright"]["sortOrder"] == 8   # the last one plus one
    site.rows["NewsroomSection"] = {}
    staff(site).knowledge_section_create(EDITOR, id="first", title="First", editorialMission="m", editorialPolicy="p")
    assert "first" in site.rows["NewsroomSection"]   # no site prefix to follow: the slug itself


def test_create_refuses_an_existing_section(site):
    site.rows["NewsroomSection"] = {row["id"]: row for row in (section("security"),)}
    for arguments in ({"id": "security", "title": "Another"}, {"id": "other", "title": "Security"}):
        with pytest.raises(InvalidArgument, match="already exists"):
            staff(site).knowledge_section_create(EDITOR, **arguments, editorialMission="m", editorialPolicy="p")
    with pytest.raises(InvalidArgument, match="lowercase"):
        staff(site).knowledge_section_create(EDITOR, id="Bad Slug", title="t", editorialMission="m", editorialPolicy="p")


def test_update_turns_a_hidden_section_on_and_back_off(site):
    site.rows["NewsroomSection"] = {row["id"]: row for row in (section("security"), section("agents", enabled=False, order=2))}
    done = staff(site).knowledge_section_update(EDITOR, id="agents", enabled=True)
    stored = site.rows["NewsroomSection"]["site#agents"]
    assert (stored["enabled"], stored["enabledStatus"]) == (True, "enabled") and stored["updatedAt"] != REVISION
    assert done["section"]["enabled"] is True and done["changes"] == [{"field": "enabled", "before": False, "after": True}] and done["dryRun"] is False
    staff(site).knowledge_section_update(EDITOR, id="agents", enabled=False)
    assert site.rows["NewsroomSection"]["site#agents"]["enabledStatus"] == "disabled"


def test_update_changes_only_the_text_given_and_clears_guidance_with_empty_text(site):
    site.rows["NewsroomSection"] = {"site#security": {**section("security"), "assignmentGuidance": "Old guidance", "killCriteria": "Old kill"}}
    done = staff(site).knowledge_section_update(EDITOR, id="security", editorialPolicy="  New policy.  ", assignmentGuidance="")
    stored = site.rows["NewsroomSection"]["site#security"]
    assert stored["editorialPolicy"] == "New policy." and stored["assignmentGuidance"] is None
    assert (stored["editorialMission"], stored["killCriteria"]) == ("m", "Old kill")
    assert {change["field"] for change in done["changes"]} == {"editorialPolicy", "assignmentGuidance"}


def test_update_dry_run_and_no_change_write_nothing(site):
    site.rows["NewsroomSection"] = {"site#security": section("security")}
    before = copy.deepcopy(site.rows["NewsroomSection"])
    dry = staff(site).knowledge_section_update(EDITOR, id="security", editorialMission="Changed", dryRun=True)
    assert dry["dryRun"] is True and dry["changes"][0]["after"] == "Changed" and site.rows["NewsroomSection"] == before
    same = staff(site).knowledge_section_update(EDITOR, id="security", editorialMission="m", enabled=True)
    assert same["unchanged"] is True and same["changes"] == [] and site.rows["NewsroomSection"] == before


def test_update_refuses_empty_mission_nothing_to_update_and_an_unknown_section(site):
    site.rows["NewsroomSection"] = {"site#security": section("security")}
    with pytest.raises(InvalidArgument, match="editorialMission cannot be empty"):
        staff(site).knowledge_section_update(EDITOR, id="security", editorialMission="  ")
    with pytest.raises(InvalidArgument, match="Nothing to update"):
        staff(site).knowledge_section_update(EDITOR, id="security")
    with pytest.raises(NotFound, match="Available sections"):
        staff(site).knowledge_section_update(EDITOR, id="nope", enabled=True)


def test_update_reads_a_text_file_only_where_the_command_line_names_one(site, tmp_path):
    site.rows["NewsroomSection"] = {"site#security": section("security")}
    policy = tmp_path / "policy.md"
    policy.write_text("From a file.\n", encoding="utf-8")
    handlers = staff(site)
    handlers.local_inputs = {"editorialPolicyFile": str(policy)}
    handlers.knowledge_section_update(EDITOR, id="security")
    assert site.rows["NewsroomSection"]["site#security"]["editorialPolicy"] == "From a file."
    with pytest.raises(InvalidArgument, match="not both"):
        handlers.knowledge_section_update(EDITOR, id="security", editorialPolicy="Inline too.")
    handlers.local_inputs = {"editorialPolicyFile": str(tmp_path / "missing.md")}
    with pytest.raises(InvalidArgument, match="Cannot read"):
        handlers.knowledge_section_update(EDITOR, id="security")


def test_a_shared_tenant_backend_refuses_section_updates_and_another_tenants_row(site):
    site.rows["NewsroomSection"] = {"site#security": section("security")}
    site.tenant_id = "t"
    with pytest.raises(ToolForbidden):
        StaffReads(site).knowledge_section_update(EDITOR, id="security", enabled=False)
    site.rows["NewsroomSection"]["site#security"]["tenantId"] = "other"
    with pytest.raises(ToolForbidden, match="another publication"):
        StaffReads(site, single_publication=True).knowledge_section_update(EDITOR, id="security", enabled=False)
    assert site.rows["NewsroomSection"]["site#security"]["enabled"] is True


def test_core_concepts_of_a_section_link_list_and_unlink(site):
    site.rows["NewsroomSection"] = {"site#security": section("security")}
    handlers = staff(site)
    assert handlers.knowledge_section_concepts_list(EDITOR, section="security")["concepts"] == []
    dry = handlers.knowledge_section_concept_link(EDITOR, section="security", concept="maker--lab", dryRun=True)
    assert dry["action"] == "add" and dry["dryRun"] is True and "coreConcepts" not in site.rows["NewsroomSection"]["site#security"]
    done = handlers.knowledge_section_concept_link(EDITOR, section="security", concept="maker--lab", note="The lab.")
    assert done["action"] == "add" and done["concept"] == "Some Lab" and done["section"] == "site#security"
    listed = handlers.knowledge_section_concepts_list(EDITOR, section="Security")["concepts"]
    assert [(row["concept"], row["state"], row["note"]) for row in listed] == [("Some Lab", "core", "The lab.")]
    assert handlers.knowledge_section_concept_link(EDITOR, section="security", concept="maker--lab", note="The lab.")["action"] == "unchanged"
    assert handlers.knowledge_section_concept_link(EDITOR, section="security", concept="maker--lab", note="Changed.")["action"] == "update note"
    assert handlers.knowledge_section_concept_unlink(EDITOR, section="security", concept="maker--lab", dryRun=True)["dryRun"] is True
    assert len(handlers.knowledge_section_concepts_list(EDITOR, section="security")["concepts"]) == 1
    assert handlers.knowledge_section_concept_unlink(EDITOR, section="security", concept="maker--lab")["action"] == "remove"
    assert handlers.knowledge_section_concepts_list(EDITOR, section="security")["concepts"] == []


def test_core_concept_links_refuse_an_unknown_concept_and_one_not_in_the_section(site):
    site.rows["NewsroomSection"] = {"site#security": section("security")}
    with pytest.raises(InvalidArgument, match="No concept is named"):
        staff(site).knowledge_section_concept_link(EDITOR, section="security", concept="Nothing Like It")
    with pytest.raises(InvalidArgument, match="does not have the core concept"):
        staff(site).knowledge_section_concept_unlink(EDITOR, section="security", concept="maker--lab")
    with pytest.raises(NotFound):
        staff(site).knowledge_section_concepts_list(EDITOR, section="nope")


def test_concept_search_list_and_query(site, monkeypatch):
    seen = {}

    def search(client, provider, query, *, limit, list_all):
        seen.update(provider=provider, query=query, limit=limit, list_all=list_all)
        return {"results": [], "mode": "list" if list_all else "search"}

    monkeypatch.setattr("papyrus_content.concept_search.search_concepts", search)
    monkeypatch.setattr("papyrus_content.concept_search.default_provider", lambda: "index")
    assert staff(site).knowledge_concept_search(EDITOR, query="voice", limit=5)["mode"] == "search" and seen == {"provider": "index", "query": "voice", "limit": 5, "list_all": False}
    assert staff(site).knowledge_concept_search(EDITOR, list=True)["mode"] == "list" and seen["provider"] is None and seen["limit"] == 10
    with pytest.raises(InvalidArgument, match="--list"):
        staff(site).knowledge_concept_search(EDITOR)
    monkeypatch.setattr("papyrus_content.concept_search.default_provider", lambda: (_ for _ in ()).throw(RuntimeError("no vector library")))
    staff(site).knowledge_concept_search(EDITOR, query="voice")
    assert seen["provider"] is None   # no index here: the search falls back to names


def test_concept_related_reuses_related_concepts(site, monkeypatch):
    monkeypatch.setattr("papyrus_content.link_suggestions.related_concepts", lambda client, concept, *, limit: {"concept": {"name": concept}, "limit": limit})
    assert staff(site).knowledge_concept_related(EDITOR, concept="voice") == {"concept": {"name": "voice"}, "limit": 15}
    monkeypatch.setattr("papyrus_content.link_suggestions.related_concepts", lambda client, concept, *, limit: (_ for _ in ()).throw(ValueError("No accepted concept is named 'x'.")))
    with pytest.raises(InvalidArgument, match="No accepted concept"):
        staff(site).knowledge_concept_related(EDITOR, concept="x")


def test_knowledge_commands_are_refused_on_a_tenant_backend_without_a_declaration(site):
    site.tenant_id = "tenant-1"
    with pytest.raises(ToolForbidden):
        staff(site).knowledge_proposals_list(EDITOR)


def test_knowledge_lambda_imports_stay_light():
    code = ("import sys, papyrus_content.mcp_knowledge as k, papyrus_content.mcp_reference_curation as r\n"
            "heavy = [m for m in ('papyrus_content.knowledge_snapshot.commands', 'papyrus_content.projection.engine', 'papyrus_content.reference_intake') if m in sys.modules]\n"
            "print(heavy)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, env={"PYTHONPATH": "src", "PATH": ""}).stdout
    assert out.strip() == "[]"


def test_the_command_line_reads_a_section_text_from_a_file_and_the_enabled_switch(site, tmp_path, monkeypatch):
    import io

    from . import grammar_cli

    monkeypatch.setenv("PAPYRUS_SITE", "")
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_ENDPOINT", raising=False)
    monkeypatch.setattr("papyrus_content.grammar_cli._staff", lambda client, verb: StaffReads(client))
    site.rows["NewsroomSection"] = {"site#agents": section("agents", enabled=False)}
    policy = tmp_path / "policy.md"
    policy.write_text("Name sources.\n", encoding="utf-8")
    for words in (["--id", "agents", "--editorial-policy-file", str(policy), "--enabled"], ):
        out, err = io.StringIO(), io.StringIO()
        status = grammar_cli.run(["knowledge", "sections", "update", *words, "--json"], client=site, out=out, err=err)
        assert status == 0, err.getvalue() + out.getvalue()
    stored = site.rows["NewsroomSection"]["site#agents"]
    assert (stored["editorialPolicy"], stored["enabledStatus"]) == ("Name sources.", "enabled")
