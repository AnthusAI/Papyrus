"""Work item B01 on the staff door: closing a monitor's waiting trigger row, and the parts of catching an agent up on a Story that no person's token reaches.

``trigger.skip`` changes one row and only its status, reason and who skipped it. The row's key is built here from the site's own publication, so a row of another publication
cannot be named, and the write holds only while the row exists and still waits. The function may update a row and not read one, so which row it is comes from the caller, who
sees the site's rows through ``automationOverview``. The monitoring stack names its table and writes the name to one parameter, which the function may read and no other.

Catching up reads two things here, and the caller's token reads the rest: the site's listener index, and whether a paid agent's quiet window is already pending for the Story.

``catch_up.start`` is the one step that spends. The server works out the missed wakes itself, checks the budget for all of them and only then sends any. The runner checks the
budget again for each run. What it needs beyond the door's approved rights comes from ``connected_starter``, which answers None until those rights are granted; the operation
then says so and starts nothing.
"""
from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable, Mapping, Sequence

from .. import spend_ledger
from ..automation_gate import STATUS_SKIPPED
from ..spend_brake import SpendBrake
from ..trigger_skip import SKIPPABLE, TRIGGER_PREFIX
from .door import AGENT, AUDIT_BUCKET_ENVIRONMENT_VARIABLE, AUDIT_SITE_ENVIRONMENT_VARIABLE, EDITOR, READ, STAFF_DOOR, DeclaredGrant, DoorCall, DoorOperation, DoorRefusal, TextField

SKIP_OPERATION = "trigger.skip"
LISTENERS_OPERATION = "catch_up.listeners"
QUIET_WINDOW_OPERATION = "catch_up.quiet_window"
START_OPERATION = "catch_up.start"
MONITORING_TABLE_ENVIRONMENT_VARIABLE = "PAPYRUS_MONITORING_TABLE_NAME"
MONITORING_TABLE_PARAMETER = "/papyrus/monitoring/table-name"
PLAIN_KEY = re.compile(r"[a-z0-9][a-z0-9._-]{0,127}")
VERSION_NUMBER = re.compile(r"[1-9][0-9]{0,8}")


def plain_key(call: DoorCall, name: str) -> str:
    if not PLAIN_KEY.fullmatch(call.input[name]):
        raise DoorRefusal("invalid_input", f"{name} is lower-case letters, digits, dots, hyphens and underscores.")
    return call.input[name]


def monitoring_table_name_from_the_parameter() -> str | None:
    import boto3
    from botocore.exceptions import ClientError

    try:
        return boto3.client("ssm").get_parameter(Name=MONITORING_TABLE_PARAMETER)["Parameter"]["Value"]
    except ClientError as error:
        if error.response["Error"]["Code"] == "ParameterNotFound":
            return None
        raise


def monitoring_table() -> Any:
    name = os.environ.get(MONITORING_TABLE_ENVIRONMENT_VARIABLE) or monitoring_table_name_from_the_parameter()
    if not name:
        raise DoorRefusal("not_available", "This site's AWS account has no monitoring table, so nothing was skipped. "
                                           f"The monitoring stack writes the name of its table to the parameter {MONITORING_TABLE_PARAMETER}, and that parameter is not there.")
    import boto3

    return boto3.resource("dynamodb").Table(name)


def person_and_agent(call: DoorCall) -> tuple[str, dict[str, str]]:
    """Who skipped the row, in one line and in full. The person is the token's; the agent's name is what the caller declares."""
    caller = call.caller
    agent = call.input.get("agent") if caller.actor_kind == AGENT else None
    label = f"agent: {agent or 'not named'}, for {caller.label}" if caller.actor_kind == AGENT else f"{caller.actor_kind}: {caller.label}"
    provenance = {"actorKind": caller.actor_kind, "person": caller.label, "personSub": caller.subject, "agent": agent, "onInstructionOf": caller.on_instruction_of, "quote": caller.quote}
    return label, {name: value for name, value in provenance.items() if value}


def refusal_of_a_row_that_does_not_wait(error: Exception) -> DoorRefusal | None:
    response = getattr(error, "response", None) or {}
    if (response.get("Error") or {}).get("Code") != "ConditionalCheckFailedException":
        return None
    stored = response.get("Item")
    if not stored:
        return DoorRefusal("not_found", "This site has no trigger row for that monitor, source and procedure.")
    status = stored.get("status")
    status = status.get("S") if isinstance(status, Mapping) else status
    if status == STATUS_SKIPPED:
        return DoorRefusal("constraint_conflict", "The row is already skipped.")
    return DoorRefusal("constraint_conflict", f"The row is {status}, not waiting: only a {', '.join(SKIPPABLE)} row can be skipped. A run that started ends with its own outcome.")


