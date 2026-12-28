"""Work item J00: ``procedures runs cancel``, the verb that stops a job started from ``procedures catch-up --send`` or any other job kind, on the caller's own site sign-in.

It asks the staff door for ``job.cancel`` and prints what the door answered. The door does the real checks: the caller needs the least role of the job's own kind (an editor may
cancel an editor kind's job that someone else started, an admin may cancel any, a reader may not), an agent cancelling an admin kind says whose instruction it followed and
quotes it, and the run must be a job of this site. The audit record and the run's summary name who canceled.

Reading job runs needs no verb of its own: ``procedures runs list job:<kind>`` and ``procedures runs show <runId>`` already show them, with ``cancelRequested`` in the run's outcome reason.
The least role of the verb is editor on both surfaces. AWS credentials cannot cancel a job, because the door admits a person's token only.
"""
from __future__ import annotations

import contextvars
import sys
from dataclasses import dataclass, replace
from typing import Any

from ..command_registry import CLI_ANY
from ..door_ops.jobs import CANCEL_OPERATION
from ..grammar._wrapped import wrapped
from ..grammar.knowledge import _options
from ..grammar.procedures import RUN
from ._staff_door_client import OPTIONAL_INSTRUCTION, DoorActor, actor_of_call, run_staff_operation
from .adapter import module_parts, move_wrapped_verb
from .roles import EDITOR, ParityDeclaration

CANCEL_WORDS = "procedures runs cancel"
FAILURE_EXIT_CODE = 1
REFUSAL_EXIT_CODE = 2
REFUSAL_CODES_OF_THE_DOOR = ("not_authorized", "person_required", "invalid_input", "not_found", "constraint_conflict")
NEEDS_A_SIGN_IN = "Canceling a job needs your own sign-in, which AWS credentials do not give. Run `papyrus login <site>` and try again."
NOT_A_JOB_HINT = "Only runs of jobs are canceled here; `papyrus procedures runs list job:<kind>` lists them."

CANCEL_VERB = wrapped(
    "procedures", "cancel", f"{__name__}:procedures_runs_cancel", "Run & Steer", "Cancel a job that was started and is not finished.",
    "Usage: RUN_ID --reason TEXT. Cancels a job run (a run id that starts with job-, as `procedures catch-up --send` prints). A job that has not started ends at once as canceled. A job under way is "
    "asked to stop at its next check, so it prints cancel requested and the run ends a little later; work already done is not undone, and a paid call already sent is still counted. "
    "Editors may cancel a job of a kind an editor may start, whoever started it; a job of an admin's kind is canceled by an admin, or by an agent in an admin's session that gives "
    "--on-instruction-of and --quote. The run records who canceled and why. A run that is not a job, or has already ended, is refused with a plain message and nothing is changed. "
    "Read the run with procedures runs show.",
    "", sub_noun="runs", lane=CLI_ANY, writes=True, options=_options(text="run reason"), required=("run", "reason"), positionals=(RUN,), note="",
    examples=('papyrus procedures runs cancel job-catch-up-000001 --reason "Sent to the wrong agent"',))


@dataclass(frozen=True)
class CallerAtTheDoor:
    actor: DoorActor
    agent: str | None


_CALLER_AT_THE_DOOR: contextvars.ContextVar[CallerAtTheDoor | None] = contextvars.ContextVar("papyrus_job_cancel_caller_at_the_staff_door", default=None)


def _text_of_the_answer(result: dict[str, Any], run_id: str) -> str:
    if result.get("canceled"):
        return f"{run_id}\tcanceled\tit had not started, so it ended at once as completed with nothing done"
    status = result.get("status")
    return (f"{run_id}\tcancelRequested\tit is {status}, so it stops at its next check and its run ends a little later; "
            f"read it with: papyrus procedures runs show {run_id}")


def _run_id_and_reason(flags: list[str]) -> tuple[str | None, str | None]:
    run_id = next((word for position, word in enumerate(flags) if not word.startswith("--") and (position == 0 or not flags[position - 1].startswith("--"))), None)
    given = dict(zip(flags, flags[1:]))
    return run_id, given.get("--reason")


def procedures_runs_cancel(flags: list[str]) -> int:
    from ..command_runner import InvalidArgument, NotFound, ToolError, ToolForbidden
    from ..graphql_authoring import create_authoring_client

    caller = _CALLER_AT_THE_DOOR.get()
    if caller is None:
        print(NEEDS_A_SIGN_IN, file=sys.stderr)
        return REFUSAL_EXIT_CODE
    run_id, reason = _run_id_and_reason(flags)
    if not run_id or not reason or not reason.strip():
        print("Give the run id and a --reason: papyrus procedures runs cancel RUN_ID --reason TEXT", file=sys.stderr)
        return REFUSAL_EXIT_CODE
    client, _claims = create_authoring_client()
    try:
        result = run_staff_operation(client, CANCEL_OPERATION, {"runId": run_id, "reason": reason.strip(), "agent": caller.agent}, caller.actor)
    except (ToolForbidden, InvalidArgument, NotFound) as refusal:
        print(f"Refused: {refusal}" + (f" {NOT_A_JOB_HINT}" if isinstance(refusal, NotFound) else ""), file=sys.stderr)
        return REFUSAL_EXIT_CODE
    except ToolError as failure:
        door_code = getattr(failure, "door_code", None)
        if door_code in REFUSAL_CODES_OF_THE_DOOR:
            print(f"Refused: {failure}", file=sys.stderr)
            return REFUSAL_EXIT_CODE
        print(f"Could not cancel {run_id}: {failure}", file=sys.stderr)
        return FAILURE_EXIT_CODE
    print(_text_of_the_answer(result, run_id))
    return 0


def _moved():
    move = move_wrapped_verb(CANCEL_VERB, ParityDeclaration(least_role=EDITOR))

    def handler(staff, principal, **arguments):
        from .B01_door import _runs_with_aws_credentials

        subject = getattr(principal, "subject", None)
        actor = actor_of_call(principal, arguments)
        caller = None if _runs_with_aws_credentials(staff) else CallerAtTheDoor(actor, subject if actor.kind == "agent" else None)
        token = _CALLER_AT_THE_DOOR.set(caller)
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _CALLER_AT_THE_DOOR.reset(token)

    handler.plan = move.handler.plan
    return replace(move, handler=handler, command=replace(move.command, optional={**move.command.optional, **OPTIONAL_INSTRUCTION}))


MOVED, COMMANDS, VERBS, HANDLERS = module_parts((_moved(),))
