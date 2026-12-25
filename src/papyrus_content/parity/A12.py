"""Work item A12: reader proposals part two (unpin, hold, release, vote exclusion and restore, vote alerts, feedback export), moved onto the caller's own sign-in.

Every verb runs its existing function unchanged on the caller's token through the adapter. The site's ``editProposal`` mutation and the ``Proposal`` and ``ReaderComment``
reads admit the editor and admin groups, so unpin, hold, release, the vote alerts and the feedback export are editor-level. Leaving votes out of a proposal's count (and
putting them back) changes a tally readers can see, so those two verbs are admin-only by decision of the work item, though the site would also let an editor call them.
``readers export-feedback`` returns its ``--out`` file in the answer on the hosted tools.
"""
from ..grammar.readers import VERBS as READERS_WRAPPED_VERBS
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

UNPIN_WORDS = "readers unpin-proposal"
HOLD_WORDS = "readers hold-proposal"
RELEASE_WORDS = "readers release-proposal"
EXCLUDE_VOTES_WORDS = "readers exclude-votes"
RESTORE_VOTES_WORDS = "readers restore-votes"
LIST_VOTE_ALERTS_WORDS = "readers list-vote-alerts"
EXPORT_FEEDBACK_WORDS = "readers export-feedback"
FEEDBACK_OUTPUT_ARGUMENT = "out"


def _move(words: str, declaration: ParityDeclaration):
    verb = next(candidate for candidate in READERS_WRAPPED_VERBS if candidate.words == words)
    return move_wrapped_verb(verb, declaration)


MOVES = (
    _move(UNPIN_WORDS, ParityDeclaration(least_role=EDITOR)),
    _move(HOLD_WORDS, ParityDeclaration(least_role=EDITOR)),
    _move(RELEASE_WORDS, ParityDeclaration(least_role=EDITOR)),
    _move(EXCLUDE_VOTES_WORDS, ParityDeclaration(least_role=ADMIN)),
    _move(RESTORE_VOTES_WORDS, ParityDeclaration(least_role=ADMIN)),
    _move(LIST_VOTE_ALERTS_WORDS, ParityDeclaration(least_role=EDITOR)),
    _move(EXPORT_FEEDBACK_WORDS, ParityDeclaration(least_role=EDITOR, file_outputs={FEEDBACK_OUTPUT_ARGUMENT: "out"})),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(MOVES)
