"""The Reference curation commands beyond decide and rate (PPY-617c64): read-text, add, clear-rating, set-section, link-concept, unlink-concept."""
from __future__ import annotations

import json

import pytest

from . import concept_tags
from .command_runner import InvalidArgument, NotFound, Principal, StaffReads, StaleRevision

EDITOR = Principal("staff", "sub-1")
AGENT = Principal("staff", "sub-1", is_agent=True)


class Site:
    """A one-Reference site: it answers the Reference reads and the mutations the handlers send, and records every mutation."""

    def __init__(self, status="pending", stars=None):
        self.row = {"id": "ref-v1", "lineageId": "ref", "tenantId": None, "versionNumber": 1, "versionState": "current", "title": "A source", "sourceUri": "https://example.org/a",
                    "curationStatus": status, "starRating": stars, "updatedAt": "2026-12-07T10:00:00Z"}
        self.sent: list[tuple[str, dict]] = []
        self.intake_answer = None
        self.tenant_id = None
        self.fail_decision = False
        self.sections = [{"id": "mom#security", "title": "Privacy & Security", "enabled": True, "sortOrder": 1}]

    def list_by_index(self, index, key, **_kwargs):
        return list(self.sections) if (index, key) == ("newsroomSectionsByEnabledStatus", "enabled") else []

    def graphql(self, query, variables=None):
        variables = variables or {}
        if "listReferencesByLineageAndVersion" in query:
            return {"listReferencesByLineageAndVersion": {"items": [dict(self.row)], "nextToken": None}}
        name = query.split("(")[0].split()[-1]
        self.sent.append((name, variables))
        if "intakePendingReferences" in query:
            created = self.intake_answer
            if created is None:   # the site creates a new Reference as its approval says: accepted, rated and filed in the one write
                approval = json.loads(variables["input"])["items"][0].get("approval")
                if approval is not None:
                    self.row.update(curationStatus="accepted", starRating=approval.get("stars"), curationSectionId="mom#security" if approval.get("section") else None)
                created = {"ok": True, "references": [{"id": "ref-v1", "lineageId": "ref", "curationStatus": self.row["curationStatus"], "created": True}]}
            return {"intakePendingReferences": json.dumps(created)}
        if "agentReviewReferenceCuration" in query:
            if self.fail_decision:
                raise RuntimeError("the site is busy")
            self.row.update(curationStatus="accepted" if variables["action"] == "accept" else "rejected", updatedAt="2026-12-07T10:05:00Z")
            return {"agentReviewReferenceCuration": {"ok": True, "action": variables["action"], "referenceId": "ref-v1", "status": self.row["curationStatus"], "reasonCode": variables.get("reasonCode")}}
        if "reviewReferenceCuration(" in query and "agentReviewReferenceCuration" not in query:   # the person's own route (PPY-a14b5a)
            self.row.update(curationStatus="accepted" if variables["action"] == "accept" else "rejected", updatedAt="2026-12-07T10:05:00Z")
            return {"reviewReferenceCuration": {"ok": True, "action": variables["action"], "referenceId": "ref-v1", "status": self.row["curationStatus"], "reasonCode": variables.get("reasonCode")}}
        if "setReferenceStars(" in query and "agentSetReferenceStars" not in query:
            self.row.update(starRating=variables["stars"], updatedAt="2026-12-07T10:06:00Z")
            return {"setReferenceStars": {"ok": True, "referenceId": "ref-v1", "stars": variables["stars"], "status": self.row["curationStatus"]}}
        if "agentSetReferenceStars" in query:
            stars = None if "clear: true" in query else variables["stars"]
            self.row.update(starRating=stars, updatedAt="2026-12-07T10:06:00Z")
            return {"agentSetReferenceStars": {"ok": True, "referenceId": "ref-v1", "stars": stars, "status": self.row["curationStatus"]}}
        raise AssertionError(query)


def staff(site=None):
    return StaffReads(site or Site())


def test_read_text_returns_the_slice_and_next_offset(monkeypatch):
    seen = {}

    def read(client, lineage, *, offset, limit):
        seen.update(lineage=lineage, offset=offset, limit=limit)
        return {"referenceId": "ref-v1", "text": "abc", "totalCharacters": 9, "offset": offset, "returnedCharacters": 3, "nextOffset": offset + 3}

    monkeypatch.setattr("papyrus_content.reference_text_read.read_reference_text", read)
    answer = staff().reference_read_text(EDITOR, lineageId="ref", offset=3, length=3)
    assert answer["text"]["nextOffset"] == 6 and seen == {"lineage": "ref", "offset": 3, "limit": 3}
    staff().reference_read_text(EDITOR, lineageId="ref")
    assert (seen["offset"], seen["limit"]) == (0, 20000)


