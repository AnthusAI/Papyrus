import json

import pytest

from papyrus_content.home_page.export import PUBLIC_REFERENCE_FIELDS, Standing
from papyrus_content.home_page.ratings import ReferenceRatingsUnavailable, ratings_of, with_ratings
from papyrus_content.home_page.runtime import ratings_reader_from_environment

WHERE = "_data/home-page/references.json"


def record(key: str, status: str = "accepted", **more) -> dict:
    return {"key": key, "status": status, "title": key, "shareable": None, "confidence": None, "rank": 1, **more}


def document(*records: dict) -> dict:
    return {"generatedAt": "2026-12-22T00:00:00.000Z", "corpus": "c", "fields": [], "references": list(records)}


def test_the_ratings_come_back_where_the_file_used_to_carry_them():
    held = document(record("a"), record("b", "recommended"), record("c"))
    with_ratings(held, {"a": 5, "b": 4, "c": None}, WHERE)
    assert [list(found) for found in held["references"]] == [["key", "status", "title", "shareable", "stars", "confidence", "rank"]] * 3, "just before confidence, as the file had it"
    assert [found["stars"] for found in held["references"]] == [5, None, None], "a pending Reference is never rated, whatever the state holds; an unrated one has None"


def test_the_records_are_what_the_file_held_when_it_carried_the_count():
    legacy = document({"key": "a", "status": "accepted", "shareable": True, "stars": 3, "confidence": None, "rank": 1})
    private = document({"key": "a", "status": "accepted", "shareable": True, "confidence": None, "rank": 1})
    with_ratings(private, {"a": 3}, WHERE)
    assert json.dumps(private) == json.dumps(legacy), "same keys, same order: the same digest of every page"


def test_a_site_whose_records_all_lack_a_rating_still_gets_the_field_so_its_order_is_the_one_it_always_had():
    held = document(record("p", "recommended"))
    with_ratings(held, None, WHERE)
    assert held["references"][0]["stars"] is None


def test_ratings_that_cannot_be_found_are_an_error_not_unrated_references():
    with pytest.raises(ReferenceRatingsUnavailable, match="no private ratings"):
        with_ratings(document(record("a")), None, WHERE)
    with pytest.raises(ReferenceRatingsUnavailable, match="do not match"):
        with_ratings(document(record("a"), record("b")), {"a": 4}, WHERE)


def test_the_ratings_of_a_state_are_what_an_accepted_reference_shows():
    entries = {"a": Standing("id-a", 3, None, None, None, rating=None), "b": Standing("id-b", 5, None, None, None, rating=5)}
    assert ratings_of(entries) == {"a": None, "b": 5}, "the default three stars a person-chosen Reference ranks by is not a rating it shows"


def test_a_reader_with_no_lock_table_or_no_state_says_so():
    with pytest.raises(ReferenceRatingsUnavailable, match="no projection lock table"):
        ratings_reader_from_environment({})()


def test_an_old_state_of_five_values_reads_and_cannot_match_its_header():
    from papyrus_content.home_page.state_store import entries_digest

    old = Standing.from_json(["id", 5, 0.5, "2026-01-01T00:00:00.000Z", None])
    assert old.rating is None and len(old.to_json()) == 6
    assert "stars" not in PUBLIC_REFERENCE_FIELDS
    assert entries_digest({"a": old}) != entries_digest({"a": Standing("id", 5, 0.5, "2026-01-01T00:00:00.000Z", None, 5)})


def test_a_file_that_still_carries_a_count_is_read_with_the_private_rating():
    held = document(record("a", stars=1))
    with_ratings(held, {"a": 4}, WHERE)
    assert held["references"][0]["stars"] == 4


def test_right_after_the_deploy_the_file_of_the_old_format_is_read_as_it_is_and_the_new_one_needs_the_private_state():
    from papyrus_content.projection.standard.home_page import HomePageSource

    def unavailable():
        raise ReferenceRatingsUnavailable("the state was written by another build")

    def source_of(held: dict) -> HomePageSource:
        source = HomePageSource(rated=True)
        source.attach_store(lambda _key: json.dumps(held).encode())
        source.attach_ratings(unavailable)
        return source

    before = {**document(record("a", stars=5)), "fields": ["key", "status", "stars"]}
    assert source_of(before).references()["references"][0]["stars"] == 5
    with pytest.raises(ReferenceRatingsUnavailable):
        source_of({**document(record("a")), "fields": ["key", "status"]}).references()
