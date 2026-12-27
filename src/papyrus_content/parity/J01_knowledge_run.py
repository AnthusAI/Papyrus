"""Work item J01 for ``knowledge runs start``: an admin runs the site's knowledge run once on their own site sign-in.

The verb asks the staff door for a ``knowledge-run`` job (``job_kinds/knowledge_run.py``) and answers with its run id. The door checks the token again, and the runner checks the
role, the hold and the budget before it starts anything. An agent names the person who instructed it and quotes them; ``--dry-run`` starts and writes nothing and needs no quote.
The door admits no AWS role, so AWS credentials on the command line are refused.
"""
from __future__ import annotations

import contextvars
from dataclasses import replace
from typing import Any

from ..grammar import knowledge
from ._staff_door_client import DoorActor, actor_of_call
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, ParityDeclaration

START_WORDS = "knowledge runs start"
EXAMPLES = ("papyrus knowledge runs start --dry-run", "papyrus knowledge runs start",
            "papyrus knowledge runs start --on-instruction-of Ada --quote \"run the knowledge run now\"")

_CALLER: contextvars.ContextVar[tuple[DoorActor, str | None] | None] = contextvars.ContextVar("papyrus_caller_who_starts_a_knowledge_run", default=None)


def knowledge_runs_start(flags: list[str]) -> None:
    from ..knowledge_cloud.start import start_knowledge_run

    actor, agent = _CALLER.get() or (None, None)
    start_knowledge_run(flags, actor=actor, agent=agent)


def _runs_with_aws_credentials(staff: Any) -> bool:
    from ..user_auth_mode import iam_requested

    return getattr(staff, "through", None) == "cli" and iam_requested()


def _moved():
    old = {verb.words: verb for verb in knowledge.VERBS}[START_WORDS]
    move = move_wrapped_verb(replace(old, cli_function=f"{__name__}:{knowledge_runs_start.__name__}", examples=EXAMPLES), ParityDeclaration(least_role=ADMIN, no_instruction_flags=("dryRun",)))

    def handler(staff, principal, **arguments):
        actor = actor_of_call(principal, arguments)
        caller = None if _runs_with_aws_credentials(staff) else (actor, getattr(principal, "subject", None) if actor.kind == "agent" else None)
        token = _CALLER.set(caller)
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _CALLER.reset(token)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


MOVED, COMMANDS, VERBS, HANDLERS = module_parts((_moved(),))
