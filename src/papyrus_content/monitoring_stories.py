"""Daily monitor stories, run by the monitoring router (docs/monitoring-cloud.md#monitor-stories).

The router task ``{"task": "monitor-stories"}`` writes a short cited story draft for every accepted, monitored Reference of each publication
that has none yet: the library behind ``papyrus ideas generate-from-monitors`` (``ideas/monitor_stories.py``), run in process with
``limit=None``, so nothing but a real constraint stops it. A draft is a private Item at the ``idea`` stage; one soft review request per
publication and run asks the editors to look, and links the Idea column of the Stories board. Nothing is published, and a Reference is never drafted twice.

It is on for every publication. A publication's router entry turns it off with ``"monitorStories": {"enabled": false}``, and shapes it with the keys below (no numeric knob).

There is one standard, and no setting for it: an idea is filed only if it says more than a summary of its Reference (it rests on
something the newsroom already knows, and a model judge finds a claim in it that its sources do not make), and a Reference with nothing to add is skipped
before the model is asked. A Reference or pack whose draft was rejected is written again only when a new connection appears for it
(``ideas/retry_memory.py``; the router keeps the memory in its own table). A stored config that still has the retired ``minimumStandard`` key loads,
and the key is ignored (``RETIRED_POLICY_FIELDS``).

* ``singleItem`` (default true): draft a single idea for an accepted Reference that the signals single out.
* ``ideaRules`` (default: the standard rules): what an idea must show before it is filed, per site (``ideas/rules.py``).
* ``contextPacks`` (default ``{"enabled": true}``): ``enabled`` builds story leads from the newsroom's own activity (Messages, accepts) and drafts up to
  three theme ideas from each; ``signals`` lists the signals to use, from the closed set ``conversation``, ``acceptance``, ``hub``, ``cluster``,
  ``resurfaced``; omitted means every signal that has data. With ``contextPacks.enabled`` false the task is the single-item task as it was, ranked by the
  relevance Cyclotron.

Before either, the publication's vector index is brought up to date with what changed since the last pass (``monitoring_vectors.py``, docs/monitoring-cloud.md#vector-index-and-suggestions):
the order in a run is the index (the References and concepts changed since the last pass; a suggestion check is queued for each Reference summary vector stored), then packs and single items.
Three more keys: ``suggestions`` (``{"enabled": true}`` by default), ``vectorIndexArn`` and ``storageBucketName``, both read from the site's ``amplify_outputs.json``
into the monitor's router config (the ``CONFIG#router`` record) and never invented. Without ``vectorIndexArn`` the sync and the suggestions are skipped and the log line says why.

With story leads on, the publication is read once (``ideas/signal_inputs.py``) and the run walks ONE ordered queue of packs and scored single items
(``ideas/signal_queue.py``, ``ideas/item_signals.py``): a pack goes to ``ideas/pack_stories.py``, an item to the single-item path, and both share one cost
meter and the stops below. A pack whose anchor already has an idea is offered again only with new evidence (``packsSkippedNoNewEvidence``).

The real constraints, in the order they can stop a publication (``stoppedBy`` in its log line):

* ``time``: the Lambda's remaining time. Each publication gets an equal share of what is left for the publications after it, so a large
  backlog on one cannot starve the others; time one publication does not use passes to the next. The rest waits for the next run, which
  starts from the same ranking (best first) and skips what is already drafted.
* ``file_error``: the same filing error twice in a row (usually a missing grant or a scope mismatch). The run stops rather than pay for drafts that cannot be kept; a single failure is recorded (``fileErrors``) and the run goes on.

With a story queue (``STORY_QUEUE_URL``, set by the stack) the task is only the PLAN and never drafts (``plan_publication``, ``ideas/story_plan.py``): the vector pass, the
signals and the candidates are read once, each step of the ordered queue is stored and sent to the story queue, and a worker drafts one step per invocation, so no
time stop applies to the drafting and nothing a step did is read or paid for again. The stops above then belong to the in-process run (a router with no story queue:
the tests and a hand run), except ``file_error``, which a step applies to itself (a repeated filing error is retried by the queue and parked in its dead-letter queue).

Cost is not a stop. What the job spends is counted in the spend ledger like any other paid agent work (``monitor_stories_spend.py``, PPY-45c2ef): the router asks
the spend brake before a publication's plan starts and each step asks it again before it drafts, so at the site's budget the work waits for the next cycle; each run's
model calls and cost are added to the site's total once; and a run whose cost is unusual for its agent raises one flag and is never stopped. The functions below
return what they spent as ``spending`` (one entry per run) and the router counts it.

Never raises into the router: a publication that fails is logged as ``failed`` and the others go on.
"""
from __future__ import annotations

