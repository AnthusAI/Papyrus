"""Work item J02, the verb that returns automatic acceptances to pending: ``references undo-automatic-acceptance`` on the caller's own site sign-in.

It is an admin write that runs its existing function unchanged through the adapter. The function reopens each listed Reference through the site's ``reviewReferenceCuration``,
which the admin group may already call, so the site refuses an editor and an account with no group. It lists without ``--apply``, and an agent that applies has to name the
person's instruction like any admin write.
"""
from __future__ import annotations

from dataclasses import replace

from ..grammar import references
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, ParityDeclaration

ADMIN_WRITE = ParityDeclaration(least_role=ADMIN)
WORDS = "references undo-automatic-acceptance"
WRAPPED_VERBS = {verb.path: verb for verb in references.VERBS}


def _moved(words: str, declaration: ParityDeclaration, *, examples: tuple[str, ...] = ()):
    move = move_wrapped_verb(WRAPPED_VERBS[tuple(words.split())], declaration)
    move = replace(move, command=replace(move.command, writes="writes"))
    if examples:
        move = replace(move, verb=replace(move.verb, examples=examples))
    return move


MOVES = (
    _moved(WORDS, ADMIN_WRITE, examples=("papyrus references undo-automatic-acceptance --corpus-key anth-us --since 2026-12-26T00:00:00Z --reason 'Ryan asked to undo the first run'",)),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(MOVES)
