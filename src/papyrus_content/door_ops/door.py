"""The frame both server doors run an operation in.

A door does with the site's own narrow role what used to need a person's AWS login, so it trusts nothing the caller says about itself. In order: the caller is a
signed-in person's token and never an IAM role; the operation exists on this door and the token's role is enough for it; the operation is available on this stack and its
input holds only the fields it declares; the newsroom is not on hold; a create-only audit record is written, which is also what makes one request id run once. Only then
does the operation run, and its outcome is recorded.

A call refused before the audit record begins is in the function's structured log only, because a held bucket takes no record. The record and the log never hold a value
of the input.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from ..newsroom_hold import hold_message, is_hold_refusal
from ..staff_groups import claim_groups
from ..tenant_context import TenantContext

STAFF_DOOR = "staff"
ADMIN_DOOR = "admin"
DOORS = (STAFF_DOOR, ADMIN_DOOR)
EDITOR = "editor"
ADMIN = "admin"
ROLE_RANK = {EDITOR: 1, ADMIN: 2}
READ = "read"
WRITE = "write"
PERSON = "person"
AGENT = "agent"
UNDECLARED = "undeclared"

AUDIT_PREFIX = "audit/operations"
AUDIT_BUCKET_ENVIRONMENT_VARIABLE = "PAPYRUS_DOOR_AUDIT_BUCKET"
AUDIT_SITE_ENVIRONMENT_VARIABLE = "PAPYRUS_DOOR_SITE_ID"
ITEM_TABLE_ENVIRONMENT_VARIABLE = "PAPYRUS_ITEM_TABLE_ARN"
SITE_API_ENVIRONMENT_VARIABLE = "PAPYRUS_GRAPHQL_ENDPOINT"

REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{7,99}")
INSTRUCTION_TEXT_LIMIT = 2000
OBJECT_EXISTS_CODES = ("PreconditionFailed", "ConditionalRequestConflict", "412", "409")


class DoorDeclarationError(ValueError):
    """An operation declares something the door cannot accept."""


class DoorRefusal(ValueError):
    """A call the door or an operation will not do. ``message`` reaches the caller, so it names no input value. ``run_id`` is the run the refusal is about, when there is one."""

    def __init__(self, code: str, message: str, run_id: str | None = None):
        super().__init__(message)
        self.code, self.message, self.run_id = code, message, run_id


class RequestAlreadyRecorded(Exception):
    """The audit record for this request id exists, so the request ran or is running."""


class DoorNotConfigured(Exception):
    """The site's backend gave this function nothing to work with: a shared stack, or a first deploy without the tables."""


@dataclass(frozen=True)
class TextField:
    """One field of an operation's input. Text only: a door takes ids and short notes, never a file or a nested document. A ``pattern`` is what the whole text must match."""

    required: bool = False
    max_length: int = 200
    pattern: str | None = None


@dataclass(frozen=True)
class DeclaredGrant:
    """One right an operation needs beyond the frame's own: an IAM action and a resource named as the grants files name it."""

    action: str
    resource: str


@dataclass(frozen=True)
class DoorCaller:
    subject: str
    label: str
    role: str
    actor_kind: str
    on_instruction_of: str | None
    quote: str | None


@dataclass(frozen=True)
class DoorCall:
    """What an operation's handler is given: checked input, who asks, the tenant from the token, and the site's API under the function's own role."""

    input: Mapping[str, str]
    caller: DoorCaller
    context: TenantContext
    site_client: Callable[[], Any]
    now: str
    request_id: str = ""


