from __future__ import annotations

import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from behave import then, when

from papyrus_content import opportunities


def run(context, args, *, offline=True):
    root = context.repo_root / "features_backend" / "fixtures" / "opportunities"
    base = ["--references", str(root / "references.json"), "--price-per-read", "0.005"]
    if offline:
        base += ["--posts", str(root / "recorded-search.json")]
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        context.opportunity_exit = opportunities.main([*base, *args])
    context.opportunity_error = err.getvalue()
    context.opportunity_result = json.loads(out.getvalue()) if out.getvalue() else {}


@when("I run the Opportunities command against a saved search with duplicate replies and an already cited source")
def offline_search(context):
    run(context, ["--max-reads", "10"])


@then("the review queue has two opportunities with their exact target, original source, and contribution")
def review_queue(context):
    assert context.opportunity_exit == 0, context.opportunity_error
    first, second = context.opportunity_result["opportunities"]
    assert first["target_url"] == "https://x.com/i/web/status/100"
    assert first["thread_url"] == first["target_url"]
    assert first["source_url"] == first["share_url"] == "https://example.org/municipal-access-logs"
    assert first["contribution_to_review"].startswith("An independently reviewed access log")
    assert second["target_url"] == "https://x.com/i/web/status/200"
    assert second["share_url"] == "https://publication.example.org/notes/audit-disclosures"
    assert second["source_url"] == "https://example.org/audit-disclosures"
    assert second["contribution_to_review"].startswith("A quarterly disclosure schedule")


@then("the run counts five read posts and does not follow the next page")
def read_receipt(context):
    result = context.opportunity_result
    assert result["post_reads"] == 5
    assert result["requested_post_limit"] == 10
    assert result["estimated_usd"] == "0.025"
    assert len(result["searches"]) == 1
    assert result["searches"][0]["more_available"] is True
    assert result["mode"] == "offline"


@when("I run the Opportunities command with a maximum of nine reads")
def small_budget(context):
    with patch.object(opportunities, "search_x") as search:
        with patch.dict(os.environ, {opportunities.TOKEN_ENV: "test-only"}):
            run(context, ["--max-reads", "9"], offline=False)
        search.assert_not_called()


@then("the command refuses without searching")
def refused(context):
    assert context.opportunity_exit == 2
    assert "at least 10 results" in context.opportunity_error


@when("I run the Opportunities command against a saved search with only an unrelated post")
def unrelated_search(context):
    query = "municipal access logs -is:retweet"
    root = context.repo_root / "features_backend" / "fixtures" / "opportunities"
    read = opportunities.load_input
    with patch.object(opportunities, "load_input", side_effect=lambda path: (
        {query: {"data": [{"id": "400", "text": "Lunch looks delicious."}]}}
        if path == root / "recorded-search.json" else read(path)
    )):
        run(context, ["--max-reads", "10"])


@then("the review queue is empty")
def no_candidates(context):
    assert context.opportunity_exit == 0, context.opportunity_error
    assert not context.opportunity_result["opportunities"]


@when("I run the live Opportunities command with a fake X transport")
def live_search(context):
    response = b'{"data":[],"meta":{"next_token":"not-followed"}}'
    with patch.object(opportunities, "build_opener") as build:
        with patch.dict(os.environ, {opportunities.TOKEN_ENV: "test-only"}):
            build.return_value.open.return_value = io.BytesIO(response)
            run(context, ["--max-reads", "10"], offline=False)
        build.return_value.open.assert_called_once()
        context.opportunity_request = build.return_value.open.call_args.args[0]


@then("it requests one Recent Search page of ten posts by GET and never sends a post")
def get_only(context):
    assert context.opportunity_exit == 0, context.opportunity_error
    assert context.opportunity_result["mode"] == "live"
    request = context.opportunity_request
    url = urlsplit(request.full_url)
    assert request.get_method() == "GET"
    assert (url.scheme, url.hostname, url.path) == ("https", "api.x.com", "/2/tweets/search/recent")
    assert parse_qs(url.query)["max_results"] == ["10"]
    assert request.get_header("Authorization") == "Bearer test-only"


def brief(**overrides):
    return opportunities.Reference.parse({
        "title": "Audit guidance", "url": "https://example.org/audit", "query": "plate audits",
        "keywords": ["plate audit", "retention"], "contribution": "The audit lists query reasons, not returned plates.",
        **overrides,
    })


