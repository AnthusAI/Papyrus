"""Work item B07 through the staff door: ``reviews mark-submission-handled`` on the caller's own site sign-in.

No person's token may update a Message, so on a sign-in the write goes through the staff door's ``submission.mark_handled``. The rest is the existing command: it reads the
submission with the caller's token, decides whether there is anything to do, and prints what it always printed. What this module decides:

* The least role is admin, because the door operation admits admins only and an editor's token can read a Message but not update one.
* The door records who handled the submission from the token. ``--author-label`` is still accepted, and on a sign-in a note on standard error says that it was not used.
* With AWS credentials on the command line the command writes directly, as before: the door admits a person's token and never an AWS role.
"""
from __future__ import annotations

import contextvars
import sys
from dataclasses import replace
from typing import Any

from ..form_submissions_commands import messages_handle
from ..grammar import reviews
from ..options import normalize_string, parse_options
from ._staff_door_client import DoorActor, actor_of_call, run_staff_operation
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, ParityDeclaration

MARK_HANDLED_WORDS = "reviews mark-submission-handled"
MARK_HANDLED_OPERATION = "submission.mark_handled"
_ACTOR_AT_THE_DOOR: contextvars.ContextVar[DoorActor | None] = contextvars.ContextVar("papyrus_actor_at_the_staff_door", default=None)


class SubmissionsThroughTheStaffDoor:
    """The client the existing command is given on a sign-in: it reads with the caller's token, and its one write is the door operation."""

    def __init__(self, client: Any, actor: DoorActor, note: str | None):
        self._client, self._actor, self._note = client, actor, note

    def get_record(self, model_name: str, record_id: str) -> dict[str, Any] | None:
        return self._client.get_record(model_name, record_id)

    def update_record(self, model_name: str, update: dict[str, Any]) -> None:
        run_staff_operation(self._client, MARK_HANDLED_OPERATION, {"messageId": update["id"], "note": self._note}, self._actor)


def reviews_mark_submission_handled(flags: list[str]) -> None:
    from ..graphql_authoring import caller_client, create_authoring_client

    actor = _ACTOR_AT_THE_DOOR.get()
    if actor is None:
        return messages_handle(flags)
    options = parse_options(flags)
    if normalize_string(options.get("author-label")):
        print("--author-label is not used on a sign-in: the submission records the person who is signed in.", file=sys.stderr)
    client, _claims = create_authoring_client()
    with caller_client(SubmissionsThroughTheStaffDoor(client, actor, normalize_string(options.get("note")))):
        return messages_handle(flags)


def _runs_with_aws_credentials(staff: Any) -> bool:
    from ..user_auth_mode import iam_requested

    return getattr(staff, "through", None) == "cli" and iam_requested()


def _moved():
    old = {verb.words: verb for verb in reviews.VERBS if verb.cli_function}[MARK_HANDLED_WORDS]
    verb = replace(old, cli_function=f"{__name__}:{reviews_mark_submission_handled.__name__}",
                   help="Usage: --message-id ID [--note TEXT] [--author-label NAME] [--dry-run]. It runs on an admin's own sign-in, and the submission records that person as who "
                        "handled it. --author-label is used only with AWS credentials.")
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=ADMIN))

    def handler(staff, principal, **arguments):
        token = _ACTOR_AT_THE_DOOR.set(None if _runs_with_aws_credentials(staff) else actor_of_call(principal, arguments))
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _ACTOR_AT_THE_DOOR.reset(token)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


MOVED, COMMANDS, VERBS, HANDLERS = module_parts((_moved(),))
