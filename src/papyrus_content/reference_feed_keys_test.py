import json
from pathlib import Path

from .reference_feed_keys import (accept_probability, content_needed_key, feed_keys, medium_feed_key, medium_key_patch, moved_content_key, topic_date_basis, topic_scope_fields, topic_scope_key, topic_scope_patch, source_day,
                                  original_prediction_fields, public_feed_keys, public_key_patch, stale_feed_keys, stale_star_feed_key, star_feed_key)

PUBLIC_VECTORS = json.loads((Path(__file__).resolve().parents[2] / "scripts" / "fixtures" / "public-feed-key-vectors.json").read_text())
_VECTOR_FILE = json.loads((Path(__file__).resolve().parents[2] / "scripts" / "fixtures" / "reference-feed-key-vectors.json").read_text())
VECTORS = _VECTOR_FILE["feed"]


def test_the_keys_match_the_vectors_the_typescript_twin_is_tested_against():
    for vector in VECTORS:
        # never carries the star key: callers spread it on partial patches; the medium key is checked on its own below
        assert {key: value for key, value in feed_keys(vector["reference"]).items() if key not in ("mediumFeedKey", "contentNeededKey", "publicFeedKey", "publicOrderKey", "topicScopeKey", "topicDate")} == vector["keys"], vector["name"]
        if "contentNeededKey" in vector:
            assert content_needed_key(vector["reference"]) == vector["contentNeededKey"], vector["name"]
        if "mediumFeedKey" in vector:
            assert medium_feed_key(vector["reference"]) == vector["mediumFeedKey"], vector["name"]
        if "starFeedKey" in vector:
            reference = vector["reference"]
            assert star_feed_key(reference.get("corpusId"), reference.get("starRating")) == vector["starFeedKey"], vector["name"]


def test_star_keys_ignore_what_is_not_a_rating_and_the_stale_check_names_only_the_key():
    assert star_feed_key("c", None) is None and star_feed_key("c", 0) is None and star_feed_key("c", 6) is None and star_feed_key("c", True) is None
    assert star_feed_key("c", float("nan")) is None and star_feed_key("c", float("inf")) is None
    assert star_feed_key("", 3) is None and star_feed_key("c", "4") is None
    assert star_feed_key("c", 4.0) == "c#stars#4"
    assert stale_star_feed_key({"corpusId": "c", "starRating": 4, "starFeedKey": "c#stars#4"}) == {}
    assert stale_star_feed_key({"corpusId": "c", "starRating": 4}) == {"starFeedKey": "c#stars#4"}
    assert stale_star_feed_key({"corpusId": "c", "starFeedKey": "c#stars#2"}) == {"starFeedKey": None}
    assert stale_star_feed_key({"corpusId": "c"}) == {}


def test_accept_probability_is_the_include_confidence_or_one_minus_the_exclude_confidence():
    assert accept_probability("include", "include", 0.8) == 0.8
    assert abs(accept_probability("exclude", "include", 0.8) - 0.2) < 1e-12
    assert accept_probability("include", None, 0.7) == 0.7
    assert accept_probability("include", "include", None) == 0.6   # a label with no recorded confidence is a mild lean
    assert abs(accept_probability("exclude", "include", None) - 0.4) < 1e-12


def test_the_original_prediction_is_written_once():
    reference = {"id": "r-v1", "corpusId": "c", "curationStatus": "pending", "createdAt": "2026-10-28T12:00:00Z"}
    first = original_prediction_fields(reference, label="include", positive_label="include", confidence=0.9, decided_at="2026-10-28T12:01:00Z")
    assert first["predictedAcceptProbability"] == 0.9 and first["predictionSortKey"].startswith("0.900000#")
    assert original_prediction_fields({**reference, **first}, label="exclude", positive_label="include", confidence=0.99,
                                      decided_at="2026-10-29T00:00:00Z") == {}


def test_the_backfill_covers_the_site_corpus_named_corpora_or_every_corpus():
    import pytest
    from .reference_feed_backfill import corpus_ids_for

    class Client:
        def list_records(self, model):
            assert model == "KnowledgeCorpus"
            return [{"id": "knowledge-corpus-b"}, {"id": "knowledge-corpus-a"}, {"id": "knowledge-corpus-a"}, {}]

    assert corpus_ids_for(Client(), site="site", corpus_keys=None, all_corpora=False) == ["knowledge-corpus-site"]
    assert corpus_ids_for(Client(), site="site", corpus_keys="a, b,a", all_corpora=False) == ["knowledge-corpus-a", "knowledge-corpus-b"]
    assert corpus_ids_for(Client(), site="site", corpus_keys="a", all_corpora=True) == ["knowledge-corpus-a", "knowledge-corpus-b"]
    with pytest.raises(ValueError, match="needs"):
        corpus_ids_for(Client(), site=None, corpus_keys=None, all_corpora=False)


