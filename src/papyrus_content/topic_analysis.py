"""One topic analysis: the Biblicus fit on stored vectors, the trend of each topic and the stored shape that ``topics list | show | members`` read (PPY-db5dfc).

The fit (``fit_documents``) hands Biblicus the sampled References' summaries and their stored summary vectors (Biblicus blbs-3723d1: nothing is embedded again) and asks for
labels from its representation model on ``gpt-6-luna`` (blbs-7e347d reports the calls and tokens for the spend ledger). Everything after the fit is computed here from the topic
assignments, with no model call: the members, the share, the representative References (the ones nearest the topic's centre, ties by id, so the choice is deterministic) and
the trend. The trend is ``scan_window`` (``knowledge_snapshot/trends.py``) over the topic's daily member counts inside the period, against all sampled References each day: every
trailing window length against the rest of the period, corrected for the windows tried (by ``scan_window``) and for the topics tried here. A topic with no significant window
has no direction. Every count is of the sample, and says so ("of the N sampled, fraction f of M ready in scope"). A fit where most documents fall in the outlier topic ends
"not enough to cluster" with its counts instead of a list of topics that is not one.

The analysis is one JSON document (the run's named output in S3). It creates no cluster proposal, Section proposal, Concept, Story or public file.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .knowledge_snapshot.topic_config import topic_modeling_configuration
from .knowledge_snapshot.trends import TrendConfig, scan_window
from .reference_feed_keys import source_day
from .topic_sample import placement_text
from .model_defaults import HOUSE_LLM_MODEL

ANALYSIS_VERSION = 1
LABEL_MODEL = HOUSE_LLM_MODEL
LABEL_PROMPT_VERSION = "topic-label-2"
#: Documents shown to the label model with the keywords: the label has to cover what they share, so several are shown and one event cannot dominate them (it was 4, and some labels named one document).
LABEL_DOCUMENTS = 8
LABEL_PROMPT = ("I have a topic that contains these documents, each a short summary of a news item:\n[DOCUMENTS]\n\nThe topic is described by these keywords: [KEYWORDS]\n\n"
                "Name the theme these documents share, as a short label of at most six words. Describe the subject area they have in common, never one document's event, product, person or detail; "
                "a document that is only about one thing does not set the label. Return only the label.")
OUTLIER_TOPIC = -1
MOST = 0.5   # a fit with more than this share of its documents in the outlier topic is "not enough to cluster"
REPRESENTATIVES = 3
NOT_ENOUGH = "not enough to cluster"
#: The baseline a window must leave, in weeks: one, so a month, a quarter and a year all have windows to try (the knowledge run's four weeks would leave a month none).
TREND = TrendConfig(minimum_baseline_weeks=1)


def minimum_topic_size(sample: int) -> int:
    """The smallest topic, scaled with the sample: one document in a hundred sampled, never under the knowledge run's 5 (5 at 500, 20 at 2,000, 50 at 5,000).

    Measured on Machines on Machines (PPY-db5dfc, 2026-12-12): one in 250 made 94 topics at 2,000 (the largest only 63 documents); one in 100 gave 31 topics (largest 185) with 17% of the
    documents in no topic at 2,000, and 29 topics with 28% in no topic at 5,000, each fit about 70 s and under 2.7 GB."""
    return max(5, math.ceil(sample / 100))


def analysis_configuration(*, sample: int, vectors_path: str, dimension: int, extra_stop_words: Sequence[str] = ()) -> dict[str, Any]:
    """The Biblicus configuration of a fit: the knowledge run's seeded UMAP and vectorizer, the minimum topic size scaled with the sample, the stored vectors and the label model."""
    configuration = topic_modeling_configuration(extra_stop_words)
    size = minimum_topic_size(sample)
    analysis = configuration["bertopic_analysis"]
    analysis["parameters"] = {"nr_topics": None, "min_topic_size": size, "calculate_probabilities": False}
    analysis["hdbscan_model"]["parameters"]["min_cluster_size"] = size
    analysis["hdbscan_model"]["parameters"]["min_samples"] = min(3, size)
    analysis["embeddings"] = {"path": vectors_path, "dimension": dimension}
    analysis["representation_model"] = {"provider": "openai", "model": LABEL_MODEL, "nr_docs": LABEL_DOCUMENTS, "delay_in_seconds": 0, "prompt_template": LABEL_PROMPT}
    configuration["text_source"] = {"min_text_characters": 1}
    return configuration


