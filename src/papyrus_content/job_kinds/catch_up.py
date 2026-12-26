"""``procedures catch-up --send`` as a job: start an agent for the changes it missed on one Story (``agent_catch_up.py`` says what those are).

The job calls no model, but each run it starts may. So the runner works out the missed wakes from the site's own records, adds up what they are expected to cost, and asks the
budget for all of them before it sends the first. Each run it starts still sets its own money aside. A wake keeps the change feed's own key, so sending one twice starts one run
and the job is safe to repeat.
"""
from __future__ import annotations

import math
from decimal import Decimal
from typing import Any, Mapping

from ..door_ops.door import EDITOR, DoorCall, DoorRefusal, TextField
from ..spend_estimates import ESTIMATED_USD, PROCEDURE_RUN
from . import JobKind
from .meter import JobMeter, JobStopped

NOTHING_MISSED = "nothing_missed"
NOT_THE_STORYS_LINEAGE = "not_found"
PENDING_QUIET_WINDOWS = "pendingQuietWindows"
AGENT_ID = r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}"
STORY_LINEAGE_ID = r"[A-Za-z0-9][A-Za-z0-9._:-]{0,199}"


def pending_quiet_windows(call: DoorCall, checked: Mapping[str, str]) -> dict[str, Any]:
    """When a paid agent's quiet window already waits for this Story, or for the agent as a whole. The runner has no right to read a timer and the door has."""
    from ..door_ops.b01 import due_at_of_quiet_window

    if not call.context.tenant_id:
        raise DoorRefusal("not_available", "This site has no tenant, so no change feed reads a listener index and there is nothing to catch up on.")
    found = {subject: due_at_of_quiet_window(checked["agent"], subject) for subject in (checked["storyId"], checked["agent"])}
    return {PENDING_QUIET_WINDOWS: {subject: due_at for subject, due_at in found.items() if due_at}}


def expected_cost_of_one_run(table: Any, tenant_id: str, decision: Any) -> Decimal:
    """The owner's own figure for one run of the agent, else what its earlier runs typically cost, and never less than the runner sets aside for a run."""
    from .. import spend_ledger

    least = ESTIMATED_USD[PROCEDURE_RUN]
    responsibility = getattr(decision, "responsibility", None)
    document = getattr(getattr(decision, "state", None), "document", None) or {}
    owners_figure = ((document.get("agents") or {}).get(responsibility) or {}).get("budgetUsdPerRun")
    if owners_figure is not None:
        return max(least, Decimal(str(owners_figure)))
    if not responsibility:
        return least
    history = spend_ledger.cost_history(table, tenant_id=tenant_id, responsibility=responsibility)
    if not history.runs:
        return least
    return max(least, Decimal(str(math.exp(float(history.sumLogMicroUsd) / history.runs))) / spend_ledger.MICRO)


def policy_of_site(client: Any, site: Mapping[str, Any]) -> Any:
    import boto3

    from ..agent_policy import PolicyGate

    return PolicyGate.for_site(client, s3=boto3.client("s3"), bucket=site["siteBucket"], tenant_id=site["tenantId"])


def queue_sender() -> Any:
    from ..agent_wakes import wake_sender

    return wake_sender()


def refuse_what_the_budget_does_not_cover(table: Any, gate: Any, wakes: list[dict[str, Any]], site: Mapping[str, Any]) -> None:
    """Every wake that will start a paid run counts, together, before any is sent."""
    from ..spend_brake import SPEND_UNREADABLE, SpendBrake

    expected, asked_for = Decimal("0"), None
    try:
        for wake in wakes:
            decision = gate.decide(wake)
            paid = decision.start and decision.paid is not False
            if paid:
                expected += expected_cost_of_one_run(table, site["tenantId"], decision)
            if paid or asked_for is None:
                asked_for = decision
    except Exception as error:
        raise JobStopped.failed(SPEND_UNREADABLE, f"The site's policy or what is spent of its budget could not be read ({type(error).__name__}), so no agent was started. Try again.") from error
    stop = SpendBrake(table).stop_for(dict(site), asked_for, estimate_usd=expected) if expected else None
    if stop is not None:
        raise JobStopped.nothing_to_do(stop.reason_code, f"No agent was started. {stop.summary or stop.reason}")


def start_the_missed_wakes(client: Any, given: Mapping[str, str], meter: JobMeter) -> dict[str, Any]:
    from ..agent_catch_up import CatchUpError, catch_up
    from ..agent_policy.console_rungs import index_of_registered_definitions
    from ..item_change_feed import Site
    from ..story_checklist import read_steps
    from ..story_links import resolve_story

    site, agent = meter.site, given["agent"]
    if not site.get("tenantId"):
        raise JobStopped.failed("not_available", "This site has no tenant, so no change feed reads a listener index and there is nothing to catch up on.")
    try:
        story = resolve_story(client, given["storyId"])
    except ValueError as error:
        raise JobStopped.failed(NOT_THE_STORYS_LINEAGE, str(error)) from None
    if (story.get("lineageId") or story["id"]) != given["storyId"]:
        raise JobStopped.failed(NOT_THE_STORYS_LINEAGE, "storyId is the Story's lineage id, and this is not one.")
    windows = meter.facts.get(PENDING_QUIET_WINDOWS) or {}
    missed: list[dict[str, Any]] = []
    try:
        plan = catch_up(client=client, story=story, steps=read_steps(client, given["storyId"]), agent=agent, index=index_of_registered_definitions(client),
                        site=Site(publication_id=site["publicationId"], appsync_endpoint=site["appsyncEndpoint"], tenant_id=site["tenantId"], site_bucket=site.get("siteBucket"),
                                  openai_key_parameter=site.get("openaiKeyParameter"), site_origin=site.get("siteOrigin"), site_urls=site.get("siteUrls")),
                        send=missed.append, tenant_id=site["tenantId"], pending_timer=lambda _record_kind, subject: windows.get(subject))
    except CatchUpError as error:
        raise JobStopped.failed(error.code, error.message) from None
    if not missed:
        waiting = sum(1 for wake in plan["wakes"] if wake.get("waitingForQuietWindowUntil"))
        note = plan.get("note") or (f"{waiting} of its wakes already wait for the agent's quiet window; the others ran before." if waiting else "The agent already ran for every one.")
        return {"run_outcome": "nothing", "run_outcome_reason": NOTHING_MISSED, "summary": f"{agent} has nothing to catch up on. {note}", "started": []}
    refuse_what_the_budget_does_not_cover(meter.ledger_table(), policy_of_site(client, site), missed, site)
    send, started = queue_sender(), []
    for wake in missed:
        try:
            meter.check()
        except JobStopped as stop:
            stop.output = {"started": started}
            raise
        send(wake)
        started.append(wake["wakeKey"])
    return {"summary": f"Started {agent} for {len(started)} missed change{'' if len(started) == 1 else 's'} of the Story.", "story": given["storyId"], "started": started}


KINDS = (
    JobKind(
        key="catch-up",
        version=1,
        summary="Start an agent for the changes it missed on one Story.",
        command="papyrus_content.job_kinds.catch_up:start_the_missed_wakes",
        input_rule={"agent": TextField(required=True, pattern=AGENT_ID), "storyId": TextField(required=True, pattern=STORY_LINEAGE_ID)},
        least_role=EDITOR,
        paid=False,
        starts_paid_runs=True,
        safe_to_repeat=True,
        timeout_seconds=300,
        precheck=pending_quiet_windows,
    ),
)