VIDEO = "https://youtu.be/dQw4w9WgXcQ"


def test_the_medium_key_follows_the_vote_and_lists_each_status_apart():
    base = {"id": "r", "corpusId": "c", "sourceUri": VIDEO, "versionState": "current"}
    assert medium_feed_key({**base, "curationStatus": "accepted"}) == "c#video#accepted"
    assert medium_feed_key({**base, "curationStatus": "pending"}) == "c#video#pending"
    assert medium_feed_key({**base, "curationStatus": "rejected"}) == "c#video#rejected"
    assert medium_feed_key({**base, "curationStatus": "archived"}) is None
    assert medium_feed_key({**base, "curationStatus": "accepted", "versionState": "superseded"}) is None
    assert medium_feed_key({**base, "curationStatus": "accepted", "sourceUri": "https://example.org/a"}) is None
    assert medium_feed_key({**base, "curationStatus": "accepted", "corpusId": None}) is None
    assert medium_feed_key({**base, "curationStatus": "accepted", "sourceUri": None, "medium": "video"}) == "c#video#accepted"


def test_feed_keys_carry_the_medium_key_only_when_there_is_one_to_set_or_clear():
    ordinary = feed_keys({"id": "r", "corpusId": "c", "curationStatus": "pending", "sourceUri": "https://example.org/a"})
    assert "mediumFeedKey" not in ordinary   # an explicit null on a new row's index key is not a missing attribute
    assert feed_keys({"id": "r", "corpusId": "c", "curationStatus": "pending", "sourceUri": VIDEO})["mediumFeedKey"] == "c#video#pending"
    assert feed_keys({"id": "r", "corpusId": "c", "curationStatus": "archived", "sourceUri": VIDEO, "mediumFeedKey": "c#video#pending"})["mediumFeedKey"] is None


def test_the_feed_key_backfill_leaves_the_medium_key_to_the_medium_backfill():
    assert "mediumFeedKey" not in stale_feed_keys({"id": "r", "corpusId": "c", "curationStatus": "pending", "sourceUri": VIDEO, "versionState": "current"})


def test_a_vote_patch_names_the_medium_key_only_for_a_reference_with_a_medium():
    video = {"id": "r", "corpusId": "c", "sourceUri": VIDEO, "curationStatus": "pending", "versionState": "current"}
    assert medium_key_patch(video, curationStatus="accepted") == {"mediumFeedKey": "c#video#accepted"}
    assert medium_key_patch(video, curationStatus="archived") == {"mediumFeedKey": None}
    assert medium_key_patch({**video, "sourceUri": "https://example.org/a"}, curationStatus="accepted") == {}
    assert medium_key_patch({**video, "sourceUri": "https://example.org/a", "mediumFeedKey": "c#video#pending"}, curationStatus="accepted") == {"mediumFeedKey": None}


def test_a_held_content_key_moves_with_a_vote_and_leaves_on_archive_without_reading_the_capture_state():
    held = {"corpusId": "c", "curationStatus": "pending", "medium": "video", "mediumFeedKey": "c#video#pending", "contentNeededKey": "c#video#needs_content#pending"}
    assert medium_key_patch(held, curationStatus="accepted") == {"mediumFeedKey": "c#video#accepted", "contentNeededKey": "c#video#needs_content#accepted"}
    assert medium_key_patch(held, curationStatus="archived") == {"mediumFeedKey": None, "contentNeededKey": None}
    assert medium_key_patch(held, versionState="superseded") == {"mediumFeedKey": None, "contentNeededKey": None}
    assert moved_content_key("c#video#needs_content#pending", {**held, "curationStatus": "rejected"}) == "c#video#needs_content#rejected"


def test_a_vote_on_a_video_that_holds_no_content_key_names_no_content_field():
    captured = {"corpusId": "c", "curationStatus": "pending", "medium": "video", "mediumFeedKey": "c#video#pending", "captureState": "full"}
    assert medium_key_patch(captured, curationStatus="accepted") == {"mediumFeedKey": "c#video#accepted"}


def test_the_stale_feed_key_check_leaves_the_content_key_to_the_backfill_and_the_capture_sync():
    video = {"id": "r", "corpusId": "c", "curationStatus": "accepted", "medium": "video", "versionState": "current", "createdAt": "2026-11-01T00:00:00Z"}
    assert "contentNeededKey" not in stale_feed_keys(video)
    assert feed_keys(video)["contentNeededKey"] == "c#video#needs_content#accepted"
    assert "contentNeededKey" not in feed_keys({**video, "medium": None, "sourceUri": "https://example.org/a"})


