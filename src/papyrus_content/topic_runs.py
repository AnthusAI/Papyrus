"""Where a topic analysis run lives: one small set of objects under ``topics/`` in the site's storage bucket (PPY-db5dfc).

A run is named by its request, so the same request is the same run and is not fitted twice:

* ``topics/runs/<runId>/run.json``: the parameters, the status (``pending``, ``running``, ``finished``, ``failed``, ``not_enough_to_cluster`` is an outcome of a finished run), who asked
  and when, the label usage and cost once finished, or the reason it failed.
* ``topics/runs/<runId>/sample.json``: the saved sample (``topic_sample.sample_document``): every sampled version id, so a replay needs nothing else.
* ``topics/runs/<runId>/analysis.json``: the analysis (``topic_analysis.build_analysis``), the run's named output.
* ``topics/latest/<paramsDigest>.json``: ``{"runId"}``, the latest finished run for exactly those parameters (scope, period, sample size and seed), so ``topics list`` with scope flags
  is one read.

Until the shared job stack exists (PPY-4e2423, milestone 4) the fit is run by hand (``papyrus topics fit RUN``); the contract (a run id at once, a status, a stored output) is the same
either way. Nothing here is a cluster proposal, a Section proposal, a Concept, a Story or a public file.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Mapping

PREFIX = "topics/"
PENDING, RUNNING, FINISHED, FAILED = "pending", "running", "finished", "failed"


def run_id_of(digest: str) -> str:
    return f"topics-{digest}"


def params_digest(*, site: str, scope: str, first: str, last: str, sample: int, seed: str) -> str:
    """The identity of a request without the saved sample: what ``topics list`` with scope flags looks the latest finished run up by."""
    return hashlib.sha256("|".join([site, scope, first, last, str(sample), seed]).encode("utf-8")).hexdigest()[:16]


def run_key(run_id: str, name: str) -> str:
    return f"{PREFIX}runs/{run_id}/{name}"


def latest_key(digest: str) -> str:
    return f"{PREFIX}latest/{digest}.json"


class Store:
    """JSON objects in the site's storage bucket (an S3 client and a bucket name)."""

    def __init__(self, s3: Any, bucket: str) -> None:
        self.s3, self.bucket = s3, bucket

    def get(self, key: str) -> dict[str, Any] | None:
        try:
            answer = self.s3.get_object(Bucket=self.bucket, Key=key)
        except Exception as error:   # noqa: BLE001
            if "NoSuchKey" in str(error) or "404" in str(error) or "NotFound" in str(error):
                return None
            raise
        return json.loads(answer["Body"].read())

    def put(self, key: str, value: Mapping[str, Any]) -> None:
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8"), ContentType="application/json")


def now_stamp(moment: datetime | None = None) -> str:
    return (moment or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def request_run(store: Store, *, site: str, scope: str, section_id: str | None, first: str, last: str, period: str, requested_sample: int, seed: str, sample: Mapping[str, Any],
                ready_in_scope: int, asked_by: str, moment: datetime | None = None) -> dict[str, Any]:
    """The run for this request: the stored one when it exists (a finished or a running one is never started again), else a new ``pending`` run with its saved sample.

    Returns ``{"run": run.json, "stored": bool}``. A ``failed`` run is replaced by a new request for the same thing (it left no analysis)."""
    sample_digest = hashlib.sha256(json.dumps(sample, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]
    digest = hashlib.sha256("|".join([params_digest(site=site, scope=scope, first=first, last=last, sample=requested_sample, seed=seed), sample_digest]).encode("utf-8")).hexdigest()[:16]
    run_id = run_id_of(digest)
    existing = store.get(run_key(run_id, "run.json"))
    if existing is not None and existing.get("status") != FAILED:
        return {"run": existing, "stored": True}
    run = {"runId": run_id, "status": PENDING, "site": site, "scope": scope, "sectionId": section_id, "period": {"label": period, "from": first, "to": last}, "requestedSample": requested_sample,
           "seed": seed, "sampleDigest": sample_digest, "paramsDigest": params_digest(site=site, scope=scope, first=first, last=last, sample=requested_sample, seed=seed),
           "sampled": len(sample["versions"]), "readyInScope": ready_in_scope, "askedBy": asked_by, "requestedAt": now_stamp(moment)}
    store.put(run_key(run_id, "sample.json"), sample)
    store.put(run_key(run_id, "run.json"), run)
    return {"run": run, "stored": False}


def finish_run(store: Store, run: Mapping[str, Any], analysis: Mapping[str, Any], *, usage: Mapping[str, Any], moment: datetime | None = None) -> dict[str, Any]:
    """Store the analysis as the run's output, mark the run finished with its usage and cost, and point ``topics/latest`` at it."""
    store.put(run_key(run["runId"], "analysis.json"), analysis)
    done = {**run, "status": FINISHED, "outcome": analysis["outcome"], "finishedAt": now_stamp(moment), "usage": dict(usage)}
    store.put(run_key(run["runId"], "run.json"), done)
    store.put(latest_key(run["paramsDigest"]), {"runId": run["runId"]})
    return done


def fail_run(store: Store, run: Mapping[str, Any], reason: str, *, moment: datetime | None = None) -> dict[str, Any]:
    failed = {**run, "status": FAILED, "failedAt": now_stamp(moment), "reason": reason[:1000]}
    store.put(run_key(run["runId"], "run.json"), failed)
    return failed


def read_run(store: Store, run_id: str) -> dict[str, Any] | None:
    return store.get(run_key(run_id, "run.json"))


def read_analysis(store: Store, run_id: str) -> dict[str, Any] | None:
    return store.get(run_key(run_id, "analysis.json"))


def latest_run_id(store: Store, digest: str) -> str | None:
    pointer = store.get(latest_key(digest))
    return pointer["runId"] if pointer else None