@when("I replay a search where a different result page contains a reply already making the point")
def observed_duplicate(context):
    refs = [brief(), brief(query="plate sharing", keywords=["different subject"])]
    pages = {
        "plate audits": {"data": [{"id": "101", "conversation_id": "101", "text": "What can a plate audit show?"}]},
        "plate sharing": {"data": [{"id": "102", "conversation_id": "101", "text": "The audit lists query reasons, not returned plates.",
                                   "entities": {"urls": [{"expanded_url": "https://example.org/audit?utm_source=x"}]}}]},
    }
    context.fetches = []

    def fetch(query, count):
        context.fetches.append((query, count))
        return pages[query]

    context.opportunity_result = opportunities.find_opportunities(refs, 20, 5, fetch)


@then("that conversation is omitted even though the root would have matched")
def omitted(context):
    assert context.opportunity_result["opportunities"] == []


@then("no page beyond the capture was fetched")
def captured_pages_only(context):
    assert context.fetches == [("plate audits", 10), ("plate sharing", 10)]


@when("I replay a search containing a recent reply to an older root and a keyword-only match")
def older_root(context):
    refs = [brief(), brief(keywords=["exports"], url="https://example.org/export",
                          evidence="The report logs only direct searches.",
                          contribution="Direct query totals do not measure onward sharing.")]
    data = [
        {"id": "201", "conversation_id": "201", "text": "Plate audit and retention?"},
        {"id": "202", "conversation_id": "100", "text": "Does that include exports?"},
    ]
    context.opportunity_result = opportunities.find_opportunities(
        refs, 10, 5, lambda *_: {"data": data, "meta": {"more_available": True}},
    )


@then("the first candidate identifies the exact reply and the separate root")
def exact_target_and_root(context):
    reply, root = context.opportunity_result["opportunities"]
    assert (reply["target_post_id"], reply["conversation_id"]) == ("202", "100")
    assert reply["source_url"] == "https://example.org/export"
    assert reply["target_url"].endswith("/202") and reply["thread_url"].endswith("/100")
    assert (root["target_post_id"], root["conversation_id"]) == ("201", "201")


@then("the candidate notes only partial coverage and no live check")
def partial_coverage(context):
    reply, _ = context.opportunity_result["opportunities"]
    assert reply["coverage"] == {"scope": "search_page_only", "root_seen": False,
                                 "more_available": True, "live_target_checked": False}
    assert "Search pages are partial" in context.opportunity_result["review_required"]


@when("I rank the same captured thread in two publications with separate decision sets")
def publication_decisions(context):
    capture = [([brief()], [{"id": "101", "conversation_id": "101", "text": "Plate audit?"}], False)]
    context.first_publication = opportunities.rank_captured_conversations(
        capture, candidate_limit=1, decided_conversations={"101"},
    )
    context.second_publication = opportunities.rank_captured_conversations(
        capture, candidate_limit=1, decided_conversations={"205"},
    )


@then("the dismissed conversation is absent for the first publication only")
def site_decisions(context):
    assert context.first_publication == []
    assert [row["conversation_id"] for row in context.second_publication] == ["101"]


@when("I replay a matching post without a conversation ID")
def missing_conversation_id(context):
    rows = [{"id": "101", "text": "Plate audit?"}]
    context.opportunity_result = opportunities.find_opportunities([brief()], 10, 5, lambda *_: {"data": rows})
    context.opportunity_exit = 0


@when("I replay the Renton reporting example with a captured reply about {reply}")
def renton_examples(context, reply):
    url = "https://jsis.washington.edu/humanrights/2025/10/21/leaving-the-door-wide-open/"
    ref = brief(url=url, title="UW Center for Human Rights report",
                evidence="The Renton Network Audit showed Border Patrol searches; the corresponding sharing report did not list explicit authorization.",
                contribution="Compare Renton's Network Sharing report with its Network Audit before inferring who searched.")
    if reply == "a separate finding in the report":
        response = {"text": "The report describes separate searches that Renton ran on behalf of an HSI agent.",
                    "entities": {"urls": [{"expanded_url": url + "#side-door"}]}}
    else:
        assert reply == "the same point in other words"
        response = {"text": "Check both the actual query log and the authorized-sharing list to see who searched."}
    rows = [{"id": "367", "conversation_id": "367", "text": "How would we verify the Renton plate audit?"},
            {"id": "368", "conversation_id": "367", **response}]
    context.opportunity_result = opportunities.find_opportunities([ref], 10, 1, lambda *_: {"data": rows})


@then("the new suggestion remains for editorial review and source already linked is {linked}")
def cited_source_is_a_signal(context, linked):
    candidate, = context.opportunity_result["opportunities"]
    assert candidate["target_post_id"] == candidate["conversation_id"] == "367"
    assert candidate["source_already_linked"] is (linked == "yes")
    assert candidate["supporting_passage"].startswith("The Renton Network Audit")


@then("reply coverage is partial and may miss paraphrases")
def paraphrase_caveat(context):
    assert "Search pages are partial and paraphrases may be missed" in context.opportunity_result["review_required"]