import time
import json
import os
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from .ideas import rules as idea_rules

# The drafting modules are imported inside the functions: this module is imported by every router invocation, and only the daily
# monitor-stories task needs them.

POLICY_KEYS = ("enabled", "store", "singleItem", "contextPacks", "suggestions", "ideaRules", "vectorIndexArn", "storageBucketName")
RETIRED_POLICY_FIELDS = ("minimumStandard",)   # there is one standard now (more than a summary); a stored copy of the old setting is ignored, whatever it says
VECTOR_INDEX_ARN = re.compile(r"arn:aws:s3vectors:[a-z0-9-]+:\d{12}:bucket/[A-Za-z0-9.-]+/index/[A-Za-z0-9.-]+")
BUCKET_NAME = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
PACK_KEYS = ("enabled", "signals")
PACK_SIGNALS = ("conversation", "acceptance", "hub", "cluster", "resurfaced")   # the closed set of pack signals; an item signal is the single-item path's own
STORES = ("items",)   # where a draft is filed: an Item at the idea stage. "proposals" (a story_draft Proposal) was removed; a router entry that still says it is read as "items".
READ_WORKERS = 8   # References of one publication read at a time: the API's throughput, not a limit on the work (a site with thousands of accepted
#                    References needs two queries each, and read one by one that alone would take most of the Lambda's time)
EMPTY_LINE = {"drafted": 0, "candidates": 0, "notAccepted": 0, "skipped": 0, "stoppedBy": None, "packs": 0, "ideasFromPacks": 0, "packsSkippedNoNewEvidence": 0, "packDetails": [],
              "indexed": 0, "conceptCardsWritten": 0, "suggestionsQueued": 0, "suggestionsSkippedReason": None}
REAL_EXPLORER = object()   # `explorer` default: follow the item's link and, failing that, search for it (tests pass None for the plain page reader)


def validate_monitor_stories(publication_id: str, raw: Any) -> dict[str, Any]:
    """The normalized ``monitorStories`` setting of a router publication. Absent means ON; ``{"enabled": false}`` turns it off.

    ``singleItem`` defaults to true. ``contextPacks`` defaults to ``{"enabled": true, "signals": None}``; ``signals`` is None (every signal that has
    data) or a non-empty list from ``PACK_SIGNALS``."""
    defaults = {"enabled": True, "store": "items", "singleItem": True, "contextPacks": {"enabled": True, "signals": None}, "suggestions": {"enabled": True}, "ideaRules": idea_rules.DEFAULT.as_setting(),
                "vectorIndexArn": None, "storageBucketName": None}
    if raw is None:
        return defaults
    if not isinstance(raw, dict):
        raise ValueError(f"router publication {publication_id} has an invalid monitorStories (an object is needed)")
    retired = sorted(key for key in RETIRED_POLICY_FIELDS if key in raw)
    if retired:   # an old config still loads, so deploy order does not matter (the same pattern as monitoring_router.RETIRED_ROUTER_FIELDS)
        print(json.dumps({"router": "ignored_retired_config", "publicationId": publication_id, "monitorStories": retired}))
    unknown = sorted(set(raw) - set(POLICY_KEYS) - set(RETIRED_POLICY_FIELDS))
    if unknown:
        raise ValueError(f"router publication {publication_id} monitorStories has unknown keys: {', '.join(unknown)}")
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ValueError(f"router publication {publication_id} monitorStories.enabled must be true or false")
    store = raw.get("store", "items")
    if store == "proposals":   # the removed store: the entry was written before ideas became Items
        store = "items"
    if store not in STORES:
        raise ValueError(f"router publication {publication_id} monitorStories.store must be {' or '.join(STORES)}")
    single_item = raw.get("singleItem", True)
    if not isinstance(single_item, bool):
        raise ValueError(f"router publication {publication_id} monitorStories.singleItem must be true or false")
    return {"enabled": enabled, "store": store, "singleItem": single_item,
            "contextPacks": validate_context_packs(publication_id, raw.get("contextPacks")),
            "suggestions": validate_suggestions(publication_id, raw.get("suggestions")),
            "ideaRules": idea_rules.validate_idea_rules(publication_id, raw.get("ideaRules")),
            "vectorIndexArn": validate_text_setting(publication_id, "vectorIndexArn", raw.get("vectorIndexArn"), VECTOR_INDEX_ARN),
            "storageBucketName": validate_text_setting(publication_id, "storageBucketName", raw.get("storageBucketName"), BUCKET_NAME)}