def test_read_text_without_captured_text_says_so(monkeypatch):
    from .reference_text_read import NoCapturedText

    def read(*_args, **_kwargs):
        raise NoCapturedText("none", {"referenceId": "ref-v1", "url": "https://example.org/a", "captureStatus": "blocked"})

    monkeypatch.setattr("papyrus_content.reference_text_read.read_reference_text", read)
    answer = staff().reference_read_text(EDITOR, lineageId="ref")
    assert answer["text"] is None and answer["captureStatus"] == "blocked" and "No captured text" in answer["note"]


def test_read_text_of_an_unknown_reference_is_not_found():
    site = Site()
    site.graphql = lambda query, variables=None: {"listReferencesByLineageAndVersion": {"items": [], "nextToken": None}}
    with pytest.raises(NotFound):
        staff(site).reference_read_text(EDITOR, lineageId="nope")


ADD = {"url": "https://example.org/a", "title": "A source", "rationale": "Primary source"}


def test_add_approves_a_new_reference_in_the_one_request_that_creates_it():
    site = Site()
    answer = staff(site).reference_add(EDITOR, **ADD)
    assert [name for name, _ in site.sent] == ["IntakePendingReferences"]   # no later call for a client to die before
    sent = json.loads(site.sent[0][1]["input"])["items"][0]
    assert sent == {"source_uri": "https://example.org/a", "title": "A source", "ingestion_rationale": "Primary source", "approval": {}}
    assert (answer["created"], answer["approved"], answer["reference"]["curationStatus"]) == (True, True, "accepted")


def test_add_approves_an_existing_pending_reference_and_never_leaves_it_pending():
    site = Site()
    site.intake_answer = {"ok": True, "references": [{"id": "ref-v1", "lineageId": "ref", "curationStatus": "pending", "created": False, "matchedBy": ["sourceUri"]}]}
    answer = staff(site).reference_add(EDITOR, **ADD)
    assert (answer["created"], answer["approved"], answer["matchedBy"]) == (False, True, ["sourceUri"])
    assert answer["reference"]["curationStatus"] == "accepted"


def test_add_leaves_a_rejected_reference_rejected_and_says_so():
    site = Site(status="rejected")
    site.intake_answer = {"ok": True, "references": [{"id": "ref-v1", "lineageId": "ref", "curationStatus": "rejected", "created": False, "matchedBy": ["sourceUri"]}]}
    answer = staff(site).reference_add(EDITOR, **ADD, stars=4)
    assert answer["approved"] is False and answer["reference"]["curationStatus"] == "rejected"
    assert "rejected" in answer["problems"][0] and "references approve" in answer["problems"][0]
    assert [name for name, _ in site.sent] == ["IntakePendingReferences"]   # no decision and no rating on a rejected source


def test_add_sends_the_stars_with_the_address_and_makes_no_later_call():
    site = Site()
    answer = staff(site).reference_add(EDITOR, **ADD, stars=4)
    assert [name for name, _ in site.sent] == ["IntakePendingReferences"]
    assert json.loads(site.sent[0][1]["input"])["items"][0]["approval"] == {"stars": 4}
    assert answer["reference"]["starRating"] == 4 and answer["approved"] is True


def test_add_rates_an_existing_accepted_reference_with_the_rating_call():
    site = Site(status="accepted")
    site.intake_answer = {"ok": True, "references": [{"id": "ref-v1", "lineageId": "ref", "curationStatus": "accepted", "created": False, "matchedBy": ["sourceUri"]}]}
    answer = staff(site).reference_add(EDITOR, **ADD, stars=4)
    assert [name for name, _ in site.sent] == ["IntakePendingReferences", "AgentReferenceStars"]
    assert (answer["approved"], answer["reference"]["starRating"]) == (False, 4)


def test_add_answers_with_the_intake_progress_and_never_reads_the_source():
    site = Site()
    answer = staff(site).reference_add(EDITOR, **ADD)
    assert answer["intake"]["continues"] is True and answer["intake"]["capture"] == "none" and answer["intake"]["prediction"] == "pending"
    assert "continue on the site" in answer["intake"]["note"]
    assert answer["reference"]["intake"] == answer["intake"]


