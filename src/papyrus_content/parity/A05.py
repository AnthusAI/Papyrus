"""Work item A05: the reference-text verbs that can run on the caller's own sign-in.

Only ``references retire-citation-stubs`` moves. It reads and archives References through the authoring client and touches no steering file, local corpus folder,
model or bucket. The other seven verbs of the item stay in the ledger: each reads the local steering file, and most also read a corpus folder on disk, run a local
extraction or call a model with a bucket, and each begins by refusing to run under a hosted function.
"""
from __future__ import annotations

from ..grammar import references as references_grammar
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, ParityDeclaration

WRAPPED_RETIRE_CITATION_STUBS = next(verb for verb in references_grammar.VERBS if verb.words == "references retire-citation-stubs")

MOVE_OF_RETIRE_CITATION_STUBS = move_wrapped_verb(WRAPPED_RETIRE_CITATION_STUBS, ParityDeclaration(least_role=ADMIN))

MOVED, COMMANDS, VERBS, HANDLERS = module_parts([MOVE_OF_RETIRE_CITATION_STUBS])
