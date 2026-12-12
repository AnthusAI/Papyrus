"""``papyrus topics fit --run RUN``: the hand-run fit of a recorded topic analysis (PPY-db5dfc), until the shared job stack exists (PPY-4e2423, milestone 4).

It reads the run and its saved sample from the site's storage bucket, reads each sampled Reference's summary vector and summary text from the vector index (nothing is embedded), drops
the documents that have no vector or no text and records how many and why, fits with Biblicus, stores the analysis as the run's output and records the label model's calls, tokens and
cost on the run. The staleness of a summary against its current Message is NOT checked here yet; the run says so (``staleChecked: false``).
An operator command: it needs AWS credentials on the site's account, the vector index and the bucket. Run it where Biblicus and BERTopic are installed (the knowledge-run image).
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from . import topic_analysis, topic_runs
from .topic_dry_run import vector_key

TEXT_FIELDS = ("referenceSummary", "summary", "text")


def vector_rows(read: Callable[[list[str]], Sequence[Mapping[str, Any]]], versions: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, list[float]], dict[str, int]]:
    """``(documents, vectors, dropped)`` for the sampled versions: a document per Reference with a vector and a summary text, its vector, and what was dropped and why."""
    by_key = {vector_key(str(version["lineageId"])): version for version in versions}
    keys = sorted(by_key)
    found: dict[str, Mapping[str, Any]] = {}
    for start in range(0, len(keys), 100):
        for item in read(keys[start:start + 100]):
            found[str(item["key"])] = item
    documents: list[dict[str, Any]] = []
    vectors: dict[str, list[float]] = {}
    dropped = {"no vector": 0, "no text": 0}
    for key in keys:
        version, item = by_key[key], found.get(key)
        if item is None or not (item.get("data") or {}).get("float32"):
            dropped["no vector"] += 1
            continue
        metadata = item.get("metadata") or {}
        text = next((str(metadata[field]) for field in TEXT_FIELDS if metadata.get(field)), "")
        if not text.strip():
            dropped["no text"] += 1
            continue
        identifier = str(version["lineageId"])
        documents.append({"id": identifier, "text": text, "lineageId": identifier, "versionNumber": version.get("versionNumber"), "sourcePublishedAt": version.get("sourcePublishedAt"),
                          "title": metadata.get("title"), "url": metadata.get("sourceUri") or metadata.get("url")})
        vectors[identifier] = [float(value) for value in item["data"]["float32"]]
    return documents, vectors, {reason: count for reason, count in dropped.items() if count}


RESPONSIBILITY = "topic_analysis"   # the agent the ledger counts the label calls under, so its cost history and per-run budget are its own


class PaidWorkWaits(Exception):
    """The site's paid work may not start (halted, at its budget, or the ledger cannot be read): no fit starts and the run stays pending."""


def fit_run(store: topic_runs.Store, run_id: str, *, read_vectors: Callable[[list[str]], Sequence[Mapping[str, Any]]], work_dir: Path | None = None,
            fit: Callable[..., Mapping[str, Any]] | None = None, before: Callable[[], str | None] | None = None,
            count: Callable[[str, int, float | None, int], Any] | None = None) -> dict[str, Any]:
    """Fit one recorded run and store its analysis; returns the finished run record. A run that is not ``pending`` (or ``failed``) is not fitted again.

    ``before`` asks the spend brake: a reason string means paid work may not start (raised as ``PaidWorkWaits`` with the run left ``pending``). ``count`` adds the run's label calls
    and cost to the site's spend ledger (``run_id, calls, cost_usd, unpriced_calls``), once, after the fit."""
    from .model_cost import estimate_cost

    run = topic_runs.read_run(store, run_id)
    if run is None:
        raise ValueError(f"Run {run_id} was not found.")
    if run["status"] in (topic_runs.FINISHED, topic_runs.RUNNING):
        raise ValueError(f"Run {run_id} is {run['status']}; a recorded request is fitted once.")
    sample = store.get(topic_runs.run_key(run_id, "sample.json"))
    if sample is None:
        raise ValueError(f"Run {run_id} has no saved sample.")
    if before is not None:
        reason = before()
        if reason:
            raise PaidWorkWaits(reason)
    store.put(topic_runs.run_key(run_id, "run.json"), {**run, "status": topic_runs.RUNNING})
    try:
        documents, vectors, dropped = vector_rows(read_vectors, sample["versions"])
        report = (fit or topic_analysis.fit_documents)(documents, vectors, sample=run["requestedSample"], work_dir=work_dir or Path(tempfile.mkdtemp(prefix="topics-fit-")))
        analysis = topic_analysis.build_analysis(
            report, documents, vectors, site=run["site"], scope=run["scope"], first=run["period"]["from"], last=run["period"]["to"], period=run["period"]["label"],
            requested_sample=run["requestedSample"], ready_in_scope=run["readyInScope"], seed=run["seed"], sample_digest=run["sampleDigest"], now=topic_runs_now())
        label = report.get("representation_model") or {}
        cost = estimate_cost([{"model": label.get("model"), "promptTokens": label.get("input_tokens") or 0, "completionTokens": label.get("output_tokens") or 0,
                               "cachedTokens": label.get("cached_input_tokens") or 0}]) if label.get("calls") else {"costUsd": 0.0}
        usage = {"labelModel": {key: label.get(key) for key in ("model", "calls", "input_tokens", "output_tokens", "cached_input_tokens", "tokens_known")}, "costUsd": cost["costUsd"],
                 "dropped": dropped, "staleChecked": False, "documentsFitted": len(documents)}
        finished = topic_runs.finish_run(store, run, analysis, usage=usage)
        if count is not None and label.get("calls"):
            count(run_id, int(label["calls"]), float(cost["costUsd"]), 0 if cost.get("complete", True) else int(label["calls"]))
        return finished
    except Exception as error:   # noqa: BLE001 - recorded on the run, then raised for the operator
        topic_runs.fail_run(store, run, f"{type(error).__name__}: {error}")
        raise