def fit_documents(documents: Sequence[Mapping[str, Any]], vectors: Mapping[str, Sequence[float]], *, sample: int, work_dir: Path,
                  run: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Run Biblicus on the sampled ``documents`` (each ``{"id", "text"}``) with their stored ``vectors``; returns Biblicus's report as a dict.

    Nothing is embedded: the vector file is written next to the run and named in the configuration, and a document with no vector is an error Biblicus names."""
    work_dir.mkdir(parents=True, exist_ok=True)
    vectors_path = work_dir / "vectors.json"
    vectors_path.write_text(json.dumps({str(key): list(value) for key, value in vectors.items()}), encoding="utf-8")
    dimension = len(next(iter(vectors.values()))) if vectors else 1
    if run is None:
        from biblicus.analysis.models import TopicModelingConfiguration
        from biblicus.analysis.topic_modeling import TopicModelingDocument, run_topic_modeling_for_documents

        configuration = TopicModelingConfiguration.model_validate(analysis_configuration(sample=sample, vectors_path=str(vectors_path), dimension=dimension))
        report = run_topic_modeling_for_documents(documents=[TopicModelingDocument(document_id=str(row["id"]), source_item_id=str(row["id"]), text=str(row["text"])) for row in documents], config=configuration)
        return report.model_dump(mode="json")
    return dict(run(documents=documents, config=analysis_configuration(sample=sample, vectors_path=str(vectors_path), dimension=dimension)))


def _days(first: str, last: str) -> list[str]:
    start, end = date.fromisoformat(first), date.fromisoformat(last)
    return [(start + timedelta(days=offset)).isoformat() for offset in range((end - start).days + 1)]


def _centre(vectors: Sequence[Sequence[float]]) -> list[float]:
    size = len(vectors[0])
    total = [0.0] * size
    for vector in vectors:
        for index, value in enumerate(vector):
            total[index] += value
    return [value / len(vectors) for value in total]


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    norm = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return sum(a * b for a, b in zip(left, right)) / norm if norm else 0.0


def representatives(member_ids: Sequence[str], vectors: Mapping[str, Sequence[float]], count: int = REPRESENTATIVES) -> list[str]:
    """The members nearest the topic's centre (cosine), nearest first, ties by id: the same members every time for the same fit."""
    ranked = sorted(member_ids, key=lambda identifier: (-_cosine(vectors[identifier], _centre([vectors[i] for i in member_ids])), identifier))
    return ranked[:count]


def trend_of(member_days: Sequence[str], volume_by_day: Mapping[str, int], days: Sequence[str], topics_tried: int) -> dict[str, Any]:
    """``{"direction", "window"}`` for one topic: ``rising`` with the window found and its corrected significance, or ``none``.

    ``scan_window`` corrects for the windows it tried; the p-value is then multiplied again by the number of topics tried and capped at one."""
    counts = defaultdict(int)
    for day in member_days:
        counts[day] += 1
    window = scan_window([counts.get(day, 0) for day in days], [float(volume_by_day.get(day, 0)) for day in days], TREND, bucket_days=1)
    if window is None:
        return {"direction": "none", "window": None, "reason": "the period is too short to find a window"}
    corrected = min(1.0, window["correctedPValue"] * max(1, topics_tried))
    rising = corrected <= TREND.significance and window["count"] > window["expected"]
    found = {"windowDays": window["windowDays"], "count": window["count"], "expected": window["expected"], "correctedPValue": float(f"{corrected:.3g}"), "tested": window["tested"], "topicsTried": topics_tried}
    return {"direction": "rising" if rising else "none", "window": found if rising else None}


def build_analysis(report: Mapping[str, Any], rows: Sequence[Mapping[str, Any]], vectors: Mapping[str, Sequence[float]], *, site: str, scope: str, first: str, last: str, period: str,
                   requested_sample: int, ready_in_scope: int, seed: str, sample_digest: str, now: datetime) -> dict[str, Any]:
    """The stored analysis. ``rows`` are the sampled References (``id`` = the document id the fit used, ``lineageId``, ``versionNumber``, ``sourcePublishedAt``, ``topicDate``, ``datedBy``, ``title``, ``url``). A Reference is placed by its topic date: the source publication date, else the date it arrived; the
    analysis says how many were placed by each (``placedBy``, ``datePlacement``)."""
    by_id = {str(row["id"]): row for row in rows}
    sampled = len(rows)
    fraction = sampled / ready_in_scope if ready_in_scope else 1.0
    days = _days(first, last)
    volume = defaultdict(int)
    for row in rows:
        volume[source_day(row.get("topicDate")) or ""] += 1
    topics_report = [topic for topic in report.get("topics", []) if int(topic["topic_id"]) != OUTLIER_TOPIC]
    outlier = next((int(topic["document_count"]) for topic in report.get("topics", []) if int(topic["topic_id"]) == OUTLIER_TOPIC), 0)
    placed = {basis: sum(1 for row in rows if row.get("datedBy") == basis) for basis in ("source", "arrival")}
    counts_text = f"of the {sampled} sampled (fraction {fraction:.4g} of {ready_in_scope} ready in scope)"
    label = report.get("representation_model") or {}
    usage = {key: label.get(key) for key in ("model", "calls", "input_tokens", "output_tokens", "cached_input_tokens", "tokens_known")}
    header = {"version": ANALYSIS_VERSION, "site": site, "scope": scope, "period": {"label": period, "from": first, "to": last}, "requestedSample": requested_sample, "seed": seed,
              "sampleDigest": sample_digest, "placedBy": placed, "datePlacement": placement_text(placed, sampled), "sampled": sampled, "readyInScope": ready_in_scope, "fraction": round(fraction, 6), "counts": counts_text, "createdAt": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "labelModel": {**usage, "promptVersion": LABEL_PROMPT_VERSION}, "outliers": outlier}
    if not topics_report or outlier > MOST * sampled:
        return {**header, "outcome": NOT_ENOUGH, "topics": [], "note": f"{outlier} of the {sampled} sampled documents fell in no topic, so the fit says nothing reliable; ask for a longer period or a larger scope."}
    tried = len(topics_report)
    topics = []
    for topic in sorted(topics_report, key=lambda item: (-int(item["document_count"]), int(item["topic_id"]))):
        member_ids = [str(identifier) for identifier in topic["document_ids"] if str(identifier) in by_id]
        member_days = [source_day(by_id[identifier].get("topicDate")) or "" for identifier in member_ids]
        chosen = representatives(member_ids, vectors)
        topics.append({
            "topicId": int(topic["topic_id"]), "label": topic["label"], "labelSource": topic.get("label_source"), "keywords": [keyword["keyword"] for keyword in topic.get("keywords", [])],
            "count": len(member_ids), "share": round(len(member_ids) / sampled, 6), "counts": f"{len(member_ids)} {counts_text}",
            "trend": trend_of(member_days, volume, days, tried),
            "representatives": [_reference(by_id[identifier]) for identifier in chosen],
            "members": [{"id": identifier, "lineageId": by_id[identifier].get("lineageId"), "versionNumber": by_id[identifier].get("versionNumber"), "sourcePublishedAt": by_id[identifier].get("sourcePublishedAt"),
                         "topicDate": by_id[identifier].get("topicDate"), "datedBy": by_id[identifier].get("datedBy")}
                        for identifier in sorted(member_ids)],
        })
    return {**header, "outcome": "ok", "topics": topics}


def _reference(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"lineageId": row.get("lineageId"), "title": row.get("title"), "url": row.get("url"), "sourcePublishedAt": row.get("sourcePublishedAt"), "topicDate": row.get("topicDate"), "datedBy": row.get("datedBy")}


def parameters_digest(*, site: str, scope: str, first: str, last: str, sample: int, seed: str, sample_digest: str) -> str:
    """The identity of a request: the same scope, period, sample size, seed and unchanged saved sample is the same run (no second fit)."""
    return hashlib.sha256("|".join([site, scope, first, last, str(sample), seed, sample_digest]).encode("utf-8")).hexdigest()[:16]


# --- reading a stored analysis: topics list | show | members -----------------------------------------------------------------------------------------------------

def topic_row(topic: Mapping[str, Any]) -> dict[str, Any]:
    return {key: topic[key] for key in ("topicId", "label", "keywords", "count", "share", "counts", "trend", "representatives")}


def list_topics(analysis: Mapping[str, Any], *, covered: Mapping[int, bool] | None = None, uncovered: bool = False) -> dict[str, Any]:
    topics = [topic for topic in analysis["topics"] if not uncovered or covered is None or not covered.get(int(topic["topicId"]), False)]
    return {"outcome": analysis["outcome"], "scope": analysis["scope"], "period": analysis["period"], "counts": analysis["counts"], "placedBy": analysis["placedBy"], "datePlacement": analysis["datePlacement"], "createdAt": analysis["createdAt"],
            "topics": [topic_row(topic) for topic in topics], **({"note": analysis["note"]} if analysis.get("note") else {})}


def find_topic(analysis: Mapping[str, Any], topic_id: int) -> Mapping[str, Any]:
    for topic in analysis["topics"]:
        if int(topic["topicId"]) == int(topic_id):
            return topic
    raise KeyError(topic_id)


def members_page(topic: Mapping[str, Any], *, limit: int = 50, offset: int = 0) -> dict[str, Any]:
    members = topic["members"][offset:offset + limit]
    more = offset + len(members) < len(topic["members"])
    return {"topicId": topic["topicId"], "label": topic["label"], "count": topic["count"], "members": members, "nextToken": str(offset + len(members)) if more else None}
