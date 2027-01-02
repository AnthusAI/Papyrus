"""Work item A02: the assignment verbs a person works, moved onto the caller's own sign-in.

Each verb already exists as a wrapped command-line function in ``grammar/assignments.py``; the adapter runs that function unchanged with the caller's client, so the
command line and the hosted tools give the same answer. Assignment rows carry no tenant key, so no verb here is offered on a shared stack or on a tenant backend that
cannot show its unkeyed rows are its own. An editor may run each of them, because the site already admits editors to their reads and mutations. ``apply-reporting-packet``
writes a ``Message``, which the site admits no person's token to, so it goes through the staff door in ``A02_packet``. ``assignments list`` is not moved here: it is already a registered command whose handler lives in ``command_runner.py``.
"""
from __future__ import annotations

from ..grammar.assignments import VERBS as ASSIGNMENT_GRAMMAR_VERBS
from .adapter import module_parts, move_wrapped_verb
from .roles import EDITOR, ParityDeclaration

VERBS_RUN_UNCHANGED_AS_EDITOR = (
    "claim",
    "release",
    "complete",
    "cancel",
    "reopen",
    "for-object",
    "events",
    "research-packets",
    "copywriting-output",
)
EDITOR_DECLARATION = ParityDeclaration(least_role=EDITOR)


def _wrapped_verb(verb_word):
    return next(verb for verb in ASSIGNMENT_GRAMMAR_VERBS if verb.words == f"assignments {verb_word}")


def _moves():
    return [move_wrapped_verb(_wrapped_verb(verb), EDITOR_DECLARATION) for verb in VERBS_RUN_UNCHANGED_AS_EDITOR]


MOVED, COMMANDS, VERBS, HANDLERS = module_parts(_moves())
