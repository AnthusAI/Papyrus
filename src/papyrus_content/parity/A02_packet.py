"""Work item A02 through the staff door: ``assignments apply-reporting-packet`` on the caller's own site sign-in.

A reporting packet is one Message with its text, its data and its links to the Assignment. No person's token may write a Message, so on a sign-in that one write goes through the
staff door's ``packet.apply``. The rest is the existing command on the caller's token: it reads the Assignment, checks the packet, stores the text and the links the site already
lets an editor store, and prints what it always printed. What this module decides:

* An editor may run it, as the door operation says. The door refuses an account that is in neither staff group.
* The door is asked before anything else is written, so a refusal leaves no text or link behind.
* With ``--id`` of a packet that exists, the packet is replaced. The site lets no token change a link that exists, so such a link is kept and standard error says so.
* The door records who applied the packet from the token. ``--actor-label`` is still accepted, and on a sign-in a note on standard error says that it was not used.
* With AWS credentials on the command line the command writes directly, as before: the door admits a person's token and never an AWS role.
"""
from __future__ import annotations

import sys
from dataclasses import replace
from typing import Any

from ..assignments_commands import assignments_apply_reporting_packet
from ..grammar import assignments
from ..options import normalize_string, parse_options
from ._staff_door_client import DoorActor, actor_at_the_door, move_verb_through_the_staff_door, run_staff_operation
from .adapter import module_parts
from .roles import EDITOR, ParityDeclaration

APPLY_PACKET_WORDS = "assignments apply-reporting-packet"
APPLY_PACKET_OPERATION = "packet.apply"


class PacketThroughTheStaffDoor:
    """The client the existing command is given on a sign-in: everything is the caller's own client, except the packet's Message, which the door writes."""

    def __init__(self, client: Any, actor: DoorActor, assignment_id: str | None, message_id: str | None):
        self._client, self._actor, self._assignment_id, self._message_id = client, actor, assignment_id, message_id
        self._door_result: dict[str, Any] | None = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)

    def get_record(self, model_name: str, record_id: str) -> dict[str, Any] | None:
        """Until the door has answered, a packet named with ``--id`` reads as not there: the command would otherwise skip the Message, and the door would never judge the id."""
        if model_name == "Message" and record_id == self._message_id and self._door_result is None:
            return None
        return self._client.get_record(model_name, record_id)

    def create_record(self, model_name: str, payload: dict[str, Any]) -> None:
        if model_name != "Message":
            return self._client.create_record(model_name, payload)
        packet = {"assignmentId": self._assignment_id, "messageId": payload["id"], "summary": payload["summary"]}
        self._door_result = run_staff_operation(self._client, APPLY_PACKET_OPERATION, packet, self._actor)

    def update_record(self, model_name: str, payload: dict[str, Any]) -> None:
        if model_name == "SemanticRelation":
            print(f"The link {payload['id']} already exists and was kept as it is: a sign-in cannot change it.", file=sys.stderr)
            return
        self._client.update_record(model_name, payload)

    def update_newsroom_summary(self, delta: dict[str, Any], **names: Any) -> dict[str, Any]:
        if (self._door_result or {}).get("action") == "updated":
            delta = {**delta, "countDeltas": {**delta["countDeltas"], "messages": 0}}
        return self._client.update_newsroom_summary(delta, **names)


def assignments_apply_reporting_packet_at_the_door(flags: list[str]) -> None:
    from ..graphql_authoring import caller_client, create_authoring_client

    actor = actor_at_the_door()
    if actor is None:
        return assignments_apply_reporting_packet(flags)
    options = parse_options(flags)
    if normalize_string(options.get("actor-label")):
        print("--actor-label is not used on a sign-in: the packet records the person who is signed in.", file=sys.stderr)
    client, _claims = create_authoring_client()
    with caller_client(PacketThroughTheStaffDoor(client, actor, normalize_string(options.get("assignment")), normalize_string(options.get("id")))):
        return assignments_apply_reporting_packet(flags)


def _moved():
    old = {verb.words: verb for verb in assignments.VERBS if verb.cli_function}[APPLY_PACKET_WORDS]
    verb = replace(old, cli_function=f"{__name__}:{assignments_apply_reporting_packet_at_the_door.__name__}",
                   help=f"{old.help} It runs on an editor's or an admin's own sign-in, and the packet records that person. --actor-label is used only with AWS credentials.")
    return move_verb_through_the_staff_door(verb, ParityDeclaration(least_role=EDITOR, file_inputs={"reportingJson": "reporting-json"}))


MOVED, COMMANDS, VERBS, HANDLERS = module_parts((_moved(),))