def test_the_public_keys_match_the_vectors_the_typescript_twin_is_tested_against():
    for vector in PUBLIC_VECTORS:
        assert public_feed_keys(vector["reference"]) == vector["publicKeys"], vector["name"]


def test_a_prediction_that_is_not_a_finite_number_is_never_a_number():
    base = {"id": "r", "corpusId": "c", "curationStatus": "pending", "createdAt": "2026-10-28T12:00:00Z"}
    for bad in (None, float("nan"), float("inf"), True, "0.9", "nan"):
        assert public_feed_keys({**base, "predictedAcceptProbability": bad}) == {"publicFeedKey": None, "publicOrderKey": None}, repr(bad)
    # accepted rows are public with or without a score; the unscored sort after every scored one
    scored = public_feed_keys({**base, "curationStatus": "accepted", "predictedAcceptProbability": 0.01})["publicOrderKey"]
    unscored = public_feed_keys({**base, "curationStatus": "accepted"})["publicOrderKey"]
    assert unscored.startswith("n#") and scored.startswith("p") and scored > unscored


def test_a_prediction_outside_zero_to_one_is_clamped_like_the_prediction_key():
    base = {"id": "r", "corpusId": "c", "curationStatus": "pending", "createdAt": "2026-10-28T12:00:00Z"}
    assert public_feed_keys({**base, "predictedAcceptProbability": 7})["publicOrderKey"].startswith("p1.000000#")
    assert public_feed_keys({**base, "predictedAcceptProbability": -3})["publicFeedKey"] is None


def test_a_pending_rows_keys_are_written_once_and_a_vote_keeps_its_place_in_the_order():
    pending = {"id": "r", "corpusId": "c", "curationStatus": "pending", "createdAt": "2026-10-28T12:00:00Z", "predictedAcceptProbability": 0.7}
    before = public_feed_keys(pending)
    accepted = public_feed_keys({**pending, "curationStatus": "accepted"})
    assert before["publicFeedKey"] == "c#recommended#2026-10-28" and accepted["publicFeedKey"] == "c#accepted"
    assert before["publicOrderKey"] == accepted["publicOrderKey"], "the sort key does not change with a vote; only the partition does"


def test_feed_keys_name_the_public_keys_only_when_the_row_can_be_public_or_holds_them():
    pending = {"id": "r", "corpusId": "c", "curationStatus": "pending", "createdAt": "2026-10-28T12:00:00Z"}
    assert "publicFeedKey" not in feed_keys(pending), "no explicit null on a row that has none: a null on an index key of a new row is not a missing attribute"
    assert feed_keys({**pending, "curationStatus": "accepted"})["publicFeedKey"] == "c#accepted"
    assert feed_keys({**pending, "predictedAcceptProbability": 0.9})["publicFeedKey"] == "c#recommended#2026-10-28"
    held = {**pending, "predictedAcceptProbability": 0.2, "publicFeedKey": "c#recommended#2026-10-28", "publicOrderKey": "stale"}
    assert feed_keys(held)["publicFeedKey"] is None and feed_keys(held)["publicOrderKey"] is None, "a held key is cleared when the row stops qualifying"


def test_the_original_prediction_brings_a_pending_row_into_the_public_index_only_at_half_or_more():
    reference = {"id": "r-v1", "corpusId": "c", "curationStatus": "pending", "createdAt": "2026-10-28T12:00:00Z"}
    high = original_prediction_fields(reference, label="include", positive_label="include", confidence=0.9, decided_at="2026-10-28T12:01:00Z")
    assert high["publicFeedKey"] == "c#recommended#2026-10-28" and high["publicOrderKey"] == "p0.900000#2026-10-28T12:00:00.000Z#r-v1"
    low = original_prediction_fields(reference, label="exclude", positive_label="include", confidence=0.9, decided_at="2026-10-28T12:01:00Z")
    assert "publicFeedKey" not in low and low["predictedAcceptProbability"] < 0.5


def test_the_public_key_patch_follows_the_vote_and_names_nothing_for_an_ordinary_row():
    pending = {"id": "r", "corpusId": "c", "curationStatus": "pending", "createdAt": "2026-10-28T12:00:00Z", "predictedAcceptProbability": 0.7,
               "publicFeedKey": "c#recommended#2026-10-28", "publicOrderKey": "p0.700000#2026-10-28T12:00:00.000Z#r"}
    assert public_key_patch(pending, curationStatus="accepted") == {"publicFeedKey": "c#accepted", "publicOrderKey": "p0.700000#2026-10-28T12:00:00.000Z#r"}
    assert public_key_patch(pending, curationStatus="rejected") == {"publicFeedKey": None, "publicOrderKey": None}
    assert public_key_patch(pending, curationStatus="archived") == {"publicFeedKey": None, "publicOrderKey": None}
    # an unkeyed pending row below the floor, voted accepted, enters the index with its own low score
    low = {"id": "s", "corpusId": "c", "curationStatus": "pending", "createdAt": "2026-10-28T12:00:00Z", "predictedAcceptProbability": 0.3}
    assert public_key_patch(low, curationStatus="accepted") == {"publicFeedKey": "c#accepted", "publicOrderKey": "p0.300000#2026-10-28T12:00:00.000Z#s"}
    # an ordinary row stays out of the index and the patch names no new field (it works on a backend that does not have the attributes yet)
    assert public_key_patch(low, curationStatus="rejected") == {}
    assert public_key_patch({"id": "t", "corpusId": "c", "curationStatus": "pending"}, curationStatus="accepted")["publicFeedKey"] == "c#accepted"


