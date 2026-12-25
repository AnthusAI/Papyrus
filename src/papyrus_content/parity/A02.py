"""Work item A02: the assignment verbs a person works, moved onto the caller's own sign-in.

Each verb already exists as a wrapped command-line function in ``grammar/assignments.py``; the adapter runs that function unchanged with the caller's client, so the
command line and the hosted tools give the same answer. Assignment rows carry no tenant key, so no verb here is offered on a shared stack or on a tenant backend that
cannot show its unkeyed rows are its own. An editor may run each verb whose reads and mutations the site already admits editors to; ``apply-reporting-packet`` creates a
``Message`` row directly, which the site admits no editor to, so it is for the admin group. ``assignments list`` is not moved here: it is already a registered command whose handler lives in ``command_runner.py``.
"""
from __future__ import annotations

from ..grammar.assignments import VERBS as ASSIGNMENT_GRAMMAR_VERBS
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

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
REPORTING_PACKET_DECLARATION = ParityDeclaration(least_role=ADMIN, file_inputs={"reportingJson": "reporting-json"})


def _wrapped_verb(verb_word):
    return next(verb for verb in ASSIGNMENT_GRAMMAR_VERBS if verb.words == f"assignments {verb_word}")


def _moves():
    moves = [move_wrapped_verb(_wrapped_verb(verb), EDITOR_DECLARATION) for verb in VERBS_RUN_UNCHANGED_AS_EDITOR]
    moves.append(move_wrapped_verb(_wrapped_verb("apply-reporting-packet"), REPORTING_PACKET_DECLARATION))
    return moves


MOVED, COMMANDS, VERBS, HANDLERS = module_parts(_moves())
