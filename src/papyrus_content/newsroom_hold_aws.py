"""The AWS side of the newsroom write hold: find the tables and buckets of one deployed backend, read their policies, put the hold on, lift it, and report it.

Targets are found at run time from the deployed CloudFormation stacks (the backend's root stack and every stack nested in it), never from a list of names, so a
backend deployed by any release is held the same way. The projection lock table is shared by every site and is created outside the backend's stacks, so it is
never a target; a held site bucket stops the projection from writing anyway.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from .newsroom_hold import (
    bucket_hold_statement,
    hold_since,
    hold_statement_id,
    is_held,
    parse_policy_document,
    table_hold_statement,
    with_hold_statement,
    without_hold_statements,
)

TABLE_RESOURCE_TYPE = "AWS::DynamoDB::Table"
MODEL_TABLE_RESOURCE_TYPE = "Custom::AmplifyDynamoDBTable"
MODEL_TABLE_NAME_PATTERN = re.compile(r"-[a-z0-9]+-NONE$")
#: The construct ids Papyrus gives its content tables and buckets in amplify/ (a test reads them from the TypeScript, so a rename fails it).
PAPYRUS_CONTENT_TABLE_CONSTRUCT_IDS = ("StoryActivity", "ReferenceWordTable")
NEWSROOM_BUCKET_CONSTRUCT_IDS = ("SiteBucket", "papyrusMediaBucket")
BUCKET_RESOURCE_TYPE = "AWS::S3::Bucket"
NESTED_STACK_RESOURCE_TYPE = "AWS::CloudFormation::Stack"
FUNCTION_RESOURCE_TYPE = "AWS::Lambda::Function"
SCHEDULE_PREFIX_ENVIRONMENT_VARIABLE = "PAPYRUS_SCHEDULE_NAME_PREFIX"
STACK_PREFIX = "stack:"
NO_POLICY_REVISION = "NO_POLICY"
DELETED_RESOURCE_STATUSES = ("DELETE_COMPLETE",)
MISSING_POLICY_CODES = ("PolicyNotFoundException", "NoSuchBucketPolicy")


class HoldError(ValueError):
    """A refusal to change a hold, with the one thing to do."""


@dataclass(frozen=True)
class HoldTarget:
    kind: str
    name: str
    arn: str


@dataclass
class TargetState:
    target: HoldTarget
    policy: dict[str, Any] | None
    revision: str | None

    @property
    def held(self) -> bool:
        return is_held(self.policy)

    @property
    def since(self) -> datetime | None:
        return hold_since(self.policy)


@dataclass
class HoldReport:
    state: str
    since: datetime | None
    targets: list[TargetState] = field(default_factory=list)

    @property
    def held_names(self) -> list[str]:
        return [entry.target.name for entry in self.targets if entry.held]

    @property
    def open_names(self) -> list[str]:
        return [entry.target.name for entry in self.targets if not entry.held]

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "since": self.since.isoformat() if self.since else None,
            "targets": [{"kind": entry.target.kind, "name": entry.target.name, "held": entry.held} for entry in self.targets],
        }


def error_code(error: Exception) -> str:
    response = getattr(error, "response", None)
    return str(response.get("Error", {}).get("Code", "")) if isinstance(response, dict) else ""


def stack_name_from_spec(spec: str) -> str:
    if not spec.startswith(STACK_PREFIX) or not spec[len(STACK_PREFIX):]:
        raise HoldError("--outputs must be stack:<the backend's root stack name>; the hold finds its tables and buckets in the deployed stacks.")
    return spec[len(STACK_PREFIX):]


def stack_resources(cloudformation: Any, stack_name: str) -> list[dict[str, Any]]:
    resources: list[dict[str, Any]] = []
    token: str | None = None
    while True:
        page = cloudformation.list_stack_resources(StackName=stack_name, **({"NextToken": token} if token else {}))
        resources.extend(entry for entry in page.get("StackResourceSummaries", []) if entry.get("ResourceStatus") not in DELETED_RESOURCE_STATUSES)
        token = page.get("NextToken")
        if not token:
            return resources


def walk_stack_tree(cloudformation: Any, root_stack: str) -> list[dict[str, Any]]:
    """Every resource of the stack and of every stack nested in it, at any depth."""
    found: list[dict[str, Any]] = []
    pending = [root_stack]
    visited: set[str] = set()
    while pending:
        stack = pending.pop()
        if stack in visited:
            continue
        visited.add(stack)
        for resource in stack_resources(cloudformation, stack):
            if resource.get("ResourceType") == NESTED_STACK_RESOURCE_TYPE and resource.get("PhysicalResourceId"):
                pending.append(resource["PhysicalResourceId"])
            else:
                found.append(resource)
    return found


def logical_id_matches(logical_id: str, construct_ids: tuple[str, ...]) -> bool:
    """CDK appends eight hex digits to a construct's id to make the logical id, so ``StoryActivity`` is ``StoryActivity9FE0C14C``."""
    return any(re.fullmatch(re.escape(construct) + r"[0-9A-F]{8}", logical_id) for construct in construct_ids)


