"""Work item B01 for ``procedures set-budget``: the site's AI budget, or one agent's budget for a run, set on the caller's own site sign-in.

The existing command runs unchanged. Its policy write already goes to the site's agent-policy function whenever the caller holds a person's own token
(``changes_go_through_policy_function``): the function checks the credential and writes with its own role, so this move adds no AWS permission.

* The least role is admin, and an agent in an admin's session names the person who instructed it and quotes them, as for any admin write.
* A dry run unless ``--apply``, with the same flags and exit codes on the command line and on the hosted tools.
* The actor recorded with the change is the caller's own: an agent on either surface, a person otherwise. The hosted tools have no terminal to ask, so the command's usual guess
  from the terminal is replaced by what the call says. With AWS credentials (``--auth iam``) the command decides for itself, as before.
"""
from __future__ import annotations

import contextvars
from dataclasses import replace

from ..actor_identity import AGENT, PERSON
from ..grammar import procedures
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, ParityDeclaration

SET_BUDGET_WORDS = "procedures set-budget"

_ACTOR_KIND_OF_THE_CALL: contextvars.ContextVar[str | None] = contextvars.ContextVar("papyrus_set_budget_actor_kind", default=None)


def procedures_set_budget(flags: list[str]) -> int:
    from ..agent_definitions import cli

    kind = _ACTOR_KIND_OF_THE_CALL.get()
    if kind is None:
        return cli.set_budget_command(flags)
    original = cli.actor_kind
    cli.actor_kind = lambda *arguments, **options: kind
    try:
        return cli.set_budget_command(flags)
    finally:
        cli.actor_kind = original


def _runs_with_aws_credentials(staff) -> bool:
    from ..user_auth_mode import iam_requested

    return getattr(staff, "through", None) == "cli" and iam_requested()


def _moved():
    old = {verb.words: verb for verb in procedures.VERBS if verb.cli_function}[SET_BUDGET_WORDS]
    verb = replace(old, cli_function=f"{__name__}:{procedures_set_budget.__name__}",
                   help=f"{old.help} For the site's admin, on their own sign-in; an agent names the person who instructed it and quotes them. Saving a budget puts the wakes that waited "
                        "for it back on the queue; a dry run says which.",
                   examples=("papyrus procedures set-budget --amount 25 --period week --reason \"Launch week\"",
                             "papyrus procedures set-budget --amount 25 --period week --reason \"Launch week\" --apply",
                             "papyrus procedures set-budget --agent improve --per-run 0.5 --reason \"Cost check\" --apply"))
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=ADMIN))

    def handler(staff, principal, **arguments):
        kind = None if _runs_with_aws_credentials(staff) else AGENT if getattr(principal, "is_agent", False) else PERSON
        token = _ACTOR_KIND_OF_THE_CALL.set(kind)
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _ACTOR_KIND_OF_THE_CALL.reset(token)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


MOVED, COMMANDS, VERBS, HANDLERS = module_parts((_moved(),))