def test_add_says_when_the_prediction_could_not_be_requested():
    site = Site()
    site.intake_answer = {"ok": True, "references": [{"id": "ref-v1", "lineageId": "ref", "curationStatus": "pending", "created": True}],
                          "prediction": {"requested": 0, "ok": False, "error": "Cloud predictions are not enabled for this publication."}}
    answer = staff(site).reference_add(EDITOR, **ADD)
    assert "could not be requested: Cloud predictions are not enabled" in answer["intake"]["problem"]


def test_add_sends_the_section_with_the_address_and_makes_no_later_call():
    site = Site()
    answer = staff(site).reference_add(EDITOR, **ADD, stars=4, section="security")
    assert [name for name, _ in site.sent] == ["IntakePendingReferences"]
    assert json.loads(site.sent[0][1]["input"])["items"][0]["approval"] == {"stars": 4, "section": "security"}
    assert answer["reference"]["section"] == {"id": "mom#security", "title": "Privacy & Security"}


def test_add_files_an_existing_accepted_reference_with_the_section_call(monkeypatch):
    site = Site(status="accepted")
    site.intake_answer = {"ok": True, "references": [{"id": "ref-v1", "lineageId": "ref", "curationStatus": "accepted", "created": False, "matchedBy": ["sourceUri"]}]}
    seen = {}

    def change(client, **arguments):
        seen.update(arguments)
        site.row.update(curationSectionId="mom#security", updatedAt="2026-12-07T10:07:00Z")
        return {"ok": True, "changed": True, "sectionId": "mom#security"}

    monkeypatch.setattr("papyrus_content.reference_section.set_reference_section", change)
    answer = staff(site).reference_add(EDITOR, **ADD, section="security")
    assert seen["section"] == "security" and seen["expected_revision"] == "2026-12-07T10:00:00Z"
    assert answer["reference"]["section"] == {"id": "mom#security", "title": "Privacy & Security"}


def test_add_refuses_an_unknown_section_before_adding_anything():
    site = Site()
    with pytest.raises(InvalidArgument, match="no section 'nowhere'"):
        staff(site).reference_add(EDITOR, **ADD, section="nowhere")
    assert site.sent == []


def test_add_does_not_file_a_rejected_reference_and_says_so():
    site = Site(status="rejected")
    site.intake_answer = {"ok": True, "references": [{"id": "ref-v1", "lineageId": "ref", "curationStatus": "rejected", "created": False, "matchedBy": ["sourceUri"]}]}
    answer = staff(site).reference_add(EDITOR, **ADD, section="security")
    assert any("section was not set" in problem for problem in answer["problems"])
    assert [name for name, _ in site.sent] == ["IntakePendingReferences"]


def test_show_carries_the_section_and_the_progress_of_the_intake():
    site = Site(status="accepted")
    site.row.update(curationSectionId="mom#security", captureState="full", predictedAcceptProbability=0.8)
    card = staff(site).reference_get(EDITOR, lineageId="ref")["reference"]
    assert card["section"] == {"id": "mom#security", "title": "Privacy & Security"}
    assert card["intake"]["capture"] == "full" and card["intake"]["prediction"] == "ready" and card["intake"]["continues"] is False
    site.row.update(curationSectionId=None)
    assert staff(site).reference_get(EDITOR, lineageId="ref")["reference"]["section"] is None


def test_add_reports_source_manual():
    assert staff().reference_add(EDITOR, **ADD)["source"] == "manual"


def test_add_is_safe_to_repeat_after_a_failed_approve_of_an_existing_reference():
    site = Site()
    site.fail_decision = True
    site.intake_answer = {"ok": True, "references": [{"id": "ref-v1", "lineageId": "ref", "curationStatus": "pending", "created": False, "matchedBy": ["sourceUri"]}]}
    with pytest.raises(InvalidArgument, match="added but not finished.*Run the same command again"):
        staff(site).reference_add(EDITOR, **ADD)
    site.fail_decision = False
    again = staff(site).reference_add(EDITOR, **ADD)
    assert again["created"] is False and again["approved"] is True


def test_add_refuses_an_address_that_is_not_a_web_address():
    with pytest.raises(InvalidArgument, match="url"):
        staff().reference_add(EDITOR, url="ftp://example.org/a", title="t", rationale="r")


