"""Cloud monitor router (PPY-3212f1 step 4): collected discoveries -> Cyclotron -> References queues.

Reads discoveries the collector left at `routing: collected`, asks the shared Cyclotron
for one decision per item (one `decide` per publication binding; the bindings share one
native decision), and delivers items a publication's relevance output labels `include`
into THAT publication's newsroom References queue as `pending`, through the existing
`ReferenceIntake` over IAM-signed AppSync. A feedback pass reports editors' later
accept/reject decisions back to Cyclotron, always, for Cyclotron-decided monitors in live mode.

Everything (mode, endpoints, publications, account, run, binding revision) is data in the
`CONFIG#router` table item (docs/monitoring-cloud.md); nothing here hard-codes it.
`dry-run` mode never calls Cyclotron and never writes to a publication.

A monitor whose router config says `decisions: direct` makes no relevance call at all: every
collected item goes to every configured publication, recorded as the monitor's own rule.
That suits sources a section covers exhaustively (every TTAB decision for a rulings tracker).
A direct monitor may add a `rule` (the same shape as a Hugging Face monitor's acceptance rule: `pipelineTags`,
`authors`, `minLikes`, `minDownloads`, and the `excludeTags`, `excludeBaseRelations`, `excludeIdPatterns`
exclusions): an item that fails it is finished as `routed` with the reason and
delivered nowhere, so a deterministic rule can stand in until Cyclotron criteria exist.

A publication may also list `procedureTriggers`: after the router creates a new Reference there, it starts
each named Tactus procedure once per source item by invoking the procedure runner asynchronously
(docs/procedure-runner.md). A `TRIGGER#` row, written only if absent, makes the start exactly-once.
Before it starts one, the router reads the site's Automation record for that trigger (docs/automations.md): a
disabled automation starts nothing (`skipped`), one at its maxConcurrent defers (`deferred`, retried on later runs), and its limits travel
with the request. With no record, or one that cannot be read, the router starts exactly as it always did.

Imports stay light: stdlib, boto3/botocore (Lambda runtime) and the existing modules.
"""
from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import random
import re
import string
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlsplit

from .tenant_knowledge_keys import corpus_key_of
from .automation_gate import (
    GRACE_SECONDS,
    IN_FLIGHT,
    NEW_REFERENCE as AUTOMATION_NEW_REFERENCE,
    ungoverned_gate,
    STATUS_DEFERRED,
    unreadable_gate,
    Gate,
    decide,
    effective_timeout,
    expired,
    in_flight_count,
    limits_of,
    MANUAL_PREFIX,
    STAGE_ROW_PREFIX,
    manual_prefix,
    matching_automation,
    oldest_deferred,
    parse_json,
    query_prefix,
    retry_request,
    serial_scope_of,
    settle_request,
    trigger_prefix,
    wake_key_of,
)
from .email_submission_authorization import (
    EditorLookupUnavailable,
    publication_ids_for_editor,
)
from .policy_location import policy_location
from .cyclotron_contract_names import answer_says_binding_changed
from .cyclotron_machine_answers import CriteriaPending, OperationNotAvailable, answer_says_criteria_are_pending, answer_says_operation_is_unknown
from .cyclotron_rubric_writer import (MODEL as RUBRIC_MODEL, RESPONSIBILITY as RUBRIC_RESPONSIBILITY, ROW_PREFIX as RUBRIC_TEXT_ROW_PREFIX, RubricBeingWritten, RubricNeedsWriting, RubricNotWritten, sources_bundle,
                                      sources_fingerprint, write_with_model as write_rubric_with_model)
from .cyclotron_rubric import (FAILED, NO_RUBRIC, UNCHANGED, doctrine_from_context, prime_rubric_for_publication, priming_is_switched_on,
                               rubric_row_sort_key, text_fingerprint)
from .cyclotron_item_text import (DEFAULT_SENDS_PER_RUN, ITEM_NOT_RECEIVED_DETAIL, ITEM_NOT_RECEIVED_STATUS, TEXT_FIELDS_DIFFER_DETAIL, ItemNotReceived, LabRefused, TextFieldsDiffer, item_text_row_sort_key,
                                  send_item_text, sending_is_switched_on as text_sending_is_switched_on)
from . import agent_wakes, request_meter, wake_keys
from .reference_vote import WORKER_ACTOR, is_person_vote, person_of_vote, tally_votes
from .auto_accept import SinceRow, StatusRow, accept_by_rule, run_auto_accept, validate_auto_accept
from .research_assignments_worker import run_research_assignments, validate_research_assignments
from .monitoring import SOURCE_TYPES, Monitor, SourceItem, _iso
from .monitoring_cloud import ConditionFailed, DynamoStore, pk
from .monitoring_enrichment import Enricher, copy_curation, decision_inputs, enrich_item, enrich_sk, new_row
from .reference_prediction_queue import LANE as PREDICTION_LANE, SOURCE_TYPE as PREDICTION_SOURCE, has_real_prediction, is_enrich_only, is_prediction_request, wants_enrichment
from .reference_capture import SHORT_BODY_CHARACTERS
from .monitoring_feed import FEED_HOSTS
from .monitoring_huggingface import hf_accepts, validate_rule
from .monitoring_vectors import watermark_sort_key
from .reference_suggest_once import queue_sender, queue_unchecked
from .newsroom_hold import MONITOR_HOLD_NOTE, hold_refusal_message
from .monitoring_stories import REAL_EXPLORER, lambda_judgment_key, lambda_openai_key, lambda_story_transport, plan_publication as plan_publication_stories, run_publication as draft_publication_stories, validate_monitor_stories, write_story_leads

CONTRACT_VERSION = "cyclotron-decision/v1"   # Cyclotron's neutral contract: bindings, callers and reviewers
LEGACY_CONTRACT_VERSION = "cyclotron-publication/v1"   # a combined job posted before the switch still answers in it


def in_decision_contract(body):
    """A Cyclotron answer in the decision contract's names. A combined job posted under the publication contract
    answers in it when polled (and its doorbell rings in it), so those names are mapped: `publicationId` to `bindingId`,
    the `publications` receipt map to `decisions` and the doorbell's `publications` list to `bindings`."""
    if not isinstance(body, dict) or body.get("contractVersion") != LEGACY_CONTRACT_VERSION:
        return body
    result = {}
    for key, value in body.items():
        if key == "contractVersion":
            value = CONTRACT_VERSION
        elif key == "publicationId":
            key = "bindingId"
        elif key == "publications" and isinstance(value, dict):
            key, value = "decisions", {name: in_decision_contract(entry) for name, entry in value.items()}
        elif key == "publications" and isinstance(value, list):
            key = "bindings"
        result[key] = value
    return result
ROUTER_CONFIG_SK = "CONFIG#router"
ROUTER_LOCK_SK = "LOCK#router"
FEEDBACK_SKIPS_THAT_LEAVE_VOTES_UNSENT = ("votes_unreadable", "no_item_revision")
FEEDBACK_LOCK_SK = "LOCK#feedback"   # the feedback pass has its own lock: the route pass never holds it, and two passes of one monitor never send a vote together
MONITOR_STORIES_LOCK_PREFIX = "LOCK#monitor-stories#"   # one lock per publication for a monitor-stories run that names one
CYCLOTRON_STATUS_LOCK_SK = "LOCK#cyclotron-status"   # its own lock: reading status never waits for, or holds up, a routing sweep
CYCLOTRON_STATUS_ROW_PREFIX = "CYCLOTRONSTATUS#"
READ_OPERATIONS = ("status", "report")   # read-only lab operations: no requestId, an empty payload, no provider call
REPORT_SCHEMA = "cyclotron-classifier-report/v1"
#: DynamoDB refuses an item over 400 KB. A stored report is cut down (the model's features and weights first, then the oldest days) to fit under this.
REPORT_ROW_LIMIT_BYTES = 300_000
AUTO_ACCEPT_LOCK_PREFIX = "LOCK#auto-accept#"            # the same for an auto-accept run that names one
STORY_LEADS_LOCK_PREFIX = "LOCK#story-leads#"            # the same for the story leads task
RESEARCH_ASSIGNMENTS_LOCK_PREFIX = "LOCK#research-assignments#"   # the same for the editors' research assignments task
FAN_OUT_TASKS = {"monitor-stories": MONITOR_STORIES_LOCK_PREFIX, "auto-accept": AUTO_ACCEPT_LOCK_PREFIX, "research-assignments": RESEARCH_ASSIGNMENTS_LOCK_PREFIX,
                 "story-leads": STORY_LEADS_LOCK_PREFIX}   # tasks that run once per publication, each in its own invocation
LEASE_SECONDS = 660                    # longer than the 600 s Lambda timeout
JOB_POINTER_PREFIX = "JOB#"            # pk=MONITOR#<id> sk=JOB#<jobId>: which route holds that Cyclotron job (a Decision Ready doorbell reads it)
REDECIDE_PREFIX = "REDECIDE#"           # pk=MONITOR#<id> sk=REDECIDE#<pub>#<runId>#<bindingRevision>#<sourceId>#<rev>: a decision sent again under the current run (Router.redecide)
ROUTE_CLAIM_PREFIX = "LOCK#route#"     # pk=MONITOR#<id> sk=LOCK#route#ROUTE#<sourceId>#<rev>: one writer at a time on one route, whatever pass it is
ROUTE_CLAIM_SECONDS = LEASE_SECONDS    # a claim left by a crashed invocation expires on its own, like the router lock
TASK_LEASE_SECONDS = {"research-assignments": 960}   # a task with its own, longer Lambda timeout (900 s) holds its lock longer
RECEIPT_TTL_SECONDS = 30 * 86400
STALE_FINAL_REASON = "job pending longer than the allowed time; reconcile manually"   # an old limit's finals, reopened by hand
AWAITING = "awaiting"
NEW_REFERENCE = AUTOMATION_NEW_REFERENCE   # what a monitor wake is about, in its wake key (one definition, in automation_gate)
FINAL_FEEDBACK_OUTCOMES = ("sent", "stale", "refused", "invalid", "conflict")
FEEDBACK_RECEIPT_COUNTS = {"sent": "alreadySent", "stale": "stale", "refused": "invalid", "invalid": "invalid", "conflict": "conflict"}
FEEDBACK_VOTE_FIELDS = "id versionState corpusId curationStatus curationStatusUpdatedAt curationStatusUpdatedBy curationStatusReason curationActorKind curationDelegation updatedAt"
MIN_REMAINING_SECONDS = 120            # do not start another item with less time than this
AUTOMATION_READ_ATTEMPTS = 3           # tries at reading the site's Automation records before an item waits for them
AUTOMATION_READ_RETRY_SECONDS = 1.0    # the pause before the second try; the third waits twice as long
PLAN_RESERVE_SECONDS = 30              # a monitor-stories plan writes no further step rows with less time than this: the head, the pointer and the queue messages need it
# A link decision's `decidedBy` is a bare label: it records no actor kind, so for link decisions alone a person is recognised by the shape of the label.
# A human curator is recorded as `user:<x>` (CLI), the editor's sign-in email, a Cognito username
# (`google_<digits>`) or a Cognito sub (UUID). Everything else (worker, `ai`, `system:*`, `worker:*`,
# `papyrus*`, `behave-*`, `*-import`, the "Papyrus newsroom" fallback label) is a machine or unknown actor.
# A Reference's vote never uses this: it asks `reference_vote.is_person_vote`, which reads the recorded actor kind.
_EMAIL_ACTOR = re.compile(r"^[^@\s:]+@[^@\s:]+\.[^@\s:]+$")
_COGNITO_ACTOR = re.compile(r"^(?:[A-Za-z][A-Za-z0-9-]*_[0-9]+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$")


def link_decider_is_person(actor: str) -> bool:
    actor = actor.strip()
    if not actor or actor == WORKER_ACTOR:
        return False
    if actor.startswith("user:"):
        return bool(actor[5:].strip())
    return bool(_EMAIL_ACTOR.match(actor) or _COGNITO_ACTOR.match(actor))


def editor_subject(site: str, actor: str) -> str:
    """The stable, non-PII editor subject sent to Cyclotron. Never an email address."""
    actor = actor.strip()
    if actor.startswith("user:") and "@" not in actor:
        return actor[:200]
    if _COGNITO_ACTOR.match(actor) and "_" not in actor:
        return f"cognito:{actor}"
    return "editor:" + sha256(f"{site}:{actor.lower()}".encode()).hexdigest()[:32]
PARTITION_COLLECTED = "collected"
PARTITION_DRY_RUN = "dry-run-validated"
PARTITION_DECIDED = "decided"
DECISIONS = ("cyclotron", "direct", "hold")
ROUTING_FINAL = ("routed", "refused", "uncertain", "undecided", "error", "parked")
NON_CONSUMING_REFUSALS = frozenset({"provider_key_unavailable", "request_ceiling_reached", "standing_capacity_reached"})
STOP_CODES = frozenset({"provider_key_unavailable", "request_ceiling_reached", "standing_capacity_reached", "run_busy"})
NOT_READY_CODE = "criteria_pending"   # typed form of the 409 below, accepted if Cyclotron ever sends it
# The machine API (Cyclotron hosted_machine_publications.py) answers decide on a pending output with
# HTTP 409 and a FastAPI body {"detail": "publication criteria are pending"}: no typed code.
NOT_READY_DETAIL = "publication criteria are pending"
REQUEST_CONFLICT_CODE = "request_conflict"   # 409: the requestId was already used for a job with different content
RECONCILIATION_CODE = "reconciliation_required"   # 409 on a job poll: the lab ended the job failed (operator reconcile), no refusal code
FEEDBACK_CONFLICT_DETAIL = "feedback identity has different content"   # 409 from a feedback POST: the reviewer already voted on this item with other content
BINDING_CHANGED_DETAIL = "publication binding changed"   # 409 from POST /machine/decisions: a key is no longer a standing binding
LOG = logging.getLogger(__name__)
PARK_PREFIX = "PARK#"
#: A story the lab refused for a non-permanent reason waits REFUSAL_BACKOFF_FIRST * 2**n seconds (n = refusals so far),
#: capped at REFUSAL_BACKOFF_MAX. This is a backoff between asks, not a limit: the router never gives up on the story.
REFUSAL_BACKOFF_FIRST, REFUSAL_BACKOFF_MAX = 900, 24 * 3600
PARK_BACKOFF_FIRST, PARK_BACKOFF_MAX = 1800, 6 * 3600
#: The lab answered 429 or 503: the whole monitor stops calling it until `labBackoffUntil` (STATE#labBackoff). The wait is
#: the lab's Retry-After when it sends one, otherwise LAB_BACKOFF_FIRST * 2**n seconds (n = consecutive refused runs),
#: capped at LAB_BACKOFF_MAX. A Retry-After is honoured up to LAB_RETRY_AFTER_MAX so a bad header cannot park the monitor
#: for good. This is a backoff between asks, not a limit: every job stays recorded and is asked about again afterwards.
#: A 429 WITHOUT a Retry-After is not the lab asking for a pause: it is the API Gateway stage throttle on the lab's HTTP API
#: ("Too Many Requests", 5 requests/second sustained, burst 10) saying "too fast this second". The client therefore paces
#: itself (below), waits LAB_THROTTLE_WAIT seconds (jittered) and repeats the same call up to LAB_THROTTLE_RETRIES times,
#: and never sets the monitor-level pause for it. Only a 503, or a 429 that carries a Retry-After, does.
LAB_BACKOFF_SK = "STATE#labBackoff"
#: Client-side pacing: at most cyclotron.maxRequestsPerSecond lab calls per second per invocation. The default is 4, just under
#: the API Gateway stage limit of 5 requests/second, which is a real constraint of the lab's endpoint (not an arbitrary cap).
LAB_REQUESTS_PER_SECOND = 4
LAB_THROTTLE_WAIT, LAB_THROTTLE_RETRIES, LAB_THROTTLE_SLOWEST_INTERVAL = (1.0, 2.0), 3, 2.0
LAB_BACKOFF_FIRST, LAB_BACKOFF_MAX, LAB_RETRY_AFTER_MAX = 60, 1800, 3600
#: A 409 whose detail ends "retry the same request id" (Cyclotron's "catalog changed": its catalog write lost to another writer's, so
#: nothing was queued) asks for the very same POST again. The client repeats it at once, after the lab's Retry-After (else
#: LAB_SAME_REQUEST_WAIT seconds, at most LAB_SAME_REQUEST_WAIT_MAX) jittered to half or all of it so monitors that collided spread
#: out, up to LAB_SAME_REQUEST_RETRIES times: at most about 30 seconds an item, well inside the MIN_REMAINING_SECONDS the router keeps
#: before each item. Still refused after that, the item backs off to a later pass as any 409 does (PPY-e8c737).
SAME_REQUEST_DETAIL = "retry the same request id"
LAB_SAME_REQUEST_RETRIES, LAB_SAME_REQUEST_WAIT, LAB_SAME_REQUEST_WAIT_MAX = 4, 5, 10
#: The Decision Ready doorbell is how a finished decision reaches the router, and it is immediate. The scheduled collect is only the safety
#: net for a job whose bell never came, so it asks about a job only once the job is OVERDUE: posted longer ago than a healthy decision takes.
#: A healthy decision answers inside the router's own wait for it (`cyclotron.pollSeconds`, 150 s in hn's router config) and rings the bell
#: seconds after it was posted; 600 s is four times that wait, so a job that old with no answer is slow or its bell was lost, not normal.
DECISION_OVERDUE_SECONDS = 600
#: After each safety-net check of a job that is still running, its next check waits twice as long as the last one (first wait
#: POLL_BACKOFF_FIRST), up to POLL_BACKOFF_MAX, so a stuck job costs O(log t) checks until the cap. The cap bounds how long a lost bell
#: can leave a slow job's decision undelivered once the job has already been overdue for hours; it is a delay, not a limit on anything. The wait
#: lives on the job's pointer row (`nextPollAt`, `pollBackoffs`, indexed by `gsi1sk`), never on the 36 KB route, and a doorbell bypasses it.
POLL_BACKOFF_FIRST = DECISION_OVERDUE_SECONDS
POLL_BACKOFF_MAX = 6 * 3600
#: A job still running this long after it was posted is given up: its story ends `undecided` (with the job and the reason on it), its pointer leaves
#: the due index, and nothing asks the lab about it again. A healthy decision takes seconds; three days covers a lab outage over a long weekend,
#: and by then a stuck job has had about 17 safety-net questions. Giving up stops only the questions: the job stays recorded on the story and its
#: pointer stays (30 days), so a Decision Ready bell that comes later still delivers the decision and the story leaves `undecided`.
DECISION_GIVE_UP_SECONDS = 3 * 86400
PARTITION_JOB_POLLS = "job-polls"   # the `routing` GSI partition of the pointers of jobs still waiting for a decision, sorted by when each is next due
PENDING_STATUSES = frozenset({"pending", "queued", "running", "accepted", "in_progress"})
SOURCE_ID = re.compile(r"^[0-9A-Za-z_-]{1,64}$")
#: The `source` a Cyclotron item names, by the discovery's sourceType (HN discoveries carry none).
#: A prediction request (reference_prediction_queue.py) names the source "email", the lab's one value for a source a person chose: the contract has no other.
ITEM_SOURCES = {"email": "email", "reference": "email", "huggingface-models": "huggingface", "web-search": "web-search",
                "huggingface-papers": "huggingface-papers", "feed": "feed"}
ITEM_SOURCE_NAMES = frozenset({"hacker-news", *ITEM_SOURCES.values()})
PUBLICATION_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
APPSYNC_HOST = re.compile(r"^[a-z0-9]+\.appsync-api\.[a-z0-9-]+\.amazonaws\.com$")
EXECUTE_API_HOST = re.compile(r"^[a-z0-9]+\.execute-api\.([a-z0-9-]+)\.amazonaws\.com$")
ROLE_ARN = re.compile(r"^arn:aws:iam::\d{12}:role/[\w+=,.@/-]{1,200}$")
PROCEDURE_KEY = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
PROCEDURE_INPUT_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,63}$")
SSM_PARAMETER = re.compile(r"^/[A-Za-z0-9_./-]{1,1000}$")
TRIGGER_PLACEHOLDERS = frozenset({"sourceId", "sourceIdPrefix", "canonicalUrl", "documentUrl", "sourceItemUrl", "title",
                                  "publishedAt", "referenceId", "publicationId", "corpusId"})


# How many items' prediction reads are fetched together: four batches of 25, so a long queue is read as the pass reaches it and memory stays small.
PREFETCH_WINDOW = 100


class EnrichmentPending(Exception):
    """The item's enrichment has not finished (a retry is waiting, or this run is out of time): post nothing yet."""


class StopSweep(Exception):
    """A condition that must stop the whole sweep cleanly (no retry storm)."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


class JobRunning(Exception):
    """A posted job has not finished. Not a run-stopping event: the story keeps its recorded job and is collected later."""


class JobGivenUp(Exception):
    """A posted job is still running past DECISION_GIVE_UP_SECONDS: the router stops asking the lab about it and the story ends `undecided`."""


class NotPosting(Exception):
    """The collector never posts. The story needs a new POST, so it is left for the route run."""


class NewerTextHeld(NotPosting):
    """The lab holds fuller text for this item than a decide would send now (see `cyclotron_item_text`); posting would make the older, shorter text the newest."""


class BindingNotReady(Exception):
    """One binding's output has no classifier yet: skip that binding for the item, never the sweep."""


class CombinedUnavailable(Exception):
    """The Cyclotron deployment has no POST /machine/decisions (404): decide per publication instead."""


class JobGone(Exception):
    """Polling a stored job answered 404: the lab no longer knows it (for example after a run cutover).
    The router discards the stored job and re-posts once; it is never a run-stopping event."""


class JobFailed(Exception):
    """Polling a stored job answered a terminal failed state: nothing more will come from it. The router discards it
    and re-posts once under a new id; it is never a run-stopping event. The lab gives no reason, and the usual one is its
    own storage, which says nothing about the story, so a repeat backs the story off instead of ending it. `code` is what the lab
    said: its refusal code, `reconciliation_required`, or `failed` when it named none."""

    def __init__(self, code: str = "failed"):
        super().__init__(code)
        self.code = code


class JobEnded(Exception):
    """A settle-only (held) monitor's job ended failed and cannot be re-posted. The job stays on the route, marked `ended` with the lab's code."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class AllBindingsNotReady(Exception):
    """Every binding for the item is waiting for a classifier: nothing to decide or deliver yet."""


class ItemRefused(Exception):
    pass


class ItemUncertain(Exception):
    pass


class ItemInvalid(Exception):
    pass


class ItemRetryLater(ItemInvalid):
    """The lab refused this story's request for a reason that is not explicitly permanent (an unknown 409, another
    4xx the contract does not name). Nothing ran at the lab, so the story backs off and is asked again on a later run."""



def legacy_receipt_still_decides(receipt: dict | None) -> bool:
    """Votes recorded before the request id named the monitor's item keep the id they were sent under, so their receipts keep stopping a second send. The
    one receipt that does not decide is a refusal for "feedback identity has different content": the id was already held by another monitor's item
    (the id left the item out), so that vote goes once under the id that names its own item."""
    if not receipt or receipt.get("outcome") not in FINAL_FEEDBACK_OUTCOMES:
        return False
    refused_for_other_monitors_item = receipt.get("outcome") in ("invalid", "conflict") and FEEDBACK_CONFLICT_DETAIL in str(receipt.get("code") or "")
    return not refused_for_other_monitors_item


def comment_digest(explanation: str) -> str | None:
    return sha256(explanation.encode()).hexdigest() if explanation else None


def correction_request_id(original_request_id: str, label: str, digest: str | None) -> str:
    return sha256("\n".join([original_request_id, "correction", label, digest or ""]).encode()).hexdigest()


def changed_vote_fields(before: dict, now: dict) -> dict:
    """Which parts of the vote differ from the one this row last sent. A part the earlier receipt did not record is not counted as changed."""
    if not before:
        return {"label": False, "comment": False, "itemRevision": False, "bindingRevision": False}
    comment_changed = (before["commentDigest"] != now["commentDigest"]) if "commentDigest" in before else (
        "explained" in before and bool(before["explained"]) != bool(now["explained"]))
    return {"label": "label" in before and before["label"] != now["label"], "comment": comment_changed,
            "itemRevision": "itemRevision" in before and before["itemRevision"] != now["itemRevision"],
            "bindingRevision": "bindingRevision" in before and before["bindingRevision"] != now["bindingRevision"]}


class FeedbackConflict(ItemInvalid):
    """409 "feedback identity has different content": the lab already holds a vote of this reviewer on this item with other content. It will not change by asking
    again, so the vote is recorded once as a conflict and left."""


class RequestConflict(ItemRetryLater):
    """409 request_conflict: the lab holds this requestId for a job with different content. Nothing ran; the request
    is re-posted once under a new id."""


class ItemExcluded(Exception):
    """The monitor's own rule (router `rule`, direct decisions) leaves this item out of every publication."""


# --- config ---------------------------------------------------------------------------------------

def feedback_partition(monitor_id: str) -> str:
    return f"FEEDBACK#{monitor_id}#pending"


RETIRED_ROUTER_FIELDS = ("ceilings", "maxItemsPerRun", "feedback")   # limits and the feedback switch the router no longer has; stored copies are ignored


def rubric_priming_state(publication_id: str, entry: dict) -> dict:
    """The site's own `primeCyclotronRubric` switch on its routing entry: true primes this site's classifier with a rubric written from its editorial texts, false stops."""
    value = entry.get("primeCyclotronRubric")
    if value is None:
        return {}
    if not isinstance(value, bool):
        raise ValueError(f"router publication {publication_id} primeCyclotronRubric must be true or false")
    return {"primeCyclotronRubric": value}


def text_sending_state(publication_id: str, entry: dict) -> dict:
    """The site's own `sendTextToCyclotron` switch on its routing entry: true sends fuller captured text of delivered References to the lab, false stops."""
    value = entry.get("sendTextToCyclotron")
    if value is None:
        return {}
    if not isinstance(value, bool):
        raise ValueError(f"router publication {publication_id} sendTextToCyclotron must be true or false")
    return {"sendTextToCyclotron": value}


def site_routing_state(publication_id: str, entry: dict) -> dict:
    """A site's own switches on its routing entry (PPY-596f35): ``paused`` (the site receives nothing from this monitor until it resumes) and ``mode`` (``dry-run`` or ``live``: a site in
    dry-run is validated and receives nothing). Both are the site's to set; the monitor's own ``mode`` and ``enabled`` stay an admin's."""
    state = {}
    if entry.get("paused") is not None:
        if not isinstance(entry["paused"], bool):
            raise ValueError(f"router publication {publication_id} paused must be true or false")
        state["paused"] = entry["paused"]
    if entry.get("mode") is not None:
        if entry["mode"] not in ("dry-run", "live"):
            raise ValueError(f"router publication {publication_id} mode must be dry-run or live")
        state["mode"] = entry["mode"]
    return state


def receives(publication: dict) -> bool:
    return publication.get("paused") is not True and publication.get("mode") != "dry-run"


def routed_publications(publications: list[dict]) -> tuple[list[dict], bool]:
    """The publications a monitor routes to now, and whether any does. A paused site, or one in dry-run, is left out; when every site is, the monitor routes to none and is switched off."""
    active = [p for p in publications if receives(p)]
    return (active, True) if active else (publications, False)


def entries_naming_no_site_identity(raw: dict) -> list[str]:
    """The publication ids of a router config's entries that name neither a ``tenantId`` nor a ``policyOwner``. What such an entry files carries no tenant, so on a site that has one the
    site's own lists never show it. The router cannot tell from the entry which kind of site it is; it says so each run, and the site's deploy compares with the site's record."""
    return sorted(str(entry.get("publicationId")) for entry in raw.get("publications") or [] if not entry.get("tenantId") and not entry.get("policyOwner"))


def validate_router_config(raw: dict) -> dict:
    config = _validate_router_config(raw)
    config["publications"], routes = routed_publications(config["publications"])
    if not routes:
        config["enabled"] = False
    return config


def _validate_router_config(raw: dict) -> dict:
    account = raw.get("accountId")
    if account is not None and (not isinstance(account, str) or not account.strip() or len(account) > 128):
        raise ValueError("router accountId must be a nonempty Account identifier")
    account_scope = {"accountId": account} if account is not None else {}
    mode = raw.get("mode")
    if mode not in ("dry-run", "live"):
        raise ValueError("router mode must be dry-run or live")
    retired = sorted(key for key in RETIRED_ROUTER_FIELDS if key in raw)
    if retired:   # the router no longer limits its work; an old config still loads so deploy order does not matter
        print(json.dumps({"router": "ignored_retired_config", "fields": retired}))
    decisions = str(raw.get("decisions") or "cyclotron")
    if decisions not in DECISIONS:
        raise ValueError("router decisions must be cyclotron, direct or hold")
    publications = validate_router_publications(raw)
    post_since = validate_post_since_hours(raw.get("postSinceHours"))
    if decisions == "direct" and post_since:
        raise ValueError("router postSinceHours applies only to decisions: cyclotron or hold (direct posts nothing to the Cyclotron)")
    if decisions != "direct" and raw.get("rule") is not None:
        raise ValueError("router rule applies only to decisions: direct")
    if decisions == "direct":
        rule = validate_rule(raw["rule"], name="router rule") if raw.get("rule") is not None else None
        return {"mode": mode, "enabled": raw.get("enabled", True) is not False,
                "holdDecisions": raw.get("holdDecisions") is True,
                "decisions": decisions, "feedback": False, "publications": publications,
                "cyclotron": None, "rule": rule, **account_scope}
    if decisions == "hold":
        # Hold never posts a decision. Without a cyclotron block there is no Cyclotron at all (Distinctive Mark). With one, hold means
        # "settle only": the Cyclotron jobs the monitor already posted are still collected and delivered (the collector and the doorbell
        # build a client from the block); routing and feedback stay off. The block is validated exactly as a cyclotron monitor's.
        return {"mode": mode, "enabled": raw.get("enabled", True) is not False, "holdDecisions": True,
                "decisions": decisions, "feedback": False, "publications": publications,
                "cyclotron": validate_cyclotron_block(raw["cyclotron"], mode) if raw.get("cyclotron") is not None else None,
                "rule": None, **post_since, **account_scope}
    return {"mode": mode, "enabled": raw.get("enabled", True) is not False,
            "holdDecisions": raw.get("holdDecisions") is True,
            "decisions": decisions, "feedback": True,   # always: editors' votes on Cyclotron-decided stories are sent in live mode
            "publications": publications, "cyclotron": validate_cyclotron_block(raw.get("cyclotron") or {}, mode), **post_since, **account_scope}


def validate_post_since_hours(value) -> dict:
    """`postSinceHours`: optional. When set (a positive whole number of hours), the router posts decisions for, and sends predictions of, only items
    observed within that many hours; older items keep their place untouched (not deleted, not made final). Absent means no bound. Returns the
    field for the validated config, or nothing."""
    if value is None:
        return {}
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)) or value != int(value) or int(value) < 1:
        raise ValueError("router postSinceHours must be a positive whole number of hours")
    return {"postSinceHours": int(value)}


def validate_cyclotron_block(cyclotron: dict, mode: str) -> dict:
    if not isinstance(cyclotron, dict):
        raise ValueError("router cyclotron must be an object")
    endpoint = urlsplit(str(cyclotron.get("endpoint") or ""))
    match = EXECUTE_API_HOST.match(endpoint.netloc)
    if (endpoint.scheme != "https" or not match or endpoint.path not in ("", "/") or endpoint.query
            or endpoint.fragment):
        raise ValueError("router cyclotron.endpoint must be an https execute-api origin")
    account = str(cyclotron.get("accountId") or "").strip()
    revision = str(cyclotron.get("bindingRevision") or "").strip()
    if not account or not revision:
        raise ValueError("router cyclotron accountId and bindingRevision are required")
    run_id = str(cyclotron.get("runId") or "").strip()
    role_arn = str(cyclotron.get("roleArn") or "").strip()
    if mode == "live" and not ROLE_ARN.match(role_arn):
        raise ValueError("router cyclotron.roleArn (the machine invoker role) is required in live mode")
    poll = int(cyclotron.get("pollSeconds", 45))
    if not 5 <= poll <= 240:
        raise ValueError("router cyclotron.pollSeconds must be between 5 and 240")
    rate = cyclotron.get("maxRequestsPerSecond", LAB_REQUESTS_PER_SECOND)
    if isinstance(rate, bool) or not isinstance(rate, (int, float, Decimal)) or not rate > 0:
        raise ValueError("router cyclotron.maxRequestsPerSecond must be a positive number")
    context = cyclotron.get("contextPublications") or []
    if not isinstance(context, list) or any(not isinstance(name, str) or not PUBLICATION_ID.match(name) for name in context) or len(set(context)) != len(context):
        raise ValueError("router cyclotron.contextPublications must be a list of distinct publication ids")
    return {"endpoint": f"https://{endpoint.netloc}", "region": match.group(1), "accountId": account,
            "runId": run_id, "bindingRevision": revision, "roleArn": role_arn, "pollSeconds": poll,
            "maxRequestsPerSecond": float(rate), **({"contextPublications": context} if context else {})}


def email_routing_fingerprint(config: dict) -> str:
    """Pin the Account, publication destinations and shared binding across retries.

    Mode, enabled state and batch size can change without redirecting a source.
    Any identity, endpoint, grant or procedure change requires explicit reconciliation.
    """
    scope = {key: config.get(key) for key in ("accountId", "decisions", "publications", "cyclotron")}   # not "feedback": it is no longer config
    return sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_email_discovery_scope(discovery: dict, config: dict) -> None:
    if discovery.get("sourceType") == "email":
        if (not config.get("accountId") or not discovery.get("emailProvenance")
                or discovery.get("emailRoutingFingerprint") != email_routing_fingerprint(config)):
            raise ItemInvalid("Email destination Account or publication binding changed; reconcile explicitly")
        configured = {row["publicationId"] for row in config["publications"]}
        if discovery.get("emailTrustMode") == "data-only":
            allowed = discovery.get("emailDestinationPublicationIds")
            if discovery.get("emailProvenance", {}).get("inputTrust") != "untrusted-source-material":
                raise ItemInvalid("Data-only email trust provenance is missing")
            selection = discovery.get("editorSelectedReference")
            if selection is not None and (not isinstance(selection, dict) or not selection.get("subject")
                    or not selection.get("referenceId")
                    or selection != discovery["emailProvenance"].get("editorSelection")
                    or allowed != [selection.get("publicationId")]):
                raise ItemInvalid("Invalid editor-selected Reference scope")
            diagnostics = discovery.get("emailProvenance", {}).get("sesDiagnostics") or {}
            if diagnostics.get("warnings") and not discovery.get("editorSelectedReference"):
                raise ItemInvalid("Email authentication warnings require editor review before routing")
        else:
            # Compatibility for discoveries queued by the earlier editor-gated path.
            allowed = discovery.get("emailAuthorizedPublicationIds")
        if (not isinstance(allowed, list) or not allowed
                or any(not isinstance(value, str) or not value for value in allowed)
                or len(allowed) != len(set(allowed)) or not set(allowed) <= configured):
            raise ItemInvalid("Email publication scope is missing or outside its configured destination")


