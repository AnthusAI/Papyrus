"""Work item B01 through the staff door: ``procedures skip-trigger`` and ``procedures catch-up`` on the caller's own site sign-in.

Each verb runs its existing command. This module gives the command what it used to reach with AWS credentials:

* ``skip-trigger`` finds the row in the runs ``automationOverview`` shows the caller, and closes it with ``trigger.skip``. That list holds each automation's newest runs, so an
  older row is named with ``--procedure``.
* ``catch-up`` reads the Story, the agent and its runs with the caller's token, and the listener index and a pending quiet window through the door. Only an admin's token can
  read which version of the index is live; for an editor the same index is built from the definitions registered on the site's agents, as the deploy builds it.
* ``catch-up --send`` asks the door to start the agent. The door works out the wakes again and checks the budget; this module sends none. Until the door may start agents, it says so and the command exits with 1.

The least role is editor, and the door checks the token again. With AWS credentials on the command line both commands run directly, as before.
"""
from __future__ import annotations

import contextvars
import sys
from dataclasses import dataclass, replace
from typing import Any

from ..automation_gate import STATUS_SKIPPED
from ..door_ops.b01 import LISTENERS_OPERATION, QUIET_WINDOW_OPERATION, SKIP_OPERATION, START_OPERATION
from ..grammar import procedures
from ..trigger_skip import TRIGGER_PREFIX
from ._staff_door_client import DoorActor, actor_of_call, run_staff_operation
from .adapter import module_parts, move_wrapped_verb
from .roles import EDITOR, ParityDeclaration

SKIP_TRIGGER_WORDS = "procedures skip-trigger"
CATCH_UP_WORDS = "procedures catch-up"
SENDING_IS_NOT_AVAILABLE_EXIT_CODE = 1


@dataclass(frozen=True)
class CallerAtTheDoor:
    actor: DoorActor
    agent: str | None
    label: str


_CALLER_AT_THE_DOOR: contextvars.ContextVar[CallerAtTheDoor | None] = contextvars.ContextVar("papyrus_procedures_caller_at_the_staff_door", default=None)


def _rows_shown_to_the_caller(client: Any, monitor: str, source: str, procedure: str | None) -> list[dict[str, Any]]:
    from .. import signed_in_lane as lane
    from ..automations_signed_in import OVERVIEW_QUERY

    overview = lane.fetch(client, OVERVIEW_QUERY, "automationOverview", {"automationId": None}, noun="The monitor's items",
                          forbidden=lambda: lane.Refusal("Refused: skipping a monitor's item is for the site's editors and admins."))
    if overview.get("monitoring") not in (None, "ready"):
        raise lane.Refusal("skip-trigger needs the monitoring table, which is not connected to this site's account.")
    rows: dict[str, dict[str, Any]] = {}
    for automation in overview.get("automations") or []:
        trigger = automation.get("trigger") or {}
        key = automation.get("procedureKey")
        if trigger.get("kind") != "monitor" or (trigger.get("config") or {}).get("monitorId") != monitor or (procedure and key != procedure):
            continue
        for run in automation.get("runs") or []:
            if run.get("origin") == "monitor" and run.get("sourceId") == source:
                rows[key] = {"procedureKey": key, "status": run.get("triggerStatus"), "reason": run.get("reason"),
                             "sk": f"{TRIGGER_PREFIX}{trigger['config'].get('publicationId')}#{key}#{source}"}
    return list(rows.values())


def procedures_skip_trigger(flags: list[str]) -> None:
    from ..automations import skip_trigger_command
    from ..graphql_authoring import create_authoring_client
    from ..trigger_skip import SkipRefused, refuse_unless_waiting

    caller = _CALLER_AT_THE_DOOR.get()
    if caller is None:
        return skip_trigger_command(flags)
    client, _claims = create_authoring_client()

    def skip(monitor: str, source: str, reason: str, procedure: str | None, apply: bool) -> dict[str, Any]:
        if not reason.strip():
            raise SkipRefused("skipping a trigger row needs a reason (--reason): it is the only record of why the item was never started.")
        rows = _rows_shown_to_the_caller(client, monitor, source, procedure)
        if len(rows) > 1:
            raise SkipRefused(f"source {source} has {len(rows)} trigger rows on monitor {monitor} (one for each procedure); skip by naming one with --procedure.")
        if rows:
            refuse_unless_waiting(rows[0], source)
        elif not procedure or not apply:
            raise SkipRefused(f"monitor {monitor} has no trigger row for source {source} among the newest runs this site shows you. For an older row, name its procedure with --procedure "
                              "and leave out --dry-run.")
        if apply:
            fields = {"monitorId": monitor, "sourceId": source, "procedureKey": rows[0]["procedureKey"] if rows else procedure, "reason": reason, "agent": caller.agent}
            done = run_staff_operation(client, SKIP_OPERATION, fields, caller.actor)
        else:
            done = {"sk": rows[0]["sk"], "from": rows[0]["status"], "to": STATUS_SKIPPED, "skippedBy": caller.label}
        return {"monitor": monitor, "sourceId": source, "sk": done["sk"], "from": done["from"], "to": done["to"], "reason": reason.strip(), "skippedBy": done["skippedBy"], "applied": apply}

    return skip_trigger_command(flags, skip)


