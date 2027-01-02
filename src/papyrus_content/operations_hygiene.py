"""Operations hygiene: the one daily sweep that makes a silent failure loud (PPY-50445c, M8 of docs/design/always-on-agents-architecture.md).

It reads, writes flags and re-sends wakes, and nothing else. It never retries a deploy, never purges a cache, never touches an AWS resource but to read it.

* **Overdue records** (``overdue.recover``): each Delivery or soft review whose due time passed with no wake in flight has its wake sent again with the key its own timer would have used, and
  one flag. A hard-review Delivery that ran and waits for a person is left alone (``overdue.awaits_a_person``): its wake ran and it raised its own flag.
* **Dead letters**: a wake the queue gave up on after its limits (``amplify/agents/wake-queue.ts``) sits in the site's dead-letter queue; one flag for each queue for each day it holds any.
* **A failed deploy**: the site's newest deploy job ended FAILED; one flag for that job, with the line of its log that says why. It is reported, never retried.
* **Announce runs that failed** (``announce_recovery``): each Story whose announce run failed within the last 48 hours and has no Announcement gets its wake sent again, a few Stories a sweep;
  the answer's ``recovered`` lists them. An older one is left for a person.
* **Runs still ``unknown``**: counted and named; Today already lists them for settling, so no second flag.
* **Spend against the budget** is the spend stop's (``spend_stop.py``), which already pauses and tells a person; it is not read twice here.

The answer is one ``summary``: ``clean``, or what needs a person, so each morning's Today has a hygiene line (``today.hygiene_line``). A reader that cannot be reached is a finding, never a
silent skip: the sweep says it could not check.
"""
from __future__ import annotations

import re

from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

from . import overdue, review_requests

RAISED_BY = overdue.RAISED_BY
CLEAN = "clean"
NEEDS_A_PERSON = "needs a person"


def _flag(client: Any, *, subject_id: str, request_id: str, reason: str, ask: str, now: datetime) -> str:
    """One flag, once: the id is made from what it is about, so checking again finds the first."""
    existing = client.get_record("ReviewRequest", request_id)
    review_requests.raise_review(client, subject={"type": "batch", "id": subject_id}, mode="flag", raised_by=RAISED_BY, request_id=request_id, reason=reason, ask=ask, now=now)
    return "existing" if existing else "raised"


def dead_letter_findings(client: Any, counts: Callable[[], Mapping[str, int]], now: datetime) -> list[dict[str, Any]]:
    """One finding for each dead-letter queue that holds a message. ``counts()`` is ``{queue name: messages}``."""
    day = now.strftime("%Y%m%d")
    found = []
    for queue, messages in sorted(counts().items()):
        if messages <= 0:
            continue
        flag = _flag(client, subject_id=f"dead-letter:{queue}", request_id=f"hygiene-dead-letter-{queue.lower().replace('.', '-')}-{day}"[:128],
                     reason=f"Hygiene: {messages} wake{'s' if messages != 1 else ''} in the dead-letter queue {queue}: the queue gave up on them after its limits, so nothing ran for them.",
                     ask="Look at the queue's messages and the runs they were for; a dead-lettered wake is never sent again by itself.", now=now)
        found.append({"kind": "dead_letter", "queue": queue, "messages": messages, "flag": flag})
    return found


def failed_deploy_findings(client: Any, newest_job: Callable[[], Mapping[str, Any] | None], now: datetime) -> list[dict[str, Any]]:
    """A finding when the site's newest deploy job FAILED. ``newest_job()`` is ``{"jobId", "status", "endedAt", "reason"}`` or None when the site has no job."""
    job = newest_job()
    if not job or str(job.get("status")).upper() != "FAILED":
        return []
    words = str(job.get("reason") or "no reason in the job log")[:300]
    flag = _flag(client, subject_id=f"deploy:{job['jobId']}", request_id=f"hygiene-deploy-failed-{str(job['jobId']).lower()}"[:128],
                 reason=f"Hygiene: the site's newest deploy (job {job['jobId']}, ended {job.get('endedAt')}) failed: {words}",
                 ask="Read the job's log in Amplify and fix the cause; the sweep never retries a deploy.", now=now)
    return [{"kind": "failed_deploy", "jobId": job["jobId"], "endedAt": job.get("endedAt"), "reason": words, "flag": flag}]