def is_newsroom_table(resource: dict[str, Any]) -> bool:
    kind = resource.get("ResourceType")
    if kind == MODEL_TABLE_RESOURCE_TYPE:
        return True
    if kind != TABLE_RESOURCE_TYPE:
        return False
    return logical_id_matches(str(resource.get("LogicalResourceId") or ""), PAPYRUS_CONTENT_TABLE_CONSTRUCT_IDS) or bool(MODEL_TABLE_NAME_PATTERN.search(str(resource.get("PhysicalResourceId") or "")))


def is_newsroom_bucket(resource: dict[str, Any]) -> bool:
    return resource.get("ResourceType") == BUCKET_RESOURCE_TYPE and logical_id_matches(str(resource.get("LogicalResourceId") or ""), NEWSROOM_BUCKET_CONSTRUCT_IDS)


def discover_targets(resources: list[dict[str, Any]], region: str, account: str) -> list[HoldTarget]:
    """The newsroom's content, chosen by name: the data model's tables, the Papyrus content tables, the media bucket and the site bucket. Sign-in and session tables
    (CLI login, MCP grants, rate limits) and the codegen, introspection and deployment buckets are never held, so signing in keeps working."""
    targets: list[HoldTarget] = []
    for resource in resources:
        name = resource.get("PhysicalResourceId")
        if not name:
            continue
        if is_newsroom_table(resource):
            targets.append(HoldTarget("table", name, f"arn:aws:dynamodb:{region}:{account}:table/{name}"))
        elif is_newsroom_bucket(resource):
            targets.append(HoldTarget("bucket", name, f"arn:aws:s3:::{name}"))
    if not targets:
        raise HoldError("The stack tree holds none of the newsroom's tables or buckets. Is --outputs the backend's root stack, in this account and region?")
    return sorted(targets, key=lambda target: (target.kind, target.name))


def read_policy(clients: "HoldClients", target: HoldTarget) -> TargetState:
    try:
        if target.kind == "table":
            answer = clients.dynamodb.get_resource_policy(ResourceArn=target.arn)
            return TargetState(target, parse_policy_document(answer["Policy"]), answer.get("RevisionId"))
        answer = clients.s3.get_bucket_policy(Bucket=target.name)
        return TargetState(target, parse_policy_document(answer["Policy"]), None)
    except Exception as error:
        if error_code(error) in MISSING_POLICY_CODES:
            return TargetState(target, None, None)
        raise


def write_policy(clients: "HoldClients", state: TargetState, policy: dict[str, Any] | None) -> None:
    target = state.target
    if target.kind == "table":
        if policy is None:
            clients.dynamodb.delete_resource_policy(ResourceArn=target.arn, **({"ExpectedRevisionId": state.revision} if state.revision else {}))
        else:
            clients.dynamodb.put_resource_policy(ResourceArn=target.arn, Policy=json.dumps(policy), ExpectedRevisionId=state.revision or NO_POLICY_REVISION)
    elif policy is None:
        clients.s3.delete_bucket_policy(Bucket=target.name)
    else:
        clients.s3.put_bucket_policy(Bucket=target.name, Policy=json.dumps(policy))


@dataclass
class HoldClients:
    session: Any

    def __post_init__(self) -> None:
        self.cloudformation = self.session.client("cloudformation")
        self.dynamodb = self.session.client("dynamodb")
        self.s3 = self.session.client("s3")
        self.lambda_ = self.session.client("lambda")
        self.scheduler = self.session.client("scheduler")


