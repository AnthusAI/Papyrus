"""Work item B07 on the staff door: marking a public form submission handled.

A submission is a ``Message`` a visitor left through a public form. Editors' tokens cannot update a Message, so the function does, and because its right covers the whole
row this module is what limits it: only a form submission, only its status and who handled it, when and why. The name comes from the caller's token.
"""
from __future__ import annotations

from typing import Any

from ..form_submissions_commands import FORM_SUBMISSION_KIND, HANDLED_STATUS, handled_update
from ..tenant_context import TenantContext
from .door import STAFF_DOOR, DeclaredGrant, DoorCall, DoorOperation, DoorRefusal, TextField


def submission_is_of_tenant(message: dict[str, Any], context: TenantContext) -> bool:
    stored_tenant = message.get("tenantId")
    if context.mode == "shared":
        return bool(context.tenant_id) and stored_tenant == context.tenant_id
    return not stored_tenant or context.tenant_id is None or stored_tenant == context.tenant_id


def mark_submission_handled(call: DoorCall) -> dict[str, Any]:
    client = call.site_client()
    message = client.get_record("Message", call.input["messageId"])
    if not message or message.get("messageKind") != FORM_SUBMISSION_KIND or not submission_is_of_tenant(message, call.context):
        raise DoorRefusal("not_found", "There is no form submission with that id.")
    if message.get("status") == HANDLED_STATUS:
        return {"messageId": message["id"], "action": "noop"}
    update = handled_update(message, note=call.input.get("note"), author=call.caller.label, now=call.now)
    unchanged = {"messageKind": {"eq": FORM_SUBMISSION_KIND}, "status": {"eq": message["status"]}, "updatedAt": {"eq": message["updatedAt"]}}
    if not client.update_record_if("Message", update, unchanged):
        raise DoorRefusal("changed_meanwhile", "The submission changed while it was being marked handled. Read it again.")
    return {"messageId": message["id"], "action": "mark-handled"}


OPERATIONS = (
    DoorOperation(
        name="submission.mark_handled",
        door=STAFF_DOOR,
        summary="Mark one public form submission handled, with an optional note.",
        handler=mark_submission_handled,
        input_rule={"messageId": TextField(required=True), "note": TextField(max_length=2000)},
        tenant_safe=True,
        grants=(DeclaredGrant("appsync:GraphQL", "site-api:Query/getMessage"), DeclaredGrant("appsync:GraphQL", "site-api:Mutation/updateMessage")),
    ),
)
