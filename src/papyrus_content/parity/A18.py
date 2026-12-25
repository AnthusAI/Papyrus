"""Work item A18: the assignment reads an agent makes, moved onto the caller's own sign-in.

Moved: ``assignments context-pack`` and ``assignments orphan-research-packets``. Both are read-only, so an editor may run them.

Not moved, and left in ``data/cli_only/A18.json`` with the reason:

* ``assignments story-cycle-output`` and ``assignments build-assignment-agent-context`` read through the newsroom module's own ``execute_graphql`` and a client of its own,
  which never see the caller's client, so on the hosted tools they would run on no sign-in at all.
* ``assignments build-context`` starts ``poetry run papyrus`` as a subprocess, which has its own sign-in and cannot run on the hosted tools.
* ``assignments fact-check`` makes one paid model call per claim by default, and the hosted tools hold no model key.
"""
from __future__ import annotations

from dataclasses import replace

from ..grammar._flag_types import TEXT
from ..grammar.assignments import VERBS as ASSIGNMENT_VERBS
from .adapter import module_parts, move_wrapped_verb
from .roles import EDITOR, ParityDeclaration

CONTEXT_PROFILE_ARGUMENT_FLAG = "context-profile"
CONTEXT_PACK_FUNCTION = "papyrus_content.parity.A18:context_pack_accepting_context_profile_flag"


def context_pack_accepting_context_profile_flag(flags: list[str]) -> None:
    """The context pack function, with ``--context-profile`` as a second spelling of its ``--profile``: the hosted tools refuse the name ``profile`` because it chooses a sign-in elsewhere."""
    from ..newsroom_context_pack import context_pack_command

    context_pack_command(["--profile" if flag == f"--{CONTEXT_PROFILE_ARGUMENT_FLAG}" else flag for flag in flags])


def _wrapped_verb(words: str):
    return next(verb for verb in ASSIGNMENT_VERBS if verb.words == words)


def _context_pack_verb():
    original = _wrapped_verb("assignments context-pack")
    return replace(original, cli_function=CONTEXT_PACK_FUNCTION, options={**original.options, CONTEXT_PROFILE_ARGUMENT_FLAG: TEXT})


EDITOR_READ = ParityDeclaration(least_role=EDITOR, offered_on_shared_stack=True)

_MOVES = (
    move_wrapped_verb(_context_pack_verb(), EDITOR_READ),
    move_wrapped_verb(_wrapped_verb("assignments orphan-research-packets"), EDITOR_READ),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(_MOVES)
