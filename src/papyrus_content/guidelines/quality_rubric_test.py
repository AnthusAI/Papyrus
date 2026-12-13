"""The quality rubric document: what it may hold, which rubric governs a type, and how one rubric is set or removed without touching the others."""
from papyrus_content.guidelines import validate_document
from papyrus_content.guidelines.quality_rubric import KIND, document_with, rubric_for


def problems(document):
    return [(problem.path, problem.message) for problem in validate_document(KIND, document)]


def test_a_document_holds_a_site_wide_rubric_and_one_rubric_for_each_type():
    assert problems({"schemaVersion": 1, "rubric": "Reports something checkable.", "types": {"release": "Names what changed.", "article": "Leads with the finding."}}) == []


def test_a_type_name_must_be_a_lowercase_story_type_and_a_rubric_must_have_text():
    assert problems({"schemaVersion": 1, "types": {"Not A Type": "x"}})[0][0] == "types"
    assert problems({"schemaVersion": 1, "types": {"release": "  "}})[0][0] == "types"
    assert problems({"schemaVersion": 1, "rubric": ""})[0][0] == "rubric"


def test_the_rubric_of_a_type_is_its_own_else_the_site_wide_one_else_none():
    document = {"rubric": "Wide.", "types": {"release": "Own."}}
    assert rubric_for(document, "release") == {"text": "Own.", "scope": "type", "type": "release"}
    assert rubric_for(document, "article") == {"text": "Wide.", "scope": "site", "type": "article"}
    assert rubric_for({}, "article")["scope"] is None and rubric_for(None, None)["text"] is None


def test_setting_one_rubric_keeps_the_others_and_clearing_the_last_type_drops_the_field():
    document = document_with(None, text="Wide.", story_type=None)
    document = document_with(document, text="Own.", story_type="release")
    document = document_with(document, text="Other.", story_type="article")
    assert document == {"schemaVersion": 1, "rubric": "Wide.", "types": {"release": "Own.", "article": "Other."}}
    document = document_with(document, text=None, story_type="release")
    document = document_with(document, text=None, story_type="article")
    assert document == {"schemaVersion": 1, "rubric": "Wide."}
    assert document_with(document, text=None, story_type=None) == {"schemaVersion": 1}