def unknown_runs(attention_runs: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The runs whose outcome is still unknown, named: Today lists them for settling, so the sweep only says how many."""
    return [{"kind": "unknown_run", "runId": run["id"], "since": run.get("dueAt") or run.get("finishedAt")} for run in attention_runs if run.get("outcome") == "unknown"]


def raise_could_not_check_flag(client: Any, what: str, why: str, now: datetime) -> str:
    """One flag for each thing the sweep could not check, for each day: a sweep that ends asking a person says what it needs and puts it where a person looks (Today)."""
    slug = re.sub(r"[^a-z0-9]+", "-", what.lower()).strip("-")
    return _flag(client, subject_id=f"could-not-check:{slug}", request_id=f"hygiene-could-not-check-{slug}-{now.strftime('%Y%m%d')}"[:128],
                 reason=f"Hygiene could not check {what}: {why}.",
                 ask="Give the sweep what it lacks (the setting or the read right named here); until then this check does not happen, and the sweep says so each day.", now=now)


def sweep(client: Any, *, now: datetime | None = None, recover: Callable[[datetime], list[dict[str, Any]]], dead_letters: Callable[[], Mapping[str, int]] | None,
          newest_deploy: Callable[[], Mapping[str, Any] | None] | None, attention_runs: Sequence[Mapping[str, Any]],
          recover_announces: Callable[[datetime], list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """The daily sweep. ``recover(now)`` is ``overdue.recover`` over the site's timers and queue; ``dead_letters`` and ``newest_deploy`` are the readers, ``None`` when the site names
    no queue or deploy app to read (said in the answer, never skipped quietly)."""
    moment = now or datetime.now(timezone.utc)
    findings: list[dict[str, Any]] = []
    could_not: list[str] = []
    resent = recover(moment)
    findings += [{**entry, "record": entry.get("kind"), "kind": "overdue"} for entry in resent]
    for name, reader, make, setting in (("dead-letter queues", dead_letters, lambda: dead_letter_findings(client, dead_letters, moment), "the site's publication id (PAPYRUS_AGENT_PUBLICATION_ID)"),
                                        ("the newest deploy", newest_deploy, lambda: failed_deploy_findings(client, newest_deploy, moment),
                                         f"the site's Amplify app and branch ({DEPLOY_APP_ENV}, {DEPLOY_BRANCH_ENV}), which the schedule's wake carries from the deploy")):
        if reader is None:
            could_not.append(f"{name} (this site names nothing to read)")
            raise_could_not_check_flag(client, name, f"this run was given no {setting}", moment)
            continue
        try:
            findings += make()
        except Exception as error:   # noqa: BLE001 - a reader that fails is a finding, with its reason
            could_not.append(f"{name} ({type(error).__name__}: {str(error)[:120]})")
            raise_could_not_check_flag(client, name, f"the read failed with {type(error).__name__}: {str(error)[:200]}", moment)
    recovered: list[dict[str, Any]] = []
    if recover_announces is not None:
        try:
            recovered = recover_announces(moment)
        except Exception as error:   # noqa: BLE001 - a recovery that fails is a finding, with its reason
            could_not.append(f"announce recovery ({type(error).__name__}: {str(error)[:120]})")
    findings += unknown_runs(attention_runs)
    return {"state": CLEAN if not findings and not could_not else NEEDS_A_PERSON, "summary": summary_of(findings, could_not), "findings": findings, "couldNotCheck": could_not, "recovered": recovered,
            "checkedAt": moment.strftime("%Y-%m-%dT%H:%M:%SZ")}


def summary_of(findings: Sequence[Mapping[str, Any]], could_not: Sequence[str]) -> str:
    """One line: ``clean``, or what needs a person, by kind."""
    if not findings and not could_not:
        return CLEAN
    counts: dict[str, int] = {}
    for finding in findings:
        counts[finding["kind"]] = counts.get(finding["kind"], 0) + 1
    words = {"overdue": "overdue record", "dead_letter": "dead-letter queue with messages", "failed_deploy": "failed deploy", "unknown_run": "run with an unknown outcome"}
    parts = [f"{count} {words[kind]}{'' if count == 1 else 's'}" for kind, count in counts.items()]
    parts += [f"could not check {item}" for item in could_not]
    return NEEDS_A_PERSON + ": " + "; ".join(parts)


# --- the readers: AWS reads and nothing else -----------------------------------------------------------------------------------------------------


def sqs_dead_letter_counts(sqs: Any, queue_urls: Sequence[str]) -> Callable[[], dict[str, int]]:
    """``{queue name: ApproximateNumberOfMessages}`` for each dead-letter queue URL (a read of its attributes)."""
    def counts() -> dict[str, int]:
        found = {}
        for url in queue_urls:
            attributes = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"])["Attributes"]
            found[url.rstrip("/").rsplit("/", 1)[-1]] = int(attributes.get("ApproximateNumberOfMessages", 0)) + int(attributes.get("ApproximateNumberOfMessagesNotVisible", 0))
        return found
    return counts


def sqs_dead_letter_counts_by_name(sqs: Any, queue_names: Sequence[str]) -> Callable[[], dict[str, int]]:
    """The same read by queue name: the URL is looked up (``GetQueueUrl``), then the attributes."""
    def counts() -> dict[str, int]:
        return sqs_dead_letter_counts(sqs, [sqs.get_queue_url(QueueName=name)["QueueUrl"] for name in queue_names])()
    return counts


def amplify_newest_job(amplify: Any, app_id: str, branch: str) -> Callable[[], dict[str, Any] | None]:
    """The newest deploy job of the site's app and branch: its id, status, end time, and for a FAILED one the line of its log that says why (the failed step's name)."""
    def newest() -> dict[str, Any] | None:
        jobs = amplify.list_jobs(appId=app_id, branchName=branch, maxResults=1).get("jobSummaries") or []
        if not jobs:
            return None
        job = jobs[0]
        found = {"jobId": str(job["jobId"]), "status": job["status"], "endedAt": str(job.get("endTime") or ""), "reason": ""}
        if str(job["status"]).upper() == "FAILED":
            detail = amplify.get_job(appId=app_id, branchName=branch, jobId=job["jobId"]).get("job", {})
            failed = [step for step in detail.get("steps", []) if str(step.get("status")).upper() == "FAILED"]
            found["reason"] = (f"step {failed[0].get('stepName')} failed" + (f" (log {failed[0].get('logUrl')})" if failed[0].get("logUrl") else "")) if failed else "the job failed"
        return found
    return newest


# --- the run -------------------------------------------------------------------------------------------------------------------------------------

DEPLOY_APP_ENV, DEPLOY_BRANCH_ENV = "PAPYRUS_CMS_AMPLIFY_APP_ID", "PAPYRUS_CMS_BRANCH"


def run_sweep(environment: Mapping[str, str] | None = None, *, client: Any = None, now: datetime | None = None, boto: Any = None) -> dict[str, Any]:
    """The procedure's step: the sweep over this site, with the site's own client and names. ``outcome`` is ``nothing`` (reason ``clean``) or ``asked`` (reason ``needs_a_person``): a run
    that found something for a person asks; it never ends ``acted`` because its writes are flags and wakes only."""
    import os

    from . import announce_recovery, run_attention
    from .announcements.decisions import Announcements
    from .agent_wakes import dead_letter_queue_name, wake_sender
    from .announcements.deliveries import Deliveries
    from .graphql_authoring import create_authoring_client

    env = os.environ if environment is None else environment
    client = client or create_authoring_client()[0]
    moment = now or datetime.now(timezone.utc)
    wake_requests = overdue.site_timer_wake_requests(env, appsync_endpoint=str(env.get("PAPYRUS_GRAPHQL_ENDPOINT") or ""))
    send = wake_sender()

    def recover(at: datetime) -> list[dict[str, Any]]:
        return overdue.recover(client, deliveries=Deliveries(client), wake_request=wake_requests["Delivery"], review_deadline_wake_request=wake_requests["ReviewRequest"], send=send, now=at)

    publication = (env.get("PAPYRUS_AGENT_PUBLICATION_ID") or "").strip()   # the site the run is for: its wake dead-letter queue is named from it
    app, branch = (env.get(DEPLOY_APP_ENV) or "").strip(), (env.get(DEPLOY_BRANCH_ENV) or "").strip()
    if boto is None:
        import boto3 as boto
    attention_runs = run_attention.list_attention(client)

    def recover_announces(at: datetime) -> list[dict[str, Any]]:
        return announce_recovery.recover(client, announcements=Announcements(client), attention_runs=attention_runs, send=send, now=at)

    answer = sweep(client, now=moment, recover=recover, recover_announces=recover_announces, dead_letters=sqs_dead_letter_counts_by_name(boto.client("sqs"), [dead_letter_queue_name(publication)]) if publication else None,
                   newest_deploy=amplify_newest_job(boto.client("amplify"), app, branch) if app and branch else None, attention_runs=attention_runs)
    return {"summary": answer["summary"], "result": answer, "run_outcome": "nothing" if answer["state"] == CLEAN else "asked",
            "run_outcome_reason": "clean" if answer["state"] == CLEAN else "needs_a_person"}
