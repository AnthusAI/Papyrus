"""Work item A03: reference curation, moved onto the caller's own site sign-in.

Seven verbs of the ``references`` group run their existing command-line function unchanged on the caller's token through the parity adapter, so a signed-in person, an
agent and the hosted tools all get the same answer with no AWS credentials. An editor may run each verb whose reads and mutations the site already admits editors to.
``remove-label`` deletes a ``SemanticRelation`` row directly, which the site admits no editor to, so it is for the admin group. A bulk acceptance is capped by the number
of corpora one call may name.

``references suggest-links`` is not moved: its function builds its own S3 Vectors provider from AWS credentials and a vector index ARN, which the caller's token cannot
supply, so it stays in the ledger.
"""
from __future__ import annotations

from ..grammar.references import VERBS as REFERENCE_VERBS
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

MOVED_WORDS = (
    "references create-concept",
    "references accept-linked",
    "references add-label",
    "references remove-label",
    "references list-labels",
    "references promote-to-article",
    "references list-link-problems",
)
MOST_CORPORA_IN_ONE_ACCEPT_LINKED_CALL = 3
ACCEPT_LINKED_WORDS = "references accept-linked"
WORDS_FOR_THE_ADMIN_GROUP = frozenset({"references remove-label"})


def _wrapped_verb(words: str):
    return next(verb for verb in REFERENCE_VERBS if verb.words == words)


def _capped_accept_linked(move):
    original_handler = move.handler

    def handler(staff, principal, **arguments):
        from ..command_runner import InvalidArgument

        corpus_keys = [key for key in str(arguments.get("corpusKey") or "").split(",") if key.strip()]
        if len(corpus_keys) > MOST_CORPORA_IN_ONE_ACCEPT_LINKED_CALL:
            raise InvalidArgument(
                f"papyrus {ACCEPT_LINKED_WORDS} accepts at most {MOST_CORPORA_IN_ONE_ACCEPT_LINKED_CALL} corpora in one call; "
                f"you named {len(corpus_keys)}. Run it again for the rest.", field="corpusKey")
        return original_handler(staff, principal, **arguments)

    return type(move)(move.words, move.declaration, move.command, move.verb, move.handler_name, handler)


def _moves():
    moves = [move_wrapped_verb(_wrapped_verb(words), ParityDeclaration(least_role=ADMIN if words in WORDS_FOR_THE_ADMIN_GROUP else EDITOR)) for words in MOVED_WORDS]
    return [_capped_accept_linked(move) if move.words == ACCEPT_LINKED_WORDS else move for move in moves]


MOVED, COMMANDS, VERBS, HANDLERS = module_parts(_moves())
