"""A whole site for the tests and Gherkin steps of jobs: the real staff door, the real runner path and the real spend brake over in-memory records, queue and ledger, and kinds that
are registered in no production module."""
from __future__ import annotations

import copy
import json
import os
import tempfile
from contextlib import ExitStack
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Mapping
from unittest import mock

import boto3

from .. import graphql_authoring, job_kinds, model_usage, procedure_runner, run_bodies, site_runtime_record, spend_ledger
from ..agent_policy import PolicyGate, PolicyState
from ..cloud_procedures import UPDATE_PROCEDURE_RUN_MUTATION
from ..door_ops.door import EDITOR, STAFF_DOOR, TextField, run_door
from ..door_ops.door_fakes import NOW, SITE, DoorWorld, door_event, person
from ..policy_location import policy_owner_of
from ..site_runtime_record_fakes import records_of, site_record
from ..spend_brake_test import HaltableTable
from ..tenant_context import build_event_tenant_context
from . import KNOWLEDGE_PIPELINE, JobKind, catch_up, child, records, runner
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

ENDPOINT = "https://abc123.appsync-api.us-east-1.amazonaws.com/graphql"
QUEUE_ARN = f"arn:aws:sqs:us-east-1:123456789012:papyrus-{SITE}-agent-wakes.fifo"
KNOWLEDGE_RUN_ARN = f"arn:aws:states:us-east-1:123456789012:stateMachine:papyrus-{SITE}-knowledge-run"
QUEUE_URL = f"https://sqs.us-east-1.amazonaws.com/123456789012/papyrus-{SITE}-agent-wakes.fifo"
SITE_BUCKET = "example-site-bucket"
MODEL_KEY_PARAMETER = "/example/openai-key"
SETTINGS_OF_ANOTHER_SITE = ("PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_TENANT_ID", "PAPYRUS_SITE_ORIGIN", "SITE_URLS_JSON", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND")
WORK = "papyrus_content.job_kinds.fakes:do_the_example_work"
WORD = {"word": TextField(pattern=r"[A-Za-z0-9][A-Za-z0-9 -]{0,99}")}


def do_the_example_work(client: Any, given: Mapping[str, str], meter: Any) -> dict[str, Any]:
    raise AssertionError("A test says what the example work does.")


FREE = JobKind("free-example", 1, "Count something.", WORK, WORD, least_role=EDITOR, paid=False)
REPEATABLE = JobKind("repeatable-example", 1, "Count something again.", WORK, WORD, least_role=EDITOR, paid=False, safe_to_repeat=True)
PAID = JobKind("paid-example", 1, "Ask a model something.", WORK, WORD, least_role=EDITOR, estimate="model_call")
OTHER_PAID = JobKind("paid-example-two", 1, "Ask a model something else.", WORK, WORD, least_role=EDITOR, estimate="model_call")
ADMINS = JobKind("admin-example", 1, "Rebuild something.", WORK, WORD, paid=False)
PERSONS = JobKind("person-example", 1, "Decide something.", WORK, WORD, least_role=EDITOR, paid=False, person_only=True)
PIPELINE = JobKind("pipeline-example", 1, "Hand something over.", WORK, WORD, least_role=EDITOR, estimate="model_call", host=KNOWLEDGE_PIPELINE, longest_seconds=7200)
EXAMPLE_KINDS = {kind.key: kind for kind in (FREE, REPEATABLE, PAID, OTHER_PAID, ADMINS, PERSONS, PIPELINE)}

EDITOR_PERSON, ADMIN_PERSON, READER = person("edie", "editor"), person("ada", "admin"), person("rita", "reader")


real_command_of = job_kinds.command_of


def held(stored: Mapping[str, Any], condition: Mapping[str, Any]) -> bool:
    return all(stored.get(name) == rule["eq"] for name, rule in condition.items())


class JobWorld(DoorWorld):
    """The site's API with run records whose index can be behind, as the real one can."""

    endpoint = ENDPOINT

    def __init__(self) -> None:
        super().__init__()
        self.runs: dict[str, dict[str, Any]] = {}
        self.run_writes: list[tuple[str, dict[str, Any]]] = []
        self.missing_from_the_index: set[str] = set()
        self.bodies: dict[str, dict[str, Any]] = {}
        self.partitions_read: list[str] = []
        self.before_run_write: Callable[[], None] | None = None
        self.newsroom_hold: Any = {"held": False, "since": None}
        self.other: Any = None

    def interfere(self) -> None:
        act, self.before_run_write = self.before_run_write, None
        if act is not None:
            act()

    def get_record_with_fields(self, model: str, record_id: str, _fields: str) -> dict[str, Any] | None:
        assert model == records.RUN_MODEL
        return copy.deepcopy(self.runs.get(record_id))

    def get_record(self, model: str, record_id: str) -> dict[str, Any] | None:
        return self.get_record_with_fields(model, record_id, "") if model == records.RUN_MODEL else (self.other or super()).get_record(model, record_id)

    def list_tenant_rows(self, model: str, fields: str) -> list[dict[str, Any]]:
        return self.other.list_tenant_rows(model, fields)

    def list_by_index(self, index: str, key: str, **options: Any) -> list[dict[str, Any]]:
        return self.other.list_by_index(index, key, **options) if self.other else []

    def iterate_newest_first(self, index: str, key: str, *, page_size: int) -> Any:
        assert index == records.RUNS_OF_A_KIND_INDEX and page_size <= 20
        self.partitions_read.append(key)
        rows = [row for row in self.runs.values() if row.get("procedureId") == key and row["id"] not in self.missing_from_the_index]
        yield from (copy.deepcopy(row) for row in sorted(rows, key=lambda row: (row["requestedAt"], row["id"]), reverse=True))

    def create_record_if_absent(self, model: str, payload: dict[str, Any]) -> bool:
        if model != records.RUN_MODEL:
            return super().create_record_if_absent(model, payload)
        self.interfere()
        if payload["id"] in self.runs:
            return False
        self.runs[payload["id"]] = copy.deepcopy(payload)
        self.run_writes.append(("create", copy.deepcopy(payload)))
        return True

    def update_record_if(self, model: str, payload: dict[str, Any], condition: dict[str, Any]) -> bool:
        if model != records.RUN_MODEL:
            return super().update_record_if(model, payload, condition)
        self.interfere()
        if not held(self.runs[payload["id"]], condition):
            return False
        self.runs[payload["id"]].update(copy.deepcopy(payload))
        self.run_writes.append(("update", copy.deepcopy(payload)))
        return True

    def graphql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        if "newsroomHold" in query:
            if isinstance(self.newsroom_hold, Exception):
                raise self.newsroom_hold
            return {"newsroomHold": json.dumps(self.newsroom_hold)}
        assert query == UPDATE_PROCEDURE_RUN_MUTATION, query
        self.interfere()
        payload = variables["input"]
        self.runs[payload["id"]].update(copy.deepcopy(payload))
        self.run_writes.append(("update", copy.deepcopy(payload)))
        return {"updateProcedureRun": {"id": payload["id"]}}

    def update_run_body(self, _client: Any, run_id: str, fields: dict[str, Any], *, now: str) -> dict[str, Any]:
        self.bodies.setdefault(run_id, run_bodies.body_of({})).update(copy.deepcopy(fields))
        return {}


class ServiceRefusal(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeStepFunctions:
    """The account's state machines and their executions, by the rules of a standard workflow: a name is used once, and the same start while it runs answers as the first did."""

    def __init__(self, *state_machine_arns: str) -> None:
        self.state_machines = set(state_machine_arns)
        self.executions: dict[str, dict[str, Any]] = {}
        self.start_calls: list[dict[str, Any]] = []
        self.stop_calls: list[dict[str, Any]] = []
        self.failure: Exception | None = None
        self.stop_failure: Exception | None = None

    def start_execution(self, **call: Any) -> dict[str, Any]:
        self.start_calls.append(call)
        if self.failure is not None:
            raise self.failure
        if call["stateMachineArn"] not in self.state_machines:
            raise ServiceRefusal("StateMachineDoesNotExist")
        arn = f"{call['stateMachineArn'].replace(':stateMachine:', ':execution:')}:{call['name']}"
        earlier = self.executions.get(arn)
        if earlier and (earlier["status"] != "RUNNING" or earlier["input"] != call["input"]):
            raise ServiceRefusal("ExecutionAlreadyExists")
        self.executions.setdefault(arn, {"status": "RUNNING", "input": call["input"]})
        return {"executionArn": arn}

    def describe_execution(self, *, executionArn: str) -> dict[str, Any]:  # noqa: N803
        if self.failure is not None:
            raise self.failure
        if executionArn not in self.executions:
            raise ServiceRefusal("ExecutionDoesNotExist")
        return {"executionArn": executionArn, **self.executions[executionArn]}

    def stop_execution(self, **call: Any) -> dict[str, Any]:
        self.stop_calls.append(call)
        if self.stop_failure is not None:
            raise self.stop_failure
        execution = self.executions.get(call["executionArn"])
        if execution is None:
            raise ServiceRefusal("ExecutionDoesNotExist")
        if execution["status"] == "RUNNING":
            execution["status"] = "ABORTED"
        return {}

    def end_all(self, status: str) -> None:
        for execution in self.executions.values():
            execution["status"] = status


class FakeScheduler:
    """The one-shot timers that are set, by group and name."""

    exceptions = SimpleNamespace(ConflictException=KeyError, ResourceNotFoundException=LookupError)

    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []
        self.failure: Exception | None = None

    def create_schedule(self, **entry: Any) -> None:
        if self.failure is not None:
            raise self.failure
        if any((entry["GroupName"], entry["Name"]) == (other["GroupName"], other["Name"]) for other in self.entries):
            raise self.exceptions.ConflictException(entry["Name"])
        self.entries.append(entry)

    def update_schedule(self, **entry: Any) -> None:
        self.entries = [entry if other["Name"] == entry["Name"] else other for other in self.entries]


class JobSite:
    """One site. ``start``, ``read``, ``runs`` and ``cancel`` go through the door; ``deliver`` gives one of the queue's messages to the runner. ``work`` is what a kind does in place of its own command; None runs the
    command itself."""

    def __init__(self, *, budget_usd: str = "5", tenant: str | None = "alpha", kinds: Mapping[str, JobKind] | None = None):
        self.world, self.ledger, self.messages = JobWorld(), HaltableTable(), []
        self.kinds = dict(EXAMPLE_KINDS if kinds is None else kinds)
        self.tenant, self.requests = tenant, 0
        self.now = NOW
        self.document: dict[str, Any] = {"site": {"budget": {"amountUsd": float(budget_usd), "period": "month"}}, "agents": {}}
        self.policy_failure: Exception | None = None
        self.queue_failure: Exception | None = None
        self.worked: list[dict[str, str]] = []
        self.parameters_read: list[str] = []
        self.keys_given: list[str | None] = []
        self.work: Callable[[Any, Mapping[str, str], Any], Any] | None = lambda client, given, meter: {"summary": "Counted."}
        self.dies = False
        self.agent_wakes_sent: list[dict[str, Any]] = []
        self.record = site_record(SITE, appsyncEndpoint=ENDPOINT, siteBucket=SITE_BUCKET, tenantId=tenant, policyOwner=None if tenant else SITE, openaiKeyParameter=MODEL_KEY_PARAMETER)
        self.has_a_queue = True
        self.step_functions, self.scheduler = FakeStepFunctions(KNOWLEDGE_RUN_ARN), FakeScheduler()
        self.runner_time: datetime | None = None

    @property
    def owner(self) -> str:
        return self.tenant or SITE

    def committed_usd(self) -> Decimal:
        spent = spend_ledger.spent(self.ledger, tenant_id=self.owner, scope="ai", period="month", moment=procedure_runner.datetime.now(procedure_runner.timezone.utc))
        return spent.committed_usd

    def reserved_usd(self) -> Decimal:
        return spend_ledger.spent(self.ledger, tenant_id=self.owner, scope="ai", period="month", moment=procedure_runner.datetime.now(procedure_runner.timezone.utc)).reserved_usd

    def _command(self, kind: JobKind) -> Callable[..., Any]:
        def work(client: Any, given: Mapping[str, str], meter: Any) -> Any:
            self.worked.append(dict(given))
            return (self.work or real_command_of(kind))(client, given, meter)

        return work

    def _execute(self, kind: JobKind, job: dict[str, Any], _seconds: float, *, environment: dict[str, str], workroot: Path | None = None) -> dict[str, Any]:
        self.keys_given.append(environment.get("OPENAI_API_KEY"))
        with tempfile.TemporaryDirectory() as folder:
            log = str(Path(folder) / "usage.jsonl")
            with mock.patch.dict(os.environ, {model_usage.LOG_KEY: log}):
                outcome = child.perform(json.loads(json.dumps(job)), self.world, ledger_table=lambda: self.ledger)
                calls = model_usage.read_log(log)
        if self.dies:
            return {"success": False, "error": "the procedure process exited -9 without a result", "usage": calls, "usageReported": bool(calls)}
        return {**outcome, "seconds": 1, "usageReported": True}

    def _aws_client(self, service: str) -> Any:
        if service == "sqs":
            return SimpleNamespace(send_message=self._send_message)
        if service == "ssm":
            return SimpleNamespace(get_parameter=self._get_parameter)
        if service == "stepfunctions":
            return self.step_functions
        if service == "scheduler":
            return self.scheduler
        assert service == "s3", service
        return SimpleNamespace()

    def _runner_now(self) -> str:
        return (self.runner_time or datetime.now(timezone.utc)).isoformat().replace("+00:00", "Z")

    def _send_message(self, **message: Any) -> None:
        if self.queue_failure is not None:
            raise self.queue_failure
        self.messages.append(message)

    def _get_parameter(self, Name: str, WithDecryption: bool = False) -> dict[str, Any]:  # noqa: N803
        self.parameters_read.append(Name)
        return {"Parameter": {"Value": "a-model-key"}}

    def _read_policy(self, _owner: str) -> Any:
        if self.policy_failure is not None:
            raise self.policy_failure
        return PolicyState(1, self.document)

    def _policy_for(self, request: dict[str, Any], _client: Any, _s3: Any) -> Any:
        return PolicyGate(self.world, policy=SimpleNamespace(read=self._read_policy), tenant_id=policy_owner_of(request))

    def connected(self) -> ExitStack:
        settings = {name: value for name, value in os.environ.items() if name not in SETTINGS_OF_ANOTHER_SITE}
        settings |= {"PAPYRUS_DOOR_SITE_ID": SITE, "PAPYRUS_GRAPHQL_ENDPOINT": ENDPOINT, "PAPYRUS_DOOR_AUDIT_BUCKET": SITE_BUCKET, "TRIGGER_TABLE_NAME": "monitoring",
                     "PAPYRUS_SITE_ORIGIN": "https://news.example.test", "SITE_URLS_JSON": json.dumps({"items": "/stories"})}
        if self.tenant:
            settings["PAPYRUS_TENANT_ID"] = self.tenant
        if self.has_a_queue:
            settings["PAPYRUS_WAKE_QUEUE_URL"] = QUEUE_URL
        stack = ExitStack()
        for patch in (
            mock.patch.dict(os.environ, settings, clear=True),
            mock.patch.object(job_kinds, "discovered_kinds", lambda: self.kinds),
            mock.patch.object(job_kinds, "command_of", self._command),
            mock.patch.object(boto3, "client", self._aws_client),
            mock.patch.object(boto3, "resource", lambda service: SimpleNamespace(Table=lambda name: self.ledger)),
            mock.patch.object(graphql_authoring, "PapyrusGraphQLAuthoringClient", lambda *given, **named: self.world),
            mock.patch.object(site_runtime_record, "RECORDS", records_of(self.record) if self.record else records_of()),
            mock.patch.object(run_bodies, "update_run_body", self.world.update_run_body),
            mock.patch.object(procedure_runner, "policy_for", self._policy_for),
            mock.patch.object(catch_up, "policy_of_site", lambda client, site: self._policy_for(dict(site), client, None)),
            mock.patch.object(catch_up, "queue_sender", lambda: self.agent_wakes_sent.append),
            mock.patch.object(runner, "execute_in_child", self._execute),
            mock.patch.object(runner, "FIND_PAUSE_SECONDS", 0),
            mock.patch.object(procedure_runner, "utc_now", self._runner_now),
        ):
            stack.enter_context(patch)
        return stack

    def ask(self, operation: str, fields: Any, identity: dict[str, Any] = EDITOR_PERSON, *, request_id: str | None = None, **arguments: Any) -> dict[str, Any]:
        self.requests += 1
        event = door_event(STAFF_DOOR, operation, fields, identity=identity, request_id=request_id or f"request-{self.requests:04}", **{"actorKind": "person", **arguments})
        services = self.world.services()
        services = SimpleNamespace(read_hold=services.read_hold, record_once=services.record_once, site_client=services.site_client, audit_site=services.audit_site, now=lambda: self.now)
        with self.connected():
            return run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=lambda: services, log=self.world.logged.append)

    def start(self, kind: str, given: Any = None, identity: dict[str, Any] = EDITOR_PERSON, *, agent: str | None = None, **arguments: Any) -> dict[str, Any]:
        fields = {"kind": kind, **({} if given is None else {"input": given if isinstance(given, str) else json.dumps(given)}), **({"agent": agent} if agent else {})}
        return self.ask("job.start", fields, identity, **arguments)

    def read(self, run_id: str, identity: dict[str, Any] = EDITOR_PERSON) -> dict[str, Any]:
        return self.ask("job.get", {"runId": run_id}, identity)

    def cancel(self, run_id: str, identity: dict[str, Any] = EDITOR_PERSON, **arguments: Any) -> dict[str, Any]:
        return self.ask("job.cancel", {"runId": run_id, "reason": "Not needed"}, identity, **arguments)

    def wake(self, position: int = -1) -> dict[str, Any]:
        return json.loads(self.messages[position]["MessageBody"])

    def deliver(self, position: int = -1, *, receive_count: int = 1, change: Callable[[dict[str, Any]], None] | None = None, queue_arn: str = QUEUE_ARN) -> dict[str, Any]:
        body = self.wake(position)
        if change is not None:
            change(body)
        return self.give_the_runner(body, receive_count, queue_arn)

    def fire_timer(self, position: int = -1, *, receive_count: int = 1, change: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        """The scheduler puts the timer's message on the queue it names, at the moment the timer is due, and the runner is given it."""
        entry = self.scheduler.entries[position]
        self.runner_time = datetime.fromisoformat(f"{entry['ScheduleExpression'][3:-1]}+00:00")
        body = json.loads(entry["Target"]["Input"])
        if change is not None:
            change(body)
        return self.give_the_runner(body, receive_count, entry["Target"]["Arn"])

    def give_the_runner(self, body: dict[str, Any], receive_count: int, queue_arn: str) -> dict[str, Any]:
        event = {"Records": [{"eventSource": "aws:sqs", "messageId": "m-1", "body": json.dumps(body), "eventSourceARN": queue_arn, "attributes": {"ApproximateReceiveCount": str(receive_count)}}]}
        with self.connected():
            return procedure_runner.run_wake(event, None)

    def run_of(self, answer: Mapping[str, Any]) -> dict[str, Any]:
        return self.world.runs[answer["result"]["runId"]]


def use_the_model(cost_usd: float) -> None:
    """One model call of a known price, reported as every real one is."""
    model_usage.record_charge("model_call", agent="example", provider="example", cost_usd=cost_usd)
