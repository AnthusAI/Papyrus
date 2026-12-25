"""Work item A11: reader proposals (file, list, show, move, approve, decline, override, pin) on the caller's own site sign-in, from the command line and the hosted tools.

Each verb is the wrapped command-line verb of ``grammar/readers.py`` moved by the adapter, so the function of ``proposals_commands`` runs unchanged on the caller's client. Its
mutations (``fileProposal``, ``transitionProposal``, ``editProposal``) and the ``Proposal`` reads already admit the editor and admin groups in ``amplify/data/schema.ts`` and
``amplify/functions/proposal-actions/schema.ts``, and the site's function records the proposer and the actor from the token, so no door is needed. Seven verbs are editor level.
``override-proposal`` is admin: it decides against the community's vote with a public reason, which the item keeps for admins (an agent needs ``onInstructionOf`` and ``quote``).

``readers file-proposal --body-file`` is a file input: on the hosted tools the text arrives as ``body``, which is a name the adapter reserves, so the verb's own inline ``--body``
flag is left out of the moved verb (the command line reads the text from ``--body-file``, and the hosted tools take it as ``body``). Nothing here opens reader steering; it stays closed in production.
"""
from __future__ import annotations

import dataclasses

from ..grammar import readers
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

DECLARATIONS = {
    "readers file-proposal": ParityDeclaration(least_role=EDITOR),
    "readers list-proposals": ParityDeclaration(least_role=EDITOR),
    "readers show-proposal": ParityDeclaration(least_role=EDITOR),
    "readers move-proposal": ParityDeclaration(least_role=EDITOR),
    "readers approve-proposal": ParityDeclaration(least_role=EDITOR),
    "readers decline-proposal": ParityDeclaration(least_role=EDITOR),
    "readers override-proposal": ParityDeclaration(least_role=ADMIN),
    "readers pin-proposal": ParityDeclaration(least_role=EDITOR),
}
FILE_INPUTS = {"readers file-proposal": {"bodyFile": "body-file"}}
WRAPPED_VERBS = {verb.words: verb for verb in readers.VERBS}


def _without_the_inline_body_flag(verb):
    options = {spelling: rule for spelling, rule in verb.options.items() if spelling != "body"}
    return dataclasses.replace(verb, options=options, help=verb.help.replace("(--body TEXT | --body-file FILE)", "--body-file FILE"))


def _moves():
    for words, declaration in DECLARATIONS.items():
        if words in FILE_INPUTS:
            declaration = ParityDeclaration(least_role=declaration.least_role, file_inputs=FILE_INPUTS[words])
        wrapped_verb = WRAPPED_VERBS[words]
        yield move_wrapped_verb(_without_the_inline_body_flag(wrapped_verb) if words in FILE_INPUTS else wrapped_verb, declaration)


MOVED, COMMANDS, VERBS, HANDLERS = module_parts(_moves())
