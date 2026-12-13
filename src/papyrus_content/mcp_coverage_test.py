import pytest

from . import association_suggestions, story_reporting
from .command_runner import InvalidArgument, Principal
from .mcp_coverage import StaffCoverage
from .search_document.entries import tokens

PRINCIPAL = Principal("staff", "agent", is_agent=True)


def story(lineage, title, text="", **extra):
    return {"lineageId": lineage, "title": title, "fieldTokens": tokens(title, 120), "textTokens": tokens(text, 400), "stage": "published", "status": "published", "language": "en", **extra}


class Client:
    def primary_language(self):
        return "en"

    def index_many(self, index, keys, *, limit=100):
        if index == "semanticRelationsByObjectState":
            return {"reference#r1#current": [{"predicate": "uses_evidence", "subjectKind": "item", "subjectLineageId": "other", "metadata": "{}"},
                                              {"predicate": "uses_evidence", "subjectKind": "item", "subjectLineageId": "lead", "metadata": "{}"}]}
        return {key: [{"versionNumber": 1, "status": "published", "stage": "published", "headline": "Other", "starRating": 3}] for key in keys}


class Reader:
    def entries(self, kind):
        return [story("lead", "Tucson newsroom"), story("other", "Newsroom tools", "tucson"), story("third", "Tucson police", "newsroom")]


class Tools(StaffCoverage):
    client = Client()
    groups = None
    vector_data_reader = None

    def _require_staff(self, principal):
        return None

    def _search_store(self, principal, kind):
        return Reader()

    def _topic_store(self, principal):
        raise RuntimeError("storage unreachable")


@pytest.fixture(autouse=True)
def lead_story(monkeypatch):
    monkeypatch.setattr(association_suggestions, "item_text", lambda client, kind, ref: {"kind": kind, "lineageId": "lead", "title": "Tucson newsroom", "summary": "", "body": "tucson newsroom"})
    monkeypatch.setattr(story_reporting, "story_references", lambda client, lineage: [{"referenceLineageId": "r1"}])
    monkeypatch.setenv("PAPYRUS_CONSOLE_URL", "https://news.example.test")


def test_a_story_lead_never_lists_itself_and_shares_its_cited_references():
    answer = Tools().story_coverage(PRINCIPAL, lineageId="lead")
    assert [hit["lineageId"] for hit in answer["hits"]] == ["other", "third"]   # the lead is left out; "other" has two kinds of evidence
    assert answer["hits"][0]["evidenceKinds"] == ["keyword", "references"]
    assert answer["sources"]["references"] == {"checked": True, "found": 1, "references": 1}


def test_a_failing_topic_store_is_not_checked_with_its_error_and_the_other_sources_still_answer():
    answer = Tools().story_coverage(PRINCIPAL, lineageId="lead")
    assert answer["sources"]["topics"] == {"checked": False, "error": "storage unreachable"} and answer["notChecked"] == ["topics"]


def test_the_limit_cuts_the_list_and_the_total_still_counts_every_hit():
    answer = Tools().story_coverage(PRINCIPAL, lineageId="lead", limit=1)
    assert len(answer["hits"]) == 1 and answer["total"] == 2


@pytest.mark.parametrize("arguments", [{}, {"lineageId": "a", "text": "b"}, {"reference": "r", "url": "https://x.test/"}, {"text": "   "}])
def test_exactly_one_lead_is_required(arguments):
    with pytest.raises(InvalidArgument):
        Tools().story_coverage(PRINCIPAL, **arguments)
