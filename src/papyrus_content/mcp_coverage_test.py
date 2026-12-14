import pytest

from . import association_suggestions, story_reporting
from .command_runner import InvalidArgument, Principal, Unavailable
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


class EmptyTopicStore:
    """A site with no stored topic cluster context: nothing to read, so no topics source."""

    def get(self, key):
        return None


class Tools(StaffCoverage):
    client = Client()
    topic_store_error = None
    groups = None
    vector_data_reader = None

    def _require_staff(self, principal):
        return None

    def _search_store(self, principal, kind):
        return Reader()

    def _topic_store(self, principal):
        if self.topic_store_error:
            raise RuntimeError(self.topic_store_error)
        return EmptyTopicStore()


@pytest.fixture(autouse=True)
def lead_story(monkeypatch):
    monkeypatch.setattr(association_suggestions, "item_text", lambda client, kind, ref: {"kind": kind, "lineageId": "lead", "title": "Tucson newsroom", "summary": "", "body": "tucson newsroom"})
    monkeypatch.setattr(story_reporting, "story_references", lambda client, lineage: [{"referenceLineageId": "r1"}])
    monkeypatch.setenv("PAPYRUS_CONSOLE_URL", "https://news.example.test")


def test_a_story_lead_never_lists_itself_and_shares_its_cited_references():
    answer = Tools().story_coverage(PRINCIPAL, lineageId="lead")
    assert [hit["lineageId"] for hit in answer["hits"]] == ["other", "third"]   # the lead is left out; "other" has two kinds of evidence
    assert answer["hits"][0]["evidenceKinds"] == ["keyword", "references"]
    assert answer["sources"]["references"] == {"found": 1, "references": 1}


def test_a_broken_topic_store_fails_the_command_with_its_error():
    class Broken(Tools):
        topic_store_error = "storage unreachable"

    with pytest.raises(Unavailable, match="could not search the topic clusters: storage unreachable"):
        Broken().story_coverage(PRINCIPAL, lineageId="lead")


def test_a_site_with_no_stored_cluster_context_has_no_topics_source():
    answer = Tools().story_coverage(PRINCIPAL, lineageId="lead")
    assert "topics" not in answer["sources"] and "notChecked" not in answer


def test_the_limit_cuts_the_list_and_the_total_still_counts_every_hit():
    answer = Tools().story_coverage(PRINCIPAL, lineageId="lead", limit=1)
    assert len(answer["hits"]) == 1 and answer["total"] == 2


@pytest.mark.parametrize("arguments", [{}, {"lineageId": "a", "text": "b"}, {"reference": "r", "url": "https://x.test/"}, {"text": "   "}])
def test_exactly_one_lead_is_required(arguments):
    with pytest.raises(InvalidArgument):
        Tools().story_coverage(PRINCIPAL, **arguments)
