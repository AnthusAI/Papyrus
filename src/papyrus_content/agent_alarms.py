"""The agents' alarms and the one runbook line each names (PPY-45ef76, slice J1; design section 9).

One alarm each, defined in the site backend's agent stack (``amplify/agents``) and heard by the operator listener (docs/operator-alerts.md), which reads the alarm catalog
(``infra/monitoring/alarm-catalog.yaml``) for what to say. An alarm has no action: nothing here pages anyone by itself.

* ``WakeDeadLetterAlarm``: a message is in the site's wake dead-letter queue, the one dead-letter queue every agent shares. A wake lands there only after its second delivery.
* ``UnknownRunAlarm``: a run is still ``unknown`` and unacknowledged after the queue's limits are used up (``overdue.WAKE_SETTLES_AFTER_SECONDS``): no second delivery is
  coming to settle it, so it stays until a person settles it. A scheduled check (``amplify/functions/agent-health``) measures the oldest one every 15 minutes (``check``).
* ``FeedLagAlarm``: a change feed's iterator age is at or above the longest one wake may run, so the feed, not a long run, is behind (the Lambda's own metric).
* ``BudgetReachedAlarm``: the site's budget was reached and paid work began to wait for the next cycle. The runner prints one metric line when it raises the cycle's one flag
  (``spend_stop.raise_cycle_flag``), so the alarm raises once for each cycle, as the flag does.
* ``DroppedTickAlarm``: a schedule's tick was dropped before it reached the queue (the schedule group's own metric).

``ALARMS`` is the one list of them: the template's construct names, what each measures, and the runbook line the alarm carries (what broke, the impact and the first thing to do).
A test holds the list against the templates (``scripts/test-agent-alarms.ts``) and against the catalog the listener reads, so an alarm with no runbook line, or a line with no alarm,
fails the build. The generated runbook (design section 7.3, slice D3) reads the same list for each agent's alarms.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

from . import run_attention
from .overdue import WAKE_SETTLES_AFTER_SECONDS
from .announcements.records import utc

NAMESPACE = "Papyrus/Agents"
SITE_DIMENSION = "Site"
UNKNOWN_RUN_MINUTES, BUDGET_REACHED = "UnknownRunMinutes", "BudgetReached"
#: A run that is still unknown after this long has no wake in flight that could settle it (the queue's limits, ``overdue.py``).
UNKNOWN_RUN_THRESHOLD_MINUTES = WAKE_SETTLES_AFTER_SECONDS // 60
CHECK_INTERVAL_MINUTES = 15
#: The longest one wake may run (the runner's Lambda timeout, ``amplify/agents/wake-queue.ts``): a feed whose iterator age is past it is behind by more than any one run explains.
FEED_LAG_THRESHOLD_SECONDS = 900


@dataclass(frozen=True)
class AgentAlarm:
    construct: str            # the alarm's construct name in the template: the operator catalog matches it in the alarm's name
    measures: str             # what the alarm watches, in a sentence
    what: str                 # the runbook line: what broke
    impact: str               # the runbook line: what stops
    next: str                 # the runbook line: the first thing to do


ALARMS = (
    AgentAlarm(
        "WakeDeadLetterAlarm", "messages visible in the site's wake dead-letter queue",
        "A wake the runner could not run after its second delivery is waiting in the site's agent wake dead-letter queue.",
        "That agent work did not run. Nothing was lost: the message holds the wake, and the run record names what happened to it.",
        "Read the message in the site's agent wakes dead-letter queue and the run record its wake key names (`papyrus procedures runs show`), fix the cause, then wake the agent again for the subject with "
        "`papyrus procedures wake AGENT --subject VALUE --reason TEXT`. Do not purge the queue."),
    AgentAlarm(
        "UnknownRunAlarm", f"the oldest run that is still unknown and unacknowledged, at {UNKNOWN_RUN_THRESHOLD_MINUTES} minutes",
        "An agent run started and recorded no result, and no second delivery of its wake is left to settle it.",
        "Whatever that run was doing may or may not have happened. Today lists it as Outcome unknown; the same agent's later runs are not held back.",
        "Open the run in Today or with `papyrus procedures runs show`, read what it wrote (its conduct lists every write by name and id), and settle it with `papyrus procedures acknowledge-run --run RUN` "
        "once you know whether the work happened."),
    AgentAlarm(
        "FeedLagAlarm", f"a change feed's iterator age, at {FEED_LAG_THRESHOLD_SECONDS // 60} minutes",
        "A change feed (the Item feed or the feed for References, reviews, Messages, translations and Deliveries) is reading its stream more than 15 minutes behind.",
        "Agents woken by a change hear of it late. Nothing is lost while the stream keeps its records (24 hours), and the overdue check finds the work a late wake missed.",
        "Read the feed function's log group for the failing record (a poison record blocks its shard until its retries end), fix the cause, and watch the iterator age fall. "
        "Do not delete the stream mapping."),
    AgentAlarm(
        "BudgetReachedAlarm", "a budget-reached line from the runner, once for each cycle",
        "The site's AI budget for the cycle was reached, and paid agent work is waiting for the next cycle.",
        "Paid agent runs wait and keep their wakes; free checks, reading, editing and serving continue. They run, in the order they arrived, when the cycle turns.",
        "Read the cycle's one flag on Today. To run the waiting work now an admin raises the budget in the newsroom (Administration, Automation, AI budget); otherwise nothing is needed."),
    AgentAlarm(
        "DroppedTickAlarm", "a schedule in the site's agent schedule group dropped a tick",
        "An agent's schedule tick was dropped before it reached the wake queue.",
        "That tick's work did not start; the next tick is unaffected, and a skipped tick is never replayed.",
        "Check the schedule group against the applied definitions (`papyrus procedures sync-schedules --brand VALUE --check`), fix what refused the tick (the queue or the scheduler role), then wake the agent by hand if the work is due."),
)
BY_CONSTRUCT = {alarm.construct: alarm for alarm in ALARMS}


def _minutes_between(then: str, now: datetime) -> float:
    return max(0.0, (now - datetime.fromisoformat(then.replace("Z", "+00:00"))).total_seconds() / 60)


def check(client: Any, now: datetime | None = None) -> dict[str, Any]:
    """The oldest run that is still ``unknown`` and unacknowledged, from the sparse attention index (one query; nothing else is read). ``oldestMinutes`` is 0 when there is none."""
    moment = now or datetime.now(timezone.utc)
    unknown = [run for run in run_attention.list_attention(client) if run.get("outcome") == "unknown" and run.get("dueAt")]
    oldest = min((str(utc(run["dueAt"])) for run in unknown), default=None)
    return {"unknown": len(unknown), "oldestMinutes": round(_minutes_between(oldest, moment), 1) if oldest else 0.0,
            "runs": [{"id": run["id"], "since": utc(run["dueAt"])} for run in unknown]}


def metric_line(site: str, metrics: Mapping[str, tuple[float, str]], **detail: Any) -> str:
    """One CloudWatch embedded-metric-format log line for ``site``: the metrics become what the alarms watch. Ids and counts only, no text."""
    if not site:
        raise ValueError("An agent metric names its site.")
    return json.dumps({
        "_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{"Namespace": NAMESPACE, "Dimensions": [[SITE_DIMENSION]],
                                                                          "Metrics": [{"Name": name, "Unit": unit} for name, (_, unit) in metrics.items()]}]},
        SITE_DIMENSION: site, **{name: value for name, (value, _) in metrics.items()}, **detail})


def unknown_run_line(site: str, result: Mapping[str, Any]) -> str:
    return metric_line(site, {UNKNOWN_RUN_MINUTES: (result["oldestMinutes"], "None")}, agentHealth={"unknown": result["unknown"], "runs": result["runs"]})


def budget_reached_line(site: str, period: str, cycle_start: str) -> str:
    return metric_line(site, {BUDGET_REACHED: (1, "Count")}, budget={"period": period, "cycleStart": cycle_start})