@dataclass(frozen=True)
class DoorOperation:
    """Every default is the strict one: admin only, a write, dedicated stacks only."""

    name: str
    door: str
    summary: str
    handler: Callable[[DoorCall], dict[str, Any]]
    input_rule: Mapping[str, TextField] = field(default_factory=dict)
    least_role: str = ADMIN
    effect: str = WRITE
    tenant_safe: bool = False
    person_only: bool = False
    secret: bool = False
    grants: tuple[DeclaredGrant, ...] = ()

    def __post_init__(self) -> None:
        if self.door not in DOORS:
            raise DoorDeclarationError(f"{self.name}: a door is one of {', '.join(DOORS)}, not {self.door!r}.")
        if self.least_role not in ROLE_RANK:
            raise DoorDeclarationError(f"{self.name}: the least role is one of {', '.join(ROLE_RANK)}, not {self.least_role!r}.")
        if self.door == ADMIN_DOOR and self.least_role != ADMIN:
            raise DoorDeclarationError(f"{self.name}: the admin door serves admins only.")
        if self.effect not in (READ, WRITE):
            raise DoorDeclarationError(f"{self.name}: the effect is {READ} or {WRITE}, not {self.effect!r}.")
        if any("*" in grant.action or "*" in grant.resource for grant in self.grants):
            raise DoorDeclarationError(f"{self.name}: a declared grant names one action on one resource, never a wildcard.")


@dataclass(frozen=True)
class DoorServices:
    """What the frame reaches outside itself. ``read_hold`` answers ``{"held", "since"}`` or raises; ``record_once`` creates an object or raises ``RequestAlreadyRecorded``."""

    read_hold: Callable[[], Mapping[str, Any]]
    record_once: Callable[[str, dict[str, Any]], None]
    site_client: Callable[[], Any]
    audit_site: str
    now: Callable[[], str]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def log_to_function_output(entry: dict[str, Any]) -> None:
    print(json.dumps(entry, sort_keys=True), flush=True)


def refused(code: str, message: str, run_id: str | None = None) -> dict[str, Any]:
    return {"ok": False, "error": code, "message": message, **({"runId": run_id} if run_id else {})}


def unavailable_reason(operation: DoorOperation, context: TenantContext) -> str | None:
    if context.mode == "shared" and not operation.tenant_safe:
        return "This operation is not available on a shared stack."
    return None


def role_of_token(identity: Mapping[str, Any], context: TenantContext) -> str | None:
    """The caller's strongest staff role. On a shared stack one person can be an admin of one tenant and an editor of another, so there the role is the tenant claim's and
    the token's groups are not read."""
    if context.mode == "shared":
        held = set(context.roles)
    else:
        held = {group.lower() for group in claim_groups(identity["claims"].get("cognito:groups"))}
    return next((role for role in (ADMIN, EDITOR) if role in held), None)


def short_text(arguments: Mapping[str, Any], name: str) -> str | None:
    value = arguments.get(name)
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) > INSTRUCTION_TEXT_LIMIT:
        raise DoorRefusal("invalid_input", f"{name} is a text of at most {INSTRUCTION_TEXT_LIMIT} characters.")
    return value.strip() or None


def caller_of(event: Mapping[str, Any], context: TenantContext) -> DoorCaller:
    identity = event.get("identity") or {}
    claims = identity.get("claims")
    if context.operator or not isinstance(claims, Mapping) or not claims.get("sub"):
        raise DoorRefusal("not_authorized", "Only a signed-in person's token opens this door; an AWS role does not.")
    role = role_of_token(identity, context)
    if role is None:
        raise DoorRefusal("not_authorized", "Only a site's editors and admins may use this door.")
    arguments = event.get("arguments") or {}
    actor_kind = arguments.get("actorKind") or UNDECLARED
    if actor_kind not in (PERSON, AGENT, UNDECLARED):
        raise DoorRefusal("invalid_input", f"actorKind is {PERSON} or {AGENT}.")
    label = claims.get("email") or claims.get("cognito:username") or identity.get("username") or claims["sub"]
    return DoorCaller(str(claims["sub"]), str(label)[:200], role, actor_kind, short_text(arguments, "onInstructionOf"), short_text(arguments, "quote"))