def test_clear_rating_is_conditional_on_the_revision_and_clears_through_the_rating_mutation():
    site = Site(status="accepted", stars=3)
    with pytest.raises(StaleRevision):
        staff(site).reference_clear_rating(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision="2026-01-01T00:00:00Z")
    answer = staff(site).reference_clear_rating(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision="2026-12-07T10:00:00Z")
    assert answer["reference"]["starRating"] is None and answer["rating"]["stars"] is None
    assert site.sent[-1][0] == "AgentClearReferenceStars"


def test_set_section_refuses_a_stale_revision():
    with pytest.raises(StaleRevision):
        staff(Site(status="accepted")).reference_set_section(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision="old", section="security")


def test_set_section_needs_section_or_clear():
    base = {"lineageId": "ref", "expectedCurrentVersionId": "ref-v1", "expectedRevision": "2026-12-07T10:00:00Z"}
    for arguments in ({}, {"section": "security", "clear": True}):
        with pytest.raises(InvalidArgument, match="section"):
            staff(Site(status="accepted")).reference_set_section(EDITOR, **base, **arguments)


def test_set_section_sends_the_revision_to_the_site_and_maps_a_stale_answer(monkeypatch):
    from .operator_errors import GraphQLRequestError

    seen = {}

    def change(client, **arguments):
        seen.update(arguments)
        if arguments["section"] == "late":
            raise GraphQLRequestError("stale_revision: The Reference changed.")
        return {"ok": True, "changed": True, "sectionId": "s#security"}

    monkeypatch.setattr("papyrus_content.reference_section.set_reference_section", change)
    base = {"lineageId": "ref", "expectedCurrentVersionId": "ref-v1", "expectedRevision": "2026-12-07T10:00:00Z"}
    answer = staff(Site(status="accepted")).reference_set_section(EDITOR, **base, section="security")
    assert answer["section"]["sectionId"] == "s#security" and seen["expected_revision"] == "2026-12-07T10:00:00Z" and seen["clear"] is False
    with pytest.raises(StaleRevision):
        staff(Site(status="accepted")).reference_set_section(EDITOR, **base, section="late")


def test_link_concept_writes_once_and_reports_exists_the_second_time(monkeypatch):
    outcomes = iter(["write", "exists"])
    calls = []

    def tag(client, kind, target, concepts, *, actor, provenance, note, apply, reinstate=False, decide_edge=None):
        calls.append((kind, target, concepts, actor, provenance, note, apply))
        return {"target": target, "concepts": [{"nodeKey": "topic--x", "outcome": next(outcomes)}]}

    monkeypatch.setattr(concept_tags, "tag_with_concepts", tag)
    first = staff().reference_link_concept(AGENT, lineageId="ref", concept="x", note="why")
    second = staff().reference_link_concept(EDITOR, lineageId="ref", concept="x")
    assert (first["outcome"], second["outcome"]) == ("write", "exists")
    assert calls[0][3:] == ("user:sub-1 via an agent", "derived", "why", True) and calls[1][3:5] == ("user:sub-1", "human")


def test_link_concept_maps_a_missing_reference_and_an_unknown_concept(monkeypatch):
    def tag(*_args, **_kwargs):
        raise ValueError("Reference not found: nope")

    monkeypatch.setattr(concept_tags, "tag_with_concepts", tag)
    with pytest.raises(NotFound):
        staff().reference_link_concept(EDITOR, lineageId="nope", concept="x")
    monkeypatch.setattr(concept_tags, "tag_with_concepts", lambda *_a, **_k: (_ for _ in ()).throw(ValueError("No accepted concept is named 'x'.")))
    with pytest.raises(InvalidArgument, match="No accepted concept"):
        staff().reference_link_concept(EDITOR, lineageId="ref", concept="x")


class TagSite:
    def __init__(self, relation):
        self.relation = relation
        self.sent = []

    def graphql(self, query, variables=None):
        self.sent.append((query, variables))
        return {"decideReferenceLink": {"ok": True, "relationId": self.relation["id"], "relationState": "rejected", "decision": "reject"}}


def patch_tag_lookup(monkeypatch, relation):
    monkeypatch.setattr(concept_tags, "current_reference", lambda client, target: {"id": "ref-v1", "lineageId": "ref"})
    monkeypatch.setattr(concept_tags, "resolve_concept_exact", lambda client, text, **kw: {"id": "node-v1", "lineageId": "node", "nodeKey": "topic--x"})
    monkeypatch.setattr(concept_tags, "_existing_tag", lambda client, state_kind, lineage, node: relation)


