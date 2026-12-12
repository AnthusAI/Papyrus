import pytest

from .topic_scope import PAST_THE_DAY, partitions, range_of, read_scope

CORPUS = "knowledge-corpus-site"


class Index:
    def __init__(self, rows):
        self.rows, self.asked = rows, []

    def list_by_index(self, index, key, *, sort_condition=None, **_):
        self.asked.append((index, key, sort_condition))
        if index == "newsroomSectionsByEnabledStatus":
            return [{"id": "security"}] if key == "enabled" else [{"id": "retired"}]
        low, high = sort_condition["between"]
        return [row for row in self.rows if row["topicScopeKey"] == key and low <= row["sourcePublishedAt"] <= high]


def row(identifier, key, day):
    return {"id": identifier, "topicScopeKey": f"{CORPUS}#{key}", "sourcePublishedAt": day}


def test_a_range_includes_the_whole_last_day_and_refuses_what_is_not_a_day():
    assert range_of("2026-04-01", "2026-06-30") == ("2026-04-01", f"2026-06-30{PAST_THE_DAY}")
    assert "2026-06-30T23:59:59.999Z" <= range_of("2026-04-01", "2026-06-30")[1] and "2026-06-30 23:59" <= range_of("2026-04-01", "2026-06-30")[1]
    for bad in ("2026-4-1", "last week", "2026-02-30", ""):
        with pytest.raises(ValueError):
            range_of(bad, "2026-06-30")
    with pytest.raises(ValueError, match="starts after it ends"):
        range_of("2026-07-01", "2026-06-30")


def test_the_publication_is_every_section_and_none_and_a_section_is_one_partition():
    assert partitions(CORPUS, None, ["a", "b", "a"]) == [f"{CORPUS}#a", f"{CORPUS}#b", f"{CORPUS}#none"]
    assert partitions(CORPUS, ["a"]) == [f"{CORPUS}#a"]


def test_a_section_read_is_one_index_query_and_the_publication_one_for_each_section():
    index = Index([row("a", "security", "2026-05-01"), row("b", "none", "2026-05-02"), row("c", "retired", "2026-05-03"), row("d", "security", "2026-08-01")])
    assert [found["id"] for found in read_scope(index, site="site", section_id="security", from_day="2026-04-01", to_day="2026-06-30")] == ["a"]
    assert [asked[:2] for asked in index.asked] == [("referencesByTopicScopeAndSourceDate", f"{CORPUS}#security")]
    index.asked.clear()
    found = read_scope(index, site="site", from_day="2026-04-01", to_day="2026-06-30")
    assert [row_["id"] for row_ in found] == ["a", "b", "c"]   # oldest source date first
    assert {asked[1] for asked in index.asked if asked[0] == "referencesByTopicScopeAndSourceDate"} == {f"{CORPUS}#security", f"{CORPUS}#retired", f"{CORPUS}#none"}


def test_a_scope_needs_a_publication():
    with pytest.raises(ValueError):
        read_scope(Index([]), from_day="2026-01-01", to_day="2026-01-02")
