"""Work item A01: review requests (raise, withdraw, wait, steering, who is told) on the caller's own sign-in, from the command line and the hosted tools.

Each verb is the wrapped command-line verb of ``grammar/reviews.py`` moved by the adapter, so the existing function runs unchanged on the caller's client. Three small shims
live here, in the function slot of the wrapped verb, because the functions read the process environment for three things a hosted call has no environment for:

* who acted: the functions record ``PAPYRUS_ACTOR_LABEL`` (else ``papyrus-cli``); the shim sets it to the person behind the call (and the agent, when one is), for the
  length of the run;
* how long a wait may take: a hosted call has twenty seconds, so a wait there is one bounded poll that answers ``pending`` when the review is still open;
* the follow-up timer of a soft review's deadline: it is set on the site's schedule, which needs a server step, so a hosted call that asks for a deadline is refused plainly.

``reviews list --raised-by`` stays a command-line-only argument: the registered ``reviews list`` command belongs to ``command_runner``, which refuses it from anyone who is not an
operator, and a parity module cannot change a command that is already registered.
"""
from __future__ import annotations

import contextvars
import dataclasses
import importlib
import json
import os
from typing import Any, Callable

from ..grammar import reviews as reviews_grammar
from .adapter import move_wrapped_verb, module_parts
from .roles import ADMIN, EDITOR, ParityDeclaration

THIS_MODULE = "papyrus_content.parity.A01"
HOSTED_WAIT_SECONDS = 12.0
HOSTED_POLL_SECONDS = 2.0
ACTOR_LABEL_VARIABLE = "PAPYRUS_ACTOR_LABEL"

_CALLER: contextvars.ContextVar[tuple[str, bool] | None] = contextvars.ContextVar("papyrus_parity_a01_caller", default=None)


def label_of_caller(principal: Any) -> str:
    """The name the record of who acted carries: the person, and the agent acting for them when there is one."""
    if principal.is_agent and principal.delegated_by:
        return f"{principal.subject} (agent of {principal.delegated_by})"
    return principal.subject


def _flag_value(argv: list[str], flag: str) -> str | None:
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else None


def _with_flag(argv: list[str], flag: str, value: str) -> list[str]:
    kept: list[str] = []
    skip = False
    for word in argv:
        if skip:
            skip = False
        elif word == flag:
            skip = True
        else:
            kept.append(word)
    return [*kept, flag, value]


def _bounded_for_a_hosted_call(argv: list[str]) -> list[str]:
    asked = _flag_value(argv, "--max-wait-seconds")
    polled = _flag_value(argv, "--poll-seconds")
    limit = min(float(asked), HOSTED_WAIT_SECONDS) if asked is not None else HOSTED_WAIT_SECONDS
    poll = min(float(polled), HOSTED_POLL_SECONDS) if polled is not None else HOSTED_POLL_SECONDS
    return _with_flag(_with_flag(argv, "--max-wait-seconds", str(limit)), "--poll-seconds", str(poll))


def _print_pending(argv: list[str], request: dict[str, Any], words: str) -> None:
    pending = {**request, "outcome": "pending"}
    if "--json" in argv:
        print(json.dumps({"ok": True, "command": words, "result": pending}, indent=2, default=str))
        return
    subject = request["subject"]
    print("\t".join(["reviews", request["id"], request["mode"], request["state"], f"{subject.get('type')}:{subject.get('id')}", "pending", request["reason"] or ""]))


def _shim(module_name: str, function_name: str, words: str, *, waits: bool = False, deadline: bool = False) -> Callable[[list[str]], Any]:
    def run(argv: list[str]) -> Any:
        from ..review_requests import ReviewError, ReviewStillOpen

        caller = _CALLER.get()
        on_the_command_line = caller is None or caller[1]
        function = getattr(importlib.import_module(f"papyrus_content.{module_name}"), function_name)
        if deadline and not on_the_command_line and any(flag in argv for flag in ("--deadline", "--deadline-days")):
            raise ReviewError("A soft review with a deadline sets a timer on the site's schedule, which a hosted call cannot do yet. Raise it without a deadline, "
                              "or raise it from the command line.")
        if waits and not on_the_command_line and ("--wait" in argv or function_name == "wait_command"):
            argv = _bounded_for_a_hosted_call(argv)
        previous = os.environ.get(ACTOR_LABEL_VARIABLE)
        if caller is not None and (not on_the_command_line or not previous):
            os.environ[ACTOR_LABEL_VARIABLE] = caller[0]
        try:
            return function(argv)
        except ReviewStillOpen as still_open:
            if on_the_command_line:
                raise
            _print_pending(argv, still_open.request, words)
            return 0
        finally:
            if previous is None:
                os.environ.pop(ACTOR_LABEL_VARIABLE, None)
            else:
                os.environ[ACTOR_LABEL_VARIABLE] = previous

    run.__name__ = f"{function_name}_as_the_caller"
    return run


bounded_raise = _shim("review_requests", "raise_command", "reviews raise", waits=True, deadline=True)
bounded_wait = _shim("review_requests", "wait_command", "reviews wait", waits=True)
withdraw_as_the_caller = _shim("review_requests", "withdraw_command", "reviews withdraw")
list_steering_as_the_caller = _shim("review_requests", "list_steering_command", "reviews list-steering")
mark_applied_as_the_caller = _shim("review_requests", "mark_applied_command", "reviews mark-applied")
show_recipients_as_the_caller = _shim("review_requests", "show_recipients_command", "reviews show-recipients")
set_recipients_as_the_caller = _shim("review_requests", "set_recipients_command", "reviews set-recipients")

SHIM_OF_WORDS = {
    "reviews raise": "bounded_raise",
    "reviews withdraw": "withdraw_as_the_caller",
    "reviews wait": "bounded_wait",
    "reviews list-steering": "list_steering_as_the_caller",
    "reviews mark-applied": "mark_applied_as_the_caller",
    "reviews show-recipients": "show_recipients_as_the_caller",
    "reviews set-recipients": "set_recipients_as_the_caller",
}

DECLARATIONS = {
    "reviews raise": ParityDeclaration(least_role=EDITOR),
    "reviews withdraw": ParityDeclaration(least_role=EDITOR),
    "reviews wait": ParityDeclaration(least_role=EDITOR),
    "reviews list-steering": ParityDeclaration(least_role=EDITOR),
    "reviews mark-applied": ParityDeclaration(least_role=EDITOR),
    "reviews show-recipients": ParityDeclaration(least_role=ADMIN),
    "reviews set-recipients": ParityDeclaration(least_role=ADMIN),
    "reviews list-submissions": ParityDeclaration(least_role=EDITOR),
}


def _as_the_caller(handler: Callable) -> Callable:
    def run(staff, principal, **arguments):
        token = _CALLER.set((label_of_caller(principal), getattr(staff, "through", None) == "cli"))
        try:
            return handler(staff, principal, **arguments)
        finally:
            _CALLER.reset(token)

    run.__name__ = handler.__name__
    return run


def _moves():
    for words, declaration in DECLARATIONS.items():
        original = next(verb for verb in reviews_grammar.VERBS if verb.words == words)
        wrapped_verb = dataclasses.replace(original, cli_function=f"{THIS_MODULE}:{SHIM_OF_WORDS[words]}") if words in SHIM_OF_WORDS else original
        move = move_wrapped_verb(wrapped_verb, declaration)
        yield dataclasses.replace(move, handler=_as_the_caller(move.handler))


MOVED, COMMANDS, VERBS, HANDLERS = module_parts(_moves())
