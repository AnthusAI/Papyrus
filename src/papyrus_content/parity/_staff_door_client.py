"""The caller's side of the staff door: one ``staffOperation`` call on the caller's own sign-in, and its answer or refusal.

The door takes the person, the role and the tenant from the token, so a call sends none of them. What it sends about the caller is only what a token cannot say: whether an agent
is acting for the person, and whose words it followed.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any, Mapping

STAFF_OPERATION_MUTATION = """
mutation RunStaffOperation($op: String!, $input: AWSJSON, $requestId: String!, $onInstructionOf: String, $quote: String, $actorKind: String) {
  staffOperation(op: $op, input: $input, requestId: $requestId, onInstructionOf: $onInstructionOf, quote: $quote, actorKind: $actorKind)
}
"""
FORBIDDEN_CODES = ("not_authorized", "person_required", "newsroom_on_hold")
SIGNS_OF_A_BACKEND_WITHOUT_THE_DOOR = ("FieldUndefined", "Cannot query field", "Unknown field")


@dataclass(frozen=True)
class DoorActor:
    """Who is at the keyboard behind the token: the person, or an agent acting for them."""

    kind: str
    on_instruction_of: str | None = None
    quote: str | None = None


def actor_of_call(principal: Any, arguments: Mapping[str, Any]) -> DoorActor:
    return DoorActor("agent" if getattr(principal, "is_agent", False) else "person", arguments.get("onInstructionOf"), arguments.get("quote"))


def _refusal(code: str, message: str) -> Exception:
    from ..command_runner import InvalidArgument, NotFound, ToolError, ToolForbidden

    if code in FORBIDDEN_CODES:
        return ToolForbidden(message)
    if code == "not_found":
        return NotFound(message)
    if code == "invalid_input":
        return InvalidArgument(message)
    error = ToolError(message)
    error.code = "unavailable"
    return error


def run_staff_operation(client: Any, operation: str, input_fields: Mapping[str, str | None], actor: DoorActor) -> dict[str, Any]:
    """Run one operation once, under a request id of its own, and return its result. A refusal is raised with the door's own message."""
    from ..operator_errors import GraphQLRequestError

    variables = {"op": operation, "input": json.dumps({name: value for name, value in input_fields.items() if value is not None}), "requestId": str(uuid.uuid4()),
                 "actorKind": actor.kind, "onInstructionOf": actor.on_instruction_of, "quote": actor.quote}
    try:
        answer = client.graphql(STAFF_OPERATION_MUTATION, {name: value for name, value in variables.items() if value is not None}).get("staffOperation")
    except GraphQLRequestError as error:
        if "staffOperation" in str(error) and any(sign in str(error) for sign in SIGNS_OF_A_BACKEND_WITHOUT_THE_DOOR):
            raise _refusal("not_available", "This site's backend does not have the staff door yet. Deploy the current backend, then run the command again.") from None
        raise
    if isinstance(answer, str):
        answer = json.loads(answer)
    if not isinstance(answer, dict) or "ok" not in answer:
        raise _refusal("failed", f"The staff door gave no answer for {operation}. Check the record it changes before you run it again.")
    if not answer["ok"]:
        raise _refusal(str(answer.get("error")), str(answer.get("message") or f"The staff door refused {operation}."))
    return answer.get("result") or {}
