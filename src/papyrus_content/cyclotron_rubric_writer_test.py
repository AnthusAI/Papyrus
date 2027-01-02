import pytest

from papyrus_content.cyclotron_rubric_writer import (RubricNotWritten, checked_rubric, copied_from_sources, forbidden_words_in, request_payload, sources_bundle, sources_fingerprint,
                                                     write_with_model)

DOCTRINE = [{"kind": "mission", "body": ["Synthetic Purpose: cover lighthouse engineering for working keepers of coastal beacons."]},
            {"kind": "policy", "body": ["Never rely on a single anonymous account when describing a lamp failure.", "Prefer primary maintenance logs."]}]
SECTIONS = [{"id": "a", "title": "Lamps", "editorialMission": "Explains lamp mechanisms.", "editorialPolicy": "Reject marketing copy and paid promotion.", "killCriteria": "Pure product promotion"},
            {"id": "b", "title": "Empty", "editorialMission": "", "editorialPolicy": ""}]
BUNDLE = sources_bundle(DOCTRINE, SECTIONS)
FRESH_RUBRIC = "Relevant: items about how beacon lamps and lenses work or fail, backed by maintenance records.\nNot relevant: advertising and single-source rumours."


def model_answer(text, *, cost_tokens=(900, 120)):
    return {"status": "completed", "output_text": text, "usage": {"input_tokens": cost_tokens[0], "output_tokens": cost_tokens[1]}}


def test_the_bundle_holds_the_sites_texts_by_role_and_only_categories_with_both_texts():
    assert BUNDLE["purpose"] and BUNDLE["rules"] == DOCTRINE[1]["body"] and [c["name"] for c in BUNDLE["categories"]] == ["Lamps"]
    assert sources_bundle([], SECTIONS) == {}


def test_the_fingerprint_changes_only_when_the_source_texts_change():
    assert sources_fingerprint(BUNDLE) == sources_fingerprint(sources_bundle(DOCTRINE, SECTIONS))
    assert sources_fingerprint(BUNDLE) != sources_fingerprint(sources_bundle(DOCTRINE + [{"kind": "policy", "body": ["One more rule."]}], SECTIONS))


def test_the_request_asks_for_plain_criteria_in_the_models_own_words_and_stores_nothing_at_the_model():
    payload = request_payload(BUNDLE)
    assert payload["store"] is False and "never copy a sentence" in payload["instructions"].lower() and "Synthetic Purpose" in payload["input"]


def test_a_fresh_rubric_passes_and_is_returned_with_its_cost():
    seen = []
    rubric, usage = write_with_model(BUNDLE, lambda url, headers, payload: seen.append(payload) or model_answer(FRESH_RUBRIC))
    assert rubric == FRESH_RUBRIC and usage["calls"] == 1 and usage["costUsd"] > 0 and len(seen) == 1


def test_a_rubric_that_repeats_a_run_of_eight_words_is_refused():
    copied = "Relevant: Never rely on a single anonymous account when describing lamps."
    assert copied_from_sources(copied, BUNDLE)
    with pytest.raises(RubricNotWritten, match="repeats wording"):
        checked_rubric(copied, BUNDLE)


def test_a_whole_short_source_sentence_is_refused_even_under_eight_words():
    assert copied_from_sources("Not relevant: reject marketing copy and paid promotion.", BUNDLE) == ["reject marketing copy and paid promotion"]
    with pytest.raises(RubricNotWritten):
        checked_rubric("Not relevant: reject marketing copy and paid promotion.", BUNDLE)


def test_newsroom_words_are_refused():
    assert forbidden_words_in("Follows the publication policy and the editors") == ["editors", "policy", "publication"]
    with pytest.raises(RubricNotWritten, match="newsroom words"):
        checked_rubric("Relevant: matches the mission of the site.", BUNDLE)


def test_an_empty_or_incomplete_answer_and_oversized_sources_are_refused_without_a_rubric():
    with pytest.raises(RubricNotWritten, match="no rubric"):
        write_with_model(BUNDLE, lambda *a: model_answer("   "))
    with pytest.raises(RubricNotWritten, match="no complete answer"):
        write_with_model(BUNDLE, lambda *a: {"status": "incomplete"})
    huge = sources_bundle([{"kind": "mission", "body": ["x " * 40_000]}], [])
    with pytest.raises(RubricNotWritten, match="longer than"):
        write_with_model(huge, lambda *a: model_answer(FRESH_RUBRIC))


def test_a_refused_first_answer_is_retried_once_with_what_was_wrong_and_a_second_refusal_stops_with_both_calls_counted():
    sent = []

    def transport(url, headers, payload):
        sent.append(payload)
        return model_answer("Relevant: Never rely on a single anonymous account when describing lamps.")
    with pytest.raises(RubricNotWritten) as stopped:
        write_with_model(BUNDLE, transport)
    assert len(sent) == 2 and "yourLastAnswerWasRefused" in sent[1]["input"] and stopped.value.refused and stopped.value.usage["calls"] == 2
    answers = iter(["Relevant: Never rely on a single anonymous account when describing lamps.", FRESH_RUBRIC])
    rubric, usage = write_with_model(BUNDLE, lambda *a: model_answer(next(answers)))
    assert rubric == FRESH_RUBRIC and usage["calls"] == 2