def pending_scheduled_publishes(clients: HoldClients, resources: list[dict[str, Any]]) -> list[str]:
    """The names of the one-off schedules that publish Stories for this site. The prefix is read from the function that creates them; a backend whose release has no scheduled publishing has no such function."""
    prefix = ""
    for resource in resources:
        if resource.get("ResourceType") != FUNCTION_RESOURCE_TYPE or not resource.get("PhysicalResourceId"):
            continue
        configuration = clients.lambda_.get_function_configuration(FunctionName=resource["PhysicalResourceId"])
        prefix = str((configuration.get("Environment") or {}).get("Variables", {}).get(SCHEDULE_PREFIX_ENVIRONMENT_VARIABLE) or "")
        if prefix:
            break
    if not prefix:
        return []
    names: list[str] = []
    token: str | None = None
    while True:
        page = clients.scheduler.list_schedules(NamePrefix=prefix, **({"NextToken": token} if token else {}))
        names.extend(entry["Name"] for entry in page.get("Schedules", []))
        token = page.get("NextToken")
        if not token:
            return sorted(names)


@dataclass
class HoldSession:
    clients: HoldClients
    root_stack: str
    region: str
    account: str
    resources: list[dict[str, Any]]
    targets: list[HoldTarget]


def open_hold_session(session: Any, root_stack: str, region: str, account: str) -> HoldSession:
    clients = HoldClients(session)
    resources = walk_stack_tree(clients.cloudformation, root_stack)
    return HoldSession(clients, root_stack, region, account, resources, discover_targets(resources, region, account))


def read_states(hold: HoldSession) -> list[TargetState]:
    return [read_policy(hold.clients, target) for target in hold.targets]


def summarize(states: list[TargetState]) -> HoldReport:
    held = [entry for entry in states if entry.held]
    moments = [entry.since for entry in held if entry.since is not None]
    since = min(moments) if moments else None
    if not held:
        return HoldReport("open", None, states)
    return HoldReport("held" if len(held) == len(states) else "partial", since, states)


def hold_status(hold: HoldSession) -> HoldReport:
    return summarize(read_states(hold))


def hold_on(hold: HoldSession, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> HoldReport:
    pending = pending_scheduled_publishes(hold.clients, hold.resources)
    if pending:
        raise HoldError(
            f"A hold cannot start while {len(pending)} scheduled publish(es) exist, because one that fires during the hold would fail and be lost: "
            f"{', '.join(pending)}. Publish or reschedule them first. Nothing was changed."
        )
    states = read_states(hold)
    existing = summarize(states)
    moment = existing.since or now()
    statement_id = hold_statement_id(moment)
    written: list[TargetState] = []
    for state in states:
        if state.held:
            written.append(state)
            continue
        statement = (table_hold_statement if state.target.kind == "table" else bucket_hold_statement)(statement_id, state.target.arn)
        policy = with_hold_statement(state.policy, statement)
        write_policy(hold.clients, state, policy)
        written.append(TargetState(state.target, policy, None))
    return summarize(written)   # what was written, not a read-back: policy reads are eventually consistent and lag a write by seconds


def hold_off(hold: HoldSession) -> HoldReport:
    states = read_states(hold)
    written: list[TargetState] = []
    for state in states:
        if state.held:
            policy = without_hold_statements(state.policy)
            write_policy(hold.clients, state, policy)
            written.append(TargetState(state.target, policy, None))
        else:
            written.append(state)
    return summarize(written)   # what was written, not a read-back (see hold_on)


def read_hold_answer(item_table_arn: str, dynamodb: Any = None) -> dict[str, Any]:
    """What the console banner shows: ``{"held": bool, "since": ISO moment or None}``, read from the Item table's policy (the hold is the same statement on every table)."""
    if not item_table_arn:
        raise ValueError("PAPYRUS_ITEM_TABLE_ARN is not set, so the hold cannot be read.")
    if dynamodb is None:
        import boto3

        dynamodb = boto3.client("dynamodb")
    try:
        policy = parse_policy_document(dynamodb.get_resource_policy(ResourceArn=item_table_arn)["Policy"])
    except Exception as error:
        if error_code(error) in MISSING_POLICY_CODES:
            return {"held": False, "since": None}
        raise
    since = hold_since(policy)
    return {"held": is_held(policy), "since": since.isoformat() if since else None}
