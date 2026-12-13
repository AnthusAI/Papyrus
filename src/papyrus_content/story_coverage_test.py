from . import story_coverage as coverage
from .search_document.entries import tokens
from .search_document.related import rank_by_words


def entry(lineage, fields, text="", **extra):
    return {"lineageId": lineage, "fieldTokens": tokens(fields, 120), "textTokens": tokens(text, 400), "stage": "published", "language": "en", **extra}


ENTRIES = [entry("a", "Vibe Journalism", "Tucson Reuters Institute police release automated"), entry("b", "Gardens", "tomatoes compost police"), entry("c", "Tucson budget", "council vote")]


def test_a_rare_shared_word_outranks_a_common_one_and_a_word_no_entry_holds_counts_for_nothing():
    ranked = rank_by_words(ENTRIES, ["tucson", "police", "zzzz"], lambda row: True)
    assert [row["entry"]["lineageId"] for row in ranked] == ["a", "c", "b"]   # a holds both rare words, c only tucson (in its title, which counts double), b only the commoner police
    assert ranked[0]["inFields"] is False and ranked[1]["inFields"] is True and "zzzz" not in ranked[0]["matched"]


def test_entries_that_hold_none_of_the_words_are_left_out_and_the_filter_applies():
    assert [row["entry"]["lineageId"] for row in rank_by_words(ENTRIES, ["tomatoes"], lambda row: True)] == ["b"]
    assert rank_by_words(ENTRIES, ["tomatoes"], lambda row: row["lineageId"] != "b") == []
    assert rank_by_words(ENTRIES, [], lambda row: True) == []


def test_addresses_match_past_scheme_fragment_case_www_and_a_trailing_slash():
    assert coverage.same_address("https://www.Example.org/a/b/?x=1#top", "http://example.org/a/b?x=1")
    assert not coverage.same_address("https://example.org/a", "https://example.org/b")
    assert not coverage.same_address("", "")


def test_keyword_evidence_skips_the_lead_story_and_unlistable_stories():
    entries = [entry("lead", "Tucson police"), entry("old", "Tucson police", stage="spiked"), entry("fr", "Tucson police", language="fr"), entry("ok", "Tucson police")]
    found = coverage.keyword_evidence(entries, ["tucson", "police"], "en", {"lead"})
    assert list(found) == ["ok"] and found["ok"]["matchedCount"] == 2


def test_a_vector_inside_a_cluster_brings_its_stories_and_one_outside_brings_none():
    context = {"topics": [{"topicId": 1, "label": "Automation", "centre": [1.0, 0.0], "extent": 0.9, "stories": [{"storyLineageId": "s1"}, {"storyLineageId": "self"}]}]}
    found, placements = coverage.topic_evidence(context, {"r-in": [0.99, 0.01], "r-out": [0.0, 1.0]}, {"self"})
    assert list(found) == ["s1"] and found["s1"][0]["referenceLineageId"] == "r-in" and found["s1"][0]["via"] == "Reference r-in"
    assert [(p["referenceLineageId"], p["inside"]) for p in placements] == [("r-in", True), ("r-out", False)]


def test_reference_evidence_names_each_shared_reference_and_leaves_the_lead_out():
    links = {"r1": [{"storyLineageId": "s1", "role": "cited"}, {"storyLineageId": "lead", "role": "cited"}], "r2": [{"storyLineageId": "s1", "role": "consulted"}]}
    found = coverage.reference_evidence(links, {"r1": "One"}, "how", {"lead"})
    assert list(found) == ["s1"] and [item["referenceLineageId"] for item in found["s1"]] == ["r1", "r2"] and found["s1"][0]["referenceTitle"] == "One"


def test_ranking_prefers_more_kinds_of_evidence_then_shared_references_then_keyword_share():
    def row(lineage, *items, stars=None):
        return coverage.hit_row(lineage, {"lineageId": lineage, "title": lineage, "starRating": stars}, None, list(items))
    keyword = lambda share: {"source": "keyword", "share": share}   # noqa: E731
    shared, cluster = {"source": "references"}, {"source": "topics"}
    rows = [row("kw-high", keyword(0.9)), row("kw-low", keyword(0.1)), row("two", keyword(0.2), shared), row("three", keyword(0.1), shared, cluster)]
    assert [item["lineageId"] for item in sorted(rows, key=coverage.ranking_key)] == ["three", "two", "kw-high", "kw-low"]


def test_the_summary_never_reads_a_failed_source_as_no_coverage():
    ok, bad = coverage.checked(0), coverage.not_checked("boom")
    sources = {"keyword": ok, "references": ok, "topics": bad}
    line = coverage.summary_line(0, sources)
    assert "NOT CHECKED: topics" in line and "do not record no prior coverage" in line and "every source was checked" not in line
    assert "every source was checked" in coverage.summary_line(0, {"keyword": ok, "references": ok, "topics": ok})
    assert coverage.summary_line(1, sources).startswith("1 related Story found")


def test_a_hit_is_a_draft_until_its_head_is_published_and_covers_prefers_the_dek():
    draft = coverage.hit_row("d", {"title": "T", "stage": "reporting", "status": "draft", "dek": "The dek", "blurb": "The blurb"}, None, [])
    assert draft["published"] is False and draft["covers"] == "The dek"
    assert coverage.hit_row("p", {"title": "T", "status": "published"}, None, [])["published"] is True
    assert coverage.hit_row("x", None, {"title": "From a version", "published": True, "stars": 3}, [])["title"] == "From a version"


def test_a_free_text_lead_is_placed_like_a_reference_and_says_it_is_the_text():
    context = {"topics": [{"topicId": 1, "label": "Automation", "centre": [1.0, 0.0], "extent": 0.9, "stories": [{"storyLineageId": "s1"}]}]}
    found, placements = coverage.topic_evidence(context, {coverage.LEAD_TEXT: [0.99, 0.01]}, set())
    assert found["s1"][0]["via"] == "the lead's text" and "referenceLineageId" not in found["s1"][0]
    assert placements[0]["via"] == "the lead's text" and placements[0]["inside"] is True


def test_a_vector_of_another_dimension_is_refused_not_placed():
    import pytest

    context = {"topics": [{"topicId": 1, "label": "A", "centre": [1.0, 0.0, 0.0], "extent": 0.9, "stories": []}]}
    with pytest.raises(ValueError, match="2 dimensions and the clusters' centres have 3"):
        coverage.topic_evidence(context, {coverage.LEAD_TEXT: [1.0, 0.0]}, set())