def validate_suggestions(publication_id: str, raw: Any) -> dict[str, Any]:
    if raw is None:
        return {"enabled": True}
    if not isinstance(raw, dict) or set(raw) - {"enabled"} or not isinstance(raw.get("enabled", True), bool):
        raise ValueError(f"router publication {publication_id} monitorStories.suggestions must be {{\"enabled\": true or false}}")
    return {"enabled": raw.get("enabled", True)}


def validate_text_setting(publication_id: str, name: str, raw: Any, pattern: re.Pattern) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or not pattern.fullmatch(raw):
        raise ValueError(f"router publication {publication_id} monitorStories.{name} is not valid")
    return raw


def validate_context_packs(publication_id: str, raw: Any) -> dict[str, Any]:
    if raw is None:
        return {"enabled": True, "signals": None}
    if not isinstance(raw, dict):
        raise ValueError(f"router publication {publication_id} monitorStories.contextPacks must be an object")
    unknown = sorted(set(raw) - set(PACK_KEYS))
    if unknown:
        raise ValueError(f"router publication {publication_id} monitorStories.contextPacks has unknown keys: {', '.join(unknown)}")
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ValueError(f"router publication {publication_id} monitorStories.contextPacks.enabled must be true or false")
    signals = raw.get("signals")
    if signals is not None:
        if not isinstance(signals, list) or not signals or any(signal not in PACK_SIGNALS for signal in signals) or len(set(signals)) != len(signals):
            raise ValueError(f"router publication {publication_id} monitorStories.contextPacks.signals must be a list of distinct signals from {', '.join(PACK_SIGNALS)}")
        signals = list(signals)
    return {"enabled": enabled, "signals": signals}


def lambda_openai_key(environment: dict[str, str] | None = None, *, ssm: Any = None) -> str | None:
    """The OpenAI key from the SSM SecureString ``ENRICHMENT_OPENAI_KEY_PARAMETER`` names (the key item enrichment already uses), or None when there is
    no parameter or it cannot be read. The model transport and the embeddings of the vector pass use it; it is held in memory only."""
    environment = os.environ if environment is None else environment
    parameter = (environment.get("ENRICHMENT_OPENAI_KEY_PARAMETER") or "").strip()
    if not parameter:
        return None
    try:
        if ssm is None:
            import boto3

            ssm = boto3.client("ssm")
        return str(ssm.get_parameter(Name=parameter, WithDecryption=True)["Parameter"]["Value"]).strip() or None
    except Exception:  # noqa: BLE001 - an unreadable key is "not configured": every publication logs the typed skip
        return None


def lambda_story_transport(environment: dict[str, str] | None = None, *, ssm: Any = None) -> Callable | None:
    """The model transport of the router Lambda, from ``lambda_openai_key``, or None when there is no key."""
    key = lambda_openai_key(environment, ssm=ssm)
    if not key:
        return None
    from .ideas import synthesis

    return synthesis.openai_transport(key)


def lambda_judgment_key(environment: dict[str, str] | None = None, *, ssm: Any = None) -> str | None:
    """The TypeSafe key for the judgment lane of the idea gate, from the SSM SecureString ``EDITORIAL_JUDGMENT_KEY_PARAMETER`` names (one shared key for
    every routed site), or None when there is no parameter or it cannot be read. None is not an error: the idea records that the judgment lane did not
    run and the rules lane still checks it. The key is placed only in the process environment Humanus reads, never logged or stored."""
    environment = os.environ if environment is None else environment
    parameter = (environment.get("EDITORIAL_JUDGMENT_KEY_PARAMETER") or "").strip()
    if not parameter:
        return None
    try:
        if ssm is None:
            import boto3

            ssm = boto3.client("ssm")
        return str(ssm.get_parameter(Name=parameter, WithDecryption=True)["Parameter"]["Value"]).strip() or None
    except Exception:  # noqa: BLE001 - an unreadable key means "judgment lane not run", recorded on each idea
        return None


FOLLOW_UP_NOTHING = {"finished": "the plan has finished", "replaced": "a newer plan replaced it", "gone": "the plan's rows have expired", "planned": "the plan was planned in full"}   # why a follow-up does nothing
VECTOR_LINE_KEYS = ("indexed", "conceptCardsWritten", "suggestionsQueued", "suggestionsSkippedReason")


