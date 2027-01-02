from datetime import datetime, timezone
from pathlib import Path

from .topic_analysis import (NOT_ENOUGH, analysis_configuration, build_analysis, find_topic, fit_documents, list_topics, members_page, minimum_topic_size, parameters_digest,
                             representatives, trend_of)

NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)


def days(first, count):
    from datetime import date, timedelta
    start = date.fromisoformat(first)
    return [(start + timedelta(days=offset)).isoformat() for offset in range(count)]


def corpus(recent_burst=True):
    """90 days. Topic 0 is a steady trickle; topic 1 appears only in the last 5 days."""
    period = days("2026-09-14", 90)
    rows, report_topics, vectors = [], {0: [], 1: []}, {}
    for index, day in enumerate(period):
        for number in range(3):
            identifier = f"a-{index}-{number}"
            rows.append({"id": identifier, "lineageId": f"l-{identifier}", "versionNumber": 1, "sourcePublishedAt": day, "topicDate": day, "datedBy": "source", "title": identifier, "url": f"https://e.org/{identifier}"})
            report_topics[0].append(identifier); vectors[identifier] = [1.0, 0.1 * number]
        if recent_burst and index >= 85:
            for number in range(12):
                identifier = f"b-{index}-{number}"
                rows.append({"id": identifier, "lineageId": f"l-{identifier}", "versionNumber": 1, "sourcePublishedAt": day, "topicDate": day, "datedBy": "source", "title": identifier, "url": f"https://e.org/{identifier}"})
                report_topics[1].append(identifier); vectors[identifier] = [0.1 * number, 1.0]
    report = {"topics": [{"topic_id": key, "label": f"Topic {key}", "label_source": "llm", "keywords": [{"keyword": f"k{key}", "score": 1.0}], "document_count": len(ids), "document_ids": ids}
                         for key, ids in report_topics.items()],
              "representation_model": {"model": "gpt-6-luna", "calls": 3, "input_tokens": 300, "output_tokens": 20, "cached_input_tokens": 0, "tokens_known": True}}
    return rows, report, vectors


def build(rows, report, vectors):
    return build_analysis(report, rows, vectors, site="s", scope="the whole publication", first="2026-09-14", last="2026-12-12", period="quarter", requested_sample=2000,
                          ready_in_scope=len(rows), seed="seed", sample_digest="d", now=NOW)


def test_a_burst_in_the_last_days_is_rising_with_its_window_and_a_steady_topic_has_no_direction():
    rows, report, vectors = corpus()
    analysis = build(rows, report, vectors)
    assert analysis["outcome"] == "ok"
    steady, burst = find_topic(analysis, 0), find_topic(analysis, 1)
    assert steady["trend"]["direction"] == "none" and steady["trend"]["window"] is None
    assert burst["trend"]["direction"] == "rising" and burst["trend"]["window"]["windowDays"] <= 8 and burst["trend"]["window"]["correctedPValue"] <= 0.01


def test_every_count_says_it_describes_the_sample():
    rows, report, vectors = corpus()
    analysis = build(rows, report, vectors)
    assert analysis["counts"] == f"of the {len(rows)} sampled (fraction 1 of {len(rows)} ready in scope)"
    assert all(topic["counts"].endswith(analysis["counts"]) for topic in analysis["topics"])
    assert analysis["labelModel"]["calls"] == 3 and analysis["labelModel"]["promptVersion"]


def test_representatives_are_members_nearest_the_centre_and_deterministic():
    rows, report, vectors = corpus()
    analysis = build(rows, report, vectors)
    topic = find_topic(analysis, 0)
    members = {member["lineageId"] for member in topic["members"]}
    assert len(topic["representatives"]) == 3 and all(rep["lineageId"] in members for rep in topic["representatives"])
    assert topic["representatives"] == build(rows, report, vectors)["topics"][0 if topic["topicId"] == analysis["topics"][0]["topicId"] else 1]["representatives"]
    assert representatives(["x", "y"], {"x": [1, 0], "y": [1, 0]}) == ["x", "y"]   # a tie is broken by id