def skip_trigger(call: DoorCall) -> dict[str, Any]:
    monitor, procedure = plain_key(call, "monitorId"), plain_key(call, "procedureKey")
    publication = os.environ[AUDIT_SITE_ENVIRONMENT_VARIABLE]
    key = {"pk": f"MONITOR#{monitor}", "sk": f"{TRIGGER_PREFIX}{publication}#{procedure}#{call.input['sourceId']}"}
    label, provenance = person_and_agent(call)
    waiting = {f":waiting{position}": status for position, status in enumerate(SKIPPABLE)}
    try:
        answer = monitoring_table().update_item(
            Key=key,
            ConditionExpression=f"attribute_exists(pk) AND #s IN ({', '.join(waiting)})",
            UpdateExpression="SET #s = :skipped, #r = :reason, skippedBy = :by, skippedAt = :at, skippedProvenance = :provenance",
            ExpressionAttributeNames={"#s": "status", "#r": "reason"},
            ExpressionAttributeValues={**waiting, ":skipped": STATUS_SKIPPED, ":reason": call.input["reason"], ":by": label, ":at": call.now, ":provenance": provenance},
            ReturnValues="UPDATED_OLD",
            ReturnValuesOnConditionCheckFailure="ALL_OLD",
        )
    except Exception as error:
        refusal = refusal_of_a_row_that_does_not_wait(error)
        if refusal is None:
            raise
        raise refusal from None
    return {"sk": key["sk"], "from": answer["Attributes"]["status"], "to": STATUS_SKIPPED, "skippedBy": label}


def require_own_publication(call: DoorCall) -> str:
    publication = os.environ[AUDIT_SITE_ENVIRONMENT_VARIABLE]
    if call.input["publicationId"] != publication:
        raise DoorRefusal("not_found", "That publication is not this site's, so its agents are not caught up here.")
    if not call.context.tenant_id:
        raise DoorRefusal("not_available", "This site has no tenant, so no change feed reads a listener index and there is nothing to catch up on.")
    return publication


def read_site_object(key: str) -> bytes:
    import boto3

    return boto3.client("s3").get_object(Bucket=os.environ[AUDIT_BUCKET_ENVIRONMENT_VARIABLE], Key=key)["Body"].read()


def read_listeners(call: DoorCall) -> dict[str, Any]:
    from ..agent_listeners import KIND
    from ..site_store import version_key

    require_own_publication(call)
    version = call.input.get("version")
    if version is None:
        return {"document": None}
    if not VERSION_NUMBER.fullmatch(version):
        raise DoorRefusal("invalid_input", "version is a whole number from 1.")
    return {"document": json.loads(read_site_object(version_key(call.context.tenant_id, KIND, int(version))))}


def site_schedules(publication: str) -> Any:
    from ..agent_wakes import site_id
    from ..follow_up_timers import GROUP_PREFIX, GROUP_SUFFIX, OneShotSchedules

    return OneShotSchedules(group=f"{GROUP_PREFIX}{site_id(publication)}{GROUP_SUFFIX}")


def read_quiet_window(call: DoorCall) -> dict[str, Any]:
    from ..follow_up_timers import entry_name
    from ..wake_gate import COALESCE_RECORD_PREFIX

    publication = require_own_publication(call)
    return {"dueAt": site_schedules(publication).due_at(entry_name(COALESCE_RECORD_PREFIX + call.input["agent"], call.input["subject"]))}


@dataclass(frozen=True)
class CatchUpStarter:
    """What starting missed wakes takes. ``missed_wakes`` builds them from the site's own records and never from the call; ``decide`` is the site's policy on one wake
    (``agent_policy.run_gate``); ``spend_table`` is the spend ledger; ``send`` puts one wake on the site's queue."""

    missed_wakes: Callable[[str, str], Sequence[dict[str, Any]]]
    decide: Callable[[dict[str, Any]], Any]
    spend_table: Any
    send: Callable[[dict[str, Any]], Any]


def connected_starter(call: DoorCall) -> CatchUpStarter | None:
    """The seam for starting a catch-up. It needs rights the staff door does not hold: sending to the site's wake queue, and reading the spend ledger, the agent policy,
    the live listener index version and the Story's records."""
    return None


