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


LINKED_BODY = ("College Board [said](https://records.example/notice \"notice\") the attackers used AI tools. It saw no access to test scores.\n\n"
               "The FBI [warned](https://records.example/flash) about the tool in November, and its [own page](https://records.example/notice) agreed. "
               "See also [our earlier piece](/articles/earlier/). ![A door](https://images.example/door.png)\n")
LINKED_SOURCES = {
    "https://records.example/notice": SourceReading("read", 200, "https://records.example/notice", "The activity involved sophisticated AI tools. We agree with the FBI warning."),
    "https://records.example/flash": SourceReading("read", 200, "https://records.example/flash", "The FBI is warning organizations about this framework this November."),
}


def test_an_inline_link_to_an_outside_address_cites_the_sentence_holding_it():
    passages = citation_check.cited_passages(LINKED_BODY)
    assert [(p.passage_id, p.text, p.citation_keys) for p in passages] == [
        ("p1", "College Board said the attackers used AI tools.", ("inline-link-1",)),
        ("p2", "The FBI warned about the tool in November, and its own page agreed.", ("inline-link-2", "inline-link-1")),
    ]


def test_each_outside_address_is_one_source_and_site_links_and_pictures_are_not_sources():
    work = citation_check.worklist(lineage="s2", version_id="s2-v5", version_number=5, body=LINKED_BODY, entries={})
    assert {key: (source["title"], source["address"]) for key, source in work["sources"].items()} == {
        "inline-link-1": ("said", "https://records.example/notice"),
        "inline-link-2": ("warned", "https://records.example/flash"),
    }


def linked_verify(answers):
    return citation_check.verify_citation_check(answers, version_id="s2-v5", version_number=5, body=LINKED_BODY, entries={},
                                                read_source=lambda address: LINKED_SOURCES.get(address, SourceReading("unreachable")), checked_by="agent", checked_at="now")


def test_inline_links_are_checked_like_front_matter_citations():
    answers = citation_check.worklist(lineage="s2", version_id="s2-v5", version_number=5, body=LINKED_BODY, entries={})
    unanswered = linked_verify(answers)
    assert not unanswered.passed
    assert any("the link to https://records.example/notice" in finding["message"] for finding in unanswered.findings)
    for source in answers["sources"].values():
        source.update(exists="confirmed", sourceKind="organization's own report", primary=True)
    answers["passages"][0]["support"]["inline-link-1"] = "The activity involved sophisticated AI tools"
    answers["passages"][1]["support"]["inline-link-2"] = "The FBI is warning organizations about this framework"
    answers["passages"][1]["support"]["inline-link-1"] = "We agree with the FBI warning"
    outcome = linked_verify(answers)
    assert outcome.passed, outcome.findings
    assert outcome.record["counts"] == {"sources": 2, "passages": 2, "primarySources": 2}
    assert "p1 <https://records.example/notice> \"The activity involved sophisticated AI tools\"" in citation_check.step_note(outcome.record)


def test_a_story_with_markers_and_inline_links_checks_both():
    body = "The order renames AI. [@order] The FBI [warned](https://records.example/flash) about it.\n"
    passages = citation_check.cited_passages(body)
    assert [(p.text, p.citation_keys) for p in passages] == [("The order renames AI.", ("order",)), ("The FBI warned about it.", ("inline-link-1",))]


TWEET_FRONT_MATTER = "tweets:\n  '77':\n    id: '77'\n    url: https://x.com/NASA/status/77\n    author: {name: NASA, handle: NASA}\n    text: The mission reached orbit this morning and every system is healthy.\n    createdAt: '2026-03-21T20:50:14.000Z'\n"
TWEET_BODY = "::tweet{url=\"https://x.com/NASA/status/77\"}\n\nThe agency said the mission reached orbit this morning. [@tweet-77]\n"


def tweet_answers(quote):
    entries = citation_check.citation_entries_of_metadata({"frontMatterYaml": TWEET_FRONT_MATTER})
    answers = citation_check.worklist(lineage="s3", version_id="s3-v1", version_number=1, body=TWEET_BODY, entries=entries)
    answers["sources"]["tweet-77"].update(exists="confirmed", sourceKind="organization's own post", primary=True)
    answers["passages"][0]["support"]["tweet-77"] = quote
    return entries, answers


def verify_tweet(quote):
    def never_asks_x(address):
        raise AssertionError(f"the check asked for {address}: an embedded post is read from its snapshot")
    entries, answers = tweet_answers(quote)
    return answers, citation_check.verify_citation_check(answers, version_id="s3-v1", version_number=1, body=TWEET_BODY, entries=entries,
                                                         read_source=never_asks_x, checked_by="agent", checked_at="now")


def test_an_embedded_post_is_a_cited_source_read_from_its_snapshot():
    answers, outcome = verify_tweet("the mission reached orbit this morning")
    assert answers["embeddedPosts"]["tweet-77"]["address"] == "https://x.com/NASA/status/77"
    assert answers["sources"]["tweet-77"]["address"] == "https://x.com/NASA/status/77"
    assert outcome.passed, outcome.findings


def test_a_quote_that_is_not_in_the_snapshot_fails_the_check():
    _answers, outcome = verify_tweet("the mission landed on the moon this morning")
    assert not outcome.passed
    assert any(finding["scope"].startswith("passage") or "quote" in finding["message"].lower() for finding in outcome.findings), outcome.findings
