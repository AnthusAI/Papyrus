"""A site for the tests and the Gherkin steps of ``B01_door``: what the caller's token may read, and the real staff door over in-memory services."""
from __future__ import annotations

import json
from contextlib import ExitStack, nullcontext
from types import SimpleNamespace
from typing import Any
from unittest import mock

import boto3

from ...agent_poke_in import RUN_WAKES_INDEX
from ...automations import run_entry
from ...command_runner import StaffReads, run_command
from ...door_ops import b01
from ...door_ops.door import STAFF_DOOR, run_door
from ...door_ops.door_fakes import SITE, AccountWithAMonitoringTable, MonitorRows, door_event, person
from ...job_kinds import discovered_kinds
from ...job_kinds.fakes import JobSite
from ...operator_errors import GraphQLRequestError
from ...tenant_context import build_event_tenant_context
from ..B01_door import CATCH_UP_WORDS, SKIP_TRIGGER_WORDS

PROCEDURE = "ruling-analysis"
STORY_SLUG = "a-ruling"
SKIP_ARGUMENTS = {"monitor": "ttab", "source": "1-A", "reason": "Done by hand"}
CATCH_UP_ARGUMENTS = {"agent": "finish", "subject": "story-1", "monitor": "ttab", "publication": SITE}
STORY = {"id": "story-1-v1", "lineageId": "story-1", "versionNumber": 1, "versionState": "current", "type": "ruling", "section": "rulings", "stage": "review",
         "updatedAt": "2026-12-21T20:50:00Z"}
DEFINITION = {"id": "finish", "responsibility": "finish", "operations": {"story.save": "auto"}, "procedure": "ruling_finish", "paid": True, "serialBy": "subject", "safeToRepeat": False,
              "wakes": {"changes": [{"kind": "Item", "change": "stage_entered", "filter": {"stage": "review"}}]}}
LISTENERS = {"changes": {"Item/stage_entered": [{"agent": "finish", "responsibility": "finish", "procedure": "ruling_finish", "paid": True, "serialBy": "subject",
                                                 "filter": {"stage": "review"}}]}}
SETTINGS = {"PAPYRUS_DOOR_SITE_ID": SITE, "PAPYRUS_TENANT_ID": "alpha"}


class SkipAndCatchUpSite:
    endpoint = "https://api.example.test/graphql"
    tenant_id = "alpha"

    def __init__(self, *groups: str):
        self.jobs, self.table = JobSite(kinds=discovered_kinds()), MonitorRows()
        self.jobs.work, self.jobs.document["agents"] = None, {"finish": {"rung": "auto"}}
        self.world = self.jobs.world
        self.world.other = self
        self.runs_of_the_agent: list[dict[str, Any]] = []
        self.identity = person("edie", *groups)
        self.groups = set(groups)
        self.automation = {"id": "finish", "enabled": True, "responsibility": "finish", "definitionId": "finish", "definition": json.dumps(DEFINITION)}
        self.pending: str | None = None
        self.account: AccountWithAMonitoringTable | None = None
        self.door_operations: list[dict[str, Any]] = []

    @property
    def sent(self) -> list[dict[str, Any]]:
        return self.jobs.agent_wakes_sent

    def _overview(self) -> dict[str, Any]:
        by_procedure: dict[str, list[dict[str, Any]]] = {}
        for row in self.table.rows.values():
            if row["publicationId"] == SITE:
                by_procedure.setdefault(row["procedureKey"], []).append(run_entry(row, None))
        automations = [{"procedureKey": procedure, "trigger": {"kind": "monitor", "config": {"monitorId": "ttab", "publicationId": SITE}}, "runs": runs} for procedure, runs in by_procedure.items()]
        return {"state": "ready", "monitoring": "ready", "automations": automations}

    def graphql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        if "automationOverview" in query:
            return {"automationOverview": json.dumps(self._overview())}
        if "getSiteDocument" in query:
            if "admin" not in self.groups:
                raise GraphQLRequestError("Not Authorized to access getSiteDocument on type Query")
            return {"getSiteDocument": {"currentVersion": 7}}
        assert "staffOperation(" in query, query
        given = dict(variables or {})
        self.door_operations.append(given)
        event = door_event(STAFF_DOOR, given["op"], given["input"], identity=self.identity, request_id=given["requestId"],
                           **{name: value for name, value in given.items() if name not in ("op", "input", "requestId")})
        with self.jobs.connected() if self.account is None else nullcontext():
            answer = run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=self.world.services, log=self.world.logged.append)
        return {"staffOperation": json.dumps(answer)}

    def get_record(self, model: str, _record_id: str) -> dict[str, Any] | None:
        assert model == "Automation"
        return self.automation

    def list_tenant_rows(self, model: str, _fields: str) -> list[dict[str, Any]]:
        assert model == "Automation"
        return [self.automation]

    def list_by_index(self, index: str, key: str, **_options: Any) -> list[dict[str, Any]]:
        rows = {"itemsByLineageAndVersion": [STORY] if key == STORY["lineageId"] else [], RUN_WAKES_INDEX: self.runs_of_the_agent,
                "itemBySlug": [STORY] if key == STORY_SLUG else []}
        return rows.get(index, [])

    def deliver_the_job(self, **options: Any) -> dict[str, Any]:
        with self.connected():
            return self.jobs.deliver(**options)

    def connected(self) -> ExitStack:
        """The door's own reads, over this site instead of AWS."""
        stack = ExitStack()
        if self.account is None:
            stack.enter_context(mock.patch.object(b01, "monitoring_table", lambda: self.table))
        else:
            stack.enter_context(mock.patch.object(boto3, "client", self.account.client))
            stack.enter_context(mock.patch.object(boto3, "resource", self.account.resource))
        stack.enter_context(mock.patch.object(b01, "read_site_object", lambda key: json.dumps(LISTENERS).encode()))
        stack.enter_context(mock.patch.object(b01, "site_schedules", lambda publication: SimpleNamespace(due_at=lambda name: self.pending)))
        return stack

    def run(self, words: str, principal: Any, *, through: str | None = None, **arguments: Any) -> dict[str, Any]:
        staff = StaffReads(self)
        staff.site_admin = "admin" in self.groups
        staff.available_commands = frozenset({words})
        if through:
            staff.through = through
        given = {SKIP_TRIGGER_WORDS: SKIP_ARGUMENTS, CATCH_UP_WORDS: CATCH_UP_ARGUMENTS}[words]
        with self.connected():
            return run_command(principal, words, {**given, **arguments}, staff=staff)
