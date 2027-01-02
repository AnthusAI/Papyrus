"""Is the site's published work live? A scheduled check that alarms when it is not (PPY-2d24fe).

Every publish, and the item-pages pass that follows a change to what every page shows, is a job in the projection lock table
(``publish_jobs.py``): requested, then running, then done or failed. The check reads that ledger by key only, never a scan and never
AppSync: the site's build queue (one item), the item-pages pass (one item) and the job of each Story still queued (one item each). From
them it works out how long the oldest unfinished work has waited without progress, and writes it as one embedded metric
(``UnbuiltPublishMinutes``), which the site's ``PublishedPagesBehindAlarm`` watches.

"Without progress" is what keeps a long, healthy pass quiet: a pass done in parts (Machines on Machines takes more than an hour) counts from
the start of its latest part, not from the request. A queued build counts from its request; a failed one too, until a newer request replaces
it. A quiet site has no job waiting, so it reports zero and never alarms.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable

from .publish_jobs import DONE, QUEUED, RESUME_AFTER, RUNNING, PublishJobs

FRESHNESS_TASK = "freshness-check"
METRIC_NAMESPACE = "Papyrus/Projection"
UNBUILT_MINUTES_METRIC = "UnbuiltPublishMinutes"
UNBUILT_COUNT_METRIC = "UnbuiltPublishes"
STORY_MINUTES_METRIC = "UnbuiltStoryMinutes"   # the oldest waiting Story alone: the late-Story alarm watches this, not the background redraw
STORY_COUNT_METRIC = "UnbuiltStories"
PASS_MINUTES_METRIC = "ItemPagesPassMinutes"   # how long the redraw of every page has been unfinished, from its request: its own alarm, at hours not at an hour
ITEM_PAGES_JOB = "__item-pages__"   # the same key content-actions gives the item-pages pass


def waiting_since(job: dict) -> float | None:
    """When this job last moved (epoch seconds), or None when it is done. A running job, or a pass paused between parts, moved when its latest
    part started or paused; anything else (queued and never started, failed) has waited since it was requested."""
    state = job.get("state")
    if state == DONE:
        return None
    requested = float(job.get("requestedAt") or 0)
    if state == RUNNING or (state == QUEUED and job.get(RESUME_AFTER)):
        return max(requested, float(job.get("startedAt") or 0), float(job.get("updatedAt") or 0))
    return requested


def is_story_job(item_id: str) -> bool:
    """A Story's build, as against the item-pages pass, a deploy's render or a deferred task (every other key starts with two underscores)."""
    return not item_id.startswith("__")


def check(jobs: PublishJobs, *, clock: Callable[[], float] = time.time) -> dict:
    """The site's unfinished builds and how long the oldest has waited, read by key from the lock table."""
    now = clock()
    item_ids = sorted(jobs.queued_items() | {ITEM_PAGES_JOB})
    waiting: list[dict] = []
    pass_job = None
    for item_id in item_ids:
        job = jobs.status(item_id)
        if item_id == ITEM_PAGES_JOB:
            pass_job = job
        since = waiting_since(job) if job is not None else None
        if since is None:
            continue
        entry = {"itemId": item_id, "state": job.get("state"), "minutes": round(max(0.0, now - since) / 60.0, 1)}
        if is_story_job(item_id):
            entry["storyMinutes"] = round(max(0.0, now - float(job.get("requestedAt") or since)) / 60.0, 1)   # a Story's wait counts from the request, whatever its state
        waiting.append(entry)
    waiting.sort(key=lambda entry: entry["minutes"], reverse=True)
    stories = [entry["storyMinutes"] for entry in waiting if "storyMinutes" in entry]
    pass_minutes = 0.0 if pass_job is None or pass_job.get("state") == DONE else round(max(0.0, now - float(pass_job.get("requestedAt") or now)) / 60.0, 1)
    return {
        "itemPagesPassMinutes": pass_minutes,
        "unbuilt": len(waiting), "oldestMinutes": waiting[0]["minutes"] if waiting else 0.0, "waiting": waiting,
        "unbuiltStories": len(stories), "oldestStoryMinutes": max(stories) if stories else 0.0,
    }


def metric_line(result: dict, function_name: str | None = None) -> str:
    """One CloudWatch embedded-metric-format log line: it becomes the metric the freshness alarm watches. Item ids only, no text."""
    return json.dumps(
        {
            "_aws": {
                "Timestamp": int(time.time() * 1000),
                "CloudWatchMetrics": [
                    {
                        "Namespace": METRIC_NAMESPACE,
                        "Dimensions": [["FunctionName"]],
                        "Metrics": [
                            {"Name": UNBUILT_MINUTES_METRIC, "Unit": "None"}, {"Name": UNBUILT_COUNT_METRIC, "Unit": "Count"},
                            {"Name": STORY_MINUTES_METRIC, "Unit": "None"}, {"Name": STORY_COUNT_METRIC, "Unit": "Count"},
                            {"Name": PASS_MINUTES_METRIC, "Unit": "None"},
                        ],
                    }
                ],
            },
            "FunctionName": function_name or os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "unknown"),
            UNBUILT_MINUTES_METRIC: result["oldestMinutes"],
            UNBUILT_COUNT_METRIC: result["unbuilt"],
            STORY_MINUTES_METRIC: result["oldestStoryMinutes"],
            STORY_COUNT_METRIC: result["unbuiltStories"],
            PASS_MINUTES_METRIC: result["itemPagesPassMinutes"],
            "freshness": {"waiting": result["waiting"]},
        }
    )