def test_the_feed_key_backfill_leaves_the_public_keys_to_their_own_backfill():
    reference = {"id": "r", "corpusId": "c", "curationStatus": "accepted", "createdAt": "2026-10-28T12:00:00Z"}
    assert "publicFeedKey" not in stale_feed_keys(reference)


def test_the_topic_scope_key_matches_the_vectors_the_typescript_twin_is_tested_against():
    for vector in _VECTOR_FILE["topicScope"]:
        assert topic_scope_key(vector["reference"]) == vector["topicScopeKey"], vector["name"]
        fields = topic_scope_fields(vector["reference"])
        assert fields == {"topicScopeKey": vector["topicScopeKey"], "topicDate": vector["topicDate"]}, vector["name"]
        if vector["topicScopeKey"]:
            assert topic_date_basis(vector["reference"]) == vector["topicDateBasis"], vector["name"]


def test_the_topic_scope_key_is_sparse_in_feed_keys():
    accepted = {"id": "r", "corpusId": "c", "curationStatus": "accepted", "sourcePublishedAt": "2026-03-14", "curationSectionId": "s"}
    assert feed_keys(accepted)["topicScopeKey"] == "c#s" and feed_keys(accepted)["topicDate"] == "2026-03-14"
    assert feed_keys({**accepted, "sourcePublishedAt": None, "createdAt": "2026-05-01T04:05:06Z"})["topicDate"] == "2026-05-01T04:05:06.000Z"   # no source date: placed by arrival
    assert "topicDate" not in feed_keys({**accepted, "curationStatus": "pending"})
    assert "topicScopeKey" not in feed_keys({**accepted, "curationStatus": "pending"})   # never an explicit null on a row that has none
    assert feed_keys({**accepted, "curationStatus": "archived", "topicScopeKey": "c#s"})["topicScopeKey"] is None   # cleared where held
    assert feed_keys({**accepted, "curationStatus": "archived", "topicDate": "2026-03-14"})["topicDate"] is None
    assert stale_feed_keys({**accepted, **{key: value for key, value in feed_keys(accepted).items()}}) == {}


def test_the_topic_scope_patch_moves_clears_and_names_nothing_for_an_ordinary_row():
    held = {"id": "r", "corpusId": "c", "curationStatus": "accepted", "sourcePublishedAt": "2026-03-14", "curationSectionId": "security", "topicScopeKey": "c#security", "topicDate": "2026-03-14"}
    assert topic_scope_patch(held, curationSectionId="policy") == {"topicScopeKey": "c#policy", "topicDate": "2026-03-14"}
    assert topic_scope_patch(held, curationSectionId=None) == {"topicScopeKey": "c#none", "topicDate": "2026-03-14"}
    assert topic_scope_patch(held, curationStatus="rejected") == {"topicScopeKey": None, "topicDate": None}
    assert topic_scope_patch(held, curationStatus="archived") == {"topicScopeKey": None, "topicDate": None}
    pending = {"id": "r", "corpusId": "c", "curationStatus": "pending", "sourcePublishedAt": "2026-03-14"}
    assert topic_scope_patch(pending, curationStatus="accepted") == {"topicScopeKey": "c#none", "topicDate": "2026-03-14"}
    assert topic_scope_patch(pending, curationStatus="rejected") == {}
    undated = {"id": "r", "corpusId": "c", "curationStatus": "pending", "feedArrivalAt": "2026-04-02T09:15:00.000Z"}
    assert topic_scope_patch(undated, curationStatus="accepted") == {"topicScopeKey": "c#none", "topicDate": "2026-04-02T09:15:00.000Z"}   # no source date: placed by arrival


def test_source_day_accepts_only_a_real_iso_day():
    assert source_day("2026-03-14") == "2026-03-14" and source_day("2026-03-14T01:02:03Z") == "2026-03-14" and source_day(" 2026-03-14 01:02 ") == "2026-03-14"
    assert source_day("2026-3-14") is None and source_day("2026-13-01") is None and source_day("2026-03-14x") is None and source_day(None) is None and source_day("") is None
