"""In-memory services for the doors' tests and Gherkin steps: a hold, a create-only audit store and a site API holding Assignments, Messages, References and their attachments."""
from __future__ import annotations

import copy
import json
from types import SimpleNamespace
from typing import Any

from ..appsync_event import amplify_function_event, user_pool_identity
from .door import DoorServices, RequestAlreadyRecorded

NOW = "2026-12-25T12:00:00Z"
SITE = "example-site"
RUNNER_IDENTITY = {"accountId": "000000000000", "userArn": "arn:aws:sts::000000000000:assumed-role/papyrus-procedure-runner/run", "username": "AROAEXAMPLE:run"}
SHARED_STACK_CHECKS = ("papyrus_content.tenancy.is_shared_stack", "papyrus_content.tenant_context.is_shared_stack")


def set_shared_stack(monkeypatch: Any, shared: bool) -> None:
    for shared_stack_check in SHARED_STACK_CHECKS:
        monkeypatch.setattr(shared_stack_check, lambda: shared)


class DoorWorld:
    def __init__(self) -> None:
        self.hold: Any = {"held": False, "since": None}
        self.records: dict[str, dict[str, Any]] = {}
        self.assignments: dict[str, dict[str, Any]] = {}
        self.messages: dict[str, dict[str, Any]] = {}
        self.references: dict[str, dict[str, Any]] = {}
        self.attachments: dict[str, dict[str, Any]] = {}
        self.attachment_writes: list[tuple[str, dict[str, Any]]] = []
        self.created_messages: list[dict[str, Any]] = []
        self.updates: list[dict[str, Any]] = []
        self.logged: list[dict[str, Any]] = []
        self.record_failure: Exception | None = None
        self.concurrent_change = False

    def add_assignment(self, assignment_id: str, **fields: Any) -> None:
        self.assignments[assignment_id] = {"id": assignment_id, "assignmentTypeKey": "reporting.candidate", "queueKey": "reporting", "status": "open", **fields}

    def add_reporting_packet(self, message_id: str, **fields: Any) -> None:
        self.messages[message_id] = {"id": message_id, "messageKind": "reporting_context_packet", "messageDomain": "assignment_work", "status": "active",
                                     "summary": "An earlier packet", "authorLabel": "ada@example.test", "updatedAt": "2026-12-01T00:00:00Z", **fields}

    def add_submission(self, message_id: str, **fields: Any) -> None:
        self.messages[message_id] = {"id": message_id, "messageKind": "form_submission", "status": "active", "summary": "A question", "content": "Hello",
                                     "metadata": json.dumps({"formId": "contact"}), "updatedAt": "2026-12-01T00:00:00Z", **fields}

    def add_reference(self, reference_id: str, **fields: Any) -> None:
        self.references[reference_id] = {"id": reference_id, "lineageId": reference_id, "versionNumber": 1, "versionState": "current", "title": "A page",
                                         "sourceUri": f"https://{reference_id}.example.org/page", **fields}

    def read_hold(self) -> Any:
        if isinstance(self.hold, Exception):
            raise self.hold
        return self.hold

    def record_once(self, key: str, record: dict[str, Any]) -> None:
        if self.record_failure is not None:
            raise self.record_failure
        if key in self.records:
            raise RequestAlreadyRecorded(key)
        self.records[key] = copy.deepcopy(record)

    def get_record(self, model: str, record_id: str) -> dict[str, Any] | None:
        rows = {"Assignment": self.assignments, "Message": self.messages, "Reference": self.references, "ReferenceAttachment": self.attachments}[model]
        return copy.deepcopy(rows.get(record_id))

    def create_record_if_absent(self, model: str, payload: dict[str, Any]) -> bool:
        if model == "Message":
            if self.concurrent_change or payload["id"] in self.messages:
                return False
            self.messages[payload["id"]] = copy.deepcopy(payload)
            self.created_messages.append(copy.deepcopy(payload))
            return True
        assert model == "ReferenceAttachment"
        if self.concurrent_change or payload["id"] in self.attachments:
            return False
        self.attachments[payload["id"]] = copy.deepcopy(payload)
        self.attachment_writes.append(("create", copy.deepcopy(payload)))
        return True

    def update_record(self, model: str, payload: dict[str, Any]) -> None:
        assert model == "ReferenceAttachment"
        self.attachments[payload["id"]].update(copy.deepcopy(payload))
        self.attachment_writes.append(("update", copy.deepcopy(payload)))

    def update_record_if(self, model: str, payload: dict[str, Any], condition: dict[str, Any]) -> bool:
        assert model == "Message"
        stored = self.messages[payload["id"]]
        if self.concurrent_change:
            stored["updatedAt"] = "2026-12-24T00:00:00Z"
        if any(stored.get(name) != rule["eq"] for name, rule in condition.items()):
            return False
        self.updates.append(copy.deepcopy(payload))
        stored.update(payload)
        return True

    def services(self) -> DoorServices:
        return DoorServices(self.read_hold, self.record_once, lambda: self, SITE, lambda: NOW)