def person_and_agent(caller: DoorCaller, agent_name: str | None) -> tuple[str, dict[str, str]]:
    """Who asked, in one line and in full. The person is the token's; the agent's name is what the caller declares."""
    agent = agent_name if caller.actor_kind == AGENT else None
    label = f"agent: {agent or 'not named'}, for {caller.label}" if caller.actor_kind == AGENT else f"{caller.actor_kind}: {caller.label}"
    provenance = {"actorKind": caller.actor_kind, "person": caller.label, "personSub": caller.subject, "agent": agent, "onInstructionOf": caller.on_instruction_of, "quote": caller.quote}
    return label, {name: value for name, value in provenance.items() if value}


def require_role(operation: DoorOperation, caller: DoorCaller) -> None:
    if ROLE_RANK[caller.role] < ROLE_RANK[operation.least_role]:
        raise DoorRefusal("not_authorized", f"{operation.name} is for the site's {operation.least_role} group. Ask an {operation.least_role} to run it.")


def require_answerable_actor(operation: DoorOperation, caller: DoorCaller) -> None:
    """A caller that does not say it is a person is held to an agent's rules."""
    if caller.actor_kind == PERSON:
        return
    if operation.person_only:
        raise DoorRefusal("person_required", f"{operation.name} can be run only by a person, not by an agent.")
    if operation.effect == WRITE and operation.least_role == ADMIN and not (caller.on_instruction_of and caller.quote):
        raise DoorRefusal("invalid_input", f"{operation.name} is an admin write, so an agent says whose instruction it followed and quotes it: give onInstructionOf and quote.")


def checked_fields(taker: str, input_rule: Mapping[str, TextField], raw: Any) -> dict[str, str]:
    """The input of ``taker`` (an operation or a job kind) with only the fields its rule names, or a refusal: an unknown field is never dropped."""
    try:
        given = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        raise DoorRefusal("invalid_input", "The input is not JSON.") from None
    if given is None:
        given = {}
    if not isinstance(given, Mapping):
        raise DoorRefusal("invalid_input", "The input is a JSON object.")
    if "tenantId" in given:
        raise DoorRefusal("invalid_input", "The tenant comes from the caller's token; an input that names one is refused.")
    if any(name not in input_rule for name in given):
        known = ", ".join(input_rule) or "no field"
        raise DoorRefusal("invalid_input", f"The input holds a field {taker} does not take. It takes: {known}.")
    checked: dict[str, str] = {}
    for name, rule in input_rule.items():
        value = given.get(name)
        if value is None or value == "":
            if rule.required:
                raise DoorRefusal("invalid_input", f"{taker} needs {name}.")
            continue
        if not isinstance(value, str) or not value.strip() or len(value) > rule.max_length:
            raise DoorRefusal("invalid_input", f"{name} is a text of at most {rule.max_length} characters.")
        checked[name] = value.strip()
        if rule.pattern is not None and not re.fullmatch(rule.pattern, checked[name]):
            raise DoorRefusal("invalid_input", f"{name} is not in the form {taker} takes.")
    return checked


def require_newsroom_open(services: DoorServices) -> None:
    try:
        answer = services.read_hold()
        held, since = answer["held"], answer.get("since")
    except Exception:   # noqa: BLE001 - a hold that cannot be read is treated as on
        raise DoorRefusal("hold_unknown", "Whether this newsroom is on hold could not be read, so nothing was done. Try again.") from None
    if held:
        raise DoorRefusal("newsroom_on_hold", f"{hold_message(datetime.fromisoformat(since) if since else None)} A hold covers the whole backend, every newsroom on it included.")