def expected_cost_of_one_run(table: Any, tenant_id: str, decision: Any) -> Decimal:
    """The owner's own figure for one run of the agent, else what its earlier runs typically cost, else nothing when neither is known."""
    responsibility = getattr(decision, "responsibility", None)
    document = getattr(getattr(decision, "state", None), "document", None) or {}
    owners_figure = ((document.get("agents") or {}).get(responsibility) or {}).get("budgetUsdPerRun")
    if owners_figure is not None:
        return Decimal(str(owners_figure))
    if not responsibility:
        return Decimal("0")
    history = spend_ledger.cost_history(table, tenant_id=tenant_id, responsibility=responsibility)
    if not history.runs:
        return Decimal("0")
    return Decimal(str(math.exp(float(history.sumLogMicroUsd) / history.runs))) / spend_ledger.MICRO


def refuse_what_the_budget_does_not_cover(starter: CatchUpStarter, wakes: Sequence[dict[str, Any]], tenant_id: str) -> None:
    brake = SpendBrake(starter.spend_table)
    expected = Decimal("0")
    for wake in wakes:
        try:
            decision = starter.decide(wake)
            if getattr(decision, "paid", None) is not False:
                expected += expected_cost_of_one_run(starter.spend_table, tenant_id, decision)
        except Exception:
            raise DoorRefusal("spend_unreadable", "The site's budget or what is spent of it could not be read, so nothing was started. Try again.") from None
        stop = brake.stop_for(wake, decision, expected_usd=expected)
        if stop is not None:
            raise DoorRefusal(stop.reason_code, f"Nothing was started. {stop.reason}")


def start_catch_up(call: DoorCall) -> dict[str, Any]:
    require_own_publication(call)
    starter = connected_starter(call)
    if starter is None:
        raise DoorRefusal("not_available", "Sending is not available on your sign-in yet; use the dry run to see the plan, then ask an operator or an admin with AWS access to send it with "
                                           "`papyrus --auth iam procedures catch-up ... --send`. Nothing was started.")
    wakes = starter.missed_wakes(call.input["agent"], call.input["storyId"])
    refuse_what_the_budget_does_not_cover(starter, wakes, call.context.tenant_id)
    for wake in wakes:
        starter.send(wake)
    return {"started": [wake["wakeKey"] for wake in wakes]}


OPERATIONS = (
    DoorOperation(
        name=SKIP_OPERATION,
        door=STAFF_DOOR,
        summary="Close one waiting trigger row of this site, with a reason, so it is never started.",
        handler=skip_trigger,
        input_rule={"monitorId": TextField(required=True, max_length=64), "procedureKey": TextField(required=True, max_length=128), "sourceId": TextField(required=True, max_length=500),
                    "reason": TextField(required=True, max_length=2000), "agent": TextField()},
        least_role=EDITOR,
        grants=(DeclaredGrant("dynamodb:UpdateItem", "monitor-rows"), DeclaredGrant("ssm:GetParameter", "monitoring-table-name")),
    ),
    DoorOperation(
        name=LISTENERS_OPERATION,
        door=STAFF_DOOR,
        summary="Read one version of the site's listener index: which agents listen for which change.",
        handler=read_listeners,
        input_rule={"publicationId": TextField(required=True), "version": TextField(max_length=9)},
        least_role=EDITOR,
        effect=READ,
        grants=(DeclaredGrant("s3:GetObject", "listener-index"),),
    ),
    DoorOperation(
        name=QUIET_WINDOW_OPERATION,
        door=STAFF_DOOR,
        summary="Read when a paid agent's pending quiet window for one Story ends.",
        handler=read_quiet_window,
        input_rule={"publicationId": TextField(required=True), "agent": TextField(required=True), "subject": TextField(required=True, max_length=300)},
        least_role=EDITOR,
        effect=READ,
        grants=(DeclaredGrant("scheduler:GetSchedule", "follow-up-timers"),),
    ),
    DoorOperation(
        name=START_OPERATION,
        door=STAFF_DOOR,
        summary="Start an agent for the wakes it missed on one Story, within the site's budget.",
        handler=start_catch_up,
        input_rule={"publicationId": TextField(required=True), "agent": TextField(required=True), "storyId": TextField(required=True, max_length=300)},
        least_role=EDITOR,
    ),
)