def _site_bucket(publication_id: str, value: Any) -> str:
    from .policy_location import S3_BUCKET
    if not isinstance(value, str) or not S3_BUCKET.match(value):
        raise ValueError(f"router publication {publication_id} siteBucket must be an S3 bucket name")
    return value


def validate_router_publications(raw: dict) -> list[dict]:
    publications, seen = [], set()
    for entry in raw.get("publications") or []:
        publication_id = str(entry.get("publicationId") or "")
        site = str(entry.get("site") or "").strip()
        endpoint_url = urlsplit(str(entry.get("appsyncEndpoint") or ""))
        if (not PUBLICATION_ID.match(publication_id) or publication_id in seen or not site
                or endpoint_url.scheme != "https" or not APPSYNC_HOST.match(endpoint_url.netloc)
                or endpoint_url.path != "/graphql" or endpoint_url.query or endpoint_url.fragment):
            raise ValueError(f"router publication {publication_id or '?'} is invalid or duplicated")
        seen.add(publication_id)
        corpus_id = str(entry.get("corpusId") or f"knowledge-corpus-{publication_id}")
        pool_id = entry.get("userPoolId")
        if pool_id is not None and (not isinstance(pool_id, str) or not re.fullmatch(r"[A-Za-z0-9-]+_[A-Za-z0-9]+", pool_id)):
            raise ValueError(f"router publication {publication_id} has an invalid editor user pool")
        since = entry.get("criteriaSince")
        if since is not None and (not isinstance(since, (str, int)) or not str(since).strip()):
            raise ValueError(f"router publication {publication_id} has an invalid criteriaSince")
        tenant = entry.get("tenantId")
        if tenant is not None:
            from .tenancy import validate_tenant_id
            tenant = validate_tenant_id(str(tenant))   # raises on an invalid id: a mistyped tenant must not run unscoped
        publications.append({
            **({"criteriaSince": str(since).strip()} if since is not None else {}),
            **({"tenantId": tenant} if tenant else {}),
            **({"siteBucket": _site_bucket(publication_id, entry["siteBucket"])} if entry.get("siteBucket") else {}),
            "publicationId": publication_id, "site": site, "appsyncEndpoint": entry["appsyncEndpoint"],
            **({"userPoolId": pool_id} if pool_id else {}),
            "corpusId": corpus_id, "corpusKey": corpus_key_of(corpus_id),
            "output": str(entry.get("output") or f"{publication_id}-relevance"),
            "positiveLabel": str(entry.get("positiveLabel") or "include"),
            "negativeLabel": str(entry.get("negativeLabel") or "exclude"),
            "procedureTriggers": validate_procedure_triggers(publication_id, entry),
            "autoAccept": validate_auto_accept(publication_id, entry.get("autoAccept")),
            "monitorStories": validate_monitor_stories(publication_id, entry.get("monitorStories")),
            "researchAssignments": validate_research_assignments(publication_id, entry.get("researchAssignments")),
            "openaiKeyParameter": entry.get("openaiKeyParameter"),
            **site_routing_state(publication_id, entry),
            **rubric_priming_state(publication_id, entry),
            **text_sending_state(publication_id, entry)})
    if not publications:
        raise ValueError("router needs at least one publication")
    return publications


DECISION_KEYS = ("output", "label", "fingerprint", "version", "confidence", "criteriaFingerprint")

VIA_DECISIONS, VIA_PUBLICATION = "decisions", "publication"


def job_via(route: dict, job: dict) -> str:
    """Which route a stored job was posted to. Entries stored before `via` existed are combined jobs when their jobId
    is the route's combined job; anything else was posted per publication."""
    if job.get("via") in (VIA_DECISIONS, VIA_PUBLICATION):
        return job["via"]
    combined = (route.get("combinedJob") or {}).get("jobId")
    return VIA_DECISIONS if combined and job.get("jobId") == combined else VIA_PUBLICATION


def criteria_unchanged(stored: str, since: str) -> bool:
    """True when a vote stored under binding revision `stored` was judged against criteria that still hold, given the
    earliest matching revision `since`. Integer revisions compare numerically; anything else must match exactly."""
    try:
        return int(stored) >= int(since)
    except (TypeError, ValueError):
        return str(stored) == str(since)


def validate_procedure_triggers(publication_id: str, entry: dict) -> list[dict]:
    triggers, seen = [], set()
    for trigger in entry.get("procedureTriggers") or []:
        key = str(trigger.get("procedureKey") or "")
        inputs = trigger.get("input") or {}
        if not PROCEDURE_KEY.match(key) or key in seen or not isinstance(inputs, dict):
            raise ValueError(f"router publication {publication_id} has an invalid or duplicated procedure trigger")
        for name, template in inputs.items():
            used = {field for _, field, _, _ in string.Formatter().parse(str(template)) if field is not None}
            if not PROCEDURE_INPUT_NAME.match(name) or not used <= TRIGGER_PLACEHOLDERS:
                raise ValueError(f"router publication {publication_id} trigger {key} input {name} is invalid")
        seen.add(key)
        triggers.append({"procedureKey": key, "input": {name: str(template) for name, template in inputs.items()}})
    # The runner reads the site's agent policy from <siteBucket>/tenants/<tenantId>/ before every run and refuses a wake that does not say
    # where it is (no_site_policy). A trigger on a publication that names neither would only ever be refused, so the config is refused instead.
    missing = [name for name in ("tenantId", "siteBucket") if not entry.get(name)]
    if entry.get("policyOwner") and "tenantId" in missing and not entry.get("tenantId"):
        missing.remove("tenantId")   # a site with no tenant names itself as the owner of its policy instead
    if entry.get("policyOwner") and entry.get("tenantId"):
        raise ValueError(f"router publication {publication_id} names both a tenantId and a policyOwner: only a site with no tenant names an owner")
    if triggers and missing:
        raise ValueError(f"router publication {publication_id} has procedure triggers but no {' or '.join(missing)}: "
                         "the procedure runner refuses every wake that does not say where the site's agent policy is (no_site_policy)")
    return triggers


def procedure_trigger_input(trigger: dict, publication: dict, disc: dict, reference_id: str) -> dict:
    values = {"sourceId": disc["sourceId"], "sourceIdPrefix": str(disc["sourceId"]).split("-", 1)[0],
              "canonicalUrl": disc["canonicalUrl"], "documentUrl": (list(disc.get("aliases") or []) or [disc["canonicalUrl"]])[0],
              "sourceItemUrl": disc.get("sourceItemUrl") or "",
              "title": disc.get("title") or "", "publishedAt": disc.get("sourcePublishedAt") or "",
              "referenceId": reference_id, "publicationId": publication["publicationId"],
              "corpusId": publication["corpusId"]}
    return {name: template.format(**values) for name, template in trigger["input"].items()}


# --- request building -------------------------------------------------------------------------------

def canonical_json(value) -> str:
    """Sorted keys, no whitespace: the same content always serialises to the same text."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def request_id(account_id: str, run_id: str, publication_id: str, payload: dict, attempt: int = 0) -> str:
    """Content-addressed: the id is derived from the exact payload sent, so a retry of the same content reuses it
    and any change of content (bindings, item values) gets a new id instead of a `request_conflict` at the lab.

    `attempt` is 0 until Cyclotron refuses a job without consuming any provider request (key missing,
    ceiling reached). Cyclotron keeps a refused job under its request id, so a later retry needs a new one.
    """
    parts = [account_id, run_id, publication_id, canonical_json(payload)]
    if attempt:
        parts.append(f"attempt-{attempt}")
    return sha256("\n".join(parts).encode()).hexdigest()


def combined_request_id(account_id: str, run_id: str, payload: dict, attempt: int = 0) -> str:
    """Content-addressed over the whole POST /machine/decisions payload (sorted bindings map and item incl. values)."""
    # The contract is part of the id: Cyclotron holds a combined request id to the contract it was first sent in.
    parts = ["decisions", CONTRACT_VERSION, account_id, run_id, canonical_json(payload)]
    if attempt:
        parts.append(f"attempt-{attempt}")
    return sha256("\n".join(parts).encode()).hexdigest()


def item_id_for(monitor_id: str, source_id: str) -> str:
    return f"{monitor_id}-{source_id}"


def compose_text(title: str, url: str, summary: str = "", body: str = "") -> str:
    """`title\nurl`, then the summary, then the captured body, each after a blank line; absent parts are left out."""
    return "\n\n".join(part for part in (f"{title}\n{url}", summary, body) if part)


def build_item(discovery: dict, enrichment: dict | None = None) -> dict:
    """The Cyclotron item. `enrichment` is `{summary, body}` from item enrichment (docs/reference-curation-pipeline.md): `summary` joins
    `values`, and `text` = title, url, summary, body. The captured `body` appears only inside `text`, never as its own value (it would
    send the article twice)."""
    source_id = str(discovery.get("sourceId") or "")
    title, url = str(discovery.get("title") or ""), str(discovery.get("canonicalUrl") or "")
    if not SOURCE_ID.match(source_id) or not title.strip() or len(title) > 1000 or not url or len(url) > 2048:
        raise ItemInvalid("discovery is not a valid Cyclotron item")
    source = ITEM_SOURCES.get(discovery.get("sourceType"), "hacker-news")
    summary, body = str((enrichment or {}).get("summary") or ""), str((enrichment or {}).get("body") or "")
    if not summary and discovery.get("sourceType") == "web-search":
        summary = str((discovery.get("details") or {}).get("snippet") or "")   # the search engine's snippet seeds the summary
    elif not summary and discovery.get("sourceType") in ("feed", "huggingface-papers"):
        summary = str((discovery.get("details") or {}).get("abstract") or "")   # a paper's abstract, as its feed gave it, stands in until enrichment summarizes the paper
    values = {"title": title, "url": url, "source": source, "sourceItemUrl": str(discovery.get("sourceItemUrl") or ""),
              **({"summary": summary} if summary else {}),
              "text": compose_text(title, url, summary, body)}
    return {"id": item_id_for(str(discovery.get("monitorId") or "hn"), source_id), "values": values}


PLACEHOLDER_REQUEST_ID = "0" * 64


def build_decide_request(config: dict, publication: dict, discovery: dict, attempt: int = 0, enrichment: dict | None = None) -> dict:
    validate_email_discovery_scope(discovery, config)
    cyclotron = config["cyclotron"]

    item = build_item(discovery, enrichment)
    payload = {"bindingRevision": cyclotron["bindingRevision"], "item": item}
    body = {"contractVersion": CONTRACT_VERSION, "operation": "decide",
            "requestId": request_id(cyclotron["accountId"], cyclotron["runId"], publication["publicationId"],
                                    payload, attempt),
            "payload": payload}
    validate_request(body)
    return {"path": f"/machine/bindings/{publication['publicationId']}/operations", "body": body}


def build_combined_request(config: dict, publications: list[dict], discovery: dict, attempt: int = 0,
                           enrichment: dict | None = None, contexts: dict | None = None) -> dict:
    """One POST /machine/decisions body for a story and every given publication's binding.

    `contexts` is `{context_<publicationId>: text}` (topic_context_text.py): each site's own cluster context, an extra item value only that site's classifiers read.
    The requestId hashes the whole payload, so a changed context is a new request; an item with no context is the request it always was."""
    validate_email_discovery_scope(discovery, config)
    cyclotron = config["cyclotron"]
    bindings = {p["publicationId"]: cyclotron["bindingRevision"] for p in publications}
    if not bindings:
        raise ItemInvalid("no publication bindings to decide")

    item = build_item(discovery, enrichment)
    allowed = {f"context_{p['publicationId']}" for p in publications}
    if set(contexts or {}) - allowed:
        raise ItemInvalid("a context field names a publication that is not in this request")
    item["values"].update({name: text for name, text in (contexts or {}).items() if text})
    payload = {"bindings": dict(sorted(bindings.items())), "item": item}
    body = {"contractVersion": CONTRACT_VERSION,
            "requestId": combined_request_id(cyclotron["accountId"], cyclotron["runId"], payload, attempt),
            "payload": payload}
    validate_combined_request(body)
    return {"path": "/machine/decisions", "body": body}


def validate_combined_request(body: dict) -> None:
    if body.get("contractVersion") != CONTRACT_VERSION or set(body) != {"contractVersion", "requestId", "payload"}:
        raise ValueError("combined request shape")
    request = body["requestId"]
    if not isinstance(request, str) or not 8 <= len(request) <= 128 or not re.fullmatch(r"[A-Za-z0-9._:-]+", request):
        raise ValueError("requestId must be 8 to 128 characters of [A-Za-z0-9._:-]")
    payload = body["payload"]
    bindings = payload.get("bindings") if isinstance(payload, dict) else None
    if (set(payload) != {"bindings", "item"} or not isinstance(bindings, dict) or not bindings
            or any(not PUBLICATION_ID.match(str(k)) or not isinstance(v, str) or not v for k, v in bindings.items())):
        raise ValueError("combined payload shape")
    validate_request({"contractVersion": CONTRACT_VERSION, "operation": "decide", "requestId": request,
                      "payload": {"bindingRevision": "x", "item": payload["item"]}})


def _text_matches(values: dict) -> bool:
    """`text` is compose_text(title, url, summary), alone or followed by a blank line and the captured body."""
    prefix = compose_text(values["title"], values["url"], values.get("summary", ""))
    return values["text"] == prefix or values["text"].startswith(prefix + "\n\n")


def validate_request(body: dict) -> None:
    """Structural validation of a machine-API body; raises ValueError on anything off-contract."""
    if body.get("contractVersion") != CONTRACT_VERSION:
        raise ValueError("wrong contract version")
    if body.get("operation") not in ("decide", "feedback", *READ_OPERATIONS):
        raise ValueError("unknown operation")
    request = body.get("requestId")
    if body["operation"] in READ_OPERATIONS:
        if "requestId" in body or body.get("payload") != {}:
            raise ValueError("status and report take no requestId and an empty payload")   # the lab answers 400 to either
    elif not isinstance(request, str) or not 8 <= len(request) <= 128:
        raise ValueError("requestId must be 8 to 128 characters")
    payload = body.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    if body["operation"] == "decide":
        item = payload.get("item") or {}
        values = item.get("values") or {}
        if set(payload) != {"bindingRevision", "item"} or not payload["bindingRevision"]:
            raise ValueError("decide payload shape")
        valid_id = (str(item.get("id", "")).startswith("hn-") if values.get("source") == "hacker-news" else
                    bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}-[A-Za-z0-9_-]{1,64}", str(item.get("id", "")))))
        if set(item) != {"id", "values"} or not valid_id:
            raise ValueError("decide item shape")
        required = {"title", "url", "source", "sourceItemUrl", "text"}
        extra = {name for name in values if name.startswith("context_") and PUBLICATION_ID.match(name[len("context_"):])}   # a publication's own cluster context
        if not required <= set(values) or set(values) - required - {"summary"} - extra or values["source"] not in ITEM_SOURCE_NAMES:
            raise ValueError("decide item values shape")
        if (any(not isinstance(v, str) or not v for v in values.values())
                or not _text_matches(values)):
            raise ValueError("decide item values content")
    elif body["operation"] == "feedback":
        required = {"bindingRevision", "itemId", "itemRevision", "output", "label", "caller", "reviewer"}
        if not required <= set(payload) or set(payload) - required - {"comment"}:
            raise ValueError("feedback payload shape")
        if not all(isinstance(payload[key], str) and payload[key] for key in ("caller", "reviewer")):
            raise ValueError("feedback caller and reviewer")
        if "comment" in payload and (not isinstance(payload["comment"], str) or not payload["comment"].strip()):
            raise ValueError("feedback comment must be non-blank text when present")   # the editor's explanation; an absent explanation is left out, never sent empty


# --- Cyclotron machine API ------------------------------------------------------------------------

LAB_OVERLOAD_STATUSES = (429, 503)


def parse_retry_after(value) -> int | None:
    """Seconds from a Retry-After value (delta-seconds or an HTTP date); None when absent or unusable."""
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        try:
            seconds = parsedate_to_datetime(str(value)).timestamp() - time.time()
        except (TypeError, ValueError):
            return None
    return max(1, int(math.ceil(seconds))) if seconds > 0 else None


def default_http(method: str, url: str, headers: dict, body: bytes | None, timeout: float):
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw, status = response.read(), response.status
    except urllib.error.HTTPError as error:
        raw, status = error.read(), error.code
        retry_after = error.headers.get("Retry-After") if error.headers else None
    else:
        retry_after = None
    try:
        payload = json.loads(raw.decode("utf-8")) if raw else {}
    except ValueError:
        payload = {"unparsed": True}
    payload = payload if isinstance(payload, dict) else {"unparsed": True}
    if retry_after and (status in LAB_OVERLOAD_STATUSES or status == 409):
        payload = {**payload, "_retryAfter": retry_after}   # the transport has no headers channel: carry the one we honour
    return status, payload


def assume_invoker(config: dict) -> Callable[[], dict]:
    """Credentials of the Cyclotron machine invoker role, cached until shortly before expiry."""
    cache: dict = {}

    def credentials():
        if cache.get("expires", 0) - time.time() < 120:
            import boto3  # provided by the Lambda runtime
            result = boto3.client("sts").assume_role(
                RoleArn=config["cyclotron"]["roleArn"], RoleSessionName="papyrus-monitoring-router",
                DurationSeconds=900)["Credentials"]
            cache.update(value={"key": result["AccessKeyId"], "secret": result["SecretAccessKey"],
                                "token": result["SessionToken"]}, expires=result["Expiration"].timestamp())
        return cache["value"]
    return credentials


def sigv4_signer(config: dict, credentials: Callable[[], dict]) -> Callable[[str, str, bytes], dict]:
    def sign(method: str, url: str, body: bytes) -> dict:
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
        from botocore.credentials import Credentials
        creds = credentials()
        request = AWSRequest(method=method, url=url, data=body, headers={
            "content-type": "application/json", "x-cyclotron-account": config["cyclotron"]["accountId"]})
        SigV4Auth(Credentials(creds["key"], creds["secret"], creds["token"]), "execute-api",
                  config["cyclotron"]["region"]).add_auth(request)
        return {str(k): str(v) for k, v in request.headers.items()}
    return sign


def body_excerpt(status: int, payload) -> str:
    """A short, secret-free description of a lab refusal: only its code and detail fields, never the whole body."""
    payload = payload if isinstance(payload, dict) else {}
    error = payload.get("error")
    parts = []
    for label, value in (("code", payload.get("code") or (error.get("code") if isinstance(error, dict) else error)),
                         ("detail", payload.get("detail"))):
        if value not in (None, "", [], {}):
            text = value if isinstance(value, str) else json.dumps(value, separators=(",", ":"), default=str)
            parts.append(f"{label}={' '.join(text.split())}")
    return f"http {status}: {'; '.join(parts) or 'no detail'}"[:300]


def job_ended_failed(status: int, payload: dict) -> bool:
    """A job poll that says the job is terminally failed: 200 {"status":"failed"}, a 409 reconciliation_required, or the lab's failed receipt,
    HTTP 409 {"status":"failed","code":<refusal code>} (Cyclotron hosted_publications.receipt_response), whatever the refusal code. A stop code
    (run_busy and the rest) is the lab refusing the caller, not a job that ended, so it keeps its own handling."""
    if status == 200:
        return str(payload.get("status") or "") == "failed"
    code = refusal_code(status, payload)
    return status == 409 and (code == RECONCILIATION_CODE or (str(payload.get("status") or "") == "failed" and code not in STOP_CODES))


def job_failure_code(status: int, payload: dict) -> str:
    """What the lab said about a job that ended failed: its refusal code, `reconciliation_required`, or `failed` when it named none."""
    code = refusal_code(status, payload)
    return str(payload.get("status") or "failed") if code == f"http_{status}" else code


def refusal_code(status: int, payload: dict) -> str:
    error = payload.get("error")
    code = payload.get("code") or (error.get("code") if isinstance(error, dict) else error)
    return str(code) if isinstance(code, str) and code else f"http_{status}"


class CyclotronClient:
    def __init__(self, config: dict, *, sign: Callable[[str, str, bytes], dict], http=default_http,
                 sleep=time.sleep, clock=time.monotonic, jitter=random.uniform):
        self.config, self.sign, self.http, self.sleep, self.clock, self.jitter = config, sign, http, sleep, clock, jitter
        rate = float(config["cyclotron"].get("maxRequestsPerSecond") or LAB_REQUESTS_PER_SECOND)
        self.interval = 1.0 / rate          # seconds between lab calls: the pacing, shared by every POST and GET
        self._next_slot = 0.0               # the earliest time the next call may leave
        self.throttled = 0                  # bare 429s (API Gateway "Too Many Requests") answered this run
        self.base = config["cyclotron"]["endpoint"]
        self.refusals: list[dict] = []   # every non-2xx the lab answered, for the run receipt's errors list
        self.rate_limited: dict | None = None   # the first 429/503 this run: {"status", "retryAfter"}; the monitor backs off
        self.answered = 0                        # calls the lab answered below 400 this run
        self.same_request_retries = 0            # POSTs repeated because the lab asked for the same request id again (409)

    def _pace(self):
        """Waits for this call's slot: one call per `interval`, however the calls are spread over POST/GET/feedback."""
        now = self.clock()
        start = max(now, self._next_slot)
        self._next_slot = start + self.interval
        if start > now:
            self.sleep(start - now)

    @staticmethod
    def bare_throttle(status: int, payload: dict) -> bool:
        """API Gateway's stage throttle: a 429 with no Retry-After. The lab itself only refuses with 503 + Retry-After."""
        return (status == 429 and parse_retry_after(payload.get("_retryAfter") or payload.get("retryAfter")) is None
                and not (payload.get("code") or payload.get("error")))   # a coded 429 is the lab's own refusal

    def _call(self, method: str, path: str, body: dict | None):
        data = json.dumps(body, separators=(",", ":")).encode() if body is not None else b""
        url = self.base + path
        for attempt in range(LAB_THROTTLE_RETRIES + 1):
            self._pace()
            status, payload = self.http(method, url, self.sign(method, url, data), data or None, 30)
            if not self.bare_throttle(status, payload):
                break
            # too fast this second; the gateway refused before the lab saw the call, so repeating it is safe
            self.throttled += 1
            if self.throttled > 1:   # it keeps happening: slow the pacing for the rest of the run
                self.interval = min(self.interval * 1.5, LAB_THROTTLE_SLOWEST_INTERVAL)
            if attempt < LAB_THROTTLE_RETRIES:
                self.sleep(self.jitter(*LAB_THROTTLE_WAIT))
        if status < 400:
            self.answered += 1
        return status, in_decision_contract(payload)

    def classify(self, status: int, payload: dict) -> Exception:
        code = refusal_code(status, payload)
        if status in LAB_OVERLOAD_STATUSES and not self.bare_throttle(status, payload) and self.rate_limited is None:
            self.rate_limited = {"status": status,
                                 "retryAfter": parse_retry_after(payload.get("_retryAfter") or payload.get("retryAfter"))}
        if not 200 <= status < 300:
            excerpt = body_excerpt(status, payload)
            LOG.warning("cyclotron refused: %s", excerpt)
            self.refusals.append({"sourceId": None, "message": f"cyclotron {excerpt}"})
        if code == "source_refused":
            return ItemRefused(code)
        if status == 409 and code == REQUEST_CONFLICT_CODE:
            return RequestConflict(body_excerpt(status, payload))
        if status == 409 and FEEDBACK_CONFLICT_DETAIL in str(payload.get("detail") or ""):
            return FeedbackConflict(body_excerpt(status, payload))
        if answer_says_binding_changed(status, payload):
            return StopSweep("binding_changed", "http 409")
        if status == 409 and (code == NOT_READY_CODE or payload.get("detail") == NOT_READY_DETAIL):
            return BindingNotReady(NOT_READY_CODE)
        if status == 409 and code not in STOP_CODES:
            # not a known conflict: it concerns this request only, so it must not stop the whole run, and it may
            # clear by itself, so the story is asked again later
            return ItemRetryLater(body_excerpt(status, payload))
        if code in STOP_CODES or status in (401, 403, 404, 429, 503, 507):
            return StopSweep(code, f"http {status}")
        if status in (400, 413, 422):
            return ItemInvalid(code)   # invalid per the contract: permanent
        if 400 <= status < 500:
            return ItemRetryLater(body_excerpt(status, payload))   # a definite refusal the contract does not call permanent
        return ItemUncertain(code)

    @staticmethod
    def asks_same_request(status: int, payload: dict) -> bool:
        """The lab refused before queueing anything and asks for the same request again (Cyclotron's 409 "catalog changed")."""
        detail = payload.get("detail")
        return status == 409 and isinstance(detail, str) and detail.rstrip(". ").endswith(SAME_REQUEST_DETAIL)

    def _post(self, path: str, body: dict):
        """One POST, repeated only when the lab answered that nothing was queued and the same request id should be sent again.
        The body (and so its requestId) is the same each time, so a repeat can never queue a second job."""
        for attempt in range(LAB_SAME_REQUEST_RETRIES + 1):
            status, payload = self._call("POST", path, body)
            if not self.asks_same_request(status, payload) or attempt == LAB_SAME_REQUEST_RETRIES:
                return status, payload
            self.same_request_retries += 1
            print(json.dumps({"cyclotron": "same_request_retry", "attempt": attempt + 1, "detail": str(payload.get("detail"))[:120]}))
            wait = min(parse_retry_after(payload.get("_retryAfter")) or LAB_SAME_REQUEST_WAIT, LAB_SAME_REQUEST_WAIT_MAX)
            self.sleep(wait * self.jitter(0.5, 1.0))
        return status, payload

    def post(self, publication_id: str, body: dict) -> tuple[str | None, dict | None]:
        """Returns (jobId, None) for an accepted job, or (None, completed response) for a synchronous result.
        A POST is repeated only when the lab says nothing was queued and asks for the same request id (`_post`); a transport
        failure or other ambiguous answer raises ItemUncertain and is never repeated."""
        try:
            status, payload = self._post(f"/machine/bindings/{quote(publication_id)}/operations", body)
        except (OSError, TimeoutError) as error:
            raise ItemUncertain(f"no answer: {type(error).__name__}") from error
        if status in (200, 201, 202) and isinstance(payload.get("jobId"), str) and payload["jobId"]:
            return payload["jobId"], None
        if status == 200 and payload.get("decision"):
            return None, payload
        raise self.classify(status, payload)

    def _transient(self, status: int, payload: dict) -> bool:
        if status == 0 or status == 202 or str(payload.get("status") or "") in PENDING_STATUSES:
            return True
        return status >= 500 and status != 503 and refusal_code(status, payload) not in STOP_CODES

    def post_combined(self, body: dict) -> tuple[str | None, dict | None]:
        """POST /machine/decisions. (jobId, None) for an accepted job, (None, response) for a synchronous result.
        404 raises CombinedUnavailable. Repeated only when the lab asks for the same request id (`_post`); an ambiguous answer
        raises ItemUncertain."""
        try:
            status, payload = self._post("/machine/decisions", body)
        except (OSError, TimeoutError) as error:
            raise ItemUncertain(f"no answer: {type(error).__name__}") from error
        if status in (200, 201, 202) and isinstance(payload.get("jobId"), str) and payload["jobId"]:
            return payload["jobId"], None
        if status == 200 and isinstance(payload.get("decisions"), dict):
            return None, payload
        if status == 404:
            raise CombinedUnavailable()
        raise self.classify(status, payload)

    def poll_combined(self, job_id: str, wait: bool = True) -> dict:
        """Polls GET /machine/decisions/{jobId}; the 200 body's `decisions` maps each binding to its single receipt.
        wait=False is one GET: a job that is still running raises JobRunning."""
        deadline = self.clock() + self.config["cyclotron"]["pollSeconds"]
        delay = 1.0
        while True:
            try:
                status, payload = self._call("GET", f"/machine/decisions/{quote(job_id)}", None)
            except (OSError, TimeoutError):
                status, payload = 0, {}
            if status == 200 and isinstance(payload.get("decisions"), dict):
                return payload
            if status == 404:
                raise JobGone()
            if job_ended_failed(status, payload):
                raise JobFailed(job_failure_code(status, payload))   # a reconciled job is terminal like a failed one: re-posted once, shared decision cache
            if not self._transient(status, payload):
                raise self.classify(status, payload)
            if not wait:
                raise JobRunning()
            if self.clock() + delay > deadline:
                raise StopSweep("pending", "job still running")
            self.sleep(delay)
            delay = min(delay * 1.5, 8.0)

    def classify_entry(self, entry) -> Exception:
        """A publication's refusal inside a completed combined receipt: same shapes as the single receipt."""
        if not isinstance(entry, dict):
            return ItemInvalid("publication receipt is not an object")
        status = next((entry[k] for k in ("httpStatus", "statusCode", "status") if type(entry.get(k)) is int), 0)
        error = entry.get("error")
        code = entry.get("code") or (error.get("code") if isinstance(error, dict) else error)
        if code == NOT_READY_CODE or entry.get("detail") == NOT_READY_DETAIL:
            return BindingNotReady(NOT_READY_CODE)
        return self.classify(status, entry)

    def poll(self, publication_id: str, job_id: str, wait: bool = True) -> dict:
        """Polls only. Returns the completed response; raises StopSweep('pending') when still running,
        or JobRunning after a single GET when wait=False."""
        deadline = self.clock() + self.config["cyclotron"]["pollSeconds"]
        delay = 1.0
        while True:
            try:
                status, payload = self._call("GET", f"/machine/bindings/{quote(publication_id)}/commands/{quote(job_id)}", None)
            except (OSError, TimeoutError):
                status, payload = 0, {}
            if status == 200 and payload.get("decision"):
                return payload
            if status == 404:
                raise JobGone()
            if job_ended_failed(status, payload):
                raise JobFailed(job_failure_code(status, payload))   # a reconciled job is terminal like a failed one: re-posted once, shared decision cache
            if not self._transient(status, payload):
                raise self.classify(status, payload)
            if not wait:
                raise JobRunning()
            if self.clock() + delay > deadline:
                raise StopSweep("pending", "job still running")
            self.sleep(delay)
            delay = min(delay * 1.5, 8.0)

    def feedback(self, publication_id: str, body: dict) -> dict:
        """Feedback is idempotent by requestId, so an uncertain send may be retried by the next run."""
        job, completed = self.post_feedback(publication_id, body)
        return completed if completed is not None else self.poll_feedback(publication_id, job)

    def post_feedback(self, publication_id: str, body: dict):
        try:
            status, payload = self._call("POST", f"/machine/bindings/{quote(publication_id)}/operations", body)
        except (OSError, TimeoutError) as error:
            raise ItemUncertain(f"no answer: {type(error).__name__}") from error
        if status == 200 and not payload.get("jobId"):
            return None, payload
        if status in (200, 201, 202) and isinstance(payload.get("jobId"), str):
            return payload["jobId"], None
        raise self.classify(status, payload)

    def poll_feedback(self, publication_id: str, job_id: str) -> dict:
        deadline = self.clock() + self.config["cyclotron"]["pollSeconds"]
        delay = 1.0
        while True:
            try:
                status, payload = self._call("GET", f"/machine/bindings/{quote(publication_id)}/commands/{quote(job_id)}", None)
            except (OSError, TimeoutError):
                status, payload = 0, {}
            if status == 200 and not self._transient(status, payload):
                return payload
            if not self._transient(status, payload):
                raise self.classify(status, payload)
            if self.clock() + delay > deadline:
                raise ItemUncertain("feedback job still running")
            self.sleep(delay)
            delay = min(delay * 1.5, 8.0)


def criteria_fingerprint(response: dict, output_id: str) -> str | None:
    """The fingerprint of the criteria an output was judged against. Cyclotron sends it as `criteriaFingerprint` on each
    `outputs[]` entry; an envelope that only carries the output's `question` gets sha256 (hex) of that UTF-8 string, which is
    how Cyclotron derives it (assumed: no stored envelope carrying both was available to confirm against)."""
    for entry in (response.get("outputs") if isinstance(response, dict) else None) or []:
        if isinstance(entry, dict) and entry.get("id") == output_id:
            value = entry.get("criteriaFingerprint")
            if isinstance(value, str) and value:
                return value
            question = entry.get("question")
            return sha256(question.encode("utf-8")).hexdigest() if isinstance(question, str) and question else None
    return None


def checked_decision(response: dict, publication: dict, config: dict, item_id: str) -> dict:
    """Validate one completed `decide` response and reduce it to the receipt we keep."""
    decision = response.get("decision") if isinstance(response, dict) else None
    if not isinstance(decision, dict) or not isinstance(decision.get("decisionId"), str) or not decision["decisionId"]:
        raise ItemInvalid("response has no decisionId")
    if config.get("accountId"):
        expected = {"contractVersion": CONTRACT_VERSION, "accountId": config["accountId"],
                    "bindingId": publication["publicationId"],
                    "bindingRevision": config["cyclotron"]["bindingRevision"]}
        if any(response.get(key) != value for key, value in expected.items()) or decision.get("itemId") != item_id:
            raise ItemInvalid("Account-bound response identity mismatch")
    if decision.get("itemId") not in (None, item_id):
        raise ItemInvalid("decision is for a different item")
    for key, expected in (("bindingId", publication["publicationId"]),
                          ("bindingRevision", config["cyclotron"]["bindingRevision"])):
        if response.get(key) not in (None, expected):
            raise ItemInvalid(f"response {key} mismatch")
    classifier = (decision.get("classifiers") or {}).get(publication["output"])
    if (not isinstance(classifier, dict) or classifier.get("label") not in (publication["positiveLabel"], publication["negativeLabel"])
            or not isinstance(classifier.get("fingerprint"), str) or not classifier["fingerprint"]
            or type(classifier.get("version")) is not int):
        raise ItemInvalid("response lacks a valid labelled output with fingerprint and version")
    source = response.get("source") if isinstance(response.get("source"), dict) else {}
    checked = {"decisionId": decision["decisionId"], "output": publication["output"], "label": classifier["label"],
               "fingerprint": classifier["fingerprint"], "version": classifier["version"],
               "source": {k: source[k] for k in ("id", "revision", "fingerprint") if k in source}}
    confidence = classifier.get("confidence")
    if isinstance(confidence, (int, float)) and not isinstance(confidence, bool) and 0 <= confidence <= 1:
        checked["confidence"] = Decimal(str(round(float(confidence), 4)))   # for the Monitoring page; DynamoDB takes Decimal
    criteria = criteria_fingerprint(response, publication["output"])
    if criteria:
        checked["criteriaFingerprint"] = criteria
    return checked


# --- table ----------------------------------------------------------------------------------------

def decimalize(value):
    """DynamoStore._clean hands floats back on read; DynamoDB only accepts Decimal on write."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: decimalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [decimalize(v) for v in value]
    return value


def deferred_wake_key(row: dict) -> str:
    """The wake key the first start of this row's item used: its automation (its procedure when none governed it), its Reference, a new Reference."""
    return wake_key_of(row)


def auto_accept_pass(client, store, monitor_id: str, publication: dict, *, now: datetime, out_of_time=lambda: False, dry_run: bool = False) -> dict:
    """The one pass over one publication that both the router's auto-accept task and the read-only preview run: the publication's own corpus,
    positive label and stored policy, the monitor's own since row, and the status row only when it is a real run."""
    return run_auto_accept(client, publication, publication["autoAccept"], now=now, dry_run=dry_run, out_of_time=out_of_time,
                           since_row=SinceRow(store, monitor_id), status_row=None if dry_run else StatusRow(store, monitor_id))