def input_digest(checked: Mapping[str, str]) -> str:
    return hashlib.sha256(json.dumps(checked, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def audit_record(operation: DoorOperation, call: DoorCall, request_id: str) -> dict[str, Any]:
    record: dict[str, Any] = {
        "operation": operation.name,
        "door": operation.door,
        "effect": operation.effect,
        "tenantId": call.context.tenant_id,
        "requestId": request_id,
        "callerSub": call.caller.subject,
        "callerLabel": call.caller.label,
        "role": call.caller.role,
        "actorKind": call.caller.actor_kind,
        "onInstructionOf": call.caller.on_instruction_of,
        "quote": call.caller.quote,
    }
    if not operation.secret:
        record["inputDigest"] = input_digest(call.input)
    return record


def log_entry(door: str, context: TenantContext, outcome: str, code: str | None, *, caller: DoorCaller | None, operation: DoorOperation | None, request_id: str | None) -> dict[str, Any]:
    return {
        "event": "papyrus.door",
        "door": door,
        "outcome": outcome,
        "code": code,
        "operation": operation.name if operation else None,
        "requestId": request_id,
        "tenantId": context.tenant_id,
        "callerSub": caller.subject if caller else None,
        "role": caller.role if caller else None,
        "actorKind": caller.actor_kind if caller else None,
    }


class DoorRun:
    """One call through one door."""

    def __init__(self, door: str, event: Mapping[str, Any], context: TenantContext, operations: Mapping[str, DoorOperation], services: Callable[[], DoorServices],
                 log: Callable[[dict[str, Any]], None]):
        self.door, self.event, self.context, self.operations, self.build_services, self.write_log = door, event, context, operations, services, log
        self.caller: DoorCaller | None = None
        self.operation: DoorOperation | None = None
        self.request_id: str | None = None

    def log(self, outcome: str, code: str | None = None) -> None:
        self.write_log(log_entry(self.door, self.context, outcome, code, caller=self.caller, operation=self.operation, request_id=self.request_id))

    def answer(self) -> dict[str, Any]:
        try:
            call, services, audit_folder = self.admitted()
        except DoorRefusal as refusal:
            self.log("refused", refusal.code)
            return refused(refusal.code, refusal.message)
        return self.performed(call, services, audit_folder)

    def admitted(self) -> tuple[DoorCall, DoorServices, str]:
        self.caller = caller_of(self.event, self.context)
        arguments = self.event.get("arguments") or {}
        operation = self.operations.get(arguments.get("op")) if isinstance(arguments.get("op"), str) else None
        if operation is None or operation.door != self.door:
            raise DoorRefusal("unknown_operation", "This door has no such operation.")
        self.operation = operation
        require_role(operation, self.caller)
        reason = unavailable_reason(operation, self.context)
        if reason is not None:
            raise DoorRefusal("not_available", reason)
        require_answerable_actor(operation, self.caller)
        request_id = arguments.get("requestId")
        if not isinstance(request_id, str) or not REQUEST_ID_PATTERN.fullmatch(request_id):
            raise DoorRefusal("invalid_input", "requestId is 8 to 100 letters, digits, hyphens and underscores, new for each request.")
        self.request_id = request_id
        checked = checked_fields(operation.name, operation.input_rule, arguments.get("input"))
        try:
            services = self.build_services()
        except DoorNotConfigured:
            raise DoorRefusal("not_available", "This operation is not available on this site.") from None
        require_newsroom_open(services)
        call = DoorCall(checked, self.caller, self.context, services.site_client, services.now(), request_id)
        audit_folder = f"{AUDIT_PREFIX}/{self.context.tenant_id or services.audit_site}/{self.door}/{request_id}"
        self.begin_record(services, audit_folder, call)
        return call, services, audit_folder

    def begin_record(self, services: DoorServices, audit_folder: str, call: DoorCall) -> None:
        try:
            services.record_once(f"{audit_folder}/started.json", {**audit_record(self.operation, call, self.request_id), "outcome": "started", "at": call.now})
        except RequestAlreadyRecorded:
            raise DoorRefusal("already_received", "This request was already received, so nothing was done now. It may have finished, failed or still be running: "
                                                  "check the record it changes before you send it again under a new requestId.") from None
        except Exception as error:   # noqa: BLE001 - with no audit record the operation does not run
            if is_hold_refusal(str(error)):
                raise DoorRefusal("newsroom_on_hold", hold_message()) from None
            raise DoorRefusal("audit_unavailable", "The audit record could not be written, so nothing was done. Try again.") from None

    def performed(self, call: DoorCall, services: DoorServices, audit_folder: str) -> dict[str, Any]:
        outcome, code = "done", None
        try:
            answer = {"ok": True, "result": self.operation.handler(call)}
        except DoorRefusal as refusal:
            outcome, code = "refused", refusal.code
            answer = refused(refusal.code, refusal.message, refusal.run_id)
        except Exception as error:   # noqa: BLE001 - an error's own text can repeat an input value, so only its type and its place in the code are kept
            outcome, code = "failed", type(error).__name__
            self.write_log({"event": "papyrus.door.failure", "errorType": code, "frames": [f"{os.path.basename(frame.filename)}:{frame.lineno} {frame.name}"
                                                                                         for frame in traceback.extract_tb(error.__traceback__)]})
            answer = refused("failed", f"{self.operation.name} did not finish. Check the record it changes before you send it again under a new requestId.")
        try:
            services.record_once(f"{audit_folder}/outcome.json",
                                 {**audit_record(self.operation, call, self.request_id), "outcome": outcome, "code": code, "at": services.now()})
        except Exception:   # noqa: BLE001 - a finished operation is never reported as failed because its outcome was not recorded
            self.log("outcome_not_recorded", code)
        self.log(outcome, code)
        return answer


def run_door(door: str, event: Mapping[str, Any], context: TenantContext, *, operations: Mapping[str, DoorOperation] | None = None,
             services: Callable[[], DoorServices] | None = None, log: Callable[[dict[str, Any]], None] = log_to_function_output) -> dict[str, Any]:
    if operations is None:
        from . import discovered_operations

        operations = discovered_operations()
    return DoorRun(door, event, context, operations, services or (lambda: site_services(context)), log).answer()


# --- the AWS side ---------------------------------------------------------------------------------------------------------------------------------


def create_only_recorder(s3: Any, bucket: str) -> Callable[[str, dict[str, Any]], None]:
    from ..newsroom_hold_aws import error_code

    def record_once(key: str, record: dict[str, Any]) -> None:
        try:
            s3.put_object(Bucket=bucket, Key=key, Body=json.dumps(record, sort_keys=True).encode("utf-8"), ContentType="application/json", IfNoneMatch="*")
        except Exception as error:
            if error_code(error) in OBJECT_EXISTS_CODES:
                raise RequestAlreadyRecorded(key) from None
            raise

    return record_once


def site_services(context: TenantContext) -> DoorServices:
    """The function's own services, from the environment ``amplify/staff-operations/wire.ts`` sets and never from the call."""
    import boto3

    from ..graphql_authoring import PapyrusGraphQLAuthoringClient
    from ..newsroom_hold_aws import read_hold_answer

    bucket, item_table, site = (os.environ.get(name, "") for name in (AUDIT_BUCKET_ENVIRONMENT_VARIABLE, ITEM_TABLE_ENVIRONMENT_VARIABLE, AUDIT_SITE_ENVIRONMENT_VARIABLE))
    if not (bucket and item_table and site):
        raise DoorNotConfigured()

    def site_client() -> Any:
        endpoint = os.environ.get(SITE_API_ENVIRONMENT_VARIABLE)
        if not endpoint:
            raise DoorRefusal("not_available", "This door does not reach the site's records.")
        return PapyrusGraphQLAuthoringClient(endpoint=endpoint, tenant_id=context.tenant_id, site_tenant=False)

    return DoorServices(lambda: read_hold_answer(item_table), create_only_recorder(boto3.client("s3"), bucket), site_client, site, utc_now)