def test_unlink_concept_rejects_the_tag_through_the_site(monkeypatch):
    relation = {"id": "rel-1", "relationState": "current", "metadata": json.dumps({"kind": "reference.concept"})}
    patch_tag_lookup(monkeypatch, relation)
    site = TagSite(relation)
    answer = concept_tags.untag_concept(site, "reference", "ref", "x", note="Not about it")
    assert answer == {"target": "ref", "nodeKey": "topic--x", "relationId": "rel-1", "outcome": "removed"}
    assert site.sent[0][1] == {"relationId": "rel-1", "decision": "reject", "note": "Not about it"}


def test_unlink_concept_of_an_absent_tag_is_absent(monkeypatch):
    for relation in (None, {"id": "rel-1", "relationState": "rejected", "metadata": "{}"}):
        patch_tag_lookup(monkeypatch, relation)
        site = TagSite(relation or {"id": "x"})
        assert concept_tags.untag_concept(site, "reference", "ref", "x")["outcome"] == "absent" and site.sent == []


def test_unlink_concept_refuses_a_tag_found_by_text_extraction(monkeypatch):
    relation = {"id": "rel-2", "relationState": "current", "metadata": json.dumps({"kind": "mention"})}
    patch_tag_lookup(monkeypatch, relation)
    with pytest.raises(ValueError, match="text extraction"):
        concept_tags.untag_concept(TagSite(relation), "reference", "ref", "x")


def test_the_unlink_handler_maps_the_library_errors(monkeypatch):
    monkeypatch.setattr(concept_tags, "untag_concept", lambda *_a, **_k: {"outcome": "removed"})
    assert staff().reference_unlink_concept(EDITOR, lineageId="ref", concept="x")["outcome"] == "removed"
    monkeypatch.setattr(concept_tags, "untag_concept", lambda *_a, **_k: (_ for _ in ()).throw(ValueError("This tag came from text extraction; reject it in the newsroom.")))
    with pytest.raises(InvalidArgument, match="text extraction"):
        staff().reference_unlink_concept(EDITOR, lineageId="ref", concept="x")


def test_reject_passes_the_reason_code():
    site = Site()
    staff(site).reference_reject(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision="2026-12-07T10:00:00Z", decision="reject",
                                 note="Off topic", reasonCode="out_of_scope")
    assert site.sent[-1][1]["reasonCode"] == "out_of_scope"
    with pytest.raises(InvalidArgument, match="reasonCode"):
        staff(Site()).reference_reject(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision="2026-12-07T10:00:00Z", decision="reject",
                                       note="Off topic", reasonCode="because")


def test_a_rejected_concept_tag_is_reinstated_by_an_editors_decision_through_the_site(monkeypatch):
    relation = {"id": "rel-1", "relationState": "rejected", "predicate": "tagged_with", "metadata": json.dumps({"kind": "reference.concept"})}
    patch_tag_lookup(monkeypatch, relation)
    monkeypatch.setattr(concept_tags, "concept_page_keys", lambda client: set())
    site = TagSite(relation)
    refused = concept_tags.tag_with_concepts(site, "reference", "ref", ["x"], actor="user:sub-1", provenance="human")
    assert refused["concepts"][0]["outcome"] == "rejected" and "--reinstate" in refused["concepts"][0]["warning"] and site.sent == []
    answer = concept_tags.tag_with_concepts(site, "reference", "ref", ["x"], actor="user:sub-1 via an agent", provenance="derived", reinstate=True,
                                            decide_edge=lambda relation_id: site.graphql("decide", {"relationId": relation_id, "decision": "accept"}))
    row = answer["concepts"][0]
    assert row["outcome"] == "write" and row["reinstated"] is True and site.sent == [("decide", {"relationId": "rel-1", "decision": "accept"})]


def test_the_reference_adapter_decides_through_the_sites_mutation(monkeypatch):
    relation = {"id": "rel-1", "relationState": "rejected", "predicate": "tagged_with", "metadata": "{}"}
    patch_tag_lookup(monkeypatch, relation)
    monkeypatch.setattr(concept_tags, "concept_page_keys", lambda client: set())
    site = TagSite(relation)
    answer = staff(site).reference_link_concept(AGENT, lineageId="ref", concept="x", reinstate=True)
    assert answer["outcome"] == "write" and site.sent[0][1] == {"relationId": "rel-1", "decision": "accept", "note": None}
