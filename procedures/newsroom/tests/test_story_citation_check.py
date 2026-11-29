"""papyrus_content.story_citation_check: cited passages, the text digest, document text and the verification rules, on invented text only. No network."""
from papyrus_content import story_citation_check as citation_check
from papyrus_content.story_citation_check import SourceReading

ENTRIES = {"order": {"title": "Executive Order", "URL": "https://records.example/order"}, "paper": {"title": "Survey", "DOI": "10.1000/xyz"}}
BODY = "Intro without a source.\n\nThe order renames AI. It takes effect at once. [@order] Researchers disagree. [@order; @paper]\n\n::image{src=\"a.png\"}\n"
SOURCES = {
    "https://records.example/order": SourceReading("read", 200, "https://records.example/order", "Agencies shall use the term Super Intelligence. It is effective immediately."),
    "https://doi.org/10.1000/xyz": SourceReading("read", 200, "https://doi.org/10.1000/xyz", "Most researchers we surveyed disagree with renaming the field."),
}


def passing_answers():
    answers = citation_check.worklist(lineage="s1", version_id="s1-v3", version_number=3, body=BODY, entries=ENTRIES)
    for source in answers["sources"].values():
        source.update(exists="confirmed", sourceKind="government record", primary=True)
    answers["passages"][0]["support"]["order"] = "Agencies shall use the term Super Intelligence"
    answers["passages"][1]["support"]["order"] = "It is effective immediately"
    answers["passages"][1]["support"]["paper"] = "Most researchers we surveyed disagree"
    return answers


def verify(answers, sources=SOURCES, body=BODY):
    return citation_check.verify_citation_check(answers, version_id="s1-v3", version_number=3, body=body, entries=ENTRIES,
                                                read_source=lambda address: sources.get(address, SourceReading("unreachable")), checked_by="agent", checked_at="now")


def test_a_marker_supports_the_text_since_the_previous_marker_in_its_paragraph():
    passages = citation_check.cited_passages(BODY)
    assert [(p.passage_id, p.text, p.citation_keys) for p in passages] == [
        ("p1", "The order renames AI. It takes effect at once.", ("order",)),
        ("p2", "Researchers disagree.", ("order", "paper")),
    ]


def test_two_markers_in_a_row_join_the_same_passage():
    passages = citation_check.cited_passages("A claim. [@a] [@b]")
    assert [(p.text, p.citation_keys) for p in passages] == [("A claim.", ("a", "b"))]


def test_the_digest_ignores_white_space_and_pictures_but_not_words_or_citations():
    digest = citation_check.checked_text_digest(BODY, ENTRIES)
    assert citation_check.checked_text_digest(BODY.replace("::image{src=\"a.png\"}\n", "") + "\n\n", ENTRIES) == digest
    assert citation_check.checked_text_digest(BODY.replace("disagree", "agree"), ENTRIES) != digest
    assert citation_check.checked_text_digest(BODY, {**ENTRIES, "order": {"URL": "https://elsewhere.example"}}) != digest


def test_a_doi_without_a_url_is_read_through_doi_org():
    assert citation_check.source_address({"DOI": "10.1000/xyz"}) == "https://doi.org/10.1000/xyz"


def test_html_is_read_without_its_scripts_and_markup():
    text = citation_check.text_of_document_bytes(b"<html><head><script>var x=1</script></head><body><p>Shall <b>use</b> it.</p></body></html>", "text/html")
    assert "Shall use it." in text and "var x" not in text


def test_complete_answers_pass_and_make_a_record_with_every_quote():
    outcome = verify(passing_answers())
    assert outcome.passed, outcome.findings
    assert outcome.record["counts"] == {"sources": 2, "passages": 2, "primarySources": 2}
    assert outcome.record["passages"][1]["quotes"]["paper"] == "Most researchers we surveyed disagree"
    assert "p1 [@order] \"Agencies shall use the term Super Intelligence\"" in citation_check.step_note(outcome.record)


def test_each_failure_is_named():
    answers = passing_answers()
    answers["passages"][0]["support"]["order"] = "Agencies may use any term they like"
    answers["sources"]["paper"].update(primary=False, primarySearch=None)
    outcome = verify(answers, sources={**SOURCES, "https://doi.org/10.1000/xyz": SourceReading("missing", 404, None, detail="HTTP 404")})
    checks = {(finding["scope"], finding["check"]) for finding in outcome.findings}
    assert not outcome.passed and outcome.record is None
    assert {("passage p1", "supports"), ("source paper", "exists"), ("source paper", "primary")} <= checks


def test_answers_for_other_text_are_stale():
    outcome = verify(passing_answers(), body=BODY.replace("disagree", "agree"))
    assert [finding["check"] for finding in outcome.findings] == ["stale"]


def test_evidence_is_done_only_for_the_text_that_was_checked():
    record = verify(passing_answers()).record
    metadata = {citation_check.CITATION_CHECK_METADATA_KEY: record,
                "frontMatterYaml": "citations:\n  order: {title: Executive Order, URL: 'https://records.example/order'}\n  paper: {title: Survey, DOI: 10.1000/xyz}\n"}
    assert citation_check.citation_check_evidence(metadata, BODY)[0] == citation_check.DONE
    assert citation_check.citation_check_evidence(metadata, BODY + "\n\nA new claim. [@order]")[0] == citation_check.NOT_DONE
    assert citation_check.citation_check_evidence({}, BODY)[0] == citation_check.NOT_DONE


def test_a_chinese_quote_must_be_in_the_chinese_source():
    entries = {"plan": {"title": "新一代人工智能发展规划", "URL": "https://gov.example/plan"}}
    body = "China's 2017 plan aims to lead the world in AI by 2030. [@plan]"
    source = {"https://gov.example/plan": SourceReading("read", 200, None, "到2030年，人工智能理论、技术与应用总体达到世界领先水平。")}
    answers = citation_check.worklist(lineage="s1", version_id="s1-v1", version_number=1, body=body, entries=entries)
    answers["sources"]["plan"].update(exists="confirmed", sourceKind="government record", primary=True)

    def verify_with(quote):
        answers["passages"][0]["support"]["plan"] = quote
        return citation_check.verify_citation_check(answers, version_id="s1-v1", version_number=1, body=body, entries=entries,
                                                    read_source=source.get, checked_by="agent", checked_at="now")

    assert verify_with("人工智能理论、技术与应用总体达到世界领先水平").passed
    refused = verify_with("中国将在二〇二五年禁止所有人工智能研究")
    assert not refused.passed and refused.findings[0]["check"] == "supports"


def test_a_short_chinese_quote_counts_where_the_same_length_in_an_alphabet_would_not():
    assert citation_check._long_enough_to_show_support("世界领先水平到二〇三〇")
    assert not citation_check._long_enough_to_show_support("world lead")