class SiteAtTheStaffDoor:
    """What ``catch_up_command`` reaches for besides the caller's client: the site's settings, its listener index, its pending timers and the start of a missed wake."""

    def __init__(self, client: Any, caller: CallerAtTheDoor, publication: str, agent: str):
        self._client, self._caller, self._publication, self._agent = client, caller, publication, agent
        self._started: list[str] | None = None

    def _ask(self, operation: str, **fields: str | None) -> dict[str, Any]:
        from ..agent_catch_up import CatchUpError
        from ..command_runner import NotFound, ToolError, ToolForbidden

        try:
            return run_staff_operation(self._client, operation, {"publicationId": self._publication, **fields}, self._caller.actor)
        except ToolForbidden as refusal:
            raise CatchUpError("not_authorized", str(refusal)) from None
        except NotFound as refusal:
            raise CatchUpError("not_found", str(refusal)) from None
        except ToolError as refusal:
            if operation == START_OPERATION and getattr(refusal, "door_code", None) == "not_available":
                raise CatchUpError("constraint_conflict", str(refusal), SENDING_IS_NOT_AVAILABLE_EXIT_CODE) from None
            raise CatchUpError("constraint_conflict", str(refusal)) from None

    def router_config(self, _monitor: str) -> dict[str, Any]:
        return {"publications": [{"publicationId": self._publication, "appsyncEndpoint": str(getattr(self._client, "endpoint", "") or ""), "tenantId": getattr(self._client, "tenant_id", None)}]}

    def current_version(self, tenant_id: str, kind: str) -> int:
        return 1

    def read_current(self, tenant_id: str, kind: str) -> dict[str, Any]:
        version = self._live_version(tenant_id, kind)
        document = self._ask(LISTENERS_OPERATION, version=str(version) if version else None)["document"]
        if document is not None or version == 0:
            return document or {}
        print("Your sign-in cannot read which listener index is live, so what the agent listens for was taken from the definitions registered on the site's agents.", file=sys.stderr)
        return self._index_of_registered_definitions()

    def _live_version(self, tenant_id: str, kind: str) -> int | None:
        from ..agent_policy.catalogue import SiteCatalogueTable
        from ..operator_errors import GraphQLRequestError
        from ..site_store import SiteStore

        try:
            return SiteStore(None, "", SiteCatalogueTable(self._client)).current_version(tenant_id, kind)
        except GraphQLRequestError as error:
            if "not authorized" in str(error).lower() or "unauthorized" in str(error).lower():
                return None
            raise

    def _index_of_registered_definitions(self) -> dict[str, Any]:
        from ..agent_listeners import build
        from ..agent_policy.console_rungs import registered_definitions
        from ..graphql_authoring import AUTOMATION_FIELDS

        rows = self._client.list_tenant_rows("Automation", AUTOMATION_FIELDS)
        return build(registered_definitions(rows), {row["definitionId"]: row["id"] for row in rows if row.get("definitionId")})

    def pending_due_at(self, _record_kind: str, subject: str) -> str | None:
        return self._ask(QUIET_WINDOW_OPERATION, agent=self._agent, subject=subject)["dueAt"]

    def send(self, request: dict[str, Any]) -> None:
        from ..agent_catch_up import CatchUpError

        if self._started is None:
            self._started = self._ask(START_OPERATION, agent=self._agent, storyId=request["trigger"]["story"])["started"]
        if request["wakeKey"] not in self._started:
            raise CatchUpError("constraint_conflict", "The Story changed while the agent was being caught up. Run the command again without --send to see what it still misses.")


def procedures_catch_up(flags: list[str]) -> int:
    from ..agent_catch_up import catch_up_command
    from ..graphql_authoring import create_authoring_client

    caller = _CALLER_AT_THE_DOOR.get()
    if caller is None:
        return catch_up_command(flags)
    given = dict(zip(flags, flags[1:]))
    client, _claims = create_authoring_client()
    site = SiteAtTheStaffDoor(client, caller, given.get("--publication", ""), given.get("--agent", ""))
    return catch_up_command(flags, client_factory=lambda _tenant: client, reader_factory=lambda: site, site_store_factory=lambda _client: site,
                            sender_factory=lambda: site.send, timers_factory=lambda _publication: site)


def _runs_with_aws_credentials(staff: Any) -> bool:
    from ..user_auth_mode import iam_requested

    return getattr(staff, "through", None) == "cli" and iam_requested()


def _caller_at_the_door(staff: Any, principal: Any, arguments: dict[str, Any]) -> CallerAtTheDoor | None:
    if _runs_with_aws_credentials(staff):
        return None
    actor, subject = actor_of_call(principal, arguments), getattr(principal, "subject", None)
    if actor.kind == "agent":
        return CallerAtTheDoor(actor, subject, f"agent: {subject}, for {getattr(principal, 'delegated_by', None) or 'the person signed in'}")
    return CallerAtTheDoor(actor, None, f"person: {subject}")


def _moved(words: str, function: Any, note: str):
    old = {verb.words: verb for verb in procedures.VERBS if verb.cli_function}[words]
    move = move_wrapped_verb(replace(old, cli_function=f"{__name__}:{function.__name__}", help=f"{old.help} {note}"), ParityDeclaration(least_role=EDITOR))

    def handler(staff, principal, **arguments):
        token = _CALLER_AT_THE_DOOR.set(_caller_at_the_door(staff, principal, arguments))
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _CALLER_AT_THE_DOOR.reset(token)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


MOVED, COMMANDS, VERBS, HANDLERS = module_parts((
    _moved(SKIP_TRIGGER_WORDS, procedures_skip_trigger,
           "It runs on an editor's or admin's own sign-in. An item that is not among the newest runs the site shows needs --procedure."),
    _moved(CATCH_UP_WORDS, procedures_catch_up,
           "Without --send it runs on an editor's or admin's own sign-in, where --publication is the site's own and --monitor is not used. A paid agent starts only within the site's budget. "
           "--send needs --auth iam until the site's staff door is allowed to start agents."),
))
