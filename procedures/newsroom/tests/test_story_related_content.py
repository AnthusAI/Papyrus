"""The measured checklist step ``related_content`` (docs/story-procedure.md, "The Related content step"; features_backend/stories/story-related-content.feature). The backend is a fake."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from papyrus_content import newsroom_process as process
from papyrus_content import story_checklist as checklist
from papyrus_content import story_related_content as related
from papyrus_content.story_reporting import create_story, latest_story_version, save_story_version, story_references
from procedures.newsroom.tests.fake_client import FakeAuthoringClient

PERSON = {"kind": "person", "label": "Ryan", "sub": "sub-1"}
NOW = "2026-12-15T10:00:00Z"


@pytest.fixture(autouse=True)
def no_check_store(real_checklist_gate):
    with patch("papyrus_content.editorial_commands.read_item_check_run", lambda item_id: None):
        yield


def suggestions(stories=(), references=()):
    """What ``suggest_links`` answers: ranked candidates per kind."""
    return {"story": {"lineageId": "x", "title": "x"}, "concepts": [{"name": "c"}], "linkedStories": 0, "linkedReferences": 0, "requests": 0,
            "candidates": {"articles": [dict(s, type="article", command=f"papyrus stories related link L --to {s['id']}", shared=["c"]) for s in stories], "posts": [],
                           "references": [dict(r, host="example.org", command=f"papyrus stories references link L --reference {r['id']}", shared=["c"]) for r in references]}}


def drafted(answer):
    """A Story at the review stage with a body, a Reference to link and a suggest_links that answers ``answer``."""
    client = FakeAuthoringClient()
    lineage = create_story(client, title="Linked", section_key=None, actor="AI")["lineageId"]
    save_story_version(client, lineage, front_matter_yaml='title: "Linked"', body_markus="A draft.", actor="AI", change_reason="draft", stage="review")
    client.tables.setdefault("Reference", {})["ref-1"] = {"id": "ref-1", "lineageId": "ref-1", "versionNumber": 1, "versionState": "current", "curationStatus": "accepted", "title": "A source"}
    return client, lineage, patch("papyrus_content.link_suggestions.suggest_links", lambda *a, **k: answer)


def row_of(client, lineage, key="related_content"):
    return {row["stepKey"]: row for row in checklist.read_steps(client, lineage)}[key]


def sync(client, lineage):
    return checklist.sync_checklist(client, lineage, now=NOW)


def test_the_step_is_measured_not_manual_and_a_new_template_version():
    step = process.STEP_BY_KEY["related_content"]
    assert not step.manual and not step.optional and step.status == process.LIVE
    assert process.TEMPLATE_VERSION >= 10


def test_with_candidates_and_no_links_the_step_stays_open_and_names_what_is_missing_and_the_commands():
    client, lineage, patched = drafted(suggestions([{"id": "other", "title": "Other", "score": 2.0}], [{"id": "ref-1", "title": "A source", "score": 0.5}]))
    with patched:
        sync(client, lineage)
        assert row_of(client, lineage)["state"] == "open"
        facts = process.story_facts(client, lineage)
        state, text = related.related_evidence(facts["related"])
    assert state == "not_done"
    assert "linked Story" in text and f"papyrus stories related link {lineage} --to <lineage id>" in text and "inline hyperlink" in text
    assert f"papyrus stories references link {lineage} --reference <id> --role see_also" in text


def test_the_suggestions_are_stored_once_on_the_version_and_a_confident_reference_is_linked_by_itself():
    client, lineage, patched = drafted(suggestions([{"id": "other", "title": "Other", "score": 2.0}], [{"id": "ref-1", "title": "A source", "score": 5.0}]))
    with patched:
        sync(client, lineage)
    stored = json.loads(latest_story_version(client, lineage)["metadata"])[related.SUGGESTIONS_KEY]
    assert [entry["id"] for entry in stored["stories"]] == ["other"] and stored["autoLinked"] == ["ref-1"]
    links = story_references(client, lineage)
    assert [(link["referenceLineageId"], link["role"], link["addedBy"]) for link in links] == [("ref-1", "see_also", related.AUTO_ACTOR)]
    # no Story link is ever made by itself: the copy needs its hyperlink first
    assert not [r for r in client.tables.get("SemanticRelation", {}).values() if r.get("objectKind") == "item"]
    calls = []
    with patch("papyrus_content.link_suggestions.suggest_links", lambda *a, **k: calls.append(1) or suggestions()):
        sync(client, lineage)
    assert calls == [], "computed once for a version, not on every change"


def test_a_reference_below_the_threshold_is_suggested_but_not_linked():
    client, lineage, patched = drafted(suggestions([], [{"id": "ref-1", "title": "A source", "score": 0.4}]))
    with patched:
        sync(client, lineage)
    assert story_references(client, lineage) == []
    assert json.loads(latest_story_version(client, lineage)["metadata"])[related.SUGGESTIONS_KEY]["references"][0]["id"] == "ref-1"


def test_a_reference_a_person_took_back_is_never_linked_again():
    client, lineage, patched = drafted(suggestions([], [{"id": "ref-1", "title": "A source", "score": 5.0}]))
    from papyrus_content.reference_links import retract_relation
    from papyrus_content.story_reporting import link_reference_to_story

    link_reference_to_story(client, lineage, "ref-1", role="cited", actor="Ryan")
    relation = client.list_by_index("semanticRelationsBySubjectState", f"item#{lineage}#current")[0]
    retract_relation(client, relation, actor="Ryan")
    with patched:
        sync(client, lineage)
    assert story_references(client, lineage) == [] or all(link["addedBy"] != related.AUTO_ACTOR for link in story_references(client, lineage))


def test_the_site_sets_the_threshold_in_its_procedure_document_and_false_turns_auto_linking_off():
    assert process.procedure_problems({"steps": [{"key": "publish"}], "autoLinkReferenceScore": 3}) == []
    assert process.procedure_problems({"steps": [{"key": "publish"}], "autoLinkReferenceScore": False}) == []
    assert process.procedure_problems({"steps": [{"key": "publish"}], "autoLinkReferenceScore": 0})
    assert process.procedure_problems({"steps": [{"key": "publish"}], "autoLinkReferenceScore": "high"})
    procedure = process.procedure_from_document({"steps": [{"key": "related_content"}, {"key": "publish"}], "autoLinkReferenceScore": 3})
    assert process.Procedure.from_spec(procedure.spec()).auto_link_reference_score == 3


def test_a_kind_with_no_candidate_is_met_by_itself_and_the_text_says_so():
    client, lineage, patched = drafted(suggestions([], []))
    with patched:
        sync(client, lineage)
    row = row_of(client, lineage)
    assert row["state"] == "done" and row["actorKind"] == "system" and "Automatically, from the Story's links" in row["actorLabel"]
    assert "no Story to link was suggested, so none is required" in row["evidence"] and "no Reference to link was suggested" in row["evidence"]


def test_links_of_both_kinds_close_the_step_and_one_of_two_does_not():
    from papyrus_content.story_reporting import link_reference_to_story

    client, lineage, patched = drafted(suggestions([{"id": "other", "title": "Other", "score": 2.0}], [{"id": "ref-1", "title": "A source", "score": 0.4}]))
    with patched:
        sync(client, lineage)
        link_reference_to_story(client, lineage, "ref-1", role="consulted", actor="Ryan")
        sync(client, lineage)
        assert row_of(client, lineage)["state"] == "open", "a Reference alone is not enough while a Story is suggested"
        facts = process.story_facts(client, lineage)
        assert "linked Reference" not in related.related_evidence(facts["related"])[1].split("linked Story")[0]
        client.tables.setdefault("Item", {})["other-v1"] = {"id": "other-v1", "lineageId": "other", "versionNumber": 1, "versionState": "current", "type": "article", "stage": "published", "headline": "Other", "title": "Other", "status": "published", "metadata": "{}", "bodyMarkus": "x"}
        from papyrus_content.story_links import link_stories

        link_stories(client, latest_story_version(client, lineage), client.tables["Item"]["other-v1"], actor="Ryan")
        sync(client, lineage)
    assert row_of(client, lineage)["state"] == "done"


def test_the_step_cannot_be_marked_done_by_hand_but_a_skip_with_a_reason_is_allowed_and_kept():
    client, lineage, patched = drafted(suggestions([{"id": "other", "title": "Other", "score": 2.0}], [{"id": "ref-1", "title": "A source", "score": 0.4}]))
    with patched:
        sync(client, lineage)
        with pytest.raises(checklist.ChecklistError, match="cannot be marked done by hand"):
            checklist.set_step(client, lineage, "related_content", "done", actor=PERSON, note="Linked one story.")
        with pytest.raises(checklist.ChecklistError, match="needs a reason"):
            checklist.set_step(client, lineage, "related_content", "skipped", actor=PERSON)
        checklist.set_step(client, lineage, "related_content", "skipped", actor=PERSON, reason="Nothing fits this one.")
    assert row_of(client, lineage)["state"] == "skipped"


def test_the_status_and_the_hint_show_a_skip_and_why_and_an_open_step_shows_what_is_missing():
    client, lineage, patched = drafted(suggestions([{"id": "other", "title": "Other", "score": 2.0}], []))
    with patched:
        sync(client, lineage)
        facts = process.story_facts(client, lineage)
        open_view = process.resolve(process.assess(facts), checklist.read_steps(client, lineage), facts)
        hint = next(row["hint"] for row in open_view["steps"] if row["key"] == "related_content")
        assert "needs at least one linked Story" in hint and lineage in hint
        checklist.set_step(client, lineage, "related_content", "skipped", actor=PERSON, reason="Nothing fits this one.")
        facts = process.story_facts(client, lineage)
        view = process.resolve(process.assess(facts), checklist.read_steps(client, lineage), facts)
    assert "skipped with a reason: related_content (Nothing fits this one.)" in process.status_text(view)


def test_publishing_refuses_an_unlinked_story_names_the_commands_and_shows_a_skip_in_the_answer():
    from papyrus_content.publishing import PublishError, publish_item

    client, lineage, patched = drafted(suggestions([{"id": "other", "title": "Other", "score": 2.0}], []))
    with patched:
        sync(client, lineage)
        for row in checklist.read_steps(client, lineage):
            if row["state"] == "open" and row["stepKey"] in checklist.required_keys() and row["stepKey"] != "related_content":
                checklist.set_step(client, lineage, row["stepKey"], "skipped", actor=PERSON, reason="Covered elsewhere.")
        version = latest_story_version(client, lineage)
        with pytest.raises(checklist.ChecklistError, match=r"Add related associations \(related_content\): needs at least one linked Story"):
            checklist.require_checklist_closed(client, version)
        checklist.set_step(client, lineage, "related_content", "skipped", actor=PERSON, reason="Nothing fits this one.")
        skipped = checklist.require_checklist_closed(client, latest_story_version(client, lineage))
    assert skipped == [{"key": "related_content", "label": "Add related associations", "reason": "Nothing fits this one."}]
    assert PublishError and publish_item