class MonitorRows:
    """The monitoring table as the staff door may use it: one conditional update, and no way to read."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict[str, Any]] = {}
        self.updates: list[dict[str, Any]] = []

    def add(self, source: str, status: str, *, publication: str = SITE, procedure: str = "ruling-analysis", monitor: str = "ttab") -> dict[str, Any]:
        row = {"pk": f"MONITOR#{monitor}", "sk": f"TRIGGER#{publication}#{procedure}#{source}", "publicationId": publication, "procedureKey": procedure, "sourceId": source,
               "status": status, "request": {"wakeKey": "kept"}}
        self.rows[(row["pk"], row["sk"])] = row
        return row

    def update_item(self, **arguments: Any) -> dict[str, Any]:
        from botocore.exceptions import ClientError

        self.updates.append(arguments)
        assert arguments["ConditionExpression"].startswith("attribute_exists(pk) AND #s IN (")
        values, names = arguments["ExpressionAttributeValues"], arguments["ExpressionAttributeNames"]
        row = self.rows.get((arguments["Key"]["pk"], arguments["Key"]["sk"]))
        waiting = {value for name, value in values.items() if name.startswith(":waiting")}
        if row is None or row["status"] not in waiting:
            stored = {"Item": {name: {"S": value} for name, value in row.items() if isinstance(value, str)}} if row else {}
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException", "Message": "The conditional request failed"}, **stored}, "UpdateItem")
        before = {"status": row["status"]}
        for assignment in arguments["UpdateExpression"].removeprefix("SET ").split(", "):
            name, _, value = assignment.partition(" = ")
            row[names.get(name, name)] = values[value]
        return {"Attributes": before}


class AccountWithAMonitoringTable:
    """boto3 as the skip uses it: the account's parameters and its monitoring table. It keeps every parameter asked for and every table opened."""

    def __init__(self, parameters: dict[str, str], *, rows: MonitorRows | None = None, refusal_code: str = "ParameterNotFound") -> None:
        self.parameters, self.refusal_code, self.rows = parameters, refusal_code, rows if rows is not None else MonitorRows()
        self.parameters_read: list[str] = []
        self.tables_opened: list[str] = []

    def client(self, service: str) -> SimpleNamespace:
        assert service == "ssm"
        return SimpleNamespace(get_parameter=self._get_parameter)

    def resource(self, service: str) -> SimpleNamespace:
        assert service == "dynamodb"
        return SimpleNamespace(Table=self._open_table)

    def _get_parameter(self, Name: str) -> dict[str, Any]:
        from botocore.exceptions import ClientError

        self.parameters_read.append(Name)
        if Name not in self.parameters:
            raise ClientError({"Error": {"Code": self.refusal_code, "Message": "refused"}}, "GetParameter")
        return {"Parameter": {"Value": self.parameters[Name]}}

    def _open_table(self, name: str) -> MonitorRows:
        self.tables_opened.append(name)
        return self.rows


def door_event(door: str, operation: str, input_fields: Any, *, identity: Any, request_id: str = "request-0001", **arguments: Any) -> dict[str, Any]:
    given = {"op": operation, "requestId": request_id, "input": input_fields if isinstance(input_fields, str) or input_fields is None else json.dumps(input_fields), **arguments}
    return amplify_function_event("Mutation", f"{door}Operation", given, identity)


def person(name: str, *groups: str, **claims: Any) -> dict[str, Any]:
    identity = user_pool_identity(name, list(groups), f"{name}@example.test")
    identity["claims"].update(claims)
    return identity
