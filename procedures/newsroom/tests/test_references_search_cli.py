"""The by-meaning References search client, kept as library code for `references search --by-meaning` (a follow-up). `papyrus references search` itself reads the
search document now (src/papyrus_content/search_document); these tests keep this client honest until the follow-up wires it back in. Synthetic data, no network."""
import json

import pytest

from papyrus_content import references_search_cli
from papyrus_content.signed_in_lane import Refusal

RESULT = {
    "items": [
        {"reference": {"lineageId": "ref-1", "title": "Agent memory, revisited", "feedStateKey": "c#rated"}, "matchedBy": ["keyword", "meaning"], "matchedFields": ["title", "authors"]},
        {"reference": {"lineageId": "ref-2", "title": "Recollection in software", "feedStateKey": "c#unrated"}, "matchedBy": ["meaning"], "matchedFields": []},
    ],
    "nextCursor": "cursor-2",
    "lanes": {"keyword": {"status": "ok"}, "meaning": {"status": "ok"}},
}


def fetching(monkeypatch, answer):
    sent = []

    def fetch(client, query, field, variables, **_):
        sent.append((query, field, json.loads(variables["input"])))
        return answer
    monkeypatch.setattr(references_search_cli.lane, "fetch", fetch)
    return sent


def test_the_client_sends_one_query_and_defaults_ask_for_all_references(monkeypatch):
    sent = fetching(monkeypatch, RESULT)
    assert references_search_cli.operator_reference_search(object(), query=" agent memory ", show=None, limit=None, cursor=None) == RESULT
    (query, field, payload), = sent
    assert query.startswith("query ") and "mutation" not in query and field == "searchReferences"
    assert payload == {"query": "agent memory", "show": "all", "limit": 24}
    fetching(monkeypatch, RESULT)
    assert references_search_cli.operator_reference_search(object(), query="x", show="rated", limit=5, cursor="c-1") == RESULT


def test_the_summary_says_how_each_reference_matched_and_where_the_next_page_is():
    text = references_search_cli.summarize(RESULT)
    assert "Matched: title, author and meaning" in text and "Matched: meaning" in text and "Agent memory, revisited" in text and "Next page: --cursor cursor-2" in text
    down = {**RESULT, "lanes": {"keyword": {"status": "ok"}, "meaning": {"status": "failed", "message": "Meaning search is not set up for this site."}}}
    assert "Meaning search unavailable: Meaning search is not set up for this site." in references_search_cli.summarize(down)


def test_both_lanes_down_is_one_refusal(monkeypatch):
    down = {"status": "failed", "message": "x"}
    fetching(monkeypatch, {"items": [], "nextCursor": None, "lanes": {"keyword": down, "meaning": down}})
    with pytest.raises(Refusal, match="neither word search nor meaning search could run"):
        references_search_cli.operator_reference_search(object(), query="agent", show=None, limit=None, cursor=None)


def test_an_empty_question_is_refused_before_anything_is_sent(monkeypatch):
    sent = fetching(monkeypatch, RESULT)
    with pytest.raises(Refusal, match="Say what to look for"):
        references_search_cli.operator_reference_search(object(), query="  ", show=None, limit=None, cursor=None)
    assert sent == []