def spend_gate(bucket: str) -> tuple[Callable[[], str | None], Callable[[str, int, float | None, int], Any]]:
    """The site's weekly AI budget gate and ledger write, through the monitoring table and the site's agent policy (``monitor_stories_spend``), as the router's story drafting uses them.

    Needs: AWS credentials on the Papyrus account with read and write on the monitoring table (found through its SSM parameter), read on the site's policy document in its storage bucket
    (``tenants/*/site/agents/``) and the site's API. When any of them is missing the gate refuses (``spend_unreadable`` / ``policy_unreadable``) and no fit starts."""
    import boto3

    from .automations import monitoring_table_from_environment
    from .graphql_authoring import create_authoring_client
    from .monitor_stories_spend import MonitorStoriesSpend, RunSpend, site_policy_from_bucket
    from .tenancy import configured_tenant_id

    client, _ = create_authoring_client()
    table = monitoring_table_from_environment()
    spending = MonitorStoriesSpend(table, site_policy=site_policy_from_bucket(boto3.client("s3")))
    publication = {"publicationId": "topics", "tenantId": configured_tenant_id(), "siteBucket": bucket}
    held: dict[str, Any] = {}

    def before() -> str | None:
        stop, site = spending.stop_before_paid_work(publication, client, RESPONSIBILITY)
        held["site"] = site
        return None if stop is None else f"{stop.reason_code}: {stop.reason}"

    def count(run_id: str, calls: int, cost_usd: float | None, unpriced: int) -> Any:
        return spending.count(client, held["site"], RunSpend(run_id=run_id, responsibility=RESPONSIBILITY, cost_usd=cost_usd, calls=calls, unpriced_calls=unpriced))

    return before, count


def topic_runs_now():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)


def topics_fit(flags: list[str]) -> None:
    """``papyrus topics fit --run RUN``."""
    from .env import storage_bucket_from_amplify_outputs
    from .options import parse_options

    options = parse_options(flags, values={"run": "a run id from `papyrus topics model`"})
    run_id = str(options.get("run") or "").strip()
    if not run_id:
        raise ValueError("topics fit needs --run RUN (the id `papyrus topics model` returned).")
    import boto3

    from papyrus_knowledge_query import vector_index

    bucket = os.environ.get("PAPYRUS_SEARCH_DOCUMENT_BUCKET") or storage_bucket_from_amplify_outputs()
    if not bucket:
        raise ValueError("This site's storage bucket is not known here; sign in to the site with papyrus login or set PAPYRUS_SEARCH_DOCUMENT_BUCKET.")
    arn = (os.environ.get("PAPYRUS_S3_VECTOR_INDEX_ARN") or vector_index._vector_index_from_outputs() or "").strip()
    if not arn:
        raise ValueError("This site's vector index is not known here (PAPYRUS_S3_VECTOR_INDEX_ARN).")
    store = topic_runs.Store(boto3.client("s3"), bucket)
    before, count = spend_gate(bucket)
    try:
        finished = fit_run(store, run_id, read_vectors=lambda keys: vector_index._get_vectors(arn, keys), before=before, count=count)
    except PaidWorkWaits as waiting:
        print(f"topics\tfit\t{run_id}\tnot started\t{waiting}")
        raise SystemExit(1) from None
    print(f"topics\tfit\t{finished['runId']}\t{finished['status']}\t{finished['outcome']}")
    print(f"topics\tfit\tlabel model\t{json.dumps(finished['usage']['labelModel'])}\tcost USD {finished['usage']['costUsd']}")