def vector_summary(vectors: dict[str, Any]) -> dict[str, Any]:
    """The vector pass's part of a publication's log line: what it indexed, how many suggestion checks it queued, and how many rows the change feeds gave it
    (``changedReferences``, ``changedConcepts``, ``changeReads``), so a quiet site shows as zeros and a busy one as the work it did."""
    line = {key: vectors[key] for key in VECTOR_LINE_KEYS}
    for key in ("indexSkippedReason", "changedReferences", "changedConcepts", "changeReads", "bootstrapped", "suggestionsNotQueued", "suggestionsQueueError"):
        if vectors.get(key):
            line[key] = vectors[key]
    if vectors.get("timings"):
        line["vectorTimings"] = vectors["timings"]
    return line


def merge_vector_passes(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    """Two passes of one run: the work adds up, where it stopped is the second's."""
    merged = {**first, **second}
    for key in ("indexed", "conceptCardsWritten", "suggestionsQueued", "changedReferences", "changedConcepts", "changeReads", "costUsd", "embeddingRequests"):
        merged[key] = (first.get(key) or 0) + (second.get(key) or 0)
    merged["timings"] = {**(first.get("timings") or {}), **{f"{name}Again": seconds for name, seconds in (second.get("timings") or {}).items()}}
    return merged


class TimedVectorIndex:
    """A vector index provider that stops the story leads task when its time is out: a site with thousands of recent accepted References spends most of the build here."""

    def __init__(self, provider: Any, out_of_time: Callable[[], bool]) -> None:
        self.provider, self.out_of_time = provider, out_of_time

    def _in_time(self) -> Any:
        from .ideas.signal_inputs import SignalsCutShort

        if self.out_of_time():
            raise SignalsCutShort("the time ran out while the vector index was read")
        return self.provider

    def get_vector(self, key: str) -> Any:
        return self._in_time().get_vector(key)

    def query_by_vector(self, *arguments: Any) -> Any:
        return self._in_time().query_by_vector(*arguments)


def write_story_leads(client: Any, publication: dict[str, Any], *, now: datetime, out_of_time: Callable[[], bool], s3: Any = None) -> dict[str, Any]:
    """The router's ``story-leads`` task for one publication: finds the day's story leads and writes them to the site's storage bucket (``ideas/lead_file.py``), where
    ``papyrus ideas leads list`` reads them. Its own invocation with the whole time budget, because the plan gives its signals a share of its own time and stops there,
    which is right for a plan (it drafts from what it has) and useless for this file (it must hold what the whole publication shows). It calls no model and files nothing.

    Never raises: the line's ``status`` is ``complete`` (``leadsFile``: ``written`` or ``unchanged``), ``disabled`` (the publication turned its leads off) or ``failed``
    with the ``reason``. A build the time stopped is a failure, and nothing is written."""
    from .ideas import lead_file
    from .ideas.context import current_story_rows, load_context
    from .ideas.signal_queue import prepare_signal_run
    from .monitoring_vectors import vector_provider_for

    publication_id = publication["publicationId"]
    started, timings = time.monotonic(), {}
    line: dict[str, Any] = {"publicationId": publication_id, "timings": timings}
    try:
        policy = validate_monitor_stories(publication_id, publication.get("monitorStories"))
        if not (policy["enabled"] and policy["contextPacks"]["enabled"]):
            return {**line, "status": "disabled"}
        bucket = policy["storageBucketName"]
        if not bucket:
            raise ValueError("no storageBucketName in the publication's monitorStories")
        story_rows = current_story_rows(client)
        context = load_context(client, now=now, story_rows=story_rows)
        timings["contextSeconds"] = round(time.monotonic() - started, 1)
        signals = policy["contextPacks"]["signals"]
        clusters = bool(policy["vectorIndexArn"]) and (signals is None or "cluster" in signals)   # a site with no index has no cluster signal
        provider = vector_provider_for(policy) if clusters else None
        if clusters and provider is None:
            raise RuntimeError("the vector index of the publication's monitorStories cannot be opened")
        run = prepare_signal_run(client, site=publication["corpusKey"], context=context, now=now, signals=tuple(signals) if signals else None, single_items=False,
                                 vector_provider=TimedVectorIndex(provider, out_of_time) if clusters else None, out_of_time=out_of_time, whole=True, story_rows=story_rows)
        timings["totalSeconds"] = round(time.monotonic() - started, 1)
        if s3 is None:
            import boto3

            s3 = boto3.client("s3")
        entries = lead_file.lead_entries(run.packs, run.held_back, run.inputs.ideas)
        document = lead_file.document(entries, site=publication_id, plan_id=f"story-leads-run-{now.strftime('%Y%m%dT%H%M%SZ')}", produced_at=now)
        return {**line, "status": "complete", "leads": len(entries), "leadsFile": lead_file.publish(s3, bucket, document)}
    except Exception as error:  # noqa: BLE001 - the router shows it as a failed run and raises the flag
        timings["totalSeconds"] = round(time.monotonic() - started, 1)
        return {**line, "status": "failed", "reason": f"{type(error).__name__}: {str(error)[:300]}"}


def plan_publication(client: Any, publication: dict[str, Any], *, store: Any, monitor_id: str, sqs: Any, queue_url: str, now: datetime, out_of_time: Callable[[], bool],
                     explorer: Any = None, handled_references: Any = (), gate: Any = None, embedding_key: str | None = None,
                     read_watermark: Callable[[], str | None] = lambda: None, write_watermark: Callable[[str], None] = lambda value: None,
                     vector_out_of_time: Callable[[], bool] | None = None, signal_out_of_time: Callable[[], bool] | None = None,
                     on_summary_written: Callable[[list[dict[str, Any]]], None] | None = None, transport: Callable | None = None, fetch: Any = None,
                     retry_memory: Any = None, write_out_of_time: Callable[[], bool] | None = None, continue_plan: str | None = None,
                     start_leads: Callable[[], None] = lambda: None) -> dict[str, Any]:
    """The daily PLAN of one publication (``ideas/story_plan.py``): brings the vector index up to date with what changed, reads the publication once (the signals,
    the packs, the candidates), stores each step of the ordered queue with what its draft needs and sends it to the story queue. It drafts nothing, asks no model and
    files nothing; the log line says how many steps it queued. A plan from an earlier day that has not finished is left alone (status ``waiting``), and the vector
    pass still runs. ``transport``, ``fetch``, ``explorer`` and ``retry_memory`` are accepted so the router can call either kind of drafter alike; the steps use their own.
    ``start_leads`` is called once the vector pass is done, whatever the plan does next: it starts the story leads task (``write_story_leads``), which reads the index the pass
    just brought up to date.
    ``spending`` holds the plan's one paid run, its vector pass (``monitor_stories_index``); each step counts its own drafting.

    A plan one invocation cannot write in full CONTINUES (PPY-a8e87b, ``ideas/story_plan.py``): the line says ``continuePlan`` with its id when the time stopped it after it
    wrote steps, and the router's handler starts the function again with ``continue_plan``. That run does nothing for a plan that has finished, that a newer plan replaced
    or that expired, and otherwise reads the publication again, skips the steps the stored plan holds and writes the rest into it. The daily task continues an open plan
    the same way. No stage starts without time: the context, the signals and the link feed are not read, and no request of steps is written, once ``out_of_time`` is true."""
    from .ideas import monitor_stories, story_plan
    from .ideas.context import load_context
    from .ideas.gate import HumanusGate
    from .ideas.items import ItemStore
    from .ideas.signal_queue import prepare_signal_run
    from .ideas.store import legacy_story_drafts
    from .monitor_stories_spend import index_spend
    from .monitoring_vectors import run_vector_pass, signal_lineages, vector_provider_for

    policy = validate_monitor_stories(publication["publicationId"], publication.get("monitorStories"))
    publication_id = publication["publicationId"]
    resume = None
    if continue_plan is not None:
        outcome, resume = story_plan.follow_up_state(store, monitor_id, publication_id, continue_plan)
        if outcome != "resume":
            return {**EMPTY_LINE, "publicationId": publication_id, "status": "complete", "planId": continue_plan, "reason": FOLLOW_UP_NOTHING[outcome], "costUsd": 0.0, "spending": []}
        plan_id = continue_plan
    else:
        plan_id = monitor_stories.run_id_for(publication_id, now)

    def vector_pass(stop: Callable[[], bool]) -> dict[str, Any]:
        return run_vector_pass(client, publication, policy, now=now, out_of_time=stop, embedding_key=embedding_key,
                               read_watermark=read_watermark, write_watermark=write_watermark, on_summary_written=on_summary_written)

    drafting = policy["contextPacks"]["enabled"] or policy["singleItem"]
    started = time.monotonic()
    vectors = vector_pass((vector_out_of_time or out_of_time) if drafting else out_of_time)
    timings: dict[str, float] = {"vectorsSeconds": round(time.monotonic() - started, 1)}
    start_leads()
    suggestions_waiting = bool(vectors["suggestionsQueued"]) and bool(policy["suggestions"]["enabled"]) and not vectors.get("indexSkippedReason")
    base = {**EMPTY_LINE, **vector_summary(vectors), "publicationId": publication_id, "costUsd": vectors["costUsd"], "stoppedBy": vectors["stoppedBy"], "timings": timings,
            "spending": [index_spend(f"{plan_id if resume is None else monitor_stories.run_id_for(publication_id, now)}#index", vectors).as_dict()]}   # a follow-up's vector pass is its own paid run
    if not drafting:
        return {**base, "status": "stopped" if vectors["stoppedBy"] else "complete"}
    if resume is None:
        running = story_plan.open_plan(store, monitor_id, publication_id)
        if running and running["planning"]:   # an earlier plan still being planned, whose follow-up never came: this run is the follow-up
            plan_id = running["planId"]
            resume = story_plan.resume_state(store, monitor_id, publication_id, plan_id)
        elif running:
            return {**base, "status": "waiting", "reason": "the plan of an earlier run is still being drafted",
                    "plan": {key: value for key, value in running.items() if key != "planning"}}
    if out_of_time():   # the vector pass used the time: no stage of the plan starts without time for it
        return {**base, "status": "stopped", "stoppedBy": "time", "planId": plan_id, "planned": {"planId": plan_id, "steps": 0, "queued": 0, "stoppedBy": "time", "stage": "context"}}

    gate = gate if gate is not None else HumanusGate.for_client(client, judgment_key=lambda_judgment_key())
    mark = time.monotonic()
    context = load_context(client, now=now)
    signal_run = None
    if policy["contextPacks"]["enabled"]:
        if out_of_time():   # the context took the time: the signals are a long read and do not start
            return {**base, "status": "stopped", "stoppedBy": "time", "planId": plan_id, "planned": {"planId": plan_id, "steps": 0, "queued": 0, "stoppedBy": "time", "stage": "signals"},
                    "timings": {**timings, "contextSeconds": round(time.monotonic() - mark, 1)}}
        signals = policy["contextPacks"]["signals"]
        signal_run = prepare_signal_run(
            client, site=publication["corpusKey"], context=context, now=now, signals=tuple(signals) if signals else None, single_items=policy["singleItem"], gate=gate,
            vector_provider=vector_provider_for(policy), out_of_time=signal_out_of_time or out_of_time)
    timings["signalsSeconds"] = round(time.monotonic() - mark, 1)
    mark = time.monotonic()
    planner = story_plan.QueuePlanner(store, monitor_id, publication_id, plan_id, sqs=sqs, queue_url=queue_url, now=now.timestamp(), suggestions_waiting=suggestions_waiting,
                                     out_of_time=out_of_time, write_out_of_time=write_out_of_time, resume=resume)
    run = monitor_stories.draft_monitor_stories(
        client=client, site=publication_id, corpus_key=publication["corpusKey"], context=context, json_store=None,
        idea_store=ItemStore(client, legacy=lambda: legacy_story_drafts(client), gate=gate), review_client=client, transport=transport or (lambda *args, **kwargs: None), limit=None, dry_run=False, now=now,
        fetch=fetch or monitor_stories.fetch_source, explorer=None, out_of_time=out_of_time, maximum_cost_usd=None, read_workers=READ_WORKERS,
        automation_handled=handled_references, signal_run=signal_run, count_pending=False, run_id=plan_id, plan_sink=planner, rules=idea_rules.rules_of(policy["ideaRules"]),
        priority_lineages=signal_lineages(client) | {vote.lineage_id for vote in (signal_run.inputs.votes if signal_run else ())})
    timings["planningSeconds"] = round(time.monotonic() - mark, 1)
    timings.update(run.get("timings") or {})
    planned, inputs = run["planned"], run["inputs"]
    finished = None
    if not planned["steps"] or (resume is not None and planned.get("stoppedBy") != "time"):
        finished = story_plan.finish_if_complete(store, monitor_id, publication, plan_id, client=client, now=now)   # nothing to draft, or the follow-up that closed the plan: it is complete if its steps are, and its flag is settled now
    packs = run.get("packs") or []
    stopped_by = run["stoppedBy"] or vectors["stoppedBy"] or planned.get("stoppedBy")   # the plan's own stop: the time ran out while its steps were written (``unplanned`` says how many wait)
    return {
        **base, "status": "stopped" if stopped_by else "planned", "stoppedBy": stopped_by, "planned": planned,
        "candidates": inputs["candidates"], "notAccepted": inputs["notAccepted"], "notMonitored": inputs["notMonitored"], "handledByAutomation": inputs.get("handledByAutomation", 0),
        "packs": len(packs), "packsSkippedNoNewEvidence": run.get("packsSkippedNoNewEvidence", 0), "timings": timings, **({"curationFlag": finished.get("curationFlag")} if finished else {}),
        **({"continuePlan": plan_id} if planned.get("stoppedBy") == "time" and (planned["steps"] or (resume is None and planned.get("unplanned"))) else {}),   # steps were written, or the plan was stored for the first time with steps unplanned: the handler starts the follow-up; a follow-up that wrote nothing asks for none
    }


def run_publication(client: Any, publication: dict[str, Any], *, transport: Callable, now: datetime, out_of_time: Callable[[], bool],
                    fetch: Any = None, explorer: Any = REAL_EXPLORER, handled_references: Any = (), gate: Any = None, embedding_key: str | None = None,
                    read_watermark: Callable[[], str | None] = lambda: None, write_watermark: Callable[[str], None] = lambda value: None,
                    retry_memory: Any = None, vector_out_of_time: Callable[[], bool] | None = None, signal_out_of_time: Callable[[], bool] | None = None,
                    on_summary_written: Callable[[list[dict[str, Any]]], None] | None = None) -> dict[str, Any]:
    """Drafts one publication's undrafted accepted monitored References and returns its log record (the shape the router prints).
    ``fetch`` and ``explorer`` default to the real page reader and link explorer; tests pass fakes. ``handled_references`` are the ids of the References
    an Automation has a procedure run recorded or in progress for (the router reads them from its trigger rows); those are left to it. ``retry_memory`` (``ideas/retry_memory.py``)
    remembers the Reference and pack drafts that were rejected, and against which connections; the router keeps it in its own table.
    The vector pass (index sync, suggestions) comes first but may use only up to ``vector_out_of_time`` (the router gives it the first half of the publication's
    time), so a big backlog of vectors cannot starve the drafting; its progress is saved as it goes (``monitoring_vectors``). When drafting ends with time to
    spare and the pass was stopped by time, the pass continues for the time left. ``spending`` holds its two paid runs: the vector pass (``monitor_stories_index``)
    and the drafting (``monitor_stories``)."""
    from .ideas import monitor_stories
    from .ideas.context import load_context
    from .ideas.items import ItemStore
    from .ideas.gate import HumanusGate
    from .ideas.items import ItemStore
    from .ideas.signal_queue import prepare_signal_run
    from .ideas.store import legacy_story_drafts
    from .monitor_stories_spend import drafting_spend, index_spend
    from .monitoring_vectors import run_vector_pass, signal_lineages, vector_provider_for

    policy = validate_monitor_stories(publication["publicationId"], publication.get("monitorStories"))
    run_id = monitor_stories.run_id_for(publication["publicationId"], now)

    def vector_pass(stop: Callable[[], bool]) -> dict[str, Any]:
        return run_vector_pass(client, publication, policy, now=now, out_of_time=stop, embedding_key=embedding_key,
                               read_watermark=read_watermark, write_watermark=write_watermark, on_summary_written=on_summary_written)

    drafting = policy["contextPacks"]["enabled"] or policy["singleItem"]
    started = time.monotonic()
    timings: dict[str, float] = {}
    vectors = vector_pass((vector_out_of_time or out_of_time) if drafting else out_of_time)
    timings["vectorsSeconds"] = round(time.monotonic() - started, 1)
    # A Reference whose suggestion check is still on the queue has no suggestions yet: the editors' "nothing to connect to" is not yet true of it.
    suggestions_waiting = bool(vectors["suggestionsQueued"]) and bool(policy["suggestions"]["enabled"]) and not vectors.get("indexSkippedReason")
    if not drafting:
        return {**EMPTY_LINE, **vector_summary(vectors), "publicationId": publication["publicationId"], "status": "stopped" if vectors["stoppedBy"] else "complete",
                "costUsd": vectors["costUsd"], "stoppedBy": vectors["stoppedBy"], "spending": [index_spend(f"{run_id}#index", vectors).as_dict()]}

    # Each idea passes the same Humanus gate as `ideas generate-from-monitors --store items`, through this publication's own API.
    gate = gate if gate is not None else HumanusGate.for_client(client, judgment_key=lambda_judgment_key())
    mark = time.monotonic()
    context = load_context(client, now=now)
    signal_run = None
    if policy["contextPacks"]["enabled"]:
        signals = policy["contextPacks"]["signals"]
        signal_run = prepare_signal_run(
            client, site=publication["corpusKey"], context=context, now=now, signals=tuple(signals) if signals else None, single_items=policy["singleItem"], gate=gate,
            vector_provider=vector_provider_for(policy), out_of_time=signal_out_of_time or out_of_time)
    timings["signalsSeconds"] = round(time.monotonic() - mark, 1)
    mark = time.monotonic()

    run = monitor_stories.draft_monitor_stories(
        client=client, site=publication["publicationId"], corpus_key=publication["corpusKey"],
        context=context, json_store=None, idea_store=ItemStore(client, legacy=lambda: legacy_story_drafts(client), gate=gate), review_client=client,
        transport=transport, limit=None, dry_run=False, now=now, fetch=fetch or monitor_stories.fetch_source,
        explorer=monitor_stories.explore_item if explorer is REAL_EXPLORER else explorer, out_of_time=out_of_time,
        maximum_cost_usd=None, read_workers=READ_WORKERS, run_id=run_id, automation_handled=handled_references, signal_run=signal_run,
        retry_memory=retry_memory, suggestions_waiting=suggestions_waiting, count_pending=False, rules=idea_rules.rules_of(policy["ideaRules"]),
        priority_lineages=signal_lineages(client) | {vote.lineage_id for vote in (signal_run.inputs.votes if signal_run else ())})
    timings["draftingSeconds"] = round(time.monotonic() - mark, 1)
    timings.update(run.get("timings") or {})
    if vectors["stoppedBy"] == "time" and not run["stoppedBy"] and not out_of_time():
        # Drafting finished with time to spare: the vector pass picks up where it stopped (its progress was saved) for the time that is left.
        mark = time.monotonic()
        vectors = merge_vector_passes(vectors, vector_pass(out_of_time))
        timings["vectorsAfterSeconds"] = round(time.monotonic() - mark, 1)
    vector_line = vector_summary(vectors)
    inputs, usage = run["inputs"], run.get("usage") or {}
    packs = run.get("packs") or []
    return {
        "publicationId": publication["publicationId"], "status": "stopped" if (run["stoppedBy"] or vectors["stoppedBy"]) else "complete",
        "drafted": len(run["drafts"]), "candidates": inputs["candidates"], "notAccepted": inputs["notAccepted"],
        "skipped": len(run["skipped"]), "stoppedBy": run["stoppedBy"] or vectors["stoppedBy"], "notMonitored": inputs["notMonitored"],
        "attempted": run["attempted"], "failedTheCheck": len(run["invalid"]),
        "refusedByEditorialCheck": sum(1 for entry in run["invalid"] if entry.get("reason") == "editorial_check_failed"), "duplicates": len(run["duplicates"]),
        "handledByAutomation": inputs.get("handledByAutomation", 0), "costUsd": round((usage.get("costUsd") or 0) + vectors["costUsd"], 6) if (usage.get("costUsd") is not None or vectors["costUsd"]) else None, **vector_line,
        "nothingToAdd": run.get("nothingToAdd", 0), "alreadyRejected": run.get("alreadyRejected", 0), "retriedWithNewConnections": len(run.get("retriedWithNewConnections") or []), "connectionsUsed": run.get("connectionsUsed", {}), "curationFlag": (run.get("curationFlag") or {}).get("status"),
        "packs": len(packs), "ideasFromPacks": sum(1 for draft in run["drafts"] if draft.get("origin") == "context-pack"),
        "packsSkippedNoNewEvidence": run.get("packsSkippedNoNewEvidence", 0),
        "packDetails": [{"signal": pack["signal"], "anchor": pack["anchor"], "correctedPValue": pack["correctedPValue"], "ideas": pack["ideas"]} for pack in packs if pack["attempted"]],
        "timings": timings, "review": (run.get("review") or {}).get("status"),
        "spending": [index_spend(f"{run_id}#index", vectors).as_dict(), drafting_spend(f"{run_id}#drafting", run).as_dict()], **({"fileError": run["fileError"], "fileErrors": len(run.get("fileErrors") or []), **({"fileErrorReason": run["fileErrorReason"]} if run.get("fileErrorReason") else {})} if run.get("fileError") else {}),
    }
