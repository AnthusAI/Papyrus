"""Cluster context for the pending pile: which clusters of our accepted References the pending References fall in, and what else is in each cluster (PPY-2a8d9a, plan PPY-2bb2a9).

Ryan 2026-12-12: a pending Reference in a cluster that holds one of our own published Stories, above all a well-rated one, is much more likely to be accepted, and the Cyclotron should be told.
This module only records the facts; no score is made here. The Cyclotron's decision model weighs them (``topic_context_text.py`` writes them as the item's context).

The cluster analysis (``topic_analysis``) is fitted on the site's accepted References, because the scope index holds only those. The pending References are not fitted again with them: that would
be a fit per ingestion, linear in the whole site, and would let pending References move the very clusters that are evidence. Each pending Reference is *placed* into the clusters the fit found:

* a cluster has a centre (the mean of its members' stored summary vectors) and an extent (the lower Tukey fence of its members' cosines to that centre, never below the least similar member's), both taken from its own members;
* a pending Reference is inside the nearest cluster whose extent it reaches, otherwise outside every cluster. No hand-set threshold.

The result is one JSON document per analysis run (``topics/context/<runId>.json`` in the site's storage bucket) and a pointer ``topics/context/latest/<scope>.json``. It is computed once and only extended:
a pending Reference already placed under the same run is not read or placed again; a Reference that had no vector yet is tried again next time; one no longer pending is dropped. Pending References are
read by the feed-state index and their vectors by key (100 to a request); nothing lists the Reference table or the vector index.
"""
from __future__ import annotations

import math
import statistics
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

from . import topic_runs
from .topic_dry_run import vector_key

CONTEXT_VERSION = 2
FEED_INDEX = "referencesByFeedStateAndArrival"
BATCH = 100


def context_key(run_id: str) -> str:
    return f"{topic_runs.PREFIX}context/{run_id}.json"


def latest_context_key(section_id: str | None) -> str:
    return f"{topic_runs.PREFIX}context/latest/{section_id or 'publication'}.json"


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    norm = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return sum(a * b for a, b in zip(left, right)) / norm if norm else 0.0


def extent_of(similarities: Sequence[float]) -> float:
    """How far a cluster reaches, from its own members' cosines to its centre: the lower Tukey fence (Q1 - 1.5 x IQR, the standard outlier rule), clipped to the least similar member.

    The least similar member alone (the earlier rule) let one outlier stretch the reach over nearly everything: on Machines on Machines 10,304 of 10,323 pending References fell inside some cluster
    (PPY-1550df). Members below the fence are outliers of their own cluster and do not set its reach. There is no tunable; a cluster with fewer than two members reaches its least similar member."""
    lowest = min(similarities)
    if len(similarities) < 2:
        return lowest
    first, _, third = statistics.quantiles(similarities, n=4, method="inclusive")
    return max(lowest, first - 1.5 * (third - first))


def centre_and_extent(vectors: Sequence[Sequence[float]]) -> tuple[list[float], float]:
    """A cluster's centre (mean of its member vectors) and extent (``extent_of`` its members' cosines to the centre)."""
    size = len(vectors[0])
    centre = [sum(vector[index] for vector in vectors) / len(vectors) for index in range(size)]
    return centre, extent_of([_cosine(vector, centre) for vector in vectors])


