"""Reading a batch of Stories in a few requests (PPY-637778): ``ReadAhead`` and the row check that decides which Stories are read at all."""
from __future__ import annotations

from papyrus_content.announcements.fakes import StoryRecordsBackend
from papyrus_content.list_cadence import assembler
from papyrus_content.list_cadence.read_ahead import ReadAhead, in_batches


def backend(count=30):
    site = StoryRecordsBackend()
    for number in range(count):
        site.add_story(f"s{number}", stars=3)
    return site


def test_warming_asks_for_25_stories_to_a_request_and_the_readers_then_ask_nothing():
    site = backend(30)
    ahead = ReadAhead(site)
    ahead.warm([f"s{number}" for number in range(30)])
    assert sorted(size for _, _, size in site.batches) == [5, 5, 25, 25]   # the published copies and the versions, 25 to a request (the requests go out side by side)
    site.gets.clear(), site.reads.clear()
    assert ahead.get_record("PublishedItem", "published-s7")["lineageId"] == "s7"
    assert [row["id"] for row in ahead.list_by_index("itemsByLineageAndVersion", "s7")] == ["s7-v1"]
    assert site.gets == [] and site.reads == []


def test_a_story_that_was_not_warmed_and_a_read_with_options_go_to_the_client():
    site = backend(2)
    ahead = ReadAhead(site)
    ahead.warm(["s0"])
    site.gets.clear(), site.reads.clear()
    assert ahead.get_record("PublishedItem", "published-s1")["lineageId"] == "s1"
    assert [row["id"] for row in ahead.list_by_index("itemsByLineageAndVersion", "s1")] == ["s1-v1"]
    assert len(site.gets) == 1 and len(site.reads) == 1


def test_a_warmed_answer_is_a_copy_a_reader_cannot_change_for_the_next():
    site = backend(1)
    ahead = ReadAhead(site)
    ahead.warm(["s0"])
    ahead.get_record("PublishedItem", "published-s0")["title"] = "changed"
    assert ahead.get_record("PublishedItem", "published-s0")["title"] != "changed"


def test_batches_are_taken_from_the_source_only_when_the_one_before_is_used():
    taken = []

    def source():
        for number in range(60):
            taken.append(number)
            yield {"id": number}

    batches = in_batches(source(), 25)
    next(batches)
    assert len(taken) == 25


def rows(*specs):
    return [{"id": f"{name}-v1", "lineageId": name, "updatedAt": updated, "starRating": stars, "languageGroupId": group} for name, updated, stars, group in specs]


def test_a_row_is_read_in_full_only_when_it_can_be_in_an_issue():
    found = list(assembler.worth_reading(iter(rows(("a", "2026-12-12T10:00:00Z", 3, "a"), ("a--es", "2026-12-12T09:00:00Z", 3, "a"), ("b", "2026-12-12T08:00:00Z", 2, "b"), ("c", "2026-12-12T07:00:00Z", None, "c"),
                                                  ("d", "2026-12-12T06:00:00Z", 5, "d"), ("old", "2026-12-01T00:00:00Z", 5, "old"), ("later", "2026-12-12T05:00:00Z", 5, "later"))), "2026-12-10T00:00:00Z", None))
    assert [row["lineageId"] for row in found] == ["a", "d"]   # a translation and the Stories under the floor are passed over; the read ends at the row not updated since the last issue


def test_a_tenant_prefixed_language_group_is_still_recognised_as_the_primary_of_a_translation():
    found = list(assembler.worth_reading(iter(rows(("a--fr", "2026-12-12T10:00:00Z", 4, "mom#a"), ("a", "2026-12-12T09:00:00Z", 4, "mom#a"))), None, "mom"))
    assert [row["lineageId"] for row in found] == ["a"]


def test_a_warmed_partition_answers_a_read_by_sort_value_and_the_reference_reads_of_a_batch_are_25_to_a_request():
    from papyrus_content.graphql_authoring import INDEX_DEFINITIONS

    assert INDEX_DEFINITIONS["semanticRelationsByObjectState"]["sortKey"] == "predicate"
    rows_by_key = {f"item#s{number}#current": [{"id": f"r{number}a", "predicate": "announces"}, {"id": f"r{number}b", "predicate": "based_on"}] for number in range(30)}

    class Client:
        def __init__(self):
            self.asked, self.read = [], []

        def index_many(self, index, keys, **options):
            self.asked.append(len(keys))
            return {key: rows_by_key[key] for key in keys}

        def list_by_index(self, index, key, **options):
            self.read.append(key)
            return []

    client = Client()
    ahead = ReadAhead(client)
    ahead.warm_index("semanticRelationsByObjectState", list(rows_by_key))
    assert sorted(client.asked) == [5, 25]
    assert [row["id"] for row in ahead.list_by_index("semanticRelationsByObjectState", "item#s3#current", sort_eq="announces")] == ["r3a"]
    assert [row["id"] for row in ahead.list_by_index("semanticRelationsByObjectState", "item#s3#current")] == ["r3a", "r3b"]
    assert client.read == []