def preview_auto_accept(client, store, monitor_id: str, publication_id: str, *, now: datetime) -> dict:
    """What the next real auto-accept pass would do for one publication of one monitor, writing nothing. Reads the monitor's stored router config."""
    raw = store.get_router_config(monitor_id)
    if raw is None:
        raise ValueError(f"monitor {monitor_id} has no router configuration")
    config = validate_router_config(raw)
    publication = next((entry for entry in config["publications"] if entry["publicationId"] == publication_id), None)
    if publication is None:
        raise ValueError(f"monitor {monitor_id} does not list publication {publication_id}")
    if config["mode"] != "live" or config["decisions"] != "cyclotron":
        return {"publicationId": publication_id, "status": "not-applicable", "reason": "the monitor is not live with decisions from the Cyclotron: its pass accepts nothing", "dryRun": True}
    if not publication["autoAccept"]["enabled"]:
        return {"publicationId": publication_id, "status": "not-applicable", "reason": "automatic acceptance is off for this publication", "dryRun": True}
    return auto_accept_pass(client, store, monitor_id, publication, now=now, dry_run=True)


class RouterStore(DynamoStore):
    """Adds the router's keys to the collector's store (see docs/monitoring-cloud.md).

    pk=MONITOR#<id>  sk=CONFIG#router        router config as data
                     sk=LOCK#router          lease for the router/feedback invocation
                     sk=ROUTE#<sourceId>#<rev>   dry-run receipt, jobs, decision receipt, per-publication delivery
                     sk=DELIV#<pub>#<referenceId> a Reference this router delivered (feedback source)
                     sk=FB#<requestId>       feedback receipt
                     sk=ROUTERUN#<startedAt>#<runId>  run receipt (30 days)
    The `routing` GSI also lists `ROUTING#<id>#dry-run-validated`, `...#decided` and `FEEDBACK#<id>#pending`.
    """

    def get_router_config(self, monitor_id):
        return self._get(monitor_id, ROUTER_CONFIG_SK)

    def get_any(self, monitor_id, sk):
        return self._get(monitor_id, sk)

    def put_any(self, monitor_id, record):
        self.table.put_item(Item=decimalize(record))

    def put_many(self, monitor_id, records):
        """Writes the records in one batched request (the caller hands over at most DynamoDB's 25); unprocessed items are sent again by the batch writer."""
        with self.table.batch_writer() as batch:
            for record in records:
                batch.put_item(Item=decimalize(record))

    def acquire_router_lock(self, monitor_id, owner, now, lease=LEASE_SECONDS, sk=ROUTER_LOCK_SK) -> bool:
        try:
            self._conditional_put({"pk": pk(monitor_id), "sk": sk, "owner": owner,
                                   "acquiredAt": _iso(now), "expiresAt": int(now + lease)},
                                  "attribute_not_exists(pk) OR expiresAt < :now", {":now": int(now)})
            return True
        except ConditionFailed:
            return False

    def release_router_lock(self, monitor_id, owner, sk=ROUTER_LOCK_SK):
        try:
            self.table.delete_item(Key={"pk": pk(monitor_id), "sk": sk},
                                   ConditionExpression="#o = :owner", ExpressionAttributeNames={"#o": "owner"},
                                   ExpressionAttributeValues={":owner": owner})
        except Exception as error:
            if getattr(error, "response", {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise

    def put_new(self, monitor_id, record) -> bool:
        try:
            self._conditional_put(decimalize(record), "attribute_not_exists(pk)")
            return True
        except ConditionFailed:
            return False

    def query_prefix(self, monitor_id, prefix) -> list[dict]:
        return [self._clean(item) for item in query_prefix(self.table, monitor_id, prefix)]

    def update_fields(self, monitor_id, sk, fields: dict):
        names = {f"#f{n}": key for n, key in enumerate(fields)}
        self.table.update_item(Key={"pk": pk(monitor_id), "sk": sk},
                               UpdateExpression="SET " + ", ".join(f"#f{n} = :v{n}" for n in range(len(fields))),
                               ExpressionAttributeNames=names,
                               ExpressionAttributeValues={f":v{n}": decimalize(value) for n, value in enumerate(fields.values())})

    def reopen_final(self, monitor_id, sk, reason) -> bool:
        """Remove `final` from a ROUTE row, only while its reason is still exactly `reason`; nothing else changes."""
        try:
            self.table.update_item(Key={"pk": pk(monitor_id), "sk": sk}, UpdateExpression="REMOVE #f",
                                   ConditionExpression="#f.#r = :r", ExpressionAttributeNames={"#f": "final", "#r": "reason"},
                                   ExpressionAttributeValues={":r": reason})
            return True
        except Exception as error:
            if getattr(error, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise

    def delete_any(self, monitor_id, sk):
        self.table.delete_item(Key={"pk": pk(monitor_id), "sk": sk})

    def due_job_pointers(self, monitor_id: str, now: float) -> list[dict]:
        """The pointers of the jobs whose next safety-net check is due at `now`, the longest overdue first: a range read of the `job-polls`
        partition of the sparse `routing` index up to now (all pages). The cost follows the jobs that are due, never the jobs that wait."""
        rows, start = [], {}
        while True:
            result = self.table.query(IndexName="routing", KeyConditionExpression="gsi1pk = :p AND gsi1sk <= :t",
                                      ExpressionAttributeValues={":p": gsi_partition(monitor_id, PARTITION_JOB_POLLS), ":t": f"{_iso(int(now))}#~"},
                                      ScanIndexForward=True, **start)
            rows.extend(self._clean(item) for item in result.get("Items", []))
            if not result.get("LastEvaluatedKey"):
                return rows
            start = {"ExclusiveStartKey": result["LastEvaluatedKey"]}

    def has_due_job(self, monitor_id: str, now: float) -> bool:
        """Whether any job of the monitor is due for a safety-net check at `now`: one read of at most one index row."""
        result = self.table.query(IndexName="routing", KeyConditionExpression="gsi1pk = :p AND gsi1sk <= :t",
                                  ExpressionAttributeValues={":p": gsi_partition(monitor_id, PARTITION_JOB_POLLS), ":t": f"{_iso(int(now))}#~"},
                                  ScanIndexForward=True, Limit=1)
        return bool(result.get("Items"))

    def query_partition(self, partition: str, since: str | None = None) -> list[dict]:
        """Every row of the partition, oldest first, from the sparse `routing` GSI (all pages). With `since` (an ISO time in the sort key's
        format) only the rows whose sort key is at or after it: a range read, so older rows are never read at all."""
        rows, start = [], {}
        condition, values = ("gsi1pk = :p", {":p": partition}) if since is None else (
            "gsi1pk = :p AND gsi1sk >= :since", {":p": partition, ":since": since})
        while True:
            result = self.table.query(IndexName="routing", KeyConditionExpression=condition,
                                      ExpressionAttributeValues=values, ScanIndexForward=True, **start)
            rows.extend(self._clean(item) for item in result.get("Items", []))
            if not result.get("LastEvaluatedKey"):
                return rows
            start = {"ExclusiveStartKey": result["LastEvaluatedKey"]}


def park_item_prefix(pub_id: str) -> str:
    return f"{PARK_PREFIX}{pub_id}#"


def park_item_sk(pub_id: str, source_id: str, revision: int) -> str:
    """One row per parked item: PARK#<pub>#<sourceId>#<rev>."""
    return f"{park_item_prefix(pub_id)}{source_id}#{revision:06d}"


def row_digest(row: dict) -> str:
    """A short fingerprint of a row's content, to tell whether a row changed since it was read."""
    return sha256(json.dumps(row, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def job_pointer_sk(job_id: str) -> str:
    return f"{JOB_POINTER_PREFIX}{job_id}"


def job_pointer(monitor_id: str, job_id: str, disc: dict, now: float, next_poll_at: float | None = None, backoffs: int = 0) -> dict:
    """The row that finds a job's route by key: no text, only where the route is. It expires with the receipts; a job is done long before.
    While the job waits for a decision it also says when the safety-net collect may next ask about it (`nextPollAt`) and carries the keys of the
    sparse `routing` index that sorts waiting jobs by that time, so the collect reads the overdue ones and never the whole partition. A settled
    job's pointer is written without them and leaves the index."""
    row = {"pk": pk(monitor_id), "sk": job_pointer_sk(job_id), "jobId": job_id, "routeSk": route_key(disc),
           "sourceId": disc["sourceId"], "revision": int(disc["revision"]), "ttl": int(now + RECEIPT_TTL_SECONDS)}
    if next_poll_at is not None:
        due = int(next_poll_at)
        row |= {"nextPollAt": due, "pollBackoffs": int(backoffs),
                "gsi1pk": gsi_partition(monitor_id, PARTITION_JOB_POLLS), "gsi1sk": f"{_iso(due)}#{job_id}"}
    return row


def job_open(job: dict) -> bool:
    """The job was posted and nothing has come of it: no checked receipt, and the lab has not ended it for a monitor that cannot re-post it."""
    return bool(job.get("jobId")) and not job.get("checked") and not job.get("ended")


def route_jobs(route: dict) -> list[dict]:
    return [route.get("combinedJob") or {}, *(route.get("jobs") or {}).values()]


def route_job_ids(route: dict) -> set[str]:
    """The ids of the jobs the route still waits for (posted, no receipt checked yet, not ended)."""
    return {job["jobId"] for job in route_jobs(route) if job_open(job)}


def index_route_jobs(store, monitor_id: str, disc: dict, route: dict, now: float) -> dict:
    """Make sure each job the route waits for has a pointer with its place in the due index: a missing pointer is written; one written before the
    due index existed gets its index keys; one that has them is left alone. A job not yet overdue is due when it will be, one already overdue now."""
    written = indexed = already = 0
    posted = {job["jobId"]: int(job.get("postedAt", 0)) for job in route_jobs(route) if job_open(job)}
    for job_id in sorted(posted):
        fresh = job_pointer(monitor_id, job_id, disc, now, max(now, posted[job_id] + DECISION_OVERDUE_SECONDS))
        if store.put_new(monitor_id, fresh):
            written += 1
        elif "gsi1pk" not in (store.get_any(monitor_id, job_pointer_sk(job_id)) or {}):
            store.put_any(monitor_id, fresh)
            indexed += 1
        else:
            already += 1
    return {"written": written, "indexed": indexed, "alreadyThere": already}


def backfill_job_pointers(store, monitor_id: str, now: float) -> dict:
    """One-off and idempotent: a pointer, with its place in the due index, for every job a route in the `collected` partition (the sparse `routing`
    GSI, an index) still waits for (see `index_route_jobs`). Run once per monitor after the release that adds the due index; a second run writes nothing."""
    total = {"written": 0, "indexed": 0, "alreadyThere": 0}
    for disc in store.query_partition(gsi_partition(monitor_id, PARTITION_COLLECTED)):
        for key, count in index_route_jobs(store, monitor_id, disc, store.get_any(monitor_id, route_key(disc)) or {}, now).items():
            total[key] += count
    return total


def gsi_partition(monitor_id: str, name: str) -> str:
    return f"ROUTING#{monitor_id}#{name}"


def set_routing(store, monitor_id: str, disc: dict, routing: str, partition: str | None) -> dict:
    """Write the discovery's routing; a None partition removes it from the GSI (final)."""
    updated = {k: v for k, v in disc.items() if k not in ("gsi1pk",)}
    updated["routing"] = routing
    if partition:
        updated["gsi1pk"] = gsi_partition(monitor_id, selected_lane(disc) or partition)
    else:
        updated.pop("gsi1sk", None)
    store.put_any(monitor_id, updated)
    return updated


def selected_lane(disc: dict) -> str | None:
    """The routing lane of a request made for one exact, already created Reference, or None for an ordinary discovery.

    An editor-selected email import (`email-references`) and a prediction request for a Reference created without a decision (`reference-predictions`,
    reference_prediction_queue.py) are both decided for every label, never start procedures, and retry in their own lane."""
    if disc.get("editorSelectedReference"):
        return "email-references"
    if is_prediction_request(disc):
        return PREDICTION_LANE
    return None


def route_key(disc: dict) -> str:
    return f"ROUTE#{disc['sourceId']}#{int(disc['revision']):06d}"


def new_route(monitor_id: str, disc: dict) -> dict:
    return {"pk": pk(monitor_id), "sk": route_key(disc), "sourceId": disc["sourceId"], "revision": int(disc["revision"]),
            "fingerprint": disc["fingerprint"], "itemId": item_id_for(monitor_id, disc["sourceId"])}


#: Stored on the Reference's curation card by the enrichment of an existing Reference: the text is automated and its completeness is not checked.
ENRICHMENT_NOTE = "Captured automatically when the Reference was added (Papyrus enrichment); completeness not independently checked."
BLOCKED_REASONS = frozenset({"blocked", "forbidden", "paywalled", "unsupported_media", "robots"})


def enrichment_state(capture: dict, copied: str | None) -> str:
    """The distinct state of an enrichment, so nobody reads one word for five different situations: ``enriched``; ``kept`` (a card already existed,
    a correction wins); ``oversized`` (the source is over the reader's size limit: final, no retry); ``blocked`` (the source refused or is not text: final);
    ``capture_failed`` (any other failure, with its reason on the card); ``copy_failed`` (the card could not be written)."""
    if (copied or "").startswith("failed"):
        return "copy_failed"
    if copied == "kept":
        return "kept"
    if capture.get("status") != "completed":
        reason = str(capture.get("reason") or "")
        return "oversized" if reason == "too_large" else "blocked" if reason in BLOCKED_REASONS else "capture_failed"
    return "enriched"


def short(error: Exception) -> str:
    return f"{type(error).__name__}: {str(error)[:300]}"


# --- AppSync access and delivery --------------------------------------------------------------------

def make_appsync_client(endpoint: str, tenant_id: str | None = None):
    os.environ.setdefault("PAPYRUS_GRAPHQL_AUTH", "iam")
    from .graphql_authoring import PapyrusGraphQLAuthoringClient
    from .graphql_http import iam_signed_graphql_headers
    return PapyrusGraphQLAuthoringClient(endpoint=endpoint, tenant_id=tenant_id,
                                         header_factory=lambda body: iam_signed_graphql_headers(endpoint, body))


def editorial_context_receipt(client, publication: dict) -> dict:
    """The publication's editorial context hash, or null with the reason (never fails the run)."""
    try:
        from .editorial_context import resolve_editorial_context
        pack = resolve_editorial_context(client, endpoint=publication["appsyncEndpoint"],
                                         publication_key=publication["corpusKey"])
        return {"contextHash": pack["contextHash"], "reason": None}
    except Exception as error:
        return {"contextHash": None, "reason": short(error)[:200]}


def source_name_for(source_url: str, source_type: str | None = None, name: str | None = None) -> str:
    """The name shown for a monitor's source. The name the monitor's config gives (`sourceName`) comes first. A feed is named for its host
    (`monitoring_feed.FEED_HOSTS`), and a source type that shares a host with another (Hugging Face papers and models) by its type; everything else by the
    host of its source URL."""
    if name:
        return name
    host = urlsplit(source_url).hostname
    if source_type == "feed" or (source_type is None and host in FEED_HOSTS):
        return FEED_HOSTS.get(host, SOURCE_TYPES["feed"]["name"])
    if source_type in SOURCE_TYPES:
        return SOURCE_TYPES[source_type]["name"]
    return next((source["name"] for source in SOURCE_TYPES.values() if source["host"] == host), "Monitor")


def lab_decision_records(client, publication: dict, decision: dict, config: dict, reference: dict, disc: dict) -> list[dict]:
    """The `relevance_decision_is` records for one lab decision, shaped by the same builder the sweep uses.

    The References tab builds its Suggestion row, Agree/Overrule and status from this relation. Any current
    decision relation for the Reference is superseded in the same batch (`current_relevance_decision`
    raises on two). The relation id derives from the decision id, so re-delivering the same decision finds
    it already current and writes nothing. Cost per item: one index query, then the builder's
    get-before-write on the node and relation (plus one get and one update per superseded relation).
    """
    from .relevance_decisions import RELEVANCE_RELATION, relevance_decision_records
    lineage_id = reference.get("lineageId") or reference["id"]
    current = [relation for relation in client.list_by_index("semanticRelationsBySubjectState", f"reference#{lineage_id}#current")
               if relation.get("predicate") == RELEVANCE_RELATION and relation.get("relationState") == "current"]
    if any(json.loads(relation.get("metadata") or "{}").get("decisionId") == decision["decisionId"] for relation in current):
        return []
    output = decision["output"]
    cyclotron = config["cyclotron"]
    confidence = decision.get("confidence")
    result = {"label": decision["label"], "version": decision["version"], "fingerprint": decision["fingerprint"],
              **({"confidence": float(confidence)} if confidence is not None else {})}   # GraphQL takes JSON floats
    lab_decision = {"decisionId": decision["decisionId"], "createdAt": decision.get("decidedAt"),
                    "classifiers": {output: result}, "review": {"selected": False}}
    labels = [publication["positiveLabel"], publication["negativeLabel"]]
    provenance = {"system": "cyclotron-lab", "accountId": cyclotron["accountId"], "runId": cyclotron["runId"],
                  "bindingRevision": cyclotron["bindingRevision"], "publicationId": publication["publicationId"],
                  "output": output, "decisionId": decision["decisionId"], "fingerprint": decision["fingerprint"],
                  "version": decision["version"], "labelSet": labels, "sourceId": disc["sourceId"]}
    return relevance_decision_records(
        reference, lab_decision, cyclotron_id=output, positive_label=publication["positiveLabel"],
        now=decision.get("decidedAt") or disc["observedAt"], current_relations=current, labels=labels,
        review_control="thumbs", provenance=provenance)


def deliver_reference(client, publication: dict, disc: dict, decision: dict, config: dict) -> dict:
    """The existing ReferenceIntake: pending Reference + provenance Message recording how it was chosen."""
    validate_email_discovery_scope(disc, config)
    from .monitoring_intake import ReferenceIntake, listing_for
    source_url = str(disc.get("sourceUrl") or "")
    monitor = Monitor(str(disc.get("monitorId") or "hn"), publication["corpusKey"], publication["corpusId"],
                      publication["appsyncEndpoint"], Path("/nonexistent"), source_url=source_url,
                      source_name="Email submission" if disc.get("sourceType") == "email" else source_name_for(source_url, disc.get("sourceType"), disc.get("sourceName")))
    item = SourceItem(str(disc["sourceId"]), disc["title"], disc["canonicalUrl"], disc["sourceItemUrl"],
                      disc.get("sourcePublishedAt"), disc.get("mediaType") or "text/html", tuple(disc.get("aliases") or ()),
                      disc.get("details") or None)
    if item.fingerprint != disc["fingerprint"]:
        raise ItemInvalid("stored fingerprint does not match the discovery")
    if config.get("decisions") == "direct":
        chosen = {"kind": "monitor rule", "system": "direct", "decisionId": decision["decisionId"],
                  "output": decision["output"], "label": decision["label"],
                  "rule": config.get("rule") or "every collected item goes to every configured publication"}
    else:
        chosen = {"kind": "machine decision", "system": "cyclotron", "decisionId": decision["decisionId"],
                  "output": decision["output"], "label": decision["label"],
                  "fingerprint": decision["fingerprint"], "version": decision["version"],
                  "accountId": config["cyclotron"]["accountId"], "runId": config["cyclotron"]["runId"],
                  "bindingRevision": config["cyclotron"]["bindingRevision"]}
    provenance = {**monitor.binding, "sourceId": item.source_id, "sourceItemUrl": item.source_item_url,
                  "fingerprint": item.fingerprint, "observedAt": disc["observedAt"], "revision": int(disc["revision"]),
                  "machineDecision": chosen, **({"details": disc["details"]} if disc.get("details") else {})}
    if disc.get("sourceType") == "email":
        provenance["emailSubmission"] = disc["emailProvenance"]
        provenance["sectionHandoff"] = "pending-reference-site-sweep"
    intake = ReferenceIntake(client, monitor, auth_mode="iam", listing=listing_for(client), tenant_id=publication.get("tenantId"))   # the run's deliveries share one read of the table
    if config.get("decisions") == "direct":
        return intake(item, provenance)   # the monitor's own rule: no machine decision, so no decision relation
    delivered = intake(item, provenance, lambda reference: lab_decision_records(client, publication, decision, config, reference, disc),
                       reference_id=(disc.get("editorSelectedReference") or {}).get("referenceId"))
    record_original_prediction(client, publication, decision, delivered["referenceId"], disc)
    return delivered


def record_original_prediction(client, publication: dict, decision: dict, reference_id: str, disc: dict) -> None:
    """Write the Cyclotron's first prediction onto the Reference itself, where the References page's Predictions index reads it.

    P(accept) is the confidence of the include label, or 1 - the confidence of the exclude label. It is written once: a Reference that
    already has a prediction keeps it (a later decision, a vote, a re-delivery change nothing here), so a redelivery writes nothing.
    """
    from .reference_feed_keys import original_prediction_fields
    current = client.get_record("Reference", reference_id)
    if not current:
        return
    fields = original_prediction_fields(current, label=decision["label"], positive_label=publication["positiveLabel"],
                                        confidence=decision.get("confidence"), decided_at=decision.get("decidedAt") or disc["observedAt"])
    if fields:
        client.update_record("Reference", {"id": reference_id, **fields})


def record_reference_prediction(client, publication: dict, disc: dict, decision: dict, config: dict) -> dict:
    """The recording half of `deliver_reference`, for a Reference that already exists (reference_prediction_queue.py).

    The same two builders `deliver_reference` uses write the decision: `lab_decision_records` (the `relevance_decision_is` relation, shaped by the
    sweep's builder, superseding any current one) and `record_original_prediction` (predictedAcceptProbability, predictionDecidedAt, predictionSortKey
    and the feed keys on the Reference row). It creates no Reference, changes no curation, attaches nothing and sends nothing back to the Cyclotron.
    A retry after a partial write finishes the rest: the relation is skipped when its decision id is already current, and the row's first prediction
    is never rewritten."""
    from .records import apply_record_changes, build_record_changes
    request = disc["predictFor"]
    reference = client.get_record("Reference", request["referenceId"])
    if not reference or reference.get("corpusId") != publication["corpusId"] or reference.get("sourceUri") != disc["canonicalUrl"]:
        raise ItemInvalid("the Reference is missing or does not match the prediction request")
    records = lab_decision_records(client, publication, decision, config, reference, disc)
    if records:
        apply_record_changes(client, build_record_changes(client, records))
    if reference.get("predictionDecidedAt") and not has_real_prediction(reference):
        client.update_record("Reference", {"id": reference["id"], "predictionDecidedAt": None})   # a time with no number would block the first prediction
    record_original_prediction(client, publication, decision, reference["id"], disc)
    return {"referenceId": reference["id"], "referenceLineageId": reference.get("lineageId") or reference["id"]}


# --- the run ----------------------------------------------------------------------------------------

class Router:
    def __init__(self, store, config: dict, *, monitor_id="hn", now: float, run_id: str,
                 cyclotron: CyclotronClient | None, appsync: Callable[[str], Any], deliver=deliver_reference,
                 context_receipt=editorial_context_receipt, time_left: Callable[[], float] = lambda: 1e9,
                 start_procedure: Callable[[dict], None] | None = None, cognito=None, rung_job_ids=(),
                 enricher: Enricher | None = None, max_decisions: int | None = None, hold_override: bool = False,
                 previewer: Callable[..., Any] | None = None, story_transport: Callable | None = None,
                 story_drafter: Callable[..., dict] = draft_publication_stories, embedding_key: str | None = None,
                 suggest_queue: tuple[Any, str] | None = None, predict=None, story_queue: tuple[Any, str] | None = None,
                 story_planner: Callable[..., dict] = plan_publication_stories, monitor_stories_spend: Any = None, cluster_context: Any = None,
                 start_story_leads: Callable[[str], None] | None = None):
        self.start_story_leads = start_story_leads   # starts the story leads task of one publication in an invocation of its own; None: a run by hand or a test starts none
        self.cluster_context = cluster_context   # topic_context_text.ClusterContext: each publication's cluster context for an item; None sends no context field
        self.monitor_stories_spend = monitor_stories_spend   # the spend brake and ledger of the monitor-stories task (monitor_stories_spend.py); None: no paid work starts
        self.story_queue = story_queue   # (SQS client, queue URL) of the story queue (ideas/story_plan.py); None: the daily task drafts in this process, as it did before the queue
        self.story_planner = story_planner
        self.predict = predict or record_reference_prediction   # records one decision on a Reference that already exists (reference_prediction_queue.py)
        self.suggest_queue = suggest_queue   # (SQS client, queue URL) of the one-check-per-Reference suggestion queue (reference_suggest_once.py); None: no checks are queued
        self.embedding_key = embedding_key   # the OpenAI key the vector pass embeds with (monitoring_vectors.py); held in memory only
        self.story_transport, self.story_drafter = story_transport, story_drafter   # the model transport and the per-publication drafting of the daily monitor-stories task
        self.store, self.config, self.monitor_id, self.now, self.run_id = store, config, monitor_id, now, run_id
        self.rung = {j for j in rung_job_ids if j}   # jobs a Decision Ready doorbell named: asked about despite their backoff
        self._fresh: set = set()     # jobs posted by this run: checked at once, their wait starts with the next run
        self._still_running: set = set()   # jobs the lab was asked about this run and has not finished: their next check is pushed out once the route is done
        self._postponed: set = set()       # jobs whose wait already grew this run: one growth per run
        self._pointers: dict = {}          # job id -> its pointer row as read or written this run (None: none exists)
        self._ended_jobs: dict = {}        # job id -> the code the lab ended it with, learned this run: its other bindings are not asked again
        self._persisted: dict = {}         # route sk -> digest of the row as last read or written: an unchanged route is not written again
        self._lab_state = None
        self.start_procedure = start_procedure
        self.cognito = cognito
        self.previewer = previewer   # reference_images.attach_preview in the Lambda; None leaves new References without a preview
        self.enricher = enricher     # item enrichment (capture, summary, GROBID) before the decision; None leaves items as discovered
        self._enriched: dict = {}
        self.cyclotron, self.appsync_factory, self.deliver = cyclotron, appsync, deliver
        self.context_receipt, self.time_left = context_receipt, time_left
        self._clients: dict = {}
        self._contexts: dict = {}
        self.publications = {p["publicationId"]: p for p in config["publications"]}
        self.active_publications = None
        self.nowait = False        # live Cyclotron sweeps post and check once; the collect window does the waiting
        self.post_allowed = True   # the collector sets this False: it never sends a new POST
        self.pointers = True       # redecide() sets this False: its jobs get no Decision Ready pointer
        self.settle_only = config.get("decisions") == "hold"   # a held monitor: its jobs are settled and nothing is ever posted, so a job the lab ended cannot be re-posted
        self.holding = config.get("decisions") == "hold" or (config.get("holdDecisions") is True and not hold_override)   # CONFIG#router holdDecisions: no decide POST; enrichment, polling and feedback still run. hold_override (event holdOverride=false) lifts it for this invocation only
        self.max_decisions, self.posted, self.capped = max_decisions, [], False   # canary: at most max_decisions new decide POSTs this run (combined or per publication); `posted` is what was sent
        self.combined_unavailable = False   # a 404 from POST /machine/decisions, remembered for the run
        self._prefetched_references: dict[tuple[str, str], dict | None] = {}   # (publicationId, referenceId) -> row read in a batch of 25
        self._prefetched_relations: dict[tuple[str, str], list] = {}
        self.counts = {"examined": 0, "dryRunValidated": 0, "decided": 0, "delivered": 0, "routed": 0,
                       "refused": 0, "uncertain": 0, "undecided": 0, "awaiting": 0, "error": 0, "backedOff": 0, "deliveryFailed": 0, "skippedNotReady": 0,
                       "parked": 0, "backfilled": 0, "proceduresStarted": 0, "procedureStartFailed": 0,
                       "procedureNotTriggered": 0, "procedureSkipped": 0, "procedureDeferred": 0, "procedureRetried": 0, "procedureSettleRequested": 0,
                       "procedureUnreadableFlagged": 0, "procedureUnreadableFlagFailed": 0,
                       "enriched": 0, "enrichmentWaiting": 0, "curationCopied": 0, "curationCopyFailed": 0, "shortBodies": 0,
                       "predicted": 0, "predictionFailed": 0, "predictionSkipped": 0, "predictionsWaiting": 0,
                       "referencesEnriched": 0, "enrichmentFailed": 0, "videosNeedLocalRun": 0}
        self._parks: dict = {}
        self._automation_rows: dict = {}
        self.pause = time.sleep
        self._unreadable_flags_cleared: set = set()

    # lab backoff ------------------------------------------------------------------------------------

    def lab_backoff_until(self) -> int:
        if self._lab_state is None:
            self._lab_state = self.store.get_any(self.monitor_id, LAB_BACKOFF_SK) or {}
            if self._lab_state.get("status") == 429 and not self._lab_state.get("retryAfter"):
                # an old pause caused by the API Gateway throttle, which is not the lab asking for one: clear it
                self.store.delete_any(self.monitor_id, LAB_BACKOFF_SK)
                self._lab_state = {}
        return int(self._lab_state.get("until", 0))

    def lab_paused(self) -> bool:
        """True while the lab asked this monitor to wait (a 429/503 earlier): no run calls the lab until then."""
        return self.cyclotron is not None and self.config["mode"] == "live" and self.lab_backoff_until() > self.now

    def paused_result(self) -> dict:
        return {"status": "stopped", "stoppedBy": "lab_backoff", "errors": [],
                "waitingForClassifier": []}

    def settle_lab_backoff(self) -> int | None:
        """After the run: a 429/503 sets `until` (Retry-After, else exponential on consecutive refused runs); a run the
        lab answered cleanly clears it. Returns the pause's end when one is in force."""
        client = self.cyclotron
        if client is None:
            return None
        refused = getattr(client, "rate_limited", None)
        if refused:
            strikes = int((self.store.get_any(self.monitor_id, LAB_BACKOFF_SK) or {}).get("strikes", 0)) + 1
            after = refused.get("retryAfter")
            wait = min(after, LAB_RETRY_AFTER_MAX) if after else min(LAB_BACKOFF_FIRST * 2 ** min(strikes - 1, 32), LAB_BACKOFF_MAX)
            until = int(self.now + wait)
            self.store.put_any(self.monitor_id, {"pk": pk(self.monitor_id), "sk": LAB_BACKOFF_SK, "until": until,
                                                 "strikes": strikes, "status": refused["status"],
                                                 "retryAfter": after, "at": _iso(self.now)})
            return until
        if getattr(client, "answered", 0) and self.lab_backoff_until():
            self.store.delete_any(self.monitor_id, LAB_BACKOFF_SK)
            return None
        return self.lab_backoff_until() if self.lab_backoff_until() > self.now else None

    # per-job backoff --------------------------------------------------------------------------------

    def pointer(self, job_id: str) -> dict | None:
        if job_id not in self._pointers:
            self._pointers[job_id] = self.store.get_any(self.monitor_id, job_pointer_sk(job_id))
        return self._pointers[job_id]

    def job_due(self, job: dict) -> bool:
        """The lab is asked about a job when its bell rang, when this run just posted it, or when it is overdue (its pointer's `nextPollAt` has
        passed). A job with no pointer yet (posted before pointers, not yet backfilled) is asked about; the pointer is written when it is not done."""
        job_id = job.get("jobId")
        if job_id in self.rung or job_id in self._fresh:
            return True
        pointer = self.pointer(job_id)
        return pointer is None or int(pointer.get("nextPollAt", 0)) <= self.now

    def ask_gate(self, job: dict):
        """Before the lab is asked about a recorded job: JobRunning while it waits out its backoff (no call), JobGivenUp once it has run past
        DECISION_GIVE_UP_SECONDS without a bell. A rung job is always asked: the bell says the decision is there, however late."""
        if not self.job_due(job):
            raise JobRunning()
        if job.get("jobId") not in self.rung and self.now - int(job.get("postedAt", self.now)) >= DECISION_GIVE_UP_SECONDS:
            raise JobGivenUp(f"the lab did not decide job {job.get('jobId')} within {DECISION_GIVE_UP_SECONDS // 86400} days of posting; "
                             "no longer asked (a later Decision Ready bell still delivers it)")

    def postpone(self, job_id: str, disc: dict):
        """The lab answered 'not done': the job's next safety-net check waits POLL_BACKOFF_FIRST * 2**n seconds (n = checks so far), up to
        POLL_BACKOFF_MAX. Only the small pointer row is written (and its index entry moves), never the route."""
        self.rung.discard(job_id)   # a doorbell buys one check, not a standing bypass
        if job_id in self._fresh or job_id in self._postponed:
            return
        checks = int((self.pointer(job_id) or {}).get("pollBackoffs", 0))
        due = int(self.now + min(POLL_BACKOFF_FIRST * 2 ** min(checks, 32), POLL_BACKOFF_MAX))
        self._pointers[job_id] = job_pointer(self.monitor_id, job_id, disc, self.now, due, checks + 1)
        self.store.put_any(self.monitor_id, self._pointers[job_id])
        self._postponed.add(job_id)

    def clear_poll(self, job_id: str, disc: dict):
        """The route no longer waits for the job: its pointer stays (a late bell answers `settled`) but leaves the due index."""
        if "gsi1pk" in (self.pointer(job_id) or {}):
            self._pointers[job_id] = job_pointer(self.monitor_id, job_id, disc, self.now)
            self.store.put_any(self.monitor_id, self._pointers[job_id])

    def settle_pointers(self, disc: dict, route: dict, before: set, fresh_before: set):
        """After a route was worked on: jobs it stopped waiting for leave the due index; jobs the lab said are not done move out in it."""
        open_now = route_job_ids(route) if not route.get("final") else set()   # a finished route is no longer in the collected partition: nothing asks about its jobs
        for job_id in (before | (self._fresh - fresh_before)) - open_now:
            self.clear_poll(job_id, disc)
        for job_id in open_now & self._still_running:
            self.postpone(job_id, disc)
        self._still_running -= open_now

    @staticmethod
    def job_done(job: dict):
        job.pop("nextPollAt", None)
        job.pop("pollBackoffs", None)

    def client(self, publication: dict):
        endpoint = publication["appsyncEndpoint"]
        if endpoint not in self._clients:
            # A backend whose editorial records (sections, doctrine, stories) are stamped with a tenant is written and read as that tenant: the editorial check
            # refuses a record whose tenant differs from the client's. Only publications that name one pass it; the other factories take the endpoint alone.
            tenant = publication.get("tenantId")
            self._clients[endpoint] = self.appsync_factory(endpoint, tenant) if tenant else self.appsync_factory(endpoint)
        return self._clients[endpoint]

    def context_for(self, publication: dict) -> dict:
        key = publication["publicationId"]
        if key not in self._contexts:
            try:
                self._contexts[key] = self.context_receipt(self.client(publication), publication)
            except Exception as error:
                self._contexts[key] = {"contextHash": None, "reason": short(error)[:200]}
        return self._contexts[key]

    def get_route(self, disc: dict) -> dict:
        row = self.store.get_any(self.monitor_id, route_key(disc))
        if row is None:
            return new_route(self.monitor_id, disc)
        self._persisted[row["sk"]] = row_digest(row)
        return row

    def save(self, route: dict, force: bool = False):
        """Writes the route unless it is the row as it was read or last written: a poll that learned nothing costs no write (a route is about 36 KB,
        so a write is 36 write units). The comparison is a digest, never a copy. `force` is for the writes that record a job BEFORE it is sent."""
        digest = row_digest(route)
        if not force and self._persisted.get(route["sk"]) == digest:
            return
        self.store.put_any(self.monitor_id, route)
        self._persisted[route["sk"]] = digest

    def point_at(self, job_id: str, disc: dict):
        """After the route records the job: the pointer a Decision Ready doorbell finds the route by, and the safety-net collect finds an overdue
        job by (due DECISION_OVERDUE_SECONDS after it was posted). Written second, so a job is never lost to it."""
        if not self.pointers:
            return   # a redecision's job is settled by the call that posted it; no bell or safety-net collect may hand it to the story's own route
        self._pointers[job_id] = job_pointer(self.monitor_id, job_id, disc, self.now, self.now + DECISION_OVERDUE_SECONDS)
        self.store.put_any(self.monitor_id, self._pointers[job_id])

    @contextlib.contextmanager
    def route_claim(self, disc: dict):
        """Yields True while this invocation is the only writer of the route. The route pass, the collector and a doorbell each take the claim
        around `live`, so a bell can deliver one route while a pass holds the router lock for minutes, and neither overwrites the other's save."""
        if self.config["mode"] != "live" or self.config.get("cyclotron") is None:
            yield True
            return
        sk = ROUTE_CLAIM_PREFIX + route_key(disc)
        if not self.store.acquire_router_lock(self.monitor_id, self.run_id, self.now, lease=ROUTE_CLAIM_SECONDS, sk=sk):
            yield False
            return
        try:
            yield True
        finally:
            self.store.release_router_lock(self.monitor_id, self.run_id, sk=sk)

    def claimed_live(self, disc: dict):
        """`live` under the route's claim; a route someone else is working on stays awaiting for the next look."""
        with self.route_claim(disc) as held:
            return self.live(disc) if held else AWAITING

    def deliver_job(self, job_id: str) -> dict:
        """A Decision Ready doorbell: find the one route that holds the job by its pointer (a key read, never a scan) and run `live` on it, polling
        the lab once. Posts nothing and takes no pass-wide lock. A job nobody points at (a held web or papers monitor's, or one this monitor
        does not own) and a job whose route no longer waits for it are left alone."""
        if self.config["mode"] != "live" or self.config.get("cyclotron") is None:
            return {"status": "ignored", "reason": "not a live Cyclotron monitor"}
        if self.lab_paused():
            return {"status": "lab_backoff"}
        pointer = self.store.get_any(self.monitor_id, job_pointer_sk(job_id))
        disc = pointer and self.store.get_any(self.monitor_id, f"DISC#{pointer['sourceId']}#{int(pointer['revision']):06d}")
        if not disc:
            return {"status": "unknown_job"}
        if job_id not in route_job_ids(self.store.get_any(self.monitor_id, pointer["routeSk"]) or {}):
            return {"status": "settled"}   # a duplicate bell, or a job the route dropped: nothing waits for it
        self.nowait, self.post_allowed = True, False
        self.rung.add(job_id)
        request_meter.add_units(1)
        with self.route_claim(disc) as held:
            if not held:
                return {"status": "busy"}
            try:
                outcome = self.live(disc)
            except StopSweep as stop:
                return {"status": "stopped", "stoppedBy": stop.code}
        return {"status": "awaiting" if outcome == AWAITING else "checked"}

    # candidates -----------------------------------------------------------------------------------

    def post_since(self) -> str | None:
        """The oldest observation time the router posts for (`postSinceHours`), in the `routing` sort key's ISO format, or None for no bound."""
        hours = self.config.get("postSinceHours")
        return _iso(int(self.now - hours * 3600)) if hours else None

    def candidates(self) -> list[dict]:
        mode = self.config["mode"]
        since = self.post_since()

        def part(name, bounded=True):
            return self.store.query_partition(gsi_partition(self.monitor_id, name), **({"since": since} if bounded and since else {}))

        if mode == "dry-run":
            return part(PARTITION_COLLECTED)
        # The decided partition is never bounded: its items were decided already and only deliver References (no Cyclotron post).
        decided = [d for d in part(PARTITION_DECIDED, bounded=False)
                   if (self.get_route(d).get("nextAttemptAt") or 0) <= self.now]
        fresh = sorted((d for d in part(PARTITION_COLLECTED) + part(PARTITION_DRY_RUN)
                        if (self.get_route(d).get("nextAttemptAt") or 0) <= self.now), key=lambda d: d["gsi1sk"])
        return decided + fresh

    def selected_references(self, source_ids=None) -> dict:
        """Only requests for one exact, already created Reference: editor-imported email candidates and prediction requests for References
        created without a decision. Never sweeps receipt discoveries, feedback or procedures."""
        if self.lab_paused():
            return {"status": "stopped", "stoppedBy": "lab_backoff"}
        if source_ids is not None:
            if (not isinstance(source_ids, list) or not 1 <= len(source_ids) <= 20
                    or any(not isinstance(s, str) or not re.fullmatch(r"[a-f0-9]{64}", s) for s in source_ids)):
                raise ValueError("Provide 1 to 20 exact selected source ids")
            candidates = [self.store.get_any(self.monitor_id, f"DISC#{source}#000001") for source in dict.fromkeys(source_ids)]
        else:
            since = self.post_since()   # postSinceHours bounds the prediction requests; an editor's email import is never bounded
            candidates = (self.store.query_partition(gsi_partition(self.monitor_id, "email-references"))
                          + self.store.query_partition(gsi_partition(self.monitor_id, PREDICTION_LANE), **({"since": since} if since else {})))
        errors: list = []
        request_meter.add_units(len(candidates))
        for index, disc in enumerate(candidates):
            if index % PREFETCH_WINDOW == 0:
                self.prefetch_prediction_reads([d for d in candidates[index:index + PREFETCH_WINDOW] if d])
            lane = selected_lane(disc) if disc else None
            if (not lane or disc.get("gsi1pk") != gsi_partition(self.monitor_id, lane)
                    or disc.get("sourceType") != ("email" if lane == "email-references" else PREDICTION_SOURCE)):
                continue
            if self.time_left() < MIN_REMAINING_SECONDS:
                break
            if (self.get_route(disc).get("nextAttemptAt") or 0) > self.now:
                continue
            if lane == PREDICTION_LANE and (self.config["mode"] != "live" or self.config["decisions"] != "cyclotron"):
                self.counts["predictionsWaiting"] += 1   # no Cyclotron decides for this monitor now: the request keeps its place
                continue
            try:
                (self.live if self.config["mode"] == "live" else self.dry_run)(disc)
            except StopSweep as error:
                return {"status": "stopped", "stoppedBy": str(error)[:200]}
            except Exception as error:   # noqa: BLE001 - one request must not hide the rest; it stays in its lane and is reported
                errors.append({"sourceId": disc.get("sourceId"), "message": short(error)})
                self.counts["error"] += 1
                print(json.dumps({"referencePrediction": "failed", "sourceId": disc.get("sourceId"), "reason": short(error)}))
        return {"status": "partial" if errors else "completed", "errors": errors}

    # enrichment -------------------------------------------------------------------------------------

    def cluster_contexts_for(self, disc: dict, publications: list[dict]) -> dict:
        """`{context_<publicationId>: text}` for the publications that read cluster context (config `cyclotron.contextPublications`); `{}` when none does, the item has no
        summary to place, or a site has no stored analysis. The item's summary is embedded once for every site."""
        wanted = [p["publicationId"] for p in publications if p["publicationId"] in (self.config["cyclotron"].get("contextPublications") or ())]
        if not wanted:
            return {}
        if self.cluster_context is None:
            from .topic_context_text import lambda_cluster_context

            try:
                self.cluster_context = lambda_cluster_context(self.config)
            except ValueError as error:
                raise StopSweep("cluster_context_unavailable", str(error)) from None
        values = build_item(disc, self.inputs_for(disc))["values"]
        return self.cluster_context.contexts(values.get("summary") or values["title"], wanted)

    def inputs_for(self, disc: dict) -> dict | None:
        """`{summary, body}` the item's finished enrichment gives the decision, or None (no enricher, or not enriched).
        Never runs an enrichment."""
        if self.enricher is None:
            return None
        key = (disc["sourceId"], int(disc["revision"]))
        if key not in self._enriched:
            row = self.store.get_any(self.monitor_id, enrich_sk(disc))
            if not row or not row.get("final"):
                return None
            self._enriched[key] = decision_inputs(row, self.enricher.texts)
        return self._enriched[key]

    def enrichment_for(self, disc: dict, route: dict) -> dict | None:
        """Enrich the item once, before anything is posted. Returns its decision inputs, or None when enrichment is off or the item
        was posted before it existed. Raises EnrichmentPending while an attempt is waiting to be retried or this run is out of time:
        the item is simply picked up again next run (enrichment is attempted, then the decision proceeds with whatever exists)."""
        if self.enricher is None or self.config["mode"] != "live" or (is_prediction_request(disc) and not wants_enrichment(disc)):
            return None   # a prediction request queued before enrichment existed decides on the Reference's title and address alone (reference_prediction_queue.py)
        if (route.get("enrichment") or {}).get("status") == "skipped":
            return None   # enrich_created_reference decided not to enrich this Reference (a person's text stands): decide on what exists
        if self.inputs_for(disc) is not None:
            return self.inputs_for(disc)
        if (route.get("combinedJob") or {}).get("requestId") or route.get("jobs"):
            return None   # already posted unenriched: the lab holds that text; do not change what it decided on
        if not self.post_allowed:
            raise EnrichmentPending()   # the collector never starts new work for an item
        sk = enrich_sk(disc)
        row = self.store.get_any(self.monitor_id, sk) or new_row(self.monitor_id, disc)
        if int(row.get("nextAttemptAt") or 0) > self.now or self.time_left() < MIN_REMAINING_SECONDS:
            self.counts["enrichmentWaiting"] += 1
            raise EnrichmentPending()
        row = enrich_item(row, disc, self.monitor_id, self.enricher, datetime.fromtimestamp(self.now, timezone.utc))
        self.store.put_any(self.monitor_id, row)
        if not row.get("final"):
            self.counts["enrichmentWaiting"] += 1
            raise EnrichmentPending()
        self.counts["enriched"] += 1
        inputs = self.inputs_for(disc)
        body_length = len((inputs or {}).get("body") or "")
        self.counts["shortBodies"] += 0 < body_length < SHORT_BODY_CHARACTERS   # a statistic, not a gate
        return inputs

    def enrich_created_reference(self, publication: dict, disc: dict, route: dict) -> dict:
        """Enrich a Reference that already exists, once, before its prediction (reference_prediction_queue.py, `predictFor.enrich`).

        The same stages a monitor's item gets (`enrichment_for`: capture, summary, GROBID where configured) run on the request's address, then the
        existing `copy_curation` writes the result onto the EXISTING Reference, and its link preview is attached. The outcome is kept on the ROUTE
        row (`enrichment`), so a retry never repeats it, and a failure is recorded there, on the Reference's curation card (`capture_failed` with its
        reason) and in the log; it never blocks the prediction. Raises EnrichmentPending while an attempt waits to be retried: the request keeps its
        place in the lane. A video is also checked for the local runners' index (`needsLocalRun`): the cloud cannot read its picture or transcript."""
        if route.get("enrichment"):
            return route["enrichment"]
        reference_id = disc["predictFor"]["referenceId"]
        outcome: dict[str, Any] = {"referenceId": reference_id}
        client = self.client(publication)
        reference = client.get_record("Reference", reference_id)
        if (not reference or reference.get("corpusId") != publication["corpusId"] or reference.get("sourceUri") != disc["canonicalUrl"]
                or reference.get("versionState", "current") != "current" or reference.get("curationStatus") == "archived"):
            outcome.update(status="skipped", reason="reference_unavailable", state="unavailable")   # prediction_needed finishes the request with its own reason
            route["enrichment"] = outcome
            self.save(route)
            return outcome
        if reference.get("captureState") == "full":   # a person (or an earlier capture) supplied the text: it is never replaced
            outcome.update(status="skipped", reason="already_captured", state="already_captured")
            route["enrichment"] = outcome
            self.save(route)
            return outcome
        if self.enricher is None or self.config["mode"] != "live":
            outcome.update(status="skipped", reason="enrichment_not_configured", state="not_run")   # the router has no bucket here: say so, and decide as before
        else:
            self.enrichment_for(disc, route)   # raises EnrichmentPending: retried by the next run, with the row's own backoff
            row = self.store.get_any(self.monitor_id, enrich_sk(disc)) or {}
            outcome.update(status=row.get("status") or "unknown", attempts=row.get("attempts"))
            copied = self.copy_curation(publication, disc, {"referenceId": reference_id}, note=ENRICHMENT_NOTE)
            outcome["curationCopy"] = copied
            capture = (row.get("curation") or {}).get("capture") or {}
            outcome["state"] = enrichment_state(capture, copied)
            self.attach_preview(publication, disc, {"referenceId": reference_id})   # never raises
            failure = (copied or "").startswith("failed") or row.get("status") == "capture_failed"
            if failure:
                outcome["failed"] = (copied if (copied or "").startswith("failed") else str(capture.get("reason") or "capture_failed"))[:300]
                self.counts["enrichmentFailed"] += 1
                print(json.dumps({"referenceEnrichment": "failed", "referenceId": reference_id, "reason": outcome["failed"],
                                  "publicationId": publication["publicationId"]}))
            else:
                self.counts["referencesEnriched"] += 1
        try:
            outcome.update(self.local_run_check(client, reference_id))
        except Exception as error:  # noqa: BLE001 - the index check is bookkeeping; the enrichment above stands
            outcome["localRunCheck"] = f"failed: {short(error)}"
        route["enrichment"] = outcome
        self.save(route)
        return outcome

    def local_run_check(self, client, reference_id: str) -> dict:
        """Make the Reference's stored capture state agree with what it now holds (`sync_capture_state`): a state/index inconsistency is repaired and
        reported (`stateRepaired`), never left. A video the cloud could not fully capture must be in the content-needed index the local runners read
        (`captureState` thin or none, with its `contentNeededKey`); it is reported as `needsLocalRun`."""
        from .reference_capture_state import normalize_capture_state, sync_capture_state
        from .reference_medium import MEDIUM_VIDEO, medium_of
        reference = client.get_record("Reference", reference_id)
        if not reference:
            return {}
        found: dict = {}
        before = (reference.get("captureState"), reference.get("contentNeededKey"))
        sync_capture_state(client, reference)   # updates `reference` in place when it writes
        if (reference.get("captureState"), reference.get("contentNeededKey")) != before:
            found["stateRepaired"] = True
        if medium_of(reference.get("sourceUri")) != MEDIUM_VIDEO:
            return found
        self.counts["videosNeedLocalRun"] += 1   # the cloud never fetches a video platform's thumbnail or transcript
        return {**found, "needsLocalRun": True, "captureState": normalize_capture_state(reference.get("captureState")),
                "hasThumbnail": bool(reference.get("thumbnailPath"))}

    def copy_curation(self, publication: dict, disc: dict, result: dict, note: str | None = None) -> str | None:
        """Give the delivered Reference the item's curation (the card and bodies the editor sees). Never fails the delivery: a
        Reference without it is filled in by the post-delivery curation procedure."""
        if self.enricher is None:
            return None
        row = self.store.get_any(self.monitor_id, enrich_sk(disc))
        if not row or not row.get("final"):
            return None
        try:
            client = self.client(publication)
            reference = client.get_record("Reference", result["referenceId"])
            outcome = copy_curation(client, reference, row, self.enricher.texts, datetime.fromtimestamp(self.now, timezone.utc), note=note)
        except Exception as error:
            self.counts["curationCopyFailed"] += 1
            return f"failed: {short(error)}"
        self.counts["curationCopied"] += outcome == "copied"
        return outcome

    # dry-run ----------------------------------------------------------------------------------------

    def dry_run(self, disc: dict):
        original_active = self.active_publications
        try:
            self._dry_run_scoped(disc)
        finally:
            self.active_publications = original_active

    def _dry_run_scoped(self, disc: dict):
        route = self.get_route(disc)
        try:
            validate_email_discovery_scope(disc, self.config)
            if is_prediction_request(disc):
                self.active_publications = [p for p in self.config["publications"] if p["publicationId"] == disc["predictFor"]["publicationId"]]
            if disc.get("sourceType") == "email":
                self.active_publications = self.authorized_email_publications(disc)
                if not self.active_publications:
                    return self.finish(disc, route, "refused", "email destination no longer permits this publication")
        except ItemInvalid as error:
            return self.finish(disc, route, "error", str(error))
        requests = {}
        for publication in (self.active_publications or self.config["publications"]):
            if self.config["decisions"] == "hold":
                requests[publication["publicationId"]] = {"held": True}
                continue
            if self.config["decisions"] == "direct":
                try:
                    self.check_rule(disc)
                    requests[publication["publicationId"]] = {"direct": True, "wouldDeliver": True}
                except ItemExcluded as excluded:
                    requests[publication["publicationId"]] = {"direct": True, "wouldDeliver": False, "reason": str(excluded)}
                continue
            try:
                built = build_decide_request(self.config, publication, disc, enrichment=self.inputs_for(disc))
            except (ItemInvalid, ValueError) as error:
                return self.finish(disc, route, "error", f"invalid request: {error}")
            requests[publication["publicationId"]] = {
                "path": built["path"], "requestId": built["body"]["requestId"], "bytes": len(json.dumps(built["body"], separators=(",", ":"))),
                "body": built["body"]}
        active = self.active_publications or self.config["publications"]
        contexts = {p["publicationId"]: self.context_for(p) for p in active}
        previous = route.get("dryRun") or {}
        route["dryRun"] = {"count": int(previous.get("count", 0)) + 1, "validatedAt": _iso(self.now),
                           "runId": self.run_id, "requests": requests, "contexts": contexts}
        if self.config["decisions"] == "cyclotron" and len(active) > 1:
            try:
                combined = build_combined_request(self.config, active, disc, enrichment=self.inputs_for(disc), contexts=self.cluster_contexts_for(disc, active))
            except (ItemInvalid, ValueError) as error:
                return self.finish(disc, route, "error", f"invalid request: {error}")
            route["dryRun"]["combined"] = {
                "path": combined["path"], "requestId": combined["body"]["requestId"],
                "bytes": len(json.dumps(combined["body"], separators=(",", ":"))), "body": combined["body"]}
        self.save(route)
        set_routing(self.store, self.monitor_id, disc, PARTITION_DRY_RUN, PARTITION_DRY_RUN)
        self.counts["dryRunValidated"] += 1

    # live ---------------------------------------------------------------------------------------------

    # not-ready bindings and parking ---------------------------------------------------------------

    def park(self, pub_id: str) -> dict | None:
        """The binding's park header (`PARK#<pub>`: reason, backoff, probes, ready). Its parked items are rows of
        their own (`park_item_sk`), so nothing is dropped and no item can outgrow a DynamoDB row."""
        if pub_id not in self._parks:
            park = self.store.get_any(self.monitor_id, PARK_PREFIX + pub_id)
            if park and "items" in park:
                park = self.migrate_park(pub_id, park)
            self._parks[pub_id] = park
        return self._parks[pub_id]

    def migrate_park(self, pub_id: str, park: dict) -> dict:
        """A header written before items had rows of their own carried them in one list (kept to the last 25).
        Keep every one of them as a row, then rewrite the header without the list; a crash between the two is
        repaired by the next read."""
        for entry in park["items"]:
            self.put_park_item(pub_id, entry["sourceId"], int(entry["revision"]), park.get("since"))
        park = {k: v for k, v in park.items() if k != "items"}
        self.store.put_any(self.monitor_id, park)
        return park

    def put_park_item(self, pub_id: str, source_id: str, revision: int, parked_at: str | None = None):
        self.store.put_any(self.monitor_id, {"pk": pk(self.monitor_id), "sk": park_item_sk(pub_id, source_id, revision),
                                             "publicationId": pub_id, "sourceId": source_id, "revision": revision,
                                             "parkedAt": parked_at or _iso(self.now)})

    def parked_items(self, pub_id: str) -> list[dict]:
        """Every item parked for the binding (all pages of the partition's PARK#<pub># rows), oldest first."""
        return sorted(self.store.query_prefix(self.monitor_id, park_item_prefix(pub_id)),
                      key=lambda row: (str(row.get("parkedAt")), row["sk"]))

    def save_park(self, pub_id: str, park: dict):
        park = {k: v for k, v in park.items() if k != "items"}
        self._parks[pub_id] = park
        self.store.put_any(self.monitor_id, park)

    def gate_open(self, pub_id: str) -> bool:
        """False while the binding is parked and its next probe is not due. A due probe is claimed here, so
        only one item per run probes a waiting binding."""
        park = self.park(pub_id)
        if not park or park.get("ready") or int(park.get("nextProbeAt", 0)) <= self.now:
            if park and not park.get("ready"):
                backoff = min(int(park.get("backoffSeconds", PARK_BACKOFF_FIRST)) * 2, PARK_BACKOFF_MAX)
                self.save_park(pub_id, {**park, "backoffSeconds": backoff, "nextProbeAt": int(self.now + backoff),
                                        "probes": int(park.get("probes", 0)) + 1, "lastProbeAt": _iso(self.now)})
            return True
        return False

    def authorized_email_publications(self, disc: dict) -> list[dict]:
        if disc.get("emailTrustMode") == "data-only":
            validate_email_discovery_scope(disc, self.config)
            selection = disc.get("editorSelectedReference")
            if selection:
                if (selection != disc.get("emailProvenance", {}).get("editorSelection")
                        or not selection.get("subject")
                        or disc["emailDestinationPublicationIds"] != [selection.get("publicationId")]):
                    raise ItemInvalid("Invalid editor-selected Reference scope")
                publication = self.publications.get(selection["publicationId"])
                ref = self.client(publication).get_record("Reference", selection.get("referenceId")) if publication else None
                if (not ref or ref.get("corpusId") != publication["corpusId"]
                        or ref.get("sourceUri") != disc["canonicalUrl"] or ref.get("versionState") != "current"):
                    raise ItemInvalid("Imported Reference does not match the selected email candidate")

            allowed = set(disc["emailDestinationPublicationIds"])
            return [p for p in self.config["publications"] if p["publicationId"] in allowed]
        if self.cognito is None:
            raise ItemInvalid("Email editor membership lookup is unavailable")
        try:
            current = set(publication_ids_for_editor(
                disc["emailProvenance"]["sender"], self.config["publications"], self.cognito))
        except (EditorLookupUnavailable, KeyError) as error:
            raise ItemInvalid("Email editor membership lookup failed closed") from error
        allowed = set(disc["emailAuthorizedPublicationIds"]) & current
        return [p for p in self.config["publications"] if p["publicationId"] in allowed]

    def note_not_ready(self, pub_id: str, disc: dict, route: dict, reason: str):
        park = self.park(pub_id) or {"pk": pk(self.monitor_id), "sk": PARK_PREFIX + pub_id, "publicationId": pub_id,
                                      "since": _iso(self.now), "backoffSeconds": PARK_BACKOFF_FIRST,
                                      "nextProbeAt": int(self.now + PARK_BACKOFF_FIRST), "probes": 0}
        if not selected_lane(disc):
            self.put_park_item(pub_id, disc["sourceId"], int(disc["revision"]))
        self.save_park(pub_id, {**park, "reason": reason[:200], "ready": False})
        route.setdefault("notReady", {})[pub_id] = {"reason": reason[:200], "at": _iso(self.now)}
        self.counts["skippedNotReady"] += 1

    def note_ready(self, pub_id: str):
        park = self.park(pub_id)
        if not park or park.get("ready"):
            return
        if self.parked_items(pub_id):
            self.save_park(pub_id, {**park, "ready": True})   # parked items are decided by backfill()
        else:
            self.store.delete_any(self.monitor_id, PARK_PREFIX + pub_id)
            self._parks[pub_id] = None

    def waiting_for_classifier(self) -> list[str]:
        return sorted(p["publicationId"] for p in self.config["publications"]
                      if (self.park(p["publicationId"]) or {}).get("ready") is False)

    def backfill(self) -> int:
        """Decide parked items for bindings whose output became ready; bounded only by the invocation's time."""
        done = 0
        for publication in (self.active_publications or self.config["publications"]):
            pub_id = publication["publicationId"]
            park = self.park(pub_id)
            for row in (self.parked_items(pub_id) if park and park.get("ready") else ()):
                if self.time_left() < MIN_REMAINING_SECONDS:
                    return done
                entry = row
                self.store.delete_any(self.monitor_id, row["sk"])
                disc = self.store.get_any(self.monitor_id, f"DISC#{entry['sourceId']}#{int(entry['revision']):06d}")
                route = self.store.get_any(self.monitor_id, f"ROUTE#{entry['sourceId']}#{int(entry['revision']):06d}")
                if disc and route and route.get("decision"):
                    done += 1
                    self.backfill_one(publication, disc, route)
            if park and park.get("ready") and not self.store.query_prefix(self.monitor_id, park_item_prefix(pub_id)):
                self.store.delete_any(self.monitor_id, PARK_PREFIX + pub_id)
                self._parks[pub_id] = None
        return done

    def backfill_one(self, publication: dict, disc: dict, route: dict):
        original_active = self.active_publications
        if disc.get("sourceType") == "email":
            try:
                authorized = self.authorized_email_publications(disc)
            except ItemInvalid as error:
                route.setdefault("notReady", {})[publication["publicationId"]] = {"reason": str(error)[:200], "at": _iso(self.now)}
                self.save(route)
                return
            allowed = {p["publicationId"] for p in authorized}
            if publication["publicationId"] not in allowed:
                return
            self.active_publications = authorized
            route["publications"] = {key: value for key, value in route.get("publications", {}).items() if key in allowed}
            if route.get("decision"):
                route["decision"]["publications"] = {key: value for key, value in
                                                       route["decision"].get("publications", {}).items() if key in allowed}
        try:
            self._backfill_one(publication, disc, route)
        finally:
            self.active_publications = original_active

    def _backfill_one(self, publication: dict, disc: dict, route: dict):
        pub_id = publication["publicationId"]
        item_id = item_id_for(self.monitor_id, disc["sourceId"])
        try:
            self.decide_binding(publication, disc, route, item_id)
            checked = route["jobs"][pub_id]["checked"]
            if checked["decisionId"] != route["decision"]["decisionId"]:
                raise ItemInvalid("backfilled decision is not the item's shared decision")
        except BindingNotReady as error:
            self.note_not_ready(pub_id, disc, route, str(error))
            self.save(route)
            return
        except StopSweep:
            raise
        except Exception as error:
            route.setdefault("notReady", {})[pub_id] = {"reason": f"backfill failed: {short(error)}", "at": _iso(self.now)}
            self.save(route)
            return
        route["decision"]["publications"][pub_id] = {k: checked[k] for k in
                                                     DECISION_KEYS if k in checked}
        route.get("notReady", {}).pop(pub_id, None)
        if checked["label"] == publication["positiveLabel"] or selected_lane(disc):
            route.setdefault("publications", {})[pub_id] = {"label": checked["label"], "delivered": False, "attempts": 0}
        self.save(route)
        self.counts["backfilled"] += 1
        if route.get("publications", {}).get(pub_id) and not self.deliver_positive(disc, route):
            set_routing(self.store, self.monitor_id, disc, "decided", PARTITION_DECIDED)

    # live ---------------------------------------------------------------------------------------------

    def redecide(self, publication_id: str, source_ids: list[str]) -> dict:
        """Operator task: send `decide` for named stories to ONE publication's binding under the CURRENT run and binding revision, for stories whose
        decision for that publication was made under an earlier run (so the current run holds no decision for the story and cannot learn from the
        editors' votes on it). It goes through the same decide code and the same request id as any decide, so a repeat is the same request.
        It changes nothing the story already has: the route (its jobs, decision, delivery and curation) is left as it is, and the answer is kept in
        its own `REDECIDE#` row. When the story's Reference was delivered to the publication, the delivery row is marked so the feedback pass sends the
        editor's vote again against the new decision (a new request id; a vote never marked keeps the id it has always had)."""
        result = {"publicationId": publication_id, "decided": 0, "alreadyHeld": 0, "notFound": [], "failed": {}, "stoppedBy": None, "posted": 0}
        publication = self.publications.get(publication_id)
        if self.config["mode"] != "live" or self.cyclotron is None or publication is None:
            return {**result, "status": "error", "reason": "a live Cyclotron monitor with that publication is required"}
        if self.holding or not self.post_allowed:
            return {**result, "status": "error", "reason": "this monitor holds decisions"}
        run = self.config["cyclotron"]
        self.pointers = False
        delivered = {row["sourceId"]: row for row in self.store.query_prefix(self.monitor_id, f"DELIV#{publication_id}#")}
        for source_id in dict.fromkeys(source_ids):
            if self.time_left() < MIN_REMAINING_SECONDS:
                result["stoppedBy"] = "time_budget"
                break
            routes = sorted(self.store.query_prefix(self.monitor_id, f"ROUTE#{source_id}#"), key=lambda row: row["sk"])
            route = routes[-1] if routes else None
            disc = route and self.store.get_any(self.monitor_id, f"DISC#{source_id}#{route['sk'].rsplit('#', 1)[1]}")
            if not disc or not route.get("decision"):
                result["notFound"].append(source_id)
                continue
            if self.store.get_any(self.monitor_id, item_text_row_sort_key(item_id_for(self.monitor_id, source_id))):
                result["newerTextHeld"] = result.get("newerTextHeld", 0) + 1   # the lab holds fuller text for it: a decide would make the older text the newest
                continue
            held = (route.get("jobs") or {}).get(publication_id) or {}
            if held.get("checked") and held.get("runId") == run["runId"] and str(held.get("bindingRevision")) == str(run["bindingRevision"]):
                result["alreadyHeld"] += 1   # the story's own decision was made under this run and binding already
                continue
            sk = f"{REDECIDE_PREFIX}{publication_id}#{run['runId']}#{run['bindingRevision']}#{source_id}#{route['sk'].rsplit('#', 1)[1]}"
            shadow = self.store.get_any(self.monitor_id, sk)
            if shadow is None:
                shadow = {"pk": pk(self.monitor_id), "sk": sk, "publicationId": publication_id, "sourceId": source_id}
            self._persisted[sk] = row_digest(shadow)
            with self.route_claim(disc) as held_claim:
                if not held_claim:
                    result["failed"][source_id] = "route is being worked on"
                    continue
                try:
                    self.decide_binding(publication, disc, shadow, item_id_for(self.monitor_id, source_id))
                except StopSweep as stop:
                    result["stoppedBy"] = stop.code
                    break
                except NotPosting:
                    result["stoppedBy"] = "not_posting"
                    break
                except Exception as error:  # noqa: BLE001 - one story's refusal must not stop the others
                    result["failed"][source_id] = short(error)
                    continue
            checked = shadow["jobs"][publication_id]["checked"]
            shadow["jobs"][publication_id]["via"] = shadow["jobs"][publication_id].get("via", VIA_PUBLICATION)
            shadow["decisionId"], shadow["decidedAt"] = checked["decisionId"], _iso(self.now)
            self.save(shadow, force=True)
            row = delivered.get(source_id)
            if row is not None and row.get("redecidedRunId") != run["runId"]:
                self.store.put_any(self.monitor_id, {**row, "redecidedRunId": run["runId"], "redecidedAt": _iso(self.now)})
            result["decided"] += 1
        result["posted"] = len(self.posted)
        result["status"] = "complete" if not result["stoppedBy"] and not result["failed"] else "partial"
        print(json.dumps({"redecide": result["status"], "monitorId": self.monitor_id, **result}))
        return result

    def decide(self, disc: dict, route: dict) -> None:
        """One `decide` per binding. Jobs are recorded before and after sending; POST is never repeated.
        A binding whose output is not ready (criteria_pending) is skipped for this item and parked."""
        jobs = route.setdefault("jobs", {})
        item_id = item_id_for(self.monitor_id, disc["sourceId"])
        todo = []
        for publication in (self.active_publications or self.config["publications"]):
            pub_id = publication["publicationId"]
            if not jobs.get(pub_id, {}).get("checked"):
                if not self.gate_open(pub_id):
                    self.note_not_ready(pub_id, disc, route, (self.park(pub_id) or {}).get("reason", NOT_READY_CODE))
                    continue
                todo.append(publication)
        if todo:
            self.enrichment_for(disc, route)   # curation BEFORE the decision: capture, summary, GROBID; raises EnrichmentPending
        running, ended = False, {}
        for publication in self.decide_combined(todo, disc, route, item_id):
            pub_id = publication["publicationId"]
            try:
                self.decide_binding(publication, disc, route, item_id)
            except BindingNotReady as error:
                self.note_not_ready(pub_id, disc, route, str(error))
                continue
            except JobRunning:
                running = True   # post the story's other bindings now; all of them are collected together
                continue
            except JobEnded as error:
                ended[pub_id] = error.code   # a held monitor's job the lab ended: the other bindings are still settled
                continue
            self.note_ready(pub_id)
        if running:
            raise JobRunning()
        active = self.active_publications or self.config["publications"]
        if not any(jobs.get(p["publicationId"], {}).get("checked") for p in active):
            if ended:
                raise ItemRefused(f"the lab ended the job posted for this story: {', '.join(sorted(set(ended.values())))}")
            raise AllBindingsNotReady()
        checked = {pid: jobs[pid]["checked"] for pid in (p["publicationId"] for p in active)
                   if jobs.get(pid, {}).get("checked")}
        if len({c["decisionId"] for c in checked.values()}) != 1:
            raise ItemInvalid("publications did not share one native decision")
        if len({json.dumps(c["source"], sort_keys=True) for c in checked.values()}) != 1:
            raise ItemInvalid("publications reported different source revisions")
        first = next(iter(checked.values()))
        route["decision"] = {
            "decisionId": first["decisionId"], "source": first["source"], "decidedAt": _iso(self.now),
            "accountId": self.config["cyclotron"]["accountId"], "runId": self.config["cyclotron"]["runId"],
            "bindingRevision": self.config["cyclotron"]["bindingRevision"],
            "publications": {pid: {k: c[k] for k in DECISION_KEYS if k in c}
                             for pid, c in checked.items()}}
        route["publications"] = {pid: {"label": c["label"], "delivered": False, "attempts": 0}
                                 for pid, c in checked.items() if c["label"] == self.publications[pid]["positiveLabel"] or selected_lane(disc)}
        route.pop("nextAttemptAt", None)
        if (route.get("final") or {}).get("routing") == "undecided":
            route.pop("final")   # a late bell brought the decision of a job that was given up: the story is decided after all
        self.save(route)
        self.counts["decided"] += 1


    def check_decision(self, response: dict, publication: dict, item_id: str) -> dict:
        """checked_decision, plus remember the publication's latest criteria fingerprint for the feedback pass."""
        checked = checked_decision(response, publication, self.config, item_id)
        criteria = checked.get("criteriaFingerprint")
        key = f"CRIT#{publication['publicationId']}"
        if criteria and (self.store.get_any(self.monitor_id, key) or {}).get("criteriaFingerprint") != criteria:
            self.store.put_any(self.monitor_id, {"pk": pk(self.monitor_id), "sk": key, "criteriaFingerprint": criteria,
                                                 "output": checked["output"], "decisionId": checked["decisionId"],
                                                 "recordedAt": _iso(self.now)})
        return checked

    def ended_record(self, code: str) -> dict:
        return {"code": code, "at": _iso(self.now)}

    def posted_under(self) -> dict:
        """The run and binding revision a job is being posted under, stored with it."""
        cyclotron = self.config["cyclotron"]
        return {"runId": cyclotron["runId"], "bindingRevision": cyclotron["bindingRevision"]}

    def decide_combined(self, todo: list[dict], disc: dict, route: dict, item_id: str, reposted: bool = False) -> list[dict]:
        """One POST /machine/decisions for the story's unchecked bindings, one poll loop, then each publication's
        receipt is checked and stored under `jobs` exactly as a per-publication decide would. Returns the
        publications that still need the per-publication path (no combined endpoint, a pending output
        somewhere in the set, or a publication the receipt left out)."""
        stored = route.get("combinedJob")
        if self.cyclotron is None or not todo and not stored:
            return todo
        if not stored and (len(todo) < 2 or self.combined_unavailable):
            return todo
        # a stored job is always polled by its jobId, whatever request id or run it was posted under: only a 409
        # request_conflict, a failed job or a 404 (below) discards it
        if stored and not stored.get("jobId"):
            raise ItemUncertain("an earlier POST had no recorded answer")
        response = None
        if not stored:
            if not self.post_allowed or self.holding:
                return todo   # the collector sends nothing; stored per-publication jobs are still polled
            if self.max_decisions is not None and len(self.posted) >= self.max_decisions:
                self.capped = True
                return todo   # the per-publication path stops at the same cap
            built = build_combined_request(self.config, todo, disc, int(route.get("attempt", 0)), enrichment=self.inputs_for(disc), contexts=self.cluster_contexts_for(disc, todo))
            stored = route["combinedJob"] = {"requestId": built["body"]["requestId"], "postedAt": int(self.now),
                                             "publications": list(built["body"]["payload"]["bindings"]),
                                             "via": VIA_DECISIONS, **self.posted_under()}
            self.save(route, force=True)   # recorded BEFORE sending: an interrupted run must not POST again
            self.posted.append(sent := {"requestId": stored["requestId"], "jobId": None, "sourceId": disc["sourceId"]})
            try:
                job_id, response = self.cyclotron.post_combined(built["body"])
            except ItemUncertain:
                raise
            except RequestConflict:
                del route["combinedJob"]   # the lab knows this id under other content: discard, re-post once under a new id
                if reposted:
                    self.save(route)
                    raise
                route["attempt"] = int(route.get("attempt", 0)) + 1
                self.save(route)
                return self.decide_combined(todo, disc, route, item_id, True)
            except (CombinedUnavailable, BindingNotReady) as reason:
                del route["combinedJob"]   # nothing was started
                self.posted.remove(sent)   # not a decision: the cap is not spent on a 404 or a pending binding
                self.save(route)
                self.combined_unavailable = self.combined_unavailable or isinstance(reason, CombinedUnavailable)
                return todo
            except Exception:
                del route["combinedJob"]
                self.save(route)
                raise
            if job_id:
                stored["jobId"] = sent["jobId"] = job_id
                self._fresh.add(job_id)
                self.save(route)
                self.point_at(job_id, disc)
        if response is None:
            self.ask_gate(stored)   # still inside its own backoff, or given up: no call to the lab
            try:
                response = self.cyclotron.poll_combined(stored["jobId"], wait=not self.nowait)
            except JobRunning:
                self._still_running.add(stored["jobId"])
                raise
            except BindingNotReady:
                del route["combinedJob"]   # a pending output in the set: the per-publication path finds out which
                self.save(route)
                return todo
            except JobGone:
                del route["combinedJob"]
                self.save(route)
                if reposted:
                    raise ItemInvalid("lab does not know the job posted for this story (404 after a re-post)")
                return self.decide_combined(todo, disc, route, item_id, True)
            except JobFailed as failed:
                if self.settle_only:
                    # a held monitor posts nothing, so the job cannot be re-posted: it is recorded as ended, once, and the story is refused with the lab's code
                    stored["ended"] = self.ended_record(failed.code)
                    self.save(route)
                    raise ItemRefused(f"the lab ended the job posted for this story: {failed.code}")
                del route["combinedJob"]   # the job ended failed: re-post once under a new id
                route["attempt"] = int(route.get("attempt", 0)) + 1
                self.save(route)
                if reposted:
                    raise ItemRetryLater("the job posted for this story failed again after a re-post")
                return self.decide_combined(todo, disc, route, item_id, True)
            except StopSweep as stop:
                if stop.code in NON_CONSUMING_REFUSALS:
                    del route["combinedJob"]
                    route["attempt"] = int(route.get("attempt", 0)) + 1
                    self.save(route)
                raise
        if response.get("accountId") not in (None, self.config["cyclotron"]["accountId"]) or \
                response.get("jobId") not in (None, stored["jobId"]):
            raise ItemInvalid("combined response identity mismatch")
        receipts = response.get("decisions") or {}
        jobs = route.setdefault("jobs", {})
        remaining, failure = [], None
        for publication in todo:
            pub_id = publication["publicationId"]
            entry = receipts.get(pub_id)
            if entry is None:
                remaining.append(publication)
                continue
            try:
                if not isinstance(entry, dict) or not entry.get("decision"):
                    raise self.cyclotron.classify_entry(entry)
                jobs[pub_id] = {"requestId": stored["requestId"], "postedAt": int(stored["postedAt"]),
                                "jobId": stored["jobId"], "via": VIA_DECISIONS, **self.posted_under(),
                                "checked": self.check_decision(entry, publication, item_id)}
                self.note_ready(pub_id)
            except BindingNotReady as error:
                self.note_not_ready(pub_id, disc, route, str(error))
            except Exception as error:   # the first refusal decides the item; the others' receipts are kept
                failure = failure or error
        route.pop("combinedJob", None)
        if isinstance(failure, StopSweep) and failure.code in NON_CONSUMING_REFUSALS:
            route["attempt"] = int(route.get("attempt", 0)) + 1
        self.save(route)
        if failure:
            raise failure
        return remaining

    def decide_binding(self, publication: dict, disc: dict, route: dict, item_id: str, reposted: bool = False) -> None:
        validate_email_discovery_scope(disc, self.config)
        jobs = route.setdefault("jobs", {})
        pub_id = publication["publicationId"]
        built = build_decide_request(self.config, publication, disc, int(route.get("attempt", 0)), enrichment=self.inputs_for(disc))
        job = jobs.get(pub_id)
        if job and job.get("checked"):
            return   # already decided under an earlier request id; the shared decision is cached
        if job and job.get("ended"):
            raise JobEnded(job["ended"]["code"])   # the lab ended it and this monitor cannot re-post it: recorded once, never asked again
        # a stored job is polled by its jobId whatever request id or run it was posted under
        if job and not job.get("jobId"):
            raise ItemUncertain("an earlier POST had no recorded answer")
        elif not job:
            if not self.post_allowed or self.holding:
                raise NotPosting()
            if self.max_decisions is not None and len(self.posted) >= self.max_decisions:
                self.capped = True
                raise NotPosting()
            jobs[pub_id] = {"requestId": built["body"]["requestId"], "postedAt": int(self.now),
                            "via": VIA_PUBLICATION, **self.posted_under()}
            self.save(route, force=True)   # recorded BEFORE sending: an interrupted run must not POST again
            self.posted.append(sent := {"requestId": jobs[pub_id]["requestId"], "jobId": None, "sourceId": disc["sourceId"]})
            try:
                job_id, immediate = self.cyclotron.post(pub_id, built["body"])
            except ItemUncertain:
                raise
            except RequestConflict:
                del jobs[pub_id]   # the lab knows this id under other content: discard, re-post once under a new id
                if reposted:
                    self.save(route)
                    raise
                if self.store.get_any(self.monitor_id, item_text_row_sort_key(item_id)):
                    self.save(route)
                    raise NewerTextHeld()   # re-posting under a new id would send the older text again
                route["attempt"] = int(route.get("attempt", 0)) + 1
                self.save(route)
                return self.decide_binding(publication, disc, route, item_id, True)
            except Exception:
                del jobs[pub_id]   # definitively refused: nothing was started, a later run may send it
                self.save(route)
                raise
            if job_id:
                jobs[pub_id]["jobId"] = sent["jobId"] = job_id
                self._fresh.add(job_id)
                self.save(route)
                self.point_at(job_id, disc)
            else:
                jobs[pub_id]["checked"] = self.check_decision(immediate, publication, item_id)
                self.save(route)
                return
        if self.settle_only and jobs[pub_id].get("jobId") in self._ended_jobs:
            jobs[pub_id]["ended"] = self.ended_record(self._ended_jobs[jobs[pub_id]["jobId"]])   # another binding of the same combined job just learned it ended
            self.save(route)
            raise JobEnded(jobs[pub_id]["ended"]["code"])
        self.ask_gate(jobs[pub_id])   # still inside its own backoff, or given up: no call to the lab
        try:
            if job_via(route, jobs[pub_id]) == VIA_DECISIONS:
                # a combined job lives behind GET /machine/decisions/{jobId}; the per-publication route would 404 it
                response = self.poll_combined_entry(pub_id, jobs[pub_id]["jobId"])
            else:
                response = self.cyclotron.poll(pub_id, jobs[pub_id]["jobId"], wait=not self.nowait)
        except JobRunning:
            self._still_running.add(jobs[pub_id]["jobId"])
            raise
        except BindingNotReady:
            del jobs[pub_id]   # nothing ran at the provider; the park decides when to ask again
            self.save(route)
            raise
        except JobGone:
            del jobs[pub_id]
            self.save(route)
            if reposted:
                raise ItemInvalid("lab does not know the job posted for this publication (404 after a re-post)")
            return self.decide_binding(publication, disc, route, item_id, True)
        except JobFailed as failed:
            if self.settle_only:
                self._ended_jobs[jobs[pub_id]["jobId"]] = failed.code
                jobs[pub_id]["ended"] = self.ended_record(failed.code)   # kept on the route: what the lab said, recorded once
                self.save(route)
                raise JobEnded(failed.code)
            del jobs[pub_id]   # the job ended failed: re-post once under a new id
            route["attempt"] = int(route.get("attempt", 0)) + 1
            self.save(route)
            if reposted:
                raise ItemRetryLater("the job posted for this publication failed again after a re-post")
            return self.decide_binding(publication, disc, route, item_id, True)
        except StopSweep as stop:
            if stop.code in NON_CONSUMING_REFUSALS:
                # Nothing ran at the provider. Drop the refused job and use a new request id next time.
                del jobs[pub_id]
                route["attempt"] = int(route.get("attempt", 0)) + 1
                self.save(route)
            raise
        jobs[pub_id]["checked"] = self.check_decision(response, publication, item_id)
        self.job_done(jobs[pub_id])
        self.save(route)

    def poll_combined_entry(self, pub_id: str, job_id: str) -> dict:
        """One publication's receipt out of a combined job, polled through the route the job was posted to."""
        response = self.cyclotron.poll_combined(job_id, wait=not self.nowait)
        entry = (response.get("decisions") or {}).get(pub_id)
        if entry is None:
            raise ItemInvalid("combined receipt has no entry for this publication")
        if not isinstance(entry, dict) or not entry.get("decision"):
            raise self.cyclotron.classify_entry(entry)
        return entry

    def check_rule(self, disc: dict) -> None:
        """A direct monitor's optional `rule`, run on the structured fields the collector stored."""
        rule = self.config.get("rule")
        if rule and not hf_accepts(disc.get("details") or {}, rule):
            raise ItemExcluded("excluded by the monitor's rule")

    def decide_direct(self, disc: dict, route: dict) -> None:
        """The monitor's own rule: deliver to every configured publication, no relevance call."""
        self.check_rule(disc)
        decision_id = f"direct-{self.monitor_id}-{disc['sourceId']}-{int(disc['revision']):06d}"
        route["decision"] = {
            "decisionId": decision_id, "source": {"revision": int(disc["revision"])}, "decidedAt": _iso(self.now),
            "system": "direct", "bindingRevision": "direct",
            "publications": {p["publicationId"]: {"output": f"{self.monitor_id}-direct", "label": p["positiveLabel"]}
        for p in (self.active_publications or self.config["publications"])}}
        route["publications"] = {p["publicationId"]: {"label": p["positiveLabel"], "delivered": False, "attempts": 0}
                                 for p in (self.active_publications or self.config["publications"])}
        route.pop("nextAttemptAt", None)
        self.save(route)
        self.counts["decided"] += 1

    def deliver_positive(self, disc: dict, route: dict) -> bool:
        """Deliver to every positive publication that is not yet delivered; failures stay per publication."""
        validate_email_discovery_scope(disc, self.config)
        decision = route["decision"]
        all_delivered = True
        for pub_id, state in route["publications"].items():
            if state.get("delivered"):
                continue
            publication = self.publications.get(pub_id)
            try:
                if publication is None:
                    raise ItemInvalid("publication is no longer configured")
                receipt = {"decisionId": decision["decisionId"], "decidedAt": decision.get("decidedAt"),
                           **decision["publications"][pub_id]}
                prediction = is_prediction_request(disc)
                result = (self.predict if prediction else self.deliver)(self.client(publication), publication, disc, receipt, self.config)
                state.update(delivered=True, deliveredAt=_iso(self.now), referenceId=result["referenceId"],
                             referenceLineageId=result.get("referenceLineageId"),
                             lastError=None)
                self.record_delivery(publication, disc, route, result)
                if prediction:   # the Reference exists and is not ours to change: the decision is recorded, and that is all
                    self.counts["predicted"] += 1
                    self.save(route)
                    continue
                self.counts["delivered"] += 1
                copied = self.copy_curation(publication, disc, result)   # before the procedure, so it only fills gaps
                if copied:
                    state["curationCopy"] = copied
                self.attach_preview(publication, disc, result)   # never raises, never touches the delivery
                self.accept_by_rule(publication, result)   # never raises, never touches the delivery
                if not selected_lane(disc):
                    self.start_procedures(publication, disc, result)
            except Exception as error:
                all_delivered = False
                held = hold_refusal_message(str(error))
                attempts = int(state.get("attempts", 0)) + 1
                state.update(attempts=attempts, lastError=held or short(error), lastAttemptAt=_iso(self.now))
                route["nextAttemptAt"] = int(self.now + min(300 * 2 ** (attempts - 1), 6 * 3600))
                self.counts["deliveryFailed"] += 1
                if held:   # nothing to fix here: the route is kept and the delivery is tried again after the hold is lifted
                    print(json.dumps({"delivery": "held", "publicationId": pub_id, "sourceId": disc.get("sourceId"), "message": f"{held} {MONITOR_HOLD_NOTE}"}))
            self.save(route)   # per publication, so a later crash keeps earlier progress
        return all_delivered

    def accept_by_rule(self, publication: dict, result: dict):
        """A monitor that delivers by a fixed rule (`decisions: "direct"`) has no confidence: a NEWLY delivered Reference is accepted on delivery,
        by `auto:rule`, unless the publication's `autoAccept` says `enabled: false`. Never sent to the Cyclotron; an editor can still Reject it."""
        policy = publication.get("autoAccept")
        if self.config.get("decisions") != "direct" or not policy or not policy["enabled"] or result.get("referenceReused"):
            return
        try:
            client = self.client(publication)
            reference = client.get_record("Reference", result["referenceId"])
            accepted = bool(reference) and accept_by_rule(client, reference, monitor_id=self.monitor_id, rule=self.config.get("rule"),
                                                          now=_iso(self.now))
            print(json.dumps({"autoAccept": "rule", "publicationId": publication["publicationId"], "monitorId": self.monitor_id,
                              "referenceId": result["referenceId"], "accepted": accepted}))
        except Exception as error:  # noqa: BLE001 - the Reference is already delivered
            print(json.dumps({"autoAccept": "failed", "publicationId": publication["publicationId"], "mode": "rule",
                              "referenceId": result.get("referenceId"), "reason": short(error)[:200]}))

    def attach_preview(self, publication: dict, disc: dict, result: dict):
        """Give a NEWLY created Reference its link-preview attachment. A reused Reference is left alone. The page metadata the
        item's enrichment capture already read is reused (no second fetch); without it the helper fetches the page once.
        Swallows every failure: the Reference is already delivered."""
        if self.previewer is None or result.get("referenceReused"):
            return
        try:
            client = self.client(publication)
            reference = client.get_record("Reference", result["referenceId"])
            preview = None
            row = self.store.get_any(self.monitor_id, enrich_sk(disc)) if self.enricher is not None else None
            if row and isinstance((row.get("curation") or {}).get("preview"), dict):
                from .reference_images import exploration_from_preview
                preview = exploration_from_preview(str(reference["sourceUri"]), row["curation"]["preview"])
            self.previewer(client, reference, exploration=preview)
        except Exception as error:  # noqa: BLE001
            print(json.dumps({"referencePreview": "failed", "referenceId": result.get("referenceId"), "reason": short(error)[:200]}))

    def record_delivery(self, publication: dict, disc: dict, route: dict, result: dict):
        decision = route["decision"]
        key = f"DELIV#{publication['publicationId']}#{result['referenceId']}"
        if self.store.get_any(self.monitor_id, key):
            return   # an earlier decision's feedback record stays authoritative
        record = {
            "pk": pk(self.monitor_id), "sk": key, "publicationId": publication["publicationId"],
            "referenceId": result["referenceId"], "sourceId": disc["sourceId"], "revision": int(disc["revision"]),
            "itemId": route["itemId"], "decisionId": decision["decisionId"], "source": decision["source"],
            "output": decision["publications"][publication["publicationId"]]["output"],
            "bindingRevision": decision["bindingRevision"], "deliveredAt": _iso(self.now)}
        criteria = decision["publications"][publication["publicationId"]].get("criteriaFingerprint")
        if criteria:
            record["criteriaFingerprint"] = criteria
        if self.config["decisions"] == "cyclotron":
            record.update(gsi1pk=feedback_partition(self.monitor_id),
                          gsi1sk=f"{_iso(self.now)}#{publication['publicationId']}#{result['referenceId']}")
        self.store.put_any(self.monitor_id, record)

    def gate(self, publication: dict, trigger: dict) -> Gate:
        """What the site's Automation record for this trigger decides. A trigger no Automation record governs, and records that cannot be read after a few
        short tries, start nothing: the item waits as a deferred one and one flag says so."""
        publication_id = publication["publicationId"]
        try:
            if publication_id not in self._automation_rows:   # one read per publication per sweep, and only when a start is due
                self._automation_rows[publication_id] = self.read_automation_rows(publication)
            rows = self._automation_rows[publication_id]
            if isinstance(rows, BaseException):
                return unreadable_gate(rows)
            automation = matching_automation(rows, monitor_id=self.monitor_id, publication_id=publication_id,
                                             procedure_key=trigger["procedureKey"])
            if automation is None:
                return ungoverned_gate(self.monitor_id, publication_id, trigger["procedureKey"])
            started_rows = self.store.query_prefix(self.monitor_id, trigger_prefix(publication_id, trigger["procedureKey"])) \
                + self.store.query_prefix(self.monitor_id, manual_prefix(automation["id"]))
            return decide(automation, started_rows, now=self.now)
        except Exception as error:
            return unreadable_gate(error)

    def read_automation_rows(self, publication: dict):
        """The site's Automation records, tried AUTOMATION_READ_ATTEMPTS times a short while apart; the last error when none of the tries read them."""
        last_error: BaseException | None = None
        for attempt in range(AUTOMATION_READ_ATTEMPTS):
            if attempt:
                self.pause(AUTOMATION_READ_RETRY_SECONDS * attempt)
            try:
                return self.client(publication).list_records("Automation")
            except Exception as error:
                last_error = error
        return last_error

    def unreadable_flag_id(self, publication: dict) -> str:
        day = _iso(self.now)[:10]
        raw = f"rr-router-automations-unreadable-{self.monitor_id}-{publication['publicationId']}-{day}".lower()
        return re.sub(r"[^a-z0-9._-]", "-", raw)[:128]

    def flag_unreadable_automations(self, publication: dict, gate: Gate) -> None:
        """One flag for a publication whose Automation records the router cannot read, however many items wait; raising it again is a no-op.
        The flag may not be raisable while the site is down; the next sweep tries again."""
        from . import review_requests

        try:
            review_requests.raise_review(
                self.client(publication), subject={"type": "automation_run", "id": self.unreadable_subject_id(publication)},
                mode="flag", raised_by=f"router:{self.monitor_id}",
                request_id=self.unreadable_flag_id(publication) if not gate.ungoverned else self.unreadable_flag_id(publication)[:100] + "-ungoverned",
                reason=(f"The router for monitor {self.monitor_id} has no automation record for a trigger of {publication['publicationId']}, so new items wait and nothing starts. {gate.reason}"
                        if gate.ungoverned else
                        f"The router for monitor {self.monitor_id} cannot read the site's automations for {publication['publicationId']}, so new items wait and nothing starts. {gate.reason}")[:1000],
                ask=("Add the automation record for this trigger (papyrus procedures create-automation). The waiting items start by themselves once it exists."
                     if gate.ungoverned else
                     "Check that the router may read the site's Automation records. The waiting items start by themselves once it can."))
            self.counts["procedureUnreadableFlagged"] += 1
        except Exception:
            self.counts["procedureUnreadableFlagFailed"] += 1

    def clear_unreadable_flag(self, publication: dict) -> None:
        """The records can be read again: the publication's open flags about it are withdrawn, once per sweep."""
        publication_id = publication["publicationId"]
        if publication_id in self._unreadable_flags_cleared:
            return
        self._unreadable_flags_cleared.add(publication_id)
        from . import review_requests

        try:
            client = self.client(publication)
            subject_id = self.unreadable_subject_id(publication)
            for request in review_requests.list_reviews(client, state="open", raised_by=f"router:{self.monitor_id}", subject_id=subject_id):
                review_requests.withdraw_review(client, request["id"], by=f"router:{self.monitor_id}", note="The site's automations can be read again.")
        except Exception:
            self._unreadable_flags_cleared.discard(publication_id)

    def unreadable_subject_id(self, publication: dict) -> str:
        return f"router-{self.monitor_id}-{publication['publicationId']}"

    def start_procedures(self, publication: dict, disc: dict, result: dict):
        """Fire-and-forget: each trigger starts at most once per source item, and never for a Reference that
        already existed (its decision may already have coverage). A failure here never fails the delivery."""
        for trigger in publication.get("procedureTriggers") or []:
            key = f"TRIGGER#{publication['publicationId']}#{trigger['procedureKey']}#{disc['sourceId']}"
            record = {"pk": pk(self.monitor_id), "sk": key, "publicationId": publication["publicationId"],
                      "procedureKey": trigger["procedureKey"], "sourceId": disc["sourceId"],
                      "referenceId": result["referenceId"], "routerRunId": self.run_id, "createdAt": _iso(self.now)}
            try:
                if result.get("referenceReused"):
                    self.store.put_new(self.monitor_id, {**record, "status": "notTriggered",
                                                         "reason": "the Reference already existed"})
                    self.counts["procedureNotTriggered"] += 1
                    continue
                gate = self.gate(publication, trigger)
                request = {"wakeKey": wake_keys.change_key(wake_keys.owner(gate.automation_id, trigger["procedureKey"]),
                                                           result["referenceId"], None, NEW_REFERENCE),
                           "publicationId": publication["publicationId"], "appsyncEndpoint": publication["appsyncEndpoint"],
                           "procedureKey": trigger["procedureKey"], **policy_location(publication),
                           "input": procedure_trigger_input(trigger, publication, disc, result["referenceId"]),
                           "actorLabel": f"Papyrus monitor {self.monitor_id}",
                           "trigger": {"kind": "monitor", "monitorId": self.monitor_id, "sourceId": disc["sourceId"],
                                       "referenceId": result["referenceId"], "pk": record["pk"], "sk": key,
                                       "title": f"{trigger['procedureKey']}: {disc.get('title') or disc['sourceId']}"[:200],
                                       "summary": f"Started by monitor {self.monitor_id} for {disc['canonicalUrl']}"[:500]}}
                if gate.action != "start":
                    # Recorded, not started. A skipped item stays skipped. A deferred item (at its concurrency limit)
                    # keeps its resolved request on the row, and `retry_deferred` starts it on a later run.
                    reason = gate.reason if gate.action == "skip" else f"deferred: {gate.reason}"
                    if gate.unreadable or gate.ungoverned:
                        self.flag_unreadable_automations(publication, gate)
                    if self.store.put_new(self.monitor_id, {**record, "status": gate.status, "reason": reason,
                                                            "automationId": gate.automation_id, "request": request}):
                        self.counts["procedureSkipped" if gate.action == "skip" else "procedureDeferred"] += 1
                    continue
                if gate.automation_id:   # an automation record governs this start: its limit goes with the request
                    request["timeoutSeconds"] = gate.timeout_seconds
                    request["trigger"]["automationId"] = gate.automation_id
                    request["trigger"].update(serial_scope_of(gate))
                    record["automationId"] = gate.automation_id
                if not self.store.put_new(self.monitor_id, {**record, "status": "starting", "request": request}):
                    continue
                if self.start_procedure is None:
                    raise RuntimeError("no procedure runner is configured for this router")
                self.start_procedure(request)
                self.store.update_fields(self.monitor_id, key, {"status": "started", "startedAt": _iso(self.now)})
                self.counts["proceduresStarted"] += 1
            except Exception as error:
                self.counts["procedureStartFailed"] += 1
                try:
                    self.store.update_fields(self.monitor_id, key, {"status": "startFailed", "error": short(error)})
                except Exception:
                    pass

    def settle_expired(self):
        """Asks the runner to close each run whose row is still in flight after its timeout, the grace and the queue's settling delivery
        (automation_gate.expired): its outcome was never recorded and no wake of it is left. The runner records it `failed` with the outcome
        `unknown` and writes the row, which frees the slot and starts the next deferred item (procedure_runner.start_next_deferred). Whoever
        started the run, its row is read: a monitor's trigger row, a run started by hand (`MANUAL#`) and a Stage Bot's claim (`STAGE#`) all carry the
        request that started them (PPY-e9f21f). Asked once per row (`settleRequestedAt`), and again only after another full window; a failure
        here never fails the sweep."""
        prefixes = [trigger_prefix(publication["publicationId"], trigger["procedureKey"])
                    for publication in self.publications.values() for trigger in publication.get("procedureTriggers") or []]
        for prefix in (*prefixes, MANUAL_PREFIX, STAGE_ROW_PREFIX):
            try:
                for row in self.store.query_prefix(self.monitor_id, prefix):
                    if not isinstance(row.get("request"), dict) or not expired(row, now=self.now):
                        continue
                    asked = row.get("settleRequestedAt")
                    if asked and not expired({**row, "startedAt": asked}, now=self.now):
                        continue
                    if self.start_procedure is None:
                        raise RuntimeError("no procedure runner is configured for this router")
                    self.start_procedure(settle_request(row))
                    self.store.update_fields(self.monitor_id, row["sk"], {"settleRequestedAt": _iso(self.now)})
                    self.counts["procedureSettleRequested"] += 1
            except Exception:
                continue

    def retry_deferred(self):
        """Starts the items an earlier run deferred at an automation's concurrency limit, oldest first, while there is
        room. The row keeps the request the item was deferred with; a failure here never fails the sweep. The wake key is built
        from the row on every retry, as the first start builds it, and a key stored on the row is never trusted (PPY-7ab263):
        a row deferred before wake keys existed has none, and the runner refuses a run without one."""
        for publication in self.publications.values():
            for trigger in publication.get("procedureTriggers") or []:
                try:
                    rows = self.store.query_prefix(self.monitor_id, trigger_prefix(publication["publicationId"], trigger["procedureKey"]))
                    for row in oldest_deferred(rows):
                        if self.time_left() < MIN_REMAINING_SECONDS:
                            return
                        gate = self.gate(publication, trigger)
                        if gate.action == "defer":
                            if gate.unreadable or gate.ungoverned:
                                self.flag_unreadable_automations(publication, gate)
                            break   # still full, or the records still cannot be read: the rest wait too
                        self.clear_unreadable_flag(publication)
                        if gate.automation_id and not row.get("automationId"):
                            row = {**row, "automationId": gate.automation_id}   # the record the item waited for governs it now, and its wake key names that agent
                        if gate.action == "skip":   # the automation was disabled while the item waited
                            self.store.put_any(self.monitor_id, {**row, "status": "skipped", "reason": gate.reason})
                            self.counts["procedureSkipped"] += 1
                            continue
                        try:
                            deferred_wake_key(row)   # checked before anything is written; retry_request builds the same key
                        except wake_keys.InvalidWakeKey as error:   # the row lacks what a key needs: say so on the row, start nothing, guess nothing
                            self.counts["procedureStartFailed"] += 1
                            self.store.put_any(self.monitor_id, {**row, "status": "startFailed", "error": ("no wake key can be built from this row "
                                                                                                    f"(referenceId={row.get('referenceId')!r}, automationId={row.get('automationId')!r}, procedureKey={row.get('procedureKey')!r}): {error}")[:500]})
                            continue
                        request = retry_request(row, gate, publication)
                        row = {k: v for k, v in row.items() if k != "reason"}
                        try:
                            self.store.put_any(self.monitor_id, {**row, "status": "starting", "request": request, "retriedAt": _iso(self.now)})
                            if self.start_procedure is None:
                                raise RuntimeError("no procedure runner is configured for this router")
                            self.start_procedure(request)
                            self.store.put_any(self.monitor_id, {**row, "status": "started", "request": request,
                                                                 "retriedAt": _iso(self.now), "startedAt": _iso(self.now)})
                            self.counts["procedureRetried"] += 1
                        except Exception as error:
                            self.counts["procedureStartFailed"] += 1
                            try:
                                self.store.put_any(self.monitor_id, {**row, "status": "startFailed", "error": short(error)})
                            except Exception:
                                pass
                except Exception:
                    continue

    def live(self, disc: dict):
        """Returns AWAITING when the story's job is still running (its job stays recorded for the collector)."""
        route = self.get_route(disc)
        original_active_publications = self.active_publications
        before, fresh_before = route_job_ids(route), set(self._fresh)
        try:
            validate_email_discovery_scope(disc, self.config)
            if is_prediction_request(disc):
                publication = self.publications.get(disc["predictFor"]["publicationId"])
                if publication is None:
                    self.finish(disc, route, "refused", "the publication is no longer configured")
                    return
                self.active_publications = [publication]
                if wants_enrichment(disc):
                    enrichment = self.enrich_created_reference(publication, disc, route)   # BEFORE the decision; raises EnrichmentPending
                    if is_enrich_only(disc):   # the backfill's request: nothing to decide, the Reference was predicted before
                        if enrichment.get("reason") == "reference_unavailable":
                            self.finish(disc, route, "refused", "the Reference is missing, archived or does not match the request")
                        else:
                            self.finish(disc, route, "routed", "the Reference was enriched")
                        return
                if not route.get("decision") and not self.prediction_needed(publication, disc, route):
                    return
            if disc.get("sourceType") == "email":
                self.active_publications = self.authorized_email_publications(disc)
                allowed = {p["publicationId"] for p in self.active_publications}
                if not allowed:
                    self.finish(disc, route, "refused", "email destination no longer permits this publication")
                    return
                route["publications"] = {key: value for key, value in route.get("publications", {}).items()
                                          if key in allowed}
                if route.get("decision"):
                    route["decision"]["publications"] = {
                        key: value for key, value in route["decision"].get("publications", {}).items()
                        if key in allowed}
            if not route.get("decision"):
                if self.config["decisions"] == "hold" and not (route.get("combinedJob") or route.get("jobs")):
                    self.enrichment_for(disc, route)   # captured and summarized now; decided once a Cyclotron is bound
                    raise NotPosting()
                if self.config["decisions"] == "direct":
                    self.check_rule(disc)
                    self.enrichment_for(disc, route)
                    self.decide_direct(disc, route)
                else:
                    self.decide(disc, route)
            if not self.deliver_positive(disc, route):
                set_routing(self.store, self.monitor_id, disc, "decided", PARTITION_DECIDED)
                return
            route["completedAt"] = _iso(self.now)
            self.save(route)
            set_routing(self.store, self.monitor_id, disc, "routed", None)
            self.counts["routed"] += 1
        except JobRunning:
            return AWAITING
        except JobGivenUp as error:
            self.finish(disc, route, "undecided", str(error))
        except (NotPosting, EnrichmentPending):
            return None
        except AllBindingsNotReady:
            self.finish(disc, route, "parked", "every binding is waiting for a classifier")
        except ItemExcluded as error:
            self.finish(disc, route, "routed", str(error))
        except ItemRefused as error:
            self.finish(disc, route, "refused", str(error))
        except ItemUncertain as error:
            self.finish(disc, route, "uncertain", str(error))
        except ItemRetryLater as error:
            self._still_running |= route_job_ids(route)   # the lab answered something that may clear: its jobs wait before they are asked about again
            self.back_off(route, str(error))
        except ItemInvalid as error:
            self.finish(disc, route, "error", str(error))
        finally:
            self.active_publications = original_active_publications
            self.settle_pointers(disc, route, before, fresh_before)

    def prefetch_prediction_reads(self, candidates: list[dict]) -> None:
        """Read the Reference of every prediction request in the pass, and the relations of those that may need a decision copied, 25 to a request,
        so `prediction_needed` does not spend two requests per request. A failed batch only means the per-item reads run as before."""
        from .batched_reads import current_relations_of_many, references_by_id
        if self.config["mode"] != "live" or self.config["decisions"] != "cyclotron":
            return
        by_publication: dict[str, list[str]] = {}
        for disc in candidates:
            if is_prediction_request(disc):
                by_publication.setdefault(disc["predictFor"]["publicationId"], []).append(disc["predictFor"]["referenceId"])
        for publication_id, reference_ids in by_publication.items():
            publication = self.publications.get(publication_id)
            if publication is None:
                continue
            try:
                client = self.client(publication)
                found = references_by_id(client, reference_ids)
                open_rows = [row for row in found.values() if row.get("versionState", "current") == "current"
                             and row.get("curationStatus") != "archived" and not has_real_prediction(row)]
                relations = current_relations_of_many(client, open_rows)
            except Exception as error:   # noqa: BLE001 - the per-item reads still work
                print(json.dumps({"prefetch": "prediction_reads_failed", "publicationId": publication_id, "reason": short(error)}))
                continue
            for reference_id in reference_ids:
                self._prefetched_references[(publication_id, reference_id)] = found.get(reference_id)
            for row in open_rows:
                self._prefetched_relations[(publication_id, row["id"])] = relations.get(str(row.get("lineageId")), [])

    def prediction_needed(self, publication: dict, disc: dict, route: dict) -> bool:
        """False, with the request finished, when there is nothing to decide: the Reference is gone, is not the current version, is archived, already has
        a prediction, or already has a decision that only needs copying onto the row. Costs one read of the Reference and one of its relations; no
        Cyclotron call."""
        from .ideas.digest import relevance_of
        from .reference_feed_keys import original_prediction_fields
        client = self.client(publication)
        read_key = (publication["publicationId"], disc["predictFor"]["referenceId"])
        if read_key in self._prefetched_references:   # read in a batch at the start of the pass; used once
            reference = self._prefetched_references.pop(read_key)
        else:
            reference = client.get_record("Reference", disc["predictFor"]["referenceId"])
        if not reference or reference.get("corpusId") != publication["corpusId"] or reference.get("sourceUri") != disc["canonicalUrl"]:
            self.finish(disc, route, "refused", "the Reference is missing or does not match the request")
            return False
        if reference.get("versionState", "current") != "current" or reference.get("curationStatus") == "archived":
            self.finish(disc, route, "refused", "the Reference is archived or no longer the current version")
            return False
        if has_real_prediction(reference):   # a finite number on the row; a time without one is still hidden (home_page/export.stored_prediction)
            self.counts["predictionSkipped"] += 1
            self.finish(disc, route, "routed", "the Reference already has a prediction")
            return False
        prefetched = self._prefetched_relations.pop((publication["publicationId"], reference["id"]), None) if reference.get("lineageId") else None
        decision = relevance_of(prefetched if prefetched is not None
                                else client.list_by_index("semanticRelationsBySubjectState", f"reference#{reference.get('lineageId') or reference['id']}#current"))
        if decision:   # decided before (the sweep, an older delivery) but the row never got the number: copy it, do not ask the Cyclotron again
            fields = original_prediction_fields(
                {k: v for k, v in reference.items() if k != "predictionDecidedAt"}, label=decision["label"], positive_label=decision.get("positiveLabel") or publication["positiveLabel"],
                confidence=decision["confidence"] if decision.get("confidence") is not None else decision.get("score"),
                decided_at=decision.get("decidedAt") or _iso(self.now))
            if fields:
                client.update_record("Reference", {"id": reference["id"], **fields})
            self.counts["predictionSkipped"] += 1
            self.finish(disc, route, "routed", "the Reference already had a decision; its prediction was copied onto the row")
            return False
        return True

    def back_off(self, route: dict, reason: str):
        """The lab refused the story for a non-permanent reason: keep it where it is, record the refusal, and ask
        again after an exponential backoff (REFUSAL_BACKOFF_FIRST * 2**n, capped at REFUSAL_BACKOFF_MAX). Never final."""
        refusals = int(route.get("refusals", 0))
        route["refusals"] = refusals + 1
        route["nextAttemptAt"] = int(self.now + min(REFUSAL_BACKOFF_FIRST * 2 ** min(refusals, 32), REFUSAL_BACKOFF_MAX))
        route["lastRefusal"] = {"message": reason[:300], "at": _iso(self.now), "refusals": refusals + 1}
        self.save(route)
        self.counts["backedOff"] += 1

    def finish(self, disc: dict, route: dict, routing: str, reason: str):
        route["final"] = {"routing": routing, "reason": reason[:300], "at": _iso(self.now)}
        if is_prediction_request(disc) and routing != "routed":
            self.counts["predictionFailed"] += routing != "parked"   # a prediction that did not happen is counted and logged, never silent (a parked one is waiting, and retried)
            print(json.dumps({"referencePrediction": routing, "reason": reason[:200], "referenceId": disc["predictFor"]["referenceId"],
                              "publicationId": disc["predictFor"]["publicationId"], "retry": routing == "parked"}))
        partition = None
        if selected_lane(disc) and routing == "parked":
            # Criteria can become ready later. Keep this exact job in its own lane;
            # ordinary backfill must never be needed to recover a selected Reference.
            publication_id = (disc.get("editorSelectedReference") or disc["predictFor"])["publicationId"]
            retry_at = max(int(self.now + 300), int((self.park(publication_id) or {}).get("nextProbeAt", 0)))
            route["nextAttemptAt"] = retry_at
            disc = {**disc, "gsi1sk": f"{_iso(retry_at)}#{disc['sourceId']}#{int(disc['revision']):06d}"}
            partition = selected_lane(disc)
        self.save(route)
        set_routing(self.store, self.monitor_id, disc, routing, partition)
        self.counts[routing] += 1

    # sweep ----------------------------------------------------------------------------------------

    def sweep(self) -> dict:
        """Post every candidate's job without waiting, then collect what finishes inside the collect window."""
        status, stopped = "complete", None
        errors: list = []
        if self.lab_paused():
            return self.paused_result()
        if self.config["mode"] == "live":
            self.settle_expired()
            self.retry_deferred()
        candidates = self.candidates()
        request_meter.add_units(len(candidates))
        if self.config["mode"] == "live" and self.config["decisions"] == "cyclotron" and not self.holding:
            try:
                self.backfill()
            except StopSweep as stop:
                return {"status": "stopped", "stoppedBy": stop.code, "errors": self.with_lab_errors([]),
                        "waitingForClassifier": self.waiting_for_classifier()}
            self.nowait = True
        awaiting: list[dict] = []
        for index, disc in enumerate(candidates):
            if index % PREFETCH_WINDOW == 0:
                self.prefetch_prediction_reads(candidates[index:index + PREFETCH_WINDOW])
            if self.time_left() < MIN_REMAINING_SECONDS:
                status, stopped = "stopped", "time_budget"
                break
            self.counts["examined"] += 1
            try:
                if (self.dry_run if self.config["mode"] == "dry-run" else self.claimed_live)(disc) == AWAITING:
                    awaiting.append(disc)
            except StopSweep as stop:
                status, stopped = "stopped", stop.code
                break
            except Exception as error:   # one bad item must not hide the rest
                errors.append({"sourceId": disc.get("sourceId"), "message": short(error)})
                self.counts["error"] += 1
        if awaiting and stopped in (None, "time_budget", "run_busy"):   # a busy lab stops new posts, not the collecting
            try:
                awaiting = self.collect_jobs(awaiting, errors)
            except StopSweep as stop:
                status, stopped = "stopped", stop.code
        self.counts["awaiting"] = len(awaiting)
        if errors and status == "complete":
            status = "partial"
        if self.capped and stopped is None:
            status, stopped = "stopped", "max_decisions"   # the canary's cap was reached: later stories were not posted
        if awaiting and stopped is None:
            status, stopped = AWAITING, AWAITING   # jobs are still running at the lab; the collector delivers them
        if self.holding and stopped is None:
            stopped = "decisions_held"   # visible in the receipt: new decisions were not posted
        return {"status": status, "stoppedBy": stopped, "errors": self.with_lab_errors(errors),
                "waitingForClassifier": self.waiting_for_classifier() if self.config["decisions"] == "cyclotron" else []}

    def with_lab_errors(self, errors: list) -> list:
        """The receipt's errors: item errors first, then each non-2xx the lab answered (status + short excerpt)."""
        lab = list(getattr(self.cyclotron, "refusals", None) or [])
        return (errors + lab)[:10]

    def collect_jobs(self, awaiting: list[dict], errors: list) -> list[dict]:
        """Polls the outstanding jobs round-robin with backoff for at most cyclotron.pollSeconds (and never into the
        last MIN_REMAINING_SECONDS of the invocation), delivering each story as its job completes. Returns the stories
        whose jobs are still running. Nothing is posted here that was not already recorded."""
        client = self.cyclotron
        window = self.config["cyclotron"]["pollSeconds"]
        deadline, waited, delay = client.clock() + window, 0.0, 2.0
        while awaiting:
            if (client.clock() + delay > deadline or waited + delay > window
                    or self.time_left() - delay < MIN_REMAINING_SECONDS):
                break
            client.sleep(delay)
            waited += delay
            delay = min(delay * 1.5, 8.0)
            still = []
            for disc in awaiting:
                try:
                    if self.claimed_live(disc) == AWAITING:
                        still.append(disc)
                except StopSweep:
                    raise
                except Exception as error:
                    errors.append({"sourceId": disc.get("sourceId"), "message": short(error)})
                    self.counts["error"] += 1
            awaiting = still
        return awaiting

    def collect(self) -> dict:
        """The safety-net collector task: ask the lab about the jobs that are overdue (their pointer's `nextPollAt` has passed), deliver the finished
        ones, post nothing. The Decision Ready doorbell delivers a decision the moment it is ready; this finds the ones whose bell never came. The overdue
        jobs are read from the due index (a range read that costs what is due, not what waits), one question each; a job still running is pushed out,
        twice as far each time, on its pointer row (see `postpone`), so a stuck job costs O(log t) questions and no write of its route."""
        if self.config["mode"] != "live" or self.config.get("cyclotron") is None:   # a held monitor with a cyclotron block settles what it posted
            return {"status": "complete", "stoppedBy": None, "errors": [], "waitingForClassifier": []}
        if self.lab_paused():
            return self.paused_result()
        self.nowait, self.post_allowed = True, False
        errors: list = []
        pending, routes = [], set()
        for pointer in self.store.due_job_pointers(self.monitor_id, self.now):   # the longest overdue first; the first 429 ends the pass
            if pointer["routeSk"] in routes:
                continue   # a story with several overdue jobs is looked at once
            routes.add(pointer["routeSk"])
            disc = self.store.get_any(self.monitor_id, f"DISC#{pointer['sourceId']}#{int(pointer['revision']):06d}")
            if disc is not None and disc.get("gsi1pk") == gsi_partition(self.monitor_id, PARTITION_COLLECTED):
                pending.append(disc)
            else:
                self._pointers[pointer["jobId"]] = pointer
                self.clear_poll(pointer["jobId"], pointer)   # the story is finished (or gone): nothing waits for this job, so it leaves the index
        self.counts["examined"] = len(pending)
        request_meter.add_units(len(pending))
        status, stopped, still = "complete", None, 0
        try:
            for index, disc in enumerate(pending):
                if self.time_left() < MIN_REMAINING_SECONDS:
                    status, stopped = "stopped", "time_budget"
                    still += len(pending) - index
                    break
                try:
                    still += self.claimed_live(disc) == AWAITING
                except StopSweep:
                    raise
                except Exception as error:
                    errors.append({"sourceId": disc.get("sourceId"), "message": short(error)})
                    self.counts["error"] += 1
        except StopSweep as stop:
            return {"status": "stopped", "stoppedBy": stop.code, "errors": self.with_lab_errors(errors), "waitingForClassifier": []}
        self.counts["awaiting"] = still
        if errors and status == "complete":
            status = "partial"
        if still and stopped is None:
            status, stopped = AWAITING, AWAITING
        return {"status": status, "stoppedBy": stopped, "errors": self.with_lab_errors(errors),
                "waitingForClassifier": self.waiting_for_classifier()}

    # feedback ---------------------------------------------------------------------------------------

    def human_votes(self, publication: dict) -> tuple[list[dict], int]:
        """The publication's current References a person has accepted or rejected, and how many accepted or rejected ones have no recorded actor
        kind (left out, and counted in the pass's result as ``unclassified``). A person's vote is the only thing feedback sends,
        so the pass starts from the votes (a few dozen to a few hundred a publication) and never walks the deliveries (thousands)."""
        client = self.client(publication)
        rows = [row for status in ("accepted", "rejected")
                for row in client.list_by_index("referencesByCurationStatusKey", f"{publication['corpusId']}#{status}", fields=FEEDBACK_VOTE_FIELDS)]
        people, unclassified = tally_votes(row for row in rows if row and row.get("versionState", "current") == "current")
        return list(people), unclassified

    def feedback(self) -> dict:
        """Send every editor's vote on a Reference this monitor delivered to the Cyclotron, with the editor's explanation. A vote that changed
        (another status, a new time or a new explanation) is a new request, so a changed mind reaches the Cyclotron as a correction; a vote
        already sent, or finally refused, is recognised by its receipt and costs one read. A vote the lab holds with other content (409) is
        recorded once as a conflict, with what was sent before, and left.

        Sites are taken in turn, the one whose votes were looked at longest ago first, and each gets an equal share of what time is left (a site that
        finishes early leaves its share to the next), so a site with many votes cannot starve the others. Each site's counts are logged and kept as its
        waiting snapshot (``FBWAITING#<publication>``), which ``monitors feedback-waiting`` reads."""
        result = {"status": "complete", "sent": 0, "pending": 0, "skipped": 0, "failed": 0, "unchanged": 0, "invalid": 0, "conflict": 0, "unclassified": 0, "stoppedBy": None,
                  "skippedByReason": {}, "sites": {}}
        if self.config["mode"] != "live" or not self.config["feedback"]:
            return {**result, "status": "off"}
        if self.lab_paused():
            return {**result, "status": "stopped", "stoppedBy": "lab_backoff"}
        for position, publication in enumerate(self.feedback_site_order()):
            if self.time_left() < MIN_REMAINING_SECONDS:
                result.update(status="stopped", stoppedBy="time_budget")
                break
            sites_left = len(self.publications) - position
            slice_ends_at = self.time_left() - max(self.time_left() - MIN_REMAINING_SECONDS, 0) / sites_left
            site = self.new_feedback_site()
            result["sites"][publication["publicationId"]] = site
            try:
                votes, unclassified = self.human_votes(publication)
                result["unclassified"] += unclassified
            except Exception as error:  # noqa: BLE001 - one publication's unreadable votes must not stop the others
                result["failed"] += 1
                self.count_feedback_skip(result, "votes_unreadable")
                site["unreadable"] = True
                print(json.dumps({"feedback": "votes_unreadable", "publicationId": publication["publicationId"], "reason": short(error)}))
                self.log_feedback_site(publication, site)
                continue
            request_meter.add_units(len(votes))
            site["votes"] = len(votes)
            stopped = None
            for reference in votes:
                if self.time_left() < MIN_REMAINING_SECONDS:
                    result.update(status="stopped", stoppedBy="time_budget")
                    stopped = "time_budget"
                    break
                if self.time_left() < slice_ends_at and sites_left > 1:
                    stopped = "site_share"
                    break
                site["examined"] += 1
                row = self.store.get_any(self.monitor_id, f"DELIV#{publication['publicationId']}#{reference['id']}")
                if row is None:
                    self.count_feedback_skip(result, "no_delivery_row")   # another monitor delivered it, or nobody did; counted so a pile of them is visible
                    self.count_feedback_skip_into(site, "no_delivery_row")
                    continue
                try:
                    outcome = self.feedback_one(publication, row, reference, site)
                except StopSweep as stop:
                    result.update(status="stopped", stoppedBy=stop.code)
                    stopped = stop.code
                    break
                except Exception as error:  # noqa: BLE001
                    result["failed"] += 1
                    site["failed"] += 1
                    print(json.dumps({"feedback": "failed", "publicationId": publication["publicationId"], "referenceId": row["referenceId"], "reason": short(error)}))
                    continue
                result[outcome] += 1
                if outcome in ("sent", "pending", "invalid", "conflict"):
                    site[outcome] += 1
            site["leftOver"] = len(votes) - site["examined"]
            site["stoppedBy"] = stopped
            for reason, count in site["skippedByReason"].items():
                if reason != "no_delivery_row":
                    self.count_feedback_skip(result, reason)
            self.log_feedback_site(publication, site)
            self.keep_feedback_waiting(publication, site)
            if result["stoppedBy"]:
                break
        if result["status"] == "complete" and any(result["skippedByReason"].get(reason) for reason in FEEDBACK_SKIPS_THAT_LEAVE_VOTES_UNSENT):
            result["status"] = "partial"
        if result["status"] == "complete" and (result["failed"] or any(site["leftOver"] for site in result["sites"].values())):
            result["status"] = "partial"
        return result

    def feedback_site_order(self) -> list[dict]:
        """The publications with the one whose votes were looked at longest ago first (never looked at counts as longest ago)."""
        def looked_at(publication: dict) -> str:
            return str((self.store.get_any(self.monitor_id, f"FBWAITING#{publication['publicationId']}") or {}).get("asOf") or "")

        return sorted(self.publications.values(), key=looked_at)

    @staticmethod
    def new_feedback_site() -> dict:
        return {"votes": 0, "examined": 0, "sent": 0, "alreadySent": 0, "invalid": 0, "conflict": 0, "corrected": 0, "stale": 0, "pending": 0, "failed": 0, "leftOver": 0,
                "skippedByReason": {}, "stoppedBy": None, "unreadable": False}

    @staticmethod
    def feedback_waiting_of(site: dict) -> int:
        """The votes of this site that still have no final receipt: its votes less the ones with a final receipt and the ones this monitor never delivered. When
        the site was not looked at to the end this counts the unexamined ones too, so it is the most that can be waiting."""
        done = site["alreadySent"] + site["sent"] + site["invalid"] + site["conflict"] + site["stale"] + site["skippedByReason"].get("criteria_changed", 0)
        return max(site["votes"] - done - site["skippedByReason"].get("no_delivery_row", 0), 0)

    def log_feedback_site(self, publication: dict, site: dict) -> None:
        print(json.dumps({"feedback": "site", "publicationId": publication["publicationId"], "votes": site["votes"], "examined": site["examined"], "sent": site["sent"],
                          "alreadySent": site["alreadySent"], "invalid": site["invalid"], "conflict": site["conflict"], "corrected": site["corrected"], "stale": site["stale"], "pending": site["pending"],
                          "failed": site["failed"], "leftOver": site["leftOver"], "waiting": self.feedback_waiting_of(site), "skipped": site["skippedByReason"],
                          "stoppedBy": site["stoppedBy"]}, sort_keys=True))

    def keep_feedback_waiting(self, publication: dict, site: dict) -> None:
        self.store.put_any(self.monitor_id, {
            "pk": pk(self.monitor_id), "sk": f"FBWAITING#{publication['publicationId']}", "publicationId": publication["publicationId"], "asOf": _iso(self.now),
            "votes": site["votes"], "waiting": self.feedback_waiting_of(site), "complete": site["leftOver"] == 0, "examined": site["examined"],
            "alreadySent": site["alreadySent"], "sent": site["sent"], "invalid": site["invalid"], "conflict": site["conflict"], "stale": site["stale"],
            "noDeliveryRow": site["skippedByReason"].get("no_delivery_row", 0), "noItemRevision": site["skippedByReason"].get("no_item_revision", 0),
            "runId": self.run_id})

    @staticmethod
    def count_feedback_skip(result: dict, reason: str) -> None:
        result["skippedByReason"][reason] = result["skippedByReason"].get(reason, 0) + 1

    def auto_accept(self, publication_id: str | None = None) -> dict:
        """Per publication: accept confident pending References nobody voted on (src/papyrus_content/auto_accept.py). On unless the
        publication's `autoAccept` says `enabled: false`; live mode only. One JSON log line per publication. It runs as its own task, one
        invocation per publication with the whole time budget, so no earlier stage of a routing run can use the time up."""
        results: dict = {}
        if self.config["mode"] != "live" or self.config["decisions"] != "cyclotron":
            return results   # a rule monitor has no confidence; its deliveries are accepted on delivery (accept_by_rule)
        for publication in self.publications.values():
            policy = publication.get("autoAccept")
            if not policy or not policy["enabled"] or publication_id not in (None, publication["publicationId"]):
                continue
            if self.time_left() < MIN_REMAINING_SECONDS:
                result = {"publicationId": publication["publicationId"], "status": "skipped", "reason": "time budget"}
            else:
                try:
                    result = auto_accept_pass(self.client(publication), self.store, self.monitor_id, publication, now=datetime.fromtimestamp(self.now, timezone.utc),
                                              out_of_time=lambda: self.time_left() < MIN_REMAINING_SECONDS)
                except Exception as error:  # noqa: BLE001 - never fails the run
                    result = {"publicationId": publication["publicationId"], "status": "failed", "reason": short(error)}
            results[publication["publicationId"]] = result
            print(json.dumps({"autoAccept": result["status"], **result}))
        return results

    def automation_handled_references(self, publication: dict) -> set[str]:
        """The Reference ids an Automation of this publication has really taken on: a monitor-triggered Automation's trigger rows (and Run now rows)
        that name a Reference and whose procedure run is recorded as completed, deferred to start, or in flight (begun inside the run's timeout plus grace,
        so a run whose outcome was never recorded cannot hold a Reference for ever). A started-and-failed, skipped or not-triggered row handles nothing.
        An Automation merely configured for the monitor contributes nothing. Any failure to read gives the empty set: the Reference is then drafted."""
        pid = publication["publicationId"]
        try:
            rows = self._automation_rows.get(pid)
            if rows is None:
                rows = self._automation_rows[pid] = self.client(publication).list_records("Automation")
        except Exception:
            return set()
        handled: set[str] = set()
        for automation in rows or []:
            try:
                trigger = parse_json(automation.get("trigger"), {})
                config = trigger.get("config") if isinstance(trigger, dict) else None
                if automation.get("enabled") is False or not (isinstance(trigger, dict) and trigger.get("kind") == "monitor" and isinstance(config, dict)):
                    continue
                if config.get("publicationId") not in (None, pid) or not config.get("monitorId") or not automation.get("procedureKey") or not isinstance(automation.get("id"), str):
                    continue
                window = effective_timeout(limits_of(automation)) + GRACE_SECONDS
                found = self.store.query_prefix(config["monitorId"], trigger_prefix(pid, automation["procedureKey"])) \
                    + self.store.query_prefix(config["monitorId"], manual_prefix(automation["id"]))
                for row in found:
                    if not row.get("referenceId"):
                        continue
                    status = row.get("status")
                    if status in ("completed", STATUS_DEFERRED) or (status in IN_FLIGHT and in_flight_count([row], now=self.now, window_seconds=window)):
                        handled.add(str(row["referenceId"]))
            except Exception:
                continue
        return handled

    def monitor_stories(self, publication_id: str | None = None, plan_id: str | None = None) -> dict:
        """Daily, per publication: a cited story draft for every accepted, monitored, not yet drafted Reference (src/papyrus_content/monitoring_stories.py).
        On unless the publication's `monitorStories` says `enabled: false`; live mode only. Bounded only by the Lambda's remaining time (shared
        equally by the publications still to run, so none starves another; a publication the time stopped gets another turn while time is
        left) and a filing error. Its spend is the site's like any agent's: the spend brake is asked before a publication's paid work starts (halted or at
        the site's budget it waits and says so), and what each run spent is added to the spend ledger and judged by the unusual-cost flag
        (monitor_stories_spend.py). One JSON log line per publication, after the last pass.
        With `publication_id` only that publication runs, and it has the whole time budget to itself. With `plan_id` too it is the FOLLOW-UP of a plan the earlier
        invocation could not write in full (ideas/story_plan.py): it continues that plan, or does nothing when the plan has finished."""
        results: dict = {}
        if self.config["mode"] != "live":
            return results   # dry-run mode never writes to a publication
        empty = {"drafted": 0, "candidates": 0, "notAccepted": 0, "skipped": 0, "stoppedBy": None, "packs": 0, "ideasFromPacks": 0, "packsSkippedNoNewEvidence": 0, "packDetails": [],
                 "indexed": 0, "conceptCardsWritten": 0, "suggestionsQueued": 0, "suggestionsSkippedReason": None}
        queue = []
        for publication in self.publications.values():
            pid = publication["publicationId"]
            if publication_id is not None and pid != publication_id:
                continue
            if not (publication.get("monitorStories") or {}).get("enabled", True):
                results[pid] = {"publicationId": pid, "status": "disabled", **empty}
            elif self.story_transport is None and self.story_queue is None:   # with a story queue the model key is the worker's, not this plan's
                results[pid] = {"publicationId": pid, "status": "skipped", "reason": "openai_not_configured", **empty}
            else:
                queue.append(publication)
        passes = 0
        leads_started: set = set()

        def start_leads(publication: dict) -> None:
            """Once for each publication of the daily run, whatever its plan does (waits, is at its budget, fails): the leads cost nothing and are the day's. A follow-up starts none."""
            if self.start_story_leads is None or plan_id is not None or publication["publicationId"] in leads_started:
                return
            leads_started.add(publication["publicationId"])
            try:
                self.start_story_leads(publication["publicationId"])
            except Exception as error:  # noqa: BLE001 - never fails the plan; the day has no leads, and the flag says so
                self.report_story_leads(publication, {"publicationId": publication["publicationId"], "status": "failed", "reason": f"the task could not be started: {short(error)}"})

        while queue:
            again = []
            for index, publication in enumerate(queue):
                pid = publication["publicationId"]
                if self.time_left() < MIN_REMAINING_SECONDS:
                    results.setdefault(pid, {"publicationId": pid, "status": "skipped", "reason": "time budget", **empty, "stoppedBy": "time"})
                    continue
                # This publication may use an equal share of the time left for the publications still to run in this pass; what it
                # leaves passes on to the next, and a publication the time stopped comes round again in the next pass.
                share = (self.time_left() - MIN_REMAINING_SECONDS) / (len(queue) - index)
                stop_at = max(self.time_left() - share, MIN_REMAINING_SECONDS)
                # The vector pass (index, suggestions) comes first but is held to the first half of this share, so a big backlog of vectors cannot starve the drafting;
                # what it does not finish is saved and continues next run, or after the drafting if time is left.
                # A publication's share, in three parts: the vector pass the first quarter, reading the signals the next sixth, and the rest (more than half) for
                # drafting, which is what the run is for. What the vector pass does not finish continues after the drafting if time is left.
                span = self.time_left() - stop_at
                vector_stop_at = stop_at + span * 0.75
                signal_stop_at = stop_at + span * (0.75 - 1 / 6)
                try:
                    stop, site = self.paid_work_stop(publication)
                except Exception as error:  # noqa: BLE001 - never fails the run (the brake reads the ledger and the policy, and may raise the budget flag)
                    results[pid] = {"publicationId": pid, "status": "failed", "reason": short(error), **empty}
                    start_leads(publication)
                    continue
                if stop is not None:
                    start_leads(publication)
                    results[pid] = {"publicationId": pid, **empty, **stop.as_line()}
                    continue
                try:
                    options = dict(
                        transport=self.story_transport,
                        now=datetime.fromtimestamp(self.now + passes, timezone.utc),   # a pass's run id (and so its review request) is its own
                        out_of_time=lambda stop_at=stop_at: self.time_left() < stop_at,
                        vector_out_of_time=lambda vector_stop_at=vector_stop_at: self.time_left() < vector_stop_at,
                        signal_out_of_time=lambda signal_stop_at=signal_stop_at: self.time_left() < signal_stop_at,
                        handled_references=self.automation_handled_references(publication), embedding_key=self.embedding_key,
                        retry_memory=self.retry_memory(pid), on_summary_written=self.suggestion_sender(pid),
                        read_watermark=lambda pid=pid: (self.store.get_any(self.monitor_id, watermark_sort_key(pid)) or {}).get("watermark"),
                        write_watermark=lambda value, pid=pid: self.store.put_any(
                            self.monitor_id, {"pk": pk(self.monitor_id), "sk": watermark_sort_key(pid), "watermark": value, "updatedAt": _iso(self.now)}))
                    if self.story_queue is not None:
                        # The plan: read once, queue each step; a worker drafts one step per invocation (ideas/story_plan.py).
                        sqs, queue_url = self.story_queue
                        result = self.story_planner(self.client(publication), publication, store=self.store, monitor_id=self.monitor_id, sqs=sqs, queue_url=queue_url,
                                                    write_out_of_time=lambda: self.time_left() < PLAN_RESERVE_SECONDS, continue_plan=plan_id,
                                                    start_leads=lambda publication=publication: start_leads(publication), **options)
                    else:
                        result = self.story_drafter(self.client(publication), publication, **options)
                except Exception as error:  # noqa: BLE001 - never fails the run
                    result = {"publicationId": pid, "status": "failed", "reason": short(error), **empty}
                start_leads(publication)   # when the plan failed before it did, or the drafting ran in this process
                self.count_spending(publication, site, result)
                earlier = results.get(pid)
                if earlier:   # a later pass: the totals add up, the candidates are those the run started with, the rest is the latest pass's
                    for key in ("drafted", "attempted", "failedTheCheck", "duplicates", "skipped", "ideasFromPacks", "indexed", "conceptCardsWritten", "suggestionsQueued"):
                        result[key] = result.get(key, 0) + earlier.get(key, 0)
                    result["packDetails"] = [*earlier.get("packDetails", []), *result.get("packDetails", [])]
                    result["costUsd"] = round((result.get("costUsd") or 0) + (earlier.get("costUsd") or 0), 6)
                    for key in ("candidates", "notAccepted", "notMonitored", "handledByAutomation", "packs", "packsSkippedNoNewEvidence"):
                        if key in earlier:
                            result[key] = earlier[key]
                results[pid] = result
                if result["stoppedBy"] == "time" and result["status"] != "failed" and result["drafted"] > (earlier or {}).get("drafted", 0):
                    again.append(publication)
            passes += 1
            queue = again if self.time_left() >= 2 * MIN_REMAINING_SECONDS else []
        for result in results.values():
            print(json.dumps({"monitorStories": result["status"], "monitorId": self.monitor_id, **result}))
        return results

    def story_leads(self, publication_id: str | None = None) -> dict:
        """The day's story leads of each publication, read whole and written to its storage bucket (``monitoring_stories.write_story_leads``). Live mode only. It starts no
        paid work, so no spend brake is asked. A publication whose leads were not written is a failed run: the receipt says so, and one flag tells the editors."""
        results: dict = {}
        if self.config["mode"] != "live":
            return results
        for publication in self.publications.values():
            pid = publication["publicationId"]
            if publication_id is None or pid == publication_id:
                results[pid] = write_story_leads(self.client(publication), publication, now=datetime.fromtimestamp(self.now, timezone.utc),
                                                 out_of_time=lambda: self.time_left() < MIN_REMAINING_SECONDS)
                self.report_story_leads(publication, results[pid])
        return results

    def report_story_leads(self, publication: dict, result: dict) -> None:
        """Raises or closes the publication's story leads flag and prints the one log line of the run."""
        from .ideas.review import settle_leads_flag

        if result["status"] != "disabled":
            result["flag"] = settle_leads_flag(self.client(publication), result, day=_iso(self.now)[:10])
        print(json.dumps({"storyLeads": result["status"], "monitorId": self.monitor_id, **result}))

    def paid_work_stop(self, publication: dict):
        """The spend brake's answer for one publication's monitor stories: (None, the site's policy) when its paid work may start, else (why not, None)."""
        from .monitor_stories_spend import INDEX_RESPONSIBILITY, PaidWorkStop
        from .spend_brake import SPEND_UNREADABLE

        if self.monitor_stories_spend is None:
            return PaidWorkStop(SPEND_UNREADABLE, "The spend ledger is not configured for this router, so no paid work starts: none is started without a way to "
                                                  "count and limit its cost."), None
        return self.monitor_stories_spend.stop_before_paid_work(publication, self.client(publication), INDEX_RESPONSIBILITY)

    def count_spending(self, publication: dict, site, result: dict) -> None:
        """Adds each run the publication's monitor stories spent on (``spending``) to the spend ledger, once, judged by the unusual-cost flag. A count that fails
        is on the log line (``spendNotCounted``): the run's work is kept, and the failure is a person's to look at."""
        from .monitor_stories_spend import RunSpend

        for entry in result.get("spending") or []:
            try:
                self.monitor_stories_spend.count(self.client(publication), site, RunSpend.from_dict(entry))
            except Exception as error:  # noqa: BLE001 - the drafted work stays; the log line says what was not counted
                result.setdefault("spendNotCounted", []).append({"runId": entry.get("runId"), "reason": short(error)})

    def suggestion_sender(self, publication_id: str) -> Callable[[list[dict]], None] | None:
        """The vector pass's hook for one publication: one message on the suggestion queue for each Reference summary vector it stores (None when the router has no queue)."""
        if self.suggest_queue is None:
            return None
        sqs, queue_url = self.suggest_queue
        return queue_sender(self.monitor_id, publication_id, sqs, queue_url)

    def suggest_unchecked(self, publication_id: str | None, write: bool) -> dict:
        """By hand, once per publication: the References with no recorded suggestion check (a scan of the publication's accepted and pending References, nothing
        schedules it), and, only with ``write`` true, one audit message each on the suggestion queue. Live mode only; one JSON log line per publication."""
        results: dict = {}
        if self.config["mode"] != "live":
            return results
        for publication in self.publications.values():
            pid = publication["publicationId"]
            if publication_id is not None and pid != publication_id:
                continue
            try:
                sqs, url = self.suggest_queue or (None, None)
                results[pid] = {"status": "complete", **queue_unchecked(self.client(publication), self.store, self.monitor_id, publication, write=write, sqs=sqs, queue_url=url)}
            except Exception as error:  # noqa: BLE001 - never fails the run
                results[pid] = {"publicationId": pid, "status": "failed", "reason": short(error)}
        for result in results.values():
            print(json.dumps({"suggestUnchecked": result["status"], "monitorId": self.monitor_id, **result}))
        return results

    def research_assignments(self, publication_id: str | None = None) -> dict:
        """Per publication that turned it on: run the research assignments editors gave Stories in the newsroom (src/papyrus_content/research_assignments_worker.py).
        Live mode only. Bounded by the Lambda's remaining time: it stops before the deadline and leaves the rest open for the next run."""
        results: dict = {}
        if self.config["mode"] != "live":
            return results
        for publication in self.publications.values():
            pid = publication["publicationId"]
            if publication_id is not None and pid != publication_id:
                continue
            if not (publication.get("researchAssignments") or {}).get("enabled"):
                results[pid] = {"publicationId": pid, "status": "skipped", "reason": "research assignments are off"}
                continue
            if self.time_left() < MIN_REMAINING_SECONDS:
                results[pid] = {"publicationId": pid, "status": "skipped", "reason": "time budget", "stoppedBy": "time"}
                continue
            try:
                results[pid] = run_research_assignments(self.client(publication), publication, now=datetime.fromtimestamp(self.now, timezone.utc),
                                                        out_of_time=lambda: self.time_left() < MIN_REMAINING_SECONDS, time_left=self.time_left)
            except Exception as error:  # noqa: BLE001 - never fails the run
                results[pid] = {"publicationId": pid, "status": "failed", "reason": short(error)}
        for result in results.values():
            print(json.dumps({"researchAssignments": result["status"], "monitorId": self.monitor_id, **result}))
        return results

    def retry_memory(self, publication_id: str):
        """The monitor-stories task's memory of rejected drafts (ideas/retry_memory.py), one row per Reference or pack in the router's own table."""
        from .ideas import retry_memory as retry_rules

        def recall(subject: str):
            return self.store.get_any(self.monitor_id, retry_rules.sort_key(publication_id, subject))

        def remember(subject: str, record) -> None:
            self.store.put_any(self.monitor_id, {"pk": pk(self.monitor_id), "sk": retry_rules.sort_key(publication_id, subject), **record})

        return retry_rules.CallbackMemory(recall, remember)

    def rotate(self, row: dict, note: str):
        """Move a checked row to the back of the queue so one stuck row cannot starve the rest."""
        row = {**row, "lastCheckedAt": _iso(self.now), "lastNote": note[:300],
               "gsi1sk": f"{_iso(self.now)}#{row['publicationId']}#{row['referenceId']}"}
        self.store.put_any(self.monitor_id, row)

    def feedback_one(self, publication: dict, row: dict, reference: dict, site: dict | None = None) -> str:
        """Send one editor's vote on one delivered Reference. Returns the pass's outcome word: sent, unchanged (this vote already has a final
        receipt), skipped (it cannot be sent), failed or pending (try again next run: the request id stays the same).

        Feedback goes out under the publication's CURRENT binding revision, not the one stored when the item was decided: the lab refuses a
        stale revision (409 "publication binding changed") after a cutover. The request id is a hash of the Reference, the vote's status and
        time and the editor's explanation (when there is one), never the revision: a retry is the same request, a changed vote is a new one,
        and a vote without an explanation keeps the id it has always had."""
        status = reference.get("curationStatus")
        if status not in ("accepted", "rejected") or not is_person_vote(reference):
            self.count_feedback_skip_into(site, "not_a_counted_vote")
            return "skipped"
        actor = person_of_vote(reference)
        updated_at = str(reference.get("curationStatusUpdatedAt") or reference.get("updatedAt") or "")
        explanation = str(reference.get("curationStatusReason") or "").strip()
        label = publication["positiveLabel"] if status == "accepted" else publication["negativeLabel"]
        identity = [row["referenceId"], status, updated_at] + ([explanation] if explanation else []) \
            + ([f"redecided:{row['redecidedRunId']}"] if row.get("redecidedRunId") else [])   # a decision sent again under a newer run: the vote goes again, against it
        legacy_request_id = sha256("\n".join(identity).encode()).hexdigest()
        item_request_id = sha256("\n".join(identity + [f"item:{self.monitor_id}:{row['itemId']}"]).encode()).hexdigest()
        legacy_receipt = self.store.get_any(self.monitor_id, f"FB#{legacy_request_id}")
        request_id = legacy_request_id if legacy_receipt_still_decides(legacy_receipt) else item_request_id
        body = {"contractVersion": CONTRACT_VERSION, "operation": "feedback",
                "requestId": request_id,
                "payload": {"bindingRevision": self.config["cyclotron"]["bindingRevision"], "itemId": row["itemId"],
                            "itemRevision": (row.get("source") or {}).get("revision"), "output": row["output"],
                            "label": label, "caller": publication["site"],
                            "reviewer": editor_subject(publication["publicationId"], actor),
                            **({"comment": explanation} if explanation else {})}}
        done = self.store.get_any(self.monitor_id, f"FB#{body['requestId']}")
        if done and done.get("outcome") in FINAL_FEEDBACK_OUTCOMES:
            self.count_feedback_receipt_into(site, done["outcome"])
            return "unchanged"   # this exact vote has its final receipt
        if body["payload"]["itemRevision"] is None:
            print(json.dumps({"feedback": "no_item_revision", "publicationId": publication["publicationId"], "referenceId": row["referenceId"]}))
            self.count_feedback_skip_into(site, "no_item_revision")
            return "skipped"
        validate_request(body)
        current = str(self.config["cyclotron"]["bindingRevision"])
        voted = row.get("criteriaFingerprint")
        latest = (self.store.get_any(self.monitor_id, f"CRIT#{publication['publicationId']}") or {}).get("criteriaFingerprint")
        if voted and latest:   # the fingerprint decides; criteriaSince is only the fallback when either one is unknown
            changed, basis = voted != latest, {"votedFingerprint": voted, "currentFingerprint": latest}
        else:
            since = publication.get("criteriaSince", current)   # default: only votes under the current revision count
            changed, basis = not criteria_unchanged(row.get("bindingRevision"), since), {"criteriaSince": since}
        if changed:
            self.store.put_any(self.monitor_id, {
                "pk": pk(self.monitor_id), "sk": f"FB#{body['requestId']}", "requestId": body["requestId"],
                "publicationId": publication["publicationId"], "referenceId": row["referenceId"],
                "outcome": "stale", "code": "criteria changed since this vote", "votedUnder": str(row.get("bindingRevision")),
                **basis, "sentAt": _iso(self.now), "runId": self.run_id})
            self.store.put_any(self.monitor_id, self.settled(row, "stale"))
            self.count_feedback_skip_into(site, "criteria_changed")
            return "skipped"
        receipt = {"pk": pk(self.monitor_id), "sk": f"FB#{body['requestId']}", "requestId": body["requestId"],
                   "publicationId": publication["publicationId"], "referenceId": row["referenceId"],
                   "curationStatus": status, "label": label, "output": row["output"], "itemId": row["itemId"],
                   "explained": bool(explanation), "itemRevision": body["payload"]["itemRevision"], "sentAt": _iso(self.now), "runId": self.run_id,
                   "commentDigest": comment_digest(explanation), "bindingRevision": str(body["payload"]["bindingRevision"])}
        try:
            response = self.cyclotron.feedback(publication["publicationId"], body)
        except ItemRefused as error:
            self.store.put_any(self.monitor_id, {**receipt, "outcome": "refused", "code": str(error)})
            self.store.put_any(self.monitor_id, self.settled(row, "refused"))
            return "invalid"
        except FeedbackConflict as error:
            return self.feedback_after_conflict(publication, row, body, receipt, error, site)
        except ItemInvalid as error:
            self.store.put_any(self.monitor_id, {**receipt, "outcome": "invalid", "code": str(error)})
            self.store.put_any(self.monitor_id, self.settled(row, "invalid"))
            return "invalid"
        except ItemUncertain as error:   # safe to retry later: same requestId
            print(json.dumps({"feedback": "uncertain", "publicationId": publication["publicationId"], "referenceId": row["referenceId"], "reason": short(error)}))
            return "pending"
        except StopSweep as stop:
            if stop.code != "binding_changed":
                raise
            # the body was logged by classify; the next run asks again under the then-current revision
            print(json.dumps({"feedback": "binding_changed", "detail": str(stop.detail), "publicationId": publication["publicationId"],
                              "referenceId": row["referenceId"], "revision": body["payload"]["bindingRevision"]}))
            return "failed"
        self.store.put_any(self.monitor_id, {**receipt, "outcome": "sent",
                                             "response": {k: response[k] for k in ("status", "feedbackId", "accepted") if k in response
                                                          and isinstance(response[k], (str, bool, int))}})
        self.store.put_any(self.monitor_id, self.settled(row, "sent") | {"feedbackRequestId": body["requestId"], "feedbackAt": _iso(self.now)})
        return "sent"

    def feedback_after_conflict(self, publication: dict, row: dict, body: dict, receipt: dict, error: Exception, site: dict | None) -> str:
        """The lab holds a vote under this request id with other content. When the label or the comment really differs from the vote this row last
        sent, the editor changed their mind and the new vote goes as a correction under its own request id (derived from the corrected content, so a
        retry of the same correction is the same request). When only a revision differs the lab keeps the vote it has: one conflict receipt, nothing more."""
        earlier = self.store.get_any(self.monitor_id, f"FB#{row['feedbackRequestId']}") if row.get("feedbackRequestId") else None
        before = {key: earlier[key] for key in ("requestId", "curationStatus", "label", "explained", "commentDigest", "itemRevision", "bindingRevision", "sentAt") if earlier and key in earlier}
        now = {"label": body["payload"]["label"], "explained": "comment" in body["payload"], "commentDigest": receipt["commentDigest"],
               "itemRevision": body["payload"]["itemRevision"], "bindingRevision": str(body["payload"]["bindingRevision"])}
        differs = changed_vote_fields(before, now)
        print(json.dumps({"feedback": "conflict", "publicationId": publication["publicationId"], "referenceId": row["referenceId"], "reason": short(error),
                          "now": now, "before": before, "changed": differs}))
        if differs["label"] or differs["comment"]:
            correction = {**body, "requestId": correction_request_id(body["requestId"], now["label"], now["commentDigest"])}
            validate_request(correction)
            corrected_receipt = {**receipt, "sk": f"FB#{correction['requestId']}", "requestId": correction["requestId"], "correctionOf": body["requestId"]}
            try:
                response = self.cyclotron.feedback(publication["publicationId"], correction)
            except ItemUncertain as uncertain:
                print(json.dumps({"feedback": "uncertain", "publicationId": publication["publicationId"], "referenceId": row["referenceId"], "reason": short(uncertain)}))
                return "pending"
            except ItemInvalid as refusal:
                self.store.put_any(self.monitor_id, {**receipt, "outcome": "conflict", "code": str(error), "correctionRefused": str(refusal)[:300], "earlier": before, "changed": differs})
                self.store.put_any(self.monitor_id, self.settled(row, "conflict"))
                return "conflict"
            self.store.put_any(self.monitor_id, {**corrected_receipt, "outcome": "sent",
                                                 "response": {k: response[k] for k in ("status", "feedbackId", "accepted") if k in response and isinstance(response[k], (str, bool, int))}})
            self.store.put_any(self.monitor_id, {**receipt, "outcome": "conflict", "code": str(error), "correctedBy": correction["requestId"], "earlier": before, "changed": differs})
            self.store.put_any(self.monitor_id, self.settled(row, "sent") | {"feedbackRequestId": correction["requestId"], "feedbackAt": _iso(self.now)})
            if site is not None:
                site["corrected"] += 1
            print(json.dumps({"feedback": "corrected", "publicationId": publication["publicationId"], "referenceId": row["referenceId"], "changed": differs}))
            return "sent"
        self.store.put_any(self.monitor_id, {**receipt, "outcome": "conflict", "code": str(error), "earlier": before, "changed": differs})
        self.store.put_any(self.monitor_id, self.settled(row, "conflict"))
        return "conflict"

    @staticmethod
    def count_feedback_skip_into(site: dict | None, reason: str) -> None:
        if site is not None:
            site["skippedByReason"][reason] = site["skippedByReason"].get(reason, 0) + 1

    @staticmethod
    def count_feedback_receipt_into(site: dict | None, receipt_outcome: str) -> None:
        if site is not None:
            counted = FEEDBACK_RECEIPT_COUNTS[receipt_outcome]
            site[counted] += 1

    @staticmethod
    def settled(row: dict, state: str) -> dict:
        """The delivery row as the last vote left it. It leaves the old FEEDBACK queue index, which nothing reads any more."""
        return {k: v for k, v in row.items() if k not in ("gsi1pk", "gsi1sk")} | {"feedback": state}


def reopen_stale_finals(store, monitor_id: str, now: float) -> int:
    """One-off recovery for stories an old pending-age limit finalized as errors while the lab still held their jobs.
    Their stored jobs are kept; `final` is removed and the discovery returns to the collected partition, where the
    collector polls the jobs again (their pointers go back into the due index). Returns how many routes were reopened."""
    reopened = 0
    for route in store.query_prefix(monitor_id, "ROUTE#"):
        if (route.get("final") or {}).get("reason") != STALE_FINAL_REASON:
            continue
        has_job = (route.get("combinedJob") or {}).get("jobId") or any(
            job.get("jobId") for job in (route.get("jobs") or {}).values())
        disc = store.get_any(monitor_id, f"DISC#{route['sourceId']}#{int(route['revision']):06d}")
        if not has_job or not disc or not store.reopen_final(monitor_id, route["sk"], STALE_FINAL_REASON):
            continue
        disc = {k: v for k, v in disc.items() if k != "gsi1sk"} | {
            "gsi1sk": f"{disc['observedAt']}#{disc['sourceId']}#{int(disc['revision']):06d}"}
        set_routing(store, monitor_id, disc, PARTITION_COLLECTED, PARTITION_COLLECTED)
        index_route_jobs(store, monitor_id, disc, route, now)
        reopened += 1
    return reopened


# --- status snapshots for the newsroom ---------------------------------------------------------------

def status_row_sk(publication_id: str) -> str:
    """The monitor-partition row that holds a publication's latest Cyclotron status. The Monitoring view (src/papyrus_content/monitoring_view.py,
    list `cyclotronStatus`) reads it for the signed-in site's own publication only."""
    return CYCLOTRON_STATUS_ROW_PREFIX + publication_id


def status_of_output(answer: dict, output: str) -> dict | None:
    """One output's `cyclotron-status/v1` snapshot from a `status` answer, whose envelope holds a snapshot per bound output under `classifiers`
    (Cyclotron docs/decision-contract.md). None when the answer has no snapshot for this output."""
    classifiers = answer.get("classifiers")
    snapshot = classifiers.get(output) if isinstance(classifiers, dict) else None
    return snapshot if isinstance(snapshot, dict) and snapshot.get("schema") == "cyclotron-status/v1" else None


def report_of_output(answer: dict, output: str) -> dict | None:
    """One output's report from a `report` answer, whose `outputs` holds a report per bound output (Cyclotron src/decision_flywheel/classifier_report.py).
    Only this publication's own output is ever taken. None when the answer is not a v1 report or has no report for this output."""
    outputs = answer.get("outputs")
    report = outputs.get(output) if isinstance(outputs, dict) else None
    if answer.get("schema") != REPORT_SCHEMA or not isinstance(report, dict):
        return None
    classifier = report.get("classifier")
    if not isinstance(classifier, dict) or classifier.get("id") != output:
        return None
    return {"schema": REPORT_SCHEMA, "generatedAt": answer.get("generatedAt"), **report}   # the stored report names its own schema and read time


def fit_report(report: dict, limit: int = REPORT_ROW_LIMIT_BYTES) -> tuple[dict, list[str]]:
    """The report cut down until its JSON fits `limit` bytes, and what was cut. The model's features and weights go first (they can be large),
    then the oldest days of agreement; a trimmed report says so in `trimmed`, which the newsroom shows as words."""
    def size(value):
        return len(json.dumps(value, separators=(",", ":"), default=str).encode())
    cut: list[str] = []
    if size(report) <= limit:
        return report, cut
    report = json.loads(json.dumps(report, default=str))
    model = report.get("model")
    if isinstance(model, dict) and (model.get("features") or model.get("weights")):
        report["model"] = {**model, "features": None, "weights": None, "reason": "The model is too large to keep here."}
        cut.append("model")
    days = (report.get("agreementWithEditors") or {}).get("byDay")
    while size(report) > limit and isinstance(days, list) and len(days) > 1:
        del days[: max(1, len(days) // 4)]   # oldest first
        if "byDay" not in cut:
            cut.append("byDay")
    if cut:
        report["trimmed"] = cut
    return report, cut


def read_lab(cyclotron: CyclotronClient, pid: str, operation: str) -> tuple[int | None, dict]:
    """One read-only operation for a publication, called directly (never through `classify`): its refusals never pause the lab or stop a sweep.
    (None, {reason}) when the lab could not be reached."""
    try:
        return cyclotron._call("POST", f"/machine/bindings/{quote(pid)}/operations",
                               {"contractVersion": CONTRACT_VERSION, "operation": operation, "payload": {}})
    except (OSError, TimeoutError) as error:
        return None, {"reason": type(error).__name__}


def prime_rubric_through(cyclotron: CyclotronClient, publication_id: str):
    def send(body: dict) -> dict:
        status, payload = cyclotron._call("POST", f"/machine/bindings/{quote(publication_id)}/operations", body)
        if answer_says_operation_is_unknown(status, payload):
            raise OperationNotAvailable()
        if answer_says_criteria_are_pending(status, payload):
            raise CriteriaPending()
        if not 200 <= status < 300:
            raise RuntimeError(body_excerpt(status, payload))
        return payload
    return send


RUBRIC_FAILURE_ROW_PREFIX = "RUBRICFAIL#"
RUBRIC_LOCK_PREFIX = "LOCK#rubric#"
RUBRIC_WRITE_LEASE_SECONDS = 200


def section_sort_key(row: dict) -> tuple:
    try:
        order = int(float(row.get("sortOrder") or 0))
    except (TypeError, ValueError):
        order = 0
    return (order, str(row.get("id") or ""))


def read_rubric_sources_from_site(publication: dict) -> dict:
    """The site's mission, policies and enabled sections' guidance as the rubric writer sees them; empty when the site has no mission or policy.
    One client, carrying the publication's tenant when it names one, reads both: the editorial check refuses a record whose tenant differs from the client's."""
    from .editorial_context import resolve_editorial_context
    endpoint = publication["appsyncEndpoint"]
    client = make_appsync_client(endpoint, publication.get("tenantId"))
    pack = resolve_editorial_context(client, endpoint=endpoint, publication_key=publication["corpusKey"], optional_publication_doctrine=True)
    rows = client.list_by_index("newsroomSectionsByEnabledStatus", "enabled")
    sections = sorted((row for row in rows if row.get("enabled") is not False), key=section_sort_key)
    return sources_bundle(doctrine_from_context(pack), sections)


def stored_model_rubric_writer(store, monitor_id: str, *, now: float, read_sources: Callable[[dict], dict] = read_rubric_sources_from_site,
                               transport_factory: Callable[[], Callable | None] = lambda: lambda_story_transport(),
                               spend_factory: Callable[[], Any] | None = None, retry_refused: bool = False, allow_model: bool = True) -> Callable[[dict], str]:
    """The rubric of a publication: the stored one while the site's source texts are unchanged, otherwise one model call, checked, stored and counted against the site's budget.
    Preview, send and the hourly pass all read this one saved text, so the request id stays the same until the sources change."""
    def write(publication: dict) -> str:
        try:
            bundle = read_sources(publication)
        except RubricNotWritten:
            raise
        except Exception as error:
            LOG.error("rubric sources not read for %s: %s", publication.get("publicationId"), short(error))
            raise RubricNotWritten(f"the site's texts could not be read ({short(error)[:240]})") from error
        if not bundle:
            return ""
        fingerprint = sources_fingerprint(bundle)
        row_key = RUBRIC_TEXT_ROW_PREFIX + publication["publicationId"]
        row = store.get_any(monitor_id, row_key)
        if row and row.get("sourceFingerprint") == fingerprint and row.get("rubric"):
            return str(row["rubric"])
        if row and row.get("sourceFingerprint") == fingerprint and row.get("refusedReason") and not retry_refused:
            raise RubricNotWritten(f"{row['refusedReason']} (not tried again until the site's texts change, or a person runs `monitors prime-rubric`)", refused=True)
        failure_key, lock_key = RUBRIC_FAILURE_ROW_PREFIX + publication["publicationId"], RUBRIC_LOCK_PREFIX + publication["publicationId"]
        if not allow_model:
            lock = store.get_any(monitor_id, lock_key)
            if lock and int(lock.get("expiresAt") or 0) > int(now):
                raise RubricBeingWritten("the rubric is being written now")
            failure = store.get_any(monitor_id, failure_key)
            if failure and failure.get("sourceFingerprint") == fingerprint and not failure.get("shown"):
                store.put_any(monitor_id, {**{k: v for k, v in failure.items() if k not in ("pk", "sk")}, "pk": pk(monitor_id), "sk": failure_key, "shown": True})
                raise RubricNotWritten(f"the last attempt to write it failed: {failure.get('reason')} (ask again to try again)")
            raise RubricNeedsWriting("no saved rubric matches the site's current texts")
        owner = f"rubric-{int(now)}-{os.getpid()}"
        if not store.acquire_router_lock(monitor_id, owner, now, lease=RUBRIC_WRITE_LEASE_SECONDS, sk=lock_key):
            raise RubricBeingWritten("the rubric is already being written")
        try:
            return write_and_store(publication, bundle, fingerprint, row_key, failure_key)
        finally:
            store.release_router_lock(monitor_id, owner, sk=lock_key)

    def write_and_store(publication: dict, bundle: dict, fingerprint: str, row_key: str, failure_key: str) -> str:
        try:
            return write_with_failure_note(publication, bundle, fingerprint, row_key)
        except RubricNotWritten as error:
            store.put_any(monitor_id, {"pk": pk(monitor_id), "sk": failure_key, "sourceFingerprint": fingerprint, "reason": str(error)[:300], "at": _iso(now), "shown": False})
            raise
        except Exception as error:
            store.put_any(monitor_id, {"pk": pk(monitor_id), "sk": failure_key, "sourceFingerprint": fingerprint, "reason": short(error)[:300], "at": _iso(now), "shown": False})
            raise

    def write_with_failure_note(publication: dict, bundle: dict, fingerprint: str, row_key: str) -> str:
        transport = transport_factory()
        if transport is None:
            raise RubricNotWritten("no model key is configured for the router, so no rubric was written")
        from .monitor_stories_spend import MonitorStoriesSpend, RunSpend
        spend = spend_factory() if spend_factory is not None else MonitorStoriesSpend.from_environment(store.table)
        client = make_appsync_client(publication["appsyncEndpoint"], publication.get("tenantId"))
        stop, site = spend.stop_before_paid_work(publication, client, RUBRIC_RESPONSIBILITY)
        if stop is not None:
            raise RubricNotWritten(f"paid work is stopped for this site ({stop.reason_code}): {stop.reason}")
        def count(usage: dict) -> None:
            try:
                spend.count(client, site, RunSpend(f"rubric-{fingerprint[:12]}-{int(now)}", RUBRIC_RESPONSIBILITY, usage["costUsd"], usage["calls"], usage["unpricedCalls"]))
            except Exception as error:  # noqa: BLE001 - the stored rubric stays; the failure to count is on the log
                LOG.error("rubric spend not counted: %s", type(error).__name__)
        try:
            rubric, usage = write_rubric_with_model(bundle, transport)
        except RubricNotWritten as error:
            if error.usage and error.usage.get("calls"):
                count(error.usage)
            if error.refused:
                store.put_any(monitor_id, {"pk": pk(monitor_id), "sk": row_key, "sourceFingerprint": fingerprint, "refusedReason": str(error), "refusedAt": _iso(now)})
            raise
        store.put_any(monitor_id, {"pk": pk(monitor_id), "sk": row_key, "sourceFingerprint": fingerprint, "rubric": rubric, "model": RUBRIC_MODEL,
                                   "writtenAt": _iso(now), "costUsd": usage["costUsd"]})
        count(usage)
        return rubric
    return write


def run_rubric_priming(store, config: dict, cyclotron: CyclotronClient, *, monitor_id: str, now: float,
                       write_rubric: Callable[[dict], str] | None = None,
                       switched_on: Callable[[], bool] | None = None,
                       time_left: Callable[[], float] = lambda: 1e9) -> dict:
    """The `cyclotron-status` task's second job: prime each publication's classifier with a rubric written from its own editorial texts.
    Off unless a switch is on, quiet while the lab lacks the operation; the lab itself never replaces a rubric a retrain wrote. A failure here never touches
    the status reads: the row keeps the failure and the next run tries again."""
    shared_switch_on = switched_on() if switched_on is not None else priming_is_switched_on()
    if not shared_switch_on and not any(publication.get("primeCyclotronRubric") is True for publication in config["publications"]):
        return {"status": "disabled"}
    if config["mode"] != "live" or config["decisions"] != "cyclotron":
        return {"status": "skipped", "reason": "not a live Cyclotron monitor"}
    outcomes: dict = {}
    write_rubric = write_rubric or stored_model_rubric_writer(store, monitor_id, now=now)
    for publication in config["publications"]:
        publication_id = publication["publicationId"]
        if not shared_switch_on and publication.get("primeCyclotronRubric") is not True:
            outcomes[publication_id] = {"state": "disabled"}
            continue
        if time_left() < MIN_REMAINING_SECONDS:
            outcomes[publication_id] = {"state": "skipped", "reason": "time budget"}
            continue
        try:
            rubric = write_rubric(publication)
        except Exception as error:
            outcomes[publication_id] = {"state": FAILED, "reason": f"rubric could not be written: {error if isinstance(error, RubricNotWritten) else short(error)[:240]}"}
            continue
        row_key = rubric_row_sort_key(publication_id)
        outcome, new_row = prime_rubric_for_publication(
            publication=publication, rubric=rubric, stored_row=store.get_any(monitor_id, row_key),
            send=prime_rubric_through(cyclotron, publication_id), contract_version=CONTRACT_VERSION, sent_at=_iso(now))
        outcomes[publication_id] = outcome
        if new_row is not None:
            store.put_any(monitor_id, {**new_row, "pk": pk(monitor_id), "sk": row_key})
    return {"status": "complete", "publications": outcomes}


def prepare_rubric_for_publication(store, config: dict, cyclotron: CyclotronClient | None, *, monitor_id: str, publication_id: str, send: bool, now: float,
                                   write_rubric: Callable[[dict], str] | None = None, allow_model: bool = False, supplied_rubric: str | None = None,
                                   expected_replaced_fingerprint: str | None = None) -> dict:
    """One publication's rubric, by hand (the saved one; a model call only when ``allow_model``, which the background write asks for): without ``send`` the exact text that would go (no Cyclotron call at all), with ``send`` one `primeRubric` call that ignores the hourly switches.
    The publication is found in the monitor's own config, so the caller can only name one the monitor routes to."""
    publication = next((entry for entry in config["publications"] if entry["publicationId"] == publication_id), None)
    if publication is None:
        return {"error": f"monitor {monitor_id} does not route to {publication_id}"}
    if supplied_rubric is not None:
        write_rubric = lambda _publication: supplied_rubric
    write_rubric = write_rubric or stored_model_rubric_writer(store, monitor_id, now=now, retry_refused=True, allow_model=allow_model and not send)
    try:
        rubric = write_rubric(publication)
    except RubricBeingWritten:
        return {"state": "working"}
    except RubricNeedsWriting:
        if send:
            return {"error": f"there is no saved rubric for the site's current texts, so nothing was sent: run `papyrus monitors prime-rubric {monitor_id}` first and read the preview"}
        return {"state": "needs_writing"}
    except RubricNotWritten as error:
        return {"error": f"the rubric could not be written: {error}"}
    except Exception as error:
        return {"error": f"the rubric could not be written: {short(error)[:240]}"}
    row_key = rubric_row_sort_key(publication_id)
    stored_row = store.get_any(monitor_id, row_key)
    already_primed = bool(stored_row and stored_row.get("output") == publication["output"] and stored_row.get("primedFingerprint") == text_fingerprint(rubric))
    if expected_replaced_fingerprint is not None:
        last_primed_fingerprint = stored_row.get("primedFingerprint") if stored_row and stored_row.get("output") == publication["output"] else None
        if last_primed_fingerprint != expected_replaced_fingerprint:
            return {"error": f"the rubric Papyrus last sent for this classifier is {last_primed_fingerprint or 'none'}, not the {expected_replaced_fingerprint} you expected to replace, so nothing was sent"}
    answer = {"rubric": rubric, "characters": len(rubric), "fingerprint": text_fingerprint(rubric), "wouldSend": bool(rubric) and not already_primed,
              "state": NO_RUBRIC if not rubric else UNCHANGED if already_primed else "ready"}
    if not send:
        return answer
    if cyclotron is None or config["mode"] != "live" or config["decisions"] != "cyclotron":
        return {"error": f"monitor {monitor_id} is not a live Cyclotron monitor, so nothing was sent"}
    outcome, new_row = prime_rubric_for_publication(
        publication=publication, rubric=rubric, stored_row=stored_row, send=prime_rubric_through(cyclotron, publication_id),
        contract_version=CONTRACT_VERSION, sent_at=_iso(now))
    if new_row is not None:
        store.put_any(monitor_id, {**new_row, "pk": pk(monitor_id), "sk": row_key})
    return {**answer, "state": outcome["state"], **{key: outcome[key] for key in ("revision", "labOutcome", "reason") if key in outcome},
            **({"outcome": outcome["labOutcome"]} if "labOutcome" in outcome else {})}


def prime_rubric_handler(event, context):
    """Entry point of the narrow `papyrus-monitoring-prime-rubric` function, the only router code the data API may invoke. It runs nothing but one publication's rubric, preview or send."""
    import boto3  # provided by the Lambda runtime

    event = event if isinstance(event, dict) else {}
    monitor_id, publication_id = str(event.get("monitorId") or ""), str(event.get("publicationId") or "")
    if not monitor_id or not publication_id:
        return {"error": "monitorId and publicationId are needed"}
    try:
        store = RouterStore(boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"]))
        raw = store.get_any(monitor_id, "CONFIG#router")
        if raw is None:
            return {"error": f"there is no router config for monitor {monitor_id}"}
        config = validate_router_config(raw)
        send = event.get("send") is True
        cyclotron = CyclotronClient(config, sign=sigv4_signer(config, assume_invoker(config))) if send and config.get("cyclotron") is not None else None
        supplied_rubric = event.get("suppliedRubric")
        expected_replaced_fingerprint = event.get("expectedReplacedFingerprint")
        if supplied_rubric is not None and not isinstance(supplied_rubric, str):
            return {"error": "the supplied rubric must be text"}
        return prepare_rubric_for_publication(store, config, cyclotron, monitor_id=monitor_id, publication_id=publication_id, send=send, now=time.time(),
                                           allow_model=event.get("write") is True, supplied_rubric=supplied_rubric,
                                           expected_replaced_fingerprint=expected_replaced_fingerprint if isinstance(expected_replaced_fingerprint, str) else None)
    except Exception as error:
        LOG.error("prime rubric failed: %s", short(error))
        return {"error": f"the rubric request failed: {short(error)[:240]}"}


def send_item_text_through(cyclotron: CyclotronClient, publication_id: str):
    def send(body: dict) -> dict:
        status, payload = cyclotron._call("POST", f"/machine/bindings/{quote(publication_id)}/operations", body)
        if answer_says_operation_is_unknown(status, payload):
            raise OperationNotAvailable()
        if answer_says_criteria_are_pending(status, payload):
            raise CriteriaPending()
        if status == ITEM_NOT_RECEIVED_STATUS:   # a 409 is only an item the lab never received when it says so
            detail = str(payload.get("detail") or "")
            if detail == ITEM_NOT_RECEIVED_DETAIL:
                raise ItemNotReceived()
            if detail == TEXT_FIELDS_DIFFER_DETAIL:
                raise TextFieldsDiffer()
            raise LabRefused(body_excerpt(status, payload))
        if not 200 <= status < 300:
            raise RuntimeError(body_excerpt(status, payload))
        return payload
    return send


def read_item_text_from_site(publication: dict, reference_id: str) -> str:
    """The item text the router would build for this Reference now: title and address, its summary, then its captured body."""
    from .reference_curation_store import METADATA_SORT_KEY, AttachmentStore, current_text, read_card
    from .story_reporting import current_reference
    client = make_appsync_client(publication["appsyncEndpoint"], publication.get("tenantId"))
    reference = current_reference(client, reference_id)
    card = read_card(client, reference) if reference else None
    store = AttachmentStore(client)
    body = (current_text(card, reference, store) if card else None) or ""
    if not body:
        return ""
    summary = str((store.read_json(reference, METADATA_SORT_KEY) or {}).get("summary") or "").strip()
    return compose_text(str(reference.get("title") or ""), str(reference.get("sourceUri") or ""), summary, body)


def run_item_text_send(store, config: dict, cyclotron: CyclotronClient, *, monitor_id: str, now: float, dry_run: bool = False,
                       limit: int = DEFAULT_SENDS_PER_RUN, publication_id: str | None = None,
                       read_item_text: Callable[[dict, str], str] = read_item_text_from_site,
                       switched_on: Callable[[], bool] | None = None, time_left: Callable[[], float] = lambda: 1e9,
                       only_item_ids: frozenset[str] = frozenset(), only_reference_ids: frozenset[str] = frozenset()) -> dict:
    """Hand the lab the fuller text of delivered References, once per change of text, through its text-only `setItemText` (no model decision).
    Off unless the shared switch or the site's `sendTextToCyclotron` is on. At most `limit` deliveries are read in one run. The place reached is kept
    (`ITEMTEXTCURSOR#<publication>`), so the next run carries on after it and wraps to the start at the end, whatever the earlier outcomes were.
    A dry run reads and counts and sends and stores nothing, cursor included. A run that names item ids or Reference ids looks only at the deliveries
    of those and neither reads nor moves the cursor, so a list sent by hand never disturbs the hourly pass."""
    named_only = bool(only_item_ids or only_reference_ids)
    shared_switch_on = switched_on() if switched_on is not None else text_sending_is_switched_on()
    if config["mode"] != "live" or config["decisions"] != "cyclotron":
        return {"status": "skipped", "reason": "not a live Cyclotron monitor"}
    counts: dict = {"looked_at": 0}
    publications_done: dict = {}
    for publication in config["publications"]:
        pid = publication["publicationId"]
        if publication_id is not None and pid != publication_id:
            continue
        if not shared_switch_on and publication.get("sendTextToCyclotron") is not True:
            publications_done[pid] = {"state": "disabled"}
            continue
        send = send_item_text_through(cyclotron, pid)
        cursor_key = f"ITEMTEXTCURSOR#{pid}"
        cursor = "" if named_only else str((store.get_any(monitor_id, cursor_key) or {}).get("after") or "")
        deliveries = sorted(store.query_prefix(monitor_id, f"DELIV#{pid}#"), key=lambda row: row["sk"])
        waiting = [row for row in deliveries if row["sk"] > cursor
                   and (not named_only or row.get("itemId") in only_item_ids or row.get("referenceId") in only_reference_ids)]
        reached_end = True
        last_done = cursor
        for delivery in waiting:
            if counts["looked_at"] >= limit:
                reached_end = False
                break
            if time_left() < MIN_REMAINING_SECONDS:
                publications_done[pid] = {"state": "skipped", "reason": "time budget"}
                reached_end = False
                break
            last_done = delivery["sk"]
            item_id, reference_id = delivery.get("itemId"), delivery.get("referenceId")
            if not item_id or not reference_id:
                continue
            counts["looked_at"] += 1
            row_key = item_text_row_sort_key(item_id)
            stored_row = store.get_any(monitor_id, row_key)
            try:
                text = read_item_text(publication, reference_id)
            except Exception:
                counts["text_unreadable"] = counts.get("text_unreadable", 0) + 1
                continue
            outcome, new_row = send_item_text(item_id=item_id, text=text, stored_row=stored_row, send=send,
                                              contract_version=CONTRACT_VERSION, sent_at=_iso(now), dry_run=dry_run)
            counts[outcome["state"]] = counts.get(outcome["state"], 0) + 1
            if new_row is not None:
                store.put_any(monitor_id, {**new_row, "pk": pk(monitor_id), "sk": row_key, "publicationId": pid})
            if outcome["state"] in ("criteria_pending", "text_fields_differ"):   # true of the whole publication: stop, keep the place, try next run
                publications_done[pid] = {"state": outcome["state"]}
                last_done = cursor
                reached_end = False
                break
            if outcome["state"] == "not_available":
                publications_done[pid] = {"state": "not_available"}
                last_done = cursor
                reached_end = False
                break
        if not dry_run and not named_only and publications_done.get(pid, {}).get("state") not in ("not_available", "criteria_pending", "text_fields_differ"):
            store.put_any(monitor_id, {"pk": pk(monitor_id), "sk": cursor_key, "after": "" if reached_end else last_done, "updatedAt": _iso(now)})
        publications_done.setdefault(pid, {"state": "complete"})
    return {"status": "complete", "dryRun": dry_run, "counts": counts, "publications": publications_done}


def run_cyclotron_status(store, config: dict, cyclotron: CyclotronClient, *, monitor_id: str, now: float,
                         time_left: Callable[[], float] = lambda: 1e9) -> dict:
    """The `cyclotron-status` task: read the Cyclotron's `status` snapshot and its `report` for each configured publication and keep them, one row per
    publication (its output is in the row), in the monitor's own partition, where the newsroom home page reads them through the Monitoring view.
    Read-only toward the Cyclotron and toward every site's backend: nothing is written outside the monitoring table.

    It never goes through the deciding path and never stops a sweep: it calls the lab directly (not `classify`), so a 503 ("no verified
    publication status snapshot yet") is that publication's "no snapshot yet" and sets no lab-wide pause, and it takes its own lock.
    It does respect a pause the lab already asked for. A snapshot is only as fresh as the binding's last completed decision, so the row keeps the
    snapshot's own `asOf` and the time this task last checked. One publication's failure never stops the others.

    The two reads are independent. The row keeps the last good `status` and the last good `report` (`reportCheckedAt` is when the report was last
    read), so a read that fails now never erases the other, or its own earlier value. The report answers 200 even before a first decision; a
    report that fails is only a failed read. `publications` is the status read's outcome per publication, `reports` the report read's."""
    results: dict = {}
    reports: dict = {}
    if config["mode"] != "live" or config["decisions"] != "cyclotron":
        return {"status": "skipped", "reason": "not a live Cyclotron monitor", "publications": results, "reports": reports}
    if int((store.get_any(monitor_id, LAB_BACKOFF_SK) or {}).get("until", 0)) > now:
        return {"status": "skipped", "reason": "lab_backoff", "publications": results, "reports": reports}
    for publication in config["publications"]:
        pid, output = publication["publicationId"], publication["output"]
        if time_left() < MIN_REMAINING_SECONDS:
            results[pid] = {"status": "skipped", "reason": "time budget"}
            reports[pid] = {"status": "skipped", "reason": "time budget"}
            continue
        code, payload = read_lab(cyclotron, pid, "status")
        snapshot = None
        if code is None:
            results[pid] = {"status": "unreachable", "reason": payload["reason"]}
        elif code == 503:
            results[pid] = {"status": "no_snapshot"}   # no completed decision for this binding yet: not an error, and never a lab pause
        else:
            snapshot = status_of_output(payload, output) if code == 200 else None
            if snapshot is None:
                results[pid] = {"status": "unavailable", "reason": body_excerpt(code, payload) if code != 200 else "not a status snapshot"}
        report, trimmed = None, []
        if time_left() < MIN_REMAINING_SECONDS:
            reports[pid] = {"status": "skipped", "reason": "time budget"}
        else:
            code, payload = read_lab(cyclotron, pid, "report")
            if code is None:
                reports[pid] = {"status": "unreachable", "reason": payload["reason"]}
            else:
                report = report_of_output(payload, output) if code == 200 else None   # a 503 here is a failed read like any other
                if report is None:
                    reports[pid] = {"status": "unavailable", "reason": body_excerpt(code, payload) if code != 200 else "not a classifier report"}
                else:
                    report, trimmed = fit_report(report)
        if snapshot is None and report is None:
            continue
        try:
            row = {**(store.get_any(monitor_id, status_row_sk(pid)) or {}), "pk": pk(monitor_id), "sk": status_row_sk(pid), "publicationId": pid, "output": output}
            if snapshot is not None:
                row.update(asOf=snapshot.get("asOf"), checkedAt=_iso(now), status=snapshot)
            if report is not None:
                row.update(report=report, reportCheckedAt=_iso(now))
            store.put_any(monitor_id, row)
            if snapshot is not None:
                results[pid] = {"status": "written", "asOf": snapshot.get("asOf")}
            if report is not None:
                reports[pid] = {"status": "written", **({"trimmed": trimmed} if trimmed else {})}
        except Exception as error:  # noqa: BLE001 - one publication's unwritable row must not stop the others
            if snapshot is not None:
                results[pid] = {"status": "failed", "reason": short(error)}
            if report is not None:
                reports[pid] = {"status": "failed", "reason": short(error)}
    print(json.dumps({"cyclotronStatus": {pid: r["status"] for pid, r in results.items()},
                      "cyclotronReport": {pid: r["status"] for pid, r in reports.items()}, "monitorId": monitor_id,
                      "trimmedReports": {pid: r["trimmed"] for pid, r in reports.items() if r.get("trimmed")},
                      "reasons": {pid: r["reason"] for pid, r in results.items() if r.get("reason")},
                      "reportReasons": {pid: r["reason"] for pid, r in reports.items() if r.get("reason")}}))
    return {"status": "complete", "publications": results, "reports": reports}


def feedback_dispatch(start_feedback: Callable[[], None], config: dict) -> bool:
    """Start this monitor's feedback pass in an invocation of its own, before the route pass uses the run's time, so a route pass that takes all of it (or
    fails or times out) cannot starve the votes. False when nothing needs starting (not live, or feedback is off) or the start failed: the run then does the
    pass itself after routing."""
    if config["mode"] != "live" or not config["feedback"]:
        return False
    try:
        start_feedback()
    except Exception as error:  # noqa: BLE001 - never fail the run; the pass then runs inline
        print(json.dumps({"feedback": "dispatch_failed", "reason": short(error)}))
        return False
    return True


def run_feedback_pass(store, router, *, monitor_id: str, owner: str, now: float) -> dict:
    """The feedback pass inside a run that did not start it elsewhere, under the feedback lock so it cannot overlap one in an invocation of its own."""
    if not store.acquire_router_lock(monitor_id, owner, now, sk=FEEDBACK_LOCK_SK):
        return {"status": "locked"}
    try:
        return router.feedback()
    finally:
        store.release_router_lock(monitor_id, owner, sk=FEEDBACK_LOCK_SK)


def run_router(store, monitor_id: str = "hn", *, now: float | None = None, owner: str | None = None,
               run_id: str | None = None, task: str | None = None, cyclotron: CyclotronClient | None = None,
               appsync: Callable[[str], Any] = make_appsync_client, deliver=deliver_reference,
               context_receipt=editorial_context_receipt, time_left: Callable[[], float] = lambda: 1e9,
               cyclotron_factory: Callable[[dict], CyclotronClient] | None = None,
               start_procedure: Callable[[dict], None] | None = None, cognito=None, source_ids=None,
               rung_job_ids=(), enricher: Enricher | None = None, max_decisions: int | None = None,
               hold_override: bool = False, previewer: Callable[..., Any] | None = None, story_transport: Callable | None = None,
               story_drafter: Callable[..., dict] = draft_publication_stories, embedding_key: str | None = None,
               publication_id: str | None = None, fan_out: Callable[[str], None] | None = None,
               suggest_queue: tuple[Any, str] | None = None, write: bool = False, predict=None, story_queue: tuple[Any, str] | None = None,
               story_planner: Callable[..., dict] = plan_publication_stories, monitor_stories_spend: Any = None,
               job_id: str | None = None, plan_id: str | None = None, start_story_leads: Callable[[str], None] | None = None,
               dry_run: bool = False, limit: int | None = None,
               item_ids: list[str] | None = None, reference_ids: list[str] | None = None,
               start_feedback: Callable[[], None] | None = None) -> dict:
    now = time.time() if now is None else now
    owner, run_id = owner or uuid.uuid4().hex, run_id or uuid.uuid4().hex
    raw = store.get_router_config(monitor_id)
    if raw is None:
        return {"monitorId": monitor_id, "runId": run_id, "status": "not_configured"}
    config = validate_router_config(raw)
    if not config["enabled"]:
        return {"monitorId": monitor_id, "runId": run_id, "status": "disabled"}
    for entry_without_identity in entries_naming_no_site_identity(raw):
        print(json.dumps({"warning": "routing_entry_names_no_tenant_or_policy_owner", "monitorId": monitor_id, "publicationId": entry_without_identity}))
    if plan_id is not None and (task != "monitor-stories" or publication_id is None):
        return {"monitorId": monitor_id, "runId": run_id, "status": "error", "reason": "planId is only for one publication's monitor-stories task"}
    if task in FAN_OUT_TASKS and publication_id is None and fan_out is not None:
        # No publication named: this run only starts one run per publication that has the task on, each in its own invocation
        # (the whole time budget and its own lock). It takes no lock and does nothing itself.
        if task in ("monitor-stories", "story-leads"):
            started = [p["publicationId"] for p in config["publications"] if (p.get("monitorStories") or {}).get("enabled", True)]
        elif task == "research-assignments":
            started = [p["publicationId"] for p in config["publications"] if (p.get("researchAssignments") or {}).get("enabled")]
        else:
            started = [p["publicationId"] for p in config["publications"] if (p.get("autoAccept") or {}).get("enabled", True)]
        for pid in started:
            fan_out(pid)
        print(json.dumps({{"monitor-stories": "monitorStories", "research-assignments": "researchAssignments", "story-leads": "storyLeads"}.get(task, "autoAccept"): "fanned-out", "monitorId": monitor_id, "publications": started}))
        return {"monitorId": monitor_id, "runId": run_id, "status": "fanned-out", "publications": started}
    lock_sk = CYCLOTRON_STATUS_LOCK_SK if task == "cyclotron-status" else FEEDBACK_LOCK_SK if task == "feedback" else ROUTER_LOCK_SK
    if task == "doorbell":
        # A Decision Ready bell delivers its one job. It takes no pass-wide lock, which a route pass or collector holds for minutes:
        # the route's own claim (Router.route_claim) is what keeps it from a pass working on the same route.
        if not job_id:
            return {"monitorId": monitor_id, "runId": run_id, "status": "error", "reason": "the doorbell task needs a jobId"}
        if cyclotron is None and config["mode"] == "live" and config.get("cyclotron") is not None:
            cyclotron = (cyclotron_factory or (lambda c: CyclotronClient(c, sign=sigv4_signer(c, assume_invoker(c)))))(config)
        router = Router(store, config, monitor_id=monitor_id, now=now, run_id=run_id, cyclotron=cyclotron,
                        appsync=appsync, deliver=deliver, context_receipt=context_receipt, time_left=time_left,
                        start_procedure=start_procedure, cognito=cognito, enricher=enricher, previewer=previewer)
        rung = router.deliver_job(job_id)
        router.settle_lab_backoff()
        return {"monitorId": monitor_id, "runId": run_id, "counts": router.counts, **rung}
    if task == "redecide":
        ids = source_ids
        if publication_id not in {p["publicationId"] for p in config["publications"]} or not isinstance(ids, list) or not 1 <= len(ids) <= 100 \
                or any(not isinstance(i, str) or not SOURCE_ID.match(i) for i in ids):
            return {"monitorId": monitor_id, "runId": run_id, "status": "error", "reason": "redecide needs a publicationId of this monitor and 1 to 100 sourceIds"}
        lock_sk = f"LOCK#redecide#{publication_id}"
    elif task == "send-item-text":
        if publication_id is not None and publication_id not in {p["publicationId"] for p in config["publications"]}:
            return {"monitorId": monitor_id, "runId": run_id, "status": "error", "reason": f"unknown publicationId {publication_id!r} for monitor {monitor_id}"}
        named = [*(item_ids or []), *(reference_ids or [])]
        if any(not isinstance(name, str) or not name for name in named) or len(named) > 1000:
            return {"monitorId": monitor_id, "runId": run_id, "status": "error", "reason": "itemIds and referenceIds are lists of at most 1000 ids in all"}
        lock_sk = "LOCK#send-item-text"
    elif publication_id is not None:
        # One publication of a per-publication task (the daily monitor-stories, the hourly auto-accept): validated against the monitor's config, and
        # locked per publication so the runs of one monitor's publications (each up to the Lambda's 10 minutes) neither wait for each other nor hold up
        # the monitor's route pass.
        if task not in FAN_OUT_TASKS:
            return {"monitorId": monitor_id, "runId": run_id, "status": "error", "reason": "publicationId is only for the monitor-stories, story-leads, auto-accept and research-assignments tasks"}
        if publication_id not in {p["publicationId"] for p in config["publications"]}:
            return {"monitorId": monitor_id, "runId": run_id, "status": "error", "reason": f"unknown publicationId {publication_id!r} for monitor {monitor_id}"}
        lock_sk = f"{FAN_OUT_TASKS[task]}{publication_id}"
    if not store.acquire_router_lock(monitor_id, owner, now, lease=TASK_LEASE_SECONDS.get(task, LEASE_SECONDS), sk=lock_sk):
        return {"monitorId": monitor_id, "runId": run_id, "status": "locked"}
    try:
        if task == "reopen-stale-finals":
            return {"monitorId": monitor_id, "runId": run_id, "status": "complete", "reopened": reopen_stale_finals(store, monitor_id, now)}
        if task == "redecide":
            if cyclotron is None and config["mode"] == "live" and config.get("cyclotron") is not None:
                cyclotron = (cyclotron_factory or (lambda c: CyclotronClient(c, sign=sigv4_signer(c, assume_invoker(c)))))(config)
            router = Router(store, config, monitor_id=monitor_id, now=now, run_id=run_id, cyclotron=cyclotron, appsync=appsync, deliver=deliver,
                            context_receipt=context_receipt, time_left=time_left, enricher=enricher, max_decisions=max_decisions, hold_override=hold_override)
            done = router.redecide(publication_id, source_ids)
            router.settle_lab_backoff()
            return {"monitorId": monitor_id, "runId": run_id, **done}
        if task == "send-item-text":
            if cyclotron is None and config["mode"] == "live" and config.get("cyclotron") is not None:
                cyclotron = (cyclotron_factory or (lambda c: CyclotronClient(c, sign=sigv4_signer(c, assume_invoker(c)))))(config)
            if cyclotron is None:
                return {"monitorId": monitor_id, "runId": run_id, "status": "skipped", "reason": "not a live Cyclotron monitor"}
            done = run_item_text_send(store, config, cyclotron, monitor_id=monitor_id, now=now, dry_run=dry_run, limit=limit or DEFAULT_SENDS_PER_RUN,
                                      publication_id=publication_id, switched_on=lambda: True, time_left=time_left,
                                      only_item_ids=frozenset(item_ids or ()), only_reference_ids=frozenset(reference_ids or ()))
            return {"monitorId": monitor_id, "runId": run_id, **done}
        if task == "backfill-job-pointers":
            return {"monitorId": monitor_id, "runId": run_id, "status": "complete", **backfill_job_pointers(store, monitor_id, now)}
        if cyclotron is None and config["mode"] == "live" and config.get("cyclotron") is not None:
            cyclotron = (cyclotron_factory or (lambda c: CyclotronClient(c, sign=sigv4_signer(c, assume_invoker(c)))))(config)
        if task == "cyclotron-status":
            # Its own task: no Router, no sweep, no feedback, no receipt, no lab-wide pause; the newsroom home page reads what it writes.
            done = (run_cyclotron_status(store, config, cyclotron, monitor_id=monitor_id, now=now, time_left=time_left) if cyclotron
                    else {"status": "skipped", "reason": "not a live Cyclotron monitor", "publications": {}, "reports": {}})
            rubric = run_rubric_priming(store, config, cyclotron, monitor_id=monitor_id, now=now, time_left=time_left) if cyclotron else {"status": "disabled"}
            item_text = run_item_text_send(store, config, cyclotron, monitor_id=monitor_id, now=now, time_left=time_left) if cyclotron else {"status": "skipped"}
            ongoing = {"rubric": rubric} if rubric["status"] != "disabled" else {}
            if any(name not in ("looked_at", "unchanged", "no_text") for name in item_text.get("counts", {})) or any(p.get("state") not in ("disabled", "complete") for p in item_text.get("publications", {}).values()):
                ongoing["itemText"] = item_text
            return {"monitorId": monitor_id, "runId": run_id, **done, **ongoing}
        router = Router(store, config, monitor_id=monitor_id, now=now, run_id=run_id, cyclotron=cyclotron,
                        appsync=appsync, deliver=deliver, context_receipt=context_receipt, time_left=time_left,
                        start_procedure=start_procedure, cognito=cognito, rung_job_ids=rung_job_ids, enricher=enricher,
                        max_decisions=max_decisions, hold_override=hold_override, previewer=previewer,
                        story_transport=story_transport, story_drafter=story_drafter, embedding_key=embedding_key, suggest_queue=suggest_queue, predict=predict, story_queue=story_queue, story_planner=story_planner,
                        monitor_stories_spend=monitor_stories_spend, start_story_leads=start_story_leads)
        feedback_dispatched = task is None and start_feedback is not None and feedback_dispatch(start_feedback, config)
        outcome = (router.selected_references(source_ids) if task == "email-references" else
                   {"status": "skipped"} if task in ("feedback", "auto-accept", "monitor-stories", "story-leads", "research-assignments", "suggest-unchecked") else router.collect() if task == "collect" else router.sweep())
        feedback = ({"status": "skipped"} if task in ("route", "collect", "email-references", "auto-accept", "monitor-stories", "story-leads", "research-assignments", "suggest-unchecked")
                    else {"status": "dispatched"} if feedback_dispatched
                    else run_feedback_pass(store, router, monitor_id=monitor_id, owner=owner, now=now) if task is None else router.feedback())
        auto_accepted = router.auto_accept(publication_id) if task == "auto-accept" else {}   # its own task: the hourly schedule fans it out, one invocation per publication
        monitor_stories = router.monitor_stories(publication_id, plan_id) if task == "monitor-stories" else {}
        story_leads = router.story_leads(publication_id) if task == "story-leads" else {}
        if story_leads:   # this task is nothing but its leads, so the run is what they are: a day without them is a failed run in the receipt and on the Monitoring page
            failed = [{"publicationId": pid, "message": f"story leads not written: {line['reason']}"} for pid, line in story_leads.items() if line["status"] == "failed"]
            outcome = {"status": "failed" if failed else "complete", "errors": failed}
        suggest_unchecked = router.suggest_unchecked(publication_id, write) if task == "suggest-unchecked" else {}
        research_assignments = router.research_assignments(publication_id) if task == "research-assignments" else {}
        paused_until = router.settle_lab_backoff()
        result = {"monitorId": monitor_id, "runId": run_id, "mode": config["mode"], "startedAt": _iso(now),
                  "status": outcome["status"], "stoppedBy": outcome.get("stoppedBy"), "counts": router.counts,
                  "feedback": feedback, "autoAccept": auto_accepted, "monitorStories": monitor_stories, **({"storyLeads": story_leads} if story_leads else {}), "suggestUnchecked": suggest_unchecked, "researchAssignments": research_assignments, "errors": outcome.get("errors", []),
                  "waitingForClassifier": outcome.get("waitingForClassifier", []), "posted": router.posted}
        if task == "research-assignments" and not any(row.get(key) for row in research_assignments.values() for key in ("ran", "failed", "expired", "leftOpen")) \
                and not any(row.get("status") == "failed" for row in research_assignments.values()):
            return result   # an idle tick (nothing to run) writes no receipt: it would be 288 rows a day for each publication
        if task == "collect" and result["status"] == "complete" and not any(router.counts.values()) and not result["errors"]:
            return result   # a collect with no overdue job found nothing and changed nothing: it writes no receipt (the log line above still says so)
        store.put_receipt(monitor_id, {
            "pk": pk(monitor_id), "sk": f"ROUTERUN#{result['startedAt']}#{run_id}", "runId": run_id,
            "startedAt": result["startedAt"], "mode": config["mode"], "status": result["status"],
            "stoppedBy": result["stoppedBy"], "counts": router.counts, "feedback": feedback, "autoAccept": decimalize(auto_accepted),
            "monitorStories": decimalize(monitor_stories), **({"storyLeads": decimalize(story_leads)} if story_leads else {}), "researchAssignments": decimalize(research_assignments),
            "errors": result["errors"], "waitingForClassifier": result["waitingForClassifier"], "posted": router.posted,
            **({"labBackoffUntil": _iso(paused_until)} if paused_until else {}), "ttl": int(now + RECEIPT_TTL_SECONDS)})
        return result
    finally:
        store.release_router_lock(monitor_id, owner, sk=lock_sk)


def monitor_roster(store) -> tuple[str, ...]:
    """Every monitor that can hold a router config, held ones included: a held monitor with a cyclotron block still settles the jobs it posted, so its
    bell must ring too. The list is the roster of the monitors' own records in the table (``monitor_roster.Roster``, written by ``monitors create`` and ``monitors migrate``);
    a monitor with no stored config costs one key read."""
    from .monitor_roster import Roster

    return tuple(Roster(store.table).ids())


def monitors_with_due_jobs(store, now: float) -> list[str]:
    """The roster's monitors whose stored config is live and enabled with a cyclotron block, held or not, and that have a job due for a safety-net
    check now: the ones a collect has work for. A monitor with nothing due costs one key read and one one-row index read, and no invocation."""
    due = []
    for monitor_id in monitor_roster(store):
        raw = store.get_router_config(monitor_id) or {}
        if isinstance(raw.get("cyclotron"), dict) and raw.get("mode") == "live" and raw.get("enabled", True) is not False \
                and store.has_due_job(monitor_id, now):
            due.append(monitor_id)
    return due


DECISION_SOURCE, DECISION_DETAIL_TYPE = "cyclotron.lab", "Decision Ready"
DECISION_FIELDS = ("accountId", "runId", "jobId", "requestId", "itemId")


def is_decision_event(event) -> bool:
    return isinstance(event, dict) and ("detail-type" in event or "source" in event) and "monitorId" not in event


def parse_decision_event(event: dict) -> dict | None:
    """The validated detail of a Decision Ready event, or None. Never raises: a bad event is dropped, not retried."""
    detail = in_decision_contract(event.get("detail"))
    if event.get("source") != DECISION_SOURCE or event.get("detail-type") != DECISION_DETAIL_TYPE or not isinstance(detail, dict):
        return None
    if detail.get("contractVersion") != CONTRACT_VERSION or detail.get("status") not in ("complete", "failed"):
        return None
    if any(not isinstance(detail.get(key), str) or not detail[key].strip() for key in DECISION_FIELDS):
        return None
    if not isinstance(detail.get("bindings"), list):
        return None
    return detail


def handle_decision_ready(store, event, deliver: Callable[..., dict], monitors: tuple[str, ...] | None = None) -> dict:
    """A doorbell: the event carries no decision, only the job that finished. For every monitor whose router config is bound to the event's
    Account and run, `deliver(monitor_id, job_id)` finds the one route holding that job by its pointer and delivers just that route, polling the
    lab with the signed GET as usual. A job no monitor points at is ignored with one log line."""
    detail = parse_decision_event(event) if isinstance(event, dict) else None
    if detail is None:
        print(json.dumps({"doorbell": "malformed"}))
        return {"status": "malformed", "collected": {}}
    collected, ignored = {}, 0
    for monitor_id in monitors if monitors is not None else monitor_roster(store):
        raw = store.get_router_config(monitor_id)
        cyclotron = (raw or {}).get("cyclotron") if isinstance((raw or {}).get("cyclotron"), dict) else None
        if cyclotron is None:
            continue
        if cyclotron.get("accountId") != detail["accountId"] or cyclotron.get("runId") != detail["runId"]:
            ignored += 1
            continue
        try:
            collected[monitor_id] = deliver(monitor_id, detail["jobId"]).get("status")
        except Exception as error:   # one monitor's failure must not stop the others or cause an EventBridge retry storm
            collected[monitor_id] = "error"
            print(json.dumps({"doorbell": "deliver_failed", "monitorId": monitor_id, "error": short(error)}))
    status = "delivered" if any(value not in ("unknown_job", "settled") for value in collected.values()) else "ignored"
    print(json.dumps({"doorbell": status, "jobId": detail["jobId"], "requestId": detail["requestId"],
                      "monitors": collected, "ignoredMonitors": ignored}))
    return {"status": status, "collected": collected, "ignoredMonitors": ignored}


def is_suggestion_queue_event(event) -> bool:
    records = event.get("Records") if isinstance(event, dict) else None
    return bool(records) and all(isinstance(record, dict) and record.get("eventSource") == "aws:sqs" for record in records)


def is_story_queue_event(event) -> bool:
    """An SQS event whose messages are steps of a monitor-stories plan (``ideas/story_plan.py``); the suggestion queue's messages are the other kind."""
    if not is_suggestion_queue_event(event):
        return False
    from .ideas import story_plan

    try:
        return all(story_plan.is_story_message(json.loads(record["body"])) for record in event["Records"])
    except (KeyError, TypeError, ValueError):
        return False


def handle_story_queue(store, event, *, spend, appsync=make_appsync_client, transport=None, gate_for=None, now=None, explorer=REAL_EXPLORER, fetch=None, emit=print) -> dict:
    """SQS entry point: one step of a monitor-stories plan per message (``story_plan.run_step``). Returns the partial-batch response, so a step that raised is
    delivered again, up to the queue's receive limit, then parked in the dead-letter queue. ``spend`` is the spend brake and ledger every step goes through
    (``monitor_stories_spend.MonitorStoriesSpend``)."""
    from . import review_requests
    from .ideas import monitor_stories, story_plan
    from .ideas.gate import HumanusGate

    moment = now or datetime.now(timezone.utc)
    failures: list[dict[str, str]] = []
    model = transport if transport is not None else lambda_story_transport()
    for record in event.get("Records") or []:
        line: dict = {}
        try:
            message = json.loads(record["body"])
            monitor_id, publication_id = str(message["monitorId"]), str(message["publicationId"])
            line = {"monitorId": monitor_id, "publicationId": publication_id, "planId": message.get("planId"), "step": message.get("step")}
            raw = store.get_router_config(monitor_id)
            config = validate_router_config(raw) if raw else None
            publication = next((entry for entry in (config or {}).get("publications", []) if entry["publicationId"] == publication_id), None)
            if publication is None:
                raise ValueError(f"unknown publication {publication_id!r} for monitor {monitor_id}")
            if model is None:
                raise RuntimeError("no model key is configured for the story worker")
            client = appsync(publication["appsyncEndpoint"], publication["tenantId"]) if publication.get("tenantId") else appsync(publication["appsyncEndpoint"])
            gate = gate_for(client) if gate_for else HumanusGate.for_client(client, judgment_key=lambda_judgment_key())
            receives = int((record.get("attributes") or {}).get("ApproximateReceiveCount") or 1)
            outcome = story_plan.run_step(
                store, monitor_id, publication, message, client=client, transport=model, gate=gate, now=moment, spend=spend, review_requests=review_requests, receive_count=receives, emit=emit,
                fetch=fetch, explorer=monitor_stories.explore_item if explorer is REAL_EXPLORER else explorer)
            emit(json.dumps({"storyStep": outcome["status"], **line}))
        except Exception as error:  # noqa: BLE001 - the queue redelivers it, and the dead-letter queue keeps it after the last try
            failures.append({"itemIdentifier": str(record.get("messageId"))})
            emit(json.dumps({"storyStep": "failed", "reason": f"{type(error).__name__}: {str(error)[:300]}", **line}))
    return {"batchItemFailures": failures}


def story_queue_from_environment() -> tuple[Any, str] | None:
    """(SQS client, queue URL) when the stack gave the router a story queue (``STORY_QUEUE_URL``), else None (the daily task then drafts in process)."""
    url = os.environ.get("STORY_QUEUE_URL")
    if not url:
        return None
    import boto3  # provided by the Lambda runtime

    return boto3.client("sqs"), url


CALIBRATIONS = None   # a warm container's calibration per site (reference_suggest_once.Calibrations)


def handle_suggestion_queue(store, event, *, appsync=make_appsync_client, suggester=None, provider_for=None, now=None) -> dict:
    """SQS entry point: one related-items check per queued Reference (reference_suggest_once.py). Returns the partial-batch response, so only the messages that failed
    are delivered again (up to the queue's receive limit, then its dead-letter queue)."""
    global CALIBRATIONS
    from . import reference_suggest_once, reference_suggestions, suggestion_calibration

    if CALIBRATIONS is None:
        CALIBRATIONS = reference_suggest_once.Calibrations(suggestion_calibration.load_calibration)

    def config_for(monitor_id: str):
        raw = store.get_router_config(monitor_id)
        return validate_router_config(raw) if raw else None

    from .monitoring_vectors import vector_provider_for

    return reference_suggest_once.handle_queue(
        store, event, config_for=config_for, appsync=appsync, calibrations=CALIBRATIONS, suggester=suggester or reference_suggestions.suggest_for, now=now,
        provider_for=provider_for or (lambda publication: vector_provider_for(validate_monitor_stories(publication["publicationId"], publication.get("monitorStories")))))


def suggest_queue_from_environment() -> tuple[Any, str] | None:
    """(SQS client, queue URL) when the stack gave the router a suggestion queue (``SUGGEST_QUEUE_URL``), else None."""
    url = os.environ.get("SUGGEST_QUEUE_URL")
    if not url:
        return None
    import boto3  # provided by the Lambda runtime

    return boto3.client("sqs"), url


def monitor_stories_spend_for(store, event: dict):
    """The spend brake and ledger of the monitor-stories task, in the router's own table (the shared monitoring table holds the spend ledger); None for every
    other task, which spends nothing through it."""
    if event.get("task") != "monitor-stories" or not event.get("publicationId"):
        return None
    from .monitor_stories_spend import MonitorStoriesSpend

    return MonitorStoriesSpend.from_environment(store.table)


def plan_follow_ups(result: dict, monitor_id: str) -> list[dict]:
    """The invocations a monitor-stories run asks for: one for each publication whose plan the time stopped after it wrote steps (``continuePlan`` on its line). They start
    after the run has released its lock, which is why the handler sends them and the run does not: a follow-up that arrived while its parent held the lock would find it ``locked``."""
    return [{"task": "monitor-stories", "monitorId": monitor_id, "publicationId": pid, "planId": line["continuePlan"]}
            for pid, line in (result.get("monitorStories") or {}).items() if isinstance(line, dict) and line.get("continuePlan")]


def invoke_self(context, payload: dict) -> None:
    """Starts this function again, asynchronously, with `payload`. The function's own ARN comes from the Lambda context. The function's event
    invoke config sets zero async retries, so a publication run that fails is not repeated (the next day's fan-out, or a hand run, covers it);
    were it retried anyway, filing is idempotent by id, so nothing would be filed twice."""
    import boto3  # provided by the Lambda runtime

    boto3.client("lambda").invoke(FunctionName=context.invoked_function_arn, InvocationType="Event", Payload=json.dumps(payload).encode())


@request_meter.metered_handler("router")
def handler(event, context):
    """EventBridge Scheduler entry point. `{"task": "route"|"collect"|"backfill-job-pointers"|"feedback"|"monitor-stories"|"story-leads"|"auto-accept"|"research-assignments"|"cyclotron-status"|"suggest-unchecked"}` limits the pass (operator debugging).
    `{"task": "collect", "allMonitors": true}` starts one collect per live Cyclotron monitor that has a job due (the safety-net schedule).
    `{"task": "monitor-stories"|"story-leads"|"auto-accept"|"research-assignments", "monitorId": "hn", "publicationId": "anth-us"}` runs only that publication, with the whole time budget and its own lock;
    without a publicationId the task only fans out one such invocation per publication."""
    import boto3  # provided by the Lambda runtime

    event = event if isinstance(event, dict) else {}
    if event.get("task") == "bookmark-intake":
        from .announcements.bookmark_intake import run_bookmark_intake

        from .monitoring_view import TableViewStore
        from .reference_prediction_queue import queue_reference_predictions

        lane = os.environ.get("PAPYRUS_REFERENCE_PREDICTION_MONITOR_ID") or ""
        if not lane:
            raise ValueError("Saved-X intake needs the reference prediction lane (ReferencePredictionMonitorId); nothing was delivered.")
        lane_store = TableViewStore(boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"]), lane)
        intake_item = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"]).get_item(Key={"pk": f"MONITOR#{event.get('monitorId')}", "sk": "CONFIG"}).get("Item")
        return run_bookmark_intake(event, intake_item, make_appsync_client,
                                   lambda endpoint, references: queue_reference_predictions(lane_store, endpoint=endpoint, references=references,
                                                                                            subject="x-saved"))
    if event.get("task") == "x-news-sections":
        from .announcements.x_news_sections import run_x_news_sections

        sections_store = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
        item = sections_store.get_item(Key={"pk": f"MONITOR#{event.get('monitorId')}", "sk": "CONFIG"}).get("Item")
        return run_x_news_sections(event, item, make_appsync_client)
    store = RouterStore(boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"]))
    if is_story_queue_event(event):
        from .monitor_stories_spend import MonitorStoriesSpend

        return handle_story_queue(store, event, spend=MonitorStoriesSpend.from_environment(store.table))
    if is_suggestion_queue_event(event):
        return handle_suggestion_queue(store, event)
    remaining = (lambda: context.get_remaining_time_in_millis() / 1000) if hasattr(context, "get_remaining_time_in_millis") else (lambda: 1e9)
    cognito, starter = boto3.client("cognito-idp"), agent_wakes.wake_sender()
    from .monitoring_enrichment import lambda_enricher
    enricher = lambda_enricher()   # None unless the stack set ENRICHMENT_BUCKET
    from .reference_images import attach_preview
    if is_decision_event(event):
        return handle_decision_ready(store, event, lambda monitor_id, job_id: run_router(
            store, monitor_id, task="doorbell", job_id=job_id, time_left=remaining, cognito=cognito, start_procedure=starter,
            enricher=enricher, previewer=attach_preview))
    # The model key is read from SSM only for the daily monitor-stories task; every other invocation leaves it alone.
    story_transport = lambda_story_transport() if event.get("task") == "monitor-stories" and event.get("publicationId") else None   # the fan-out run drafts nothing
    embedding_key = lambda_openai_key() if event.get("task") == "monitor-stories" and event.get("publicationId") else None
    cap = event.get("maxDecisions")
    if "planId" in event and not (isinstance(event["planId"], str) and event["planId"]):
        raise ValueError("planId must be a plan's id")
    if "maxDecisions" in event and (not isinstance(cap, int) or isinstance(cap, bool) or cap < 1):
        raise ValueError("maxDecisions must be a positive integer")
    if event.get("task") == "collect" and event.get("allMonitors") is True:
        # The safety-net collect: one collect per live Cyclotron monitor with a job due, each in its own invocation (own time budget and lock).
        started = monitors_with_due_jobs(store, time.time())
        for monitor_id in started:
            invoke_self(context, {"task": "collect", "monitorId": monitor_id})
        print(json.dumps({"collect": "fanned-out", "monitors": started}))
        return {"status": "fanned-out", "monitors": started}
    result = run_router(store, str(event.get("monitorId") or "hn"), task=event.get("task"), time_left=remaining, source_ids=event.get("sourceIds"),
                        cognito=cognito, start_procedure=starter, enricher=enricher, previewer=attach_preview, max_decisions=cap,
                        story_transport=story_transport, embedding_key=embedding_key,
                        hold_override=event.get("holdOverride") is False,
                        publication_id=event.get("publicationId"), plan_id=event.get("planId"),
                        suggest_queue=suggest_queue_from_environment(), story_queue=story_queue_from_environment() if event.get("task") == "monitor-stories" else None,
                        write=event.get("write") is True, dry_run=event.get("dryRun") is True,
                        item_ids=event.get("itemIds"), reference_ids=event.get("referenceIds"),
                        limit=event.get("limit") if isinstance(event.get("limit"), int) and event.get("limit") > 0 else None, monitor_stories_spend=monitor_stories_spend_for(store, event),
                        start_story_leads=lambda pid: invoke_self(context, {"task": "story-leads", "monitorId": str(event.get("monitorId") or "hn"), "publicationId": pid}),
                        start_feedback=lambda: invoke_self(context, {"task": "feedback", "monitorId": str(event.get("monitorId") or "hn")}),
                        fan_out=lambda pid: invoke_self(context, {**event, "publicationId": pid}))   # only false lifts the hold, and only for this invocation
    print(json.dumps({k: v for k, v in result.items() if k != "errors"} | {"errors": result.get("errors", [])[:3]}))
    follow_ups = plan_follow_ups(result, str(event.get("monitorId") or "hn"))
    for payload in follow_ups:
        invoke_self(context, payload)
        print(json.dumps({"monitorStories": "continuing", "monitorId": payload["monitorId"], "publicationId": payload["publicationId"], "planId": payload["planId"]}))
    return {k: result.get(k) for k in ("runId", "status", "reopened", "mode", "stoppedBy", "counts", "dryRun", "feedback", "autoAccept", "monitorStories", "storyLeads", "suggestUnchecked", "researchAssignments", "waitingForClassifier", "posted", "reason", "publications")}