def place(vector: Sequence[float], topics: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Where one vector falls: ``{"topicId", "similarity", "inside"}``. ``topicId`` is the nearest cluster whose extent the vector reaches, or, when it reaches none, the nearest one with ``inside`` false."""
    scored = sorted(((_cosine(vector, topic["centre"]), topic) for topic in topics), key=lambda pair: (-pair[0], int(pair[1]["topicId"])))
    if not scored:
        return {"topicId": None, "similarity": None, "inside": False}
    inside = next(((similarity, topic) for similarity, topic in scored if similarity >= topic["extent"]), None)
    similarity, topic = inside or scored[0]
    return {"topicId": int(topic["topicId"]), "similarity": round(similarity, 4), "inside": inside is not None}


def _read_vectors(read: Callable[[list[str]], Sequence[Mapping[str, Any]]], lineage_ids: Sequence[str]) -> dict[str, list[float]]:
    keys = {vector_key(lineage): lineage for lineage in dict.fromkeys(lineage_ids)}
    ordered = sorted(keys)
    found: dict[str, list[float]] = {}
    for start in range(0, len(ordered), BATCH):
        for item in read(ordered[start:start + BATCH]):
            data = (item.get("data") or {}).get("float32")
            if data and str(item["key"]) in keys:
                found[keys[str(item["key"])]] = [float(value) for value in data]
    return found


def stored_vectors(read: Callable[[list[str]], Sequence[Mapping[str, Any]]], lineage_ids: Sequence[str]) -> dict[str, list[float]]:
    """``{reference lineage id: summary vector}`` for the References that have one stored (read by key, 100 to a request); the rest are absent."""
    return _read_vectors(read, lineage_ids)


def cluster_geometry(analysis: Mapping[str, Any], read: Callable[[list[str]], Sequence[Mapping[str, Any]]]) -> list[dict[str, Any]]:
    """Each topic with its centre and extent, from its members' stored summary vectors (read once; a member with no vector is left out of the geometry)."""
    members = [member["lineageId"] for topic in analysis["topics"] for member in topic["members"] if member.get("lineageId")]
    vectors = _read_vectors(read, members)
    out = []
    for topic in analysis["topics"]:
        held = [vectors[member["lineageId"]] for member in topic["members"] if member.get("lineageId") in vectors]
        if not held:
            continue
        centre, extent = centre_and_extent(held)
        out.append({"topicId": int(topic["topicId"]), "label": topic["label"], "centre": [round(value, 6) for value in centre], "extent": round(extent, 4), "accepted": int(topic["count"]), "measured": len(held)})
    return out


def pending_references(client: Any, corpus_id: str) -> list[Mapping[str, Any]]:
    """The pending References, by the feed-state index (partition ``<corpusId>#unrated``), newest arrival first. One partition read; the Reference table is not listed."""
    rows = client.list_by_index(FEED_INDEX, f"{corpus_id}#unrated")
    return sorted((row for row in rows if row.get("lineageId")), key=lambda row: (str(row.get("feedArrivalAt") or ""), str(row["lineageId"])), reverse=True)


def published_stories(joined: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The published Stories of one topic's join (``topic_stories.join_topics``) with their stars: best-rated first, unrated last, then by title."""
    rows = [{"storyLineageId": story["storyLineageId"], "title": story.get("title"), "stars": story.get("stars")} for story in joined["stories"] if story.get("published")]
    return sorted(rows, key=lambda row: (-(row["stars"] or 0), str(row["title"] or ""), str(row["storyLineageId"])))


def build_context(*, run: Mapping[str, Any], analysis: Mapping[str, Any], geometry: Sequence[Mapping[str, Any]], placed: Mapping[str, Mapping[str, Any]], stories: Mapping[int, Sequence[Mapping[str, Any]]],
                  now: datetime) -> dict[str, Any]:
    """The stored context. ``placed`` is ``{pending lineage id: {"versionNumber", "topicId", "similarity", "inside"}}``."""
    inside_by_topic: dict[int, int] = {}
    for entry in placed.values():
        if entry["inside"]:
            inside_by_topic[int(entry["topicId"])] = inside_by_topic.get(int(entry["topicId"]), 0) + 1
    topics = [{**geometry_row, "pending": inside_by_topic.get(int(geometry_row["topicId"]), 0), "stories": list(stories.get(int(geometry_row["topicId"]), ()))} for geometry_row in geometry]
    outside = sum(1 for entry in placed.values() if not entry["inside"])
    return {"version": CONTEXT_VERSION, "site": run["site"], "scope": run["scope"], "sectionId": run.get("sectionId"), "runId": run["runId"], "analysisCreatedAt": analysis["createdAt"],
            "createdAt": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "topics": topics, "pending": {lineage: dict(entry) for lineage, entry in sorted(placed.items())},
            "outsideEveryCluster": outside, "pendingPlaced": len(placed)}


def context_run(store: topic_runs.Store, run_id: str, *, client: Any, corpus_id: str, read_vectors: Callable[[list[str]], Sequence[Mapping[str, Any]]], now: datetime | None = None) -> dict[str, Any]:
    """Place the pending References into a finished run's clusters and store the context; returns the stored document.

    Returns a document with ``outcome`` ``no clusters`` when the analysis is not ``ok`` (a fit that said "not enough to cluster" has no clusters to place into)."""
    from . import topic_stories

    run = topic_runs.read_run(store, run_id)
    if run is None or run["status"] != topic_runs.FINISHED:
        raise ValueError(f"Run {run_id} is not a finished analysis; fit it first.")
    analysis = topic_runs.read_analysis(store, run_id)
    moment = now or datetime.now(timezone.utc)
    if analysis is None or analysis.get("outcome") != "ok" or not analysis["topics"]:
        return {"version": CONTEXT_VERSION, "runId": run_id, "outcome": "no clusters", "note": "The analysis found no clusters (not enough to cluster), so there is nothing to place pending References into."}
    previous = store.get(context_key(run_id))
    if previous and previous.get("version") == CONTEXT_VERSION and previous.get("topics"):
        geometry = [{key: topic[key] for key in ("topicId", "label", "centre", "extent", "accepted", "measured")} for topic in previous["topics"]]
        kept = previous["pending"]
    else:
        geometry, kept = cluster_geometry(analysis, read_vectors), {}
    pending = pending_references(client, corpus_id)
    current = {str(row["lineageId"]): row for row in pending}
    placed = {lineage: entry for lineage, entry in kept.items() if lineage in current and entry.get("versionNumber") == current[lineage].get("versionNumber")}
    fresh = [lineage for lineage in current if lineage not in placed]
    vectors = _read_vectors(read_vectors, fresh)
    for lineage in fresh:
        if lineage in vectors:
            placed[lineage] = {"versionNumber": current[lineage].get("versionNumber"), **place(vectors[lineage], geometry)}
    joined = topic_stories.join_topics(client, analysis["topics"])
    stories = {topic_id: published_stories(row) for topic_id, row in joined.items()}
    document = {**build_context(run=run, analysis=analysis, geometry=geometry, placed=placed, stories=stories, now=moment), "outcome": "ok",
                "pendingWithoutVector": len(fresh) - sum(1 for lineage in fresh if lineage in vectors), "pendingRead": len(fresh)}
    store.put(context_key(run_id), document)
    store.put(latest_context_key(run.get("sectionId")), {"runId": run_id})
    return document


def read_context(store: topic_runs.Store, section_id: str | None = None) -> dict[str, Any] | None:
    """The latest stored context for the publication (or one Section), or None."""
    pointer = store.get(latest_context_key(section_id))
    return store.get(context_key(pointer["runId"])) if pointer else None