def test_a_fit_where_most_documents_are_outliers_ends_not_enough_to_cluster():
    rows, report, vectors = corpus(recent_burst=False)
    report["topics"] = [{"topic_id": -1, "label": "x", "keywords": [], "document_count": len(rows) - 5, "document_ids": []},
                        {"topic_id": 0, "label": "y", "keywords": [], "document_count": 5, "document_ids": [row["id"] for row in rows[:5]]}]
    analysis = build(rows, report, vectors)
    assert analysis["outcome"] == NOT_ENOUGH and analysis["topics"] == [] and "fell in no topic" in analysis["note"]


def test_a_short_period_has_no_window_and_says_why():
    result = trend_of(["2026-12-01"], {"2026-12-01": 5}, ["2026-12-01", "2026-12-02"], 3)
    assert result["direction"] == "none" and "too short" in result["reason"]


def test_listing_uncovered_topics_and_paging_members():
    rows, report, vectors = corpus()
    analysis = build(rows, report, vectors)
    assert [topic["topicId"] for topic in list_topics(analysis, covered={0: True, 1: False}, uncovered=True)["topics"]] == [1]
    assert len(list_topics(analysis)["topics"]) == 2
    page = members_page(find_topic(analysis, 0), limit=100)
    assert len(page["members"]) == 100 and page["nextToken"] == "100"
    assert members_page(find_topic(analysis, 0), limit=100, offset=100)["members"][0] != page["members"][0]


def test_the_minimum_topic_size_scales_with_the_sample_and_the_configuration_names_the_vectors_and_the_label_model():
    assert minimum_topic_size(1) == 5 and minimum_topic_size(500) == 5 and minimum_topic_size(2000) == 20 and minimum_topic_size(5000) == 50 and minimum_topic_size(2001) == 21
    configuration = analysis_configuration(sample=2000, vectors_path="v.json", dimension=1536)
    analysis = configuration["bertopic_analysis"]
    assert analysis["embeddings"] == {"path": "v.json", "dimension": 1536} and analysis["parameters"]["min_topic_size"] == 20
    assert analysis["representation_model"]["model"] == "gpt-6-luna" and analysis["umap_model"]["parameters"]["random_state"] == 42
    label = analysis["representation_model"]
    assert label["nr_docs"] == 8 and "[KEYWORDS]" in label["prompt_template"] and "[DOCUMENTS]" in label["prompt_template"] and "never one document's event" in label["prompt_template"]


def test_the_fit_hands_biblicus_the_stored_vectors_and_embeds_nothing(tmp_path: Path):
    seen = {}

    def fake(*, documents, config):
        seen["config"], seen["documents"] = config, documents
        return {"topics": []}

    fit_documents([{"id": "a", "text": "x"}], {"a": [0.1, 0.2]}, sample=500, work_dir=tmp_path, run=fake)
    assert (tmp_path / "vectors.json").read_text() == '{"a": [0.1, 0.2]}' and seen["config"]["bertopic_analysis"]["embeddings"]["dimension"] == 2


def test_the_same_request_is_the_same_run():
    one = parameters_digest(site="s", scope="x", first="a", last="b", sample=2000, seed="k", sample_digest="d")
    assert one == parameters_digest(site="s", scope="x", first="a", last="b", sample=2000, seed="k", sample_digest="d")
    assert one != parameters_digest(site="s", scope="x", first="a", last="b", sample=500, seed="k", sample_digest="d")


def test_the_analysis_says_how_many_references_were_placed_by_their_source_date_and_how_many_by_arrival():
    rows, report, vectors = corpus()
    undated = [index for index, row in enumerate(rows) if row["id"].startswith("a-") and index % 4 == 0]
    for index in undated:
        rows[index] = {**rows[index], "sourcePublishedAt": None, "datedBy": "arrival"}   # its topic date is the day it arrived
    analysis = build(rows, report, vectors)
    assert analysis["placedBy"] == {"source": len(rows) - len(undated), "arrival": len(undated)}
    assert f"{len(undated)} of the {len(rows)} sampled" in analysis["datePlacement"] and "arrival" in analysis["datePlacement"]
    member = next(member for topic in analysis["topics"] for member in topic["members"] if member["datedBy"] == "arrival")
    assert member["topicDate"] and member["sourcePublishedAt"] is None
