"""Work item A02 on the staff door: keeping the Message row of one finished reporting packet.

No person's token may create or update a Message, so the function does. Its rights cover every column of every Message, so this module is what limits them: a new row is always
of the reporting-packet kind, with fixed columns and nothing of the caller's but the id and the summary. A row that exists is read first and is left alone unless it is a
reporting packet of this site, so an id cannot be used to change a form submission, a comment or a note. Who applied the packet comes from the caller's token, and an agent is
recorded as the agent acting for that person.

The packet's text and links are not written here: the site already lets an editor's own token store them, and the command does so after this operation has answered.
"""
from __future__ import annotations

from typing import Any

from ..message_contract import build_canonical_message_expected
from .b07 import row_is_of_tenant
from .door import AGENT, EDITOR, PERSON, STAFF_DOOR, DeclaredGrant, DoorCall, DoorCaller, DoorOperation, DoorRefusal, TextField

REPORTING_PACKET_KIND = "reporting_context_packet"
PACKET_DOMAIN = "assignment_work"
PACKET_SOURCE = "assignments apply-reporting-packet"
LONGEST_SUMMARY = 10_000
CREATED = "created"
UPDATED = "updated"


def who_applied_it(caller: DoorCaller) -> dict[str, Any]:
    if caller.actor_kind == PERSON:
        provenance = {"actorKind": PERSON, "actorSub": caller.subject}
    else:
        provenance = {"actorKind": AGENT, "onBehalfOfSub": caller.subject}
    return {"authorSub": caller.subject, "authorLabel": caller.label, "provenance": provenance}


def new_packet_message(call: DoorCall, assignment: dict[str, Any]) -> dict[str, Any]:
    message = build_canonical_message_expected(
        {
            "id": call.input["messageId"],
            "messageKind": REPORTING_PACKET_KIND,
            "messageDomain": PACKET_DOMAIN,
            "summary": call.input["summary"],
            "source": PACKET_SOURCE,
            "importRunId": assignment.get("importRunId"),
            "createdAt": call.now,
        },
        default_source=PACKET_SOURCE,
        default_author_label=call.caller.label,
        default_response_owner="papyrus-cli",
    )
    message.pop("metadata")
    return {**message, **who_applied_it(call.caller)}


def apply_reporting_packet(call: DoorCall) -> dict[str, Any]:
    client = call.site_client()
    assignment = client.get_record("Assignment", call.input["assignmentId"])
    if not assignment or not row_is_of_tenant(assignment, call.context):
        raise DoorRefusal("not_found", "There is no Assignment with that id, so the reporting packet was not saved.")
    message_id = call.input["messageId"]
    stored = client.get_record("Message", message_id)
    if stored is None:
        if not client.create_record_if_absent("Message", new_packet_message(call, assignment)):
            raise DoorRefusal("changed_meanwhile", "Another Message already has this id, so the reporting packet was not saved. Apply it again under a new id.")
        return {"messageId": message_id, "action": CREATED}
    if stored.get("messageKind") != REPORTING_PACKET_KIND or not row_is_of_tenant(stored, call.context):
        raise DoorRefusal("invalid_input", "The Message with this id is not a reporting packet of this site, so it was not changed. Give a reporting packet's id, or a new one.")
    update = {"id": message_id, "summary": call.input["summary"], "updatedAt": call.now, **who_applied_it(call.caller)}
    if not client.update_record_if("Message", update, {"messageKind": {"eq": REPORTING_PACKET_KIND}, "updatedAt": {"eq": stored["updatedAt"]}}):
        raise DoorRefusal("changed_meanwhile", "The reporting packet changed while it was being saved, so nothing was written. Read it again, then apply yours.")
    return {"messageId": message_id, "action": UPDATED}


OPERATIONS = (
    DoorOperation(
        name="packet.apply",
        door=STAFF_DOOR,
        summary="Keep one finished reporting packet of an Assignment as a Message.",
        handler=apply_reporting_packet,
        input_rule={"assignmentId": TextField(required=True), "messageId": TextField(required=True), "summary": TextField(required=True, max_length=LONGEST_SUMMARY)},
        least_role=EDITOR,
        grants=(
            DeclaredGrant("appsync:GraphQL", "site-api:Query/getAssignment"),
            DeclaredGrant("appsync:GraphQL", "site-api:Query/getMessage"),
            DeclaredGrant("appsync:GraphQL", "site-api:Mutation/createMessage"),
            DeclaredGrant("appsync:GraphQL", "site-api:Mutation/updateMessage"),
        ),
    ),
)
