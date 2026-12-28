"""A site for the tests and the Gherkin steps of ``knowledge runs start``: the real staff door and runner over in-memory services, and the budget as the agent-policy function shows it."""
from __future__ import annotations

import json
from typing import Any

from ...agent_policy.console_budget import read_budget
from ...command_runner import StaffReads, run_command
from ...door_ops.door import STAFF_DOOR, run_door
from ...door_ops.door_fakes import door_event, person
from ...job_kinds import discovered_kinds
from ...job_kinds.fakes import ENDPOINT, JobSite
from ...operator_errors import GraphQLRequestError
from ...tenant_context import build_event_tenant_context
from ..J01_knowledge_run import START_WORDS


class KnowledgeRunSite:
    endpoint = ENDPOINT
    tenant_id = "alpha"

    def __init__(self, *groups: str, **options: Any):
        self.jobs = JobSite(kinds=discovered_kinds(), **options)
        self.jobs.work = None
        self.groups, self.identity = set(groups), person("ada", *groups)
        self.door_operations: list[dict[str, Any]] = []
        self.recorded_runs: list[dict[str, Any]] = []
        self.budget_is_readable = True

    def graphql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        given = dict(variables or {})
        if "agentPolicyChange" in query:
            return {"agentPolicyChange": json.dumps(self._agent_policy_function(json.loads(given["input"])))}
        assert "staffOperation(" in query, query
        self.door_operations.append(given)
        event = door_event(STAFF_DOOR, given["op"], given["input"], identity=self.identity, request_id=given["requestId"],
                           **{name: value for name, value in given.items() if name not in ("op", "input", "requestId")})
        with self.jobs.connected():
            answer = run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=self.jobs.world.services, log=self.jobs.world.logged.append)
        return {"staffOperation": json.dumps(answer)}

    def _agent_policy_function(self, request: dict[str, Any]) -> dict[str, Any]:
        assert request == {"op": "agents_budget", "tenantId": "alpha"}, request
        if not self.budget_is_readable:
            raise GraphQLRequestError("the agent-policy function gave no answer")

        class Policy:
            read = staticmethod(self.jobs._read_policy)

        return {"ok": True, "result": read_budget(Policy, "alpha", [])}

    def list_by_index(self, index: str, key: str, **_options: Any) -> list[dict[str, Any]]:
        assert index == "procedureRunsByStatus"
        return [run for run in self.recorded_runs if run["runStatus"] == key]

    def run(self, principal: Any, *, through: str | None = None, **arguments: Any) -> dict[str, Any]:
        staff = StaffReads(self)
        staff.site_admin = "admin" in self.groups
        staff.available_commands = frozenset({START_WORDS})
        if through:
            staff.through = through
        return run_command(principal, START_WORDS, arguments, staff=staff)
