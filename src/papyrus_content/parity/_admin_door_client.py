"""The caller's side of the admin door: one ``adminOperation`` call on the caller's own sign-in, and its answer or refusal. It is ``_staff_door_client`` for the admin door."""
from __future__ import annotations

import json
import uuid
from typing import Any, Mapping

from ._staff_door_client import SIGNS_OF_A_BACKEND_WITHOUT_THE_DOOR, DoorActor, _refusal

ADMIN_OPERATION_MUTATION = """
mutation RunAdminOperation($op: String!, $input: AWSJSON, $requestId: String!, $onInstructionOf: String, $quote: String, $actorKind: String) {
  adminOperation(op: $op, input: $input, requestId: $requestId, onInstructionOf: $onInstructionOf, quote: $quote, actorKind: $actorKind)
}
"""


def run_admin_operation(client: Any, operation: str, input_fields: Mapping[str, str | None], actor: DoorActor) -> dict[str, Any]:
    """Run one operation once, under a request id of its own, and return its result. A refusal is raised with the door's own message."""
    from ..operator_errors import GraphQLRequestError

    variables = {"op": operation, "input": json.dumps({name: value for name, value in input_fields.items() if value is not None}), "requestId": str(uuid.uuid4()),
                 "actorKind": actor.kind, "onInstructionOf": actor.on_instruction_of, "quote": actor.quote}
    try:
        answer = client.graphql(ADMIN_OPERATION_MUTATION, {name: value for name, value in variables.items() if value is not None}).get("adminOperation")
    except GraphQLRequestError as error:
        if "adminOperation" in str(error) and any(sign in str(error) for sign in SIGNS_OF_A_BACKEND_WITHOUT_THE_DOOR):
            raise _refusal("not_available", "This site's backend does not have the admin door yet. Deploy the current backend, then run the command again.") from None
        raise
    if isinstance(answer, str):
        answer = json.loads(answer)
    if not isinstance(answer, dict) or "ok" not in answer:
        raise _refusal("failed", f"The admin door gave no answer for {operation}. Check the corpus before you run it again.")
    if not answer["ok"]:
        raise _refusal(str(answer.get("error")), str(answer.get("message") or f"The admin door refused {operation}."))
    return answer.get("result") or {}
